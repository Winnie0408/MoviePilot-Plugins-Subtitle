import threading
import time
import random
import re
import json
from typing import List, Union, Tuple, Optional

import openai
import httpx
from cacheout import Cache

from .api_diagnostics import safe_api_url, sanitize_api_error
from .prompt_builder import (
    BATCH_OUTPUT_EXAMPLE,
    DEFAULT_BATCH_RULES,
    DEFAULT_BATCH_SYSTEM_PROMPT,
    DEFAULT_SINGLE_SYSTEM_PROMPT,
    clean_subtitle_text,
)

OpenAISessionCache = Cache(maxsize=100, ttl=3600, timer=time.time, default=None)


class OpenAi:
    _api_key: str = None
    _api_url: str = None
    _model: str = "inclusionAI/Ling-flash-2.0"

    def __init__(self, api_key: str = None, api_url: str = None, proxy: dict = None, model: str = None,
                 compatible: bool = False, logger=None, endpoint_name: str = ""):
        self._api_key = api_key
        self._api_url = api_url
        self._logger = logger
        self._endpoint_name = endpoint_name or "默认线路"
        self._error_state = threading.local()
        self._set_last_error("")
        base_url = self._api_url if compatible else self._api_url + "/v1"

        if proxy and proxy.get("https"):
            http_client = httpx.Client(proxies=proxy.get("https"))
            self.client = openai.OpenAI(api_key=self._api_key, base_url=base_url, http_client=http_client)
        else:
            self.client = openai.OpenAI(api_key=self._api_key, base_url=base_url)

        if model:
            self._model = model

    @staticmethod
    def __save_session(session_id: str, message: str):
        seasion = OpenAISessionCache.get(session_id)
        if seasion:
            seasion.append({"role": "assistant", "content": message})
            OpenAISessionCache.set(session_id, seasion)

    @staticmethod
    def __get_session(session_id: str, message: str) -> List[dict]:
        seasion = OpenAISessionCache.get(session_id)
        if seasion:
            seasion.append({"role": "user", "content": message})
        else:
            seasion = [
                {"role": "system", "content": "请在接下来的对话中请使用中文回复，并且内容尽可能详细。"},
                {"role": "user", "content": message}
            ]
            OpenAISessionCache.set(session_id, seasion)
        return seasion

    def __get_model(self, message: Union[str, List[dict]], system_hint: str = None, **kwargs):
        if not isinstance(message, list):
            if system_hint:
                message = [
                    {"role": "system", "content": system_hint},
                    {"role": "user", "content": message}
                ]
            else:
                message = [{"role": "user", "content": message}]
        return self.client.chat.completions.create(model=self._model, messages=message, **kwargs)

    @property
    def model(self) -> str:
        return self._model

    def _set_last_error(self, value) -> None:
        self._error_state.value = "" if value is None else str(value)

    @property
    def last_error(self) -> str:
        return getattr(self._error_state, "value", "")

    def _log(self, level: str, message: str, *args) -> None:
        callback = getattr(self._logger, level, None) if self._logger else None
        if callback:
            callback(message, *args)

    def list_models(self) -> List[str]:
        response = self.client.models.list()
        models = []
        for item in getattr(response, "data", []) or []:
            model_id = getattr(item, "id", None)
            if model_id:
                models.append(str(model_id))
        return sorted(set(models))

    def test_model(self) -> str:
        completion = self.__get_model(
            message="请回复 OK，用于测试模型是否可用。",
            temperature=0,
            max_tokens=8,
        )
        self._set_last_error("")
        return (completion.choices[0].message.content or "").strip()

    @staticmethod
    def __clear_session(session_id: str):
        if OpenAISessionCache.get(session_id):
            OpenAISessionCache.delete(session_id)

    @staticmethod
    def _clean_text(text: str) -> str:
        return clean_subtitle_text(text)

    @staticmethod
    def _clean_ai_response(text: str) -> str:
        text = (text or "").strip()
        text = text.replace("```json", "").replace("```", "").strip()
        # 贪婪正则：从第一个[到最后一个]（处理模型在JSON后多加解释文字）
        match = re.search(r'(\[.*\])', text, flags=re.S)
        if match:
            text = match.group(1).strip()
        # 清理尾部逗号（JSON规范不允许）
        text = text.replace(",]", "]").replace(",}", "}")
        return text

    @staticmethod
    def _validate_batch(input_batch: List[dict], output_batch: List[dict]) -> bool:
        if len(input_batch) != len(output_batch):
            return False
        ids1 = [x["id"] for x in input_batch]
        ids2 = [x.get("id") for x in output_batch]
        if ids1 != ids2:
            return False
        for item in output_batch:
            zh = item.get("zh")
            if not isinstance(zh, str) or not zh.strip():
                return False
        return True

    def translate_to_zh(self, text: str, context: str = None, max_retries: int = 3,
                        system_prompt: str = None, user_prompt: str = None):
        """单条翻译。

        未传入 system_prompt / user_prompt 时沿用内置 3.5.10 prompt；
        传入时由 TranslationService 根据自定义 Jinja2 模板渲染后的结果直接使用。
        """
        text = self._clean_text(text)
        context = self._clean_text(context) if context else None

        if not (system_prompt and str(system_prompt).strip()):
            system_prompt = DEFAULT_SINGLE_SYSTEM_PROMPT
        else:
            system_prompt = str(system_prompt)
        if user_prompt is not None and str(user_prompt).strip():
            user_prompt = str(user_prompt)
        else:
            user_prompt = f"翻译上下文：\n{context}\n\n需要翻译的内容：\n{text}" if context else f"请翻译：\n{text}"

        last_error = ""
        for attempt in range(max_retries + 1):
            try:
                completion = self.__get_model(
                    message=user_prompt,
                    system_hint=system_prompt,
                    temperature=0.2,
                    top_p=0.9
                )
                result = completion.choices[0].message.content.strip()
                result = self._clean_text(result)
                if not result.strip():
                    raise ValueError("AI 返回空译文")
                self._set_last_error("")
                return True, result
            except Exception as e:
                last_error = sanitize_api_error(e, self._api_key, self._api_url)
                self._set_last_error(last_error)
                if attempt < max_retries:
                    sleep_time = (2 ** attempt) + random.uniform(0.1, 0.9)
                    self._log(
                        "warning",
                        "[AutoSubv3] AI 单条翻译失败 endpoint=%s model=%s attempt=%s/%s error=%s，%.1f 秒后重试",
                        self._endpoint_name,
                        self._model,
                        attempt + 1,
                        max_retries + 1,
                        last_error,
                        sleep_time,
                    )
                    time.sleep(sleep_time)
                else:
                    self._log(
                        "error",
                        "[AutoSubv3] AI 单条翻译最终失败 endpoint=%s url=%s model=%s attempts=%s error=%s",
                        self._endpoint_name,
                        safe_api_url(self._api_url),
                        self._model,
                        max_retries + 1,
                        last_error,
                    )
                    return False, f"{last_error}"

    def translate_batch_to_zh(self, texts: List[str], max_retries: int = 3,
                              system_prompt: str = None, user_prompt: str = None) -> Tuple[bool, List[Optional[str]]]:
        """批量翻译：JSON结构化输出，按id校验，尽量避免串行

        input_batch 始终由 texts 构建用于数量和 id 校验；
        system_prompt / user_prompt 可由调用方根据自定义模板渲染后传入。
        """
        input_batch = []
        for idx, text in enumerate(texts, 1):
            input_batch.append({
                "id": idx,
                "text": self._clean_text(text)
            })

        if user_prompt is not None and str(user_prompt).strip():
            prompt = str(user_prompt)
        else:
            prompt = (
                f"{DEFAULT_BATCH_RULES}\n\n"
                f"输入：\n{json.dumps(input_batch, ensure_ascii=False)}\n\n"
                f"输出示例：\n{BATCH_OUTPUT_EXAMPLE}"
            )
        system_hint = (
            str(system_prompt)
            if system_prompt is not None and str(system_prompt).strip()
            else DEFAULT_BATCH_SYSTEM_PROMPT
        )

        last_error = ""
        for attempt in range(max_retries + 1):
            try:
                completion = self.__get_model(
                    message=prompt,
                    temperature=0,
                    top_p=1,
                    system_hint=system_hint
                )
                raw_text = completion.choices[0].message.content.strip()
                usage_info = getattr(completion, 'usage', None)
                usage_str = ""
                if usage_info:
                    usage_str = (f"[prompt_tokens={usage_info.prompt_tokens}, "
                                 f"completion_tokens={usage_info.completion_tokens}, "
                                 f"total_tokens={usage_info.total_tokens}]")

                clean_text = self._clean_ai_response(raw_text)

                # 诊断日志
                raw_len = len(raw_text)
                clean_len = len(clean_text)
                self._log(
                    "debug",
                    "[AutoSubv3] AI 批量响应 endpoint=%s model=%s attempt=%s raw_len=%s clean_len=%s %s raw_start=%s",
                    self._endpoint_name,
                    self._model,
                    attempt + 1,
                    raw_len,
                    clean_len,
                    usage_str,
                    raw_text[:60].replace(chr(10), " "),
                )

                # 尝试解析 JSON
                output_batch = None
                try:
                    output_batch = json.loads(clean_text)
                except json.JSONDecodeError as je:
                    import re
                    arr_match = re.search(r'\[\s*\{.*\}\s*\]', clean_text, flags=re.DOTALL)
                    if arr_match:
                        try:
                            output_batch = json.loads(arr_match.group(0))
                            self._log("debug", "[AutoSubv3] AI 批量响应 JSON 修复成功 endpoint=%s", self._endpoint_name)
                        except Exception:
                            pass
                    if output_batch is None:
                        raise ValueError(f"JSON解析失败: {je}")

                # 验证类型
                if not isinstance(output_batch, list):
                    raise ValueError(f"输出类型错误: {type(output_batch).__name__}，期望list")

                # 数量校验
                if len(output_batch) != len(input_batch):
                    raise ValueError(f"数量不匹配: 输入{len(input_batch)}条, 输出{len(output_batch)}条")

                # ID校验
                input_ids = [x["id"] for x in input_batch]
                output_ids = [x.get("id") for x in output_batch]
                if input_ids != output_ids:
                    raise ValueError(f"id不匹配: 输入={input_ids[:5]}... 输出={output_ids[:5]}...")

                # 空值校验
                empty_zh_ids = [x.get("id") for x in output_batch
                               if not isinstance(x.get("zh"), str) or not x.get("zh","").strip()]
                if empty_zh_ids:
                    raise ValueError(f"zh为空的id: {empty_zh_ids[:5]}")

                # 构建结果
                translations: List[Optional[str]] = [None] * len(texts)
                for item in output_batch:
                    idx = int(item["id"]) - 1
                    zh = self._clean_text(item["zh"])
                    if not zh.strip():
                        raise ValueError(f"清洗后译文为空: id={item.get('id')}")
                    if 0 <= idx < len(translations):
                        translations[idx] = zh
                if any(t is None or not str(t).strip() for t in translations):
                    raise ValueError("批量译文存在缺失条目")

                self._set_last_error("")
                self._log(
                    "debug",
                    "[AutoSubv3] AI 批量翻译成功 endpoint=%s model=%s count=%s %s",
                    self._endpoint_name,
                    self._model,
                    len(translations),
                    usage_str,
                )
                return True, translations

            except Exception as e:
                last_error = sanitize_api_error(e, self._api_key, self._api_url)
                self._set_last_error(last_error)
                if attempt < max_retries:
                    sleep_time = (2 ** attempt) + random.uniform(0.1, 0.9)
                    self._log(
                        "warning",
                        "[AutoSubv3] AI 批量翻译失败 endpoint=%s model=%s attempt=%s/%s error=%s，%.1f 秒后重试",
                        self._endpoint_name,
                        self._model,
                        attempt + 1,
                        max_retries + 1,
                        last_error,
                        sleep_time,
                    )
                    time.sleep(sleep_time)
                else:
                    self._log(
                        "error",
                        "[AutoSubv3] AI 批量翻译最终失败 endpoint=%s url=%s model=%s attempts=%s error=%s",
                        self._endpoint_name,
                        safe_api_url(self._api_url),
                        self._model,
                        max_retries + 1,
                        last_error,
                    )
                    return False, [None] * len(texts)
