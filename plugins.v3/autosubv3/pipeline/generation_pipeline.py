import os
import re
import time
import traceback
from typing import Any

from app.schemas.types import NotificationType

from ..core.models import OverwritePolicy, ResolvedSource, SourcePolicy, TaskSource, TaskStatus, UserInterruptException


class GenerationPipeline:
    def __init__(self, plugin, logger):
        self._plugin = plugin
        self._logger = logger

    @staticmethod
    def _compact_error(message: Any) -> str:
        return re.sub(r"\s+", " ", str(message or "")).strip()[:800]

    def _set_task_error(self, message: Any) -> str:
        detail = self._compact_error(message) or "字幕生成失败，未返回具体原因"
        task = getattr(self._plugin, "_current_processing_task", None)
        if task:
            task.error_message = detail
        return detail

    def process_autosub(
        self,
        video_file,
        *,
        source: TaskSource = TaskSource.MANUAL,
        force_generate: bool = False,
        source_subtitle_path: str = "",
        source_subtitle_lang: str = "",
        source_policy: str = SourcePolicy.AUTO.value,
        overwrite_policy: str = OverwritePolicy.SKIP.value,
        output_variant: str = "",
        reuse_output_path: str = "",
        reuse_source_lang: str = "",
    ) -> TaskStatus:
        plugin = self._plugin
        if not video_file:
            detail = self._set_task_error("视频文件路径为空")
            self._logger.error("[Step 0] %s", detail)
            return TaskStatus.FAILED
        self._logger.info(f"[Step 1] 检查文件大小：{video_file}")
        if os.path.getsize(video_file) < plugin._file_size * 1024 * 1024:
            self._logger.info(f"[Step 1] 文件小于最小大小 {plugin._file_size}MB，跳过")
            return TaskStatus.IGNORED
        self._logger.info("[Step 2] 检查是否已标记为无声音跳过")
        if plugin.is_video_skipped(video_file):
            if force_generate:
                self._logger.info(f"[Step 2] 显式重新生成：忽略无声音历史跳过记录：{video_file}")
            else:
                self._logger.info(f"[Step 2] 视频已标记为无声音跳过：{video_file}")
                return TaskStatus.NO_AUDIO
        self._logger.info("[Step 3] 开始正式处理")
        start_time = time.time()
        file_path, file_ext = os.path.splitext(video_file)
        file_name = os.path.basename(video_file)
        linked_force_generate = force_generate or plugin._is_subtitle_manual_upload_source(source)
        if plugin._skip_chinese_translation_enabled() and plugin.is_video_skip_chinese(video_file):
            if linked_force_generate:
                self._logger.info("[Step 3] 联动强制生成：跳过中文视频历史忽略记录")
            else:
                self._logger.info(f"[Step 3] 视频已标记为中文跳过翻译：{video_file}")
                message = f" 媒体: {file_name}\n 中文视频跳过翻译"
                if plugin._send_notify:
                    plugin.post_message(mtype=NotificationType.Plugin, title="【自动字幕生成】", text=message)
                return TaskStatus.IGNORED

        try:
            plugin._raise_if_task_cancelled()
            self._logger.info(f"[Step 4] 判断目的字幕是否已存在：{video_file}")
            if not linked_force_generate and plugin._AutoSubv3__target_subtitle_exists(video_file):
                self._logger.warn("[Step 4] 字幕文件已经存在，不进行处理")
                return TaskStatus.IGNORED
            if linked_force_generate:
                self._logger.info(f"[Step 4] 联动强制生成：跳过已有外挂/内嵌字幕检查 source={source.value if isinstance(source, TaskSource) else source}")
            self._logger.info("[Step 5] 生成字幕")
            effective_enable_asr = bool(plugin._effective_option("_enable_asr", False))
            effective_whisper_only = bool(plugin._effective_option("_whisper_only", False))
            ret, lang, gen_sub_path = plugin._AutoSubv3__generate_subtitle(
                video_file,
                file_path,
                effective_enable_asr or effective_whisper_only,
                source_subtitle_path=source_subtitle_path,
                source_subtitle_lang=source_subtitle_lang,
                source_policy=source_policy,
            )
            resolved_source = ResolvedSource.AUTO.value
            if isinstance(gen_sub_path, tuple):
                gen_sub_path, resolved_source = gen_sub_path
            if plugin._current_processing_task:
                plugin._current_processing_task.resolved_source = resolved_source or ""
                plugin._current_processing_task.source_lang = lang or ""
                if reuse_source_lang and lang and plugin._normalize_text(reuse_source_lang).lower() != plugin._normalize_text(lang).lower():
                    self._logger.info(
                        "重跑沿用原输出路径，检测语言发生变化 old=%s new=%s output=%s",
                        reuse_source_lang,
                        lang,
                        reuse_output_path or "-",
                    )
            if resolved_source in (ResolvedSource.ASR.value, ResolvedSource.EMBEDDED.value):
                remember_temp = getattr(plugin, "_remember_temp_source_subtitle", None)
                if callable(remember_temp):
                    remember_temp(gen_sub_path)
            plugin._raise_if_task_cancelled()
            if not ret:
                if plugin.is_video_skipped(video_file):
                    message = f" 媒体: {file_name}\n 无声音跳过"
                    if plugin._send_notify:
                        plugin.post_message(mtype=NotificationType.Plugin, title="【自动字幕生成】", text=message)
                    return TaskStatus.NO_AUDIO
                if lang == "skip_chinese" or (plugin._skip_chinese_translation_enabled() and plugin.is_video_skip_chinese(video_file)):
                    message = f" 媒体: {file_name}\n 中文视频跳过翻译"
                    if plugin._send_notify:
                        plugin.post_message(mtype=NotificationType.Plugin, title="【自动字幕生成】", text=message)
                    return TaskStatus.IGNORED
                detail = self._set_task_error(
                    "字幕源生成失败：未提取到可用外挂/内嵌字幕，ASR 也未生成有效字幕；请检查来源选择、音轨和 Whisper 配置"
                )
                self._logger.error("[Step 5] %s media=%s", detail, video_file)
                message = f" 媒体: {file_name}\n {detail}"
                if plugin._send_notify:
                    plugin.post_message(mtype=NotificationType.Plugin, title="【自动字幕生成】", text=message)
                return TaskStatus.FAILED

            self._logger.info("[Step 6] 翻译字幕（如果需要）")
            translated_to_zh = False
            original_output_path = ""
            if plugin._translation_enabled():
                self._logger.info("开始翻译字幕为中文 ...")
                effective_output_mode = plugin._effective_option("_subtitle_output_mode", "bilingual")
                translated_subtitle, output_variant = plugin._prepare_output_path(
                    file_path,
                    lang,
                    effective_output_mode,
                    resolved_source,
                    overwrite_policy,
                    inherited_variant=output_variant,
                    inherited_output_path=reuse_output_path,
                    video_file=video_file,
                    media_meta=(
                        getattr(plugin._current_processing_task, "media_meta", None)
                        if plugin._current_processing_task
                        else None
                    ),
                )
                normalized_overwrite = plugin._normalize_overwrite_policy(overwrite_policy)
                if os.path.exists(translated_subtitle):
                    if normalized_overwrite == OverwritePolicy.SKIP.value:
                        self._logger.info(f"目标字幕已存在，按覆盖策略跳过：{translated_subtitle}")
                        if plugin._current_processing_task:
                            plugin._current_processing_task.output_path = translated_subtitle
                            plugin._current_processing_task.output_variant = output_variant
                        return TaskStatus.IGNORED
                    if normalized_overwrite == OverwritePolicy.BACKUP_REPLACE.value:
                        backup_path = plugin._backup_existing_file(translated_subtitle)
                        self._logger.info(f"覆盖前备份 AI 字幕：{backup_path}")
                plugin._AutoSubv3__translate_zh_subtitle(
                    lang,
                    gen_sub_path,
                    translated_subtitle,
                    output_mode=effective_output_mode,
                    video_file=video_file,
                )
                plugin._raise_if_task_cancelled()
                self._logger.info(f"翻译字幕完成：{os.path.basename(translated_subtitle)}")
                if plugin._current_processing_task:
                    plugin._current_processing_task.output_path = translated_subtitle
                    plugin._current_processing_task.output_variant = output_variant
                translated_to_zh = True
                if not bool(plugin._effective_option("_keep_temp_subtitle", True)):
                    plugin._cleanup_temp_source_subtitle(gen_sub_path, translated_subtitle, resolved_source, video_file=video_file)
            else:
                self._logger.info("不执行翻译，仅输出原语言字幕")
                normalized_overwrite = plugin._normalize_overwrite_policy(overwrite_policy)
                output_service = plugin._get_subtitle_output()
                if resolved_source in (ResolvedSource.ASR.value, ResolvedSource.EMBEDDED.value):
                    original_target = output_service.prepare_original_output_path(file_path, lang)
                    if os.path.exists(original_target):
                        if normalized_overwrite == OverwritePolicy.SKIP.value:
                            self._logger.info(f"原语言字幕已存在，按覆盖策略跳过：{original_target}")
                            if plugin._current_processing_task:
                                plugin._current_processing_task.output_path = str(original_target)
                            return TaskStatus.IGNORED
                        if normalized_overwrite == OverwritePolicy.BACKUP_REPLACE.value:
                            backup_path = plugin._backup_existing_file(str(original_target))
                            self._logger.info(f"覆盖前备份原语言字幕：{backup_path}")
                finalized_subtitle = output_service.finalize_original_subtitle(
                    file_path,
                    str(gen_sub_path),
                    lang,
                    resolved_source,
                )
                original_output_path = str(finalized_subtitle)
                if plugin._current_processing_task:
                    plugin._current_processing_task.output_path = original_output_path
                    plugin._current_processing_task.output_variant = ""
                self._logger.info(f"原语言字幕生成完成：{os.path.basename(original_output_path)}")

            end_time = time.time()
            message = f" 媒体: {file_name}\n 处理完成\n 字幕原始语言: {lang}\n "
            if translated_to_zh:
                message += "字幕翻译语言: zh\n "
            elif original_output_path:
                message += f"仅生成原语言字幕（未翻译）：{os.path.basename(original_output_path)}\n "
            message += f"耗时：{round(end_time - start_time, 2)}秒"
            self._logger.info(f"自动字幕生成 处理完成：{message}")
            self._logger.info("")
            self._logger.info("")
            if plugin._send_notify:
                plugin.post_message(mtype=NotificationType.Plugin, title="【自动字幕生成】", text=message)
            return TaskStatus.COMPLETED
        except UserInterruptException:
            self._logger.info(f"用户中断当前任务：{video_file}")
            self._logger.info("")
            self._logger.info("")
            return TaskStatus.CANCELLED
        except Exception as e:
            detail = self._set_task_error(f"{type(e).__name__}: {e}")
            self._logger.error("自动字幕生成处理异常 media=%s error=%s", video_file, detail)
            end_time = time.time()
            message = f" 媒体: {file_name}\n 处理失败：{detail}\n 耗时：{round(end_time - start_time, 2)}秒"
            if plugin._send_notify:
                plugin.post_message(mtype=NotificationType.Plugin, title="【自动字幕生成】", text=message)
            self._logger.error(traceback.format_exc())
            self._logger.info("")
            self._logger.info("")
            return TaskStatus.FAILED
