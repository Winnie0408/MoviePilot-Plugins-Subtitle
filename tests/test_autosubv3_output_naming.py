from __future__ import annotations

from pathlib import Path

import pytest

from test_autosubv3_cancel import load_plugin_module, make_plugin


@pytest.fixture(params=["v2", "v3"])
def plugin_env(request, monkeypatch):
    module = load_plugin_module(monkeypatch, request.param)
    plugin = make_plugin(module)
    return module, plugin


def prepare(plugin, module, base, *, lang="en", mode="bilingual", source="asr", policy="skip", **kwargs):
    return plugin._prepare_output_path(
        str(base),
        lang,
        mode,
        source,
        policy,
        **kwargs,
    )


def test_emby_language_labels(plugin_env):
    module, _ = plugin_env
    output = module.SubtitleOutputService
    assert output.emby_lang_label("en", "bilingual") == "ChineseEnglish"
    assert output.emby_lang_label("en", "chinese_only") == "Chinese"
    assert output.emby_lang_label("ja", "bilingual") == "ChineseJapanese"
    assert output.emby_lang_label("ko", "bilingual") == "ChineseKorean"
    assert output.emby_lang_label("zh", "bilingual") == "Chinese"
    assert output.emby_lang_label("", "bilingual") == "Chinese"


def test_custom_naming_emby_examples(plugin_env, tmp_path):
    module, plugin = plugin_env
    base = tmp_path / "Harry Potter.S01E01.WEB-DL HDR DV.2160P.H265.DDP 5.1 ATMOS-FLUX"

    plugin._subtitle_naming_template = "{{ stem }}.Chinese (AI).srt"
    path, variant = prepare(plugin, module, base)
    assert path == f"{base}.Chinese (AI).srt"
    assert variant == "ai"

    plugin._subtitle_naming_template = "{{ stem }}.{{ lang_label }}.srt"
    assert prepare(plugin, module, base, lang="en", mode="bilingual")[0] == f"{base}.ChineseEnglish.srt"
    assert prepare(plugin, module, base, lang="ja", mode="bilingual")[0] == f"{base}.ChineseJapanese.srt"
    assert prepare(plugin, module, base, lang="en", mode="chinese_only")[0] == f"{base}.Chinese.srt"

    # 不写 .srt 自动补全；非法路径字符替换为下划线
    plugin._subtitle_naming_template = "{{ stem }}.Chinese ({{ variant }}:备注/测试)"
    path, variant = prepare(plugin, module, base, source="embedded", policy="new_variant")
    assert variant == "aiembedded"
    assert path == f"{base}.Chinese (aiembedded_备注_测试).srt"


def test_custom_naming_uses_media_metadata_and_legacy_suffix(plugin_env, tmp_path):
    module, plugin = plugin_env
    base = tmp_path / "episode"
    video = tmp_path / "请回答1988.S01E02.1080p.WEB-DL.H265.mkv"
    video.write_bytes(b"video")
    media_meta = {
        "mediainfo": {"title": "请回答1988", "en_title": "Reply 1988", "year": "2015", "tmdb_id": 63639},
        "meta": {"begin_season": 1, "begin_episode": 2},
    }
    plugin._subtitle_naming_template = "{{ title }}{% if year %} ({{ year }}){% endif %}.{{ lang_label }} ({{ lang_suffix }}).srt"
    path, _ = prepare(
        plugin,
        module,
        tmp_path / "请回答1988.S01E02.1080p.WEB-DL.H265",
        lang="en",
        mode="bilingual",
        video_file=str(video),
        media_meta=media_meta,
    )
    assert path == str(tmp_path / "请回答1988 (2015).ChineseEnglish (chi&eng).srt")
    assert "media.title" not in path

    plugin._subtitle_naming_template = "{{ media.title }} - {{ media.season_episode }}.{{ lang_label }}.srt"
    path, _ = prepare(
        plugin,
        module,
        tmp_path / "请回答1988.S01E02.1080p.WEB-DL.H265",
        lang="en",
        video_file=str(video),
        media_meta=media_meta,
    )
    assert path == str(tmp_path / "请回答1988 - S01E02.ChineseEnglish.srt")


def test_custom_naming_invalid_template_or_illegal_filename_falls_back(plugin_env, tmp_path, monkeypatch):
    module, plugin = plugin_env
    base = tmp_path / "Movie"
    errors = []
    monkeypatch.setattr(module.logger, "error", lambda *args, **kwargs: errors.append(args), raising=False)
    legacy = f"{base}.chi&eng.ai.srt"

    plugin._subtitle_naming_template = "{% if %}"
    path, variant = prepare(plugin, module, base)
    assert (path, variant) == (legacy, "ai")
    assert any("回退默认命名" in str(item) for item in errors)

    errors.clear()
    plugin._subtitle_naming_template = "   "
    for blank in ("", "   ", ".srt", "..."):
        plugin._subtitle_naming_template = blank if blank != ".srt" else "{{ '' }}.srt"
        assert prepare(plugin, module, base)[0] == legacy
    plugin._subtitle_naming_template = "{{ 'x' * 100000 }}"
    assert prepare(plugin, module, base)[0] == legacy

    # 默认空模板完全保持旧命名
    plugin._subtitle_naming_template = ""
    assert prepare(plugin, module, base, lang="ja") == (f"{base}.chi&jp.ai.srt", "ai")


def test_custom_naming_respects_inherited_output_for_backup_replace(plugin_env, tmp_path):
    module, plugin = plugin_env
    plugin._subtitle_naming_template = "{{ stem }}.Chinese (AI).srt"
    inherited = str(tmp_path / "Movie.chi&jp.aimatch.srt")
    path, variant = prepare(
        plugin,
        module,
        tmp_path / "Movie",
        lang="en",
        source="embedded",
        policy="backup_replace",
        inherited_variant="aimatch",
        inherited_output_path=inherited,
    )
    assert (path, variant) == (inherited, "aimatch")


def _setup_pipeline(plugin, module, tmp_path, source_path, resolved_source, *, keep_temp, naming_template=""):
    video = tmp_path / "Harry Potter.S01E01.WEB-DL.mkv"
    video.write_bytes(b"video")
    source = Path(source_path)
    source.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello\n", encoding="utf-8")
    plugin._file_size = 0
    plugin._translate_zh = True
    plugin._subtitle_output_mode = "bilingual"
    plugin._keep_temp_subtitle = keep_temp
    plugin._subtitle_naming_template = naming_template
    plugin._raise_if_task_cancelled = lambda: None
    plugin.is_video_skipped = lambda _path: False
    plugin.is_video_skip_chinese = lambda _path: False
    plugin._AutoSubv3__generate_subtitle = lambda *args, **kwargs: (
        True,
        "en",
        (source, resolved_source),
    )

    def fake_translate(_lang, _src, dest, **_kwargs):
        Path(dest).write_text("1\n00:00:01,000 --> 00:00:02,000\n你好\nHello\n", encoding="utf-8")

    plugin._AutoSubv3__translate_zh_subtitle = fake_translate
    plugin._current_processing_task = module.TaskItem(
        task_id="t1",
        video_file=str(video),
        source=module.TaskSource.MANUAL,
        add_time=module.datetime.now(),
        media_meta={"mediainfo": {"title": "Harry Potter", "year": "2001"}, "meta": {}},
    )
    return video, source


def test_pipeline_custom_naming_and_keep_temp_toggle(plugin_env, tmp_path):
    module, plugin = plugin_env
    video, source = _setup_pipeline(
        plugin,
        module,
        tmp_path,
        tmp_path / "Harry Potter.S01E01.WEB-DL.en.srt",
        module.ResolvedSource.ASR.value,
        keep_temp=False,
        naming_template="{{ stem }}.Chinese (AI).srt",
    )
    output = tmp_path / "Harry Potter.S01E01.WEB-DL.Chinese (AI).srt"

    status = plugin._AutoSubv3__process_autosub(str(video), force_generate=True)

    assert status == module.TaskStatus.COMPLETED
    assert output.exists()
    assert not source.exists()
    assert plugin._current_processing_task.output_path == str(output)


def test_pipeline_keep_temp_true_preserves_generated_source(plugin_env, tmp_path):
    module, plugin = plugin_env
    video, source = _setup_pipeline(
        plugin,
        module,
        tmp_path,
        tmp_path / "Harry Potter.S01E01.WEB-DL.en.srt",
        module.ResolvedSource.ASR.value,
        keep_temp=True,
        naming_template="{{ stem }}.ChineseEnglish.srt",
    )
    status = plugin._AutoSubv3__process_autosub(str(video), force_generate=True)
    assert status == module.TaskStatus.COMPLETED
    assert source.exists()
    assert (tmp_path / "Harry Potter.S01E01.WEB-DL.ChineseEnglish.srt").exists()


@pytest.mark.parametrize("resolved_source", ["local_external", "matched_external"])
def test_pipeline_never_deletes_user_external_subtitles(plugin_env, tmp_path, resolved_source):
    module, plugin = plugin_env
    video, source = _setup_pipeline(
        plugin,
        module,
        tmp_path,
        tmp_path / "Harry Potter.S01E01.WEB-DL.en.srt",
        resolved_source,
        keep_temp=False,
        naming_template="{{ stem }}.ChineseEnglish.srt",
    )
    status = plugin._AutoSubv3__process_autosub(str(video), force_generate=True)
    assert status == module.TaskStatus.COMPLETED
    assert source.exists()
    assert (tmp_path / "Harry Potter.S01E01.WEB-DL.ChineseEnglish.srt").exists()