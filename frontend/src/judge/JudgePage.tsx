import { AlertTriangle, ArrowRight, BookOpenCheck, CircleCheck, CircleSlash, Download, FileArchive, Gavel, Loader2, PlayCircle, RefreshCw, ShieldAlert } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { ApiError, apiUrl, errText, getSession, setSession, STATIC_DEMO, type StoredSession } from '../api/client'
import { Dialog } from '../ui/Dialog'
import { Logo } from '../ui/Logo'
import SaigPanel from '../ui/SaigPanel'
import { toast } from '../ui/toast'
import CasesPanel from './CasesPanel'
import DemoPanel, { type DemoState } from './DemoPanel'
import { fmtBytes, judgeApi, productLink, type DemoInfo, type Fixture, type Overview, type ScopeState } from './judgeApi'
import './judge.css'

const SCOPE_CHIP: Record<ScopeState, [string, string]> = {
  done: ['ok', '已完成'], blocked: ['warn', '阻塞（未授权）'], disabled: ['gray', '已禁用'], pending: ['blue', '待人工'],
}

export default function JudgePage() {
  const [sess, setSess] = useState<StoredSession | null>(getSession())
  const [ov, setOv] = useState<Overview | null>(null)
  const [ovErr, setOvErr] = useState<string | null>(null)
  const [ovMs, setOvMs] = useState<number | null>(null)
  const [ovLoading, setOvLoading] = useState(true)
  const [fixtures, setFixtures] = useState<Fixture[] | null>(null)
  const [fixErr, setFixErr] = useState<string | null>(null)
  const [demo, setDemo] = useState<DemoInfo | null>(null)
  const [demoState, setDemoState] = useState<DemoState>('none')
  const [busy, setBusy] = useState<'' | 'create' | 'reset'>('')
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [resetOpen, setResetOpen] = useState(false)
  const [resetText, setResetText] = useState('')
  const [epoch, setEpoch] = useState(0) // bumps after demo create/reset so panels reload
  const [tick, setTick] = useState(0) // bumps when case runs settle so demo outputs refresh

  useEffect(() => {
    document.title = '评委专页 · #22 街印 StreetPrint'
    const f = () => setSess(getSession())
    window.addEventListener('sp-session', f)
    window.addEventListener('storage', f)
    return () => { window.removeEventListener('sp-session', f); window.removeEventListener('storage', f) }
  }, [])

  const loadOverview = useCallback(async () => {
    setOvLoading(true)
    setOvErr(null)
    const t0 = performance.now()
    try {
      const o = await judgeApi.overview()
      setOv(o)
      setOvMs(Math.round(performance.now() - t0))
    } catch (e) {
      setOvErr(errText(e))
    } finally {
      setOvLoading(false)
    }
  }, [])

  const loadFixtures = useCallback(async () => {
    setFixErr(null)
    try { setFixtures(await judgeApi.fixtures()) } catch (e) { setFixErr(errText(e)) }
  }, [])

  useEffect(() => { loadOverview(); loadFixtures() }, [loadOverview, loadFixtures])

  // Validate the stored session: judge demo / designer / expired.
  const isJudgeStored = sess?.role === 'judge' && !!sess.demoId
  useEffect(() => {
    let alive = true
    if (!sess?.token) { setDemoState('none'); setDemo(null); return }
    if (!isJudgeStored) { setDemoState('designer'); setDemo(null); return }
    setDemoState('checking')
    judgeApi.currentDemo().then((d) => { if (alive) { setDemo(d); setDemoState('judge') } }).catch((e) => {
      if (!alive) return
      setDemo(null)
      if (e instanceof ApiError && e.status === 401) setDemoState('expired')
      else if (e instanceof ApiError && e.status === 403) setDemoState('designer')
      else setDemoState('offline')
    })
    return () => { alive = false }
  }, [sess?.token, isJudgeStored, epoch])

  const projectId = demo?.primaryProjectId || (isJudgeStored ? sess?.projectId : undefined) || null
  const judgeReady = demoState === 'judge'

  const createDemo = async () => {
    setConfirmOpen(false)
    setBusy('create')
    try {
      const d = await judgeApi.createDemo()
      setSession({ token: d.token, role: 'judge', label: d.label, demoId: d.demoId, projectId: d.projectId })
      toast(`已加载隔离演示「${d.label}」`, 'ok')
      setEpoch((x) => x + 1)
    } catch (e) {
      toast(`加载演示失败：${errText(e)}`, 'bad')
    } finally {
      setBusy('')
    }
  }

  /** Ask before replacing any valid session; expired/none load directly. */
  const requestDemo = () => {
    if (demoState === 'designer' || demoState === 'judge') setConfirmOpen(true)
    else createDemo()
  }

  const startScript = () => {
    document.getElementById('script')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    if (!judgeReady && demoState !== 'checking') requestDemo()
  }

  const doReset = async () => {
    setBusy('reset')
    try {
      const r = await judgeApi.resetDemo()
      const s = getSession()
      if (s) setSession({ ...s, projectId: r.projectId })
      setDemo((d) => (d ? { ...d, primaryProjectId: r.projectId } : d))
      toast(`已清空本次演示（删除 ${r.removedFiles} 个文件），并重新载入样本副本`, 'ok')
      setResetOpen(false)
      setResetText('')
      setEpoch((x) => x + 1)
    } catch (e) {
      toast(`重置失败：${errText(e)}`, 'bad')
    } finally {
      setBusy('')
    }
  }

  const st = ov?.status
  const total = useMemo(() => (ov ? ov.brief.rubric.reduce((a, [, n]) => a + n, 0) : 0), [ov])

  return (
    <div className="jp">
      <a className="skip" href="#main">跳到正文</a>
      <div className="jp-ribbon" role="note">
        <Gavel size={15} aria-hidden="true" />
        <span>评委专页 · 与日常产品首页分开；公开材料无需登录，演示与实测在隔离会话中进行，不含真实个人数据</span>
      </div>
      <header className="jp-top">
        <a className="brand" href="/judge" aria-label="街印 评委专页">
          <Logo />
          <b>街印</b>
          <span>评委专页</span>
        </a>
        <nav className="jp-nav" aria-label="评委页导航">
          <a href="#brief">题面</a>
          <a href="#status">状态</a>
          <a href="#materials">材料</a>
          <a href="#script">5 分钟演示</a>
          <a href="#cases">逐题实测</a>
          <a href="#report">报告</a>
        </nav>
        <div className="jp-sess" aria-live="polite">
          {demoState === 'judge' && demo ? <span className="chip ok"><CircleCheck size={14} aria-hidden="true" />{demo.label}</span>
            : demoState === 'checking' ? <span className="chip gray"><Loader2 size={14} className="spin" aria-hidden="true" />核对会话</span>
              : demoState === 'designer' ? <span className="chip warn">设计师会话 · 只读评委页</span>
                : demoState === 'expired' ? <span className="chip bad">演示已失效</span>
                  : demoState === 'offline' ? <span className="chip bad">后端不可达</span>
                    : <span className="chip gray">公开只读</span>}
        </div>
      </header>

      <main id="main" className="jp-main">
        {ovErr && (
          <div className="banner bad" role="alert">
            <AlertTriangle size={18} aria-hidden="true" />
            <div className="grow">题面与状态加载失败：{ovErr}</div>
            <button className="btn small ghost" onClick={loadOverview}><RefreshCw size={16} aria-hidden="true" />重试</button>
          </div>
        )}

        {/* ---------------- first screen ---------------- */}
        <section id="brief" className="jp-hero" aria-labelledby="jp-title">
          <div className="card jp-intro">
            <div className="jp-badges">
              <span className="jp-no serif">{ov?.brief.no || '#22'}</span>
              {ov && <>
                <span className="chip">{ov.brief.level}</span>
                <span className="chip gray">发单方 · {ov.brief.client}</span>
                <span className="chip gray">验收导师席 · {ov.brief.seat}</span>
                <span className="chip gray">截止 {ov.brief.deadline}</span>
              </>}
            </div>
            <h1 id="jp-title" className="serif">{ov?.brief.title || '老街文创图案设计助手'}</h1>
            <p className="jp-sub">巴公房子，三套图案如何变成九件样品？从同一个街角出发，比较三种图案，核对明信片、帆布袋印花区和冰箱贴的裁切、出血与来源记录。</p>
            {ovLoading && !ov ? <div className="jp-skel" aria-busy="true">正在加载题面…</div> : ov && (
              <div className="jp-intro-grid">
                <div>
                  <h2 className="jp-h3">业务痛点</h2>
                  <p className="jp-pain">{ov.brief.pain}</p>
                </div>
                <div>
                  <h2 className="jp-h3">需回答的问题</h2>
                  <ol className="jp-qs">{ov.brief.questions.map((q) => <li key={q}>{q}</li>)}</ol>
                </div>
              </div>
            )}
            <div className="jp-cta">
              <a className="btn primary" href={judgeReady ? productLink(projectId, 'create') : '/'}>
                进入产品<ArrowRight size={18} aria-hidden="true" />
              </a>
              <button className="btn outline" onClick={startScript} disabled={busy === 'create'}>
                {busy === 'create' ? <Loader2 size={18} className="spin" aria-hidden="true" /> : <PlayCircle size={18} aria-hidden="true" />}
                开始 5 分钟演示
              </button>
              <a className="btn ghost" href="#materials"><Download size={18} aria-hidden="true" />下载测试材料</a>
            </div>
            <p className="hint jp-cta-hint">
              {judgeReady ? `「进入产品」将携带本次演示（${demo?.label}）打开演示项目。`
                : '未加载演示时「进入产品」打开普通产品首页；「开始 5 分钟演示」会创建一个隔离演示会话（本地、免费）。'}
            </p>
          </div>

          <div className="jp-side">
            <div className="card panel jp-rubric">
              <h2 className="jp-h2 serif">评分表</h2>
              <table className="tbl">
                <caption className="sr-only">验收标准与分值</caption>
                <thead><tr><th scope="col">验收项</th><th scope="col" className="num">满分</th></tr></thead>
                <tbody>
                  {(ov?.brief.rubric || []).map(([k, n]) => <tr key={k}><td>{k}</td><td className="num">{n}</td></tr>)}
                </tbody>
                <tfoot><tr><th scope="row">合计</th><td className="num"><b>{total || 100}</b></td></tr></tfoot>
              </table>
            </div>
            <div className="card panel jp-redlines" role="region" aria-label="红线">
              <h2 className="jp-h2 serif"><ShieldAlert size={22} aria-hidden="true" />红线</h2>
              <p className="jp-redwarn">触发任一条，本题记 0 分</p>
              <ol>{(ov?.brief.redlines || ['只用自有或公有领域素材', 'AI 生成内容加标识', '历史建筑表现要尊重原貌']).map((r) => <li key={r}>{r}</li>)}</ol>
            </div>
          </div>
        </section>

        <section className="jp-row2" aria-label="开发完成范围与系统状态">
          <div className="card panel">
            <div className="panel-h"><h2 className="jp-h2 serif">开发完成范围</h2><span className="hint">如实标注，未完成项不冒充</span></div>
            <ul className="jp-scope">
              {(ov?.scope || []).map((s) => (
                <li key={s.item}>
                  <span className={`chip ${SCOPE_CHIP[s.state]?.[0] || 'gray'}`}>{SCOPE_CHIP[s.state]?.[1] || s.state}</span>
                  <div><div>{s.item}</div>{s.note && <div className="hint">{s.note}</div>}</div>
                </li>
              ))}
            </ul>
          </div>

          <div id="status" className="card panel">
            <div className="panel-h">
              <h2 className="jp-h2 serif">当前状态</h2>
              <div className="tools"><button className="btn small ghost" onClick={loadOverview} disabled={ovLoading} aria-label="刷新状态"><RefreshCw size={16} className={ovLoading ? 'spin' : ''} aria-hidden="true" />刷新</button></div>
            </div>
            {STATIC_DEMO && <div className="banner warn" role="note" data-testid="static-status-note"><div className="grow">线上演示版没有后端：下面是本地开发栈录制时的状态快照，不是此刻的实时状态；线上不调用模型（连通自检等按钮会明确拒绝）。</div></div>}
            {!st ? <p className="hint">{ovLoading ? '正在读取…' : '状态不可用'}</p> : (
              <ul className="jp-status">
                <StatusRow ok={st.status === 'ready'} name="API" value={`${st.status === 'ready' ? '就绪' : '降级'} · ${st.env} · v${st.version}`} detail={STATIC_DEMO ? '本地录制时的快照（线上无后端）' : ovMs !== null ? `本次读取 ${ovMs} ms（/api/v1/judge/overview）` : ''} />
                {Object.entries(st.providers).map(([k, p]) => (
                  <StatusRow key={k} ok={p.state === 'ready' || p.health === 'available'} off={p.state === 'unconfigured' || p.health === 'configured' || p.state === 'test-only'}
                    name={`生成模型 · ${p.label}`}
                    value={p.state === 'ready' ? `就绪 · ${p.model}` : p.state === 'unconfigured' ? '未配置（不调用，不冒充）' : p.health ? `${p.healthLabel} · ${p.model}` : p.state}
                    detail={[p.cost, p.state === 'unconfigured' && p.env?.length ? `需环境变量：${p.env.join('、')}` : ''].filter(Boolean).join('；')} />
                ))}
                {Object.entries(st.checks).map(([k, c]) => (
                  <StatusRow key={k} ok={c.ok} name={({ database: '数据库', files: '文件目录', font: '字体', worker: '任务 worker' } as Record<string, string>)[k] || k} value={c.ok ? '正常' : '异常'} detail={c.detail} />
                ))}
                <StatusRow ok name="任务队列" value={`排队 ${st.queue.queued} · 执行中 ${st.queue.running}`} detail="" />
              </ul>
            )}
            <div id="saig" style={{ marginTop: 16, paddingTop: 14, borderTop: '1px solid var(--line)' }}><SaigPanel /></div>
          </div>
        </section>

        <section id="materials" className="card panel jp-materials" aria-labelledby="mat-h">
          <div className="panel-h">
            <h2 id="mat-h" className="jp-h2 serif">测试材料</h2>
            <span className="hint">公开下载，无需登录。示例规格不是通用厂规；size-check.pdf 仅为 1∶1 标尺（打印选「实际大小」），不是成品。</span>
          </div>
          {fixErr && <div className="banner bad" role="alert"><div className="grow">材料列表加载失败：{fixErr}</div><button className="btn small ghost" onClick={loadFixtures}>重试</button></div>}
          {!fixtures && !fixErr && <p className="hint">正在读取…</p>}
          {fixtures && (
            <ul className="jp-files">
              {fixtures.map((f) => (
                <li key={f.name}>
                  <a className="jp-file" href={apiUrl(f.url)} download={f.name}>
                    {f.name.endsWith('.zip') ? <FileArchive size={20} aria-hidden="true" /> : <Download size={20} aria-hidden="true" />}
                    <span><b>{f.name}</b><small>{fmtBytes(f.bytes)}{f.note ? ` · ${f.note}` : ''}</small></span>
                  </a>
                </li>
              ))}
            </ul>
          )}
        </section>

        <DemoPanel
          overview={ov} demoState={demoState} demo={demo} sess={sess} projectId={projectId} busy={busy} epoch={epoch} tick={tick}
          onLoadDemo={requestDemo} onReset={() => { setResetText(''); setResetOpen(true) }}
        />

        <CasesPanel judgeReady={judgeReady} demoState={demoState} onNeedDemo={requestDemo} epoch={epoch} onSettled={() => { setTick((x) => x + 1); loadOverview() }} env={st ? `${st.env} · v${st.version}` : ''} />

        <footer className="jp-foot">
          <BookOpenCheck size={16} aria-hidden="true" />
          <span>街印 StreetPrint · #22 评委专页。页面中的判定为系统按用例预期自动比对或待人工确认的示例结果，不是老师打分；真实打样与印厂签样需人工完成。</span>
        </footer>
      </main>

      <Dialog open={confirmOpen} title="加载隔离演示" onClose={() => setConfirmOpen(false)}
        footer={<>
          <button className="btn small ghost" onClick={() => setConfirmOpen(false)}>取消</button>
          <button className="btn small primary" onClick={createDemo} autoFocus>确认加载</button>
        </>}>
        {demoState === 'designer'
          ? <p>本浏览器当前是<b>设计师会话「{sess?.label}」</b>。加载演示会把本浏览器切换为一个新的<b>评委隔离会话</b>（同一存储位置）；原设计师会话的数据不会被删除，但本浏览器将不再以该身份访问。</p>
          : <p>当前已加载「{demo?.label}」。将新开一个独立演示（从样本副本开始）；旧演示的数据保留在本机服务器，但本浏览器切换到新演示。</p>}
        <p className="hint">本地运行，免费，不调用外部服务；不使用真实个人数据。</p>
      </Dialog>

      <Dialog open={resetOpen} title="重置本次演示" onClose={() => setResetOpen(false)}
        footer={<>
          <button className="btn small ghost" onClick={() => setResetOpen(false)}>取消</button>
          <button className="btn small danger" onClick={doReset} disabled={resetText !== 'RESET' || busy === 'reset'}>
            {busy === 'reset' ? <Loader2 size={16} className="spin" aria-hidden="true" /> : <CircleSlash size={16} aria-hidden="true" />}清空本次演示
          </button>
        </>}>
        <p>只清除<b>{demo?.label}</b>（<span className="mono">{demo?.demoId}</span>）下的项目、文件、任务与实测记录，然后重新载入样本副本。不会影响其他演示或生产数据。<b>此操作不可撤销。</b></p>
        <label className="f" htmlFor="reset-confirm">请输入 RESET 确认</label>
        <input id="reset-confirm" className="input" value={resetText} onChange={(e) => setResetText(e.target.value.trim())} autoComplete="off" placeholder="RESET" />
      </Dialog>
    </div>
  )
}

function StatusRow({ ok, off, name, value, detail }: { ok: boolean; off?: boolean; name: string; value: string; detail: string }) {
  return (
    <li>
      <span className={`jp-dot ${off ? 'off' : ok ? 'ok' : 'bad'}`} aria-hidden="true" />
      <div className="grow">
        <div className="row between wrap"><b>{name}</b><span className={`chip ${off ? 'gray' : ok ? 'ok' : 'bad'}`}>{value}</span></div>
        {detail && <div className="hint">{detail}</div>}
      </div>
    </li>
  )
}
