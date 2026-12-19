// Single configurable API client. All business rules live on the server; this only transports and types.
import type {
  AiBrief, AiPing, AiStatus, Design, ExportRec, FileRef, Job, Me, Placement, Preflight, Project, PromptPreview, Readiness, Revision, Source, Spec, Version,
} from './types'

const BASE = (import.meta.env.VITE_API_BASE as string | undefined)?.replace(/\/$/, '') || ''
const SESSION_KEY = 'sp.session'

// ---------------------------------------------------------------------------------------------------------------
// Static demo build (VITE_STATIC_DEMO=1, used only for the public read-only site). The client then never contacts a
// backend: GET requests are answered from snapshots under /demo/ that scripts/export_static_demo.py recorded from a
// real local run; anything that would write data or call a model is refused with an explicit message. The default
// build (local product, tests) does not include this path's behaviour: STATIC_DEMO is false there.
export const STATIC_DEMO = import.meta.env.VITE_STATIC_DEMO === '1'
export const STATIC_DEMO_NOTE = '线上为静态演示版：数据为预置演示数据，不调用模型，完整功能需本地运行（见 README）'
export const STATIC_DEMO_WRITE = '线上演示版不调用模型、不写数据：生成、自定义主题与导出等操作请本地运行（见 README）'
interface DemoEntry { file: string; status: number }
let demoIndex: Promise<Record<string, DemoEntry>> | null = null
const loadDemoIndex = () => (demoIndex ??= fetch('/demo/manifest.json').then((r) => r.json()))

async function staticRequest<T>(method: string, path: string, opts: { raw?: boolean } = {}): Promise<T> {
  if (path.startsWith('/demo/')) {
    const r = await fetch(path)
    if (!r.ok) throw new ApiError(404, 'STATIC_DEMO_MISSING', '线上演示版未包含这个文件，本地运行可得（见 README）', null, '')
    return (opts.raw ? await r.blob() : await r.json()) as T
  }
  // Every write is refused, whatever was recorded: the static site never returns a fixed result for a user's input.
  if (method !== 'GET') throw new ApiError(501, 'STATIC_DEMO', STATIC_DEMO_WRITE, null, '')
  const idx = await loadDemoIndex()
  const e = idx[`GET ${path}`] ?? idx[`GET ${path.split('?')[0]}`]
  if (!e) throw new ApiError(404, 'STATIC_DEMO_MISSING', '线上演示版没有预置这项数据，本地运行可得（见 README）', null, '')
  const r = await fetch(`/demo/${e.file}`)
  if (e.status >= 400) {
    const p: any = await r.json().catch(() => null)
    throw new ApiError(e.status, p?.error?.code || `HTTP_${e.status}`, `${p?.error?.message || '请求被拒绝'}（演示版重放本地真实运行时的响应）`, p?.error?.details, p?.error?.requestId || '')
  }
  if (e.status === 204) return undefined as T
  return (opts.raw ? await r.blob() : await r.json()) as T
}

/** For callers that bypass request() (public judge material). */
export const staticGet = <T,>(path: string) => staticRequest<T>('GET', path)

export interface StoredSession { token: string; role: string; label: string; demoId?: string; projectId?: string }

export class ApiError extends Error {
  status: number
  code: string
  details: unknown
  requestId: string
  constructor(status: number, code: string, message: string, details: unknown, requestId: string) {
    super(message)
    this.status = status
    this.code = code
    this.details = details
    this.requestId = requestId
  }
}

export function getSession(): StoredSession | null {
  try {
    const raw = localStorage.getItem(SESSION_KEY)
    return raw ? (JSON.parse(raw) as StoredSession) : null
  } catch {
    return null
  }
}

export function setSession(s: StoredSession | null) {
  if (s) localStorage.setItem(SESSION_KEY, JSON.stringify(s))
  else localStorage.removeItem(SESSION_KEY)
  window.dispatchEvent(new Event('sp-session'))
}

export function apiUrl(path: string): string {
  return path.startsWith('http') ? path : `${BASE}${path}`
}

interface Opts { body?: unknown; timeoutMs?: number; headers?: Record<string, string>; signal?: AbortSignal; retries?: number; raw?: boolean; form?: FormData }

export async function request<T>(method: string, path: string, opts: Opts = {}): Promise<T> {
  if (STATIC_DEMO) return staticRequest<T>(method, path, opts)
  const { timeoutMs = 30000, retries = method === 'GET' ? 2 : 0 } = opts
  let attempt = 0
  // eslint-disable-next-line no-constant-condition
  while (true) {
    const ctrl = new AbortController()
    const timer = setTimeout(() => ctrl.abort(new DOMException('timeout', 'TimeoutError')), timeoutMs)
    if (opts.signal) opts.signal.addEventListener('abort', () => ctrl.abort(opts.signal!.reason), { once: true })
    const headers: Record<string, string> = { Accept: 'application/json', ...(opts.headers || {}) }
    const s = getSession()
    if (s?.token) headers.Authorization = `Bearer ${s.token}`
    let body: BodyInit | undefined
    if (opts.form) body = opts.form
    else if (opts.body !== undefined) {
      headers['Content-Type'] = 'application/json'
      body = JSON.stringify(opts.body)
    }
    try {
      const res = await fetch(apiUrl(path), { method, headers, body, signal: ctrl.signal })
      clearTimeout(timer)
      if (res.status === 204) return undefined as T
      if (!res.ok) {
        let payload: any = null
        try { payload = await res.json() } catch { /* not json */ }
        const e = payload?.error
        const err = new ApiError(res.status, e?.code || `HTTP_${res.status}`, e?.message || `请求失败（HTTP ${res.status}）`, e?.details, e?.requestId || res.headers.get('X-Request-ID') || '')
        if ((res.status >= 500 || res.status === 429) && attempt < retries) {
          attempt++
          await sleep(backoff(attempt, res.headers.get('Retry-After')))
          continue
        }
        throw err
      }
      if (opts.raw) return (await res.blob()) as unknown as T
      return (await res.json()) as T
    } catch (e: any) {
      clearTimeout(timer)
      if (e instanceof ApiError) throw e
      const timeout = e?.name === 'TimeoutError' || (e?.name === 'AbortError' && !opts.signal?.aborted)
      if (attempt < retries) {
        attempt++
        await sleep(backoff(attempt, null))
        continue
      }
      if (opts.signal?.aborted) throw new ApiError(0, 'CANCELLED', '已取消', null, '')
      throw new ApiError(0, timeout ? 'TIMEOUT' : 'NETWORK', timeout ? '请求超时，请检查后端是否运行后重试' : '网络错误：无法连接后端服务', null, '')
    }
  }
}

function backoff(attempt: number, retryAfter: string | null) {
  const ra = retryAfter ? Number(retryAfter) * 1000 : 0
  return Math.max(ra, Math.min(4000, 400 * 2 ** (attempt - 1)))
}

export const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))

export function idemKey(): string {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
}

export async function ensureSession(): Promise<StoredSession> {
  if (STATIC_DEMO) {
    const st = { token: 'static-demo', role: 'designer', label: '演示' }
    if (getSession()?.token !== st.token) setSession(st)
    return st
  }
  const s = getSession()
  if (s?.token) {
    try {
      await api.me()
      return s
    } catch (e) {
      if (!(e instanceof ApiError) || (e.status !== 401 && e.code !== 'PUBLIC_JUDGE_ONLY')) throw e
    }
  }
  try {
    const out = await request<{ token: string; role: string; label: string }>('POST', '/api/v1/sessions', { body: { label: '小林' } })
    const ns = { token: out.token, role: out.role, label: out.label }
    setSession(ns)
    return ns
  } catch (e) {
    // Public judge mode has no designer sessions: open the visitor's own isolated demo instead (same as「加载演示」on /judge).
    if (!(e instanceof ApiError) || e.code !== 'PUBLIC_JUDGE_ONLY') throw e
    const d = await request<{ token: string; demoId: string; projectId: string; label: string }>('POST', '/api/v1/demo-sessions', { timeoutMs: 60000 })
    const ns = { token: d.token, role: 'judge', label: d.label, demoId: d.demoId, projectId: d.projectId }
    setSession(ns)
    return ns
  }
}

export async function downloadFile(url: string, filename: string): Promise<void> {
  const blob = await request<Blob>('GET', url, { raw: true, timeoutMs: 120000 })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(a.href), 5000)
}

const j = <T,>(m: string, p: string, o?: Opts) => request<T>(m, p, o)

export const api = {
  aiStatus: (probe = false) => j<AiStatus>('GET', `/api/v1/ai/status${probe ? '?probe=true' : ''}`, { retries: 0, timeoutMs: 30000 }),
  aiPing: () => j<AiPing>('POST', '/api/v1/ai/ping', { timeoutMs: 90000 }),
  aiChat: (b: { system?: string; messages: { role: 'user' | 'assistant'; content: string }[]; maxTokens?: number }) =>
    j<{ text: string; model: string; requestId: string; upstreamRequestId: string; latencyMs: number }>('POST', '/api/v1/ai/chat', { body: b, timeoutMs: 120000 }),
  aiBrief: (projectId: string, draft?: { theme?: string; location?: string; motifs?: string[]; requirements?: string }) =>
    j<AiBrief>('POST', `/api/v1/ai/projects/${projectId}/brief`, { body: draft, timeoutMs: 120000 }),
  // a new theme that is not saved yet: same model call, no project
  aiBriefDraft: (draft: { theme: string; location?: string; motifs?: string[]; requirements?: string }) =>
    j<AiBrief>('POST', '/api/v1/ai/brief', { body: draft, timeoutMs: 120000 }),
  health: () => j<{ status: string; version: string; env: string }>('GET', '/api/v1/health'),
  ready: () => request<Readiness>('GET', '/api/v1/ready', { retries: 0 }).catch((e: ApiError) => { throw e }),
  me: () => j<Me>('GET', '/api/v1/me', { retries: 0 }),
  listProjects: () => j<Project[]>('GET', '/api/v1/projects'),
  createProject: (b: Partial<Project> & { theme: string }) => j<Project>('POST', '/api/v1/projects', { body: b }),
  getProject: (id: string) => j<Project>('GET', `/api/v1/projects/${id}`),
  patchProject: (id: string, b: Record<string, unknown>) => j<Project>('PATCH', `/api/v1/projects/${id}`, { body: b }),
  promptPreview: (draft: { theme: string; location: string; stylePrefs: string[]; motifs: string[]; requirements: string; preserveArchitecture: boolean; architectureConstraints: string }, signal?: AbortSignal) =>
    j<PromptPreview>('POST', '/api/v1/prompt-preview', { body: draft, signal, retries: 0 }),
  generate: (id: string, b: { provider?: string; simulate?: string | null; referenceSourceIds?: string[]; prompts?: Partial<Record<'A' | 'B' | 'C', string>> }) =>
    j<{ revision: Revision; job: Job }>('POST', `/api/v1/projects/${id}/generations`, { body: b, headers: { 'Idempotency-Key': idemKey() } }),
  revisions: (id: string) => j<Revision[]>('GET', `/api/v1/projects/${id}/revisions`),
  revision: (id: string) => j<Revision>('GET', `/api/v1/revisions/${id}`),
  activateRevision: (id: string) => j<Revision>('POST', `/api/v1/revisions/${id}/activate`),
  versions: (designId: string) => j<Version[]>('GET', `/api/v1/designs/${designId}/versions`),
  regenerate: (designId: string, b: { provider?: string; simulate?: string | null }) =>
    j<{ version: Version; job: Job }>('POST', `/api/v1/designs/${designId}/versions`, { body: b, headers: { 'Idempotency-Key': idemKey() } }),
  patchDesign: (designId: string, b: { locked?: boolean; activeVersionId?: string }) => j<Design>('PATCH', `/api/v1/designs/${designId}`, { body: b }),
  review: (versionId: string, b: { status: string; reviewer: string; basis: string; notes?: string }) => j<Version>('POST', `/api/v1/versions/${versionId}/reviews`, { body: b }),
  job: (id: string) => j<Job>('GET', `/api/v1/jobs/${id}`),
  cancelJob: (id: string) => j<Job>('POST', `/api/v1/jobs/${id}/cancel`),
  retryJob: (id: string) => j<Job>('POST', `/api/v1/jobs/${id}/retry`),
  specs: (id: string) => j<Spec[]>('GET', `/api/v1/projects/${id}/specs`),
  putSpec: (id: string, product: string, b: Record<string, unknown>) => j<Spec>('PUT', `/api/v1/projects/${id}/specs/${product}`, { body: b }),
  importSpecs: (id: string, b: unknown[]) => j<Spec[]>('POST', `/api/v1/projects/${id}/specs/import`, { body: b }),
  specHistory: (id: string, product: string) => j<{ current: Spec; history: { version: number; data: Record<string, unknown>; replacedAt: string }[] }>('GET', `/api/v1/projects/${id}/specs/${product}/versions`),
  placements: (id: string) => j<Placement[]>('GET', `/api/v1/projects/${id}/placements`),
  patchPlacement: (pid: string, b: Record<string, unknown>) => j<Placement>('PATCH', `/api/v1/placements/${pid}`, { body: b }),
  undoPlacement: (pid: string) => j<Placement>('POST', `/api/v1/placements/${pid}/undo`),
  resetPlacement: (pid: string) => j<Placement>('POST', `/api/v1/placements/${pid}/reset`),
  proof: (pid: string) => j<FileRef>('GET', `/api/v1/placements/${pid}/proof`, { timeoutMs: 60000 }),
  sources: (id: string, scope: 'current' | 'all' = 'current') => j<Source[]>('GET', `/api/v1/projects/${id}/sources?scope=${scope}`),
  uploadSource: (id: string, form: FormData) => j<Source>('POST', `/api/v1/projects/${id}/sources`, { form, timeoutMs: 60000 }),
  patchSource: (sid: string, b: Record<string, unknown>) => j<Source>('PATCH', `/api/v1/sources/${sid}`, { body: b }),
  deleteSource: (sid: string) => j<void>('DELETE', `/api/v1/sources/${sid}`),
  preflight: (id: string) => j<Preflight>('GET', `/api/v1/projects/${id}/preflight`),
  runPreflight: (id: string) => j<Preflight>('POST', `/api/v1/projects/${id}/preflight`),
  createExport: (id: string, b: { mode: 'production' | 'proof'; includeProof?: boolean }) =>
    j<{ export: ExportRec; job: Job | null }>('POST', `/api/v1/projects/${id}/exports`, { body: b, headers: { 'Idempotency-Key': idemKey() } }),
  exports: (id: string) => j<ExportRec[]>('GET', `/api/v1/projects/${id}/exports`),
  getExport: (eid: string) => j<ExportRec>('GET', `/api/v1/exports/${eid}`),
}

export async function waitJob(id: string, onUpdate: (j: Job) => void, signal?: AbortSignal): Promise<Job> {
  let delay = 500
  // eslint-disable-next-line no-constant-condition
  while (true) {
    if (signal?.aborted) throw new ApiError(0, 'CANCELLED', '已停止等待', null, '')
    const jb = await api.job(id)
    onUpdate(jb)
    if (['succeeded', 'failed', 'cancelled'].includes(jb.status)) return jb
    await sleep(delay)
    delay = Math.min(2000, delay * 1.3)
  }
}

export function errText(e: unknown): string {
  if (e instanceof ApiError) return `${e.message}${e.requestId ? `（请求号 ${e.requestId}）` : ''}`
  return e instanceof Error ? e.message : String(e)
}
