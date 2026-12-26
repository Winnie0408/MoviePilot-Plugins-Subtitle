"""字幕翻译提示词构建与 Jinja2 模板渲染。

本模块只依赖标准库与 jinja2，不依赖 MoviePilot 内部模块，方便在 V2/V3 插件与单元测试中复用。
"""

from __future__ import annotations

import inspect
import json
import re
import threading
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

import jinja2
from jinja2 import TemplateError
from jinja2.exceptions import SecurityError
from jinja2.sandbox import ImmutableSandboxedEnvironment

try:  # Jinja2 >= 2.11
    from jinja2 import ChainableUndefined as _PromptUndefined
except ImportError:  # pragma: no cover - 兼容旧版本 Jinja2
    from jinja2 import Undefined as _PromptUndefined


DEFAULT_SINGLE_SYSTEM_PROMPT = """您是一位专业字幕翻译专家，请严格遵循以下规则：
1. 将原文精准翻译为简体中文，保持原文本意
2. 使用自然的口语化表达，符合中文观影习惯
3. 结合上下文语境，人物称谓、专业术语、情感语气在上下文中保持连贯
4. 按行翻译待译内容。翻译结果不要包括上下文。
5. 输出内容必须仅包括译文。不要输出任何开场白，解释说明或总结
6. 遇到英文脏话时请翻译成自然中文口语，不要保留英文单词"""

DEFAULT_BATCH_SYSTEM_PROMPT = "你是专业字幕翻译引擎"

BATCH_OUTPUT_EXAMPLE = """[
  {"id":1,"zh":"你好世界"}
]"""

DEFAULT_BATCH_RULES = """你是专业字幕翻译器。

规则：
1. 不得改变 id
2. 不得合并字幕
3. 不得新增字幕
4. 只翻译 text
5. 输出 JSON 数组
6. 输出数量必须与输入一致
7. 口语化，符合中文观影习惯"""


class PromptTemplateError(Exception):
    """自定义提示词模板语法或渲染错误。"""


class _PromptSandboxedEnvironment(ImmutableSandboxedEnvironment):
    """禁止通过字符串乘法、幂运算绕过模板内存限制的沙箱环境。"""

    intercepted_binops = frozenset(("*", "**"))

    def call_binop(self, context, operator, left, right):
        if operator in self.intercepted_binops:
            raise SecurityError(f"模板不允许使用运算符 {operator}")
        return super().call_binop(context, operator, left, right)


def _to_json_filter(value: Any, **kwargs) -> str:
    return json.dumps(value, ensure_ascii=False, **kwargs)


_ENVIRONMENT = _PromptSandboxedEnvironment(
    autoescape=False,
    undefined=_PromptUndefined,
    trim_blocks=False,
    lstrip_blocks=False,
    keep_trailing_newline=True,
)
_ENVIRONMENT.filters.setdefault("to_json", _to_json_filter)

_TEMPLATE_CACHE: Dict[str, Any] = {}
_TEMPLATE_CACHE_LOCK = threading.Lock()
_MAX_TEMPLATE_CACHE = 32


def _compile_template(source: str):
    with _TEMPLATE_CACHE_LOCK:
        cached = _TEMPLATE_CACHE.get(source)
    if cached is not None:
        return cached
    template = _ENVIRONMENT.from_string(source)
    with _TEMPLATE_CACHE_LOCK:
        if len(_TEMPLATE_CACHE) >= _MAX_TEMPLATE_CACHE:
            _TEMPLATE_CACHE.clear()
        _TEMPLATE_CACHE[source] = template
    return template


def validate_prompt_template(source: Any) -> Optional[str]:
    """校验 Jinja2 模板语法；合法返回 None，否则返回错误文本。"""
    text = str(source or "")
    if not text.strip():
        return None
    try:
        _compile_template(text)
    except (TemplateError, SecurityError) as exc:
        return str(exc)
    except Exception as exc:  # pragma: no cover - 防御异常类型
        return str(exc)
    return None


def render_template(source: Any, context: Mapping[str, Any]) -> str:
    """使用与提示词相同的 Jinja2 沙箱环境渲染模板；语法/安全错误会向上抛出。"""
    template = _compile_template(str(source or ""))
    return template.render(**dict(context or {}))


def clean_subtitle_text(text: Any) -> str:
    """清洗字幕文本。

    仅删除紧邻 SRT 时间轴前的序号行，保留纯数字字幕内容（如 "1984"、"24"），
    避免字幕正文被误删导致模型收到空文本。
    """
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(
        r'(?m)^\s*\d+\s*\n(?=\s*\d{2}:\d{2}:\d{2},\d{3}\s*-->\s*\d{2}:\d{2}:\d{2},\d{3})',
        '',
        text,
    )
    text = re.sub(r'\d{2}:\d{2}:\d{2},\d{3}\s*-->\s*\d{2}:\d{2}:\d{2},\d{3}', '', text)
    text = re.sub(r'([\u4e00-\u9fff])\s+([\u4e00-\u9fff])', r'\1\2', text)
    text = re.sub(r'([\u4e00-\u9fff])\s+([a-zA-Z0-9])', r'\1\2', text)
    text = re.sub(r'([a-zA-Z0-9])\s+([\u4e00-\u9fff])', r'\1\2', text)
    text = re.sub(r'\s+\n', '\n', text)
    lines = [line.strip() for line in text.split('\n')]
    return '\n'.join(line for line in lines if line)


def extract_translation_text(value: Any) -> str:
    """单条翻译结果兜底：若模型受批量提示词影响返回了 JSON（[{"id":1,"zh":"..."}]），提取其中的译文。"""
    text = str(value or "").strip()
    if not text:
        return text
    cleaned = text
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    if not cleaned or cleaned[0] not in "[{":
        return text
    try:
        data = json.loads(cleaned)
    except (TypeError, ValueError):
        return text
    translations = []
    if isinstance(data, dict):
        zh = data.get("zh")
        if isinstance(zh, str) and zh.strip():
            return zh.strip()
        return text
    if isinstance(data, list) and data:
        for item in data:
            zh = item.get("zh") if isinstance(item, dict) else None
            if not isinstance(zh, str) or not zh.strip():
                return text
            translations.append(zh.strip())
        return "\n".join(translations)
    return text


def filter_call_kwargs(func: Any, kwargs: Mapping[str, Any]) -> Dict[str, Any]:
    """按目标函数签名过滤关键字参数，兼容旧版客户端/测试替身的方法签名。"""
    if not kwargs:
        return {}
    try:
        signature = inspect.signature(func)
    except (TypeError, ValueError):
        return {}
    parameters = signature.parameters
    if any(param.kind == inspect.Parameter.VAR_KEYWORD for param in parameters.values()):
        return dict(kwargs)
    return {
        key: value
        for key, value in kwargs.items()
        if key in parameters and parameters[key].kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        )
    }


class PromptBuilder:
    """根据配置的自定义模板与内置默认提示词生成最终 system / user 消息。

    - 自定义系统提示词：留空使用各模式内置默认系统提示词；
    - 自定义用户提示词：留空按模式自动组装（单条=上下文+待译文本；批量=JSON 输入+输出示例）；
    - 自定义模板语法/渲染错误或渲染结果为空时记录一次日志并回退到内置默认提示词，避免任务整体失败。
    """

    def __init__(
        self,
        system_template_getter: Optional[Callable[[], Any]] = None,
        user_template_getter: Optional[Callable[[], Any]] = None,
        logger: Any = None,
    ) -> None:
        self._system_template_getter = system_template_getter or (lambda: "")
        self._user_template_getter = user_template_getter or (lambda: "")
        self._logger = logger
        self._reported_errors: set = set()
        self._reported_lock = threading.Lock()

    def validate_templates(self) -> Tuple[Optional[str], Optional[str]]:
        """校验当前配置的两个模板，返回 (系统模板错误, 用户模板错误)。"""
        system_error = validate_prompt_template(self._read_template(self._system_template_getter))
        user_error = validate_prompt_template(self._read_template(self._user_template_getter))
        return system_error, user_error

    def build(self, mode: str, variables: Optional[Mapping[str, Any]] = None) -> Tuple[str, str]:
        """生成 (system_prompt, user_prompt)。mode 为 'batch' 或 'single'。"""
        normalized_mode = "batch" if str(mode or "").lower() == "batch" else "single"
        context = dict(variables or {})
        context["mode"] = normalized_mode

        custom_system = self._read_template(self._system_template_getter)
        custom_user = self._read_template(self._user_template_getter)

        system_customized = False
        if custom_system.strip():
            rendered_system = self._try_render(custom_system, context, "系统提示词")
            if rendered_system is not None:
                system_prompt = rendered_system
                system_customized = True
            else:
                system_prompt = self._default_system(normalized_mode)
        else:
            system_prompt = self._default_system(normalized_mode)

        if custom_user.strip():
            rendered_user = self._try_render(custom_user, context, "用户提示词")
            user_prompt = (
                rendered_user
                if rendered_user is not None
                else self._default_user(normalized_mode, context, system_customized)
            )
        else:
            user_prompt = self._default_user(normalized_mode, context, system_customized)

        return system_prompt, user_prompt

    @staticmethod
    def _read_template(getter: Callable[[], Any]) -> str:
        try:
            value = getter()
        except Exception:
            return ""
        if value is None:
            return ""
        return str(value)

    def _try_render(self, source: str, context: Mapping[str, Any], label: str) -> Optional[str]:
        try:
            template = _compile_template(source)
            rendered = template.render(**dict(context))
        except (TemplateError, SecurityError) as exc:
            self._report_once(source, label, str(exc))
            return None
        except Exception as exc:
            self._report_once(source, label, str(exc))
            return None
        rendered = rendered.strip()
        if not rendered:
            self._report_once(source, label, "渲染结果为空")
            return None
        return rendered

    def _report_once(self, source: str, label: str, error: str) -> None:
        key = (label, source, error)
        with self._reported_lock:
            if key in self._reported_errors:
                return
            self._reported_errors.add(key)
        callback = getattr(self._logger, "error", None) if self._logger else None
        if callback:
            callback(
                "[AutoSubv3] 自定义%s渲染失败，已回退内置默认提示词：%s",
                label,
                error,
            )

    @staticmethod
    def _default_system(mode: str) -> str:
        return DEFAULT_BATCH_SYSTEM_PROMPT if mode == "batch" else DEFAULT_SINGLE_SYSTEM_PROMPT

    @staticmethod
    def _default_user(mode: str, context: Mapping[str, Any], system_customized: bool) -> str:
        if mode == "batch":
            items = context.get("items") or []
            items_json = context.get("items_json")
            if not items_json:
                items_json = json.dumps(items, ensure_ascii=False)
            if system_customized:
                return (
                    "输入：\n"
                    f"{items_json}\n\n"
                    "输出要求：只输出 JSON 数组，不要输出解释或 Markdown 代码块；"
                    "数组长度必须与输入一致，每项保持原 id，格式示例：\n"
                    f"{BATCH_OUTPUT_EXAMPLE}"
                )
            return (
                f"{DEFAULT_BATCH_RULES}\n\n"
                f"输入：\n{items_json}\n\n"
                f"输出示例：\n{BATCH_OUTPUT_EXAMPLE}"
            )

        text = str(context.get("text") or "")
        context_text = str(context.get("context") or "")
        if context_text:
            return f"翻译上下文：\n{context_text}\n\n需要翻译的内容：\n{text}"
        return f"请翻译：\n{text}"