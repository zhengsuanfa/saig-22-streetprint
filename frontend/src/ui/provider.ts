// Human names for the server's generation providers. "volc" only appears on a version: the SAIG path used the
// Volcano Ark fallback because SAIG could not draw (the version's aiMeta.fallback says why).
const NAMES: Record<string, string> = {
  procedural: '本地程序化（非 AI）',
  saig: 'SAIG',
  volc: '火山方舟（SAIG 备用）',
  'test-stub': '测试桩',
}

export function providerName(p: string | null | undefined): string {
  return p ? NAMES[p] || p : '—'
}

export const FALLBACK_REASON: Record<string, string> = {
  rate_limited: '限流', auth: '凭据被拒', forbidden: '无权限或无额度', upstream: '上游故障', timeout: '超时', network: '连不上', not_configured: '未配置',
}
