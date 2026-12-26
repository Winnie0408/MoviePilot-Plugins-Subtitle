from __future__ import annotations

import json
import sys
import types

import pytest

from test_autosubv3_cancel import load_plugin_module, make_plugin


class CollectingLogger:
    def __init__(self):
        self.errors = []
        self.warnings = []
        self.infos = []

    def error(self, *args):
        self.errors.append(args)

    def warning(self, *args):
        self.warnings.append(args)

    def info(self, *args):
        self.infos.append(args)

    def debug(self, *args):
        pass


class DummyOpenAi:
    def __init__(self, batch_result=None, single_results=None):
        self.last_error = ""
        self.single_calls = []
        self.batch_calls = []
        self.batch_result = batch_result
        self.single_results = list(single_results or [])

    def translate_to_zh(self, text, context=None, max_retries=3, system_prompt=None, user_prompt=None):
        self.single_calls.append(
            {
                "text": text,
                "context": context,
                "max_retries": max_retries,
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
            }
        )
        if self.single_results:
            return self.single_results.pop(0)
        return True, "译文"

    def translate_batch_to_zh(self, texts, max_retries=3, system_prompt=None, user_prompt=None):
        self.batch_calls.append(
            {
                "texts": list(texts),
                "max_retries": max_retries,
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
            }
        )
        if self.batch_result is not None:
            result = self.batch_result
            if callable(result):
                return result(texts)
            return result
        return True, [f"译{text}" for text in texts]


@pytest.fixture(params=["v2", "v3"])
def plugin_env(request, monkeypatch):
    module = load_plugin_module(monkeypatch, request.param)
    prompt_builder_module = sys.modules[f"{module.__name__}.translate.prompt_builder"]
    media_context_module = sys.modules[f"{module.__name__}.core.media_context"]
    return module, prompt_builder_module, media_context_module


def make_translation_service(module, prompt_builder, openai, *, logger=None, enable_batch=True):
    logger = logger or CollectingLogger()
    state = {
        "output_mode": "chinese_only",
        "stats": module.TranslationService.initial_stats(),
    }
    saved = []
    service = module.TranslationService(
        logger,
        lambda _path: [types.SimpleNamespace(content="Hello world"), types.SimpleNamespace(content="Second line")],
        lambda _path, items: saved.append([item.content for item in items]),
        lambda _lang: False,
        lambda _subs: False,
        lambda: None,
        lambda: openai,
        lambda: state["stats"],
        lambda: state["output_mode"],
        lambda value: state.__setitem__("output_mode", value),
        lambda: False,
        lambda: enable_batch,
        lambda: 2,
        lambda: 1,
        lambda: 1,
        lambda: 2,
        lambda: 0.3,
        prompt_builder=prompt_builder,
    )
    return service, logger, state, saved


def media_context_for(media_context_module):
    return media_context_module.build_media_context(
        "/media/剧集/[SubGroup] 请回答1988.2015.S01E02.1080p.WEB-DL.H265.DDP5.1-GROUP.mkv",
        {
            "mediainfo": {
                "title": "请回答1988",
                "en_title": "Reply 1988",
                "year": "2015",
                "type": "电视剧",
                "tmdb_id": 63639,
                "vote_average": 9.1,
                "overview": "双门洞五家人的故事",
                "genres": [{"name": "剧情"}, {"name": "喜剧"}],
                "actors": [{"name": "李惠利"}, {"name": "朴宝剑"}],
            },
            "meta": {"begin_season": 1, "begin_episode": 2},
        },
    )


def test_default_prompts_keep_legacy_text(plugin_env):
    _, prompt_builder, _ = plugin_env
    builder = prompt_builder.PromptBuilder()

    system_prompt, user_prompt = builder.build("single", {"text": "Hello", "context": "Prev"})
    assert system_prompt.startswith("您是一位专业字幕翻译专家")
    assert "遇到英文脏话时请翻译成自然中文口语" in system_prompt
    assert user_prompt == "翻译上下文：\nPrev\n\n需要翻译的内容：\nHello"

    system_prompt, user_prompt = builder.build("single", {"text": "Hello", "context": ""})
    assert user_prompt == "请翻译：\nHello"

    items = [{"id": 1, "text": "Hello"}]
    system_prompt, user_prompt = builder.build("batch", {"items": items, "items_json": json.dumps(items, ensure_ascii=False)})
    assert system_prompt == "你是专业字幕翻译引擎"
    assert user_prompt.startswith("你是专业字幕翻译器。\n\n规则：\n1. 不得改变 id")
    assert '输入：\n[{"id": 1, "text": "Hello"}]' in user_prompt
    assert '输出示例：\n[\n  {"id":1,"zh":"你好世界"}\n]' in user_prompt


def test_custom_system_prompt_uses_media_variables_and_batch_data_wrapper(plugin_env):
    module, prompt_builder, media_context_module = plugin_env
    media_context = media_context_for(media_context_module)
    assert media_context["title"] == "请回答1988"
    assert media_context["season_episode"] == "S01E02"
    assert media_context["resolution"] == "1080p"
    assert media_context["source"] == "WEB-DL"
    assert media_context["video_codec"] == "H.265" or media_context["video_codec"] == "H265"
    assert media_context["audio_codec"] == "DDP"
    assert media_context["release_group"] == "GROUP"
    assert media_context["tmdbid"] == "63639"
    assert media_context["genres"] == "剧情 / 喜剧"

    template = (
        "翻译《{{ title }}》{% if year %}（{{ year }}）{% endif %} {{ season_episode }} "
        "模式={{ mode }} 识别={{ tmdbid }} 分辨率={{ resolution }} 源={{ source }} 简介={{ overview }}"
        "{% if media.en_title %} 英文={{ media.en_title }}{% endif %}"
    )
    builder = prompt_builder.PromptBuilder(lambda: template)
    openai = DummyOpenAi()
    service, logger, _, saved = make_translation_service(module, builder, openai)
    service.translate_zh_subtitle("en", "ep.srt", "dest.srt", prompt_context=media_context)

    assert len(openai.batch_calls) == 1
    call = openai.batch_calls[0]
    assert call["system_prompt"] == "翻译《请回答1988》（2015） S01E02 模式=batch 识别=63639 分辨率=1080p 源=WEB-DL 简介=双门洞五家人的故事 英文=Reply 1988"
    assert "你是专业字幕翻译器" not in call["user_prompt"]
    assert '{"id": 1, "text": "Hello world"}' in call["user_prompt"]
    assert '{"id": 2, "text": "Second line"}' in call["user_prompt"]
    assert '{"id":1,"zh":"你好世界"}' in call["user_prompt"]
    assert logger.errors == []


def test_custom_user_prompt_renders_single_and_batch_variables(plugin_env):
    module, prompt_builder, media_context_module = plugin_env
    media_context = media_context_for(media_context_module)
    system_template = "系统：{{ title }} [{{ mode }}]"
    user_template = (
        "{% if mode == 'batch' %}批量 {{ batch_size }} 条 {{ title }}：\n"
        "{% for item in items %}{{ item.id }}: {{ item.text }}\n{% endfor %}"
        "原始JSON={{ items_json }}"
        "{% else %}单条 {{ title }}：{{ text }} | 上文：{{ context }} | 语言：{{ source_lang_name }}{% endif %}"
    )
    builder = prompt_builder.PromptBuilder(lambda: system_template, lambda: user_template)
    openai = DummyOpenAi()
    service, _, _, saved = make_translation_service(module, builder, openai)
    service.translate_zh_subtitle("en", "ep.srt", "dest.srt", prompt_context=media_context)

    batch_call = openai.batch_calls[0]
    assert batch_call["system_prompt"] == "系统：请回答1988 [batch]"
    assert "批量 2 条 请回答1988：" in batch_call["user_prompt"]
    assert "1: Hello world" in batch_call["user_prompt"]
    assert "2: Second line" in batch_call["user_prompt"]
    assert '原始JSON=[{"id": 1, "text": "Hello world"}, {"id": 2, "text": "Second line"}]' in batch_call["user_prompt"]

    openai2 = DummyOpenAi()
    service2, _, _, saved2 = make_translation_service(module, builder, openai2, enable_batch=False)
    service2.translate_zh_subtitle("en", "ep.srt", "dest.srt", prompt_context=media_context)
    assert openai2.single_calls[0]["system_prompt"] == "系统：请回答1988 [single]"
    assert openai2.single_calls[0]["user_prompt"] == "单条 请回答1988：Hello world | 上文：[待译]Hello world | 语言：英语"


def test_custom_prompt_syntax_error_falls_back_to_default_and_logs(plugin_env):
    module, prompt_builder, media_context_module = plugin_env
    media_context = media_context_for(media_context_module)
    logger = CollectingLogger()
    builder = prompt_builder.PromptBuilder(lambda: "{% if %}", logger=logger)
    assert prompt_builder.validate_prompt_template("{% if %}") is not None
    assert prompt_builder.validate_prompt_template("{{ title }}") is None

    openai = DummyOpenAi()
    service, _, _, saved = make_translation_service(module, builder, openai, logger=logger)
    service.translate_zh_subtitle("en", "ep.srt", "dest.srt", prompt_context=media_context)

    call = openai.batch_calls[0]
    assert call["system_prompt"] == "你是专业字幕翻译引擎"
    assert call["user_prompt"].startswith("你是专业字幕翻译器。")
    assert any("回退内置默认提示词" in str(item) for item in logger.errors)


def test_custom_prompt_security_error_blocks_multiplication_and_falls_back(plugin_env):
    _, prompt_builder, _ = plugin_env
    logger = CollectingLogger()
    builder = prompt_builder.PromptBuilder(lambda: "{{ 'x' * 100000 }}", logger=logger)
    system_prompt, user_prompt = builder.build("single", {"text": "Hi", "context": ""})
    assert system_prompt.startswith("您是一位专业字幕翻译专家")
    assert user_prompt == "请翻译：\nHi"
    assert any("回退内置默认提示词" in str(item) for item in logger.errors)


def test_batch_fallback_extracts_translation_from_json_single_response(plugin_env):
    module, prompt_builder, media_context_module = plugin_env
    media_context = media_context_for(media_context_module)
    builder = prompt_builder.PromptBuilder(lambda: "你是专业字幕翻译，仅输出 JSON 数组 {{ title }}")
    openai = DummyOpenAi(
        batch_result=(False, [None, None]),
        single_results=[
            (True, '[{"id":1,"zh":"你好世界"}]'),
            (True, '{"id":1,"zh":"第二行"}'),
        ],
    )
    service, _, _, saved = make_translation_service(module, builder, openai)
    service.translate_zh_subtitle("en", "ep.srt", "dest.srt", prompt_context=media_context)

    assert openai.batch_calls[0]["system_prompt"] == "你是专业字幕翻译，仅输出 JSON 数组 请回答1988"
    assert openai.single_calls[0]["system_prompt"] == "你是专业字幕翻译，仅输出 JSON 数组 请回答1988"
    assert openai.single_calls[0]["user_prompt"] == "翻译上下文：\n[待译]Hello world\n\n需要翻译的内容：\nHello world"
    assert saved == [["你好世界", "第二行"]]
    assert prompt_builder.extract_translation_text('[{"id":1,"zh":"你好世界"}]') == "你好世界"
    assert prompt_builder.extract_translation_text("普通字幕 [123] 文本") == "普通字幕 [123] 文本"


def test_task_media_meta_persists_and_transfer_event_captures_it(monkeypatch, tmp_path):
    module = load_plugin_module(monkeypatch, "v3")
    plugin = make_plugin(module)
    plugin.get_data_path = lambda: tmp_path
    plugin._listen_transfer_event = True
    plugin._generation_mode = module.GenerationMode.MONITOR.value
    plugin._subtitlemanualupload_auto_transfer_enabled = lambda: False
    video = tmp_path / "episode.mkv"
    video.touch()
    event = types.SimpleNamespace(
        event_data={
            "transferinfo": {"file_list_new": [str(video)]},
            "mediainfo": types.SimpleNamespace(
                title="请回答1988",
                year="2015",
                type="电视剧",
                tmdb_id=63639,
                genres=[types.SimpleNamespace(name="剧情")],
                actors=["李惠利"],
            ),
            "meta": {"begin_season": 1, "begin_episode": 2, "resource_pix": "1080p"},
        }
    )
    plugin.listen_transfer_complete(event)
    task = next(iter(plugin._tasks.values()))
    assert task.media_meta["title"] == "请回答1988"
    assert task.media_meta["season"] == 1
    assert task.media_meta["episode"] == 2
    assert task.media_meta["tmdb_id"] == "63639"
    restored = plugin.load_tasks()[task.task_id]
    assert restored.media_meta == task.media_meta