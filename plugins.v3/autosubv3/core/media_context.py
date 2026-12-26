"""当前翻译视频的媒体信息提取与文件名解析。

仅依赖标准库：
- 入库事件（TransferComplete）中的 mediainfo / meta 快照优先；
- 普通手动任务、字幕联动任务等没有事件元数据时，从视频文件名解析标题、年份、季集、分辨率等；
- 结果全部为可直接渲染到 Jinja2 提示词模板的基础类型（str / int / float）。
"""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from typing import Any, Dict, Iterable, List, Mapping, Optional


_RESOLUTION_RE = re.compile(r"(?i)(?<![a-z0-9])(2160p|1080p|1080i|720p|576p|480p|4k|8k)(?![a-z0-9])")
_YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d|[pPiI])")
_SXXEXX_RE = re.compile(r"(?i)(?<![a-z0-9])s(\d{1,2})[\s._-]*e(\d{1,3})(?!\d)")
_SXX_RE = re.compile(r"(?i)(?<![a-z0-9])s(\d{1,2})(?!\d)")
_EP_RE = re.compile(r"(?i)(?:^|[^a-z0-9])ep?(\d{1,3})(?!\d)")
_NXNN_RE = re.compile(r"(?i)(?<!\d)(\d{1,2})x(\d{1,3})(?!\d)")
_CN_SEASON_RE = re.compile(r"第\s*(\d{1,2})\s*季")
_CN_EPISODE_RE = re.compile(r"第\s*(\d{1,3})\s*[集话話]")

_SOURCE_PATTERNS = (
    ("WEB-DL", re.compile(r"(?i)(?<![a-z0-9])WEB[ ._-]?DL(?![a-z0-9])")),
    ("WEBRip", re.compile(r"(?i)(?<![a-z0-9])WEB[ ._-]?Rip(?![a-z0-9])")),
    ("BluRay", re.compile(r"(?i)(?<![a-z0-9])Blu[ ._-]?Ray(?![a-z0-9])")),
    ("REMUX", re.compile(r"(?i)(?<![a-z0-9])REMUX(?![a-z0-9])")),
    ("BDRip", re.compile(r"(?i)(?<![a-z0-9])BD[ ._-]?Rip(?![a-z0-9])")),
    ("BRRip", re.compile(r"(?i)(?<![a-z0-9])BR[ ._-]?Rip(?![a-z0-9])")),
    ("HDTV", re.compile(r"(?i)(?<![a-z0-9])HDTV(?:Rip)?(?![a-z0-9])")),
    ("DVDRip", re.compile(r"(?i)(?<![a-z0-9])DVD[ ._-]?Rip(?![a-z0-9])")),
    ("HDRip", re.compile(r"(?i)(?<![a-z0-9])HD[ ._-]?Rip(?![a-z0-9])")),
    ("WEB", re.compile(r"(?i)(?<![a-z0-9])WEB(?![a-z0-9])")),
    ("CAM", re.compile(r"(?i)(?<![a-z0-9])CAM(?:Rip)?(?![a-z0-9])")),
)

_VIDEO_CODEC_PATTERNS = (
    ("H.265", re.compile(r"(?i)(?<![a-z0-9])(?:H[ .]?265|HEVC|x265)(?![a-z0-9])")),
    ("H.264", re.compile(r"(?i)(?<![a-z0-9])(?:H[ .]?264|AVC|x264)(?![a-z0-9])")),
    ("AV1", re.compile(r"(?i)(?<![a-z0-9])AV1(?![a-z0-9])")),
    ("VP9", re.compile(r"(?i)(?<![a-z0-9])VP9(?![a-z0-9])")),
    ("MPEG-2", re.compile(r"(?i)(?<![a-z0-9])MPEG[ ._-]?2(?![a-z0-9])")),
    ("XviD", re.compile(r"(?i)(?<![a-z0-9])XviD(?![a-z0-9])")),
    ("DivX", re.compile(r"(?i)(?<![a-z0-9])DivX(?![a-z0-9])")),
)

_AUDIO_CODEC_PATTERNS = (
    ("DTS-HD MA", re.compile(r"(?i)(?<![a-z0-9])DTS[ ._-]?HD[ ._-]?MA(?![a-z0-9])")),
    ("DTS-HD", re.compile(r"(?i)(?<![a-z0-9])DTS[ ._-]?HD(?![a-z0-9])")),
    ("DTS", re.compile(r"(?i)(?<![a-z0-9])DTS(?![a-z0-9])")),
    ("TrueHD", re.compile(r"(?i)(?<![a-z0-9])TrueHD(?![a-z0-9])")),
    ("Atmos", re.compile(r"(?i)(?<![a-z0-9])Atmos(?![a-z0-9])")),
    ("EAC3", re.compile(r"(?i)(?<![a-z0-9])E[ ._-]?AC3(?![a-z0-9])")),
    ("AC3", re.compile(r"(?i)(?<![a-z0-9])AC3(?![a-z0-9])")),
    ("DDP", re.compile(r"(?i)(?<![a-z0-9])DDP(?:[ ._-]?\d(?:\.\d)?)?(?![a-z0-9])")),
    ("DD", re.compile(r"(?i)(?<![a-z0-9])DD[+p]?(?:[ ._-]?\d(?:\.\d)?)?(?![a-z0-9])")),
    ("AAC", re.compile(r"(?i)(?<![a-z0-9])AAC(?![a-z0-9])")),
    ("FLAC", re.compile(r"(?i)(?<![a-z0-9])FLAC(?![a-z0-9])")),
    ("Opus", re.compile(r"(?i)(?<![a-z0-9])OPUS(?![a-z0-9])")),
    ("LPCM", re.compile(r"(?i)(?<![a-z0-9])LPCM(?![a-z0-9])")),
)

_VIDEO_BIT_RE = re.compile(r"(?i)(?<![a-z0-9])(8|10|12)[ ._-]?bit(?![a-z0-9])")
_EDITION_RE = re.compile(
    r"(?i)(?<![a-z0-9])(Director'?s[ ._-]?Cut|Extended(?:[ ._-]?Cut)?|Unrated|IMAX|Remastered|Theatrical|"
    r"加长版|未删减版?|导演剪辑版)(?![a-z0-9])"
)

_TYPE_LABELS = {
    "movie": "电影",
    "film": "电影",
    "电影": "电影",
    "tv": "电视剧",
    "tvshow": "电视剧",
    "tvshows": "电视剧",
    "series": "电视剧",
    "电视剧": "电视剧",
}

# 事件元数据归一化后保留的键（也是任务持久化的字段集合）
MEDIA_META_KEYS = (
    "title",
    "en_title",
    "original_title",
    "name",
    "year",
    "type",
    "media_type",
    "season",
    "episode",
    "tmdb_id",
    "imdb_id",
    "tvdb_id",
    "douban_id",
    "vote_average",
    "overview",
    "episode_title",
    "tagline",
    "genres",
    "original_language",
    "release_date",
    "runtime",
    "status",
    "category",
    "actors",
    "directors",
    "names",
    "resource_type",
    "resource_pix",
    "resource_team",
    "video_encode",
    "audio_encode",
    "video_bit",
    "edition",
    "web_source",
    "part",
    "variant",
)


def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, tuple, set, dict)):
        return len(value) == 0
    return False


def _text(value: Any) -> str:
    if value is None:
        return ""
    if hasattr(value, "value") and not isinstance(value, (str, bytes, int, float)):
        value = getattr(value, "value", value)
    return str(value).strip()


def _field(source: Any, *names: str) -> Any:
    if source is None:
        return None
    for name in names:
        if isinstance(source, Mapping):
            if name in source and source.get(name) is not None:
                return source.get(name)
        else:
            try:
                value = getattr(source, name, None)
            except Exception:
                value = None
            if value is not None:
                return value
    return None


def _to_number(value: Any) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            return int(value) if float(value).is_integer() else None
        except (TypeError, ValueError, OverflowError):
            return None
    text = str(value).strip()
    if not text:
        return None
    match = re.fullmatch(r"[sSeE]?0*(\d{1,4})", text)
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def _to_year(value: Any) -> str:
    match = re.search(r"(19|20)\d{2}", _text(value))
    return match.group(0) if match else ""


def _join_names(value: Any, limit: int = 0, separator: str = " / ") -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if not isinstance(value, (list, tuple, set)):
        name = _field(value, "name", "title")
        return _text(name if name is not None else value)
    names: List[str] = []
    for item in value:
        if item is None:
            continue
        if isinstance(item, Mapping):
            name = item.get("name") or item.get("title")
        else:
            name = getattr(item, "name", None) or getattr(item, "title", None)
            if name is None:
                name = item
        text = _text(name)
        if text:
            names.append(text)
            if limit and len(names) >= limit:
                break
    return separator.join(names)


def _normalize_type(value: Any) -> tuple:
    text = _text(value)
    if not text:
        return "", ""
    lowered = text.lower()
    label = _TYPE_LABELS.get(text) or _TYPE_LABELS.get(lowered)
    if label:
        return label, "tv" if label == "电视剧" else "movie"
    if lowered in ("tv", "tvshow", "tvshows", "series"):
        return "电视剧", "tv"
    if lowered in ("movie", "film"):
        return "电影", "movie"
    return text, ""


def _normalize_pair(media: Any, meta: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {}

    def put(key: str, value: Any) -> None:
        if key not in MEDIA_META_KEYS or _is_blank(value):
            return
        out[key] = value

    put("title", _text(_field(media, "title")) or _text(_field(meta, "title", "name", "cn_name")))
    put("en_title", _text(_field(media, "en_title", "english_title")) or _text(_field(meta, "en_name", "en_title")))
    put(
        "original_title",
        _text(_field(media, "original_title", "original_name")) or _text(_field(meta, "original_name", "original_title")),
    )
    put("name", _text(_field(meta, "name", "title", "cn_name")) or _text(_field(media, "title", "name")))
    put("year", _to_year(_field(media, "year")) or _to_year(_field(meta, "year")))

    type_label, media_type = _normalize_type(_field(media, "type", "media_type") or _field(meta, "type"))
    put("type", type_label)
    put("media_type", media_type)

    media_season = _field(media, "season")
    meta_season = _field(meta, "begin_season", "season", "season_fmt")
    season_text = _text(meta_season)
    season = _to_number(media_season)
    if season is None:
        season = _to_number(meta_season)
    if season is None and season_text:
        match = re.search(r"(?i)s(\d{1,2})", season_text)
        if match:
            season = int(match.group(1))
    put("season", season)

    episode = _to_number(_field(meta, "begin_episode", "episode"))
    if episode is None:
        episode = _to_number(_field(media, "episode"))
    if episode is None:
        season_episode_text = _text(_field(meta, "season_episode"))
        match = re.search(r"(?i)e(\d{1,3})", season_episode_text)
        if match:
            episode = int(match.group(1))
    put("episode", episode)

    put("tmdb_id", _text(_field(media, "tmdb_id", "tmdbid")))
    put("imdb_id", _text(_field(media, "imdb_id", "imdbid")))
    put("tvdb_id", _text(_field(media, "tvdb_id", "tvdbid")))
    put("douban_id", _text(_field(media, "douban_id", "doubanid")))

    vote_average = _field(media, "vote_average")
    if vote_average not in (None, ""):
        try:
            rating = float(vote_average)
        except (TypeError, ValueError):
            rating = 0.0
        if rating > 0:
            put("vote_average", round(rating, 1))

    put("overview", _text(_field(media, "overview")))
    put("episode_title", _text(_field(media, "episode_title")))
    put("tagline", _text(_field(media, "tagline")))
    put("genres", _join_names(_field(media, "genres"), separator=" / "))
    put("original_language", _text(_field(media, "original_language")))
    put("release_date", _text(_field(media, "release_date", "first_air_date")))
    runtime = _field(media, "runtime")
    if runtime in (None, ""):
        episode_times = _field(media, "episode_run_time")
        if isinstance(episode_times, (list, tuple)) and episode_times:
            runtime = episode_times[0]
    if runtime not in (None, ""):
        try:
            runtime_value = int(runtime)
        except (TypeError, ValueError):
            runtime_value = 0
        if runtime_value > 0:
            put("runtime", runtime_value)
    put("status", _text(_field(media, "status")))
    put("category", _text(_field(media, "library_category", "category")))
    put("actors", _join_names(_field(media, "actors"), limit=5, separator="、"))
    put("directors", _join_names(_field(media, "directors"), limit=3, separator="、"))
    put("names", _join_names(_field(media, "names"), limit=5, separator=" / "))

    put("resource_type", _text(_field(meta, "resource_type")))
    put("resource_pix", _text(_field(meta, "resource_pix")))
    put("resource_team", _text(_field(meta, "resource_team")))
    put("video_encode", _text(_field(meta, "video_encode")))
    put("audio_encode", _text(_field(meta, "audio_encode")))
    put("video_bit", _text(_field(meta, "video_bit")))
    put("edition", _text(_field(meta, "edition")))
    put("web_source", _text(_field(meta, "web_source")))
    put("part", _text(_field(meta, "part")))
    put("variant", _text(_field(meta, "content_variant", "variant")))

    return out


def normalize_media_meta(raw: Any) -> Dict[str, Any]:
    """把事件快照、{mediainfo, meta} 结构或已归一化字典统一成基础字段字典。"""
    if not raw:
        return {}
    if isinstance(raw, Mapping):
        if "mediainfo" in raw or "meta" in raw:
            return _normalize_pair(raw.get("mediainfo"), raw.get("meta"))
        return _normalize_pair(raw, raw)
    media = getattr(raw, "mediainfo", None) or getattr(raw, "media_info", None)
    meta = getattr(raw, "meta", None)
    if media is None and meta is None:
        return _normalize_pair(raw, raw)
    return _normalize_pair(media, meta)


def extract_transfer_media_meta(event: Any) -> Dict[str, Any]:
    """从 TransferComplete 事件提取入库媒体元数据快照（兼容 dict 与对象形式）。"""
    if event is None:
        return {}
    if isinstance(event, Mapping):
        event_data = event.get("event_data")
    else:
        event_data = getattr(event, "event_data", None)
    if not event_data:
        return {}
    media = _field(event_data, "mediainfo", "media_info")
    meta = _field(event_data, "meta", "meta_info")
    if media is None and meta is None:
        return {}
    return _normalize_pair(media, meta)


def _first_match(patterns: Iterable[tuple], stem: str) -> tuple:
    for label, pattern in patterns:
        match = pattern.search(stem)
        if match:
            return label, match
    return "", None


def parse_video_file_info(video_file: str) -> Dict[str, Any]:
    """仅根据路径/文件名解析媒体信息（不访问网络或数据库）。"""
    path = str(video_file or "")
    file_name = os.path.basename(path)
    file_stem, file_ext = os.path.splitext(file_name)
    directory = os.path.dirname(path)
    folder_name = os.path.basename(directory.rstrip("\\/")) if directory else ""

    stem = file_stem or ""
    result: Dict[str, Any] = {
        "name": "",
        "title": "",
        "file_path": path,
        "file_name": file_name,
        "file_stem": file_stem,
        "file_ext": file_ext,
        "directory": directory,
        "folder_name": folder_name,
        "year": "",
        "season": None,
        "episode": None,
        "resolution": "",
        "source": "",
        "video_codec": "",
        "audio_codec": "",
        "video_bit": "",
        "release_group": "",
        "edition": "",
    }
    if not stem:
        return result

    season = None
    episode = None
    season_episode_match = _SXXEXX_RE.search(stem)
    if season_episode_match:
        season = int(season_episode_match.group(1))
        episode = int(season_episode_match.group(2))
    if season is None:
        match = _CN_SEASON_RE.search(stem) or _SXX_RE.search(stem)
        if not match:
            match = _NXNN_RE.search(stem)
            if match:
                season = int(match.group(1))
                if episode is None:
                    episode = int(match.group(2))
        if match and season is None:
            season = int(match.group(1))
    if episode is None:
        match = _CN_EPISODE_RE.search(stem) or _EP_RE.search(stem)
        if match:
            episode = int(match.group(1))
    result["season"] = season
    result["episode"] = episode

    resolution_match = _RESOLUTION_RE.search(stem)
    if resolution_match:
        resolution_text = resolution_match.group(1)
        result["resolution"] = resolution_text.upper() if resolution_text.lower() in ("4k", "8k") else resolution_text

    source_label, source_match = _first_match(_SOURCE_PATTERNS, stem)
    result["source"] = source_label
    video_codec_label, video_codec_match = _first_match(_VIDEO_CODEC_PATTERNS, stem)
    result["video_codec"] = video_codec_label
    audio_codec_label, audio_codec_match = _first_match(_AUDIO_CODEC_PATTERNS, stem)
    result["audio_codec"] = audio_codec_label

    video_bit_match = _VIDEO_BIT_RE.search(stem)
    if video_bit_match:
        result["video_bit"] = f"{video_bit_match.group(1)}bit"
    edition_match = _EDITION_RE.search(stem)
    if edition_match:
        result["edition"] = edition_match.group(1)

    # 年份：优先取最后一个合法 4 位年份（如片名中的 2049 后再出现 2017 时取 2017）
    year_matches = list(_YEAR_RE.finditer(stem))
    year_match = year_matches[-1] if year_matches else None
    if year_match:
        result["year"] = year_match.group(1)

    # 制作组：末尾 -GROUP（需在出现技术标记之后）或开头 [GROUP]
    group = ""
    trailing_group = re.search(r"[-. ]([A-Za-z0-9@]+)$", stem)
    marker_positions = [
        match.start()
        for match in (resolution_match, source_match, video_codec_match, audio_codec_match)
        if match is not None
    ]
    if trailing_group and marker_positions and trailing_group.start() > min(marker_positions):
        candidate = trailing_group.group(1)
        if candidate and not _to_number(candidate):
            group = candidate
    if not group:
        leading_group = re.match(r"^[\[【]([^\]】]{1,40})[\]】]", stem)
        if leading_group:
            candidate = leading_group.group(1).strip()
            if candidate and not _RESOLUTION_RE.fullmatch(candidate) and not _to_year(candidate):
                group = candidate
    result["release_group"] = group

    # 标题：截取季集/分辨率/来源/年份（最后一个且不在开头）之前的部分
    cut_positions = []
    for pattern in (_SXXEXX_RE, _SXX_RE, _EP_RE, _NXNN_RE, _CN_SEASON_RE, _CN_EPISODE_RE, _RESOLUTION_RE):
        match = pattern.search(stem)
        if match:
            cut_positions.append(match.start())
    for _, pattern in _SOURCE_PATTERNS:
        match = pattern.search(stem)
        if match:
            cut_positions.append(match.start())
    if year_match and year_match.start() > 0:
        cut_positions.append(year_match.start())
    cut = min(cut_positions) if cut_positions else len(stem)
    raw_title = stem[:cut]
    raw_title = re.sub(r"^[\[【][^\]】]*[\]】][\s._-]*", "", raw_title)
    raw_title = raw_title.strip(" ._-[]()（）【】")
    raw_title = re.sub(r"[._]+", " ", raw_title)
    raw_title = re.sub(r"\s+", " ", raw_title).strip(" -_")
    if not raw_title:
        raw_title = re.sub(r"[._]+", " ", stem)
        raw_title = re.sub(r"\s+", " ", raw_title).strip(" -_")
    result["title"] = raw_title
    result["name"] = raw_title
    return result


def _pick(meta: Mapping[str, Any], parsed: Mapping[str, Any], key: str, parsed_key: Optional[str] = None) -> Any:
    value = meta.get(key)
    if not _is_blank(value):
        return value
    parsed_value = parsed.get(parsed_key or key)
    return "" if parsed_value is None else parsed_value


def build_media_context(video_file: str, media_meta: Any = None) -> Dict[str, Any]:
    """合并事件元数据与文件名解析结果，生成提示词模板可用的媒体变量。"""
    parsed = parse_video_file_info(video_file or "")
    event_meta = normalize_media_meta(media_meta)
    nfo_meta = read_nfo_media_meta(video_file)
    meta = dict(nfo_meta)
    for _key, _value in event_meta.items():
        if not _is_blank(_value):
            meta[_key] = _value

    title = _text(_pick(meta, parsed, "title"))
    name = _text(_pick(meta, parsed, "name")) or title
    year = _text(_pick(meta, parsed, "year"))
    type_label = _text(meta.get("type"))
    media_type = _text(meta.get("media_type"))

    season_value = meta.get("season")
    season_num = _to_number(season_value)
    if season_num is None:
        parsed_season = parsed.get("season")
        season_num = parsed_season if isinstance(parsed_season, int) else None
    episode_value = meta.get("episode")
    episode_num = _to_number(episode_value)
    if episode_num is None:
        parsed_episode = parsed.get("episode")
        episode_num = parsed_episode if isinstance(parsed_episode, int) else None

    if not type_label:
        if season_num is not None or episode_num is not None:
            type_label, media_type = "电视剧", "tv"
    if type_label and not media_type:
        _, media_type = _normalize_type(type_label)

    resolution = _text(_pick(meta, parsed, "resource_pix", "resolution"))
    source = _text(_pick(meta, parsed, "resource_type", "source"))
    video_codec = _text(_pick(meta, parsed, "video_encode", "video_codec"))
    audio_codec = _text(_pick(meta, parsed, "audio_encode", "audio_codec"))
    video_bit = _text(_pick(meta, parsed, "video_bit"))
    release_group = _text(_pick(meta, parsed, "resource_team", "release_group"))
    edition = _text(_pick(meta, parsed, "edition"))
    file_ext = parsed.get("file_ext") or ""

    season_display = season_num if season_num is not None else ""
    episode_display = episode_num if episode_num is not None else ""
    season_fmt = f"S{season_num:02d}" if season_num is not None else ""
    episode_fmt = f"E{episode_num:02d}" if episode_num is not None else ""
    season_episode = f"{season_fmt}{episode_fmt}" if season_fmt and episode_fmt else (episode_fmt or season_fmt)

    tmdb_id = _text(meta.get("tmdb_id"))
    imdb_id = _text(meta.get("imdb_id"))
    douban_id = _text(meta.get("douban_id"))
    vote_average = meta.get("vote_average", "")
    runtime = meta.get("runtime", "")

    media_context: Dict[str, Any] = {
        # 标题与识别信息
        "title": title,
        "en_title": _text(meta.get("en_title")),
        "original_title": _text(meta.get("original_title")),
        "name": name,
        "year": year,
        "title_year": f"{title} ({year})" if title and year else title,
        "type": type_label,
        "media_type": media_type,
        "category": _text(meta.get("category")),
        "season": season_display,
        "episode": episode_display,
        "season_fmt": season_fmt,
        "episode_fmt": episode_fmt,
        "season_episode": season_episode,
        # 媒体库元数据（入库事件或 TMDB 识别结果）
        "tmdb_id": tmdb_id,
        "imdb_id": imdb_id,
        "tvdb_id": _text(meta.get("tvdb_id")),
        "douban_id": douban_id,
        "tmdbid": tmdb_id,
        "imdbid": imdb_id,
        "doubanid": douban_id,
        "vote_average": vote_average,
        "overview": _text(meta.get("overview")),
        "episode_title": _text(meta.get("episode_title")),
        "tagline": _text(meta.get("tagline")),
        "genres": _text(meta.get("genres")),
        "original_language": _text(meta.get("original_language")),
        "release_date": _text(meta.get("release_date")),
        "runtime": runtime,
        "status": _text(meta.get("status")),
        "actors": _text(meta.get("actors")),
        "directors": _text(meta.get("directors")),
        "names": _text(meta.get("names")),
        # 文件信息
        "file_name": parsed.get("file_name") or "",
        "file_stem": parsed.get("file_stem") or "",
        "file_ext": file_ext,
        "fileExt": file_ext,
        "file_path": parsed.get("file_path") or "",
        "directory": parsed.get("directory") or "",
        "folder_name": parsed.get("folder_name") or "",
        # 文件名解析/识别出的技术信息
        "resolution": resolution,
        "resource_pix": resolution,
        "videoFormat": resolution,
        "source": source,
        "resource_type": source,
        "resourceType": source,
        "video_codec": video_codec,
        "video_encode": video_codec,
        "videoCodec": video_codec,
        "audio_codec": audio_codec,
        "audio_encode": audio_codec,
        "audioCodec": audio_codec,
        "video_bit": video_bit,
        "videoBit": video_bit,
        "release_group": release_group,
        "resource_team": release_group,
        "releaseGroup": release_group,
        "edition": edition,
        "web_source": _text(meta.get("web_source")),
        "webSource": _text(meta.get("web_source")),
        "part": _text(meta.get("part")),
        "variant": _text(meta.get("variant")),
    }
    media_context["media"] = dict(media_context)
    return media_context
# ---------------------------------------------------------------------------
# Emby / Kodi / Jellyfin 生成的 NFO 元数据读取（标准库解析）
# ---------------------------------------------------------------------------

_GENRE_NAMES_ZH = {
    "action": "动作",
    "adventure": "冒险",
    "animation": "动画",
    "anime": "动画",
    "biography": "传记",
    "comedy": "喜剧",
    "crime": "犯罪",
    "documentary": "纪录片",
    "drama": "剧情",
    "family": "家庭",
    "fantasy": "奇幻",
    "history": "历史",
    "horror": "恐怖",
    "music": "音乐",
    "mystery": "悬疑",
    "romance": "爱情",
    "sci-fi": "科幻",
    "science fiction": "科幻",
    "short": "短片",
    "sport": "运动",
    "thriller": "惊悚",
    "war": "战争",
    "western": "西部",
}


def _local_tag(tag: Any) -> str:
    text = str(tag or "")
    if "}" in text:
        text = text.rsplit("}", 1)[-1]
    return text.strip().lower()


def _nfo_first_text(node: Any, *names: str) -> str:
    wanted = {name.lower() for name in names}
    for child in list(node):
        if _local_tag(child.tag) in wanted:
            text = "".join(child.itertext()).strip()
            if text:
                return text
    return ""


def _nfo_all_texts(node: Any, name: str) -> List[str]:
    target = name.lower()
    values: List[str] = []
    for child in list(node):
        if _local_tag(child.tag) != target:
            continue
        text = "".join(child.itertext()).strip()
        if text:
            values.append(text)
    return values


def _nfo_child_attr(node: Any, child_name: str, attr: str = "type") -> Dict[str, str]:
    result: Dict[str, str] = {}
    target = child_name.lower()
    for child in list(node):
        if _local_tag(child.tag) != target:
            continue
        key = str(child.attrib.get(attr) or "").strip().lower()
        value = "".join(child.itertext()).strip()
        if key and value:
            result[key] = value
    return result


def _nfo_float(value: Any) -> float:
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return 0.0
    return round(number, 1) if number > 0 else 0.0


def _nfo_int(value: Any) -> Optional[int]:
    match = re.search(r"\d+", str(value or ""))
    if not match:
        return None
    try:
        number = int(match.group(0))
    except ValueError:
        return None
    return number if number > 0 else None


def _format_nfo_genres(values: List[str]) -> str:
    cleaned: List[str] = []
    for value in values:
        text = value.strip()
        if not text:
            continue
        lowered = text.lower()
        text = _GENRE_NAMES_ZH.get(lowered, text)
        if text not in cleaned:
            cleaned.append(text)
    return " / ".join(cleaned)


def _parse_nfo_root(root: Any) -> tuple:
    kind = _local_tag(root.tag)
    meta: Dict[str, Any] = {}
    if kind not in ("episodedetails", "tvshow", "movie"):
        return "", {}

    is_episode = kind == "episodedetails"
    is_tv = kind in ("episodedetails", "tvshow")
    meta["type"] = "电视剧" if is_tv else "电影"
    meta["media_type"] = "tv" if is_tv else "movie"

    title = _nfo_first_text(root, "title")
    if not title and not is_episode:
        title = _nfo_first_text(root, "name")
    showtitle = _nfo_first_text(root, "showtitle")
    original_title = _nfo_first_text(root, "originaltitle")
    if is_episode:
        if title:
            meta["episode_title"] = title
        if showtitle:
            meta["title"] = showtitle
        if original_title:
            meta["original_title"] = original_title
    else:
        if title:
            meta["title"] = title
            meta["name"] = title
        if original_title:
            meta["original_title"] = original_title
            if title and original_title != title and not re.search(r"[\u4e00-\u9fff]", original_title):
                meta["en_title"] = original_title
        elif title and not re.search(r"[\u4e00-\u9fff]", title):
            meta["en_title"] = title

    year = _to_year(_nfo_first_text(root, "year"))
    if year:
        meta["year"] = year
    overview = _nfo_first_text(root, "plot", "outline")
    if overview:
        meta["overview"] = overview
    tagline = _nfo_first_text(root, "tagline")
    if tagline:
        meta["tagline"] = tagline
    status = _nfo_first_text(root, "status")
    if status:
        meta["status"] = status

    release_date = _nfo_first_text(root, "premiered", "aired", "releasedate", "release_date")
    if release_date:
        meta["release_date"] = release_date
        if not meta.get("year"):
            release_year = _to_year(release_date)
            if release_year:
                meta["year"] = release_year

    rating = _nfo_float(_nfo_first_text(root, "rating"))
    if rating > 0:
        meta["vote_average"] = rating

    runtime = _nfo_int(_nfo_first_text(root, "runtime"))
    if runtime:
        meta["runtime"] = runtime

    genres = _format_nfo_genres(_nfo_all_texts(root, "genre"))
    if genres:
        meta["genres"] = genres

    actors: List[str] = []
    for child in list(root):
        if _local_tag(child.tag) != "actor":
            continue
        name = _nfo_first_text(child, "name")
        if name and name not in actors:
            actors.append(name)
        if len(actors) >= 5:
            break
    if actors:
        meta["actors"] = "、".join(actors)

    directors: List[str] = []
    for child in list(root):
        if _local_tag(child.tag) != "director":
            continue
        text = "".join(child.itertext()).strip()
        if text and text not in directors:
            directors.append(text)
        if len(directors) >= 3:
            break
    if directors:
        meta["directors"] = "、".join(directors)

    for child_name in ("uniqueid",):
        for key, value in _nfo_child_attr(root, child_name).items():
            if key in ("tmdb", "imdb", "tvdb"):
                meta[f"{key}_id"] = value
    direct_ids = {
        "tmdb": _nfo_first_text(root, "tmdbid"),
        "imdb": _nfo_first_text(root, "imdbid"),
        "tvdb": _nfo_first_text(root, "tvdbid"),
        "douban": _nfo_first_text(root, "doubanid"),
    }
    for key, value in direct_ids.items():
        if value and not meta.get(f"{key}_id"):
            meta[f"{key}_id"] = value

    season = _nfo_int(_nfo_first_text(root, "season"))
    if season is not None:
        meta["season"] = season
    episode = _nfo_int(_nfo_first_text(root, "episode"))
    if episode is not None:
        meta["episode"] = episode
    return kind, meta


def _parse_nfo_file(path: str) -> tuple:
    try:
        tree = ET.parse(path)
        return _parse_nfo_root(tree.getroot())
    except (ET.ParseError, OSError, ValueError):
        return "", {}


def _find_nfo_paths(video_file: str) -> tuple:
    video_path = str(video_file or "").strip()
    if not video_path:
        return "", []
    video_dir = os.path.dirname(video_path)
    video_stem = os.path.splitext(os.path.basename(video_path))[0]
    episode_nfo = ""
    movie_nfo = ""
    tvshow_nfos: List[str] = []
    candidate = os.path.join(video_dir, f"{video_stem}.nfo")
    if os.path.isfile(candidate):
        episode_nfo = candidate
    movie_candidate = os.path.join(video_dir, "movie.nfo")
    if os.path.isfile(movie_candidate) and not episode_nfo:
        movie_nfo = movie_candidate
    current = video_dir
    for _ in range(3):
        if not current:
            break
        candidate = os.path.join(current, "tvshow.nfo")
        if os.path.isfile(candidate) and candidate not in tvshow_nfos:
            tvshow_nfos.append(candidate)
        parent = os.path.dirname(current.rstrip("\\/"))
        if not parent or parent == current:
            break
        current = parent
    return episode_nfo or movie_nfo, tvshow_nfos


def read_nfo_media_meta(video_file: str) -> Dict[str, Any]:
    """从媒体同级 NFO（及父目录 tvshow.nfo）读取元数据，供翻译提示词/命名变量兜底。"""
    primary_path, tvshow_paths = _find_nfo_paths(video_file)
    primary_kind, primary_meta = _parse_nfo_file(primary_path) if primary_path else ("", {})
    tvshow_meta: Dict[str, Any] = {}
    for path in tvshow_paths:
        kind, meta = _parse_nfo_file(path)
        if kind == "tvshow" and meta:
            tvshow_meta = meta
            break
    if not primary_meta and not tvshow_meta:
        return {}

    if not tvshow_meta:
        return primary_meta
    if not primary_meta:
        return tvshow_meta

    merged = dict(primary_meta)
    # 剧集详情（plot/评分/单集信息）优先；剧名、年份、题材、状态等优先取剧集总 NFO
    for key in ("title", "en_title", "original_title", "year", "genres", "status"):
        if tvshow_meta.get(key):
            merged[key] = tvshow_meta[key]
    for key in ("overview", "tagline", "release_date", "vote_average", "runtime", "season", "episode",
                "episode_title", "actors", "directors", "tmdb_id", "imdb_id", "tvdb_id", "douban_id",
                "type", "media_type"):
        if not merged.get(key) and tvshow_meta.get(key):
            merged[key] = tvshow_meta[key]
    # 单集 NFO 的 aired 日期不应覆盖剧集首播日期：剧集总 NFO 有 premiered 时优先
    if tvshow_meta.get("release_date") and primary_kind == "episodedetails":
        merged["release_date"] = tvshow_meta["release_date"]
    return merged