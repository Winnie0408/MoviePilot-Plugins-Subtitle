# AI字幕生成(联动版) (AutoSubv3)

MoviePilot V3 专用插件，用于从视频音轨、内嵌字幕或外挂字幕中生成字幕，并可调用大模型翻译为中文。V2 版本保留在 `plugins.v2/autosubv3`。

## v4.0.5 更新

独立入库事件按监控目录筛选视频。例如，只监控“电视剧”时，“电视剧2”和“动漫”中的视频不会再自动排队。多个目录每行填一个，留空保留原有的不限目录行为。

## v4.0.4 更新

限制 PyAV 低于 19，避免 faster-whisper 1.2.1 在 ASR 解码时因 `metadata_errors` 参数报错。faster-whisper 发布包含 PyAV 19 兼容修复的版本后，可以去掉这条上限。

## v4.0.3 更新

修复 [#15](https://github.com/ifsherlock/MoviePilot-Plugins/issues/15)：开启 Hugging Face 代理并执行 Whisper 识别后，旧版会改写整个 MoviePilot 进程的代理环境，可能导致 MoviePilotMCP 本机请求返回 503，以及其他插件请求意外走代理。

- 模型下载改在独立进程内执行，仅向下载进程传入代理；主进程不再修改 `HTTP_PROXY`、`HTTPS_PROXY` 或 `HF_HUB_CACHE`，也不替换 Hugging Face 全局网络客户端。
- 优先使用完整的本地模型缓存，避免每次识别先联网等待超时；缓存缺失或缺少模型、分词等必要文件时才联网补下载。
- 保留模型下载失败重试；任务取消会终止并回收下载进程；错误信息保留失败原因并隐藏代理凭据。
- 关闭“使用代理下载模型”后不注入 MoviePilot 系统代理，仍继承容器已有环境代理。

**升级提示：更新后请重启 MoviePilot（Docker 部署请重启容器），清除旧版已写入进程的代理变量。** 无需清空模型缓存或重建插件配置；容器中主动设置的代理环境不会被本次修复删除。

## v4.0.2 更新

- 补齐入库监听器使用的 EVENT 触发类型，修复 TransferComplete 事件因枚举缺失而无法提交字幕任务。
- 归一化、入队与保存后保留“入库触发”来源，目录监控发现的视频使用同一事件类型。
- 禁用插件、关闭入库监听、处于后备模式或由海拉鲁接管自动字幕时，不重复提交独立任务。
- 校验事件文件清单，跳过缺失文件与非视频，防止单次及并发重复事件重复入队；保持事件监听与监控启动职责独立。

## v4.0.1 更新

- 迁移 MoviePilot V3 稳定 SDK 导入。
- 适配 `TransferComplete` 事件载荷，将整理完成的视频加入字幕任务队列。
- 保留 `AutoSubv3` 插件 ID、配置前缀、任务数据和字幕匹配联动路径。

`requirements.txt` 已去除 UTF-8 BOM，避免 MoviePilot V3 依赖解析器误判首个依赖。

## v3.5.60 更新

- 修复字幕匹配联动提交时，视频与指定外挂字幕季集号不一致仍进入 AI 翻译的问题；例如视频为 `S03E09`、字幕为 `S03E04` 时会在入队前拒绝，避免生成错误集字幕。
- 明确保持字幕来源顺序：优先使用已匹配的外挂英文字幕；没有外挂来源时再提取内嵌字幕；仍不可用时才回退音轨 ASR。

## v3.5.59 更新

- 修复获取模型后下拉框显示对象文本或 `[object Object]`，并导致模型测试、字幕生成请求使用错误模型名的问题。
- 前后端统一将模型值归一化为纯字符串，已保存成对象的旧配置会在插件加载时自动修复。
- 保留 v3.5.58 的多 API 端点、主线路切换、模型拉取/测试、自动故障切换与具体失败诊断能力。

## v4.4.0 更新

- 新增任务级临时参数：在“海拉鲁字幕大师”的 AI 提交/重新生成对话框中可为本批任务单独设置外语翻译成中文、中文视频不翻译、仅生成字幕（不翻译）、字幕源语言偏好、Whisper 模型、字幕输出模式、允许 ASR、自动检测语言、保留临时原语言字幕；默认继承全局，仅对该任务生效，不修改全局配置；任务列表展示已应用的临时设置，重新生成时默认沿用原任务设置或按本次对话框覆盖。

## v4.3.3 更新

- 新增“仅生成字幕（不翻译）”开关：只进行 Whisper/字幕源生成并输出原语言字幕（如中文视频生成 视频名.chi.srt），不调用 AI 翻译、无需配置 AI API，也不会因“中文视频不翻译”跳过任务；原有翻译与联动模式保持不变。

## v4.3.2 更新

- 代码复审修复：保留纯数字字幕内容、拒绝空译文、并发场景下 last_error 改为线程隔离、补齐常用语言 Emby 标签与中文名映射、临时字幕路径匹配忽略 Windows 大小写差异，并为 NFO 增加 release 年份与电影 name 兜底。

## v4.3.1 更新

- 修复批量翻译并发路径的线程安全问题：提示词在主线程预先渲染，工作线程只负责并发请求，统计计数加锁，并对批次大小与并发线程数增加兜底；补充批次开始/完成调试日志与并发回归测试。

## v4.3.0 更新

- **NFO 元数据兜底**：没有入库事件元数据的任务（手动添加、字幕匹配联动、监控等），翻译时自动读取视频同级同名 `.nfo`（以及同目录 `movie.nfo`、父级目录 `tvshow.nfo`）中的年份、简介、题材、评分、演员、导演、单集标题、TMDB/IMDb/TVDB 编号等，提示词和字幕命名模板都能直接使用；同时新增 `episode_title` 单集标题变量（不会把单集标题误当作剧名）。
- **修复「保留临时原语言字幕」开关**：兼容 `"false"`/`0` 等字符串开关值，并记录插件生成的临时原语言字幕；即使下次运行时它被识别为同目录外挂字幕，关闭开关后也能按规则清理，用户自备外挂字幕仍不会被误删。
- 仍然无法从 NFO 获得媒体库分类 `category`：NFO 标准中没有该字段，`category` 仅在入库事件元数据中提供。
- 详细说明见下方「自定义翻译提示词（Jinja2 模板）」与「自定义翻译字幕命名与临时原语言字幕」。

## v4.2.0 更新

- 新增**自定义翻译字幕文件名**（Jinja2 模板）：支持 Emby 友好的 `{ stem }.Chinese.srt`、`{ stem }.ChineseEnglish.srt`、`{ stem }.Chinese (AI).srt` 等命名，留空沿用旧默认命名；模板出错自动回退默认命名。
- 新增**保留临时原语言字幕**开关（默认开启）：关闭后翻译成功会自动删除 ASR/内嵌提取生成的原语言字幕（如 `xxx.en.srt`），用户自备外挂字幕不受影响。
- 详细模板变量、Emby 命名示例与行为说明见下方「自定义翻译字幕命名与临时原语言字幕」。

## v4.1.0 更新

- 新增自定义翻译提示词：设置页新增「提示词」标签页，可填写系统提示词与用户提示词，支持 Jinja2 模板语法，根据当前视频的片名、年份、季集、简介、评分、分辨率、编码、字幕语言等信息动态渲染发给 AI 的内容。
- 留空保持原有默认提示词不变；模板出错、为空或不安全运算会自动回退内置默认并记录日志；批量模式与自定义提示词自动兼容。
- 入库事件任务会保存媒体元数据快照，后续翻译阶段直接用于模板渲染；其他来源任务按文件名解析兜底。
- 详细变量表与示例见下方「自定义翻译提示词（Jinja2 模板）」。

## 自定义翻译提示词（Jinja2 模板）

在插件设置页的 **提示词** 标签（原生表单同样可见）中，可自定义发给 AI 的提示词，语法与 MoviePilot「自定义重命名」相同，使用 Jinja2 模板：

- **自定义系统提示词**（`ai_prompt_system`）：替换发给 AI 的 system 消息。留空时使用内置默认（单条翻译规则 / 批量翻译引擎）。
- **自定义用户提示词**（`ai_prompt_user`）：替换发给 AI 的 user 消息。留空时使用内置默认（单条为上下文 + 待译文本；批量包含角色规则与 JSON 输出约定）。

两者均留空时，行为与旧版逐字一致；只填其中一个时，另一个仍使用内置默认。

### 动态变量

模板可直接使用当前翻译任务对应的视频信息和请求信息，未获取到的字段为空字符串，可配合 `{% if 变量 %}` 使用：

| 类别 | 变量 |
|------|------|
| 标题与识别信息 | `title`、`en_title`、`original_title`、`name`、`year`、`title_year`、`type`（电影/电视剧）、`media_type`（movie/tv）、`category`（仅入库事件提供） |
| 季集与编号 | `season`、`episode`、`season_fmt`（如 S01）、`episode_fmt`（如 E02）、`season_episode`（如 S01E02）、`tmdb_id`/`tmdbid`、`imdb_id`/`imdbid`、`tvdb_id`、`douban_id`/`doubanid`、`part`、`variant` |
| 内容介绍与人员 | `overview`、`episode_title`（单集/分集标题）、`tagline`、`genres`、`actors`、`directors`、`names`、`vote_average`、`original_language`、`release_date`、`runtime`、`status` |
| 视频文件信息 | `resolution`/`resource_pix`/`videoFormat`、`source`/`resource_type`/`resourceType`、`video_codec`/`video_encode`/`videoCodec`、`audio_codec`/`audio_encode`/`audioCodec`、`video_bit`/`videoBit`、`release_group`/`resource_team`/`releaseGroup`、`edition`、`web_source`/`webSource` |
| 文件路径 | `file_name`、`file_stem`、`file_ext`/`fileExt`、`file_path`、`directory`、`folder_name` |
| 字幕与请求 | `mode`（`single` 单条 / `batch` 批量）、`source_lang`、`source_lang_name`（如 英语、日语）、`output_mode`、`output_mode_name`、`target_language`（简体中文）、`subtitle_file`、`subtitle_path` |
| 待译内容 | 单条：`text`（已清洗的待译文本）、`context`（上文）；批量：`items`（`[{"id":1,"text":"..."}]`）、`items_json`、`batch_size`/`count`、`text`（按行拼接） |

元数据来源优先级：**入库事件（TransferComplete） > NFO > 文件名解析**。入库事件触发的任务优先使用事件中的媒体信息（片名、简介、类型、TMDB ID、季集、分辨率等）；其他来源（手动添加、字幕匹配联动等）以及事件未提供的字段，自动读取视频同级同名 `.nfo`（Emby/Jellyfin/Kodi 刮削生成）、同目录 `movie.nfo` 和父级目录 `tvshow.nfo`，读取年份、简介、题材、评分、演员、导演、单集标题、TMDB/IMDb/TVDB 编号等；最后再按文件名解析标题、年份与季集兜底。注意 NFO 没有媒体库分类字段，`category` 仅能由入库事件提供。所有字段同时可通过 `media.title`、`media.en_title` 等方式访问。

### 批量模式注意事项

- 仅自定义了**系统提示词**时，批量模式的默认用户提示词会自动切换为「仅提供待译数据 JSON + 输出格式要求」，不会把旧版角色规则拼进自定义风格里。
- 若同时自定义了**用户提示词**，则单条与批量都会完全使用你的模板，请自行用 `{% if mode == 'batch' %}` 区分两种模式，并在批量时要求模型只输出 JSON 数组（格式 `[{"id":1,"zh":"译文"}]`），否则批量解析失败会回退为逐条翻译。
- 如果批量模式下模型受批量提示词影响在单条兜底时返回了 JSON 数组/对象，插件会自动提取其中的 `zh` 译文。
- 模板语法错误、渲染异常、渲染为空或使用 `*`/`**` 运算时，会记录错误日志并自动回退到对应部分的内置默认提示词；支持 `to_json` 过滤器。

### 示例

系统提示词：

```jinja2
你是专业影视字幕翻译，译文要自然、口语化、简洁。
当前作品：《{{ title }}》{% if year %}（{{ year }}）{% endif %}{% if season_episode %} {{ season_episode }}{% endif %}
{% if genres %}类型：{{ genres }}{% endif %}
{% if overview %}剧情简介：{{ overview }}{% endif %}
```

用户提示词（同时兼容单条与批量）：

```jinja2
{% if mode == 'batch' %}请翻译以下字幕 JSON：
{{ items_json }}

只输出 JSON 数组，格式：[{"id":1,"zh":"译文"}]{% else %}{% if context %}翻译上下文：
{{ context }}

{% endif %}需要翻译的内容：
{{ text }}{% endif %}
```

## 自定义翻译字幕命名与临时原语言字幕

### 自定义翻译字幕文件名（Jinja2）

设置页「Whisper 与输出」区域新增 **自定义翻译字幕文件名**（配置键 `subtitle_naming_template`）。模板渲染结果就是视频所在目录内最终翻译字幕的文件名；留空时完全沿用旧版命名（`视频文件名.chi&eng.ai.srt`、`视频文件名.chi.ai.srt` 等，取决于输出模式与源语言）。

- 不写 `.srt` 扩展名时会自动补全。
- 模板中不能包含目录分隔符；`/ \ : * ? " < > |` 等非法字符会被替换为 `_`。
- 模板语法错误、渲染异常、结果为空或不是有效文件名时，会记录错误日志并自动回退默认命名。
- 兼容旧的覆盖策略与“新变体”策略：`variant` 仍为 `ai` / `aiasr` / `aiembedded` / `aimatch` / `ailocal`。

#### Emby 命名示例

Emby 对 `语言名` 或 `语言名 (备注)` 形式的字幕后缀显示更直观（参考 [ChineseSubFinder#13](https://github.com/ChineseSubFinder/ChineseSubFinder/issues/13)），例如：

| 模板 | 生成文件名示例 | 说明 |
|------|------|------|
| `{{ stem }}.Chinese.srt` | `Harry Potter.S01E01.Chinese.srt` | 纯中文字幕，Emby 显示「Chinese」 |
| `{{ stem }}.ChineseEnglish.srt` | `Harry Potter.S01E01.ChineseEnglish.srt` | 中英双语，Emby 显示「ChineseEnglish」 |
| `{{ stem }}.Chinese (AI).srt` | `Harry Potter.S01E01.Chinese (AI).srt` | 带备注，Emby 显示「Chinese (AI)」 |
| `{{ stem }}.Chinese ({{ variant }}).srt` | `Harry Potter.S01E01.Chinese (aiasr).srt` | 按来源区分备注 |
| `{{ stem }}.{{ lang_label }}.srt` | `...ChineseEnglish.srt` / `...Chinese.srt` | 按输出模式与源语言自动生成 Chinese / ChineseEnglish / ChineseJapanese / ChineseKorean |
| `{{ title }}{% if year %} ({{ year }}){% endif %}.{{ lang_label }}.srt` | `请回答1988 (2015).ChineseEnglish.srt` | 按媒体库片名+年份命名 |

#### 可用变量

| 变量 | 说明 |
|------|------|
| `stem` / `video_stem` / `file_stem` | 视频文件名（不含扩展名），即原本字幕前缀 |
| `lang_label` | Emby 语言标签：`Chinese`（纯中文）/ `ChineseEnglish` / `ChineseJapanese` / `ChineseKorean` 等 |
| `lang_suffix` / `suffix` | 旧版语言后缀：`chi` 或 `chi&eng`、`chi&jp` 等 |
| `source_lang` / `lang` / `source_code` / `source_lang_name` | 字幕源语言代码（`en`/`ja`…）、规范代码（`eng`/`jp`…）、中文名（英语/日语…） |
| `output_mode` / `output_mode_name` | `bilingual` / `chinese_only`，以及「双语字幕」/「纯中文字幕」 |
| `variant` / `resolved_source` | 变体 `ai`/`aiasr`/`aiembedded`/`aimatch`/`ailocal`；来源 `asr`/`embedded`/`matched_external`/`local_external` |
| `ext` | 固定为 `.srt` |
| `title`、`en_title`、`year`、`episode_title`、`season_episode`、`resolution`、`tmdbid` 等 | 与提示词模板相同的视频信息变量（入库事件 > NFO > 文件名解析），也可用 `media.title` 访问 |

### 保留临时原语言字幕

配置键 `keep_temp_subtitle`（设置页 **保留临时原语言字幕** 开关），默认开启以保持旧版行为：

- **开启**：翻译完成后保留 ASR 识别或内嵌字幕提取生成的原语言字幕（如 `视频名.en.srt`）。
- **关闭**：翻译成功后自动删除本次由 ASR / 内嵌字幕提取生成的临时原语言字幕文件，只保留翻译后的中文字幕。
- 只删除插件自动生成的临时字幕（本次 ASR/内嵌提取生成，或此前由插件生成并被记录的临时字幕）；用户自备的本地外挂字幕、字幕匹配联动传入的在线字幕不会被删除；翻译失败时也不会删除临时字幕，便于重试或排查。
- 开关解析兼容布尔值以及 `"false"`、`0`、`off` 等字符串形式；如果升级前已残留同名 `.en.srt` 临时文件且任务历史显示曾由内嵌/ASR 生成，关闭开关后也会一并清理。

## 功能特性

- 支持 OpenAI API 及兼容接口（硅基流动、DeepSeek 等）
- 支持 faster-whisper 多种模型（tiny/base/small/medium/large-v3/large-v3-turbo）
- 入库自动生成字幕并用 AI 翻译为中文
- 支持双语字幕或纯中文字幕输出模式
- 支持批量翻译 + 并发处理，速度更快
- 支持中文视频检测并跳过翻译
- 支持无声音视频自动跳过
- 支持联动字幕匹配插件，从字幕匹配页面单集或整季提交 AI 字幕生成任务并查看状态

## 字幕提取策略

优先级：**外挂字幕 > 内嵌字幕 > Whisper 语音识别**

| 策略 | 说明 |
|------|------|
| 仅英文 | 仅使用英文字幕，无则用 ASR |
| 英文优先 | 优先英文，无则用其他语言，再无则用 ASR |
| 原音优先 | 优先原音字幕，无则用英文，再无则用 ASR |

## 配置说明

### 基础配置

| 配置项 | 说明 | 默认值 |
|--------|------|--------|
| 启用插件 | 是否启用 | 否 |
| 媒体入库自动执行 | 监听入库事件自动执行 | 是 |
| 监控路径 | 每行一个目录，独立入库事件按实际目录匹配。留空时不启动目录监控，入库事件不限目录。手动和字幕大师联动任务不受影响。 | 空 |
| 手动执行一次 | 保存后立即执行 | 否 |
| 发送通知 | 任务完成发送通知 | 否 |
| 文件最小大小（MB） | 小于该值不处理 | 10 |
| 字幕源语言偏好 | 字幕提取策略 | 英文优先 |
| 翻译为中文 | 是否翻译 | 是 |

### Whisper 设置

| 配置项 | 说明 | 默认值 |
|--------|------|--------|
| 允许 ASR 生成字幕 | 是否用 Whisper 提取 | 是 |
| Whisper 模型 | 模型大小选择 | base |
| 使用代理下载模型 | 仅模型下载使用 MP 代理，不影响其他插件 | 是 |
| 自动检测语言 | 由 Whisper 识别语言 | 否 |

优先使用完整的本地模型缓存，缓存缺失或文件不全时才联网下载。关闭此选项不注入 MP 代理，仍保留容器原有网络环境。若旧版已污染主进程代理环境，更新后需重启 MoviePilot 清除旧值。

### 翻译参数

| 配置项 | 说明 | 默认值 |
|--------|------|--------|
| 上下文窗口大小 | 翻译时参考的上下文行数 | 5 |
| LLM 请求重试次数 | 失败重试次数 | 3 |
| 启用批量翻译 | 批量处理提升速度 | 是 |
| 每批翻译行数 | 建议 10-30 | 20 |
| 并发线程数 | 并发批次数 | 5 |

### API 配置

| 配置项 | 说明 | 示例 |
|--------|------|------|
| API URL | 接口地址 | https://api.siliconflow.cn |
| API 密钥 | API Key | sk-xxx |
| 模型 | 模型名称，可点击获取模型后选择 | inclusionAI/Ling-flash-2.0 |
| 使用代理服务器 | 通过代理访问 | 否 |
| 兼容模式 | 绕过 /v1 路径拼接 | 否 |
| 获取模型 | 从当前 API URL/API Key 查询可用模型列表 | - |
| 测试模型 | 用当前模型发送一次最小请求验证可用性 | - |

## 推荐配置

### 翻译模型

推荐使用性价比高的无推理模型：
- `inclusionAI/Ling-flash-2.0` - 速度快，便宜
- `inclusionAI/Ling-mini-2.0` - 更便宜

### Whisper 模型

| 模型 | 速度 | 准确度 | 适用场景 |
|------|------|--------|----------|
| tiny | 最快 | 一般 | 快速预览 |
| base | 快 | 较好 | 日常使用 |
| small | 中等 | 好 | 质量优先 |
| medium | 慢 | 很好 | 高质量 |
| large-v3 | 最慢 | 最好 | 极致质量 |
| large-v3-turbo | 较快 | 很好 | 平衡之选 |

## 注意事项

1. 首次使用 Whisper 会自动下载模型（约 1GB），建议开启代理
2. 批量翻译可大幅提升速度，但过大会影响翻译质量
3. 中文视频检测到后会自动跳过翻译（可关闭）
4. 无声音视频会自动跳过并记录
5. 任务队列机制保证并发安全

## 常见问题

**Q: 翻译结果为空或失败？**
A: 检查 API Key 是否正确，查看日志确认错误原因

**Q: Whisper 提取很慢？**
A: 使用更小的模型（tiny/base），或考虑 GPU 加速

**Q: 批量翻译失败率高？**
A: 降低 batch_size（建议 10-20），检查模型能力

## 版本历史

- v3.5.60: 联动外挂字幕入队前校验视频季集号，拒绝把其他集字幕提交 AI 翻译
- v3.5.59: 修复模型选项对象被错误保存和提交的问题，自动迁移已损坏的模型配置
- v3.5.58: 新增多 API 端点、主线路与自动故障切换，拆分 AI API 设置标签，并完善任务失败原因和脱敏日志
- v3.5.57: 优化设置页布局，API 模型获取和测试结果改为就近显示，底部新增保存操作
- v3.5.56: 字幕联动设置页新增获取模型和测试模型功能，补充模型配置接口测试
- v3.5.55: 后端分层拆分，前端任务页组件化，补充分层与 API 合同测试
- v3.5.54: 任务页状态和队列能力维护优化
- v3.5.51: 支持字幕匹配插件传入外部在线字幕作为本次任务的字幕覆盖源
- v3.5.46: 修复设置弹窗空白问题；翻译失败率超过 30% 时停止输出字幕文件
- v3.5.41: 改名为 AI字幕生成(联动版)，新增联动提交与任务状态 API，可在字幕匹配页面单集/整季调用并查看状态
- v3.5.40: 插件改名为 AI字幕生成，更新作者信息并合并到 ifsherlock 插件仓库
- v3.5.39: 放宽 python-dotenv 版本约束，兼容 MoviePilot 现有依赖
- v3.5.38: UI：API申请教程链接改为稳定仓库锚点
- v3.5.37: Whisper 耗时统计与分段警告；翻译统计修正；日志优化
- v3.5.36: Whisper 模型下载重试机制；日志格式统一
- v3.5.35: 批量翻译优化；JSON 解析增强
- v3.5.33-34: Whisper 进度日志优化
- v3.5.31: Ling-flash-2.0 测试通过；few-shot 格式优化
- v3.5.26: 中文视频检测时机优化
- v3.5.24: 中文视频不翻译开关修复
- v3.5.21: 无声音跳过功能
