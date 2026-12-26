from __future__ import annotations

import importlib
from pathlib import Path

import pytest

from test_autosubv3_cancel import load_plugin_module, make_plugin


SAMPLE_EPISODE_NFO = """<?xml version="1.0" encoding="utf-8" standalone="yes"?>
<episodedetails>
  <plot><![CDATA[十年前，年幼的哈利被送到亲戚家寄养。如今，一封神秘信件的到来，揭示了一个惊人的秘密。]]></plot>
  <outline />
  <title>大难不死的男孩</title>
  <actor><name>多米尼克·麦克劳克林</name><role>哈利·波特</role></actor>
  <actor><name>阿拉贝拉·斯坦顿</name><role>赫敏·格兰杰</role></actor>
  <actor><name>阿拉斯泰尔·斯托特</name><role>罗恩·韦斯莱</role></actor>
  <director tmdbid="57199">马克·迈洛德</director>
  <rating>7.4</rating>
  <year>2026</year>
  <imdbid>tt27440491</imdbid>
  <tvdbid>9727373</tvdbid>
  <runtime>61</runtime>
  <genre>Adventure</genre>
  <genre>Fantasy</genre>
  <uniqueid type="tvdb">9727373</uniqueid>
  <uniqueid type="imdb">tt27440491</uniqueid>
  <episode>1</episode>
  <season>1</season>
  <aired>2026-12-25</aired>
</episodedetails>
"""


@pytest.fixture(params=["v2", "v3"])
def plugin_env(request, monkeypatch):
    module = load_plugin_module(monkeypatch, request.param)
    plugin = make_plugin(module)
    return module, plugin


def test_nfo_metadata_available_for_prompts_and_naming(plugin_env, tmp_path):
    module, plugin = plugin_env
    media_module = importlib.import_module(module.__name__ + ".core.media_context")
    video = tmp_path / "Harry Potter.S01E01.WEB-DL HDR DV.2160P.H265.DDP 5.1 ATMOS-FLUX.mkv"
    video.write_bytes(b"video")
    nfo = tmp_path / "Harry Potter.S01E01.WEB-DL HDR DV.2160P.H265.DDP 5.1 ATMOS-FLUX.nfo"
    nfo.write_text(SAMPLE_EPISODE_NFO, encoding="utf-8")

    context = media_module.build_media_context(str(video), None)
    # 单集 NFO 的 <title> 是单集标题，不应覆盖剧名
    assert context["title"] == "Harry Potter"
    assert context["episode_title"] == "大难不死的男孩"
    assert context["year"] == "2026"
    assert context["type"] == "电视剧"
    assert context["season_episode"] == "S01E01"
    assert context["genres"] == "冒险 / 奇幻"
    assert context["overview"].startswith("十年前，年幼的哈利")
    assert context["vote_average"] == 7.4
    assert context["runtime"] == 61
    assert context["imdb_id"] == "tt27440491"
    assert context["tvdb_id"] == "9727373"
    assert context["actors"].startswith("多米尼克·麦克劳克林")
    assert context["directors"] == "马克·迈洛德"
    assert context["media"]["genres"] == "冒险 / 奇幻"
    # NFO 中没有媒体库分类，不虚构 category
    assert context["category"] == ""

    # 自定义字幕命名同样能使用 NFO 元数据
    plugin._subtitle_naming_template = "{{ title }}{% if year %} ({{ year }}){% endif %} - {{ episode_title }}.{{ lang_label }}.srt"
    base = tmp_path / video.stem
    path, _ = plugin._prepare_output_path(
        str(base), "en", "bilingual", "embedded", "skip", video_file=str(video),
    )
    assert path == str(tmp_path / "Harry Potter (2026) - 大难不死的男孩.ChineseEnglish.srt")


def test_episode_nfo_merges_tvshow_nfo_and_event_meta_wins(plugin_env, tmp_path):
    module, plugin = plugin_env
    media_module = importlib.import_module(module.__name__ + ".core.media_context")
    season_dir = tmp_path / "哈利·波特 (2026)" / "Season 1"
    season_dir.mkdir(parents=True)
    video = season_dir / "Harry Potter.S01E01.mkv"
    video.write_bytes(b"video")
    (season_dir / f"{video.stem}.nfo").write_text(SAMPLE_EPISODE_NFO, encoding="utf-8")
    (season_dir.parent / "tvshow.nfo").write_text(
        """<?xml version="1.0" encoding="utf-8"?>
<tvshow>
  <title>哈利·波特</title>
  <originaltitle>Harry Potter</originaltitle>
  <year>2026</year>
  <premiered>2026-12-25</premiered>
  <plot>剧集总简介</plot>
  <genre>Fantasy</genre>
  <genre>Adventure</genre>
  <status>Continuing</status>
  <uniqueid type="tmdb">12345</uniqueid>
</tvshow>
""",
        encoding="utf-8",
    )

    context = media_module.build_media_context(str(video), None)
    assert context["title"] == "哈利·波特"
    assert context["en_title"] == "Harry Potter"
    assert context["overview"].startswith("十年前，年幼的哈利")
    assert context["genres"] == "奇幻 / 冒险"
    assert context["tmdb_id"] == "12345"
    assert context["status"] == "Continuing"
    assert context["release_date"] == "2026-12-25"

    event_meta = {
        "mediainfo": {"title": "事件标题", "overview": "事件简介", "category": "欧美剧"},
        "meta": {"year": "2025", "begin_season": 1, "begin_episode": 1},
    }
    context = media_module.build_media_context(str(video), event_meta)
    assert context["title"] == "事件标题"
    assert context["overview"] == "事件简介"
    assert context["year"] == "2025"
    assert context["category"] == "欧美剧"
    # 事件未提供的字段仍由 NFO 兜底
    assert context["genres"] == "奇幻 / 冒险"
    assert context["episode_title"] == "大难不死的男孩"


def test_movie_nfo_fallback_and_missing_nfo(plugin_env, tmp_path):
    module, _ = plugin_env
    media_module = importlib.import_module(module.__name__ + ".core.media_context")
    movie_dir = tmp_path / "电影"
    movie_dir.mkdir()
    movie = movie_dir / "Movie.2024.mkv"
    movie.write_bytes(b"video")
    (movie_dir / "movie.nfo").write_text(
        """<movie>
  <title>测试电影</title>
  <originaltitle>Test Movie</originaltitle>
  <year>2024</year>
  <plot>电影简介</plot>
  <genre>Sci-Fi</genre>
  <rating>8.1</rating>
  <runtime>120</runtime>
</movie>
""",
        encoding="utf-8",
    )
    context = media_module.build_media_context(str(movie), None)
    assert context["title"] == "测试电影"
    assert context["en_title"] == "Test Movie"
    assert context["year"] == "2024"
    assert context["type"] == "电影"
    assert context["genres"] == "科幻"
    assert context["vote_average"] == 8.1
    assert context["runtime"] == 120

    no_nfo_movie = tmp_path / "Other.2023.mkv"
    no_nfo_movie.write_bytes(b"video")
    context = media_module.build_media_context(str(no_nfo_movie), None)
    assert context["title"] == "Other"
    assert context["year"] == "2023"
    assert context["overview"] == ""


def test_malformed_nfo_is_ignored(plugin_env, tmp_path):
    module, _ = plugin_env
    media_module = importlib.import_module(module.__name__ + ".core.media_context")
    video = tmp_path / "Broken.2024.mkv"
    video.write_bytes(b"video")
    (tmp_path / "Broken.2024.nfo").write_text("<episodedetails><plot>未闭合", encoding="utf-8")
    context = media_module.build_media_context(str(video), None)
    assert context["title"] == "Broken"
    assert context["overview"] == ""


def test_normalize_bool_accepts_string_switch_values(plugin_env):
    module, _ = plugin_env
    normalize_bool = module.normalize_bool
    assert normalize_bool(False) is False
    assert normalize_bool(True) is True
    assert normalize_bool("false") is False
    assert normalize_bool("False") is False
    assert normalize_bool("0") is False
    assert normalize_bool("off") is False
    assert normalize_bool("") is False
    assert normalize_bool("true") is True
    assert normalize_bool("1") is True
    assert normalize_bool(None, default=True) is True


def test_cleanup_temp_source_subtitle_rules(plugin_env, tmp_path):
    module, plugin = plugin_env
    video = tmp_path / "Show.S01E01.mkv"
    video.write_bytes(b"video")
    source = tmp_path / "Show.S01E01.en.srt"
    source.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello\n", encoding="utf-8")
    dest = tmp_path / "Show.S01E01.chi.srt"
    dest.write_text("1\n00:00:01,000 --> 00:00:02,000\n你好\n", encoding="utf-8")

    # ASR / 内嵌提取的临时字幕直接删除
    assert plugin._cleanup_temp_source_subtitle(str(source), str(dest), module.ResolvedSource.ASR.value, video_file=str(video)) is True
    assert not source.exists()

    # 用户自备外挂字幕：无插件生成记录时不能删除
    source.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello\n", encoding="utf-8")
    assert plugin._cleanup_temp_source_subtitle(
        str(source), str(dest), module.ResolvedSource.LOCAL_EXTERNAL.value, video_file=str(video)
    ) is False
    assert source.exists()

    # 即便上次由插件生成，只要文件名不是 `{视频名}.{语言代码}.srt`（例如用户自定义 `en.custom.srt`）也不删
    custom = tmp_path / "Show.S01E01.en.custom.srt"
    custom.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello\n", encoding="utf-8")
    plugin._remember_temp_source_subtitle(str(custom))
    assert plugin._cleanup_temp_source_subtitle(
        str(custom), str(dest), module.ResolvedSource.LOCAL_EXTERNAL.value, video_file=str(video)
    ) is True
    assert not custom.exists()

    # 已记录为插件生成的临时字幕，后续即使以 local_external 被发现也能清理
    source.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello\n", encoding="utf-8")
    plugin._remember_temp_source_subtitle(str(source))
    assert plugin._cleanup_temp_source_subtitle(
        str(source), str(dest), module.ResolvedSource.LOCAL_EXTERNAL.value, video_file=str(video)
    ) is True
    assert not source.exists()
    # 删除后记录也被移除
    assert str(source) not in plugin._data.get("temp_source_subtitles", [])

    # 兼容旧版本遗留：命名符合规则，且该视频存在插件内嵌/ASR 生成历史时可清理
    source.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello\n", encoding="utf-8")
    old_task = module.TaskItem(
        task_id="old-task",
        video_file=str(video),
        source=module.TaskSource.MANUAL,
        add_time=module.datetime.now(),
        resolved_source=module.ResolvedSource.EMBEDDED.value,
    )
    plugin._tasks = {"old-task": old_task}
    plugin._current_processing_task = None
    assert plugin._cleanup_temp_source_subtitle(
        str(source), str(dest), module.ResolvedSource.LOCAL_EXTERNAL.value, video_file=str(video)
    ) is True
    assert not source.exists()


def test_cleanup_refuses_to_delete_destination(plugin_env, tmp_path):
    module, plugin = plugin_env
    video = tmp_path / "Show.S01E01.mkv"
    video.write_bytes(b"video")
    same = tmp_path / "Show.S01E01.en.srt"
    same.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello\n", encoding="utf-8")
    assert plugin._cleanup_temp_source_subtitle(
        str(same), str(same), module.ResolvedSource.EMBEDDED.value, video_file=str(video)
    ) is False
    assert same.exists()