<template>
  <main class="app-shell">
    <section class="hero">
      <div>
        <p class="eyebrow">本地 Langfuse 轨迹工作台</p>
        <h1>Trace Viewer</h1>
        <p>本地扫描多项目 Langfuse，按项目查看会话，进入详情页分析结构化步骤与人工标注。</p>
      </div>
      <div class="hero-actions">
        <button class="primary" :disabled="!!busy" @click="scanRecent7d">
          {{ busy === 'scan-7d' ? '正在启动扫描...' : '扫描最近 7 天' }}
        </button>
        <button class="secondary" :disabled="!!busy" @click="scanAllProjects">
          {{ busy === 'scan-all' ? '正在启动扫描...' : '扫描全部启用项目' }}
        </button>
        <button class="secondary" :disabled="!!busy" @click="reloadKeys">重新读取 APIkey.md</button>
      </div>
    </section>

    <p v-if="error" class="error-text">{{ error }}</p>
    <p v-if="toast" class="toast">{{ toast }}</p>

    <section v-if="scanJobs.length" class="panel jobs-panel">
      <div class="panel-title">
        <h2>扫描任务</h2>
        <button class="ghost" :disabled="busy === 'jobs'" @click="loadScanJobs">刷新任务</button>
      </div>
      <div class="job-row" v-for="job in scanJobs" :key="job.id">
        <span class="label" :class="job.status">{{ statusText(job.status) }}</span>
        <strong>{{ scanTypeText(job.scan_type) }}</strong>
        <span>导入 {{ job.imported_sessions }} 个 / 失败 {{ job.failed_sessions }} 个</span>
        <span>{{ job.started_at || job.created_at }}</span>
      </div>
    </section>

    <section v-if="view === 'list'" class="list-layout">
      <aside class="panel project-sidebar">
        <div class="panel-title">
          <h2>项目</h2>
          <button class="ghost" :disabled="!!busy" @click="loadProjects">刷新</button>
        </div>
        <button
          v-for="project in projects"
          :key="project.id"
          class="project-card"
          :class="{ active: selectedProjectId === project.id }"
          @click="selectProject(project.id)"
        >
          <strong>{{ project.name }}</strong>
          <span>{{ project.enabled ? '已启用' : '已停用' }}</span>
          <small>最近扫描：{{ project.last_scan_at || '暂无' }}</small>
        </button>
      </aside>

      <section class="panel session-list-panel">
        <div class="panel-title">
          <div>
            <h2>{{ selectedProjectName || '会话列表' }}</h2>
            <p class="meta">默认展示第一个项目；点击左侧项目切换会话列表。</p>
          </div>
          <div class="panel-actions">
            <button class="secondary" :disabled="!!busy || !selectedProjectId" @click="scanSelectedProject">扫描当前项目</button>
            <button class="ghost" :disabled="!!busy" @click="loadSessions">刷新会话</button>
          </div>
        </div>

        <div class="stats-grid compact">
          <article class="stat-card"><span>项目数</span><strong>{{ projects.length }}</strong></article>
          <article class="stat-card"><span>当前项目会话</span><strong>{{ total }}</strong></article>
          <article class="stat-card"><span>本页会话</span><strong>{{ sessions.length }}</strong></article>
          <article class="stat-card danger"><span>失败步骤</span><strong>{{ sessions.reduce((sum, item) => sum + Number(item.error_steps || 0), 0) }}</strong></article>
        </div>

        <div class="filters">
          <select v-model="filters.label" @change="resetAndLoad">
            <option value="">全部标注</option>
            <option value="pass">通过</option>
            <option value="fail">失败</option>
            <option value="pending">待定</option>
          </select>
          <select v-model="filters.status" @change="resetAndLoad">
            <option value="">全部状态</option>
            <option value="success">成功</option>
            <option value="error">错误</option>
            <option value="unknown">未知</option>
            <option value="completed">已完成</option>
          </select>
          <input v-model.trim="filters.keyword" placeholder="搜索问题、输出或会话 ID" @keyup.enter="resetAndLoad" />
          <button class="secondary" @click="resetAndLoad">应用筛选</button>
        </div>

        <div class="session-table-head">
          <span>会话</span><span>标注</span><span>步骤</span><span>时间</span>
        </div>
        <button
          v-for="session in sessions"
          :key="session.id"
          class="session-row"
          @click="openDetail(session.id)"
        >
          <span>
            <strong>{{ shortText(session.user_query || session.langfuse_session_id, 120) }}</strong>
            <em>{{ shortText(session.final_output || '暂无最终输出摘要', 180) }}</em>
          </span>
          <span class="label" :class="session.label || 'none'">
            {{ labelText(session.label) }}
            <small v-if="session.annotation_stale">可能过期</small>
          </span>
          <span>{{ session.total_steps }} 步 / {{ session.error_steps }} 错误</span>
          <span>{{ session.session_started_at || session.imported_at }}</span>
        </button>

        <div class="pagination">
          <button class="secondary" :disabled="page <= 1" @click="changePage(page - 1)">上一页</button>
          <span>第 {{ page }} 页 · 共 {{ total }} 条</span>
          <button class="secondary" :disabled="page * size >= total" @click="changePage(page + 1)">下一页</button>
        </div>
      </section>
    </section>

    <section v-else class="detail-page">
      <button class="back-button" @click="backToList">← 返回会话列表</button>
      <section class="panel detail-panel">
        <div class="panel-title">
          <div>
            <h2>会话详情</h2>
            <p class="meta">这里只展示结构化摘要，不展示完整原始内容。</p>
          </div>
          <div class="panel-actions">
            <button class="secondary" :disabled="!!busy" @click="reparseSelected">重新解析</button>
            <button class="ghost" :disabled="!!busy" @click="cleanupOldData">清理 30 天前数据</button>
          </div>
        </div>

        <p v-if="!selected" class="meta">正在加载会话详情...</p>
        <template v-else>
          <div class="detail-summary">
            <div class="summary-card">
              <p class="eyebrow">会话问题</p>
              <h3>{{ shortText(selected.user_query || selected.langfuse_session_id, 220) }}</h3>
              <p>{{ shortText(selected.final_output || '暂无最终输出摘要', 500) }}</p>
              <p class="meta">项目：{{ selected.project_name }} · 解析器：{{ selected.parser_version }} · Token：{{ selected.total_tokens }}</p>
            </div>

            <form class="annotation" @submit.prevent="saveSelectedAnnotation">
              <label>标注结果
                <select v-model="annotation.label">
                  <option value="pending">待定</option>
                  <option value="pass">通过</option>
                  <option value="fail">失败</option>
                </select>
              </label>
              <label>标签
                <input v-model="annotation.tagsText" placeholder="逗号分隔，如 权限,DSL" />
              </label>
              <label>标注人
                <input v-model="annotation.annotator_name" placeholder="local" />
              </label>
              <label>备注
                <textarea v-model="annotation.note" rows="3" placeholder="记录失败原因或复盘结论" />
              </label>
              <p v-if="annotationIsStale" class="warning">底层解析版本已变化，当前标注可能已过期。</p>
              <button class="primary" :disabled="!!busy">保存标注</button>
            </form>
          </div>

          <div v-if="history.length" class="history-strip">
            <span v-for="item in history" :key="item.id">{{ labelText(item.to_label) }} · {{ item.annotator_name }} · {{ item.created_at }}</span>
          </div>

          <div class="tabs">
            <button :class="{ active: detailTab === 'steps' }" @click="detailTab = 'steps'">执行步骤</button>
            <button :class="{ active: detailTab === 'io' }" @click="detailTab = 'io'">输入输出</button>
            <button :class="{ active: detailTab === 'analysis' }" @click="detailTab = 'analysis'">分析报告</button>
          </div>

          <section v-if="detailTab === 'steps'" class="steps-section">
            <div class="section-title">
              <h3>执行步骤</h3>
              <p class="meta">按解析后的步骤展示工具、状态、耗时、Token 与输入/输出摘要。</p>
            </div>
            <article v-for="step in stepTree" :key="step.id" class="step" :class="step.status" :style="{ marginLeft: `${step.depth * 18}px` }">
              <div class="step-head">
                <strong>#{{ step.step_index }} {{ step.tool_name || '未知步骤' }}</strong>
                <span>{{ categoryText(step.category) }} · {{ statusText(step.status) }} · {{ step.duration_ms || 0 }}ms · {{ step.total_tokens }} token</span>
              </div>
              <p v-if="step.input_summary"><b>输入摘要：</b>{{ shortText(step.input_summary, 420) }}</p>
              <p v-if="step.output_summary"><b>输出摘要：</b>{{ shortText(step.output_summary, 520) }}</p>
              <p v-if="step.error_message" class="error-inline"><b>错误信息：</b>{{ shortText(step.error_message, 420) }}</p>
            </article>
          </section>

          <section v-else-if="detailTab === 'io'" class="io-section">
            <div class="section-title">
              <h3>输入输出</h3>
              <p class="meta">展示清洗后的 trace / observation 输入输出，只保留可读的关键 JSON 字段。</p>
            </div>
            <article v-for="item in traceIo" :key="item.id" class="io-card" :class="item.status">
              <div class="step-head">
                <strong>{{ item.name || '未命名节点' }}</strong>
                <span>{{ item.type }} · {{ statusText(item.status) }}</span>
              </div>
              <div class="json-grid">
                <div>
                  <h4>输入 JSON</h4>
                  <pre>{{ formatJson(item.input_json) }}</pre>
                </div>
                <div>
                  <h4>输出 JSON</h4>
                  <pre>{{ formatJson(item.output_json) }}</pre>
                </div>
              </div>
              <p v-if="item.error_message" class="error-inline"><b>错误信息：</b>{{ item.error_message }}</p>
            </article>
            <p v-if="!traceIo.length" class="meta">暂无输入输出记录，可点击“重新解析”从本地原始数据重建。</p>
          </section>

          <section v-else class="analysis-section">
            <div class="section-title report-title">
              <div>
                <h3>分析报告</h3>
                <p class="meta">当前先使用本地模板报告；后续可接入 LLM 基于标准分析输入生成更完整报告。</p>
              </div>
              <button class="primary" :disabled="!!busy" @click="generateSelectedAnalysis">
                {{ analysis ? '重新生成报告' : '生成分析报告' }}
              </button>
            </div>
            <article v-if="analysis" class="markdown-report" v-html="renderMarkdown(analysis.markdown_report)"></article>
            <p v-else class="meta">还没有分析报告。</p>
          </section>
        </template>
      </section>
    </section>
  </main>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import {
  cleanupData,
  generateAnalysis,
  getAnalysis,
  getAnnotationHistory,
  getScanJob,
  getSession,
  getTraceIo,
  listProjects,
  listScanJobs,
  listSessions,
  reloadProjects,
  reparseSession,
  runProjectScan,
  runScan7d,
  runScanAll,
  saveAnnotation,
} from './api.js'

const projects = ref([])
const sessions = ref([])
const scanJobs = ref([])
const selected = ref(null)
const history = ref([])
const traceIo = ref([])
const analysis = ref(null)
const detailTab = ref('steps')
const busy = ref(null)
const error = ref('')
const toast = ref('')
const total = ref(0)
const page = ref(1)
const size = ref(20)
const view = ref('list')
const selectedProjectId = ref('')
const filters = reactive({ label: '', status: '', keyword: '' })
const annotation = reactive({ label: 'pending', tagsText: '', note: '', annotator_name: 'local' })
let jobPollTimer = 0

const selectedProjectName = computed(() => projects.value.find((project) => project.id === selectedProjectId.value)?.name || '')

const annotationIsStale = computed(() => {
  const saved = selected.value?.annotation
  return Boolean(saved?.parser_version_at_annotation && saved.parser_version_at_annotation !== selected.value?.parser_version)
})

const stepTree = computed(() => {
  const steps = selected.value?.steps || []
  const byParent = new Map()
  steps.forEach((step) => {
    const parent = step.parent_step_id || 0
    if (!byParent.has(parent)) byParent.set(parent, [])
    byParent.get(parent).push(step)
  })
  const walk = (parent, depth, out) => {
    ;(byParent.get(parent) || []).forEach((step) => {
      out.push({ ...step, depth })
      walk(step.id, depth + 1, out)
    })
    return out
  }
  const nested = walk(0, 0, [])
  return nested.length ? nested : steps.map((step) => ({ ...step, depth: 0 }))
})

function shortText(value, max = 160) {
  const text = String(value || '')
  return text.length > max ? `${text.slice(0, max)}...` : text
}

function labelText(label) {
  return { pass: '通过', fail: '失败', pending: '待定' }[label] || '未标注'
}

function statusText(status) {
  return { success: '成功', running: '运行中', pending: '等待中', partial: '部分成功', failed: '失败', error: '错误', unknown: '未知', completed: '已完成' }[status] || status || '未知'
}

function scanTypeText(type) {
  return { 'manual-all': '手动扫描全部', 'manual-project': '手动扫描项目', 'manual-once': '手动扫描样本', manual: '手动扫描' }[type] || type || '扫描任务'
}

function categoryText(category) {
  return { output: '输出', execute: '执行', explore: '探索', analyze: '分析', retry: '重试', error: '错误', unknown: '未知' }[category] || category || '未知'
}

function formatJson(value) {
  if (value === null || value === undefined || value === '') return '无'
  if (typeof value === 'string') {
    try {
      return JSON.stringify(JSON.parse(value), null, 2)
    } catch {
      return value
    }
  }
  return JSON.stringify(value, null, 2)
}

function renderMarkdown(markdown) {
  return String(markdown || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/^# (.*)$/gm, '<h1>$1</h1>')
    .replace(/^## (.*)$/gm, '<h2>$1</h2>')
    .replace(/^### (.*)$/gm, '<h3>$1</h3>')
    .replace(/^[-*] (.*)$/gm, '<li>$1</li>')
    .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
    .replace(/\n/g, '<br />')
}

function setToast(message) {
  toast.value = message
  window.setTimeout(() => {
    if (toast.value === message) toast.value = ''
  }, 4500)
}

async function withBusy(name, action) {
  busy.value = name
  error.value = ''
  try {
    return await action()
  } catch (err) {
    error.value = err.message
  } finally {
    busy.value = null
  }
}

async function loadProjects() {
  const data = await listProjects()
  projects.value = data.items || []
  if (!selectedProjectId.value && projects.value.length) {
    selectedProjectId.value = projects.value[0].id
  }
}

async function loadScanJobs() {
  const data = await listScanJobs()
  scanJobs.value = data.items || []
}

async function loadSessions() {
  const data = await listSessions({
    project_id: selectedProjectId.value,
    label: filters.label,
    status: filters.status,
    keyword: filters.keyword,
    page: page.value,
    size: size.value,
  })
  sessions.value = data.items || []
  total.value = data.total || 0
}

async function reloadKeys() {
  await withBusy('reload', async () => {
    const data = await reloadProjects()
    projects.value = data.items || []
    if (!selectedProjectId.value && projects.value.length) selectedProjectId.value = projects.value[0].id
    setToast(`已从 APIkey.md 读取 ${data.loaded_projects} 个项目`)
    await loadSessions()
  })
}

async function selectProject(projectId) {
  selectedProjectId.value = projectId
  page.value = 1
  await loadSessions()
}

async function resetAndLoad() {
  page.value = 1
  await loadSessions()
}

async function changePage(nextPage) {
  page.value = nextPage
  await loadSessions()
}

function pollJob(jobId) {
  window.clearInterval(jobPollTimer)
  jobPollTimer = window.setInterval(async () => {
    try {
      const job = await getScanJob(jobId)
      await loadScanJobs()
      if (!['pending', 'running'].includes(job.status)) {
        window.clearInterval(jobPollTimer)
        setToast(`扫描${statusText(job.status)}：导入 ${job.imported_sessions} 个，失败 ${job.failed_sessions} 个`)
        await Promise.all([loadProjects(), loadSessions()])
      }
    } catch (err) {
      window.clearInterval(jobPollTimer)
      error.value = err.message
    }
  }, 1200)
}

async function scanRecent7d() {
  await withBusy('scan-7d', async () => {
    const result = await runScan7d()
    setToast(`最近 7 天扫描任务已启动：${result.job_id}`)
    await loadScanJobs()
    pollJob(result.job_id)
  })
}

async function scanAllProjects() {
  await withBusy('scan-all', async () => {
    const result = await runScanAll()
    setToast(`扫描任务已启动：${result.job_id}`)
    await loadScanJobs()
    pollJob(result.job_id)
  })
}

async function scanSelectedProject() {
  if (!selectedProjectId.value) return
  await withBusy('scan-project', async () => {
    const result = await runProjectScan(selectedProjectId.value)
    setToast(`当前项目扫描已启动：${result.job_id}`)
    await loadScanJobs()
    pollJob(result.job_id)
  })
}

async function openDetail(sessionId) {
  view.value = 'detail'
  await withBusy('detail', async () => {
    selected.value = await getSession(sessionId)
    const saved = selected.value.annotation || {}
    annotation.label = saved.label || 'pending'
    annotation.tagsText = (saved.tags || []).join(',')
    annotation.note = saved.note || ''
    annotation.annotator_name = saved.annotator_name || 'local'
    const historyData = await getAnnotationHistory(sessionId)
    history.value = historyData.items || []
    const traceIoData = await getTraceIo(sessionId)
    traceIo.value = traceIoData.items || []
    try {
      analysis.value = await getAnalysis(sessionId)
    } catch {
      analysis.value = null
    }
  })
}

function backToList() {
  view.value = 'list'
}

async function saveSelectedAnnotation() {
  if (!selected.value) return
  await withBusy('annotation', async () => {
    await saveAnnotation(selected.value.id, {
      label: annotation.label,
      tags: annotation.tagsText.split(',').map((item) => item.trim()).filter(Boolean),
      note: annotation.note,
      annotator_name: annotation.annotator_name || 'local',
    })
    await openDetail(selected.value.id)
    await loadSessions()
    setToast('标注已保存')
  })
}

async function generateSelectedAnalysis() {
  if (!selected.value) return
  await withBusy('analysis', async () => {
    analysis.value = await generateAnalysis(selected.value.id)
    detailTab.value = 'analysis'
    setToast('分析报告已生成')
  })
}

async function reparseSelected() {
  if (!selected.value) return
  await withBusy('reparse', async () => {
    await reparseSession(selected.value.id)
    await openDetail(selected.value.id)
    await loadSessions()
    setToast('已使用本地原始数据重新解析')
  })
}

async function cleanupOldData() {
  await withBusy('cleanup', async () => {
    const result = await cleanupData({ retention_days: 30, vacuum_after_cleanup: false })
    await loadSessions()
    setToast(`已清理 ${result.deleted_sessions} 个过期会话`)
  })
}

onMounted(async () => {
  await loadProjects()
  await Promise.all([loadSessions(), loadScanJobs()])
})
</script>
