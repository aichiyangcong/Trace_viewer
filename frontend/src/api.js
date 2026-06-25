const API_BASE = import.meta.env.VITE_API_BASE || '/api'

async function request(path, options = {}) {
  const init = { ...options }
  if (init.body && typeof init.body !== 'string') {
    init.body = JSON.stringify(init.body)
    init.headers = { 'Content-Type': 'application/json', ...(init.headers || {}) }
  }
  const response = await fetch(`${API_BASE}${path}`, init)
  if (!response.ok) {
    const text = await response.text()
    throw new Error(`HTTP ${response.status}: ${text || response.statusText}`)
  }
  return response.json()
}

export function listProjects() {
  return request('/projects')
}

export function reloadProjects() {
  return request('/projects/reload-keys', { method: 'POST' })
}

export function setProjectEnabled(projectId, enabled) {
  return request(`/projects/${projectId}/enabled`, { method: 'PUT', body: { enabled } })
}

export function runScanOnce() {
  return request('/scan/run-once', { method: 'POST' })
}

export function runScanAll() {
  return request('/scan/run-all', { method: 'POST' })
}

export function runScan7d() {
  return request('/scan/run-7d', { method: 'POST' })
}

export function listScanJobs() {
  return request('/scan/jobs')
}

export function getScanJob(jobId) {
  return request(`/scan/jobs/${jobId}`)
}

export function runProjectScan(projectId) {
  return request(`/scan/projects/${projectId}/run`, { method: 'POST' })
}

export function listSessions(params = {}) {
  const query = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') query.set(key, value)
  })
  const suffix = query.toString() ? `?${query.toString()}` : ''
  return request(`/sessions${suffix}`)
}

export function getSession(id) {
  return request(`/sessions/${id}`)
}

export function getStepRaw(sessionId, stepId) {
  return request(`/sessions/${sessionId}/steps/${stepId}/raw`)
}

export function getTraceIo(sessionId) {
  return request(`/sessions/${sessionId}/trace-io`)
}

export function getConversation(sessionId) {
  return request(`/sessions/${sessionId}/conversation`)
}

export function saveAnnotation(sessionId, payload) {
  return request(`/sessions/${sessionId}/annotation`, { method: 'PUT', body: payload })
}

export function getAnnotationHistory(sessionId) {
  return request(`/sessions/${sessionId}/annotation-history`)
}

export function reparseSession(sessionId) {
  return request(`/sessions/${sessionId}/reparse`, { method: 'POST' })
}

export function cleanupData(payload) {
  return request('/maintenance/cleanup', { method: 'POST', body: payload })
}

export function getAnalysis(sessionId) {
  return request(`/sessions/${sessionId}/analysis`)
}

export function generateAnalysis(sessionId) {
  return request(`/sessions/${sessionId}/analysis/generate`, { method: 'POST' })
}
