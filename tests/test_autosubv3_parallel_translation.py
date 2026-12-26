from __future__ import annotations

import threading
import time
import types

import pytest

from test_autosubv3_cancel import load_plugin_module


class ConcurrencyProbeOpenAi:
    def __init__(self, delay=0.15):
        self.delay = delay
        self.active = 0
        self.max_active = 0
        self.calls = []
        self.last_error = ""
        self._lock = threading.Lock()

    def translate_batch_to_zh(self, texts, max_retries=3, system_prompt=None, user_prompt=None):
        with self._lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            self.calls.append((list(texts), system_prompt, user_prompt))
        try:
            time.sleep(self.delay)
            return True, [f"译：{text}" for text in texts]
        finally:
            with self._lock:
                self.active -= 1

    def translate_to_zh(self, text, context=None, max_retries=3, system_prompt=None, user_prompt=None):
        return True, f"单译：{text}"


@pytest.fixture(params=["v2", "v3"])
def module(request, monkeypatch):
    return load_plugin_module(monkeypatch, request.param)


def test_parallel_batch_translation_is_concurrent_with_custom_prompts(module):
    logger = types.SimpleNamespace(
        info=lambda *a, **k: None,
        warning=lambda *a, **k: None,
        error=lambda *a, **k: None,
        debug=lambda *a, **k: None,
    )
    state = {
        "stats": module.TranslationService.initial_stats(),
        "output_mode": "bilingual",
    }
    saved = []
    subs = [types.SimpleNamespace(content=f"line-{idx}") for idx in range(1, 13)]
    probe = ConcurrencyProbeOpenAi(delay=0.2)

    prompt_builder = module.PromptBuilder(
        lambda: "SYSTEM {{ mode }} {{ title }}",
        lambda: "USER BATCH {{ items_json }}",
        logger=logger,
    )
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
        lambda: 3,   # batch_size
        lambda: 4,   # workers
        lambda: 1,
        lambda: 2,
        lambda: 0.3,
        prompt_builder=prompt_builder,
    )

    started = time.time()
    service.translate_zh_subtitle("en", "ep.srt", "dest.srt", prompt_context={"title": "Harry Potter"})
    elapsed = time.time() - started

    assert len(saved) == 1 and len(saved[0]) == 12
    assert len(probe.calls) == 4
    assert probe.max_active >= 2, f"expected concurrent batch calls, got max_active={probe.max_active}"
    assert elapsed < 0.7, f"batch translation appears serial, elapsed={elapsed:.2f}s"
    assert state["stats"]["batch_success"] == 4
    assert state["stats"]["failed"] == 0
    assert all(call[1] == "SYSTEM batch Harry Potter" for call in probe.calls)
    assert "items_json" not in probe.calls[0][2] and "USER BATCH [{" in probe.calls[0][2]

def test_parallel_prompt_rendering_runs_before_workers_and_stats_are_exact(module):
    logger = types.SimpleNamespace(
        info=lambda *a, **k: None,
        warning=lambda *a, **k: None,
        error=lambda *a, **k: None,
        debug=lambda *a, **k: None,
    )
    state = {
        "stats": module.TranslationService.initial_stats(),
        "output_mode": "bilingual",
    }
    saved = []
    subs = [types.SimpleNamespace(content=f"line-{idx}") for idx in range(1, 49)]
    probe = ConcurrencyProbeOpenAi(delay=0.05)
    render_threads = []
    main_thread_name = threading.current_thread().name

    def record_system():
        render_threads.append(threading.current_thread().name)
        return "SYSTEM {{ mode }}"

    def record_user():
        render_threads.append(threading.current_thread().name)
        return "USER {{ items_json }}"

    prompt_builder = module.PromptBuilder(record_system, record_user, logger=logger)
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
        lambda: 3,   # 16 batches
        lambda: 8,   # workers
        lambda: 1,
        lambda: 2,
        lambda: 0.3,
        prompt_builder=prompt_builder,
    )

    started = time.time()
    service.translate_zh_subtitle("en", "ep.srt", "dest.srt", prompt_context={"title": "Harry Potter"})
    elapsed = time.time() - started

    assert len(saved) == 1 and len(saved[0]) == 48
    assert probe.max_active >= 2
    assert elapsed < 0.5, f"16 batches should finish in ~2 waves, elapsed={elapsed:.2f}s"
    assert state["stats"]["batch_success"] == 16
    assert state["stats"]["batch_fail"] == 0
    assert state["stats"]["line_fallback"] == 48
    assert state["stats"]["translated"] == 48
    assert state["stats"]["failed"] == 0
    assert render_threads and all(name == main_thread_name for name in render_threads)
