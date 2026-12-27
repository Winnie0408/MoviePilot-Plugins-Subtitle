import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextvars import copy_context
from typing import Any, Callable, Dict, List, Optional, Tuple

import srt

from ..core.models import TranslationQualityException, UserInterruptException
from ..translate.prompt_builder import PromptBuilder, clean_subtitle_text, extract_translation_text, filter_call_kwargs

_LANGUAGE_DISPLAY_NAMES = {
    "en": "英语",
    "eng": "英语",
    "ja": "日语",
    "jpn": "日语",
    "ko": "韩语",
    "kor": "韩语",
    "fr": "法语",
    "fra": "法语",
    "de": "德语",
    "deu": "德语",
    "es": "西班牙语",
    "spa": "西班牙语",
    "ru": "俄语",
    "rus": "俄语",
    "it": "意大利语",
    "ita": "意大利语",
    "pt": "葡萄牙语",
    "por": "葡萄牙语",
    "zh": "中文",
    "chi": "中文",
    "zho": "中文",
    "und": "未知语言",
}
_OUTPUT_MODE_NAMES = {
    "bilingual": "双语字幕（译文+原文）",
    "chinese_only": "纯中文字幕",
}


class TranslationService:
    @staticmethod
    def initial_stats() -> dict:
        return {
            'total': 0,
            'batch_success': 0,
            'batch_fail': 0,
            'line_fallback': 0,
            'translated': 0,
            'failed': 0,
            'last_error': '',
        }

    def __init__(
        self,
        logger,
        load_srt: Callable[[str], list],
        save_srt: Callable[[str, list], None],
        is_chinese_lang: Callable[[str], bool],
        subtitle_content_looks_chinese: Callable[[List[srt.Subtitle]], bool],
        raise_if_task_cancelled: Callable[[], None],
        openai: Callable[[], Any],
        stats: Callable[[], dict],
        output_mode: Callable[[], str],
        set_output_mode: Callable[[str], None],
        skip_chinese: Callable[[], bool],
        enable_batch: Callable[[], bool],
        batch_size: Callable[[], int],
        parallel_workers: Callable[[], int],
        context_window: Callable[[], int],
        max_retries: Callable[[], int],
        max_translation_failure_rate: Callable[[], float],
        prompt_builder: Optional[Any] = None,
    ):
        self._logger = logger
        self._load_srt = load_srt
        self._save_srt = save_srt
        self._is_chinese_lang = is_chinese_lang
        self._subtitle_content_looks_chinese = subtitle_content_looks_chinese
        self._raise_if_task_cancelled = raise_if_task_cancelled
        self._openai = openai
        self._stats = stats
        self._output_mode = output_mode
        self._set_output_mode = set_output_mode
        self._skip_chinese = skip_chinese
        self._enable_batch = enable_batch
        self._batch_size = batch_size
        self._parallel_workers = parallel_workers
        self._context_window = context_window
        self._max_retries = max_retries
        self._max_translation_failure_rate = max_translation_failure_rate
        self._prompt_builder = prompt_builder or PromptBuilder(logger=logger)
        self._prompt_context: Dict[str, Any] = {}
        self._active_source_lang = ""
        self._active_subtitle_path = ""
        self._stats_lock = threading.Lock()

    @staticmethod
    def _language_display_name(code: Any) -> str:
        text = str(code or "").strip()
        if not text:
            return ""
        return _LANGUAGE_DISPLAY_NAMES.get(text.lower(), text)

    def _build_prompt_variables(self, mode: str, *, text: Any = None, context: Any = None, items: Any = None) -> Dict[str, Any]:
        variables: Dict[str, Any] = dict(self._prompt_context or {})
        source_lang = self._active_source_lang or ""
        output_mode = self._output_mode() or "bilingual"
        variables.update(
            {
                "mode": mode,
                "source_lang": source_lang,
                "source_lang_name": self._language_display_name(source_lang),
                "output_mode": output_mode,
                "output_mode_name": _OUTPUT_MODE_NAMES.get(output_mode, output_mode),
                "target_language": "简体中文",
                "subtitle_file": os.path.basename(self._active_subtitle_path or ""),
                "subtitle_path": self._active_subtitle_path or "",
            }
        )
        if mode == "batch":
            batch_items = [dict(item) for item in (items or [])]
            variables["items"] = batch_items
            variables["items_json"] = json.dumps(batch_items, ensure_ascii=False)
            variables["batch_size"] = len(batch_items)
            variables["count"] = len(batch_items)
            variables["text"] = "\n".join(str(item.get("text") or "") for item in batch_items)
            variables["context"] = ""
        else:
            variables["text"] = clean_subtitle_text(text)
            variables["context"] = clean_subtitle_text(context) if context else ""
            variables["items"] = []
            variables["items_json"] = "[]"
            variables["batch_size"] = 1
            variables["count"] = 1
        return variables

    def _build_prompts(self, mode: str, *, text: Any = None, context: Any = None, items: Any = None) -> Tuple[str, str]:
        variables = self._build_prompt_variables(mode, text=text, context=context, items=items)
        try:
            system_prompt, user_prompt = self._prompt_builder.build(mode, variables)
        except Exception as exc:  # pragma: no cover - PromptBuilder 内部已回退，双保险
            self._logger.warning(f"[翻译] 构建自定义提示词失败，回退内置默认提示词：{exc}")
            system_prompt, user_prompt = PromptBuilder(logger=self._logger).build(mode, variables)
        return system_prompt, user_prompt

    @staticmethod
    def normalize_subtitle_text_line(value: Any) -> str:
        text = str(value or "")
        text = text.replace("\\N", " ").replace("\\n", " ").replace("\r", "\n")
        text = re.sub(r"\s*\n+\s*", " ", text)
        text = re.sub(r"\s+", " ", text)
        return text.strip()

    def format_translated_content(self, original: Any, translated: Any, output_mode: str = None) -> str:
        trans = self.normalize_subtitle_text_line(translated)
        origin = self.normalize_subtitle_text_line(original)
        if (output_mode or self._output_mode()) == 'chinese_only':
            return trans
        if not origin:
            return trans
        if not trans:
            return origin
        return f"{trans}\n{origin}"

    def get_context(self, all_subs: list, target_indices: List[int], is_batch: bool) -> str:
        context_window = self._context_window()
        min_idx = max(0, min(target_indices) - context_window)
        max_idx = min(len(all_subs) - 1, max(target_indices) + context_window) if is_batch else min(target_indices)

        context = []
        for idx in range(min_idx, max_idx + 1):
            status = "[待译]" if idx in target_indices else ""
            content = all_subs[idx].content.replace('\n', ' ').strip()
            context.append(f"{status}{content}")
        return "\n".join(context)

    def translate_to_zh(self, text: str, context: str = None, max_retries: int = None) -> str:
        self._raise_if_task_cancelled()
        if max_retries is None:
            max_retries = self._max_retries()
        cleaned_text = clean_subtitle_text(text)
        cleaned_context = clean_subtitle_text(context) if context else None
        system_prompt, user_prompt = self._build_prompts("single", text=cleaned_text, context=cleaned_context)
        client = self._openai()
        method = client.translate_to_zh
        prompt_kwargs = filter_call_kwargs(
            method,
            {"system_prompt": system_prompt, "user_prompt": user_prompt},
        )
        return method(cleaned_text, cleaned_context, max_retries=max_retries, **prompt_kwargs)

    def _remember_api_error(self, value: Any) -> None:
        error = re.sub(r"\s+", " ", str(value or "")).strip()
        if error:
            with self._stats_lock:
                self._stats()['last_error'] = error[:500]

    def process_items(self, all_subs: list, items: list, process_batch=None, process_single=None) -> list:
        if self._enable_batch() and len(items) > 1:
            return (process_batch or self.process_batch)(all_subs, items)
        return [(process_single or self.process_single)(all_subs, item) for item in items]

    def process_batch(self, all_subs: list, batch: list, process_single=None, translate_to_zh=None) -> list:
        indices = [all_subs.index(item) for item in batch]
        context = self.get_context(all_subs, indices, is_batch=True) if self._context_window() > 0 else None
        batch_text = '\n'.join([item.content for item in batch])
        translate = translate_to_zh or self.translate_to_zh

        try:
            ret, result = translate(batch_text, context)
            if not ret:
                raise Exception(result)

            translated = [line.strip() for line in extract_translation_text(result).split('\n') if line.strip()]
            if len(translated) != len(batch):
                raise Exception(f"批次行数不匹配 {len(translated)}/{len(batch)}")

            for item, trans in zip(batch, translated):
                item.content = self.format_translated_content(item.content, trans)
            self._stats()['batch_success'] += 1
            self._stats()['translated'] += len(batch)
            return batch
        except UserInterruptException:
            raise
        except Exception as e:
            self._logger.warning(f"[翻译] 批量翻译失败：{e}，降级逐行翻译")
            self._stats()['batch_fail'] += 1
            single = process_single or self.process_single
            return [single(all_subs, item) for item in batch]

    def process_single(self, all_subs: List[srt.Subtitle], item: srt.Subtitle, translate_to_zh=None) -> srt.Subtitle:
        idx = all_subs.index(item)
        context = self.get_context(all_subs, [idx], is_batch=False) if self._context_window() > 0 else None
        success, trans = (translate_to_zh or self.translate_to_zh)(item.content, context)
        if success:
            translated_text = extract_translation_text(trans)
            if str(translated_text or "").strip():
                item.content = self.format_translated_content(item.content, translated_text)
                self._stats()['line_fallback'] += 1
                self._stats()['translated'] += 1
                return item
            success, trans = False, "AI 返回空译文"

        self._remember_api_error(trans)
        if self._output_mode() == 'chinese_only':
            item.content = "[翻译失败]"
        else:
            item.content = self.format_translated_content(item.content, "[翻译失败]")
        self._stats()['failed'] += 1
        return item

    def enforce_translation_quality(self) -> Tuple[int, int, float]:
        stats = self._stats()
        total = int(stats.get('total') or 0)
        if total <= 0:
            return 0, 0, 0.0
        translated = int(stats.get('translated') or stats.get('line_fallback') or 0)
        translated = max(0, min(translated, total))
        failed = total - translated
        failure_rate = failed / total
        threshold = self._max_translation_failure_rate()
        if failure_rate > threshold:
            message = (
                f"翻译失败率过高：失败 {failed}/{total} 条（{failure_rate:.0%}），"
                f"超过阈值 {threshold:.0%}，已停止输出字幕文件"
            )
            api_error = self._stats().get('last_error') or getattr(self._openai(), "last_error", "")
            api_error = re.sub(r"\s+", " ", str(api_error or "")).strip()
            if api_error:
                message += f"；最近 API 错误：{api_error[:500]}"
            self._logger.error(f"[翻译] {message}")
            raise TranslationQualityException(message)
        return translated, failed, failure_rate

    def translate_zh_subtitle(
        self,
        source_lang: str,
        source_subtitle: str,
        dest_subtitle: str,
        output_mode: str = None,
        translate_parallel=None,
        process_single=None,
        prompt_context: Dict[str, Any] = None,
    ):
        subs = self._load_srt(source_subtitle)
        valid_subs = subs
        configured_output_mode = output_mode or self._output_mode() or 'bilingual'
        effective_output_mode = configured_output_mode
        chinese_source = self._is_chinese_lang(source_lang) or self._subtitle_content_looks_chinese(valid_subs)
        if not self._skip_chinese() and chinese_source:
            self._logger.info("检测字幕内容为中文，强制使用纯中文字幕输出模式")
            effective_output_mode = 'chinese_only'
        previous_output_mode = self._output_mode()
        previous_prompt_context = self._prompt_context
        previous_source_lang = self._active_source_lang
        previous_subtitle_path = self._active_subtitle_path
        self._set_output_mode(effective_output_mode)
        self._prompt_context = dict(prompt_context or {})
        self._active_source_lang = source_lang or ""
        self._active_subtitle_path = source_subtitle or ""

        try:
            if not valid_subs:
                self._logger.warning("字幕文件为空或没有有效的字幕条目，跳过翻译")
                self._save_srt(dest_subtitle, [])
                return

            self._stats()['total'] = len(valid_subs)
            translate_start_time = time.time()
            if self._enable_batch():
                processed = (translate_parallel or self.translate_parallel)(valid_subs)
            else:
                self._logger.info(f"[翻译] 逐条模式 - 共 {len(valid_subs)} 条（效果更好，速度较慢）")
                single = process_single or self.process_single
                processed = [single(valid_subs, item) for item in valid_subs]
            self._raise_if_task_cancelled()
            translated_count, failed_count, failure_rate = self.enforce_translation_quality()
            self._save_srt(dest_subtitle, processed)

            translate_elapsed = time.time() - translate_start_time
            speed = len(valid_subs) / translate_elapsed if translate_elapsed > 0 else 0

            stats = self._stats()
            batch_success_count = stats['batch_success']
            batch_fail_count = stats['batch_fail']
            line_fallback_count = stats['line_fallback']

            log_msg = f"[翻译] 完成 - 总计 {stats['total']} 条，耗时 {translate_elapsed:.1f} 秒，速度 {speed:.1f} 条/秒"
            if self._enable_batch():
                log_msg += f"，批量成功 {batch_success_count} 批"
                if batch_fail_count > 0:
                    log_msg += f"，批量失败 {batch_fail_count} 批（降级成功 {line_fallback_count} 条）"
            log_msg += f"，翻译成功 {translated_count} 条，失败 {failed_count} 条，失败率 {failure_rate:.0%}"
            self._logger.info(log_msg)

            if self._enable_batch() and batch_fail_count > 0:
                fail_rate = batch_fail_count / (batch_success_count + batch_fail_count) if (batch_success_count + batch_fail_count) > 0 else 0
                if fail_rate > 0.5:
                    self._logger.warning("[翻译] 批量失败率过高（%.0f%%），建议检查：1) LLM API稳定性 2) 降低batch_size 3) 检查prompt格式" % (fail_rate * 100))
        finally:
            self._set_output_mode(previous_output_mode)
            self._prompt_context = previous_prompt_context
            self._active_source_lang = previous_source_lang
            self._active_subtitle_path = previous_subtitle_path

    def translate_parallel(self, valid_subs: list, translate_to_zh=None):
        total = len(valid_subs)
        try:
            batch_size = max(1, int(self._batch_size() or 1))
        except (TypeError, ValueError):
            batch_size = 20
        try:
            workers = max(1, int(self._parallel_workers() or 1))
        except (TypeError, ValueError):
            workers = 1

        batches = []
        for i in range(0, total, batch_size):
            batch_items = valid_subs[i:i + batch_size]
            batch_map = {}
            for j, item in enumerate(batch_items):
                batch_map[i + j] = item
            batches.append((i, batch_map))

        actual_workers = min(workers, max(1, len(batches)))
        self._logger.info(f"[翻译] 并行模式 - 共 {len(batches)} 批次，每批 {batch_size} 条，并发上限 {actual_workers} 线程")
        results = {}

        # 在主线程预先渲染好每个批次的提示词，工作线程只负责网络请求与结果回填，
        # 避免多个线程同时访问自定义提示词模板/上下文，也避免模板渲染占用并发槽位。
        prepared_batches = []
        for start_idx, batch_map in batches:
            batch_list = list(batch_map.values())
            batch_texts = [item.content.strip() for item in batch_list]
            batch_items = [
                {"id": idx, "text": clean_subtitle_text(text)}
                for idx, text in enumerate(batch_texts, 1)
            ]
            try:
                system_prompt, user_prompt = self._build_prompts("batch", items=batch_items)
            except Exception as exc:
                self._logger.warning(f"[翻译] 批次 {start_idx} 构建批量提示词失败，使用内置默认提示词：{exc}")
                system_prompt, user_prompt = "", ""
            prepared_batches.append((start_idx, batch_map, batch_texts, system_prompt, user_prompt))

        stats = {"batch_ok": 0, "batch_fail": 0, "line_ok": 0}
        stats_lock = threading.Lock()

        def add_stats(**deltas):
            with stats_lock:
                for key, value in deltas.items():
                    stats[key] += value

        def process_batch(prepared):
            batch_start_idx, batch_map, batch_texts, system_prompt, user_prompt = prepared
            self._raise_if_task_cancelled()
            self._logger.debug(f"[翻译] 批次 {batch_start_idx} 开始请求（线程 {threading.current_thread().name}）")
            batch_list = list(batch_map.values())
            indices = list(batch_map.keys())

            try:
                client = self._openai()
                method = client.translate_batch_to_zh
                prompt_kwargs = filter_call_kwargs(
                    method,
                    {"system_prompt": system_prompt, "user_prompt": user_prompt},
                )
                ret, translations = method(batch_texts, **prompt_kwargs)
                self._raise_if_task_cancelled()
                if (
                    ret
                    and translations
                    and len(translations) == len(batch_list)
                    and all(isinstance(t, str) and t.strip() for t in translations)
                ):
                    for item, trans in zip(batch_list, translations):
                        item.content = self.format_translated_content(item.content, trans)
                    add_stats(batch_ok=1, line_ok=len(translations))
                    self._logger.debug(f"[翻译] 批次 {batch_start_idx} 批量完成（线程 {threading.current_thread().name}）")
                    return {gidx: batch_map[gidx] for gidx in indices}
                self._remember_api_error(getattr(self._openai(), "last_error", ""))
            except UserInterruptException:
                raise
            except Exception as e:
                self._logger.debug(f"批次 {batch_start_idx} 批量翻译异常，降级单行：{e}")

            line_ok_count = 0
            translate = translate_to_zh or self.translate_to_zh
            for gidx in indices:
                self._raise_if_task_cancelled()
                item = batch_map[gidx]
                context = self.get_context(valid_subs, [gidx], is_batch=False) if self._context_window() > 0 else None
                success, trans = translate(item.content, context, max_retries=1)
                if success:
                    translated_text = extract_translation_text(trans)
                    if str(translated_text or "").strip():
                        line_ok_count += 1
                        item.content = self.format_translated_content(item.content, translated_text)
                        continue
                    success, trans = False, "AI 返回空译文"
                self._remember_api_error(trans)
                if self._output_mode() == 'chinese_only':
                    item.content = "[翻译失败]"
                else:
                    item.content = self.format_translated_content(item.content, "[翻译失败]")
            add_stats(batch_fail=1, line_ok=line_ok_count)
            self._logger.info(f"[翻译] 批次 {batch_start_idx} 降级逐行完成：{line_ok_count}/{len(indices)} 条成功")
            return {gidx: batch_map[gidx] for gidx in indices}

        last_report_pct = -10

        with ThreadPoolExecutor(max_workers=actual_workers) as executor:
            # 每个工作线程继承提交时的任务上下文（任务级临时参数存放在 ContextVar 中），
            # 避免并发批次回退/格式化时读到主线程之外的全局设置。
            futures = [
                executor.submit(copy_context().run, process_batch, prepared)
                for prepared in prepared_batches
            ]

            for future in as_completed(futures):
                self._raise_if_task_cancelled()
                batch_results = future.result()
                results.update(batch_results)
                done_count = len(results)
                pct = int(done_count / total * 100) if total > 0 else 0
                if pct >= last_report_pct + 10:
                    self._logger.info(f"[翻译] 进度: {pct}% ({done_count}/{total}) - 已完成 {done_count} 条")
                    last_report_pct = pct

        processed = [results[i] for i in sorted(results.keys())]
        self._stats()['batch_success'] = stats["batch_ok"]
        self._stats()['batch_fail'] = stats["batch_fail"]
        self._stats()['line_fallback'] = stats["line_ok"]
        self._stats()['translated'] = stats["line_ok"]
        self._stats()['failed'] = max(0, total - stats["line_ok"])
        return processed
