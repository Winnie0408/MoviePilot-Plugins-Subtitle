from __future__ import annotations

import importlib
import threading
import time
import types

import pytest

from test_autosubv3_cancel import load_plugin_module
from test_autosubv3_parallel_translation import ConcurrencyProbeOpenAi


@pytest.fixture(params=["v2", "v3"])
def module(request, monkeypatch):
    return load_plugin_module(monkeypatch, request.param)


def test_clean_text_keeps_numeric_subtitle_lines_and_strips_srt_index(module):
    prompt_module = importlib.import_module(module.__name__ + ".translate.prompt_builder")
    clean = prompt_module.clean_subtitle_text
    assert clean("1984") == "1984"
    assert clean("24\nhours") == "24\nhours"
    assert clean("24\n小时") == "24小时"
    assert clean("1\n00:00:01,000 --> 00:00:02,000\n你好") == "你好"
    assert clean("2\r\n00:00:02,000 --> 00:00:03,000\r\n1984") == "1984"


class EmptyBatchProbeOpenAi(ConcurrencyProbeOpenAi):
    def translate_batch_to_zh(self, texts, max_retries=3, system_prompt=None, user_prompt=None):
        if texts and texts[0].startswith("bad"):
            return True, ["有效译文"] + [""] * (len(texts) - 1)
        return super().translate_batch_to_zh(texts, max_retries, system_prompt, user_prompt)

    def translate_to_zh(self, text, context=None, max_retries=3, system_prompt=None, user_prompt=None):
        return True, f"单译：{text}"


def test_parallel_empty_batch_translation_falls_back_and_is_not_counted_success(module):
    logger = types.SimpleNamespace(
        info=lambda *a, **k: None,
        warning=lambda *a, **k: None,
        error=lambda *a, **k: None,
        debug=lambda *a, **k: None,
    )
    state = {"stats": module.TranslationService.initial_stats(), "output_mode": "bilingual"}
    saved = []
    subs = [types.SimpleNamespace(content="bad one"), types.SimpleNamespace(content="bad two")]
    probe = EmptyBatchProbeOpenAi(delay=0.01)
    service = module.TranslationService(
        logger,
        lambda _path: list(subs),
        lambda _path, items: saved.append([item.content for item in items]),
        lambda _lang: False,
        lambda _subs: False,
        lambda: None,
        lambda: probe,
        lambda: state["stats"],
        lambda: state["output_mode"],
        lambda value: state.__setitem__("output_mode", value),
        lambda: False,
        lambda: True,
        lambda: 2,
        lambda: 2,
        lambda: 1,
        lambda: 2,
        lambda: 0.3,
    )
    service.translate_zh_subtitle("en", "ep.srt", "dest.srt")
    assert state["stats"]["batch_fail"] == 1
    assert state["stats"]["line_fallback"] == 2
    assert state["stats"]["translated"] == 2
    assert "[翻译失败]" not in saved[0][0] and "[翻译失败]" not in saved[0][1]
    assert "单译" in saved[0][0]


def test_emby_language_label_supports_two_letter_codes(module):
    output = module.SubtitleOutputService
    assert output.emby_lang_label("fr", "bilingual") == "ChineseFrench"
    assert output.emby_lang_label("de", "bilingual") == "ChineseGerman"
    assert output.emby_lang_label("es", "bilingual") == "ChineseSpanish"
    assert output.emby_lang_label("fre", "bilingual") == "ChineseFrench"


def test_nfo_movie_name_and_release_year_fallback(module, tmp_path):
    media_module = importlib.import_module(module.__name__ + ".core.media_context")
    video = tmp_path / "Some.Movie.2024.mkv"
    video.write_bytes(b"")
    (tmp_path / "Some.Movie.2024.nfo").write_text(
        "<movie><name>某部电影</name><premiered>2024-05-01</premiered></movie>",
        encoding="utf-8",
    )
    meta = media_module.read_nfo_media_meta(str(video))
    assert meta["title"] == "某部电影"
    assert meta["year"] == "2024"
