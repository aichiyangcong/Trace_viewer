<template>
  <div class="app">
    <!-- Top Navbar -->
    <header class="navbar">
      <div class="navbar-brand">
        <svg class="brand-icon" width="18" height="18" viewBox="0 0 18 18" fill="none">
          <circle cx="9" cy="9" r="8" fill="#143c35"/>
          <circle cx="9" cy="9" r="4" fill="#fff9ee"/>
        </svg>
        <span class="brand-name">Trace Viewer</span>
      </div>
      <div class="navbar-center">
        <span v-if="toast" class="toast-inline">{{ toast }}</span>
        <span v-if="error" class="error-inline-nav">{{ error }}</span>
      </div>
      <div class="navbar-actions">
        <button class="btn-nav" :disabled="!!busy" @click="scanRecent7d">
          {{ busy === 'scan-7d' ? '扫描中…' : '扫描最近 7 天' }}
        </button>
        <button class="btn-nav" :disabled="!!busy" @click="scanAllProjects">
          {{ busy === 'scan-all' ? '扫描中…' : '扫描全部项目' }}
        </button>
        <button class="btn-nav-ghost" :disabled="!!busy" @click="reloadKeys">重新读取 APIkey</button>
      </div>
    </header>

    <!-- 3-column layout -->
    <div class="main-layout">

      <!-- Col 1: Side nav -->
      <nav class="side-nav">
        <button class="nav-item" :class="{ active: navSection === 'sessions' }" @click="navSection = 'sessions'">
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none"><rect x="1" y="2" width="14" height="3" rx="1.5" fill="currentColor" opacity=".7"/><rect x="1" y="7" width="14" height="3" rx="1.5" fill="currentColor"/><rect x="1" y="12" width="9" height="2" rx="1" fill="currentColor" opacity=".5"/></svg>
          <span>Session<br>查看</span>
        </button>
        <button class="nav-item" :class="{ active: navSection === 'experiments' }" @click="navSection = 'experiments'">
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none"><path d="M6 2v5L2.5 13h11L10 7V2" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" fill="none"/><path d="M5.5 2h5" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg>
          <span>实验</span>
        </button>
        <button class="nav-item" :class="{ active: navSection === 'datasets' }" @click="navSection = 'datasets'">
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none"><ellipse cx="8" cy="5" rx="5" ry="2" stroke="currentColor" stroke-width="1.4"/><path d="M3 5v3c0 1.1 2.24 2 5 2s5-.9 5-2V5" stroke="currentColor" stroke-width="1.4"/><path d="M3 8v3c0 1.1 2.24 2 5 2s5-.9 5-2V8" stroke="currentColor" stroke-width="1.4"/></svg>
          <span>数据集</span>
        </button>
      </nav>

      <!-- Col 2: Project panel -->
      <aside class="project-panel" v-if="navSection === 'sessions'">
        <div class="project-panel-header">
          <span class="project-count">{{ projects.length }} 个项目</span>
          <button class="btn-icon-sm" :disabled="!!busy" @click="loadProjects" title="刷新项目">
            <svg width="13" height="13" viewBox="0 0 13 13" fill="none"><path d="M11.5 6.5A5 5 0 1 1 6.5 1.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><polyline points="9,1 11.5,1 11.5,3.5" fill="currentColor"/></svg>
          </button>
        </div>
        <div class="project-list">
          <button
            v-for="project in projects"
            :key="project.id"
            class="project-item"
            :class="{ active: selectedProjectId === project.id }"
            @click="selectProject(project.id)"
          >
            <span class="project-name">{{ project.name }}</span>
            <span class="project-status" :class="project.enabled ? 'on' : 'off'">
              {{ project.enabled ? '启用' : '停用' }}
            </span>
          </button>
        </div>

        <!-- Scan jobs mini panel -->
        <div v-if="scanJobs.length" class="jobs-mini">
          <div class="jobs-mini-header">
            <span>扫描任务</span>
            <button class="btn-text" @click="loadScanJobs">刷新</button>
          </div>
          <div v-for="job in scanJobs.slice(0, 3)" :key="job.id" class="job-mini-row">
            <span class="job-status-dot" :class="job.status"></span>
            <span class="job-label">{{ scanTypeText(job.scan_type) }}</span>
            <span class="job-stat">+{{ job.imported_sessions }}</span>
          </div>
        </div>
      </aside>

      <!-- Col 3: Content area -->
      <main class="content-area">

        <!-- ── SESSION VIEW ── -->
        <template v-if="navSection === 'sessions'">

          <!-- LIST view -->
          <div v-if="view === 'list'" class="session-list-view">
            <div class="content-header">
              <div class="content-title-row">
                <h2 class="content-title">{{ selectedProjectName || 'Session 列表' }}</h2>
                <span v-if="total > 0" class="session-total-badge">共 {{ total }} 次会话</span>
              </div>
              <div class="content-header-actions">
                <button class="btn-sm-secondary" :disabled="!!busy || !selectedProjectId" @click="scanSelectedProject">
                  扫描当前项目
                </button>
                <button class="btn-sm-ghost" :disabled="!!busy" @click="loadSessions">刷新</button>
              </div>
            </div>

            <!-- Search bar -->
            <div class="search-row">
              <div class="search-box">
                <svg class="search-icon" width="14" height="14" viewBox="0 0 14 14" fill="none"><circle cx="6" cy="6" r="4.5" stroke="currentColor" stroke-width="1.4"/><line x1="9.5" y1="9.5" x2="13" y2="13" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg>
                <input
                  v-model.trim="filters.keyword"
                  placeholder="搜索 TraceID / Session ID"
                  @keyup.enter="resetAndLoad"
                  class="search-input"
                />
              </div>
              <select v-model="filters.label" @change="resetAndLoad" class="filter-select">
                <option value="">全部标注</option>
                <option value="pass">通过</option>
                <option value="fail">失败</option>
                <option value="pending">待定</option>
              </select>
              <select v-model="filters.status" @change="resetAndLoad" class="filter-select">
                <option value="">全部状态</option>
                <option value="success">成功</option>
                <option value="error">错误</option>
                <option value="completed">已完成</option>
              </select>
              <button class="btn-sm-primary" @click="resetAndLoad">筛选</button>
            </div>

            <!-- Table -->
            <div class="table-wrap">
              <table class="session-table">
                <thead>
                  <tr>
                    <th class="col-num">#</th>
                    <th class="col-id">Session ID</th>
                    <th class="col-date">Created At</th>
                    <th class="col-traces">Traces</th>
                    <th class="col-usage">Usage</th>
                    <th class="col-conv">Conv-cy</th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="(session, idx) in sessions"
                    :key="session.id"
                    class="table-row"
                    @click="openDetail(session.id)"
                  >
                    <td class="col-num td-muted">{{ (page - 1) * size + idx + 1 }}</td>
                    <td class="col-id">
                      <div class="id-cell">
                        <span class="session-id-text">{{ shortText(session.langfuse_session_id || session.id, 32) }}</span>
                        <span v-if="session.user_query" class="session-query-text">{{ shortText(session.user_query, 72) }}</span>
                      </div>
                    </td>
                    <td class="col-date td-mono">{{ formatDate(session.session_started_at || session.imported_at) }}</td>
                    <td class="col-traces">
                      <span class="traces-cell">
                        {{ session.total_steps }}
                        <span v-if="session.error_steps > 0" class="err-count">/ {{ session.error_steps }} 错</span>
                      </span>
                    </td>
                    <td class="col-usage td-muted">{{ session.total_tokens ? session.total_tokens.toLocaleString() : '—' }}</td>
                    <td class="col-conv">
                      <span class="label-pill" :class="session.label || 'none'">{{ labelText(session.label) }}</span>
                    </td>
                  </tr>
                  <tr v-if="!sessions.length && !busy">
                    <td colspan="6" class="empty-row">暂无会话数据，请先扫描项目</td>
                  </tr>
                  <tr v-if="busy === 'detail'">
                    <td colspan="6" class="empty-row">加载中…</td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div class="pagination">
              <button class="btn-pag" :disabled="page <= 1" @click="changePage(page - 1)">‹ 上一页</button>
              <span class="pag-info">第 {{ page }} 页 · 共 {{ total }} 条</span>
              <button class="btn-pag" :disabled="page * size >= total" @click="changePage(page + 1)">下一页 ›</button>
            </div>
          </div>

          <!-- DETAIL view -->
          <div v-else class="detail-view">
            <div class="detail-nav-row">
              <button class="btn-back" @click="backToList">← 返回</button>
              <div class="detail-header-actions">
                <button class="btn-sm-secondary" :disabled="!!busy" @click="reparseSelected">重新解析</button>
                <button class="btn-sm-ghost" :disabled="!!busy" @click="cleanupOldData">清理旧数据</button>
              </div>
            </div>

            <div v-if="selected" class="detail-page">
              <div class="detail-title-block">
                <h2 class="detail-page-title">
                  Session 详情
                  <span class="detail-convcy">(Conv-cy: {{ shortText(selected.langfuse_session_id, 48) }})</span>
                </h2>
                <p class="detail-meta-row">
                  <span>{{ selected.project_name }}</span>
                  <span class="meta-sep">·</span>
                  <span>解析器 {{ selected.parser_version }}</span>
                  <span class="meta-sep">·</span>
                  <span>{{ selected.total_tokens ? selected.total_tokens.toLocaleString() : 0 }} tokens</span>
                  <span class="meta-sep">·</span>
                  <span class="status-dot-text" :class="selected.status">{{ statusText(selected.status) }}</span>
                </p>
              </div>

              <!-- 4 tabs -->
              <div class="conv-tabs">
                <button :class="{ active: detailTab === 'dialogue' }" @click="detailTab = 'dialogue'">Task对话</button>
                <button :class="{ active: detailTab === 'ai-summary' }" @click="detailTab = 'ai-summary'">AI分析总结</button>
                <button :class="{ active: detailTab === 'query-dist' }" @click="detailTab = 'query-dist'">Query场景分布</button>
                <button :class="{ active: detailTab === 'errors' }" @click="detailTab = 'errors'">常见错误分类</button>
              </div>

              <!-- Tab 1: Task对话 — 左右分栏 -->
              <div v-if="detailTab === 'dialogue'" class="conv-split">
                <!-- Left: input messages -->
                <div class="conv-panel conv-panel-left">
                  <div class="conv-panel-header">输入消息</div>
                  <div class="conv-table-wrap">
                    <table class="conv-table">
                      <thead>
                        <tr>
                          <th class="col-role">Role</th>
                          <th>Content</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr
                          v-for="(msg, idx) in conversation.input_messages"
                          :key="idx"
                          class="msg-row"
                        >
                          <td class="col-role">
                            <span class="role-badge" :class="msg.role">{{ msg.role }}</span>
                          </td>
                          <td class="col-content">
                            <div class="msg-content">{{ msg.content }}</div>
                          </td>
                        </tr>
                        <tr v-if="!conversation.input_messages?.length && !busy">
                          <td colspan="2" class="empty-row">暂无输入消息，请先重新解析</td>
                        </tr>
                        <tr v-if="busy === 'detail'">
                          <td colspan="2" class="empty-row">加载中…</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>

                <!-- Right: AI output -->
                <div class="conv-panel conv-panel-right">
                  <div class="conv-panel-header">AI 回复</div>
                  <div class="conv-table-wrap">
                    <table class="conv-table">
                      <thead>
                        <tr>
                          <th class="col-type">类型</th>
                          <th class="col-name">名称</th>
                          <th class="col-desc">描述</th>
                          <th>内容</th>
                        </tr>
                      </thead>
                      <tbody>
                        <template v-for="(out, oi) in conversation.output_messages" :key="oi">
                          <!-- Tool call rows (one row per tool call) -->
                          <tr
                            v-for="(tc, ti) in out.tool_calls"
                            :key="`tc-${oi}-${ti}`"
                            class="out-row out-tool-call"
                          >
                            <td><span class="type-badge tool-call">tool calls</span></td>
                            <td class="col-name">{{ tc.name || '—' }}</td>
                            <td class="col-desc">{{ tc.args?.description || '—' }}</td>
                            <td class="col-content-right">{{ getArgContent(tc.args) }}</td>
                          </tr>
                          <!-- Reasoning row -->
                          <tr
                            v-if="out.reasoning_content"
                            :key="`reason-${oi}`"
                            class="out-row out-reasoning"
                          >
                            <td><span class="type-badge reasoning">推理过程</span></td>
                            <td class="col-name">—</td>
                            <td colspan="2" class="col-content-right">{{ out.reasoning_content }}</td>
                          </tr>
                          <!-- Plain text reply (only when no tool calls) -->
                          <tr
                            v-if="out.content && !out.tool_calls?.length"
                            :key="`text-${oi}`"
                            class="out-row out-text"
                          >
                            <td><span class="type-badge text-reply">文本回复</span></td>
                            <td class="col-name">—</td>
                            <td colspan="2" class="col-content-right">{{ out.content }}</td>
                          </tr>
                        </template>
                        <tr v-if="!conversation.output_messages?.length && !busy">
                          <td colspan="4" class="empty-row">暂无 AI 回复</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>

              <!-- Tab 2–4 placeholders -->
              <div v-else-if="detailTab === 'ai-summary'" class="tab-placeholder">
                <svg width="40" height="40" viewBox="0 0 40 40" fill="none"><rect x="4" y="8" width="32" height="5" rx="2.5" fill="#aab8b4" opacity=".5"/><rect x="4" y="17" width="32" height="5" rx="2.5" fill="#aab8b4"/><rect x="4" y="26" width="20" height="4" rx="2" fill="#aab8b4" opacity=".4"/></svg>
                <p>AI分析总结 — 即将推出</p>
              </div>
              <div v-else-if="detailTab === 'query-dist'" class="tab-placeholder">
                <svg width="40" height="40" viewBox="0 0 40 40" fill="none"><circle cx="20" cy="20" r="14" stroke="#aab8b4" stroke-width="2.5"/><path d="M20 6v14l9.9 9.9" stroke="#aab8b4" stroke-width="2.5" stroke-linecap="round"/></svg>
                <p>Query场景分布 — 即将推出</p>
              </div>
              <div v-else-if="detailTab === 'errors'" class="tab-placeholder">
                <svg width="40" height="40" viewBox="0 0 40 40" fill="none"><path d="M20 6L36 32H4L20 6z" stroke="#aab8b4" stroke-width="2.5" stroke-linejoin="round" fill="none"/><line x1="20" y1="16" x2="20" y2="24" stroke="#aab8b4" stroke-width="2.5" stroke-linecap="round"/><circle cx="20" cy="28" r="1.5" fill="#aab8b4"/></svg>
                <p>常见错误分类 — 即将推出</p>
              </div>
            </div>

            <p v-else class="empty-section">正在加载…</p>
          </div>

        </template>

        <!-- ── EXPERIMENTS placeholder ── -->
        <div v-else-if="navSection === 'experiments'" class="placeholder-page">
          <svg width="48" height="48" viewBox="0 0 48 48" fill="none"><path d="M18 6v15L8 39h32L30 21V6" stroke="#aab8b4" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/><path d="M16 6h16" stroke="#aab8b4" stroke-width="2.5" stroke-linecap="round"/></svg>
          <h3>实验</h3>
          <p>功能即将推出</p>
        </div>

        <!-- ── DATASETS placeholder ── -->
        <div v-else-if="navSection === 'datasets'" class="placeholder-page">
          <svg width="48" height="48" viewBox="0 0 48 48" fill="none"><ellipse cx="24" cy="14" rx="15" ry="6" stroke="#aab8b4" stroke-width="2.5"/><path d="M9 14v8c0 3.3 6.7 6 15 6s15-2.7 15-6v-8" stroke="#aab8b4" stroke-width="2.5"/><path d="M9 22v8c0 3.3 6.7 6 15 6s15-2.7 15-6v-8" stroke="#aab8b4" stroke-width="2.5"/></svg>
          <h3>数据集</h3>
          <p>功能即将推出</p>
        </div>

      </main>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import {
  cleanupData,
  generateAnalysis,
  getAnalysis,
  getAnnotationHistory,
  getConversation,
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

const navSection = ref('sessions')
const projects = ref([])
const sessions = ref([])
const scanJobs = ref([])
const selected = ref(null)
const history = ref([])
const traceIo = ref([])
const analysis = ref(null)
const conversation = ref({ input_messages: [], output_messages: [] })
const detailTab = ref('dialogue')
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

const selectedProjectName = computed(() => projects.value.find(p => p.id === selectedProjectId.value)?.name || '')

const annotationIsStale = computed(() => {
  const saved = selected.value?.annotation
  return Boolean(saved?.parser_version_at_annotation && saved.parser_version_at_annotation !== selected.value?.parser_version)
})

const stepTree = computed(() => {
  const steps = selected.value?.steps || []
  const byParent = new Map()
  steps.forEach(s => {
    const parent = s.parent_step_id || 0
    if (!byParent.has(parent)) byParent.set(parent, [])
    byParent.get(parent).push(s)
  })
  const walk = (parent, depth, out) => {
    ;(byParent.get(parent) || []).forEach(s => { out.push({ ...s, depth }); walk(s.id, depth + 1, out) })
    return out
  }
  const nested = walk(0, 0, [])
  return nested.length ? nested : steps.map(s => ({ ...s, depth: 0 }))
})

function shortText(value, max = 160) {
  const text = String(value || '')
  return text.length > max ? `${text.slice(0, max)}…` : text
}

function formatDate(value) {
  if (!value) return '—'
  const d = new Date(value)
  if (isNaN(d)) return value
  return d.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

function labelText(label) {
  return { pass: '通过', fail: '失败', pending: '待定' }[label] || '未标注'
}

function statusText(status) {
  return { success: '成功', running: '运行中', pending: '等待中', partial: '部分成功', failed: '失败', error: '错误', unknown: '未知', completed: '已完成' }[status] || status || '未知'
}

function scanTypeText(type) {
  return { 'manual-all': '扫全部', 'manual-project': '扫项目', 'manual-once': '扫样本', 'manual-7d': '扫7天' }[type] || type || '扫描'
}

function categoryText(category) {
  return { output: '输出', execute: '执行', explore: '探索', analyze: '分析', retry: '重试', error: '错误', unknown: '未知' }[category] || category || '未知'
}

function formatJson(value) {
  if (value === null || value === undefined || value === '') return '无'
  if (typeof value === 'string') { try { return JSON.stringify(JSON.parse(value), null, 2) } catch { return value } }
  return JSON.stringify(value, null, 2)
}

function renderMarkdown(markdown) {
  return String(markdown || '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/^# (.*)$/gm, '<h1>$1</h1>').replace(/^## (.*)$/gm, '<h2>$1</h2>').replace(/^### (.*)$/gm, '<h3>$1</h3>')
    .replace(/^[-*] (.*)$/gm, '<li>$1</li>').replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>').replace(/\n/g, '<br />')
}

function setToast(msg) {
  toast.value = msg
  window.setTimeout(() => { if (toast.value === msg) toast.value = '' }, 4000)
}

async function withBusy(name, action) {
  busy.value = name; error.value = ''
  try { return await action() } catch (err) { error.value = err.message } finally { busy.value = null }
}

async function loadProjects() {
  const data = await listProjects()
  projects.value = data.items || []
  if (!selectedProjectId.value && projects.value.length) selectedProjectId.value = projects.value[0].id
}

async function loadScanJobs() {
  const data = await listScanJobs()
  scanJobs.value = data.items || []
}

async function loadSessions() {
  const data = await listSessions({
    project_id: selectedProjectId.value,
    label: filters.label, status: filters.status, keyword: filters.keyword,
    page: page.value, size: size.value,
  })
  sessions.value = data.items || []
  total.value = data.total || 0
}

async function reloadKeys() {
  await withBusy('reload', async () => {
    const data = await reloadProjects()
    projects.value = data.items || []
    if (!selectedProjectId.value && projects.value.length) selectedProjectId.value = projects.value[0].id
    setToast(`已读取 ${data.loaded_projects} 个项目`)
    await loadSessions()
  })
}

async function selectProject(projectId) {
  selectedProjectId.value = projectId; page.value = 1
  await loadSessions()
}

async function resetAndLoad() { page.value = 1; await loadSessions() }
async function changePage(n) { page.value = n; await loadSessions() }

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
    } catch (err) { window.clearInterval(jobPollTimer); error.value = err.message }
  }, 1200)
}

async function scanRecent7d() {
  await withBusy('scan-7d', async () => {
    const result = await runScan7d()
    setToast(`7天扫描已启动：${result.job_id}`)
    await loadScanJobs(); pollJob(result.job_id)
  })
}

async function scanAllProjects() {
  await withBusy('scan-all', async () => {
    const result = await runScanAll()
    setToast(`扫描任务已启动：${result.job_id}`)
    await loadScanJobs(); pollJob(result.job_id)
  })
}

async function scanSelectedProject() {
  if (!selectedProjectId.value) return
  await withBusy('scan-project', async () => {
    const result = await runProjectScan(selectedProjectId.value)
    setToast(`项目扫描已启动：${result.job_id}`)
    await loadScanJobs(); pollJob(result.job_id)
  })
}

async function openDetail(sessionId) {
  view.value = 'detail'
  detailTab.value = 'dialogue'
  conversation.value = { input_messages: [], output_messages: [] }
  await withBusy('detail', async () => {
    selected.value = await getSession(sessionId)
    const saved = selected.value.annotation || {}
    annotation.label = saved.label || 'pending'
    annotation.tagsText = (saved.tags || []).join(',')
    annotation.note = saved.note || ''
    annotation.annotator_name = saved.annotator_name || 'local'
    const [historyData, traceIoData, convData] = await Promise.all([
      getAnnotationHistory(sessionId),
      getTraceIo(sessionId),
      getConversation(sessionId).catch(() => ({ input_messages: [], output_messages: [] })),
    ])
    history.value = historyData.items || []
    traceIo.value = traceIoData.items || []
    conversation.value = convData
    try { analysis.value = await getAnalysis(sessionId) } catch { analysis.value = null }
  })
}

function getArgContent(args) {
  if (!args || typeof args !== 'object') return '—'
  for (const key of ['command', 'path', 'query', 'input', 'code', 'content']) {
    if (args[key] && typeof args[key] === 'string') return args[key]
  }
  const entries = Object.entries(args).filter(([k, v]) => k !== 'description' && v && typeof v === 'string')
  if (entries.length) return entries[0][1]
  return JSON.stringify(args)
}

function backToList() { view.value = 'list' }

async function saveSelectedAnnotation() {
  if (!selected.value) return
  await withBusy('annotation', async () => {
    await saveAnnotation(selected.value.id, {
      label: annotation.label,
      tags: annotation.tagsText.split(',').map(t => t.trim()).filter(Boolean),
      note: annotation.note,
      annotator_name: annotation.annotator_name || 'local',
    })
    await openDetail(selected.value.id); await loadSessions()
    setToast('标注已保存')
  })
}

async function generateSelectedAnalysis() {
  if (!selected.value) return
  await withBusy('analysis', async () => {
    analysis.value = await generateAnalysis(selected.value.id)
    detailTab.value = 'analysis'; setToast('分析报告已生成')
  })
}

async function reparseSelected() {
  if (!selected.value) return
  await withBusy('reparse', async () => {
    await reparseSession(selected.value.id); await openDetail(selected.value.id); await loadSessions()
    setToast('已重新解析')
  })
}

async function cleanupOldData() {
  await withBusy('cleanup', async () => {
    const result = await cleanupData({ retention_days: 30, vacuum_after_cleanup: false })
    await loadSessions(); setToast(`已清理 ${result.deleted_sessions} 个过期会话`)
  })
}

onMounted(async () => {
  await loadProjects()
  await Promise.all([loadSessions(), loadScanJobs()])
})
</script>
