import { ArrowRight, Check, LayoutGrid, List, Lock, MoreHorizontal, Plus, RefreshCw, RotateCcw, SlidersHorizontal, Sparkles, Unlock, Upload, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api, ApiError, errText, STATIC_DEMO, STATIC_DEMO_WRITE, waitJob } from '../api/client'
import type { AiBrief, Design, Job, PromptPreview, Source, Version } from '../api/types'
import { Dialog } from '../ui/Dialog'
import { toast } from '../ui/toast'
import { FALLBACK_REASON, providerName } from '../ui/provider'
import { provenance, useApp } from './ProductApp'
import { UploadSourceDialog } from './SourcesTab'

const STYLE_OPTIONS = ['暖调复古', '清新淡雅', '高对比', '低饱和']

interface Form {
  theme: string; location: string; motifs: string[]; requirements: string; stylePrefs: string[]
  preserveArchitecture: boolean; architectureConstraints: string
}
type Slot = 'A' | 'B' | 'C'
const SLOTS: Slot[] = ['A', 'B', 'C']
const EMPTY: Form = { theme: '', location: '武汉 · 江岸区', motifs: [], requirements: '', stylePrefs: [], preserveArchitecture: true, architectureConstraints: '' }

export default function CreateTab() {
  const app = useApp()
  const { project, revision, ready, genJob, setGenJob, reload, setProject, openProject, setSaveState, param, setParam, go, me } = app
  const [form, setForm] = useState<Form>(EMPTY)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [motifDraft, setMotifDraft] = useState('')
  // the theme the current elements were chosen for; changing the theme must not silently reuse the old theme's elements
  const [motifsFor, setMotifsFor] = useState('')
  // default: real AI (SAIG) whenever it is configured and this session may call it; procedural is the labelled fallback
  const [provider, setProvider] = useState('procedural')
  const [providerTouched, setProviderTouched] = useState(false)
  const [busy, setBusy] = useState(false)
  const [view, setView] = useState<'grid' | 'list'>('grid')
  const [refs, setRefs] = useState<Source[]>([])
  const [refSel, setRefSel] = useState<string[]>([])
  const [upload, setUpload] = useState(false)
  const [jobErr, setJobErr] = useState<{ job: Job; text: string } | null>(null)
  const [brief, setBrief] = useState<AiBrief | null>(null)
  const [briefBusy, setBriefBusy] = useState(false)
  const [briefErr, setBriefErr] = useState<string | null>(null)
  const [preview, setPreview] = useState<PromptPreview | null>(null)
  const [promptEdits, setPromptEdits] = useState<Partial<Record<Slot, string>>>({})
  const abortRef = useRef<AbortController | null>(null)
  const isNew = !project || param('new') === '1'
  const slot = (param('slot') as 'A' | 'B' | 'C') || 'A'

  // form <- project
  useEffect(() => {
    setPromptEdits({})
    if (isNew) { setForm(EMPTY); setMotifsFor(''); return }
    setMotifsFor(project!.theme)
    setForm({
      theme: project!.theme, location: project!.location || '', motifs: project!.motifs, requirements: project!.requirements,
      stylePrefs: project!.stylePrefs, preserveArchitecture: project!.preserveArchitecture, architectureConstraints: project!.architectureConstraints,
    })
    setErrors({})
  }, [project?.id, project?.version, isNew]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!project || isNew) { setRefs([]); return }
    api.sources(project.id, 'all').then((l) => setRefs(l.filter((s) => s.kind === 'own_photo' || s.kind === 'public_domain'))).catch(() => setRefs([]))
  }, [project?.id, isNew, upload]) // eslint-disable-line react-hooks/exhaustive-deps

  // resume an unfinished generation job after refresh / restart (jobs are recoverable server-side)
  useEffect(() => {
    if (!revision || genJob) return
    const pending = revision.designs.find((d) => d.activeVersion?.status === 'pending' && d.activeVersion.jobId)
    const jid = pending?.activeVersion?.jobId || ((revision.status === 'queued' || revision.status === 'running') ? revision.jobId : null)
    if (jid) follow(jid)
  }, [revision?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => () => abortRef.current?.abort(), [])


  const askBrief = async () => {
    const t = form.theme.trim()
    if (!project && t.length < 2) { setBriefErr('先填主题（至少 2 个字），再让 AI 拆解元素'); return }
    setBriefBusy(true); setBriefErr(null)
    const draft = { location: form.location, motifs: motifsStale ? [] : form.motifs, requirements: form.requirements }
    try {
      // new theme: no project yet, so ask with the draft alone; saved project: same call scoped to the project
      setBrief(project && !isNew ? await api.aiBrief(project.id, { theme: t || project.theme, ...draft }) : await api.aiBriefDraft({ theme: t, ...draft }))
    } catch (e) { setBriefErr(errText(e)) } finally { setBriefBusy(false) }
  }

  const dirty = useMemo(() => {
    if (isNew || !project) return form.theme.trim() !== ''
    return form.theme !== project.theme || form.location !== (project.location || '') || form.requirements !== project.requirements
      || form.preserveArchitecture !== project.preserveArchitecture || form.architectureConstraints !== project.architectureConstraints
      || JSON.stringify(form.motifs) !== JSON.stringify(project.motifs) || JSON.stringify(form.stylePrefs) !== JSON.stringify(project.stylePrefs)
  }, [form, project, isNew])
  useEffect(() => { setSaveState(dirty ? 'dirty' : 'saved') }, [dirty, setSaveState])

  const themeNow = form.theme.trim()
  const motifsStale = form.motifs.length > 0 && motifsFor.trim() !== '' && themeNow !== '' && themeNow !== motifsFor.trim()
  const setMotifs = (motifs: string[]) => { setForm({ ...form, motifs }); setMotifsFor(themeNow) }

  const validate = (): boolean => {
    const e: Record<string, string> = {}
    const t = form.theme.trim()
    if (!t) e.theme = '主题不能为空'
    else if (t.length < 2) e.theme = '主题至少 2 个字'
    if (aiProvider) for (const sl of SLOTS) {
      const v = promptEdits[sl]
      if (v !== undefined && v.trim().length < 4) e[`prompt${sl}`] = '提示词至少 4 个字；不想改就点「恢复默认」'
    }
    if (motifsStale) e.motifs = `主题已改为「${themeNow}」，提取元素仍是「${motifsFor.trim()}」的；请先清空、改写或确认保留，再生成`
    if (form.requirements.length > 100) e.requirements = '创作要求最多 100 字'
    if (form.preserveArchitecture && form.architectureConstraints.length > 200) e.architectureConstraints = '最多 200 字'
    setErrors(e)
    return Object.keys(e).length === 0
  }

  async function follow(jobId: string) {
    abortRef.current?.abort()
    const ctrl = new AbortController()
    abortRef.current = ctrl
    setJobErr(null)
    try {
      const final = await waitJob(jobId, (j) => setGenJob(j), ctrl.signal)
      await reload({ quiet: true })
      if (final.status === 'succeeded') toast('三套图案已生成', 'ok')
      else if (final.status === 'cancelled') toast('已取消生成；已完成的方案保留')
      else setJobErr({ job: final, text: final.error?.message || '生成失败' })
      setGenJob(final.status === 'failed' ? final : null)
    } catch (e) {
      if (e instanceof ApiError && e.code === 'CANCELLED') return
      setJobErr({ job: { id: jobId } as Job, text: errText(e) })
    }
  }

  const submit = async () => {
    if (STATIC_DEMO) { toast(STATIC_DEMO_WRITE, 'bad'); return } // the public static site never generates or replays results
    if (!validate()) return
    setBusy(true)
    try {
      let p = project
      const body = {
        theme: form.theme.trim(), location: form.location.trim(), motifs: form.motifs, requirements: form.requirements,
        stylePrefs: form.stylePrefs, preserveArchitecture: form.preserveArchitecture, architectureConstraints: form.preserveArchitecture ? form.architectureConstraints : '',
      }
      if (isNew || !p) {
        p = await api.createProject(body)
        openProject(p.id)
      } else if (dirty) {
        setSaveState('saving')
        p = await api.patchProject(p.id, { ...body, version: p.version })
      }
      setProject(p!)
      setSaveState('saved')
      const out = await api.generate(p!.id, { provider, referenceSourceIds: refSel, ...(aiProvider ? { prompts: customPrompts() } : {}) })
      setGenJob(out.job)
      await reload({ quiet: true })
      follow(out.job.id)
    } catch (e) {
      setSaveState(dirty ? 'error' : 'saved')
      if (e instanceof ApiError && e.code === 'VALIDATION_ERROR' && e.details && Array.isArray(e.details)) {
        const fe: Record<string, string> = {}
        ;(e.details as { field: string; message: string }[]).forEach((d) => { fe[d.field.split('.').pop() || d.field] = d.message })
        setErrors(fe)
      }
      if (e instanceof ApiError && e.code === 'DUPLICATE_SUBMISSION') toast('已有生成任务在进行，请等待完成或取消后再试', 'bad')
      else toast(errText(e), 'bad')
    } finally { setBusy(false) }
  }

  const cancel = async () => {
    if (!genJob) return
    try { await api.cancelJob(genJob.id); toast('已请求取消，正在停止…') } catch (e) { toast(errText(e), 'bad') }
  }
  const retryJob = async () => {
    if (!jobErr?.job?.id) return
    try { const j = await api.retryJob(jobErr.job.id); setGenJob(j); follow(j.id) } catch (e) { toast(errText(e), 'bad') }
  }

  const resetForm = () => {
    setMotifsFor(isNew || !project ? '' : project.theme)
    if (isNew || !project) setForm(EMPTY)
    else setForm({ theme: project.theme, location: project.location, motifs: project.motifs, requirements: project.requirements, stylePrefs: project.stylePrefs, preserveArchitecture: project.preserveArchitecture, architectureConstraints: project.architectureConstraints })
    setErrors({})
  }
  const addMotif = () => {
    const m = motifDraft.trim()
    if (!m) return
    if (m.length > 12) { setErrors({ ...errors, motifs: '单个元素最多 12 字' }); return }
    if (form.motifs.includes(m)) { setMotifDraft(''); return }
    if (form.motifs.length >= 8) { setErrors({ ...errors, motifs: '最多 8 个元素' }); return }
    setMotifs([...form.motifs, m]); setMotifDraft(''); setErrors({ ...errors, motifs: '' })
  }

  const running = !!genJob && (genJob.status === 'queued' || genJob.status === 'running')
  const saig = ready?.providers?.saig
  const saigOk = !STATIC_DEMO && saig?.state === 'configured' // the static site never calls the model, whatever the snapshot said
  const stubOk = !!ready?.providers?.['test-stub'] // test environment only (the server lists it nowhere else)
  const aiProvider = provider === 'saig' || provider === 'volc' || provider === 'test-stub'
  const volcOk = !STATIC_DEMO && ready?.providers?.volc?.state === 'configured'
  const aiAllowed = me?.role !== 'judge' || !!saig?.judgeAllowed
  useEffect(() => {
    // SAIG stays the default (the original); 火山方舟 is an added option, picked when SAIG is not configured
    if (!providerTouched) setProvider(!aiAllowed ? 'procedural' : saigOk ? 'saig' : volcOk ? 'volc' : 'procedural')
  }, [saigOk, volcOk, aiAllowed, providerTouched])
  const volcModel = ready?.providers?.volc?.model || ''
  const customPrompts = (): Partial<Record<Slot, string>> => {
    const out: Partial<Record<Slot, string>> = {}
    for (const sl of SLOTS) {
      const v = promptEdits[sl]
      if (v !== undefined && v.trim() !== (preview?.slots[sl].body || '').trim()) out[sl] = v.trim()
    }
    return out
  }
  // the exact prompt bodies the server would send for the form as it is now (no model call, nothing written)
  useEffect(() => {
    if (!aiProvider || STATIC_DEMO || themeNow.length < 2) { setPreview(null); return }
    const ctrl = new AbortController()
    const t = setTimeout(() => {
      api.promptPreview({ theme: themeNow, location: form.location, stylePrefs: form.stylePrefs, motifs: form.motifs, requirements: form.requirements,
        preserveArchitecture: form.preserveArchitecture, architectureConstraints: form.preserveArchitecture ? form.architectureConstraints : '' }, ctrl.signal)
        .then(setPreview).catch(() => undefined)
    }, 300)
    return () => { clearTimeout(t); ctrl.abort() }
  }, [aiProvider, themeNow, form.location, form.stylePrefs, form.motifs, form.requirements, form.preserveArchitecture, form.architectureConstraints]) // eslint-disable-line react-hooks/exhaustive-deps
  const edited = customPrompts()
  const designs = isNew ? [] : revision?.designs || []
  const sel = designs.find((d) => d.slot === slot) || designs[0]
  const prov = provenance(isNew ? null : revision)

  return (
    <div className="work">
      <section className="card panel" aria-labelledby="cond-h">
        <div className="panel-h">
          <SlidersHorizontal size={24} color="var(--accent)" />
          <h2 id="cond-h">创作条件</h2>
          <div className="tools"><button className="btn small ghost" onClick={resetForm} disabled={!dirty}><RotateCcw size={16} />重置</button></div>
        </div>
        <form onSubmit={(e) => { e.preventDefault(); submit() }} noValidate>
          <label className="f" htmlFor="theme">主题</label>
          <input id="theme" className="input" value={form.theme} maxLength={60} placeholder="如：巴公房子、黎黄陂路、坤厚里" aria-invalid={!!errors.theme} aria-describedby="theme-err"
            onChange={(e) => setForm({ ...form, theme: e.target.value })} />
          {errors.theme && <div className="err" id="theme-err" role="alert">{errors.theme}</div>}

          <label className="f" htmlFor="motif-in">提取元素</label>
          <div className="tags">
            {form.motifs.map((m) => (
              <span className="tag" key={m}>{m}<button type="button" aria-label={`删除元素 ${m}`} onClick={() => setMotifs(form.motifs.filter((x) => x !== m))}><X size={16} /></button></span>
            ))}
            <span className="addtag">
              <input id="motif-in" className="input" style={{ width: 120, minHeight: 40 }} value={motifDraft} placeholder="红砖" onChange={(e) => setMotifDraft(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); addMotif() } }} />
              <button type="button" className="round" aria-label="添加元素" onClick={addMotif}><Plus size={18} /></button>
            </span>
          </div>
          {motifsStale && (
            <div className="banner warn motif-stale" role="status" data-testid="motif-stale" style={{ flexDirection: 'column', alignItems: 'stretch', gap: 8, marginTop: 8 }}>
              <span>这些元素来自上一个主题「{motifsFor.trim()}」，换主题不会自动更新；直接生成会把它们写进「{themeNow}」的提示词。</span>
              <span className="row wrap" style={{ gap: 8 }}>
                <button type="button" className="btn small ghost" onClick={() => { setMotifs([]); setErrors({ ...errors, motifs: '' }) }}>清空元素</button>
                {saigOk && aiAllowed && <button type="button" className="btn small ghost" onClick={() => { setMotifs([]); setErrors({ ...errors, motifs: '' }); askBrief() }} disabled={briefBusy}>
                  <Sparkles size={16} aria-hidden="true" />AI 拆解「{themeNow}」元素</button>}
                <button type="button" className="btn small ghost" onClick={() => { setMotifsFor(themeNow); setErrors({ ...errors, motifs: '' }) }}>仍用这些元素</button>
              </span>
            </div>
          )}
          {errors.motifs && <div className="err" role="alert">{errors.motifs}</div>}
          {aiProvider && form.motifs.length === 0 && themeNow.length >= 2 && (
            <div className="hint" style={{ marginTop: 6 }} data-testid="no-motifs-hint">没有提取元素时，图像模型只看到主题名「{themeNow}」；模型不熟悉这个名字时会画成泛泛的街景。建议先点「AI 拆解元素建议」，或自己写几个能说明主体的元素（例如它是什么、什么样子、在哪里）。</div>
          )}
          {saigOk && aiAllowed && (
            <div style={{ marginTop: 8 }}>
              <button type="button" className="btn small ghost" onClick={askBrief} disabled={briefBusy} title="SAIG 文本模型按 JSON Schema 输出元素建议（约 1 次文本调用）">
                {briefBusy ? <span className="spinner" style={{ width: 16, height: 16, margin: 0, borderWidth: 2 }} /> : <Sparkles size={16} aria-hidden="true" />}AI 拆解元素建议</button>
              {briefErr && <div className="err" role="alert">{briefErr}</div>}
            </div>
          )}
          {brief && (
            <div className="ai-brief" role="region" aria-label="AI 元素建议" data-testid="ai-brief">
              <div className="row between wrap"><b>AI 建议（{brief.model}）</b><button type="button" className="iconbtn" aria-label="关闭 AI 建议" onClick={() => setBrief(null)}><X size={16} /></button></div>
              <div className="tags">
                {brief.suggestion.motifs.map((m) => (
                  <button type="button" key={m} className={`chip ${form.motifs.includes(m) ? '' : 'gray'}`} style={{ border: 0, cursor: 'pointer', minHeight: 32 }} disabled={form.motifs.includes(m) || form.motifs.length >= 8}
                    onClick={() => setMotifs([...form.motifs, m.slice(0, 20)])} aria-label={`采用元素 ${m}`}>{form.motifs.includes(m) ? '✓ ' : '+ '}{m}</button>
                ))}
              </div>
              <ul>
                <li>A 朱砂木刻：{brief.suggestion.styleNotes.A}</li>
                <li>B 蓝晒立面：{brief.suggestion.styleNotes.B}</li>
                <li>C 窗格图案：{brief.suggestion.styleNotes.C}</li>
                {brief.suggestion.cautions.map((c) => <li key={c} className="bad-text">需核对：{c}</li>)}
              </ul>
              <div className="hint">{brief.note}；点元素才会加入（需保存条件后再生成）。请求 {brief.requestId}{brief.repairs ? ` · 修复 ${brief.repairs} 次` : ''}</div>
            </div>
          )}

          <label className="f" htmlFor="req">创作要求</label>
          <textarea id="req" className="input" style={{ minHeight: 92 }} value={form.requirements} maxLength={100} aria-invalid={!!errors.requirements} placeholder="保留街角轮廓与铁艺阳台，突出砖墙的肌理。"
            onChange={(e) => setForm({ ...form, requirements: e.target.value })} />
          <div className="counter">{form.requirements.length} / 100</div>

          <label className="f">风格偏好 <span className="hint">（AI 生成时写进提示词；程序生成时作为色调处理叠加在三种构图上）</span></label>
          <div className="tags" role="group" aria-label="风格偏好">
            {STYLE_OPTIONS.map((s) => (
              <button type="button" key={s} className={`chip ${form.stylePrefs.includes(s) ? '' : 'gray'}`} style={{ border: 0, cursor: 'pointer', minHeight: 36 }} aria-pressed={form.stylePrefs.includes(s)}
                onClick={() => setForm({ ...form, stylePrefs: form.stylePrefs.includes(s) ? form.stylePrefs.filter((x) => x !== s) : [...form.stylePrefs, s] })}>{s}</button>
            ))}
          </div>

          <div style={{ marginTop: 20 }}>
            <label className="switch">
              <input type="checkbox" checked={form.preserveArchitecture} onChange={(e) => setForm({ ...form, preserveArchitecture: e.target.checked })} />
              <span className="track" aria-hidden="true" />保留建筑原貌
            </label>
          </div>
          {form.preserveArchitecture && (
            <>
              <label className="f" htmlFor="arch">原貌约束 <span className="hint">（出稿前须人工对照可靠依据审核）</span></label>
              <input id="arch" className="input" value={form.architectureConstraints} maxLength={200} placeholder="如：不改变立面窗洞数量与转角塔楼比例"
                onChange={(e) => setForm({ ...form, architectureConstraints: e.target.value })} />
            </>
          )}

          <label className="f">自有参考图 <span className="hint">（仅自拍或公有领域，登记来源后才能使用）</span></label>
          {isNew ? <div className="hint">创建项目后可上传参考图。</div> : (
            <div className="tags">
              {refs.map((r) => (
                <button type="button" key={r.id} className={`chip ${refSel.includes(r.id) ? '' : 'gray'}`} style={{ border: 0, cursor: 'pointer', minHeight: 36 }} aria-pressed={refSel.includes(r.id)}
                  onClick={() => setRefSel(refSel.includes(r.id) ? refSel.filter((x) => x !== r.id) : [...refSel, r.id])} title={r.complete ? '来源完整' : `缺少：${r.missing.join('、')}`}>
                  {r.code} {r.title.slice(0, 8)}{!r.complete && ' ⚠'}
                </button>
              ))}
              <button type="button" className="btn small ghost" onClick={() => setUpload(true)}><Upload size={16} />上传参考图</button>
            </div>
          )}

          <label className="f" htmlFor="provider">生成方式</label>
          <select id="provider" className="input select" value={provider} onChange={(e) => { setProvider(e.target.value); setProviderTouched(true) }}>
            <option value="procedural">本地程序化生成（非 AI · 降级/可选 · 免费 · 可复现）</option>
            <option value="saig" disabled={!saigOk || !aiAllowed}>SAIG AI 生成（{STATIC_DEMO ? '线上演示版不可用，请本地运行' : saigOk && !aiAllowed ? '评委演示会话未开放收费 AI' : saigOk ? `${saig?.model} · ${saig?.healthLabel || '已配置'}` : '未配置'}）</option>
            {volcOk && <option value="volc" disabled={!aiAllowed}>火山方舟 AI 生成（{aiAllowed ? `${volcModel} · 已配置` : '评委演示会话未开放收费 AI'}）</option>}
            {stubOk && <option value="test-stub">测试桩（仅测试环境，模拟 AI 标识链路）</option>}
          </select>
          {STATIC_DEMO && <div className="hint" style={{ marginTop: 6 }} data-testid="static-no-ai">线上演示版不调用模型：SAIG AI 生成、提示词查看与修改请本地运行（见 README）。</div>}
          {saigOk && !aiAllowed && <div className="hint" style={{ marginTop: 6 }} data-testid="judge-no-ai">评委演示会话未开放收费 AI（服务端 STREETPRINT_ALLOW_JUDGE_AI=0），默认用本地程序生成，结果标注「程序生成 · 非 AI」。</div>}
          {!saigOk && !STATIC_DEMO && <div className="hint" style={{ marginTop: 6 }}>AI 网关未配置（需 {(saig?.env || ['SAIG_BASE_URL', 'SAIG_API_KEY']).join('、')}），不会伪装成 AI 结果。</div>}
          {volcOk && provider === 'volc' && <div className="hint" style={{ marginTop: 6 }} data-testid="ai-cost-volc">火山方舟 {volcModel}：每套 1 次图像调用，三套约 3 次，按火山方舟计费；不做 SAIG 视觉自检。火山方舟出图失败（限流、无额度等）时自动改用 SAIG，版本记录会注明。结果在印面与来源表标注「AI 生成」；涉及真实建筑仍须人工原貌复核。</div>}
          {saigOk && provider === 'saig' && <div className="hint" style={{ marginTop: 6 }} data-testid="ai-cost">AI 生成：每套 1 次图像调用 + 1 次视觉自检（辅助），三套约 6 次，按网关计费。{volcOk ? `SAIG 限流、无额度或不可用时，自动改用火山方舟 ${volcModel} 出图（另按火山方舟计费，版本记录会注明）。` : ''}结果在印面与来源表标注「AI 生成」；涉及真实建筑仍须人工原貌复核。</div>}
          {saig?.health === 'upstream_error' && <div className="hint bad-text" style={{ marginTop: 6 }}>SAIG 最近一次调用失败：{saig.lastError?.message}</div>}

          {aiProvider && (
            <div className="prompt-editor" data-testid="prompt-editor" role="group" aria-labelledby="prompt-h">
              <label className="f" id="prompt-h">提示词 <span className="hint">（AI 生成用，可直接修改）</span></label>
              <div className="hint">图像模型只按下面的文字作画，主题名本身给它的信息很少：写清要画的建筑和特征，不想要的元素直接删掉。改过的方案按你的文字生成，并记入版本记录。</div>
              {!preview && <div className="hint">{STATIC_DEMO ? '线上演示版不调用后端与模型：查看和修改提示词请本地运行（见 README）' : themeNow.length < 2 ? '先填写主题（至少 2 个字）' : '正在读取提示词…'}</div>}
              {preview && SLOTS.map((sl) => {
                const val = promptEdits[sl] ?? preview.slots[sl].body
                const changed = edited[sl] !== undefined
                return (
                  <div key={sl} className="prompt-slot">
                    <div className="row between wrap">
                      <label htmlFor={`prompt-${sl}`} className="prompt-label">{sl} {preview.slots[sl].name}{changed && <span className="chip" style={{ marginLeft: 8 }}>已自定义</span>}</label>
                      {changed && <button type="button" className="btn small ghost" onClick={() => { const n = { ...promptEdits }; delete n[sl]; setPromptEdits(n); setErrors({ ...errors, [`prompt${sl}`]: '' }) }}>恢复默认</button>}
                    </div>
                    <textarea id={`prompt-${sl}`} className="input" style={{ minHeight: 120 }} value={val} maxLength={preview.maxBody} aria-invalid={!!errors[`prompt${sl}`]}
                      onChange={(e) => setPromptEdits({ ...promptEdits, [sl]: e.target.value })} />
                    <div className="counter">{val.length} / {preview.maxBody}</div>
                    {errors[`prompt${sl}`] && <div className="err" role="alert">{errors[`prompt${sl}`]}</div>}
                  </div>
                )
              })}
              {preview && <div className="hint">服务端固定附加（不可删除）：{preview.slots.A.tail}</div>}
              {Object.keys(edited).length > 0 && <div className="hint">已自定义的提示词不会随主题、元素自动更新；改了主题请同时检查这里。</div>}
            </div>
          )}

          <button className="btn outline block" style={{ marginTop: 22, minHeight: 56, fontSize: 20 }} disabled={busy || running} type="submit">
            {busy || running ? <span className="spinner" style={{ width: 20, height: 20, margin: 0, borderWidth: 2 }} /> : <RefreshCw size={22} />}
            {isNew ? '生成三套图案' : '重新生成'}
          </button>
          {!isNew && revision && <div className="hint" style={{ marginTop: 8 }}>已锁定的方案会保留；其余方案生成新版本，旧版本可在「历史版本」切回。</div>}
        </form>
      </section>

      <section className="card main" aria-labelledby="designs-h">
        <div className="panel-h">
          <h2 id="designs-h">图案方案</h2>
          <span className={`chip ${prov.cls}`} title={!isNew && typeof revision?.params?.providerNote === 'string' ? revision.params.providerNote : undefined}>{prov.text}</span>
          {revision && !isNew && <span className="hint">第 {revision.number} 轮</span>}
          <div className="tools">
            <div className="seg" role="group" aria-label="视图">
              <button aria-pressed={view === 'grid'} onClick={() => setView('grid')} aria-label="网格视图"><LayoutGrid size={18} /></button>
              <button aria-pressed={view === 'list'} onClick={() => setView('list')} aria-label="列表视图"><List size={18} /></button>
            </div>
          </div>
        </div>

        {running && genJob && (
          <div className="banner info" role="status">
            <span className="spinner" style={{ width: 20, height: 20, margin: 0, borderWidth: 2 }} />
            <span className="grow">正在生成（{genJob.status === 'queued' ? '排队中' : '进行中'} · 第 {genJob.attempts}/{genJob.maxAttempts} 次尝试）…
              {genJob.log?.some((l) => l.event === 'retry_scheduled') && ' 上游超时，按退避策略自动重试中。'}
              <div className="progress" style={{ width: 240 }}><i style={{ width: `${Math.round((genJob.progress || 0) * 100)}%` }} /></div>
            </span>
            <button className="btn small ghost" onClick={cancel} disabled={genJob.cancelRequested}>{genJob.cancelRequested ? '正在取消…' : '取消'}</button>
          </div>
        )}
        {jobErr && (
          <div className="banner bad" role="alert">
            <span className="grow">生成失败：{jobErr.text}{jobErr.job?.attempts ? `（已尝试 ${jobErr.job.attempts} 次）` : ''}。已完成的方案不受影响。</span>
            {jobErr.job?.id && <button className="btn small ghost" onClick={retryJob}>重试</button>}
            <button className="btn small ghost" onClick={() => setJobErr(null)}>关闭</button>
          </div>
        )}
        {revision?.isSample && !isNew && (
          <div className="banner warn"><span className="grow">当前展示的是<b>预生成样本</b>（非本次生成）。点「重新生成」或单套「重新生成」后才是本次新结果。</span></div>
        )}

        {designs.length === 0 ? (
          <div className="empty" style={{ flex: 1 }}>
            <div className="serif" style={{ fontSize: 24, color: 'var(--ink-2)' }}>还没有图案</div>
            <div>填写左侧主题与元素后点「生成三套图案」：朱砂木刻 / 蓝晒立面 / 窗格图案三种构图同时生成。</div>
          </div>
        ) : (
          <div className={`designs ${view === 'list' ? 'list' : ''}`}>
            {designs.map((d, i) => <DesignCard key={d.id} index={i} d={d} selected={sel?.id === d.id} list={view === 'list'} onSelect={() => setParam('slot', d.slot)} onFollow={follow} provider={d.activeVersion?.provider === 'volc' && volcOk ? 'volc' : d.activeVersion?.provider === 'saig' && saigOk ? 'saig' : provider} />)}
          </div>
        )}

        <div className="foot" style={{ marginTop: 22 }}>
          <span className="label">{sel ? `已选 ${sel.slot} · ${sel.name}` : '未选择方案'}</span>
          <div className="actions">
            <button className="btn primary" disabled={!sel?.activeVersion || sel.activeVersion.status !== 'ready'} onClick={() => go('apply', { slot: sel!.slot })}>套用到商品<ArrowRight size={20} /></button>
          </div>
        </div>
      </section>
      {project && !isNew && <UploadSourceDialog open={upload} onClose={() => setUpload(false)} projectId={project.id} purpose="reference" onDone={(s) => { setRefSel([...refSel, s.id]) }} />}
    </div>
  )
}

function DesignCard({ d, index, selected, list, onSelect, onFollow, provider }: { d: Design; index: number; selected: boolean; list: boolean; onSelect: () => void; onFollow: (jobId: string) => void; provider: string }) {
  const { reload, genJob } = useApp()
  const [menu, setMenu] = useState(false)
  const [info, setInfo] = useState(false)
  const [versions, setVersions] = useState<Version[] | null>(null)
  const v = d.activeVersion
  const pending = v?.status === 'pending'
  const failed = v?.status === 'failed' || v?.status === 'cancelled'
  const busyAll = !!genJob && (genJob.status === 'queued' || genJob.status === 'running')

  const regen = async () => {
    setMenu(false)
    try { const out = await api.regenerate(d.id, { provider }); await reload({ quiet: true }); onFollow(out.job.id) } catch (e) { toast(errText(e), 'bad') }
  }
  const toggleLock = async () => {
    setMenu(false)
    try { await api.patchDesign(d.id, { locked: !d.locked }); await reload({ quiet: true }); toast(d.locked ? `已解锁 ${d.slot}` : `已锁定 ${d.slot}：重新生成时保留`) } catch (e) { toast(errText(e), 'bad') }
  }
  const openVersions = async () => {
    setMenu(false); setInfo(true); setVersions(null)
    try { setVersions(await api.versions(d.id)) } catch (e) { toast(errText(e), 'bad'); setVersions([]) }
  }
  const switchTo = async (vid: string) => {
    try { await api.patchDesign(d.id, { activeVersionId: vid }); await reload({ quiet: true }); toast('已切换版本；九件套用会随之更新'); setInfo(false) } catch (e) { toast(errText(e), 'bad') }
  }

  return (
    <div className={`dcard ${selected ? 'sel' : ''}`} style={{ ['--i' as string]: index, ...(list ? { display: 'grid', gridTemplateColumns: '180px 1fr', gap: 18, alignItems: 'start' } : {}) } as React.CSSProperties}>
      <button className="art" onClick={onSelect} aria-pressed={selected} aria-label={`选择方案 ${d.slot} ${d.name}`} style={list ? { aspectRatio: '1' } : undefined}>
        {v?.thumb && <img key={v.id} src={v.thumb.url} alt={`${d.slot} ${d.name}：${v.promptSummary}`} />}
        {pending && <div className="overlay"><div><div className="spinner" />{busyAll ? '生成中…' : '等待生成'}</div></div>}
        {failed && <div className="overlay" style={{ color: 'var(--bad)' }}><div>{v?.status === 'cancelled' ? '已取消' : '生成失败'}<br /><span className="hint">{v?.error?.message}</span></div></div>}
        {selected && <span className="check" aria-hidden="true"><Check size={18} /></span>}
        {d.locked && <span className="lock chip" style={{ background: '#fff' }}><Lock size={14} />已锁定</span>}
        {v?.isSample && <span className="chip gray" style={{ position: 'absolute', left: 10, bottom: 10, fontSize: 12 }}>样本 · 非本次生成</span>}
        {v?.aiGenerated && <span className="chip" style={{ position: 'absolute', right: 10, bottom: 10, fontSize: 12 }} data-testid="badge-ai">AI 生成</span>}
        {v && v.status === 'ready' && !v.aiGenerated && !v.isSample && <span className="chip blue" style={{ position: 'absolute', right: 10, bottom: 10, fontSize: 12 }} data-testid="badge-procedural">程序生成 · 非 AI</span>}
      </button>
      <div>
        <div className="meta" style={{ position: 'relative' }}>
          <b><em>{d.slot}</em>{d.name}</b>
          <span className="hint">v{v?.number ?? '–'}</span>
          <button className="iconbtn" style={{ marginLeft: 'auto' }} aria-label={`${d.slot} 更多操作`} aria-haspopup="menu" aria-expanded={menu} onClick={() => setMenu(!menu)}><MoreHorizontal size={22} /></button>
          {menu && (
            <div className="menu" role="menu" onMouseLeave={() => setMenu(false)}>
              <button role="menuitem" onClick={regen} disabled={d.locked || pending}><RefreshCw size={16} />重新生成此方案</button>
              <button role="menuitem" onClick={toggleLock}>{d.locked ? <><Unlock size={16} />解锁</> : <><Lock size={16} />锁定</>}</button>
              <button role="menuitem" onClick={openVersions}><List size={16} />版本与生成记录（{d.versionCount}）</button>
            </div>
          )}
        </div>
        <div className="dots" aria-label="主色">{(v?.palette || []).slice(0, 4).map((c) => <i key={c} style={{ background: c }} title={c} />)}</div>
        {failed && <button className="btn small outline" style={{ marginTop: 10 }} onClick={regen}><RefreshCw size={16} />单套重试</button>}
        {list && v && <div className="hint" style={{ marginTop: 10 }}>{v.promptSummary}<br />seed {v.seed ?? '—'} · {v.modelVersion} · {v.generatedAt ? new Date(v.generatedAt).toLocaleString() : ''}</div>}
      </div>
      <Dialog open={info} title={`${d.slot} · ${d.name} — 版本与生成记录`} onClose={() => setInfo(false)} wide>
        {!versions && <div className="empty"><div className="spinner" />加载中</div>}
        {versions && versions.map((x) => (
          <div key={x.id} className="row" style={{ alignItems: 'flex-start', gap: 16, padding: '12px 0', borderBottom: '1px solid var(--line)', flexWrap: 'wrap' }}>
            {x.thumb ? <img src={x.thumb.url} alt={`版本 ${x.number}`} width={96} height={96} style={{ borderRadius: 8, objectFit: 'cover' }} /> : <div style={{ width: 96, height: 96, background: 'var(--sand-2)', borderRadius: 8 }} />}
            <div style={{ flex: 1, minWidth: 240 }}>
              <b>v{x.number}</b> <span className={`chip ${x.status === 'ready' ? 'ok' : x.status === 'pending' ? 'gray' : 'bad'}`}>{x.status}</span>
              {x.isSample && <span className="chip gray" style={{ marginLeft: 6 }}>样本 · 预生成</span>}
              {x.aiGenerated ? <span className="chip" style={{ marginLeft: 6 }}>AI 生成</span> : <span className="chip blue" style={{ marginLeft: 6 }}>程序生成 · 非 AI</span>}
              <table className="tbl" style={{ marginTop: 8 }}>
                <tbody>
                  <tr><th>模型版本</th><td className="mono">{x.modelVersion || '—'}</td></tr>
                  <tr><th>seed / 请求 ID</th><td className="mono">{x.seed ?? '—'} / {x.requestId || '—'}</td></tr>
                  <tr><th>提示词摘要</th><td>{x.promptSummary || '—'}</td></tr>
                  <tr><th>生成时间</th><td>{x.generatedAt ? new Date(x.generatedAt).toLocaleString() : '—'}</td></tr>
                  <tr><th>输入来源</th><td>{x.sourceCodes.join('、') || '—'}</td></tr>
                  <tr><th>原貌审核</th><td>{x.review ? `${x.review.statusLabel}${x.review.reviewer ? ` · ${x.review.reviewer}` : ''}` : '不涉及'}</td></tr>
                  {x.master && <tr><th>母版 SHA-256</th><td className="mono">{x.master.sha256}</td></tr>}
                  {x.aiMeta && <tr><th>AI 原图</th><td className="mono">{x.aiMeta.rawPx?.join('×')} px · {x.aiMeta.model} · 未放大，{x.aiMeta.layout === 'lattice_repeat' ? '3×3 平移重复' : '居中合成'}为 {x.aiMeta.masterPx} px 母版<br />SHA-256 {x.aiMeta.rawSha256}</td></tr>}
                  {x.aiMeta?.fallback && <tr data-testid="fallback-row"><th>出图服务</th><td>{providerName(x.provider)} · {x.aiMeta.model}：{x.aiMeta.fallback.from === 'volc' ? '火山方舟' : 'SAIG'} {FALLBACK_REASON[x.aiMeta.fallback.reason] || x.aiMeta.fallback.reason}{x.aiMeta.fallback.httpStatus ? `（HTTP ${x.aiMeta.fallback.httpStatus}）` : ''}，自动改用{x.provider === 'volc' ? '；未向火山方舟发送 seed' : ''}</td></tr>}
                  {x.aiMeta && <tr><th>上游请求 ID</th><td className="mono">{x.aiMeta.upstreamRequestId || '—'}（{x.aiMeta.latencyMs} ms）</td></tr>}
                  {x.aiMeta?.visionCheck && <tr><th>视觉自检（辅助）</th><td>{({ clear: '未发现文字/截断', flagged: `提示：${(x.aiMeta.visionCheck.flags || []).join('、')}`, error: `未完成：${x.aiMeta.visionCheck.message || ''}`, off: '未开启' } as Record<string, string>)[x.aiMeta.visionCheck.status] || x.aiMeta.visionCheck.status}{x.aiMeta.visionCheck.note ? ` · ${x.aiMeta.visionCheck.note}` : ''} · 不替代人工复核</td></tr>}
                </tbody>
              </table>
            </div>
            {x.status === 'ready' && (d.activeVersionId === x.id ? <span className="chip ok">当前使用</span> : <button className="btn small outline" onClick={() => switchTo(x.id)} disabled={d.locked}>切换到此版本</button>)}
          </div>
        ))}
      </Dialog>
    </div>
  )
}
