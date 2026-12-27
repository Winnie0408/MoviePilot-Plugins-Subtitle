<script setup>
import { computed, reactive, ref, watch } from 'vue'
import ApiEndpointSettings from './config/ApiEndpointSettings.vue'

const props = defineProps({
  api: {
    type: Object,
    default: () => ({}),
  },
  pluginId: {
    type: String,
    default: 'AutoSubv3',
  },
  initialConfig: {
    type: Object,
    default: () => ({}),
  },
})

const emit = defineEmits(['save', 'close', 'switch'])

const defaultConfig = {
  enabled: false,
  clear_history: false,
  send_notify: false,
  listen_transfer_event: true,
  generation_mode: 'monitor',
  process_new_only: true,
  path_whitelist: '',
  run_now: false,
  path_list: '',
  file_size: '10',
  translate_preference: 'english_first',
  translate_zh: true,
  whisper_only: false,
  enable_asr: true,
  auto_detect_language: false,
  skip_chinese: false,
  max_segment_duration: 8,
  max_segment_chars: 50,
  faster_whisper_model: 'base',
  proxy: true,
  openai_proxy: false,
  compatible: false,
  openai_url: 'https://api.siliconflow.cn',
  openai_key: '',
  openai_model: 'inclusionAI/Ling-flash-2.0',
  openai_endpoints: [],
  openai_active_endpoint: '',
  openai_fallback_enabled: true,
  context_window: 5,
  max_retries: 3,
  enable_merge: false,
  subtitle_output_mode: 'bilingual',
  enable_batch: true,
  batch_size: 20,
  parallel_workers: 10,
  ai_prompt_system: '',
  ai_prompt_user: '',
  subtitle_naming_template: '',
  keep_temp_subtitle: true,
}

function normalizeModelValue(value) {
  if (typeof value === 'string') {
    const text = value.trim()
    if (text === '[object Object]') return ''
    if (text.startsWith('{') || text.startsWith('[')) {
      try {
        return normalizeModelValue(JSON.parse(text))
      } catch {
        const match = text.match(/['"](?:value|id|model|title)['"]\s*:\s*['"]([^'"]+)['"]/);
        if (match) return match[1].trim()
      }
    }
    return text
  }
  if (!value || typeof value !== 'object') return ''
  return String(value.value || value.id || value.model || value.title || '').trim()
}

function normalizeInitialConfig(value = {}) {
  const merged = { ...defaultConfig, ...(value || {}) }
  merged.generation_mode = merged.generation_mode === 'fallback' ? 'fallback' : 'monitor'
  const rawEndpoints = Array.isArray(merged.openai_endpoints) ? merged.openai_endpoints : []
  merged.openai_endpoints = rawEndpoints.length
    ? rawEndpoints.map((item, index) => ({
        id: item.id || `endpoint-${index + 1}`,
        name: item.name || `API 线路 ${index + 1}`,
        api_url: item.api_url || item.openai_url || 'https://api.openai.com',
        api_key: item.api_key || item.openai_key || '',
        model: normalizeModelValue(item.model || item.openai_model),
        use_proxy: Boolean(item.use_proxy ?? item.openai_proxy),
        compatible: Boolean(item.compatible),
        enabled: item.enabled !== false,
      }))
    : [{
        id: 'default',
        name: '默认线路',
        api_url: merged.openai_url,
        api_key: merged.openai_key,
        model: normalizeModelValue(merged.openai_model),
        use_proxy: Boolean(merged.openai_proxy),
        compatible: Boolean(merged.compatible),
        enabled: true,
      }]
  const activeExists = merged.openai_endpoints.some(item => (
    item.id === merged.openai_active_endpoint && item.enabled
  ))
  if (!activeExists) {
    merged.openai_active_endpoint = merged.openai_endpoints.find(item => item.enabled)?.id || merged.openai_endpoints[0]?.id || ''
  }
  return merged
}

const config = reactive(normalizeInitialConfig(props.initialConfig))
const saving = ref(false)
const error = ref('')
const activeTab = ref('basic')
const pluginBase = computed(() => `plugin/${props.pluginId || 'AutoSubv3'}`)

const whisperModels = [
  { title: 'tiny', value: 'tiny' },
  { title: 'base', value: 'base' },
  { title: 'small', value: 'small' },
  { title: 'medium', value: 'medium' },
  { title: 'large-v3', value: 'large-v3' },
  { title: 'large-v3-turbo', value: 'deepdml/faster-whisper-large-v3-turbo-ct2' },
]
const outputModes = [
  { title: '双语字幕（翻译+原文）', value: 'bilingual' },
  { title: '纯中文字幕', value: 'chinese_only' },
]
const preferences = [
  { title: '仅英文', value: 'english_only' },
  { title: '英文优先', value: 'english_first' },
  { title: '原音优先', value: 'origin_first' },
]
watch(
  () => props.initialConfig,
  (value) => {
    Object.assign(config, normalizeInitialConfig(value))
  },
)

function updateEndpoints(value) {
  config.openai_endpoints = Array.isArray(value)
    ? value.map(item => ({ ...item, model: normalizeModelValue(item.model) }))
    : []
  const active = config.openai_endpoints.find(item => item.id === config.openai_active_endpoint && item.enabled)
  if (!active) {
    config.openai_active_endpoint = config.openai_endpoints.find(item => item.enabled)?.id || ''
  }
}

function syncLegacyApiFields() {
  const active = config.openai_endpoints.find(item => item.id === config.openai_active_endpoint && item.enabled)
    || config.openai_endpoints.find(item => item.enabled)
  if (!active) return
  active.model = normalizeModelValue(active.model)
  config.openai_active_endpoint = active.id
  config.openai_url = active.api_url
  config.openai_key = active.api_key
  config.openai_model = active.model
  config.openai_proxy = Boolean(active.use_proxy)
  config.compatible = Boolean(active.compatible)
}

function save() {
  saving.value = true
  error.value = ''
  try {
    syncLegacyApiFields()
    emit('save', {
      ...config,
      openai_endpoints: config.openai_endpoints.map(item => ({ ...item })),
    })
  } catch (err) {
    error.value = err?.message || '保存配置失败'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="autosub-config">
    <VToolbar density="comfortable" color="transparent">
      <div class="text-subtitle-1 ms-3 text-truncate">AI 字幕生成配置</div>
      <VSpacer />
      <VBtn icon="mdi-format-list-bulleted" variant="text" aria-label="查看任务" title="查看任务" @click="emit('switch')" />
      <VBtn icon="mdi-content-save" color="primary" variant="text" aria-label="保存" title="保存" :loading="saving" @click="save" />
      <VBtn icon="mdi-close" variant="text" aria-label="关闭" @click="emit('close')" />
    </VToolbar>
    <VDivider />

    <VTabs v-model="activeTab" class="config-tabs" color="primary" density="comfortable">
      <VTab value="basic" prepend-icon="mdi-tune-variant">基础设置</VTab>
      <VTab value="api" prepend-icon="mdi-api">AI API</VTab>
      <VTab value="prompt" prepend-icon="mdi-text-box-edit-outline">提示词</VTab>
    </VTabs>
    <VDivider />

    <div class="config-shell">
      <VAlert v-if="error" class="mb-4" type="error" variant="tonal" density="compact" :text="error" />

      <VWindow v-model="activeTab">
        <VWindowItem value="basic">
          <section class="config-section">
        <div class="section-title">基础设置</div>
        <VRow>
          <VCol cols="12" md="6">
            <VSwitch
              v-model="config.generation_mode"
              label="启用独立入库监控"
              true-value="monitor"
              false-value="fallback"
              hint="关闭后仍可接收字幕匹配联动任务和手动任务"
              persistent-hint
            />
          </VCol>
          <VCol cols="12" md="3">
            <VSwitch v-model="config.enabled" label="启用插件" color="primary" hide-details />
          </VCol>
          <VCol cols="12" md="3">
            <VSwitch v-model="config.send_notify" label="发送通知" hide-details />
          </VCol>
        </VRow>

        <VRow>
          <VCol cols="12" md="3">
            <VSwitch v-model="config.clear_history" label="清理历史记录" hide-details />
          </VCol>
          <VCol cols="12" md="3">
            <VSwitch v-model="config.process_new_only" label="仅处理新增视频" hide-details />
          </VCol>
          <VCol cols="12" md="3">
            <VSwitch v-model="config.run_now" label="手动执行一次" color="secondary" hide-details />
          </VCol>
          <VCol cols="12" md="3">
            <VSwitch v-model="config.translate_zh" label="外语翻译成中文" hide-details />
          </VCol>
          <VCol cols="12" md="3">
            <VSwitch v-model="config.skip_chinese" label="中文视频不翻译" hide-details />
          </VCol>
          <VCol cols="12" md="3">
            <VSwitch v-model="config.enable_asr" label="允许 ASR 生成字幕" hide-details />
          </VCol>
        </VRow>
        <VRow>
          <VCol cols="12">
            <VSwitch
              v-model="config.whisper_only"
              label="仅生成字幕（不翻译）"
              hint="只生成原语言字幕，不调用 AI 翻译；开启后无需配置 AI API，中文视频也会正常生成字幕而不会跳过"
              persistent-hint
            />
          </VCol>
        </VRow>
          </section>

      <section class="config-section">
        <div class="section-title">翻译参数</div>
        <VRow>
          <VCol cols="12" md="4">
            <VTextField :mobile-layout="false" v-model="config.context_window" label="上下文窗口大小" placeholder="5" />
          </VCol>
          <VCol cols="12" md="4">
            <VTextField :mobile-layout="false" v-model="config.max_retries" label="LLM 请求重试次数" placeholder="3" />
          </VCol>
          <VCol cols="12" md="4">
            <VSwitch v-model="config.enable_batch" label="启用批量翻译" hide-details />
          </VCol>
        </VRow>

        <VRow>
          <VCol cols="12" md="6">
            <VTextField :mobile-layout="false" v-model="config.batch_size" label="每批翻译行数" placeholder="20（建议不超过30）" />
          </VCol>
          <VCol cols="12" md="6">
            <VTextField :mobile-layout="false" v-model="config.parallel_workers" label="并发线程数" placeholder="10" />
          </VCol>
        </VRow>
          </section>

      <section class="config-section">
        <div class="section-title">Whisper 与输出</div>
        <VRow>
          <VCol cols="12" md="6">
            <VSelect
              :mobile-layout="false"
              v-model="config.faster_whisper_model"
              :items="whisperModels"
              label="Whisper 模型"
              hint="模型越大效果越好，耗时越久"
              persistent-hint
            />
          </VCol>
          <VCol cols="12" md="6">
            <VSelect :mobile-layout="false" v-model="config.subtitle_output_mode" :items="outputModes" label="字幕输出模式" />
          </VCol>
        </VRow>

        <VRow>
          <VCol cols="12" md="8">
            <VTextField
              :mobile-layout="false"
              v-model="config.subtitle_naming_template"
              label="自定义翻译字幕文件名（Jinja2，留空使用默认）"
              placeholder="Emby 示例：{{ stem }}.Chinese (AI).srt 或 {{ stem }}.ChineseEnglish.srt"
              hint="模板渲染结果为最终字幕文件名；不写 .srt 时自动补全，非法路径字符会被替换。留空沿用默认：文件名.语言后缀.变体.srt"
              persistent-hint
            />
          </VCol>
          <VCol cols="12" md="4">
            <VSwitch
              v-model="config.keep_temp_subtitle"
              label="保留临时原语言字幕"
              hint="关闭后翻译完成会删除 ASR/内嵌提取生成的原文字幕（如 xxx.en.srt）；用户自备的外挂字幕不受影响"
              persistent-hint
            />
          </VCol>
        </VRow>

        <details class="prompt-vars naming-vars" v-pre>
          <summary>查看字幕命名变量与 Emby 命名示例</summary>
          <div class="prompt-vars-group">常用示例（模板留空时仍为旧命名：视频名.chi&amp;eng.ai.srt）</div>
          <table>
            <tbody>
              <tr><td><code>{{ stem }}.Chinese.srt</code></td><td>纯中文字幕，Emby 显示「Chinese」</td></tr>
              <tr><td><code>{{ stem }}.ChineseEnglish.srt</code></td><td>中英双语，Emby 显示「ChineseEnglish」（Inferno 等播放器也易识别）</td></tr>
              <tr><td><code>{{ stem }}.Chinese (AI).srt</code></td><td>带备注的 Emby 字幕标题「Chinese (AI)」</td></tr>
              <tr><td><code>{{ stem }}.Chinese ({{ variant }}).srt</code></td><td>按字幕来源区分备注，如 Chinese (aiasr)、Chinese (aiembedded)</td></tr>
              <tr><td><code>{{ stem }}.{{ lang_label }}.srt</code></td><td>按模式/源语言自动生成 Chinese / ChineseEnglish / ChineseJapanese / ChineseKorean</td></tr>
              <tr><td><code>{{ title }}{% if year %} ({{ year }}){% endif %}.{{ lang_label }}.srt</code></td><td>按媒体库片名+年份命名（元数据缺失时建议加 if 判断）</td></tr>
            </tbody>
          </table>
          <div class="prompt-vars-group">可用变量</div>
          <table>
            <tbody>
              <tr><td><code>stem</code> / <code>video_stem</code> / <code>file_stem</code></td><td>视频文件名（不含扩展名），即原本字幕命名的前缀</td></tr>
              <tr><td><code>lang_label</code></td><td>Emby 语言标签：Chinese（纯中文）/ ChineseEnglish / ChineseJapanese / ChineseKorean 等</td></tr>
              <tr><td><code>lang_suffix</code> / <code>suffix</code></td><td>旧版语言后缀：chi（纯中文）或 chi&amp;eng、chi&amp;jp 等（双语）</td></tr>
              <tr><td><code>source_lang</code> / <code>lang</code> / <code>source_code</code> / <code>source_lang_name</code></td><td>字幕源语言代码（en/ja…）、规范代码（eng/jp…）、中文名（英语/日语…）</td></tr>
              <tr><td><code>output_mode</code> / <code>output_mode_name</code></td><td>bilingual / chinese_only，以及「双语字幕」/「纯中文字幕」</td></tr>
              <tr><td><code>variant</code> / <code>resolved_source</code></td><td>变体：ai / aiasr / aiembedded / aimatch / ailocal；来源：asr / embedded / matched_external / local_external</td></tr>
              <tr><td><code>ext</code></td><td>固定为 .srt</td></tr>
              <tr><td><code>title</code> / <code>en_title</code> / <code>year</code> / <code>season_episode</code> / <code>resolution</code> / <code>tmdbid</code> 等</td><td>与提示词模板相同的视频信息变量，也可通过 <code>media.title</code> 访问</td></tr>
            </tbody>
          </table>
          <div class="prompt-vars-tip">提示：模板只决定媒体目录内翻译字幕的文件名（固定写入视频所在目录），请勿包含目录分隔符；模板语法或渲染错误会记录日志并自动回退默认命名。Emby 可识别的字幕标题通常为「语言名」或「语言名 (备注)」，如 Chinese、Chinese (AI)、ChineseEnglish。</div>
        </details>

        <VRow>
          <VCol cols="12" md="4">
            <VTextField :mobile-layout="false" v-model="config.max_segment_duration" label="每段字幕最大时长（秒）" placeholder="8" />
          </VCol>
          <VCol cols="12" md="4">
            <VTextField :mobile-layout="false" v-model="config.max_segment_chars" label="每段字幕最大字符数" placeholder="50" />
          </VCol>
          <VCol cols="12" md="4">
            <VTextField :mobile-layout="false" v-model="config.file_size" label="文件最小大小（MB）" placeholder="10" />
          </VCol>
        </VRow>

        <VRow>
          <VCol cols="12" md="6">
            <VSelect :mobile-layout="false" v-model="config.translate_preference" :items="preferences" label="字幕源语言偏好" />
          </VCol>
          <VCol cols="12" md="3">
            <VSwitch v-model="config.auto_detect_language" label="自动检测语言" hide-details />
          </VCol>
          <VCol cols="12" md="3">
            <VSwitch v-model="config.proxy" label="使用代理下载模型" hide-details />
          </VCol>
        </VRow>
          </section>

      <section class="config-section">
        <div class="section-title">路径</div>
        <VRow>
          <VCol cols="12">
            <VTextarea
              :mobile-layout="false"
              v-model="config.path_whitelist"
              label="监控路径（每行一个）"
              :rows="3"
              placeholder="/mnt/media/movies&#10;/downloads"
              hint="目录监控和独立入库事件只处理所选目录。留空时不启动目录监控，独立入库事件不限目录"
              persistent-hint
            />
          </VCol>
          <VCol cols="12">
            <VTextarea
              :mobile-layout="false"
              v-model="config.path_list"
              label="媒体路径（手动执行时使用）"
              :rows="3"
              placeholder="绝对路径，每行一个，支持文件和文件夹"
            />
          </VCol>
        </VRow>
          </section>
        </VWindowItem>

        <VWindowItem value="api">
          <ApiEndpointSettings
            :api="api"
            :plugin-base="pluginBase"
            :endpoints="config.openai_endpoints"
            :active-endpoint="config.openai_active_endpoint"
            :fallback-enabled="config.openai_fallback_enabled"
            @update:endpoints="updateEndpoints"
            @update:active-endpoint="config.openai_active_endpoint = $event"
            @update:fallback-enabled="config.openai_fallback_enabled = $event"
          />
        </VWindowItem>

        <VWindowItem value="prompt">
          <section class="config-section">
            <div class="section-title">自定义翻译提示词（Jinja2 模板）</div>
            <VAlert type="info" variant="tonal" density="compact" class="mb-4">
              <div v-pre>留空即使用内置提示词。两个输入框均支持 Jinja2 语法（如 {% if year %}（{{ year }}）{% endif %}），可使用下方“视频信息”与“字幕/请求信息”中的变量；模板语法或渲染错误时会记录错误日志并自动回退内置提示词。</div>
            </VAlert>
            <VRow>
              <VCol cols="12">
                <VTextarea
                  :mobile-layout="false"
                  v-model="config.ai_prompt_system"
                  label="自定义系统提示词（Jinja2，留空使用内置默认）"
                  :rows="8"
                  placeholder="例如：你是一位专业的影视字幕翻译，正在翻译《{{ title }}》{% if year %}（{{ year }}）{% endif %}……"
                  hint="控制 AI 的角色、翻译规则与风格；单条与批量翻译都会使用，可用 mode 变量区分（batch / single）"
                  persistent-hint
                />
              </VCol>
              <VCol cols="12">
                <VTextarea
                  :mobile-layout="false"
                  v-model="config.ai_prompt_user"
                  label="自定义用户提示词（Jinja2，可选；留空自动附带字幕数据）"
                  :rows="6"
                  placeholder="单条：请翻译：&#10;{{ text }}&#10;批量：输入：&#10;{{ items_json }}"
                  hint="控制实际发给 AI 的用户消息；批量模式下必须保留 JSON 数组输出要求（[{'id':1,'zh':'译文'}]）与 id 约束，否则批量解析会失败并降级逐条翻译"
                  persistent-hint
                />
              </VCol>
            </VRow>
          </section>

          <section class="config-section">
            <div class="section-title">示例：带影片背景的系统提示词</div>
            <pre class="prompt-example" v-pre>你是一位专业的影视字幕翻译，正在翻译《{{ title }}》{% if year %}（{{ year }}）{% endif %}{% if season %} 第 {{ season }} 季{% endif %}{% if episode %} 第 {{ episode }} 集{% endif %}。
{% if overview %}剧情简介：{{ overview }}
{% endif %}请严格遵循以下规则：
1. 将原文精准翻译为简体中文，保持原意；
2. 使用自然的口语化表达，符合中文观影习惯；
3. 结合上下文语境，人物称谓、专业术语、情感语气保持连贯；
4. 只输出译文，不要输出开场白、解释说明或总结。</pre>
          </section>

          <section class="config-section">
            <details class="prompt-vars" v-pre>
              <summary>查看可用变量说明</summary>
              <div class="prompt-vars-group">视频信息（来自入库事件媒体库元数据或文件名解析）</div>
              <table>
                <tbody>
                  <tr><td><code>title</code> / <code>en_title</code> / <code>original_title</code></td><td>片名 / 英文名 / 原语种名</td></tr>
                  <tr><td><code>year</code> / <code>title_year</code></td><td>年份 / 片名（年份）</td></tr>
                  <tr><td><code>type</code> / <code>category</code></td><td>电影 / 电视剧；媒体分类</td></tr>
                  <tr><td><code>season</code> / <code>episode</code> / <code>season_fmt</code> / <code>episode_fmt</code> / <code>season_episode</code></td><td>季、集（如 2 / 5）、S02、E05、S02E05</td></tr>
                  <tr><td><code>tmdb_id</code>(<code>tmdbid</code>) / <code>imdb_id</code>(<code>imdbid</code>) / <code>douban_id</code>(<code>doubanid</code>)</td><td>媒体库识别 ID</td></tr>
                  <tr><td><code>overview</code> / <code>tagline</code> / <code>genres</code> / <code>vote_average</code> / <code>actors</code> / <code>directors</code></td><td>简介 / 标语 / 类型 / 评分 / 演员 / 导演</td></tr>
                  <tr><td><code>original_language</code> / <code>release_date</code> / <code>runtime</code> / <code>status</code></td><td>原语种 / 上映日期 / 时长（分钟）/ 播出状态</td></tr>
                  <tr><td><code>file_name</code> / <code>file_stem</code> / <code>file_ext</code>(<code>fileExt</code>) / <code>file_path</code> / <code>directory</code> / <code>folder_name</code></td><td>文件名、扩展名、路径、目录信息</td></tr>
                  <tr><td><code>resolution</code>(<code>resource_pix</code>/<code>videoFormat</code>) / <code>source</code>(<code>resource_type</code>) / <code>video_codec</code>(<code>video_encode</code>/<code>videoCodec</code>) / <code>audio_codec</code>(<code>audio_encode</code>/<code>audioCodec</code>) / <code>video_bit</code>(<code>videoBit</code>) / <code>release_group</code>(<code>resource_team</code>/<code>releaseGroup</code>) / <code>edition</code> / <code>web_source</code> / <code>part</code> / <code>variant</code></td><td>分辨率、来源、编码、制作组等资源信息</td></tr>
                  <tr><td><code>media</code></td><td>以上全部视频信息组成的对象，如 <code>media.title</code></td></tr>
                </tbody>
              </table>
              <div class="prompt-vars-group">字幕与请求信息</div>
              <table>
                <tbody>
                  <tr><td><code>mode</code></td><td><code>batch</code>（批量）或 <code>single</code>（单条 / 批量失败后的逐条降级）</td></tr>
                  <tr><td><code>source_lang</code> / <code>source_lang_name</code></td><td>字幕源语言代码（如 en）与中文名称（如 英语）</td></tr>
                  <tr><td><code>output_mode</code> / <code>output_mode_name</code> / <code>target_language</code></td><td>输出模式（bilingual / chinese_only）、模式名称、目标语言（简体中文）</td></tr>
                  <tr><td><code>subtitle_file</code> <code>subtitle_path</code></td><td>待翻译字幕文件名与路径</td></tr>
                  <tr><td><code>text</code> / <code>context</code></td><td>单条模式：清洗后的待译文本与上下文文本；批量模式：<code>text</code> 为所有待译文本按行拼接</td></tr>
                  <tr><td><code>items</code> / <code>items_json</code> / <code>batch_size</code> / <code>count</code></td><td>批量模式：待译条目列表（<code>[{"id":1,"text":"..."}]</code>）、其 JSON 字符串、条目数；单条模式分别为 [] / "[]" / 1</td></tr>
                </tbody>
              </table>
              <div class="prompt-vars-tip">提示：变量为空时可用 {% if year %}...{% endif %} 判断；批量模式下若自定义“用户提示词”，请自行包含 {{ items_json }} 并要求模型输出 [{"id":1,"zh":"译文"}] JSON 数组。</div>
            </details>
          </section>
        </VWindowItem>
      </VWindow>

      <div class="config-footer">
        <VBtn variant="text" prepend-icon="mdi-format-list-bulleted" @click="emit('switch')">查看任务</VBtn>
        <VSpacer />
        <VBtn variant="text" @click="emit('close')">关闭</VBtn>
        <VBtn color="primary" prepend-icon="mdi-content-save" :loading="saving" @click="save">保存</VBtn>
      </div>
    </div>

  </div>
</template>

<style scoped>
.autosub-config {
  container: autosub-config / inline-size;
  width: 100%;
  background: rgb(var(--v-theme-background));
}

.config-shell {
  padding: 18px;
}

.config-tabs {
  padding-inline: 10px;
}

.config-section {
  margin-bottom: 20px;
}

.section-title {
  color: rgba(var(--v-theme-on-surface), 0.68);
  font-size: 13px;
  font-weight: 600;
  margin-bottom: 8px;
}

.config-footer {
  flex-wrap: wrap;
  align-items: center;
  border-top: 1px solid rgba(var(--v-theme-on-surface), 0.12);
  display: flex;
  gap: 10px;
  padding-top: 16px;
}

.prompt-example {
  background: rgba(var(--v-theme-on-surface), 0.05);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.12);
  border-radius: 6px;
  color: rgba(var(--v-theme-on-surface), 0.86);
  font-size: 12px;
  line-height: 1.6;
  margin: 0;
  overflow-x: auto;
  padding: 12px;
  white-space: pre-wrap;
}

.prompt-vars {
  font-size: 12px;
  line-height: 1.6;
}

.prompt-vars summary {
  color: rgb(var(--v-theme-primary));
  cursor: pointer;
  font-weight: 600;
  margin-bottom: 8px;
}

.prompt-vars-group {
  color: rgba(var(--v-theme-on-surface), 0.72);
  font-weight: 600;
  margin: 10px 0 4px;
}

.prompt-vars table {
  border-collapse: collapse;
  width: 100%;
}

.prompt-vars td {
  border-top: 1px solid rgba(var(--v-theme-on-surface), 0.08);
  padding: 4px 6px;
  vertical-align: top;
}

.prompt-vars td:first-child {
  white-space: nowrap;
}

.prompt-vars code {
  font-size: 11px;
  white-space: normal;
  word-break: break-all;
}

.prompt-vars-tip {
  color: rgba(var(--v-theme-on-surface), 0.66);
  margin-top: 10px;
}

@container autosub-config (max-width: 480px) {
  .config-shell {
    padding: 12px;
  }

  .config-footer {
    gap: 4px;
  }

  .config-footer button {
    padding-inline: 8px;
    letter-spacing: normal;
  }
}
</style>
