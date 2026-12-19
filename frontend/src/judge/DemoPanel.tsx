import { AlertTriangle, ArrowUpRight, Download, Loader2, LifeBuoy, PlayCircle, RefreshCw, RotateCcw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api, downloadFile, errText, type StoredSession } from '../api/client'
import type { Design, ExportRec, Preflight } from '../api/types'
import { toast } from '../ui/toast'
import { fmtTime, judgeApi, productLink, type DemoInfo, type Overview, type SampleSet } from './judgeApi'

export type DemoState = 'none' | 'checking' | 'judge' | 'designer' | 'expired' | 'offline'

const EXPORT_STATUS: Record<string, [string, string]> = { ready: ['ok', '已完成'], running: ['gray', '生成中'], queued: ['gray', '排队中'], blocked: ['warn', '被预检阻止'], failed: ['bad', '失败'] }
const TAB_LABEL: Record<string, string> = { create: '图案创作', apply: '商品套用', check: '印刷检查', sources: '素材来源', export: '打样导出' }

interface Props {
  overview: Overview | null; demoState: DemoState; demo: DemoInfo | null; sess: StoredSession | null; projectId: string | null
  busy: string; epoch: number; tick: number; onLoadDemo: () => void; onReset: () => void
}

export default function DemoPanel({ overview, demoState, demo, sess, projectId, busy, epoch, tick, onLoadDemo, onReset }: Props) {
  const [samples, setSamples] = useState<SampleSet[] | null>(null)
  const [samplesErr, setSamplesErr] = useState<string | null>(null)
  const judgeReady = demoState === 'judge'

  const loadSamples = useCallback(() => {
    setSamplesErr(null)
    judgeApi.samples().then(setSamples).catch((e) => setSamplesErr(errText(e)))
  }, [])
  useEffect(() => { loadSamples() }, [loadSamples])

  const script = overview?.demoScript || []

  return (
    <section id="script" className="jp-section" aria-labelledby="script-h">
      <div className="jp-sec-h">
        <h2 id="script-h" className="serif">5 分钟演示</h2>
        <p className="hint">按 JUDGE.md 每分钟操作编排；每张卡片直达产品对应画面，并携带本次演示项目。</p>
      </div>

      <div className={`card jp-sessbar ${judgeReady ? 'on' : ''}`} aria-live="polite">
        <div className="grow">
          {demoState === 'checking' && <p><Loader2 size={16} className="spin" aria-hidden="true" /> 正在核对本浏览器保存的演示会话…</p>}
          {demoState === 'none' && <p><b>尚未加载演示。</b>公开材料可直接查看；直达产品与逐题实测需要一个隔离演示会话（本地、免费，按演示 ID 分配样本副本，不含真实个人数据）。</p>}
          {demoState === 'designer' && <p><b>本浏览器当前是设计师会话「{sess?.label}」</b>，评委页以只读方式展示公开材料。加载演示会替换为评委隔离会话（需确认）。</p>}
          {demoState === 'expired' && <p className="st-fail"><b>演示会话已失效</b>（令牌被重置或已过期）。请重新加载一个演示。</p>}
          {demoState === 'offline' && <p className="st-fail"><b>无法连接后端</b>，暂时无法核对演示会话。请确认后端运行后刷新页面。</p>}
          {judgeReady && demo && (
            <dl className="jp-dl">
              <div><dt>演示</dt><dd><b>{demo.label}</b></dd></div>
              <div><dt>演示 ID</dt><dd className="mono">{demo.demoId}</dd></div>
              <div><dt>演示项目</dt><dd className="mono">{projectId || '—'}</dd></div>
              <div><dt>创建于</dt><dd>{fmtTime(demo.createdAt)}</dd></div>
            </dl>
          )}
        </div>
        <div className="jp-sessbtns">
          <button className={`btn small ${judgeReady ? 'ghost' : 'primary'}`} onClick={onLoadDemo} disabled={busy === 'create' || demoState === 'checking'}>
            {busy === 'create' ? <Loader2 size={16} className="spin" aria-hidden="true" /> : <PlayCircle size={16} aria-hidden="true" />}
            {judgeReady ? '新开一个演示' : demoState === 'designer' ? '加载演示（替换会话）' : '一键加载演示'}
          </button>
          {judgeReady && (
            <button className="btn small danger-outline" onClick={onReset} disabled={busy === 'reset'}>
              <RotateCcw size={16} aria-hidden="true" />一键重置本次演示
            </button>
          )}
        </div>
      </div>

      <ol className="jp-steps">
        {script.map((s, i) => (
          <li key={s.minute} className="card jp-step">
            <div className="jp-min serif">{s.minute}<small> 分钟</small></div>
            <h3 className="serif">{s.title}</h3>
            <p>{s.action}</p>
            {judgeReady && projectId ? (
              <a className="btn small outline" href={productLink(projectId, s.tab)} aria-label={`第 ${i + 1} 步：打开产品「${TAB_LABEL[s.tab] || s.tab}」`}>
                直达「{TAB_LABEL[s.tab] || s.tab}」<ArrowUpRight size={16} aria-hidden="true" />
              </a>
            ) : (
              <button className="btn small ghost" onClick={onLoadDemo} disabled={demoState === 'checking'} title="直达链接需要携带演示项目">
                先加载演示
              </button>
            )}
          </li>
        ))}
        {!script.length && <li className="hint">演示剧本随题面一起加载…</li>}
      </ol>

      <div className="jp-two">
        <div className="card panel">
          <div className="panel-h">
            <h3 className="jp-h2 serif">样本图案</h3>
            <span className="chip warn">样本 · 预生成，非本次生成</span>
          </div>
          <p className="hint">以下是部署时用本地程序化生成器预先生成的样本，仅用于讲解与现场失败备用，不代表本次执行结果。演示项目从这些样本的<b>副本</b>开始；在产品「图案创作」中点「重新生成」或单套重试，得到的才是标为「本次新生成」的结果。</p>
          {samplesErr && <div className="banner bad" role="alert"><div className="grow">样本加载失败：{samplesErr}</div><button className="btn small ghost" onClick={loadSamples}>重试</button></div>}
          {!samples && !samplesErr && <p className="hint">正在读取样本…</p>}
          {samples?.length === 0 && <p className="hint">暂无样本（运行初始化命令加载演示数据后出现）。</p>}
          {samples?.map((set) => (
            <div key={set.theme} className="jp-gallery-set">
              <div className="row wrap"><b className="serif jp-theme">{set.theme}</b><span className="hint">元素：{set.motifs.join('、') || '—'}</span></div>
              <div className="jp-gallery">
                {set.designs.map((d) => (
                  <figure key={d.slot} className="jp-thumb sample">
                    {d.thumb ? <img src={d.thumb.url} alt={`样本 ${d.slot} ${d.name}`} /> : <div className="ph" />}
                    <span className="jp-stamp">样本</span>
                    <figcaption><b>{d.slot} · {d.name}</b><small>{d.label}</small><small>seed {d.seed ?? '—'} · {d.provider === 'procedural' ? '本地程序化（非 AI）' : d.provider}</small></figcaption>
                  </figure>
                ))}
              </div>
            </div>
          ))}
        </div>
        <DemoProject projectId={judgeReady ? projectId : null} epoch={epoch} tick={tick} />
      </div>

      {judgeReady && projectId && <DemoOutputs projectId={projectId} epoch={epoch} tick={tick} />}

      <div className="card panel jp-fallback" role="note">
        <h3 className="jp-h2 serif"><LifeBuoy size={20} aria-hidden="true" />现场失败备用方案（非实时执行）</h3>
        <p>{overview?.fallback || '现场失败时：使用已标注的样本项目讲解流程，并展示 evidence/ 中的真实截图与脱敏报告；不会伪装成实时执行。'}</p>
        <p className="hint">备用方案中出现的任何结果都会标注为「样本」或「历史证据」，不计为本次实测。</p>
      </div>
    </section>
  )
}

/** Current designs of the demo project: shows which are sample copies and which were generated in this session. */
function DemoProject({ projectId, epoch, tick }: { projectId: string | null; epoch: number; tick: number }) {
  const [designs, setDesigns] = useState<Design[] | null>(null)
  const [theme, setTheme] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  const load = useCallback(async () => {
    if (!projectId) return
    setLoading(true)
    setErr(null)
    try {
      const p = await api.getProject(projectId)
      setTheme(p.theme)
      if (!p.activeRevisionId) { setDesigns([]); return }
      const rev = await api.revision(p.activeRevisionId)
      setDesigns(rev.designs)
    } catch (e) {
      setErr(errText(e))
    } finally {
      setLoading(false)
    }
  }, [projectId])
  useEffect(() => { setDesigns(null); load() }, [load, epoch])
  useEffect(() => { if (tick) load() }, [tick]) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="card panel">
      <div className="panel-h">
        <h3 className="jp-h2 serif">本次演示项目</h3>
        {projectId && <div className="tools"><button className="btn small ghost" onClick={load} disabled={loading} aria-label="刷新演示项目"><RefreshCw size={16} className={loading ? 'spin' : ''} aria-hidden="true" />刷新</button></div>}
      </div>
      {!projectId ? <p className="hint">加载演示后，这里显示演示项目当前三套方案，并逐套标明「样本副本」或「本次新生成」。</p> : (
        <>
          {err && <div className="banner bad" role="alert"><div className="grow">{err}</div><button className="btn small ghost" onClick={load}>重试</button></div>}
          {!designs && !err && <p className="hint">正在读取…</p>}
          {designs && <p className="hint">主题：<b>{theme}</b>。回到本页点「刷新」即可看到产品中重新生成的结果。</p>}
          <div className="jp-gallery">
            {designs?.map((d) => {
              const v = d.activeVersion
              const isNew = v && !v.isSample
              return (
                <figure key={d.id} className={`jp-thumb ${isNew ? 'fresh' : 'sample'}`}>
                  {v?.thumb ? <img src={v.thumb.url} alt={`${d.slot} ${d.name}`} /> : <div className="ph" />}
                  <span className={`jp-stamp ${isNew ? 'new' : ''}`}>{isNew ? '本次新生成' : '样本副本'}</span>
                  <figcaption>
                    <b>{d.slot} · {d.name}{d.locked ? ' · 已锁定' : ''}</b>
                    <small>v{v?.number ?? '—'} · {v?.provider === 'procedural' ? '本地程序化（非 AI）' : v?.provider}{v?.aiGenerated ? ' · AI 生成已标识' : ''}</small>
                    <small>{fmtTime(v?.generatedAt)} · seed {v?.seed ?? '—'}</small>
                  </figcaption>
                </figure>
              )
            })}
          </div>
        </>
      )}
    </div>
  )
}

/** Preflight items and real export packages of this demo project. */
function DemoOutputs({ projectId, epoch, tick }: { projectId: string; epoch: number; tick: number }) {
  const [pf, setPf] = useState<Preflight | null>(null)
  const [exps, setExps] = useState<ExportRec[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [dl, setDl] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    setErr(null)
    try {
      const [a, b] = await Promise.all([api.preflight(projectId), api.exports(projectId)])
      setPf(a)
      setExps(b)
    } catch (e) {
      setErr(errText(e))
    } finally {
      setLoading(false)
    }
  }, [projectId])
  useEffect(() => { load() }, [load, epoch, tick])

  const download = async (url: string, name: string) => {
    setDl(url)
    try { await downloadFile(url, name); toast(`已下载 ${name}`, 'ok') } catch (e) { toast(`下载失败：${errText(e)}`, 'bad') } finally { setDl('') }
  }

  return (
    <div className="card panel jp-outputs">
      <div className="panel-h">
        <h3 className="jp-h2 serif">本次成果：预检与打样包</h3>
        <div className="tools"><button className="btn small ghost" onClick={load} disabled={loading}><RefreshCw size={16} className={loading ? 'spin' : ''} aria-hidden="true" />刷新</button></div>
      </div>
      {err && <div className="banner bad" role="alert"><div className="grow">{err}</div><button className="btn small ghost" onClick={load}>重试</button></div>}
      <div className="jp-two tight">
        <div>
          <h4 className="jp-h4">预检（{pf ? `${pf.readyCount}/${pf.total} 件可生产` : '…'}）</h4>
          {pf && pf.status !== 'ready' && <p className="hint"><AlertTriangle size={14} aria-hidden="true" /> 未就绪的件不会进入正式导出；常见原因是建筑原貌尚未人工复核（需在产品「素材来源」中由复核人签字）。</p>}
          <ul className="jp-pf">
            {pf?.items.map((it) => {
              const bad = it.checks.filter((c) => c.status === 'fail' || c.status === 'warn')
              return (
                <li key={it.placementId}>
                  <details>
                    <summary>
                      <span className={`chip ${it.status === 'ready' ? 'ok' : 'bad'}`}>{it.status === 'ready' ? '就绪' : '阻止'}</span>
                      <span>{it.slot} {it.designName} × {it.productLabel}</span>
                      {bad.length > 0 && <span className="hint">{bad.map((c) => c.label).join('、')}</span>}
                    </summary>
                    <ul className="jp-checks">
                      {it.checks.map((c) => (
                        <li key={c.id} className={`st-${c.status}`}><b>{c.status === 'pass' ? '✓' : c.status === 'fail' ? '✗' : c.status === 'warn' ? '!' : '–'} {c.label}</b>{c.blocking ? '（阻断）' : ''}<span className="hint"> {c.detail}</span></li>
                      ))}
                    </ul>
                  </details>
                </li>
              )
            })}
          </ul>
        </div>
        <div>
          <h4 className="jp-h4">导出记录（本次演示真实产物）</h4>
          {exps?.length === 0 && <p className="hint">尚无导出。在产品「打样导出」中导出，或运行用例 22-03～22-05（校验稿）/ 22-08（正式包）。</p>}
          <ul className="jp-exps">
            {exps?.map((x) => (
              <li key={x.id}>
                <div className="row wrap">
                  <span className={`chip ${x.mode === 'production' ? 'ok' : 'blue'}`}>{x.mode === 'production' ? '正式九件包' : '校验稿（非成品）'}</span>
                  <span className={`chip ${EXPORT_STATUS[x.status]?.[0] || 'gray'}`}>{EXPORT_STATUS[x.status]?.[1] || x.status}</span>
                  <span className="hint">{fmtTime(x.createdAt)} · {x.items.length} 件</span>
                </div>
                {x.file && (
                  <button className="btn small ghost" onClick={() => download(x.file!.url, x.file!.name)} disabled={dl === x.file.url}>
                    {dl === x.file.url ? <Loader2 size={16} className="spin" aria-hidden="true" /> : <Download size={16} aria-hidden="true" />}{x.file.name}
                  </button>
                )}
                {x.file && <div className="mono hint">sha256 {x.file.sha256}</div>}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  )
}
