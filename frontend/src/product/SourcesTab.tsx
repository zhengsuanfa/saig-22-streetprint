import { ArrowRight, Camera, CircleCheck, CircleX, Clock3, Copyright, Download, FileText, Layers, Pencil, Search, Sparkles, Trash2, Upload, Wand2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { api, ApiError, downloadFile, errText } from '../api/client'
import type { Source, Version } from '../api/types'
import { Dialog } from '../ui/Dialog'
import { toast } from '../ui/toast'
import { provenance, useApp } from './ProductApp'

type Filter = 'all' | 'procedural' | 'ai_generated' | 'own_photo' | 'public_domain'
const FILTERS: { id: Filter; label: string; icon: JSX.Element }[] = [
  { id: 'all', label: '全部素材', icon: <Layers size={22} /> },
  { id: 'procedural', label: '程序生成', icon: <Wand2 size={22} /> },
  { id: 'ai_generated', label: 'AI 生成', icon: <Sparkles size={22} /> },
  { id: 'own_photo', label: '自有拍摄', icon: <Camera size={22} /> },
  { id: 'public_domain', label: '公有领域', icon: <Copyright size={22} /> },
]
const MISSING_LABEL: Record<string, string> = {
  author: '作者/工具', license: '许可或生成凭证', evidence: '证据', evidence_path: '来源路径', sha256: '哈希', file: '文件', file_hash: '文件哈希不符',
  ai_label: 'AI 标识', ai_label_position: 'AI 标识位置', usage_scope: '使用范围', acquired_at: '取得时间',
}

export default function SourcesTab() {
  const { project, revision, reload, go } = useApp()
  const [list, setList] = useState<Source[] | null>(null)
  const [err, setErr] = useState('')
  const [filter, setFilter] = useState<Filter>('all')
  const [scope, setScope] = useState<'current' | 'all'>('current')
  const [q, setQ] = useState('')
  const [selId, setSelId] = useState<string | null>(null)
  const [upload, setUpload] = useState(false)
  const [edit, setEdit] = useState<Source | null>(null)
  const [reviewOpen, setReviewOpen] = useState<string | null>(null)
  const [delTarget, setDelTarget] = useState<Source | null>(null)

  const load = async () => {
    if (!project) return
    setErr('')
    try { setList(await api.sources(project.id, scope)) } catch (e) { setErr(errText(e)); setList([]) }
  }
  useEffect(() => { load() }, [project?.id, revision?.id, scope]) // eslint-disable-line react-hooks/exhaustive-deps

  const shown = useMemo(() => (list || []).filter((s) => (filter === 'all' || s.kind === filter) && (!q.trim() || `${s.title} ${s.code} ${s.evidence} ${s.authorOrTool}`.toLowerCase().includes(q.trim().toLowerCase()))), [list, filter, q])
  const sel = shown.find((s) => s.id === selId) || shown[0] || null
  const count = (f: Filter) => (list || []).filter((s) => f === 'all' || s.kind === f).length
  const versions = (revision?.designs || []).map((d) => ({ d, v: d.activeVersion })).filter((x) => x.v) as { d: NonNullable<typeof revision>['designs'][number]; v: Version }[]
  const pendingReviews = versions.filter((x) => x.v.review?.status === 'pending' || x.v.review?.status === 'rejected')
  const genComplete = (list || []).filter((s) => s.kind === 'procedural' || s.kind === 'ai_generated')
  const prov = provenance(revision)
  const versionOf = (s: Source) => versions.find((x) => x.v.id === s.designVersionId || s.linkedVersionIds.includes(x.v.id))

  if (!project) return null
  const csv = async () => {
    try { await downloadFile(`/api/v1/projects/${project.id}/sources.csv`, `素材来源表-${project.theme}.csv`); toast('来源表已下载', 'ok') } catch (e) { toast(errText(e), 'bad') }
  }
  const del = async () => {
    if (!delTarget) return
    try { await api.deleteSource(delTarget.id); toast('已删除该上传素材'); setDelTarget(null); setSelId(null); load() } catch (e) { toast(errText(e), 'bad') }
  }

  return (
    <div className="work" style={{ gridTemplateColumns: 'minmax(0, 340px) minmax(0, 1fr)' }}>
      <section className="card panel" aria-labelledby="flt-h">
        <div className="panel-h"><Layers size={24} color="var(--accent)" /><h2 id="flt-h">来源筛选</h2></div>
        <div role="group" aria-label="来源类型">
          {FILTERS.map((f) => (
            <button key={f.id} className="filter" aria-pressed={filter === f.id} onClick={() => setFilter(f.id)}>
              <span style={{ color: 'var(--accent)' }}>{f.icon}</span>{f.label}<span className="n">{count(f.id)}</span>
            </button>
          ))}
        </div>
        <div className="seg" role="group" aria-label="范围" style={{ marginTop: 12 }}>
          <button aria-pressed={scope === 'current'} onClick={() => setScope('current')}>当前版本</button>
          <button aria-pressed={scope === 'all'} onClick={() => setScope('all')}>全部历史</button>
        </div>
        <hr className="sep" />
        <h3 className="serif" style={{ fontSize: 22, margin: '0 0 10px' }}>核验项目</h3>
        <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 10, fontSize: 16 }}>
          <VerifyItem ok={genComplete.length > 0 && genComplete.every((s) => s.complete)} text={`生成记录完整 ${genComplete.filter((s) => s.complete).length}/${genComplete.length}`} />
          <VerifyItem ok={(list || []).filter((s) => s.kind === 'ai_generated').every((s) => !!s.aiLabel && !!s.aiLabelPosition)} text={`AI 标识与位置 ${(list || []).filter((s) => s.kind === 'ai_generated').length ? '' : '（本轮无 AI 内容）'}`} />
          <VerifyItem ok={(list || []).every((s) => s.complete)} text={`来源证据齐全 ${(list || []).filter((s) => s.complete).length}/${(list || []).length}`} />
          <VerifyItem ok={pendingReviews.length === 0} text={pendingReviews.length ? `建筑原貌待复核 ${pendingReviews.length} 套` : '建筑原貌复核完成'} />
        </ul>
        <button className="btn outline block" style={{ marginTop: 22 }} onClick={() => setReviewOpen(pendingReviews[0]?.v.id || versions[0]?.v.id || null)} disabled={!versions.length}>
          <Clock3 size={20} />{pendingReviews.length ? '建筑原貌待复核' : '查看原貌复核'}
        </button>
      </section>

      <section className="card main" aria-labelledby="src-h">
        <div className="panel-h" style={{ flexWrap: 'wrap' }}>
          <h2 id="src-h">素材来源</h2>
          <span className={`chip ${prov.cls}`}>{prov.text}</span>
          <div className="tools" style={{ flex: '1 1 260px', justifyContent: 'flex-end' }}>
            <label className="row" style={{ border: '1px solid var(--line-2)', borderRadius: 12, padding: '0 12px', background: '#fffdfa', minHeight: 44, flex: '0 1 380px' }}>
              <Search size={18} color="var(--muted)" /><span className="sr-only">搜索</span>
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="搜索素材名称、编号或提示词" style={{ border: 0, outline: 0, background: 'none', flex: 1, minWidth: 0, fontSize: 15 }} />
            </label>
          </div>
        </div>
        {err && <div className="banner bad"><span className="grow">{err}</span><button className="btn small ghost" onClick={load}>重试</button></div>}
        {!list && !err && <div className="empty"><div className="spinner" />加载来源记录…</div>}
        {list && shown.length === 0 && <div className="empty">没有符合条件的素材。<button className="btn small outline" onClick={() => setUpload(true)}><Upload size={16} />上传自有拍摄 / 公有领域素材</button></div>}
        {list && shown.length > 0 && (
          <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1.15fr)', gap: 20, alignItems: 'start' }} className="srcgrid">
            <div className="srclist" role="listbox" aria-label="素材列表">
              {shown.map((s) => {
                const v = versionOf(s)
                return (
                  <button key={s.id} className="srcitem" role="option" aria-selected={sel?.id === s.id} onClick={() => setSelId(s.id)}>
                    {s.file ? <img src={s.file.mime.startsWith('image/') ? (v?.v.thumb?.url || s.file.url) : ''} alt="" /> : <span className="ph" />}
                    <span style={{ minWidth: 0 }}>
                      <b>{v ? `${v.d.slot} ${v.d.name}` : s.title}</b>
                      <span className="mono" style={{ fontSize: 14, color: 'var(--ink-2)' }}>{s.code}</span>
                      {!s.complete && <span className="chip bad" style={{ fontSize: 12, marginTop: 4 }}>缺 {s.missing.length} 项证据</span>}
                    </span>
                    <span className={`chip ${s.kind === 'ai_generated' ? '' : s.kind === 'procedural' ? 'blue' : 'gray'}`} style={{ marginLeft: 'auto', fontSize: 13 }}>{s.kind === 'procedural' ? '程序生成' : s.kindLabel}</span>
                  </button>
                )
              })}
            </div>
            {sel && <SourceDetail s={sel} v={versionOf(sel)?.v || null} onEdit={() => setEdit(sel)} onDelete={() => setDelTarget(sel)} onReview={(vid) => setReviewOpen(vid)} />}
          </div>
        )}
        <div className="foot" style={{ marginTop: 18 }}>
          <span className="label">共 {list?.length ?? 0} 条记录</span>
          <div className="actions" style={{ flexWrap: 'wrap' }}>
            <button className="btn ghost" onClick={() => setUpload(true)}><Upload size={20} />上传素材</button>
            <button className="btn ghost" onClick={csv}><Download size={20} />导出来源表</button>
            <button className="btn primary" onClick={() => go('export')}>打样导出<ArrowRight size={20} /></button>
          </div>
        </div>
      </section>
      <UploadSourceDialog open={upload} onClose={() => setUpload(false)} projectId={project.id} purpose="reference" onDone={() => load()} />
      {edit && <EditSourceDialog s={edit} onClose={() => setEdit(null)} onDone={() => { setEdit(null); load(); reload({ quiet: true }) }} />}
      {reviewOpen && <ReviewDialog versionId={reviewOpen} onClose={() => setReviewOpen(null)} onDone={async () => { setReviewOpen(null); await reload({ quiet: true }); load() }} />}
      <Dialog open={!!delTarget} title="删除上传素材" onClose={() => setDelTarget(null)} footer={<><button className="btn ghost" onClick={() => setDelTarget(null)}>取消</button><button className="btn primary" style={{ background: 'var(--bad)' }} onClick={del}>确认删除</button></>}>
        <p>将删除 {delTarget?.code} {delTarget?.title} 的来源记录与文件。生成记录不可删除；已被生成版本引用的参考图也会被拒绝删除。</p>
      </Dialog>
    </div>
  )
}

function VerifyItem({ ok, text }: { ok: boolean; text: string }) {
  return <li className="row" style={{ gap: 10 }}>{ok ? <CircleCheck size={22} color="var(--ok)" aria-label="通过" /> : <CircleX size={22} color="var(--bad)" aria-label="未通过" />}{text}</li>
}

function SourceDetail({ s, v, onEdit, onDelete, onReview }: { s: Source; v: Version | null; onEdit: () => void; onDelete: () => void; onReview: (vid: string) => void }) {
  const img = v?.thumb?.url || (s.file?.mime.startsWith('image/') ? s.file.url : '')
  const rows: [string, string][] = [
    ['记录编号', s.code], ['来源类型', s.kindLabel], ['作者 / 工具', s.authorOrTool || '—'], ['许可 / 凭证', s.license || '—'],
    ['来源路径', s.evidencePath || '—'], ['SHA-256', s.sha256 || '—'], ['取得时间', s.acquiredAt ? new Date(s.acquiredAt).toLocaleString() : '—'],
    ['使用范围', s.usageScope || '—'], ['AI 标识', s.kind === 'ai_generated' ? `${s.aiLabel || '缺'} · ${s.aiLabelPosition || '缺位置'}` : '不适用（非 AI）'],
  ]
  if (v) rows.push(['原貌审核', v.review ? `${v.review.statusLabel}${v.review.reviewer ? ` · ${v.review.reviewer}` : ''}` : '不涉及'])
  return (
    <div className="card" style={{ padding: 16, boxShadow: 'none' }} aria-live="polite">
      {img && <img src={img} alt={`${s.title} 预览`} style={{ width: '100%', aspectRatio: '3 / 1.1', objectFit: 'cover', borderRadius: 12 }} />}
      {s.isSample && <div className="banner warn" style={{ marginTop: 10 }}><span className="grow">样本素材（预生成，非本次生成）</span></div>}
      <table className="tbl" style={{ marginTop: 10, fontSize: 15 }}>
        <tbody>{rows.map(([k, val]) => <tr key={k}><th style={{ width: 110, background: 'none', position: 'static' }}>{k}</th><td className={k === 'SHA-256' || k === '来源路径' ? 'mono' : ''}>{val}</td></tr>)}</tbody>
      </table>
      <div style={{ marginTop: 10 }}>
        <div style={{ fontSize: 16, marginBottom: 6 }}>{s.kind === 'procedural' || s.kind === 'ai_generated' ? '提示词摘要 / 生成凭证' : '证据说明'}</div>
        <div style={{ background: '#f6eee4', borderRadius: 10, padding: '10px 14px', whiteSpace: 'pre-wrap', fontSize: 15 }}>{s.evidence || '（缺）'}</div>
      </div>
      {!s.complete && <div className="banner bad" style={{ marginTop: 10 }}><span className="grow">缺少：{s.missing.map((m) => MISSING_LABEL[m] || m).join('、')}。缺证据的素材会阻止正式出稿。</span></div>}
      <div className="row" style={{ marginTop: 12, flexWrap: 'wrap', justifyContent: 'center' }}>
        <button className="btn small outline" onClick={onEdit}><Pencil size={16} />补充 / 修改证据</button>
        {s.file && <button className="btn small ghost" onClick={() => downloadFile(s.file!.downloadUrl || s.file!.url, s.file!.name).catch((e) => toast(errText(e), 'bad'))}><FileText size={16} />下载原件</button>}
        {v?.review && <button className="btn small ghost" onClick={() => onReview(v.id)}><Clock3 size={16} />原貌审核</button>}
        {(s.kind === 'own_photo' || s.kind === 'public_domain') && <button className="btn small ghost" onClick={onDelete}><Trash2 size={16} />删除</button>}
      </div>
    </div>
  )
}

export function UploadSourceDialog({ open, onClose, projectId, purpose, onDone }: { open: boolean; onClose: () => void; projectId: string; purpose: 'reference' | 'artwork'; onDone: (s: Source) => void }) {
  const [file, setFile] = useState<File | null>(null)
  const [kind, setKind] = useState<'own_photo' | 'public_domain'>('own_photo')
  const [title, setTitle] = useState('')
  const [author, setAuthor] = useState('')
  const [license, setLicense] = useState('本人拍摄，授权本项目使用')
  const [evidence, setEvidence] = useState('')
  const [acq, setAcq] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { if (open) { setFile(null); setErr(''); setTitle(''); setEvidence('') } }, [open])
  useEffect(() => { setLicense(kind === 'own_photo' ? '本人拍摄，授权本项目使用' : '公有领域（写明依据）') }, [kind])
  const submit = async () => {
    setErr('')
    if (!file) { setErr('请选择图片文件'); return }
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) { setErr('只支持 JPEG / PNG / WebP（服务端还会检查真实文件头）'); return }
    if (file.size > 15 * 1024 * 1024) { setErr('文件超过 15 MB'); return }
    if (!title.trim() || !author.trim() || !license.trim()) { setErr('标题、作者、许可依据不能为空'); return }
    if (kind === 'public_domain' && evidence.trim().length < 6) { setErr('公有领域素材必须写明依据（出处链接、作者卒年或 CC0 声明）'); return }
    const fd = new FormData()
    fd.append('file', file); fd.append('kind', kind); fd.append('title', title.trim()); fd.append('authorOrTool', author.trim()); fd.append('license', license.trim())
    fd.append('evidence', evidence.trim()); fd.append('purpose', purpose)
    if (acq) fd.append('acquiredAt', new Date(acq).toISOString())
    setBusy(true)
    try { const s = await api.uploadSource(projectId, fd); toast(`已登记 ${s.code}`, 'ok'); onDone(s); onClose() } catch (e) { setErr(errText(e)) } finally { setBusy(false) }
  }
  return (
    <Dialog open={open} title="上传自有拍摄 / 公有领域素材" onClose={onClose} footer={<><button className="btn ghost" onClick={onClose}>取消</button><button className="btn primary" onClick={submit} disabled={busy}>{busy ? '上传中…' : '上传并登记'}</button></>}>
      <div className="banner info"><span className="grow">用途：作为本项目的参考图与来源凭证，文件只存于本机服务端，不外发、无费用。禁止上传他人作品、网络图片或本页设计截图。</span></div>
      <label className="f" htmlFor="up-file">图片文件（JPEG/PNG/WebP，≤ 15 MB）</label>
      <input id="up-file" type="file" accept="image/jpeg,image/png,image/webp" onChange={(e) => setFile(e.target.files?.[0] || null)} />
      <label className="f">来源类型</label>
      <div className="seg" role="group" aria-label="来源类型">
        <button aria-pressed={kind === 'own_photo'} onClick={() => setKind('own_photo')}>自有拍摄</button>
        <button aria-pressed={kind === 'public_domain'} onClick={() => setKind('public_domain')}>公有领域</button>
      </div>
      <label className="f" htmlFor="up-title">标题</label>
      <input id="up-title" className="input" value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} placeholder="如：巴公房子转角立面（2024 秋自摄）" />
      <label className="f" htmlFor="up-author">作者</label>
      <input id="up-author" className="input" value={author} maxLength={120} onChange={(e) => setAuthor(e.target.value)} placeholder="拍摄者姓名" />
      <label className="f" htmlFor="up-lic">许可依据</label>
      <input id="up-lic" className="input" value={license} maxLength={200} onChange={(e) => setLicense(e.target.value)} />
      <label className="f" htmlFor="up-ev">证据说明{kind === 'public_domain' && '（必填）'}</label>
      <textarea id="up-ev" className="input" value={evidence} maxLength={2000} onChange={(e) => setEvidence(e.target.value)} placeholder="拍摄设备与时间 / 公有领域出处链接与依据" style={{ minHeight: 80 }} />
      <label className="f" htmlFor="up-acq">取得时间</label>
      <input id="up-acq" className="input" type="datetime-local" value={acq} onChange={(e) => setAcq(e.target.value)} />
      {err && <div className="banner bad" role="alert" style={{ marginTop: 12 }}><span className="grow">{err}</span></div>}
    </Dialog>
  )
}

function EditSourceDialog({ s, onClose, onDone }: { s: Source; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState({ authorOrTool: s.authorOrTool, license: s.license, evidence: s.evidence, evidencePath: s.evidencePath, usageScope: s.usageScope, aiLabel: s.aiLabel, aiLabelPosition: s.aiLabelPosition })
  const [err, setErr] = useState('')
  const save = async () => {
    setErr('')
    try { await api.patchSource(s.id, { ...f, version: s.version }); toast('来源信息已更新', 'ok'); onDone() } catch (e) { setErr(e instanceof ApiError && e.code === 'CONFLICT' ? '记录已被修改，请关闭后刷新' : errText(e)) }
  }
  const field = (k: keyof typeof f, label: string, area = false) => (
    <div key={k}>
      <label className="f" htmlFor={`es-${k}`}>{label}</label>
      {area ? <textarea id={`es-${k}`} className="input" value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} style={{ minHeight: 80 }} />
        : <input id={`es-${k}`} className="input" value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} />}
    </div>
  )
  return (
    <Dialog open title={`补充来源证据 · ${s.code}`} onClose={onClose} footer={<><button className="btn ghost" onClick={onClose}>取消</button><button className="btn primary" onClick={save}>保存</button></>}>
      {(s.kind === 'procedural' || s.kind === 'ai_generated') && <div className="banner info"><span className="grow">生成记录由系统写入（工具、seed、提示词、哈希）；这里清空任一必填项会使该方案被预检阻止。</span></div>}
      {field('authorOrTool', '作者 / 工具')}{field('license', '许可 / 生成凭证')}{field('evidence', '证据说明', true)}{field('evidencePath', '来源路径')}{field('usageScope', '使用范围')}
      {s.kind === 'ai_generated' && <>{field('aiLabel', 'AI 标识文字')}{field('aiLabelPosition', 'AI 标识位置')}</>}
      {err && <div className="banner bad" role="alert" style={{ marginTop: 12 }}><span className="grow">{err}</span></div>}
    </Dialog>
  )
}

export function ReviewDialog({ versionId, onClose, onDone }: { versionId: string; onClose: () => void; onDone: () => void }) {
  const { revision } = useApp()
  const designs = (revision?.designs || []).filter((d) => d.activeVersion)
  const [vid, setVid] = useState(versionId)
  const v = designs.find((d) => d.activeVersion!.id === vid)?.activeVersion || null
  const d = designs.find((x) => x.activeVersion!.id === vid)
  const [status, setStatus] = useState<'approved' | 'rejected' | 'not_applicable'>('approved')
  const [reviewer, setReviewer] = useState('')
  const [basis, setBasis] = useState('')
  const [notes, setNotes] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async () => {
    setErr('')
    if (reviewer.trim().length < 2) { setErr('请填写复核人（至少 2 个字）'); return }
    if (basis.trim().length < 4) { setErr('请写明对照的可靠依据（至少 4 个字）'); return }
    setBusy(true)
    try { await api.review(vid, { status, reviewer: reviewer.trim(), basis: basis.trim(), notes }); toast('复核结果已记录', 'ok'); onDone() } catch (e) { setErr(errText(e)) } finally { setBusy(false) }
  }
  return (
    <Dialog open title="建筑原貌人工复核" onClose={onClose} wide footer={<><button className="btn ghost" onClick={onClose}>取消</button><button className="btn primary" onClick={submit} disabled={busy || !v}>提交复核</button></>}>
      <div className="banner warn"><span className="grow">生成图不是史料。请对照自有拍摄照片、文保公示或档案等可靠依据，确认窗洞、转角、阳台等主体特征未被歪曲后再通过。未通过或待复核时，涉及建筑的方案不能进入生产。</span></div>
      <div className="seg" role="group" aria-label="方案">
        {designs.map((x) => <button key={x.id} aria-pressed={vid === x.activeVersion!.id} onClick={() => setVid(x.activeVersion!.id)}>{x.slot} {x.name} · {x.activeVersion!.review?.statusLabel || '不涉及'}</button>)}
      </div>
      {v && (
        <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 260px) minmax(0, 1fr)', gap: 18, marginTop: 14 }} className="srcgrid">
          {v.thumb && <img src={v.thumb.url} alt={`${d?.slot} ${d?.name}`} style={{ width: '100%', borderRadius: 12 }} />}
          <div>
            {v.review?.reviewer && <div className="hint">上次：{v.review.statusLabel} · {v.review.reviewer} · {v.review.basis}</div>}
            {!v.depictsArchitecture && <div className="hint">此方案不直接描绘建筑立面，可选择「不适用」。</div>}
            <label className="f">结论</label>
            <div className="seg" role="group" aria-label="复核结论">
              <button aria-pressed={status === 'approved'} onClick={() => setStatus('approved')}>通过</button>
              <button aria-pressed={status === 'rejected'} onClick={() => setStatus('rejected')}>不通过</button>
              <button aria-pressed={status === 'not_applicable'} onClick={() => setStatus('not_applicable')}>不适用</button>
            </div>
            <label className="f" htmlFor="rv-who">复核人</label>
            <input id="rv-who" className="input" value={reviewer} onChange={(e) => setReviewer(e.target.value)} maxLength={60} />
            <label className="f" htmlFor="rv-basis">对照依据</label>
            <textarea id="rv-basis" className="input" style={{ minHeight: 80 }} value={basis} onChange={(e) => setBasis(e.target.value)} maxLength={500} placeholder="如：OWN-001 自摄立面照片；江岸区文保点公示信息" />
            <label className="f" htmlFor="rv-notes">备注</label>
            <input id="rv-notes" className="input" value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={500} />
          </div>
        </div>
      )}
      {err && <div className="banner bad" role="alert" style={{ marginTop: 12 }}><span className="grow">{err}</span></div>}
    </Dialog>
  )
}
