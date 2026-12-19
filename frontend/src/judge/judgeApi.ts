// Judge-page API wrappers. Public material is fetched without credentials so a stale/expired token never hides it.
import { ApiError, apiUrl, request, STATIC_DEMO, staticGet } from '../api/client'
import type { FileRef, Job, Readiness } from '../api/types'

export interface Brief {
  no: string; title: string; client: string; seat: string; level: string; deadline: string; pain: string
  questions: string[]; rubric: [string, number][]; redlines: string[]
}
export type ScopeState = 'done' | 'blocked' | 'disabled' | 'pending'
export interface ScopeItem { item: string; state: ScopeState; note: string }
export interface ScriptStep { minute: string; title: string; tab: string; action: string }
export interface Overview {
  brief: Brief; scope: ScopeItem[]; status: Readiness; app: { name: string; version: string; env: string }
  demoScript: ScriptStep[]; fallback: string
}
export interface Fixture { name: string; bytes: number; url: string; note: string }
export interface SampleDesign { slot: string; name: string; thumb: FileRef | null; generatedAt: string | null; provider: string; seed: number | null; label: string }
export interface SampleSet { theme: string; motifs: string[]; designs: SampleDesign[] }
export type Automation = 'auto' | 'partial' | 'manual'
export interface JudgeCase { id: string; input: string; expected: string; tag: string; automation: Automation; note: string; custom: boolean; kind?: string }
export type Verdict = 'pass' | 'fail' | 'blocked' | 'manual' | 'untested'
export interface RunStep { at: string; method: string; path: string; status: number; ms: number; requestId: string; note: string; response: unknown }
export interface RunArtifact { label: string; fileId: string | null; sha256: string; url: string | null }
export interface RunCheck { name: string; ok: boolean; detail: string }
export interface ManualVerdict { verdict?: Exclude<Verdict, 'manual'>; reviewer?: string; note?: string; at?: string }
export interface JudgeRun {
  id: string; caseId: string; input: string; expected: string; status: 'queued' | 'running' | 'done'; verdict: Verdict | null; verdictLabel: string | null
  basis: string | null; automation: Automation; actual: (Record<string, unknown> & { _checks?: RunCheck[] }) | null; steps: RunStep[] | null
  artifacts: RunArtifact[]; manual: ManualVerdict | null; environment: Record<string, string> | null; startedAt: string | null; finishedAt: string | null
  durationMs: number | null; createdAt: string; job: Job | null
}
export interface DemoCreated { token: string; demoId: string; projectId: string; label: string }
export interface DemoInfo { demoId: string; label: string; primaryProjectId: string | null; createdAt: string; projects: { id: string; theme: string; isSample: boolean }[] }
export interface BriefInput { theme: string; motifs?: string[]; preserveArchitecture?: boolean; expected?: string }

/** GET without Authorization (public judge material). Mirrors client.ts error shape. */
export async function publicGet<T>(path: string, timeoutMs = 15000): Promise<T> {
  if (STATIC_DEMO) return staticGet<T>(path)
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), timeoutMs)
  try {
    const res = await fetch(apiUrl(path), { headers: { Accept: 'application/json' }, signal: ctrl.signal })
    if (!res.ok) {
      let p: any = null
      try { p = await res.json() } catch { /* not json */ }
      throw new ApiError(res.status, p?.error?.code || `HTTP_${res.status}`, p?.error?.message || `请求失败（HTTP ${res.status}）`, p?.error?.details, p?.error?.requestId || res.headers.get('X-Request-ID') || '')
    }
    return (await res.json()) as T
  } catch (e: any) {
    if (e instanceof ApiError) throw e
    const timeout = e?.name === 'AbortError'
    throw new ApiError(0, timeout ? 'TIMEOUT' : 'NETWORK', timeout ? '请求超时，请检查后端是否运行后重试' : '网络错误：无法连接后端服务', null, '')
  } finally {
    clearTimeout(timer)
  }
}

export const judgeApi = {
  overview: () => publicGet<Overview>('/api/v1/judge/overview'),
  fixtures: () => publicGet<Fixture[]>('/api/v1/judge/fixtures'),
  samples: () => publicGet<SampleSet[]>('/api/v1/judge/samples'),
  publicCases: () => publicGet<JudgeCase[]>('/api/v1/judge/cases'),
  /** With the judge token, imported X-xx cases are included. */
  cases: () => request<JudgeCase[]>('GET', '/api/v1/judge/cases', { retries: 1 }),
  createDemo: () => request<DemoCreated>('POST', '/api/v1/demo-sessions', { timeoutMs: 60000 }),
  currentDemo: () => request<DemoInfo>('GET', '/api/v1/demo-sessions/current', { retries: 0 }),
  resetDemo: () => request<{ demoId: string; projectId: string; removedFiles: number }>('POST', '/api/v1/demo-sessions/current/reset', { body: { confirm: 'RESET' }, timeoutMs: 60000 }),
  runs: () => request<JudgeRun[]>('GET', '/api/v1/judge/runs', { retries: 1 }),
  startRun: (caseId: string) => request<JudgeRun>('POST', '/api/v1/judge/runs', { body: { caseId } }),
  batch: () => request<JudgeRun[]>('POST', '/api/v1/judge/runs/batch'),
  manual: (runId: string, b: { verdict: string; reviewer: string; note: string }) => request<JudgeRun>('POST', `/api/v1/judge/runs/${runId}/manual`, { body: b }),
  importMaterial: (kind: 'briefs' | 'print-spec', data: unknown[]) =>
    request<{ kind: string; cases?: { id?: string; input?: unknown; skipped?: boolean; reason?: string }[]; specs?: unknown[] }>('POST', '/api/v1/judge/import', { body: { kind, data } }),
  report: (format: 'json' | 'csv' | 'html') => request<Blob>('GET', `/api/v1/judge/report?format=${format}`, { raw: true, timeoutMs: 60000 }),
}

export const VERDICT_LABEL: Record<Verdict, string> = { pass: '通过', fail: '未通过', blocked: '阻塞', manual: '待人工复核', untested: '未测' }
export const VERDICT_CHIP: Record<Verdict, string> = { pass: 'ok', fail: 'bad', blocked: 'warn', manual: 'blue', untested: 'gray' }
export const AUTOMATION_LABEL: Record<Automation, string> = { auto: '可自动', partial: '部分自动 + 人工', manual: '需人工' }

/** Detect judge material kind from JSON shape. */
export function detectKind(data: unknown): 'briefs' | 'print-spec' | null {
  if (!Array.isArray(data) || !data.length) return null
  const objs = data.filter((x) => x && typeof x === 'object') as Record<string, unknown>[]
  if (!objs.length) return null
  if (objs.every((o) => 'widthMm' in o || 'heightMm' in o || 'bleedMm' in o)) return 'print-spec'
  if (objs.some((o) => 'theme' in o)) return 'briefs'
  return null
}

export async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text)
      return true
    }
  } catch { /* fall through */ }
  const ta = document.createElement('textarea')
  ta.value = text
  ta.setAttribute('readonly', '')
  ta.style.position = 'fixed'
  ta.style.opacity = '0'
  document.body.appendChild(ta)
  ta.select()
  let ok = false
  try { ok = document.execCommand('copy') } catch { ok = false }
  ta.remove()
  return ok
}

export function saveBlob(blob: Blob, filename: string) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(a.href), 5000)
}

export const fmtTime = (s: string | null | undefined) => {
  if (!s) return '—'
  const d = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(s) ? s : `${s}Z`)
  return Number.isNaN(d.getTime()) ? s : d.toLocaleString('zh-CN', { hour12: false })
}
export const fmtBytes = (n: number) => (n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1048576).toFixed(1)} MB`)

export function productLink(projectId: string | undefined | null, tab: string) {
  return projectId ? `/?project=${encodeURIComponent(projectId)}&tab=${encodeURIComponent(tab)}` : `/?tab=${encodeURIComponent(tab)}`
}
