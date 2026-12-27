<script setup>
import { computed } from 'vue'
import FileLabel from './FileLabel.vue'
import { buildAiStatusDetail } from '../utils/aiStatus'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  mobile: { type: Boolean, default: false },
  aiTaskDialogTarget: { type: Object, default: null },
  compactTargetName: { type: Function, required: true },
  aiSummaryText: { type: String, default: '' },
  aiDialogHasActiveTasks: { type: Boolean, default: false },
  aiCancelling: { type: Boolean, default: false },
  aiAvailable: { type: Boolean, default: false },
  aiDialogTasks: { type: Array, default: () => [] },
  aiDialogHasScopeTargets: { type: Boolean, default: false },
  aiDialogHasExistingTasks: { type: Boolean, default: false },
  aiDialogSelectedAllowedTasks: { type: Array, default: () => [] },
  aiSubmitting: { type: Boolean, default: false },
  aiDialogActionText: { type: String, default: '' },
  aiTasksLoading: { type: Boolean, default: false },
  aiStatus: { type: Object, default: () => ({}) },
  aiRestartSourcePolicy: { type: String, default: '' },
  aiRestartSourceOptions: { type: Array, default: () => [] },
  aiTaskOverrides: { type: Object, default: () => ({}) },
  aiDialogSourceLabel: { type: String, default: '' },
  aiRestartSubtitlePath: { type: String, default: '' },
  aiRestartSubtitleOptions: { type: Array, default: () => [] },
  aiSelectedTaskIds: { type: Array, default: () => [] },
  isAiTaskAllowed: { type: Function, required: true },
  aiTaskIconForTask: { type: Function, required: true },
  aiStatusText: { type: Function, required: true },
})

const emit = defineEmits([
  'update:modelValue',
  'update:aiRestartSourcePolicy',
  'update:aiRestartSubtitlePath',
  'update:aiTaskOverrides',
  'update:aiSelectedTaskIds',
  'cancel-dialog-ai-tasks',
  'regenerate-dialog-ai-tasks',
  'load-ai-tasks',
  'regenerate-single-ai-task',
])

const INHERIT_VALUE = '__inherit__'
const TRANSLATE_PREFERENCE_LABELS = {
  english_only: '仅英文',
  english_first: '英文优先',
  origin_first: '原音优先',
}
const OUTPUT_MODE_LABELS = {
  bilingual: '双语字幕',
  chinese_only: '纯中文字幕',
}
const WHISPER_MODEL_OPTIONS = [
  { title: 'tiny', value: 'tiny' },
  { title: 'base', value: 'base' },
  { title: 'small', value: 'small' },
  { title: 'medium', value: 'medium' },
  { title: 'large-v3', value: 'large-v3' },
  { title: 'large-v3-turbo', value: 'deepdml/faster-whisper-large-v3-turbo-ct2' },
]
const TRANSLATE_PREFERENCE_OPTIONS = [
  { title: '仅英文', value: 'english_only' },
  { title: '英文优先', value: 'english_first' },
  { title: '原音优先', value: 'origin_first' },
]
const OUTPUT_MODE_OPTIONS = [
  { title: '双语字幕（翻译+原文）', value: 'bilingual' },
  { title: '纯中文字幕', value: 'chinese_only' },
]

const aiStatusDetail = computed(() => buildAiStatusDetail(props.aiStatus))
const aiTaskOverrideDefaults = computed(() => props.aiStatus?.task_override_defaults || {})
const hasTaskOverrides = computed(() => Object.keys(props.aiTaskOverrides || {}).length > 0)

function boolLabel(value) {
  return value ? '开启' : '关闭'
}

function whisperModelLabel(value) {
  if (value === 'deepdml/faster-whisper-large-v3-turbo-ct2') return 'large-v3-turbo'
  return value || '未设置'
}

function inheritTitle(key, formatter = boolLabel) {
  const defaults = aiTaskOverrideDefaults.value || {}
  if (!(key in defaults)) return '继承全局'
  return `继承全局（当前：${formatter(defaults[key])}）`
}

function overrideItems(key, options, formatter = boolLabel) {
  return [{ title: inheritTitle(key, formatter), value: INHERIT_VALUE }, ...options]
}

const translateZhItems = computed(() => overrideItems('translate_zh', [
  { title: '开启', value: true },
  { title: '关闭', value: false },
]))
const skipChineseItems = computed(() => overrideItems('skip_chinese', [
  { title: '开启', value: true },
  { title: '关闭', value: false },
]))
const whisperOnlyItems = computed(() => overrideItems('whisper_only', [
  { title: '开启', value: true },
  { title: '关闭', value: false },
]))
const enableAsrItems = computed(() => overrideItems('enable_asr', [
  { title: '开启', value: true },
  { title: '关闭', value: false },
]))
const autoDetectLanguageItems = computed(() => overrideItems('auto_detect_language', [
  { title: '开启', value: true },
  { title: '关闭', value: false },
]))
const keepTempSubtitleItems = computed(() => overrideItems('keep_temp_subtitle', [
  { title: '开启', value: true },
  { title: '关闭', value: false },
]))
const translatePreferenceItems = computed(() => overrideItems(
  'translate_preference',
  TRANSLATE_PREFERENCE_OPTIONS,
  value => TRANSLATE_PREFERENCE_LABELS[value] || value || '未设置',
))
const whisperModelItems = computed(() => overrideItems(
  'faster_whisper_model',
  WHISPER_MODEL_OPTIONS,
  whisperModelLabel,
))
const outputModeItems = computed(() => overrideItems(
  'subtitle_output_mode',
  OUTPUT_MODE_OPTIONS,
  value => OUTPUT_MODE_LABELS[value] || value || '未设置',
))

function overrideValue(key) {
  const overrides = props.aiTaskOverrides || {}
  return Object.prototype.hasOwnProperty.call(overrides, key) ? overrides[key] : INHERIT_VALUE
}

function setOverride(key, value) {
  const next = { ...(props.aiTaskOverrides || {}) }
  if (value === INHERIT_VALUE) {
    delete next[key]
  } else {
    next[key] = value
  }
  emit('update:aiTaskOverrides', next)
}

function resetTaskOverrides() {
  emit('update:aiTaskOverrides', {})
}

function formatTaskOverrides(overrides) {
  if (!overrides || typeof overrides !== 'object') return ''
  const parts = []
  if ('whisper_only' in overrides) parts.push(overrides.whisper_only ? '仅生成字幕（不翻译）' : '不启用仅生成字幕')
  if ('translate_zh' in overrides) parts.push(overrides.translate_zh ? '翻译成中文' : '关闭翻译成中文')
  if ('skip_chinese' in overrides) parts.push(overrides.skip_chinese ? '中文视频不翻译' : '中文视频也翻译')
  if ('translate_preference' in overrides) {
    parts.push(`来源偏好：${TRANSLATE_PREFERENCE_LABELS[overrides.translate_preference] || overrides.translate_preference}`)
  }
  if ('faster_whisper_model' in overrides) {
    parts.push(`Whisper：${whisperModelLabel(overrides.faster_whisper_model)}`)
  }
  if ('subtitle_output_mode' in overrides) {
    parts.push(`输出：${OUTPUT_MODE_LABELS[overrides.subtitle_output_mode] || overrides.subtitle_output_mode}`)
  }
  if ('enable_asr' in overrides) parts.push(overrides.enable_asr ? '允许 ASR' : '禁止 ASR')
  if ('auto_detect_language' in overrides) parts.push(overrides.auto_detect_language ? '自动检测语言' : '沿用元数据语言')
  if ('keep_temp_subtitle' in overrides) parts.push(overrides.keep_temp_subtitle ? '保留临时字幕' : '删除临时字幕')
  return parts.join('、')
}
</script>

<template>
  <VDialog
    :model-value="modelValue"
    :fullscreen="props.mobile"
    :scrollable="props.mobile"
    max-width="860"
    @update:model-value="$emit('update:modelValue', $event)"
  >
    <VCard
      class="ai-task-dialog"
      :class="{ 'smu-mobile-dialog-card': props.mobile }"
      :rounded="props.mobile ? 0 : 'xl'"
    >
      <VCardTitle class="dialog-title">
        <div>
          <FileLabel :text="aiTaskDialogTarget ? `AI 状态 · ${compactTargetName(aiTaskDialogTarget)}` : 'AI 字幕生成状态'" />
          <p>{{ aiSummaryText }} · 状态来自 AI字幕生成(联动版) 队列</p>
        </div>
        <div class="online-title-actions">
          <VBtn
            v-if="aiDialogHasActiveTasks"
            variant="tonal"
            color="error"
            prepend-icon="mdi-cancel"
            :loading="aiCancelling"
            @click="$emit('cancel-dialog-ai-tasks')"
          >
            取消任务
          </VBtn>
          <VBtn
            v-if="aiAvailable && (aiDialogHasScopeTargets || aiTaskDialogTarget || aiDialogTasks.length)"
            variant="tonal"
            color="warning"
            prepend-icon="mdi-robot-happy-outline"
            :disabled="aiDialogHasExistingTasks && !aiDialogSelectedAllowedTasks.length"
            :loading="aiSubmitting"
            @click="$emit('regenerate-dialog-ai-tasks')"
          >
            {{ aiDialogActionText }}
          </VBtn>
          <VBtn
            variant="tonal"
            color="primary"
            icon="mdi-refresh"
            title="刷新任务"
            aria-label="刷新任务"
            :loading="aiTasksLoading"
            @click="$emit('load-ai-tasks')"
          />
        </div>
        <VBtn class="dialog-close-btn" icon="mdi-close" aria-label="关闭任务" variant="text" @click="$emit('update:modelValue', false)" />
      </VCardTitle>
      <VDivider />
      <VCardText>
        <VAlert
          v-if="!aiAvailable"
          class="mb-4"
          type="warning"
          variant="tonal"
          :text="aiStatusDetail"
        />
        <div v-if="aiAvailable && (aiDialogHasScopeTargets || aiTaskDialogTarget || aiDialogTasks.length)" class="ai-task-override-panel">
          <div class="ai-task-override-head">
            <strong>本次任务临时设置</strong>
            <span>默认继承全局，只对本次提交/重新生成生效，不修改全局配置</span>
            <VBtn
              v-if="hasTaskOverrides"
              size="small"
              variant="text"
              density="compact"
              @click="resetTaskOverrides"
            >
              全部恢复继承
            </VBtn>
          </div>
          <div class="ai-task-override-grid">
            <VSelect
              :mobile-layout="false"
              :model-value="overrideValue('translate_zh')"
              :items="translateZhItems"
              label="外语翻译成中文"
              density="compact"
              hide-details
              @update:model-value="setOverride('translate_zh', $event)"
            />
            <VSelect
              :mobile-layout="false"
              :model-value="overrideValue('skip_chinese')"
              :items="skipChineseItems"
              label="中文视频不翻译"
              density="compact"
              hide-details
              @update:model-value="setOverride('skip_chinese', $event)"
            />
            <VSelect
              :mobile-layout="false"
              :model-value="overrideValue('whisper_only')"
              :items="whisperOnlyItems"
              label="仅生成字幕（不翻译）"
              density="compact"
              hide-details
              @update:model-value="setOverride('whisper_only', $event)"
            />
            <VSelect
              :mobile-layout="false"
              :model-value="overrideValue('translate_preference')"
              :items="translatePreferenceItems"
              label="字幕源语言偏好"
              density="compact"
              hide-details
              @update:model-value="setOverride('translate_preference', $event)"
            />
            <VSelect
              :mobile-layout="false"
              :model-value="overrideValue('faster_whisper_model')"
              :items="whisperModelItems"
              label="Whisper 模型"
              density="compact"
              hide-details
              @update:model-value="setOverride('faster_whisper_model', $event)"
            />
            <VSelect
              :mobile-layout="false"
              :model-value="overrideValue('subtitle_output_mode')"
              :items="outputModeItems"
              label="字幕输出模式"
              density="compact"
              hide-details
              @update:model-value="setOverride('subtitle_output_mode', $event)"
            />
            <VSelect
              :mobile-layout="false"
              :model-value="overrideValue('enable_asr')"
              :items="enableAsrItems"
              label="允许 ASR 生成字幕"
              density="compact"
              hide-details
              @update:model-value="setOverride('enable_asr', $event)"
            />
            <VSelect
              :mobile-layout="false"
              :model-value="overrideValue('auto_detect_language')"
              :items="autoDetectLanguageItems"
              label="自动检测语言"
              density="compact"
              hide-details
              @update:model-value="setOverride('auto_detect_language', $event)"
            />
            <VSelect
              :mobile-layout="false"
              :model-value="overrideValue('keep_temp_subtitle')"
              :items="keepTempSubtitleItems"
              label="保留临时原语言字幕"
              density="compact"
              hide-details
              @update:model-value="setOverride('keep_temp_subtitle', $event)"
            />
          </div>
          <p class="ai-task-override-note">
            开启“仅生成字幕（不翻译）”后会忽略“外语翻译成中文”和“中文视频不翻译”的翻译行为，只输出原语言字幕；未选择的项目均继承全局设置。
          </p>
        </div>
        <div v-if="aiAvailable && (aiDialogHasScopeTargets || aiTaskDialogTarget || aiDialogTasks.length)" class="ai-restart-options">
          <VSelect
            :mobile-layout="false"
            :model-value="aiRestartSourcePolicy"
            :items="aiRestartSourceOptions"
            :label="aiDialogSourceLabel"
            density="comfortable"
            hint="改选来源会写入来源变体后缀，如 .aiasr.srt 或 .aiembedded.srt"
            persistent-hint
            @update:model-value="$emit('update:aiRestartSourcePolicy', $event)"
          />
          <VSelect
            :mobile-layout="false"
            v-if="aiRestartSourcePolicy === 'matched_external'"
            :model-value="aiRestartSubtitlePath"
            class="mt-3"
            :items="aiRestartSubtitleOptions"
            label="外挂字幕"
            density="comfortable"
            :hint="aiRestartSubtitleOptions.length ? '使用这条外挂 SRT 作为 AI 翻译来源' : '当前集没有可用于 AI 翻译的 SRT 外挂字幕'"
            persistent-hint
            :disabled="!aiRestartSubtitleOptions.length"
            @update:model-value="$emit('update:aiRestartSubtitlePath', $event)"
          >
            <template #selection="{ item }">
              <span class="text-truncate" :title="item.title">{{ item.title }}</span>
            </template>
            <template #item="{ item, props: optionProps }">
              <VListItem v-bind="optionProps">
                <template #title><span class="text-wrap text-break">{{ item.title }}</span></template>
              </VListItem>
            </template>
          </VSelect>
        </div>
        <div v-if="aiDialogTasks.length" class="ai-task-list">
          <div
            v-for="task in aiDialogTasks"
            :key="task.task_id"
            class="ai-task-row"
            :class="`ai-${task.status}`"
          >
            <VCheckbox
              :model-value="aiSelectedTaskIds"
              :value="task.task_id"
              density="compact"
              hide-details
              :disabled="!isAiTaskAllowed(task)"
              @update:model-value="$emit('update:aiSelectedTaskIds', $event)"
            />
            <div class="ai-task-badge">
              <VIcon :icon="aiTaskIconForTask(task)" />
            </div>
            <div class="ai-task-main">
              <strong><FileLabel :text="task.target_label || task.video_name || '未知视频'" /></strong>
              <span v-if="task.source_asset_name || task.source_subtitle_name">
                <FileLabel :text="`字幕源：${task.source_asset_name || task.source_subtitle_name}`" />
              </span>
              <span v-else>{{ task.resolved_source_label || task.source_policy_label }}</span>
              <span v-if="formatTaskOverrides(task.task_overrides)">临时设置：{{ formatTaskOverrides(task.task_overrides) }}</span>
              <span v-if="task.output_name"><FileLabel :text="`输出：${task.output_name}`" /></span>
              <p>{{ aiStatusText(task) }}</p>
            </div>
            <div class="ai-task-time">
              <VChip size="small" variant="tonal">{{ task.status_label }}</VChip>
              <span>{{ task.complete_time || task.add_time || '-' }}</span>
              <VBtn
                size="small"
                variant="tonal"
                color="warning"
                :disabled="!isAiTaskAllowed(task)"
                :loading="aiSubmitting"
                @click="$emit('regenerate-single-ai-task', task)"
              >
                重新生成
              </VBtn>
            </div>
          </div>
        </div>
        <div v-else class="empty-state">
          当前资源还没有 AI 字幕生成任务。可以点击单集 AI 图标，或使用上方“AI 生成”批量提交。
        </div>
      </VCardText>
    </VCard>
  </VDialog>
</template>

<style scoped>
.ai-task-dialog {
  background: var(--smu-dialog-bg);
  color: var(--smu-text);
  backdrop-filter: blur(16px);
}

.dialog-title {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, auto) 40px;
  align-items: start;
  gap: 12px;
}

.dialog-title > div:first-child {
  min-width: 0;
}

.dialog-title p {
  margin: 4px 0 0;
  color: var(--smu-text-muted);
  font-size: 12px;
  font-weight: 400;
}

.online-title-actions {
  display: flex;
  min-width: 0;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
}

.dialog-close-btn {
  justify-self: end;
}

.ai-task-list {
  display: grid;
  gap: 10px;
}

.ai-restart-options {
  margin-bottom: 14px;
}

.ai-task-override-panel {
  margin-bottom: 14px;
  padding: 12px;
  border: 1px solid var(--smu-border);
  border-radius: 16px;
  background: var(--smu-card-bg-soft);
}

.ai-task-override-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}

.ai-task-override-head strong {
  font-weight: 900;
}

.ai-task-override-head span,
.ai-task-override-note {
  color: var(--smu-text-muted);
  font-size: 12px;
}

.ai-task-override-head .v-btn {
  margin-left: auto;
}

.ai-task-override-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: 10px 12px;
}

.ai-task-override-note {
  margin: 10px 0 0;
  line-height: 1.5;
}

.ai-task-row {
  display: grid;
  grid-template-columns: auto 42px minmax(0, 1fr) auto;
  gap: 12px;
  align-items: center;
  padding: 12px;
  border: 1px solid var(--smu-border);
  border-radius: 18px;
  background: var(--smu-card-bg);
}

.ai-task-row.ai-in_progress,
.ai-task-row.ai-pending {
  border-color: rgba(var(--v-theme-warning), 0.32);
  background: var(--smu-warning-soft);
}

.ai-task-row.ai-completed {
  border-color: rgba(var(--v-theme-success), 0.30);
  background: var(--smu-success-soft);
}

.ai-task-row.ai-failed {
  border-color: rgba(var(--v-theme-error), 0.32);
  background: var(--smu-error-soft);
}

.ai-task-row.ai-cancelled {
  border-color: var(--smu-border-strong);
  background: var(--smu-card-bg-disabled);
}

.ai-task-badge {
  display: grid;
  width: 42px;
  height: 42px;
  place-items: center;
  border-radius: 999px;
  background: var(--smu-accent);
  color: var(--smu-accent-text);
}

.ai-task-main {
  min-width: 0;
}

.ai-task-main strong,
.ai-task-main span,
.ai-task-main p {
  display: block;
}

.ai-task-main strong {
  font-weight: 900;
  word-break: break-word;
}

.ai-task-main span,
.ai-task-main p,
.ai-task-time span {
  color: var(--smu-text-muted);
  font-size: 12px;
}

.ai-task-main p {
  margin: 4px 0 0;
}

.ai-task-time {
  display: grid;
  justify-items: end;
  gap: 6px;
}

.empty-state {
  padding: 28px 18px;
  border-radius: 22px;
  background: var(--smu-card-bg-soft);
  color: var(--smu-text-muted);
  text-align: center;
}

@media (max-width: 900px) {
  .dialog-title {
    white-space: normal;
    overflow-wrap: anywhere;
    grid-template-columns: minmax(0, 1fr) 40px;
  }

  .online-title-actions {
    grid-column: 1 / -1;
    grid-row: 2;
    width: 100%;
    justify-content: flex-end;
  }

  .dialog-close-btn {
    grid-column: 2;
    grid-row: 1;
  }
}

@media (max-width: 720px) {
  .ai-task-list {
    grid-template-columns: minmax(0, 1fr);
    overflow-wrap: anywhere;
  }

  .online-title-actions button:not(:last-child) {
    flex: 1 0 auto;
    min-width: 0;
    padding-inline: 8px;
    letter-spacing: normal;
  }

  .ai-task-row {
    grid-template-columns: auto 42px minmax(0, 1fr);
  }

  .ai-task-time {
    grid-column: 1 / -1;
    justify-items: start;
  }
}
</style>
