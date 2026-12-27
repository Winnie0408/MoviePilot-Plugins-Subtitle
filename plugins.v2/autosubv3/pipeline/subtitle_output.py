import os
import re
import shutil
from pathlib import Path
from typing import Any, Callable, Tuple

import iso639

from ..core.media_context import build_media_context
from ..core.models import OverwritePolicy, ResolvedSource
from ..translate.prompt_builder import render_template


_LANG_ENGLISH_NAMES = {
    "chi": "Chinese",
    "zh": "Chinese",
    "eng": "English",
    "en": "English",
    "jp": "Japanese",
    "ja": "Japanese",
    "jpn": "Japanese",
    "kr": "Korean",
    "ko": "Korean",
    "kor": "Korean",
    "fre": "French",
    "fra": "French",
    "fr": "French",
    "ger": "German",
    "deu": "German",
    "de": "German",
    "spa": "Spanish",
    "es": "Spanish",
    "rus": "Russian",
    "ru": "Russian",
    "ita": "Italian",
    "it": "Italian",
    "por": "Portuguese",
    "pt": "Portuguese",
    "tha": "Thai",
    "th": "Thai",
    "vie": "Vietnamese",
    "vi": "Vietnamese",
    "ara": "Arabic",
    "ar": "Arabic",
    "hin": "Hindi",
    "hi": "Hindi",
}

_LANG_CHINESE_NAMES = {
    "chi": "中文",
    "zh": "中文",
    "eng": "英语",
    "en": "英语",
    "jp": "日语",
    "ja": "日语",
    "jpn": "日语",
    "kr": "韩语",
    "ko": "韩语",
    "kor": "韩语",
    "fre": "法语",
    "fra": "法语",
    "fr": "法语",
    "ger": "德语",
    "deu": "德语",
    "de": "德语",
    "spa": "西班牙语",
    "es": "西班牙语",
    "rus": "俄语",
    "ru": "俄语",
    "ita": "意大利语",
    "it": "意大利语",
    "por": "葡萄牙语",
    "pt": "葡萄牙语",
    "tha": "泰语",
    "th": "泰语",
    "vie": "越南语",
    "vi": "越南语",
    "ara": "阿拉伯语",
    "ar": "阿拉伯语",
    "hin": "印地语",
    "hi": "印地语",
}


class SubtitleOutputService:
    def __init__(
        self,
        get_data_path: Callable[[], Path],
        normalize_text: Callable[[Any], str],
        normalize_overwrite_policy: Callable[[Any], str],
        get_video_prefer_subtitle: Callable[..., tuple],
        translate_zh: Callable[[], bool],
        translate_preference: Callable[[], str],
        ffmpeg_factory: Callable[[], Any],
        get_naming_template: Callable[[], str] = None,
        logger: Any = None,
    ):
        self._get_data_path = get_data_path
        self._normalize_text = normalize_text
        self._normalize_overwrite_policy = normalize_overwrite_policy
        self._get_video_prefer_subtitle = get_video_prefer_subtitle
        self._translate_zh = translate_zh
        self._translate_preference = translate_preference
        self._ffmpeg_factory = ffmpeg_factory
        self._get_naming_template = get_naming_template or (lambda: "")
        self._logger = logger
        self._reported_naming_errors = set()

    @staticmethod
    def subtitle_lang_suffix(source_lang: Any, output_mode: str = "bilingual") -> str:
        lang = str(source_lang or "").strip().lower().replace("_", "-")
        primary = lang.split("-")[0]
        aliases = {
            "zh": "chi",
            "zho": "chi",
            "chi": "chi",
            "cmn": "chi",
            "cn": "chi",
            "ja": "jp",
            "jpn": "jp",
            "jp": "jp",
            "en": "eng",
            "eng": "eng",
            "ko": "kr",
            "kor": "kr",
            "kr": "kr",
        }
        source_suffix = aliases.get(primary) or aliases.get(lang) or primary[:3] or "und"
        if output_mode == "chinese_only" or source_suffix in {"chi", "und"}:
            return "chi"
        return f"chi&{source_suffix}"

    @staticmethod
    def emby_lang_label(source_lang: Any, output_mode: str = "bilingual") -> str:
        """Emby 友好的语言标签，如 Chinese / ChineseEnglish / ChineseJapanese。"""
        suffix = SubtitleOutputService.subtitle_lang_suffix(source_lang, output_mode)
        if "&" not in suffix:
            return "Chinese"
        source_code = suffix.split("&", 1)[1]
        english = _LANG_ENGLISH_NAMES.get(source_code)
        if english:
            return f"Chinese{english}"
        return f"Chinese{source_code.upper()}" if source_code and source_code != "und" else "Chinese"

    @classmethod
    def translated_subtitle_path(cls, file_path: str, source_lang: Any = "", output_mode: str = "bilingual") -> str:
        return f"{file_path}.{cls.subtitle_lang_suffix(source_lang, output_mode)}.ai.srt"

    @staticmethod
    def original_lang_suffix(source_lang: Any) -> str:
        raw = str(source_lang or "").strip().lower().replace("_", "-")
        primary = raw.split("-")[0]
        aliases = {
            "zh": "chi",
            "zho": "chi",
            "chi": "chi",
            "cmn": "chi",
            "cn": "chi",
            "en": "eng",
            "eng": "eng",
            "ja": "jpn",
            "jp": "jpn",
            "jpn": "jpn",
            "ko": "kor",
            "kr": "kor",
            "kor": "kor",
        }
        if primary in aliases:
            return aliases[primary]
        for candidate in (raw, primary):
            if not candidate:
                continue
            try:
                converted = iso639.to_iso639_2(candidate)
            except Exception:
                converted = ""
            if converted:
                return str(converted).lower()
        return primary[:3] or "und"

    def prepare_original_output_path(self, file_path: str, source_lang: Any) -> Path:
        suffix = self.original_lang_suffix(source_lang)
        return Path(f"{file_path}.{suffix}.srt")

    def finalize_original_subtitle(
        self,
        file_path: str,
        source_subtitle: str,
        source_lang: Any,
        resolved_source: Any,
    ) -> Path:
        source_path = Path(str(source_subtitle))
        if str(resolved_source or "") in (
            ResolvedSource.LOCAL_EXTERNAL.value,
            ResolvedSource.MATCHED_EXTERNAL.value,
        ):
            return source_path
        target_path = self.prepare_original_output_path(file_path, source_lang)
        try:
            if source_path.resolve() == target_path.resolve():
                return target_path
        except OSError:
            pass
        target_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            target_path.unlink()
        except FileNotFoundError:
            pass
        shutil.move(str(source_path), str(target_path))
        return target_path

    @staticmethod
    def variant_for_source(resolved_source: Any) -> str:
        return {
            ResolvedSource.ASR.value: "aiasr",
            ResolvedSource.EMBEDDED.value: "aiembedded",
            ResolvedSource.MATCHED_EXTERNAL.value: "aimatch",
            ResolvedSource.LOCAL_EXTERNAL.value: "ailocal",
        }.get(str(resolved_source or ""), "ai")

    def translated_subtitle_path_with_variant(
        self,
        file_path: str,
        source_lang: Any = "",
        output_mode: str = "bilingual",
        output_variant: str = "ai",
    ) -> str:
        variant = self._normalize_text(output_variant) or "ai"
        return f"{file_path}.{self.subtitle_lang_suffix(source_lang, output_mode)}.{variant}.srt"

    def prepare_output_path(
        self,
        file_path: str,
        source_lang: Any,
        output_mode: str,
        resolved_source: str,
        overwrite_policy: str,
        inherited_variant: str = "",
        inherited_output_path: str = "",
        video_file: str = "",
        media_meta: Any = None,
    ) -> Tuple[str, str]:
        policy = self._normalize_overwrite_policy(overwrite_policy)
        variant = self._normalize_text(inherited_variant)
        inherited_path = self._normalize_text(inherited_output_path)
        if inherited_path and policy == OverwritePolicy.BACKUP_REPLACE.value:
            return inherited_path, variant or "ai"
        if not variant and policy == OverwritePolicy.NEW_VARIANT.value:
            variant = self.variant_for_source(resolved_source)
        if not variant:
            variant = "ai"
        legacy_path = self.translated_subtitle_path_with_variant(file_path, source_lang, output_mode, variant)
        custom_path = self.render_custom_output_path(
            file_path,
            source_lang,
            output_mode,
            variant,
            resolved_source,
            video_file=video_file,
            media_meta=media_meta,
        )
        return custom_path or legacy_path, variant

    def _report_naming_error(self, template: str, error: Any) -> None:
        key = (template, str(error))
        if key in self._reported_naming_errors:
            return
        self._reported_naming_errors.add(key)
        callback = getattr(self._logger, "error", None) or getattr(self._logger, "warning", None)
        if callback:
            callback("[AutoSubv3] 自定义字幕命名模板渲染失败，已回退默认命名：%s", error)

    def render_custom_output_path(
        self,
        file_path: str,
        source_lang: Any,
        output_mode: str,
        variant: str,
        resolved_source: str,
        video_file: str = "",
        media_meta: Any = None,
    ) -> str:
        template = self._normalize_text(self._get_naming_template())
        if not template:
            return ""
        try:
            context = self._build_naming_context(
                file_path,
                source_lang,
                output_mode,
                variant,
                resolved_source,
                video_file=video_file,
                media_meta=media_meta,
            )
            rendered = render_template(template, context)
        except Exception as exc:
            self._report_naming_error(template, exc)
            return ""
        name = str(rendered or "").strip().strip('"').strip()
        if not name:
            self._report_naming_error(template, "渲染结果为空")
            return ""
        name = name.replace("/", "_").replace("\\", "_")
        name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name).strip()
        if not name or name in {".", ".."}:
            self._report_naming_error(template, "渲染结果不是有效文件名")
            return ""
        if not name.lower().endswith(".srt"):
            name = f"{name}.srt"
        base_name = name[:-4].strip(" ._")
        if not base_name or not any(ch.isalnum() for ch in base_name):
            self._report_naming_error(template, "渲染结果不是有效文件名")
            return ""
        directory = os.path.dirname(file_path)
        return os.path.join(directory, name) if directory else name

    def _build_naming_context(
        self,
        file_path: str,
        source_lang: Any,
        output_mode: str,
        variant: str,
        resolved_source: str,
        video_file: str = "",
        media_meta: Any = None,
    ) -> dict:
        raw_lang = self._normalize_text(source_lang)
        normalized_lang = raw_lang.lower().replace("_", "-")
        primary = normalized_lang.split("-")[0]
        lang_aliases = {
            "zh": "chi", "zho": "chi", "chi": "chi", "cmn": "chi", "cn": "chi",
            "ja": "jp", "jpn": "jp", "jp": "jp",
            "en": "eng", "eng": "eng",
            "ko": "kr", "kor": "kr", "kr": "kr",
        }
        lang_code = lang_aliases.get(primary) or lang_aliases.get(normalized_lang) or primary[:3] or "und"
        mode = "chinese_only" if str(output_mode or "").lower() == "chinese_only" else "bilingual"
        stem = os.path.basename(file_path or "")
        video_path = video_file or file_path
        try:
            context = build_media_context(video_path, media_meta)
        except Exception:
            context = {}
        directory = os.path.dirname(file_path or "")
        context.update(
            {
                "stem": stem,
                "video_stem": stem,
                "file_stem": stem,
                "file_name": os.path.basename(video_file) if video_file else stem,
                "file_path": file_path,
                "directory": directory,
                "folder_name": os.path.basename(directory) if directory else "",
                "lang": raw_lang,
                "source_lang": raw_lang,
                "source_code": lang_code,
                "source_lang_name": _LANG_CHINESE_NAMES.get(lang_code, raw_lang),
                "lang_name": _LANG_CHINESE_NAMES.get(lang_code, raw_lang),
                "lang_suffix": self.subtitle_lang_suffix(raw_lang, mode),
                "suffix": self.subtitle_lang_suffix(raw_lang, mode),
                "lang_label": self.emby_lang_label(raw_lang, mode),
                "output_mode": mode,
                "output_mode_name": "纯中文字幕" if mode == "chinese_only" else "双语字幕",
                "subtitle_mode": mode,
                "variant": self._normalize_text(variant) or "ai",
                "resolved_source": self._normalize_text(resolved_source),
                "ext": ".srt",
            }
        )
        context["media"] = dict(context)
        return context

    @staticmethod
    def backup_existing_file(path: str, suffix: str = ".mp-ai-bk") -> str:
        if not path or not os.path.exists(path):
            return ""
        backup_path = f"{path}{suffix}"
        if os.path.exists(backup_path):
            return backup_path
        shutil.copy2(path, backup_path)
        return backup_path

    def copy_source_asset(self, task_id: str, source_path: str, source_name: str = "") -> str:
        source = self._normalize_text(source_path)
        if not source:
            return ""
        src = Path(source)
        if not src.exists() or src.suffix.lower() != ".srt":
            raise ValueError("指定字幕文件不存在或不是 SRT")
        safe_name = self._normalize_text(source_name) or src.name
        safe_name = re.sub(r"[\\/:*?\"<>|]+", "_", safe_name)
        asset_dir = Path(self._get_data_path()) / "task_assets" / task_id
        asset_dir.mkdir(parents=True, exist_ok=True)
        dest = asset_dir / safe_name
        if dest.resolve() != src.resolve():
            shutil.copy2(src, dest)
        return str(dest)

    @staticmethod
    def external_subtitle_exists(video_file, prefer_langs=None, only_srt=False, strict=True):
        video_dir, video_name = os.path.split(video_file)
        video_name, video_ext = os.path.splitext(video_name)

        if prefer_langs and type(prefer_langs) == str:
            prefer_langs = [prefer_langs]

        metadata_flags = ["default", "forced", "foreign", "sdh", "cc", "hi", "机翻", "ai"]
        language_aliases = {
            "chs": "zh",
            "zhs": "zh",
            "zh-cn": "zh",
            "zh-hans": "zh",
            "chi": "zh",
            "zho": "zh",
            "cn": "zh",
            "eng": "en",
            "jp": "ja",
            "jpn": "ja",
            "kr": "ko",
            "kor": "ko",
        }
        if only_srt:
            subtitle_extensions = [".srt"]
        else:
            subtitle_extensions = [".srt", ".sub", ".ass", ".ssa", ".vtt"]

        def parse_props(props):
            parts = props.split(".")
            if len(parts) < 1:
                return None, []

            cur_subtitle_lang = None
            cur_metadata = []
            for i in range(len(parts) - 1, -1, -1):
                part = parts[i].strip()
                lower_part = part.lower()
                if lower_part in metadata_flags:
                    cur_metadata.append(lower_part)
                elif cur_subtitle_lang is None:
                    composite_langs = [
                        language_aliases.get(item.strip().lower()) or item.strip().lower()
                        for item in re.split(r"[&+]", lower_part)
                        if item.strip()
                    ]
                    if any(item == "zh" for item in composite_langs):
                        cur_subtitle_lang = "zh"
                        continue
                    normalized = language_aliases.get(lower_part)
                    if normalized:
                        cur_subtitle_lang = normalized
                        continue
                    try:
                        iso639.to_iso639_1(part)
                    except Exception:
                        continue
                    else:
                        cur_subtitle_lang = iso639.to_iso639_1(part)

            return cur_subtitle_lang, cur_metadata

        second_lang = None
        second_file = None
        for file in os.listdir(video_dir):
            if not file.startswith(video_name):
                continue

            _, ext = os.path.splitext(file)
            if ext.lower() not in subtitle_extensions:
                continue

            props_str = file[len(video_name) + 1: -len(ext)] if file.startswith(video_name + ".") else ""
            subtitle_lang, metadata = parse_props(props_str)

            if not subtitle_lang:
                continue

            if prefer_langs:
                if subtitle_lang in prefer_langs:
                    return True, subtitle_lang, file
                second_lang = subtitle_lang
                second_file = file
            else:
                return True, subtitle_lang, file
        if not strict and second_lang:
            return True, second_lang, second_file
        return False, None, None

    def target_subtitle_exists(self, video_file) -> bool:
        if self._translate_zh():
            prefer_langs = ['zh', 'chi', 'zh-CN', 'chs', 'zhs', 'zh-Hans', 'zhong', 'simp', 'cn']
            strict = True
        else:
            if self._translate_preference() == "english_first":
                prefer_langs = ['en', 'eng']
                strict = False
            elif self._translate_preference() == "english_only":
                prefer_langs = ['en', 'eng']
                strict = True
            else:
                prefer_langs = None
                strict = False

        exist, lang, _ = self.external_subtitle_exists(video_file, prefer_langs, strict=strict)
        if exist:
            return True

        video_meta = self._ffmpeg_factory().get_video_metadata(video_file)
        if not video_meta:
            return False
        ret, subtitle_index, subtitle_lang = self._get_video_prefer_subtitle(
            video_meta,
            prefer_lang=prefer_langs,
            only_srt=False,
        )
        if ret and subtitle_lang in prefer_langs:
            return True

        return False
