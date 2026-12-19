// SAIG 状态与连通自检。浏览器只调本项目后端（/api/v1/ai/*），密钥只在服务端。
import { Activity, PlugZap, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api, errText, getSession } from '../api/client'
import type { AiPing, AiStatus } from '../api/types'

const STATE_CHIP: Record<string, string> = { available: 'ok', configured: 'warn', upstream_error: 'bad', unconfigured: 'gray', disabled_in_test: 'gray' }

export default function SaigPanel({ compact = false }: { compact?: boolean }) {
  const [st, setSt] = useState<AiStatus | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState<'' | 'status' | 'probe' | 'ping'>('status')
  const [ping, setPing] = useState<AiPing | null>(null)
  const [pingErr, setPingErr] = useState<string | null>(null)
  const [hasSession, setHasSession] = useState(!!getSession())

  const load = useCallback(async (probe = false) => {
    setBusy(probe ? 'probe' : 'status'); setErr(null)
    try { setSt(await api.aiStatus(probe)) } catch (e) { setErr(errText(e)) } finally { setBusy('') }
  }, [])

  useEffect(() => { load(false) }, [load])
  useEffect(() => {
    const on = () => setHasSession(!!getSession())
    window.addEventListener('sp-session', on)
    return () => window.removeEventListener('sp-session', on)
  }, [])

  const doPing = async () => {
    setBusy('ping'); setPingErr(null); setPing(null)
    try { setPing(await api.aiPing()); await load(false) } catch (e) { setPingErr(errText(e)); await load(false) } finally { setBusy('') }
  }

  const usable = st && ['configured', 'available', 'upstream_error'].includes(st.state)
  return (
    <div className="saig" aria-labelledby="saig-h" data-testid="saig-panel">
      <div className="row between wrap" style={{ gap: 8 }}>
        <b id="saig-h"><Activity size={16} aria-hidden="true" /> SAIG 模型网关</b>
        {st ? <span className={`chip ${STATE_CHIP[st.state] || 'gray'}`} data-testid="saig-state">{st.label}</span> : <span className="chip gray">{busy ? '读取中…' : '—'}</span>}
      </div>
      {err && <div className="hint" role="alert">状态读取失败：{err} <button className="btn small ghost" onClick={() => load(false)}>重试</button></div>}
      {st && (
        <dl className="saig-kv">
          <div><dt>文本 / 视觉</dt><dd className="mono">{st.textModel || '—'} / {st.visionModel || '—'}</dd></div>
          <div><dt>图像</dt><dd className="mono">{st.imageModel || '—'} · {st.imageSize}</dd></div>
          {!compact && <div><dt>限额</dt><dd>并发 {st.maxConcurrency} · 每分钟 {st.ratePerMin} 次 · 重试上限 {st.maxRetries} · 超时 {st.timeoutS}s / 图像 {st.imageTimeoutS}s</dd></div>}
          <div><dt>本环境实际调用</dt><dd>{st.calls.total} 次{Object.entries(st.calls.byKind).map(([k, v]) => ` · ${k} ${v.ok}✓${v.error ? ` ${v.error}✗` : ''}`).join('')}</dd></div>
          {st.lastOkAt && <div><dt>最近成功</dt><dd>{new Date(st.lastOkAt).toLocaleString()}</dd></div>}
          {st.lastError && <div><dt>最近故障</dt><dd className="bad-text">{st.lastError.code} · {st.lastError.message}</dd></div>}
          {st.probe && <div><dt>连通校验</dt><dd>{st.probe.ok ? `通过 · 网关列出 ${st.probe.modelCount} 个模型 · 文本模型${st.probe.textModelListed ? '在列' : '不在列'} · 图像模型${st.probe.imageModelListed ? '在列' : '不在列'}` : `失败 · ${st.probe.code} · ${st.probe.message}`}</dd></div>}
        </dl>
      )}
      {st?.state === 'unconfigured' && <div className="hint">未配置（服务端需 {st.env.slice(0, 3).join('、')}）。不会伪装成 AI 结果，可用本地程序生成。</div>}
      <div className="row wrap" style={{ gap: 8, marginTop: 8 }}>
        <button className="btn small ghost" onClick={() => load(true)} disabled={!usable || !!busy} title="调用网关免费的 GET /models，校验凭据与连通">
          <RefreshCw size={16} className={busy === 'probe' ? 'spin' : ''} aria-hidden="true" />校验连通（免费）</button>
        <button className="btn small outline" onClick={doPing} disabled={!usable || !!busy || !hasSession} data-testid="saig-ping"
          title="经本项目后端向 SAIG 发送「只回复 SAIG OK」，约 1 次极小文本调用">
          {busy === 'ping' ? <span className="spinner" style={{ width: 16, height: 16, margin: 0, borderWidth: 2 }} /> : <PlugZap size={16} aria-hidden="true" />}连通自检：只回复 SAIG OK</button>
      </div>
      {!hasSession && usable && <div className="hint">连通自检需要会话：先「一键加载演示」或进入产品。约 1 次极小文本调用（几十 token）。</div>}
      {pingErr && <div className="banner bad" role="alert" style={{ marginTop: 8 }}><div className="grow">自检失败：{pingErr}</div></div>}
      {ping && (
        <div className={`banner ${ping.ok ? 'ok' : 'warn'}`} role="status" style={{ marginTop: 8 }} data-testid="saig-ping-result">
          <div className="grow">
            <div>发送「{ping.prompt}」→ 真实回复 <b className="mono" data-testid="saig-reply">{ping.reply || '（空）'}</b> {ping.ok ? '· 与期望一致' : `· 与期望「${ping.expected}」不一致`}</div>
            <div className="hint mono">模型 {ping.model} · {ping.latencyMs} ms · 尝试 {ping.attempts} 次 · {new Date(ping.at).toLocaleTimeString()}<br />
              本服务 requestId {ping.requestId} · SAIG 调用 {ping.saigRequestId}<br />上游请求 {ping.upstreamRequestId || '—'}</div>
          </div>
        </div>
      )}
    </div>
  )
}
