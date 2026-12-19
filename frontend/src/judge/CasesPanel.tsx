import { AlertTriangle, ClipboardCopy, Download, FileJson, FileSpreadsheet, FlaskConical, Loader2, Play, Printer, RefreshCw, RotateCw, Upload } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ApiError, downloadFile, errText } from '../api/client'
import { Dialog } from '../ui/Dialog'
import { toast } from '../ui/toast'
import type { DemoState } from './DemoPanel'
import {
  AUTOMATION_LABEL, VERDICT_CHIP, VERDICT_LABEL, copyText, detectKind, fmtTime, judgeApi, publicGet, saveBlob,
  type BriefInput, type JudgeCase, type JudgeRun, type Verdict,
} from './judgeApi'

type CaseState = Verdict | 'running'
const STATE_LABEL: Record<CaseState, string> = { ...VERDICT_LABEL, running: '执行中' }
const STATE_CHIP: Record<CaseState, string> = { ...VERDICT_CHIP, running: 'gray' }

function caseState(runs: JudgeRun[]): CaseState {
  const r = runs[0]
  if (!r) return 'untested'
  if (r.status !== 'done') return 'running'
  return (r.manual?.verdict as Verdict | undefined) || r.verdict || 'untested'
}

interface Props { judgeReady: boolean; demoState: DemoState; onNeedDemo: () => void; epoch: number; env: string; onSettled?: () => void }

export default function CasesPanel({ judgeReady, demoState, onNeedDemo, epoch, env, onSettled }: Props) {
  const [cases, setCases] = useState<JudgeCase[] | null>(null)
  const [casesErr, setCasesErr] = useState<string | null>(null)
  const [runs, setRuns] = useState<JudgeRun[]>([])
  const [runsErr, setRunsErr] = useState<{ text: string; expired: boolean } | null>(null)
  const [synced, setSynced] = useState<Date | null>(null)
  const [tag, setTag] = useState('全部')
  const [vf, setVf] = useState<'all' | CaseState>('all')
  const [open, setOpen] = useState<Set<string>>(new Set())
  const [starting, setStarting] = useState<Set<string>>(new Set())
  const [batchBusy, setBatchBusy] = useState(false)
  const [importOpen, setImportOpen] = useState(false)
  const [reportBusy, setReportBusy] = useState('')
  const [casesKey, setCasesKey] = useState(0)
  const inflight = useRef(false)

  const loadCases = useCallback(async () => {
    setCasesErr(null)
    try {
      setCases(judgeReady ? await judgeApi.cases().catch(() => judgeApi.publicCases()) : await judgeApi.publicCases())
    } catch (e) {
      setCasesErr(errText(e))
    }
  }, [judgeReady])
  useEffect(() => { loadCases() }, [loadCases, epoch, casesKey])

  const loadRuns = useCallback(async () => {
    if (!judgeReady || inflight.current) return
    inflight.current = true
    try {
      setRuns(await judgeApi.runs())
      setRunsErr(null)
      setSynced(new Date())
    } catch (e) {
      const expired = e instanceof ApiError && (e.status === 401 || e.status === 403)
      setRunsErr({ text: errText(e), expired })
    } finally {
      inflight.current = false
    }
  }, [judgeReady])
  useEffect(() => { setRuns([]); if (judgeReady) loadRuns() }, [judgeReady, loadRuns, epoch])

  const active = runs.some((r) => r.status !== 'done')
  const wasActive = useRef(false)
  useEffect(() => {
    if (wasActive.current && !active) onSettled?.()
    wasActive.current = active
  }, [active]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!active || !judgeReady) return
    const t = setInterval(loadRuns, 1500)
    return () => clearInterval(t)
  }, [active, judgeReady, loadRuns])

  const byCase = useMemo(() => {
    const m: Record<string, JudgeRun[]> = {}
    for (const r of runs) (m[r.caseId] ||= []).push(r) // API returns newest first
    return m
  }, [runs])

  const tags = useMemo(() => ['全部', ...Array.from(new Set((cases || []).map((c) => c.tag)))], [cases])
  const shown = (cases || []).filter((c) => (tag === '全部' || c.tag === tag) && (vf === 'all' || caseState(byCase[c.id] || []) === vf))
  const counts = useMemo(() => {
    const out: Partial<Record<CaseState, number>> = {}
    for (const c of cases || []) { const s = caseState(byCase[c.id] || []); out[s] = (out[s] || 0) + 1 }
    return out
  }, [cases, byCase])

  const mark = (id: string, on: boolean) => setStarting((s) => { const n = new Set(s); if (on) n.add(id); else n.delete(id); return n })

  const runOne = async (caseId: string) => {
    if (!judgeReady) { onNeedDemo(); return }
    mark(caseId, true)
    setOpen((s) => new Set(s).add(caseId))
    try {
      const r = await judgeApi.startRun(caseId)
      setRuns((rs) => [r, ...rs])
      toast(`${caseId} 已开始执行`, 'info')
    } catch (e) {
      if (e instanceof ApiError && e.code === 'DUPLICATE_SUBMISSION') toast(`${caseId} 正在执行，未重复提交`, 'info')
      else toast(`${caseId} 提交失败：${errText(e)}`, 'bad')
      loadRuns()
    } finally {
      mark(caseId, false)
    }
  }

  const runBatch = async () => {
    if (!judgeReady) { onNeedDemo(); return }
    setBatchBusy(true)
    try {
      const rs = await judgeApi.batch()
      // the batch endpoint covers cases.json; imported blind cases (X-xx) are queued one by one
      const extra: JudgeRun[] = []
      for (const c of (cases || []).filter((x) => x.custom && x.automation !== 'manual')) {
        if ((byCase[c.id] || [])[0]?.status && byCase[c.id][0].status !== 'done') continue
        try { extra.push(await judgeApi.startRun(c.id)) } catch { /* duplicate or limited: shown via list refresh */ }
      }
      setRuns((old) => [...rs, ...extra, ...old])
      toast(`已排队 ${rs.length + extra.length} 个可自动化用例（逐个独立执行）`, 'ok')
    } catch (e) {
      toast(`批量重测失败：${errText(e)}`, 'bad')
    } finally {
      setBatchBusy(false)
      loadRuns()
    }
  }

  const updateRun = (r: JudgeRun) => setRuns((rs) => rs.map((x) => (x.id === r.id ? r : x)))

  const exportReport = async (fmt: 'json' | 'csv' | 'html') => {
    if (!judgeReady) { onNeedDemo(); return }
    setReportBusy(fmt)
    const w = fmt === 'html' ? window.open('', '_blank') : null
    try {
      const b = await judgeApi.report(fmt)
      if (fmt === 'html') {
        const url = URL.createObjectURL(new Blob([b], { type: 'text/html;charset=utf-8' }))
        if (w) w.location.href = url
        else saveBlob(b, 'judge-report-22.html')
        setTimeout(() => URL.revokeObjectURL(url), 60000)
      } else {
        saveBlob(b, `judge-report-22.${fmt}`)
      }
      toast(fmt === 'html' ? '已打开可打印报告（Ctrl/⌘ + P 打印）' : `已下载 judge-report-22.${fmt}`, 'ok')
    } catch (e) {
      w?.close()
      toast(`导出失败：${errText(e)}`, 'bad')
    } finally {
      setReportBusy('')
    }
  }

  const queuedLong = runs.some((r) => r.status === 'queued' && Date.now() - new Date(/[zZ]|[+-]\d\d:\d\d$/.test(r.createdAt) ? r.createdAt : `${r.createdAt}Z`).getTime() > 30000)

  return (
    <>
      <section id="cases" className="jp-section" aria-labelledby="cases-h">
        <div className="jp-sec-h">
          <h2 id="cases-h" className="serif">逐题实测</h2>
          <p className="hint">先独立执行、记录原始结果，再按用例预期逐项比对评分；需要人工判断的只标「待人工复核」，不标自动通过。</p>
        </div>

        <div className="banner info jp-envnote">
          <FlaskConical size={18} aria-hidden="true" />
          <div className="grow">
            <b>本地真实执行</b>：后端 worker 通过同一套 /api/v1 接口在本次演示空间内执行（生成不指定 provider，由服务端决定：评委开关打开且 SAIG / 火山方舟可用时为真实 AI 生成，按调用收费，元素由 AI 拆解；否则为本地程序生成并标注原因；AI 失败时降级为程序生成并在结果里标注。非沙箱、非模拟）。PDF 由独立于生成器的 pypdf 解析核对。{env && <>环境 <b>{env}</b>。</>}
          </div>
        </div>

        {!judgeReady && (
          <div className="banner warn" role="status">
            <AlertTriangle size={18} aria-hidden="true" />
            <div className="grow">
              {demoState === 'expired' ? '演示会话已失效，' : demoState === 'designer' ? '当前为设计师会话，' : ''}
              以下为公开用例与预期，可直接阅读和复制。单题实测、批量重测、人工复核、导入与报告需要先加载隔离演示。
            </div>
            <button className="btn small primary" onClick={onNeedDemo} disabled={demoState === 'checking'}>加载演示</button>
          </div>
        )}
        {runsErr && (
          <div className="banner bad" role="alert">
            <AlertTriangle size={18} aria-hidden="true" />
            <div className="grow">读取实测记录失败：{runsErr.text}</div>
            {runsErr.expired ? <button className="btn small primary" onClick={onNeedDemo}>重新加载演示</button>
              : <button className="btn small ghost" onClick={loadRuns}><RefreshCw size={16} aria-hidden="true" />重试</button>}
          </div>
        )}
        {queuedLong && <div className="banner warn" role="status"><AlertTriangle size={18} aria-hidden="true" /><div className="grow">有用例排队超过 30 秒，worker 可能未运行或正忙；请查看上方「当前状态」中的 worker 心跳。</div></div>}

        <div className="card jp-toolbar">
          <div className="jp-filter" role="group" aria-label="按类型筛选">
            <span className="hint">类型</span>
            <div className="seg">
              {tags.map((t) => <button key={t} aria-pressed={tag === t} onClick={() => setTag(t)}>{t}</button>)}
            </div>
          </div>
          <div className="jp-filter">
            <label className="hint" htmlFor="vf">判定</label>
            <select id="vf" className="select jp-select" value={vf} onChange={(e) => setVf(e.target.value as typeof vf)}>
              <option value="all">全部（{cases?.length ?? 0}）</option>
              {(['pass', 'fail', 'blocked', 'manual', 'untested', 'running'] as CaseState[]).map((k) => <option key={k} value={k}>{STATE_LABEL[k]}（{counts[k] || 0}）</option>)}
            </select>
          </div>
          <div className="jp-toolbtns">
            <button className="btn small ghost" onClick={() => setImportOpen(true)} disabled={!judgeReady} title={judgeReady ? '' : '需要先加载演示'}>
              <Upload size={16} aria-hidden="true" />导入评委新材料
            </button>
            <button className="btn small primary" onClick={runBatch} disabled={batchBusy || !judgeReady} title={judgeReady ? '' : '需要先加载演示'}>
              {batchBusy ? <Loader2 size={16} className="spin" aria-hidden="true" /> : <RotateCw size={16} aria-hidden="true" />}批量重测可自动化用例
            </button>
          </div>
          <div className="jp-sync hint" aria-live="polite">
            {active ? <><Loader2 size={14} className="spin" aria-hidden="true" /> 有用例执行中，每 1.5 秒刷新</> : synced ? `记录同步于 ${synced.toLocaleTimeString('zh-CN', { hour12: false })}` : judgeReady ? '正在读取记录…' : ''}
            {judgeReady && !active && <button className="linkbtn" onClick={loadRuns}>刷新</button>}
          </div>
        </div>

        {casesErr && <div className="banner bad" role="alert"><div className="grow">用例加载失败：{casesErr}</div><button className="btn small ghost" onClick={loadCases}>重试</button></div>}
        {!cases && !casesErr && <div className="card panel hint" aria-busy="true"><Loader2 size={16} className="spin" aria-hidden="true" /> 正在加载用例…</div>}
        {cases && shown.length === 0 && <div className="card panel empty">没有符合筛选条件的用例。<button className="btn small ghost" onClick={() => { setTag('全部'); setVf('all') }}>清除筛选</button></div>}

        <div className="jp-cases">
          {shown.map((c) => (
            <CaseCard key={c.id} c={c} runs={byCase[c.id] || []} judgeReady={judgeReady} starting={starting.has(c.id)}
              expanded={open.has(c.id)} onToggle={() => setOpen((s) => { const n = new Set(s); if (n.has(c.id)) n.delete(c.id); else n.add(c.id); return n })}
              onRun={() => runOne(c.id)} onSaved={updateRun} />
          ))}
        </div>
      </section>

      <section id="report" className="card panel jp-report" aria-labelledby="report-h">
        <div className="panel-h"><h2 id="report-h" className="jp-h2 serif">导出实测结果</h2></div>
        <p className="banner warn"><AlertTriangle size={18} aria-hidden="true" /><span className="grow"><b>示例判定不是老师打分。</b>报告含题号、环境、版本、用例、证据（产物哈希与请求号）、真实/沙箱标识、通过/未通过/阻塞/未测及判定依据；只包含本次演示空间的记录。</span></p>
        <div className="row wrap">
          <button className="btn small ghost" onClick={() => exportReport('json')} disabled={!!reportBusy || !judgeReady}>{reportBusy === 'json' ? <Loader2 size={16} className="spin" aria-hidden="true" /> : <FileJson size={16} aria-hidden="true" />}导出 JSON</button>
          <button className="btn small ghost" onClick={() => exportReport('csv')} disabled={!!reportBusy || !judgeReady}>{reportBusy === 'csv' ? <Loader2 size={16} className="spin" aria-hidden="true" /> : <FileSpreadsheet size={16} aria-hidden="true" />}导出 CSV</button>
          <button className="btn small outline" onClick={() => exportReport('html')} disabled={!!reportBusy || !judgeReady}>{reportBusy === 'html' ? <Loader2 size={16} className="spin" aria-hidden="true" /> : <Printer size={16} aria-hidden="true" />}可打印报告</button>
          {!judgeReady && <span className="hint">加载演示并执行用例后可导出。</span>}
        </div>
        <p className="hint">重测清零：使用「5 分钟演示」中的「一键重置本次演示」，仅清空本次演示空间，不会删除其他演示或生产数据。</p>
      </section>

      <ImportDialog open={importOpen} onClose={() => setImportOpen(false)} onImported={() => setCasesKey((k) => k + 1)} />
    </>
  )
}

function CaseCard({ c, runs, judgeReady, starting, expanded, onToggle, onRun, onSaved }: {
  c: JudgeCase; runs: JudgeRun[]; judgeReady: boolean; starting: boolean; expanded: boolean; onToggle: () => void; onRun: () => void; onSaved: (r: JudgeRun) => void
}) {
  const [sel, setSel] = useState<string | null>(null)
  const latest = runs[0]
  const run = runs.find((r) => r.id === sel) || latest
  const state = caseState(runs)
  const busy = starting || state === 'running'
  const failed = latest?.status === 'done' && (latest.verdict === 'fail' || !!latest.actual?.error)
  const detailId = `case-${c.id}-detail`

  const copy = async () => toast((await copyText(c.input)) ? `已复制 ${c.id} 输入` : '复制失败，请手动选择文本', 'info')

  return (
    <article className={`card jp-case vs-${state}`} aria-labelledby={`case-${c.id}-h`}>
      <header className="jp-case-h">
        <div className="jp-case-id">
          <h3 id={`case-${c.id}-h`} className="serif">{c.id}</h3>
          <span className="chip gray">{c.tag}</span>
          <span className={`chip ${c.automation === 'auto' ? 'blue' : c.automation === 'partial' ? 'warn' : 'gray'}`}>{AUTOMATION_LABEL[c.automation]}</span>
          {c.custom && <span className="chip">评委导入 · 盲测</span>}
        </div>
        <div className="jp-case-v">
          <span className={`chip ${STATE_CHIP[state]}`} aria-label={`当前判定：${STATE_LABEL[state]}`}>
            {state === 'running' && <Loader2 size={14} className="spin" aria-hidden="true" />}{STATE_LABEL[state]}
          </span>
          {latest?.manual?.verdict && <span className="hint">（人工复核）</span>}
        </div>
        <div className="jp-case-btns">
          <button className="btn small ghost" onClick={copy} aria-label={`复制 ${c.id} 输入`}><ClipboardCopy size={16} aria-hidden="true" />复制输入</button>
          {failed ? (
            <button className="btn small outline" onClick={onRun} disabled={busy || !judgeReady}><RotateCw size={16} aria-hidden="true" />重试</button>
          ) : (
            <button className="btn small primary" onClick={onRun} disabled={busy || !judgeReady || c.automation === 'manual'} title={judgeReady ? '' : '需要先加载演示'}>
              {busy ? <Loader2 size={16} className="spin" aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}{busy ? '执行中' : runs.length ? '再测一次' : '单题实测'}
            </button>
          )}
        </div>
      </header>

      <div className="jp-io">
        <div><h4 className="jp-lbl"><i>①</i>输入</h4><p className="jp-input">{c.input}</p></div>
        <div><h4 className="jp-lbl"><i>②</i>预期（来自 cases.json）</h4><p>{c.expected}</p>{c.note && <p className="hint">核验方法：{c.note}</p>}</div>
      </div>

      <button className="jp-expander" aria-expanded={expanded} aria-controls={detailId} onClick={onToggle}>
        {expanded ? '收起执行详情' : runs.length ? `展开执行详情（${runs.length} 次执行）` : '展开执行详情'}
      </button>

      {expanded && (
        <div id={detailId} className="jp-case-body">
          {!run ? (
            <p className="hint">{judgeReady ? '尚未执行。点「单题实测」后，这里分开显示原始结果、判定、请求日志与产物。' : '加载演示后可执行；未执行的用例在报告中记为「未测」。'}</p>
          ) : (
            <RunDetail run={run} judgeReady={judgeReady} onSaved={onSaved} />
          )}
          {runs.length > 1 && (
            <div className="jp-history">
              <h4 className="jp-h4">执行历史（新 → 旧）</h4>
              <ul>
                {runs.map((r) => {
                  const v: CaseState = r.status !== 'done' ? 'running' : ((r.manual?.verdict as Verdict) || r.verdict || 'untested')
                  return (
                    <li key={r.id}>
                      <button className="jp-histbtn" aria-pressed={run?.id === r.id} onClick={() => setSel(r.id)}>
                        <span className={`chip ${STATE_CHIP[v]}`}>{STATE_LABEL[v]}</span>
                        <span>{fmtTime(r.startedAt || r.createdAt)}</span>
                        <span className="hint">{r.durationMs != null ? `${(r.durationMs / 1000).toFixed(1)} s` : '—'}</span>
                        <span className="mono hint">{r.id}</span>
                      </button>
                    </li>
                  )
                })}
              </ul>
            </div>
          )}
        </div>
      )}
    </article>
  )
}

function RunDetail({ run, judgeReady, onSaved }: { run: JudgeRun; judgeReady: boolean; onSaved: (r: JudgeRun) => void }) {
  const done = run.status === 'done'
  const { _checks: checks = [], ...raw } = run.actual || {}
  const err = typeof raw.error === 'string' ? raw.error : null
  const v = (run.verdict || 'untested') as Verdict
  const env = run.environment || {}
  const [dl, setDl] = useState('')

  const download = async (url: string, label: string, sha: string) => {
    setDl(url)
    const ext = /zip/i.test(label) ? 'zip' : 'pdf'
    const name = `${label.replace(/\s*(PDF|ZIP)$/i, '').replace(/\s+/g, '_')}_${sha.slice(0, 8)}.${ext}`
    try { await downloadFile(url, name); toast(`已下载 ${name}`, 'ok') } catch (e) { toast(`下载失败：${errText(e)}`, 'bad') } finally { setDl('') }
  }

  return (
    <div className="jp-run">
      <dl className="jp-runmeta">
        <div><dt>运行</dt><dd className="mono">{run.id}</dd></div>
        <div><dt>状态</dt><dd>{run.status === 'queued' ? '排队中' : run.status === 'running' ? '执行中' : '已完成'}{run.job ? ` · 任务 ${run.job.status}（第 ${run.job.attempts}/${run.job.maxAttempts} 次）` : ''}</dd></div>
        <div><dt>请求时间</dt><dd>{fmtTime(run.startedAt || run.createdAt)}</dd></div>
        <div><dt>耗时</dt><dd>{run.durationMs != null ? `${run.durationMs} ms` : '—'}</dd></div>
        <div><dt>环境</dt><dd>{env.env ? `${env.env} · v${env.version} · 生成 ${env.provider} · 解析 ${env.parser}` : '—'}</dd></div>
        <div><dt>性质</dt><dd><span className="chip ok">本地真实执行 · 非沙箱</span></dd></div>
      </dl>

      {!done && (
        <div className="jp-running" role="status">
          <Loader2 size={20} className="spin" aria-hidden="true" />
          <span>{run.status === 'queued' ? '已排队，等待 worker 领取…' : '后端正在通过真实接口执行，完成后先记录原始结果，再单独评分…'}</span>
        </div>
      )}

      {done && (
        <div className="jp-rv">
          <div className="jp-raw">
            <h4 className="jp-lbl"><i>③</i>原始结果（执行记录，未评分）</h4>
            {err && <div className="banner bad"><AlertTriangle size={16} aria-hidden="true" /><span className="grow">{err}</span></div>}
            <details>
              <summary>查看原始结果 JSON（{Object.keys(raw).length} 个字段，已脱敏）</summary>
              <pre className="jp-pre">{JSON.stringify(raw, null, 2)}</pre>
            </details>
          </div>
          <div className="jp-verdict">
            <h4 className="jp-lbl"><i>④</i>判定（按预期逐项比对）</h4>
            <div className="row wrap">
              <span className={`chip ${VERDICT_CHIP[v]}`}>自动：{VERDICT_LABEL[v]}</span>
              {run.manual?.verdict && <span className={`chip ${VERDICT_CHIP[run.manual.verdict]}`}>人工：{VERDICT_LABEL[run.manual.verdict]} · {run.manual.reviewer}</span>}
            </div>
            <p className="jp-basis">依据：{run.basis || '—'}</p>
            {checks.length > 0 && (
              <ul className="jp-checks">
                {checks.map((k, i) => (
                  <li key={i} className={k.ok ? 'st-pass' : 'st-fail'}><b>{k.ok ? '✓' : '✗'} {k.name}</b><span className="hint"> {k.detail}</span></li>
                ))}
              </ul>
            )}
            {v === 'manual' && !run.manual?.verdict && <p className="banner info">自动部分已完成，但本题含需评委对照可靠依据的判断，<b>不会自动标为通过</b>。请在下方填写人工复核。</p>}
            {v === 'blocked' && <p className="banner warn">阻塞：{run.basis}</p>}
          </div>
        </div>
      )}

      {(run.steps?.length || 0) > 0 && (
        <details className="jp-log">
          <summary>请求日志（{run.steps!.length} 条真实请求，含 requestId；响应已脱敏）</summary>
          <div className="jp-tblwrap">
            <table className="tbl">
              <thead><tr><th scope="col">时间</th><th scope="col">方法</th><th scope="col">路径</th><th scope="col">HTTP</th><th scope="col">耗时</th><th scope="col">requestId</th><th scope="col">说明 / 响应</th></tr></thead>
              <tbody>
                {run.steps!.map((s, i) => (
                  <tr key={i}>
                    <td className="nowrap">{new Date(s.at).toLocaleTimeString('zh-CN', { hour12: false })}</td>
                    <td><b>{s.method}</b></td>
                    <td className="mono">{s.path}</td>
                    <td><span className={`chip ${s.status < 300 ? 'ok' : s.status < 500 ? 'warn' : 'bad'}`}>{s.status}</span></td>
                    <td className="nowrap">{s.ms} ms</td>
                    <td className="mono">{s.requestId || '—'}</td>
                    <td>
                      <div>{s.note}</div>
                      <details><summary className="hint">响应</summary><pre className="jp-pre sm">{JSON.stringify(s.response, null, 2)}</pre></details>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}

      {run.artifacts?.length > 0 && (
        <div className="jp-arts">
          <h4 className="jp-h4">产物（本次执行真实文件）</h4>
          <ul>
            {run.artifacts.map((a, i) => (
              <li key={i}>
                {a.url ? (
                  <button className="btn small ghost" onClick={() => download(a.url!, a.label, a.sha256)} disabled={dl === a.url}>
                    {dl === a.url ? <Loader2 size={16} className="spin" aria-hidden="true" /> : <Download size={16} aria-hidden="true" />}{a.label}
                  </button>
                ) : <span>{a.label}（文件已清除）</span>}
                <span className="mono hint">sha256 {a.sha256}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {done && <ManualForm run={run} judgeReady={judgeReady} onSaved={onSaved} />}
    </div>
  )
}

function ManualForm({ run, judgeReady, onSaved }: { run: JudgeRun; judgeReady: boolean; onSaved: (r: JudgeRun) => void }) {
  const [verdict, setVerdict] = useState<string>(run.manual?.verdict || (run.verdict === 'manual' ? '' : ''))
  const [reviewer, setReviewer] = useState(run.manual?.reviewer || '')
  const [note, setNote] = useState(run.manual?.note || '')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const id = run.id

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!verdict) { setErr('请选择人工判定'); return }
    if (reviewer.trim().length < 2) { setErr('复核人至少 2 个字'); return }
    setBusy(true)
    setErr(null)
    try {
      const r = await judgeApi.manual(run.id, { verdict, reviewer: reviewer.trim(), note: note.trim() })
      onSaved(r)
      toast(`已记录人工复核：${VERDICT_LABEL[verdict as Verdict]}`, 'ok')
    } catch (e2) {
      setErr(errText(e2))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="jp-manual" onSubmit={submit} noValidate>
      <h4 className="jp-h4">人工复核 {run.manual?.at && <span className="hint">（上次：{fmtTime(run.manual.at)}）</span>}</h4>
      <div className="jp-manual-grid">
        <div>
          <label className="hint" htmlFor={`mv-${id}`}>人工判定</label>
          <select id={`mv-${id}`} className="select" value={verdict} onChange={(e) => setVerdict(e.target.value)}>
            <option value="">请选择…</option>
            <option value="pass">通过</option>
            <option value="fail">未通过</option>
            <option value="blocked">阻塞</option>
            <option value="untested">未测</option>
          </select>
        </div>
        <div>
          <label className="hint" htmlFor={`mr-${id}`}>复核人</label>
          <input id={`mr-${id}`} className="input" value={reviewer} onChange={(e) => setReviewer(e.target.value)} maxLength={60} placeholder="如：T04 王老师" aria-invalid={!!err && reviewer.trim().length < 2} />
        </div>
        <div className="span2">
          <label className="hint" htmlFor={`mn-${id}`}>依据 / 备注</label>
          <textarea id={`mn-${id}`} className="input jp-note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} placeholder="例如：对照巴公房子历史照片，红砖立面与转角阳台未被改变" />
        </div>
      </div>
      {err && <p className="err" role="alert">{err}</p>}
      <button className="btn small outline" type="submit" disabled={busy || !judgeReady}>{busy && <Loader2 size={16} className="spin" aria-hidden="true" />}保存人工复核</button>
    </form>
  )
}

type Kind = 'briefs' | 'print-spec'

function ImportDialog({ open, onClose, onImported }: { open: boolean; onClose: () => void; onImported: () => void }) {
  const [text, setText] = useState('')
  const [kind, setKind] = useState<Kind | null>(null)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<{ ok: boolean; lines: string[] } | null>(null)
  const [themes, setThemes] = useState<BriefInput[] | null>(null)
  const [qTheme, setQTheme] = useState('')
  const [qMotifs, setQMotifs] = useState('')
  const [qKeep, setQKeep] = useState(true)
  const fileRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (!open || themes) return
    publicGet<BriefInput[]>('/api/v1/judge/fixtures/briefs.json').then((b) => setThemes(b.filter((x) => x.theme?.trim()))).catch(() => setThemes([]))
  }, [open, themes])

  const parsed = useMemo(() => {
    if (!text.trim()) return { data: null as unknown[] | null, error: '' }
    try {
      const d = JSON.parse(text)
      if (!Array.isArray(d)) return { data: null, error: '需要 JSON 数组（briefs.json 或 print-spec.json 的格式）' }
      return { data: d as unknown[], error: '' }
    } catch (e) {
      return { data: null, error: `JSON 解析失败：${(e as Error).message}` }
    }
  }, [text])
  const detected = parsed.data ? detectKind(parsed.data) : null
  const effKind = kind || detected

  const onFile = async (f: File | undefined) => {
    if (!f) return
    if (f.size > 256 * 1024) { setResult({ ok: false, lines: ['文件超过 256 KB，已拒绝'] }); return }
    if (!/\.json$/i.test(f.name) && f.type !== 'application/json') { setResult({ ok: false, lines: ['只接受 .json 文件'] }); return }
    setText(await f.text())
    setKind(null)
    setResult(null)
  }

  const send = async (k: Kind, data: unknown[]) => {
    setBusy(true)
    setResult(null)
    try {
      const out = await judgeApi.importMaterial(k, data)
      const lines = k === 'briefs'
        ? (out.cases || []).map((c) => (c.skipped ? `跳过：${c.reason}（${JSON.stringify(c.input)}）` : `新增盲测用例 ${c.id}：${String(c.input)}`))
        : (out.specs || []).map((s) => { const x = s as { label: string; widthMm: number; heightMm: number; bleedMm: number; version: number }; return `${x.label}：${x.widthMm} × ${x.heightMm} mm，出血 ${x.bleedMm} mm（规格 v${x.version}）` })
      setResult({ ok: true, lines: lines.length ? lines : ['已导入'] })
      onImported()
      toast(k === 'briefs' ? '已导入新主题，作为盲测用例出现在列表末尾' : '已替换本次演示项目的规格', 'ok')
    } catch (e) {
      const lines = [errText(e)]
      if (e instanceof ApiError && e.details) lines.push(JSON.stringify(e.details, null, 1).slice(0, 800))
      setResult({ ok: false, lines })
    } finally {
      setBusy(false)
    }
  }

  const quickInput = `${qTheme.trim()}${qMotifs.trim() ? `｜保留${qMotifs.split(/[,，、\s]+/).filter(Boolean).join('、')}` : ''}`

  return (
    <Dialog open={open} title="导入评委新材料" onClose={onClose} wide
      footer={<button className="btn small ghost" onClick={onClose}>关闭</button>}>
      <div className="banner info"><span className="grow"><b>用途与成本：</b>把评委自带的新主题变成盲测用例（X-xx，可单题实测），或替换<b>本次演示项目</b>的印刷规格（整体校验，全有或全无）。导入本身只在本机后端执行，免费，不调用外部服务，也不上传到第三方；导入后做单题实测时，按服务端设置可能调用收费 AI（见上方说明）。导入规格后，22-03～22-05 按新规格出稿；与题面示例尺寸不同会判为「未通过」，属预期差异。</span></div>

      <h4 className="jp-h4">选主题 · 新建盲测用例</h4>
      {themes && themes.length > 0 && (
        <div className="row wrap jp-themes">
          <span className="hint">从 briefs.json 选：</span>
          {themes.map((t) => (
            <button key={t.theme} className="btn small ghost" onClick={() => { setQTheme(t.theme); setQMotifs((t.motifs || []).join('、')); setQKeep(t.preserveArchitecture !== false) }}>{t.theme}</button>
          ))}
          <span className="hint">或输入一个从未参与开发的主题。</span>
        </div>
      )}
      <div className="jp-quick">
        <div><label className="hint" htmlFor="q-theme">主题</label><input id="q-theme" className="input" value={qTheme} onChange={(e) => setQTheme(e.target.value)} maxLength={40} placeholder="如：江汉关钟楼" /></div>
        <div><label className="hint" htmlFor="q-motifs">元素（顿号或逗号分隔）</label><input id="q-motifs" className="input" value={qMotifs} onChange={(e) => setQMotifs(e.target.value)} maxLength={80} placeholder="如：钟楼、花岗岩、江鸥" /></div>
        <label className="jp-check"><input type="checkbox" checked={qKeep} onChange={(e) => setQKeep(e.target.checked)} />尊重建筑原貌</label>
      </div>
      <div className="row wrap">
        <span className="hint">条件：<b>{quickInput || '—'}</b></span>
        <button className="btn small ghost" disabled={!qTheme.trim()} onClick={async () => toast((await copyText(quickInput)) ? '已复制条件' : '复制失败', 'info')}><ClipboardCopy size={16} aria-hidden="true" />复制条件</button>
        <button className="btn small primary" disabled={busy || !qTheme.trim()} onClick={() => send('briefs', [{ theme: qTheme.trim(), motifs: qMotifs.split(/[,，、\s]+/).filter(Boolean), preserveArchitecture: qKeep }])}>
          {busy && <Loader2 size={16} className="spin" aria-hidden="true" />}作为盲测用例导入
        </button>
      </div>

      <hr className="sep" />
      <h4 className="jp-h4">导入 JSON 文件（briefs.json / print-spec.json 格式）</h4>
      <div className="row wrap">
        <input ref={fileRef} type="file" accept=".json,application/json" className="sr-only" id="imp-file" onChange={(e) => { onFile(e.target.files?.[0]); e.target.value = '' }} />
        <button className="btn small ghost" onClick={() => fileRef.current?.click()}><Upload size={16} aria-hidden="true" />选择 .json 文件</button>
        <button className="btn small ghost" onClick={async () => { try { setText(JSON.stringify(await publicGet('/api/v1/judge/fixtures/print-spec.json'), null, 2)); setKind(null) } catch (e) { toast(errText(e), 'bad') } }}>填入 print-spec.json 样例</button>
        <span className="hint">最大 256 KB，1–20 项</span>
      </div>
      <label className="sr-only" htmlFor="imp-text">材料 JSON</label>
      <textarea id="imp-text" className="input jp-json" value={text} onChange={(e) => { setText(e.target.value); setResult(null) }} placeholder='[{"theme":"江汉关","motifs":["钟楼"],"preserveArchitecture":true}]' spellCheck={false} />
      {parsed.error && <p className="err" role="alert">{parsed.error}</p>}
      {parsed.data && (
        <div className="row wrap">
          <span className="hint">识别为：</span>
          <div className="seg" role="group" aria-label="材料类型">
            <button aria-pressed={effKind === 'briefs'} onClick={() => setKind('briefs')}>主题（briefs）</button>
            <button aria-pressed={effKind === 'print-spec'} onClick={() => setKind('print-spec')}>印刷规格（print-spec）</button>
          </div>
          {!detected && !kind && <span className="err">无法自动识别，请手动选择</span>}
          <button className="btn small primary" disabled={busy || !effKind} onClick={() => effKind && parsed.data && send(effKind, parsed.data)}>
            {busy && <Loader2 size={16} className="spin" aria-hidden="true" />}导入 {parsed.data.length} 项
          </button>
        </div>
      )}
      {result && (
        <div className={`banner ${result.ok ? 'ok' : 'bad'} jp-result`} role={result.ok ? 'status' : 'alert'}>
          <ul>{result.lines.map((l, i) => <li key={i}>{l}</li>)}</ul>
        </div>
      )}
    </Dialog>
  )
}
