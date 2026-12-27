"""任务级临时参数归一化。

这些参数只保存在单条任务记录里，执行该任务时通过线程本地上下文临时覆盖全局配置，
不会修改插件的全局设置，也不会影响队列中的其他任务。
"""

from typing import Any, Dict, Optional

from .config_schema import normalize_text


TASK_OVERRIDE_BOOL_KEYS = (
    "translate_zh",
    "skip_chinese",
    "whisper_only",
    "enable_asr",
    "auto_detect_language",
    "keep_temp_subtitle",
)

WHISPER_MODEL_VALUES = (
    "tiny",
    "base",
    "small",
    "medium",
    "large-v3",
    "deepdml/faster-whisper-large-v3-turbo-ct2",
)

TASK_OVERRIDE_ENUM_VALUES = {
    "translate_preference": ("english_only", "english_first", "origin_first"),
    "faster_whisper_model": WHISPER_MODEL_VALUES,
    "subtitle_output_mode": ("bilingual", "chinese_only"),
}

_INHERIT_TEXT_VALUES = {"", "inherit", "global", "default", "none", "null"}
_TRUE_TEXT_VALUES = {"1", "true", "yes", "on", "是", "开启", "启用"}
_FALSE_TEXT_VALUES = {"0", "false", "no", "off", "否", "关闭", "禁用"}


def _is_inherit_value(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and value.strip().lower() in _INHERIT_TEXT_VALUES:
        return True
    return False


def _parse_override_bool(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = normalize_text(value).lower()
    if text in _TRUE_TEXT_VALUES:
        return True
    if text in _FALSE_TEXT_VALUES:
        return False
    return None


def normalize_task_overrides(raw: Any) -> Dict[str, Any]:
    """只保留受支持的临时参数；空值、继承标记和无法识别的值会被移除。"""
    if not isinstance(raw, dict):
        return {}
    normalized: Dict[str, Any] = {}
    for key in TASK_OVERRIDE_BOOL_KEYS:
        if key not in raw:
            continue
        value = raw.get(key)
        if _is_inherit_value(value):
            continue
        parsed = _parse_override_bool(value)
        if parsed is not None:
            normalized[key] = parsed
    for key, allowed_values in TASK_OVERRIDE_ENUM_VALUES.items():
        if key not in raw:
            continue
        value = raw.get(key)
        if _is_inherit_value(value):
            continue
        text = normalize_text(value)
        if text in allowed_values:
            normalized[key] = text
    return normalized