import { ChevronDown, CircleHelp, Cloud, CloudOff, History, MapPin, Pencil, RefreshCw } from 'lucide-react'
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, ApiError, ensureSession, errText, getSession, setSession, StoredSession } from '../api/client'
import type { Job, Me, Placement, Preflight, Project, Readiness, Revision } from '../api/types'
import { Dialog } from '../ui/Dialog'
import { Logo } from '../ui/Logo'
import { toast } from '../ui/toast'
import { providerName } from '../ui/provider'
import ApplyTab from './ApplyTab'
import CheckTab from './CheckTab'
import CreateTab from './CreateTab'
import ExportTab from './ExportTab'
import SourcesTab from './SourcesTab'

export type Tab = 'create' | 'apply' | 'check' | 'sources' | 'export'
const TABS: { id: Tab; label: string }[] = [
  { id: 'create', label: '图案创作' },
  { id: 'apply', label: '商品套用' },
  { id: 'check', label: '印刷检查' },
  { id: 'sources', label: '素材来源' },
  { id: 'export', label: '打样导出' },
]

export type SaveState = 'saved' | 'dirty' | 'saving' | 'error'

interface Ctx {
  me: Me | null
  ready: Readiness | null
  project: Project | null
  revision: Revision | null
  placements: Placement[]
  preflight: Preflight | null
  genJob: Job | null
  setGenJob: (j: Job | null) => void
  reload: (opts?: { quiet?: boolean }) => Promise<void>
  setProject: (p: Project) => void
  openProject: (id: string) => void
  go: (tab: Tab, extra?: Record<string, string>) => void
  param: (k: string) => string | null
  setParam: (k: string, v: string) => void
  saveState: SaveState
  setSaveState: (s: SaveState) => void
  refreshPreflight: () => Promise<void>
}

const C = createContext<Ctx | null>(null)
export const useApp = () => useContext(C)!

export function provenance(rev: Revision | null): { text: string; cls: string } {
  const vs = (rev?.designs || []).map((d) => d.activeVersion).filter(Boolean)
  if (!vs.length) return { text: '尚未生成', cls: 'gray' }
  if (vs.some((v) => v!.isSample)) return { text: '样本 · 预生成，非本次生成', cls: 'gray' }
  const ai = vs.filter((v) => v!.aiGenerated).length
  const services = Array.from(new Set(vs.filter((v) => v!.aiGenerated).map((v) => providerName(v!.provider))))
  if (ai === vs.length) return { text: `AI 生成图案（${services.join(' + ')}）`, cls: '' }
  if (ai) return { text: `混合：${ai} 套 AI 生成 · ${vs.length - ai} 套程序生成`, cls: '' }
  const note = typeof rev?.params?.providerNote === 'string' ? rev.params.providerNote : ''
  // provider left to the server and SAIG unusable: say it is the fallback, not a choice
  return { text: note ? '程序生成 · 非 AI（SAIG 不可用时的降级）' : '程序生成 · 非 AI', cls: 'blue' }
}

export default function ProductApp() {
  const [sp, setSp] = useSearchParams()
  const nav = useNavigate()
  const [boot, setBoot] = useState<'loading' | 'ok' | 'error'>('loading')
  const [bootErr, setBootErr] = useState('')
  const [me, setMe] = useState<Me | null>(null)
  const [ready, setReady] = useState<Readiness | null>(null)
  const [project, setProject] = useState<Project | null>(null)
  const [revision, setRevision] = useState<Revision | null>(null)
  const [placements, setPlacements] = useState<Placement[]>([])
  const [preflight, setPreflight] = useState<Preflight | null>(null)
  const [genJob, setGenJob] = useState<Job | null>(null)
  const [saveState, setSaveState] = useState<SaveState>('saved')
  const [loadErr, setLoadErr] = useState('')
  const tab = (sp.get('tab') as Tab) || 'create'
  const pid = sp.get('project')
  const loadSeq = useRef(0)
  const pidRef = useRef<string | null>(pid)
  pidRef.current = pid ?? pidRef.current

  const param = useCallback((k: string) => sp.get(k), [sp])
  const setParam = useCallback((k: string, v: string) => {
    setSp((prev) => { const n = new URLSearchParams(prev); n.set(k, v); return n }, { replace: true })
  }, [setSp])
  const go = useCallback((t: Tab, extra: Record<string, string> = {}) => {
    setSp((prev) => { const n = new URLSearchParams(prev); n.set('tab', t); Object.entries(extra).forEach(([k, v]) => n.set(k, v)); return n })
    window.scrollTo({ top: 0 })
  }, [setSp])
  const openProject = useCallback((id: string) => {
    pidRef.current = id
    setSp((prev) => { const n = new URLSearchParams(prev); n.set('project', id); n.delete('new'); return n })
  }, [setSp])

  // boot: session + readiness
  useEffect(() => {
    let alive = true
    ;(async () => {
      try {
        await ensureSession()
        const [m, r] = await Promise.all([api.me(), api.ready().catch(() => null)])
        if (!alive) return
        setMe(m)
        setReady(r)
        if (!pid) {
          const s = getSession()
          const list = await api.listProjects()
          const target = s?.projectId && list.find((p) => p.id === s.projectId) ? s.projectId : list[0]?.id
          if (target) openProject(target)
        }
        setBoot('ok')
      } catch (e) {
        if (!alive) return
        setBootErr(errText(e))
        setBoot('error')
      }
    })()
    return () => { alive = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const refreshPreflight = useCallback(async () => {
    const id = pidRef.current
    if (!id) return
    try { setPreflight(await api.preflight(id)) } catch { /* shown elsewhere */ }
  }, [])

  // Always reads the latest project id (pidRef), so callbacks captured before navigation stay correct.
  const reload = useCallback(async (opts: { quiet?: boolean } = {}) => {
    const pid = pidRef.current
    if (!pid) { setProject(null); setRevision(null); setPlacements([]); setPreflight(null); return }
    const seq = ++loadSeq.current
    try {
      const p = await api.getProject(pid)
      const rev = p.activeRevisionId ? await api.revision(p.activeRevisionId) : null
      const [pls, pf] = await Promise.all([api.placements(pid), rev ? api.preflight(pid) : Promise.resolve(null)])
      if (seq !== loadSeq.current) return
      setProject(p); setRevision(rev); setPlacements(pls); setPreflight(pf); setLoadErr('')
      const s = getSession()
      if (s && s.projectId !== p.id) setSession({ ...s, projectId: p.id })
    } catch (e) {
      if (seq !== loadSeq.current) return
      if (e instanceof ApiError && e.status === 404) { setLoadErr('项目不存在或不属于当前会话（评委演示与设计师会话彼此隔离）。'); setProject(null) }
      else if (!opts.quiet) setLoadErr(errText(e))
    }
  }, [])

  useEffect(() => { if (boot === 'ok') reload() }, [boot, reload, pid])

  const ctx: Ctx = useMemo(() => ({
    me, ready, project, revision, placements, preflight, genJob, setGenJob, reload, setProject, openProject, go, param, setParam, saveState, setSaveState, refreshPreflight,
  }), [me, ready, project, revision, placements, preflight, genJob, reload, openProject, go, param, setParam, saveState, refreshPreflight])

  if (boot === 'loading') return <div className="empty" style={{ paddingTop: 160 }}><div className="spinner" />正在连接街印服务…</div>
  if (boot === 'error') return (
    <div className="empty" style={{ paddingTop: 140 }}>
      <h2 className="serif">无法连接后端</h2><p>{bootErr}</p>
      <button className="btn primary" onClick={() => window.location.reload()}><RefreshCw size={18} />重试</button>
    </div>
  )

  return (
    <C.Provider value={ctx}>
      <TopBar tab={tab} />
      <Hero />
      {loadErr && <div style={{ padding: '0 20px' }}><div className="banner bad"><span className="grow">{loadErr}</span><button className="btn small ghost" onClick={() => reload()}>重试</button><button className="btn small ghost" onClick={() => nav('/')}>回到我的项目</button></div></div>}
      <main id="main">
        {tab === 'create' && <CreateTab />}
        {tab === 'apply' && <ApplyTab />}
        {tab === 'check' && <CheckTab />}
        {tab === 'sources' && <SourcesTab />}
        {tab === 'export' && <ExportTab />}
      </main>
    </C.Provider>
  )
}

function TopBar({ tab }: { tab: Tab }) {
  const { me, go, project } = useApp()
  const [menu, setMenu] = useState(false)
  const [projects, setProjects] = useState<Project[]>([])
  const nav = useNavigate()
  const { openProject } = useApp()
  const s: StoredSession | null = getSession()
  useEffect(() => { if (menu) api.listProjects().then(setProjects).catch(() => setProjects([])) }, [menu])
  return (
    <header className="topbar">
      <a className="brand" href="/" onClick={(e) => { e.preventDefault(); go('create') }}><Logo /><b>街印</b><span>文创设计台</span></a>
      <nav className="nav" aria-label="主导航">
        {TABS.map((t) => (
          <button key={t.id} aria-current={tab === t.id ? 'page' : undefined} onClick={() => go(t.id)} disabled={!project && t.id !== 'create'} title={!project && t.id !== 'create' ? '先创建项目' : undefined}>{t.label}</button>
        ))}
      </nav>
      <div className="userbox">
        <Link className="iconbtn" to="/judge" aria-label="评委专页与帮助" title="评委专页与帮助"><CircleHelp size={22} /></Link>
        <span style={{ width: 1, height: 22, background: 'var(--line-2)' }} />
        <div style={{ position: 'relative' }}>
          <button className="row" style={{ border: 0, background: 'none', cursor: 'pointer', gap: 10, minHeight: 40 }} onClick={() => setMenu((v) => !v)} aria-expanded={menu} aria-haspopup="menu">
            <span className="avatar" aria-hidden="true">{(me?.label || '小')[0]}</span>
            <span className="uname" style={{ fontSize: 17 }}>{me?.label || '小林'}</span>
            {me && <span className="rolechip">{me.roleLabel}</span>}
            <ChevronDown size={18} />
          </button>
          {menu && (
            <div className="menu" role="menu" style={{ minWidth: 260 }} onMouseLeave={() => setMenu(false)}>
              <div className="hint" style={{ padding: '6px 12px' }}>我的项目（仅当前会话可见）</div>
              {projects.map((p) => (
                <button key={p.id} role="menuitem" onClick={() => { openProject(p.id); setMenu(false) }}>
                  {p.theme}{p.isSample ? <span className="chip gray" style={{ fontSize: 12 }}>样本副本</span> : null}{project?.id === p.id ? ' ✓' : ''}
                </button>
              ))}
              <button role="menuitem" onClick={() => { setMenu(false); nav('/?tab=create&new=1') }}>＋ 新建项目</button>
              <button role="menuitem" onClick={() => nav('/judge')}>评委专页</button>
              {s?.role === 'judge' && <div className="hint" style={{ padding: '6px 12px' }}>当前为评委演示会话：{s.demoId}</div>}
              <button role="menuitem" onClick={() => { setSession(null); window.location.href = '/' }}>退出当前会话</button>
            </div>
          )}
        </div>
      </div>
    </header>
  )
}

function Hero() {
  const app = useApp()
  const { saveState, reload, setProject, setSaveState } = app
  const fresh = app.param('new') === '1'
  const project = fresh ? null : app.project
  const revision = fresh ? null : app.revision
  const [hist, setHist] = useState(false)
  const [editing, setEditing] = useState(false)
  const [title, setTitle] = useState('')
  const thumb = revision?.designs.find((d) => d.slot === 'A')?.activeVersion?.thumb?.url
  const saveTitle = async () => {
    if (!project) return
    const t = title.trim()
    if (t.length < 2) { toast('主题至少 2 个字', 'bad'); return }
    setSaveState('saving')
    try {
      const p = await api.patchProject(project.id, { theme: t, version: project.version })
      setProject(p); setSaveState('saved'); setEditing(false)
      toast('主题已保存；重新生成后图案才会响应新主题')
    } catch (e) { setSaveState('error'); toast(errText(e), 'bad') }
  }
  const pill = {
    saved: <><Cloud size={18} />已保存</>, dirty: <><CloudOff size={18} />未保存</>, saving: <><span className="spinner" style={{ width: 16, height: 16, margin: 0, borderWidth: 2 }} />保存中</>, error: <><CloudOff size={18} />保存失败</>,
  }[saveState]
  return (
    <section className="hero">
      {thumb ? <img className="thumb" src={thumb} alt="当前方案 A 缩略图" /> : <div className="thumb" aria-hidden="true" />}
      <div className="divider" />
      <div>
        {editing ? (
          <form className="row" onSubmit={(e) => { e.preventDefault(); saveTitle() }}>
            <input className="input serif" style={{ fontSize: 28, width: 280 }} value={title} onChange={(e) => setTitle(e.target.value)} aria-label="主题名称" autoFocus maxLength={60} />
            <button className="btn small primary">保存</button><button type="button" className="btn small ghost" onClick={() => setEditing(false)}>取消</button>
          </form>
        ) : (
          <h1>{project?.theme || '新建文创主题'}{project && <button className="iconbtn" aria-label="修改主题名称" onClick={() => { setTitle(project.theme); setEditing(true) }}><Pencil size={22} /></button>}</h1>
        )}
        <div className="loc"><MapPin size={18} />{project?.location || '未填写地点'}{project?.isSample && <span className="chip gray" style={{ marginLeft: 10 }}>由样本复制的演示项目</span>}</div>
      </div>
      <div className="right">
        <span className="pill" role="status" aria-live="polite">{pill}</span>
        <button className="pill" onClick={() => setHist(true)} disabled={!project}><History size={18} />历史版本</button>
      </div>
      {project && <HistoryDialog open={hist} onClose={() => setHist(false)} onChanged={() => reload()} />}
    </section>
  )
}

function HistoryDialog({ open, onClose, onChanged }: { open: boolean; onClose: () => void; onChanged: () => void }) {
  const { project } = useApp()
  const [revs, setRevs] = useState<Revision[] | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => {
    if (!open || !project) return
    setRevs(null); setErr('')
    api.revisions(project.id).then(setRevs).catch((e) => setErr(errText(e)))
  }, [open, project])
  const activate = async (id: string) => {
    try { await api.activateRevision(id); toast('已切换到该版本'); onChanged(); onClose() } catch (e) { toast(errText(e), 'bad') }
  }
  return (
    <Dialog open={open} title="历史版本" onClose={onClose} wide>
      {err && <div className="banner bad">{err}</div>}
      {!revs && !err && <div className="empty"><div className="spinner" />加载中</div>}
      {revs && revs.length === 0 && <div className="empty">还没有生成记录</div>}
      {revs && revs.map((r) => (
        <div key={r.id} className="row" style={{ borderBottom: '1px solid var(--line)', padding: '12px 0', gap: 16, flexWrap: 'wrap' }}>
          <div style={{ minWidth: 220 }}>
            <b className="serif" style={{ fontSize: 18 }}>第 {r.number} 轮 · {String(r.params.theme || '')}</b>
            <div className="hint">{new Date(r.createdAt).toLocaleString()} · {r.isSample ? '样本（预生成）' : r.provider === 'procedural' ? (r.params?.providerNote ? '程序生成（降级：SAIG 不可用）' : '程序生成') : r.provider === 'saig' || r.provider === 'volc' ? `AI 生成（${providerName(r.provider)}）` : providerName(r.provider)} · {r.status}</div>
            <div className="hint mono">{r.id}</div>
          </div>
          <div className="row" style={{ gap: 8 }}>
            {r.designs.map((d) => d.activeVersion?.thumb ? <img key={d.id} src={d.activeVersion.thumb.url} alt={`${d.slot} ${d.name}`} width={64} height={64} style={{ borderRadius: 8, objectFit: 'cover' }} /> : <span key={d.id} className="chip gray">{d.slot} {d.activeVersion?.status || '—'}</span>)}
          </div>
          <div style={{ marginLeft: 'auto' }}>
            {r.isActive ? <span className="chip ok">当前版本</span> : <button className="btn small outline" onClick={() => activate(r.id)}>切换到此版本</button>}
          </div>
        </div>
      ))}
    </Dialog>
  )
}
