// Mirrors backend/app/schemas.py (OpenAPI at /api/v1/openapi.json). camelCase JSON.

export type Role = 'designer' | 'judge' | 'admin'

export interface FileRef { id: string; name: string; mime: string; size: number; sha256: string; url: string; downloadUrl: string }

export interface Spec {
  id: string; product: string; label: string; widthMm: number; heightMm: number; bleedMm: number; safeInsetMm: number; dpi: number
  origin: string; version: number; bleedSizeMm: [number, number]; rasterPx: [number, number]; safeSizeMm: [number, number]; updatedAt: string
}

export interface Project {
  id: string; theme: string; location: string; motifs: string[]; stylePrefs: string[]; requirements: string
  preserveArchitecture: boolean; architectureConstraints: string; isSample: boolean; activeRevisionId: string | null
  version: number; createdAt: string; updatedAt: string; specs: Spec[]
}

export interface Review { id: string; status: string; statusLabel: string; reviewer: string; basis: string; notes: string; reviewedAt: string | null }

export interface KeyRegion { name: string; box: [number, number, number, number] }

export interface Version {
  id: string; designId: string; number: number; status: 'pending' | 'ready' | 'failed' | 'cancelled'; provider: string; modelVersion: string
  aiMeta?: AiMeta | null
  seed: number | null; requestId: string; promptSummary: string; generatedAt: string | null; master: FileRef | null; thumb: FileRef | null
  masterW: number; masterH: number; keyRegions: KeyRegion[]; palette: string[]; aiGenerated: boolean; isSample: boolean
  depictsArchitecture: boolean; error: { code: string; message: string } | null; jobId: string | null; review: Review | null
  sourceCodes: string[]; createdAt: string
}

export interface Design {
  id: string; revisionId: string; slot: 'A' | 'B' | 'C'; styleKey: string; name: string; locked: boolean
  activeVersionId: string | null; activeVersion: Version | null; versionCount: number
}

export interface JobLog { t: string; event: string; [k: string]: unknown }

export interface Job {
  id: string; kind: string; status: 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'; progress: number; attempts: number
  maxAttempts: number; error: { code: string; message: string; simulated?: boolean } | null; result: Record<string, unknown> | null
  log: JobLog[]; projectId: string | null; createdAt: string; startedAt: string | null; finishedAt: string | null; nextRunAt: string | null
  cancelRequested: boolean
}

export interface Revision {
  id: string; projectId: string; number: number; params: Record<string, unknown>; provider: string; status: string
  isSample: boolean; jobId: string | null; createdAt: string; isActive: boolean; designs: Design[]
}

export interface Geometry { x0: number; y0: number; w: number; h: number; covers_bleed: boolean; covers_trim: boolean; effective_ppi: number; uncovered_mm2: number }

export interface Placement {
  id: string; projectId: string; designId: string; designVersionId: string; slot: 'A' | 'B' | 'C'; designName: string; product: string
  scaleX: number; scaleY: number; offsetXMm: number; offsetYMm: number; lockRatio: boolean; viewMode: 'scene' | 'flat'
  version: number; canUndo: boolean; geometry: Geometry | null; spec: Spec; masterW: number; masterH: number
  master: FileRef | null; thumb: FileRef | null; keyRegions: KeyRegion[]; updatedAt: string
}

export interface Source {
  id: string; code: string; kind: 'procedural' | 'ai_generated' | 'own_photo' | 'public_domain'; kindLabel: string; title: string
  authorOrTool: string; license: string; evidence: string; evidencePath: string; sha256: string; acquiredAt: string | null
  usageScope: string; purpose: string; aiLabel: string; aiLabelPosition: string; designVersionId: string | null
  linkedVersionIds: string[]; file: FileRef | null; missing: string[]; complete: boolean; isSample: boolean; version: number; createdAt: string
}

export interface Check { id: string; label: string; status: 'pass' | 'fail' | 'warn' | 'na'; blocking: boolean; detail: string; value?: unknown }

export interface PreflightItem {
  placementId: string; preflightId: string | null; designId: string; designVersionId: string; slot: 'A' | 'B' | 'C'; designName: string
  product: string; productLabel: string; status: 'ready' | 'blocked'; checks: Check[]; spec: Record<string, unknown>; transform: Record<string, unknown>
}

export interface Preflight { projectId: string; status: 'ready' | 'blocked'; readyCount: number; total: number; items: PreflightItem[]; checkedAt: string }

export interface ExportItem {
  itemId: string; slot: string; design: string; designVersionId: string; versionNumber: number; product: string; productLabel: string
  spec: Record<string, unknown> & { bleed_size_mm: [number, number]; raster_px: [number, number] }; file: string; sha256: string; bytes: number
  imagePx: [number, number]; effectivePpi: number; aiGenerated: boolean; aiLabel: string | null; provider: string; preflight: string
  fileId?: string; fileUrl?: string | null; sources: string[]
}

export interface ExportRec {
  id: string; projectId: string; mode: 'production' | 'proof'; status: string; jobId: string | null; file: FileRef | null
  items: ExportItem[]; manifest: Record<string, unknown>; blocked: BlockedItem[]; createdAt: string; finishedAt: string | null
}

export interface BlockedItem { slot: string; design: string; product: string; productLabel: string; placementId: string; problems: { id: string; label: string; detail: string }[] }

export interface ProviderInfo {
  state: string; label: string; model: string; cost?: string; env?: string[]
  health?: string; healthLabel?: string; judgeAllowed?: boolean; textModel?: string; visionModel?: string; lastOkAt?: string | null; lastError?: { at: string; code: string; message: string } | null
}

export interface AiMeta {
  rawPx: [number, number] | null; rawSha256: string | null; rawFileId: string | null; model: string | null; saigRequestId: string | null
  upstreamRequestId: string | null; latencyMs: number | null; layout: string | null; composer: string | null; upscaled: boolean | null; masterPx: number | null
  visionCheck: { status: string; flags?: string[]; note?: string; model?: string; code?: string; message?: string } | null
  service?: string
  fallback?: { from: string; reason: string; httpStatus: number | null; saigMessage: string } | null
}

export interface AiStatus {
  state: 'unconfigured' | 'configured' | 'available' | 'upstream_error' | 'disabled_in_test'; label: string
  lastOkAt: string | null; lastCheckedAt: string | null; lastError: { at: string; kind: string; code: string; httpStatus: number | null; message: string } | null
  textModel: string; visionModel: string; imageModel: string; imageSize: string; timeoutS: number; imageTimeoutS: number
  maxConcurrency: number; maxRetries: number; ratePerMin: number; env: string[]; frontendHoldsKey: boolean
  probe: null | { ok: boolean; modelCount?: number; textModelListed?: boolean; imageModelListed?: boolean; visionModelListed?: boolean; code?: string; message?: string }
  calls: { env: string; total: number; byKind: Record<string, { ok: number; error: number }> }
}

export interface AiPing {
  ok: boolean; expected: string; reply: string; model: string; requestId: string; saigRequestId: string; upstreamRequestId: string
  latencyMs: number; attempts: number; at: string; prompt: string
}

export interface PromptPreview {
  slots: Record<'A' | 'B' | 'C', { name: string; body: string; tail: string }>
  maxBody: number
  note: string
}

export interface AiBrief {
  suggestion: { motifs: string[]; styleNotes: { A: string; B: string; C: string }; cautions: string[] }
  repairs: number; model: string; requestId: string; aiGenerated: boolean; note: string
}

export interface Readiness {
  status: 'ready' | 'degraded'; env: string; version: string
  checks: Record<string, { ok: boolean; detail: string }>
  providers: Record<string, ProviderInfo>
  queue: { queued: number; running: number }
}

export interface Me { ownerId: string; role: Role; roleLabel: string; label: string; isDemo: boolean }
