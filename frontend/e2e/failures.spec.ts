import { apiJson, expect, newProject, test } from './helpers'

// E2E-03: illegal input, network failure + retry, stale token, upstream timeout with automatic backoff retry
// (only allowed in the test environment), cancel, and cross-session isolation.
test.describe('E2E-03 异常与边界', () => {
  test('空主题被拦截，不会创建项目', async ({ page, problems }) => {
    await page.goto('/?tab=create&new=1')
    await page.locator('#theme').fill('   ')
    await page.getByRole('button', { name: '生成三套图案' }).click()
    await expect(page.getByRole('alert')).toHaveText('主题不能为空')
    expect(problems.failed.filter((x) => x.includes('POST /api/v1/projects'))).toEqual([])
  })

  test('服务端校验：超长创作要求在服务端被拒绝（绕过前端）', async ({ page }, info) => {
    info.annotations.push({ type: 'allow-failed-requests', description: '预期 422' })
    await page.goto('/')
    await expect(page.getByRole('navigation', { name: '主导航' })).toBeVisible()
    const r = await apiJson(page, 'POST', '/api/v1/projects', { theme: '江汉关', requirements: '字'.repeat(101) })
    expect(r.status).toBe(422)
    expect(r.json.error.code).toBe('VALIDATION_ERROR')
    expect(r.json.error.requestId).toBeTruthy()
  })

  test('网络中断时显示错误并可重试', async ({ page }, info) => {
    info.annotations.push({ type: 'allow-failed-requests', description: '人为中断请求' })
    await page.route('**/api/v1/me', (r) => r.abort('connectionrefused'))
    await page.goto('/')
    await expect(page.getByRole('heading', { name: '无法连接后端' })).toBeVisible({ timeout: 30_000 })
    await page.unroute('**/api/v1/me')
    await page.getByRole('button', { name: '重试' }).click()
    await expect(page.getByRole('navigation', { name: '主导航' })).toBeVisible({ timeout: 30_000 })
  })

  test('失效令牌自动换新会话，不白屏', async ({ page }, info) => {
    info.annotations.push({ type: 'allow-failed-requests', description: '预期 401' })
    await page.goto('/')
    await page.evaluate(() => localStorage.setItem('sp.session', JSON.stringify({ token: 'sp_invalid_token_for_test', role: 'designer', label: 'x' })))
    await page.reload()
    await expect(page.getByRole('navigation', { name: '主导航' })).toBeVisible()
    const tok = await page.evaluate(() => JSON.parse(localStorage.getItem('sp.session') || '{}').token)
    expect(tok).not.toBe('sp_invalid_token_for_test')
  })

  test('上游超时一次 → 退避自动重试 → 成功；刷新后任务可恢复', async ({ page }) => {
    test.slow()
    const pid = await newProject(page, '江汉关', ['钟楼'])
    const r = await apiJson(page, 'POST', `/api/v1/projects/${pid}/generations`, { provider: 'procedural', simulate: 'upstream_timeout_once' })
    expect(r.status, JSON.stringify(r.json)).toBe(202)
    await page.reload() // the UI must pick the running job up again from the server
    await expect(page.getByText('三套图案已生成')).toBeVisible({ timeout: 90_000 })
    const job = await apiJson(page, 'GET', `/api/v1/jobs/${r.json.job.id}`)
    expect(job.json.status).toBe('succeeded')
    expect(job.json.attempts).toBe(2)
    expect(job.json.log.some((l: { event: string }) => l.event === 'retry_scheduled')).toBe(true)
  })

  test('持续超时 → 失败可见 → 手动重试按钮可用', async ({ page }) => {
    test.slow()
    const pid = await newProject(page, '一元路', ['路灯'])
    const r = await apiJson(page, 'POST', `/api/v1/projects/${pid}/generations`, { provider: 'procedural', simulate: 'upstream_timeout_always' })
    expect(r.status).toBe(202)
    await page.reload()
    await expect(page.getByText(/生成失败/).first()).toBeVisible({ timeout: 120_000 })
    await expect(page.getByRole('button', { name: '重试' }).first()).toBeVisible()
    const job = await apiJson(page, 'GET', `/api/v1/jobs/${r.json.job.id}`)
    expect(job.json.status).toBe('failed')
    expect(job.json.attempts).toBe(job.json.maxAttempts)
  })

  test('取消进行中的生成', async ({ page }) => {
    test.slow()
    const pid = await newProject(page, '洞庭街', ['梧桐'])
    const r = await apiJson(page, 'POST', `/api/v1/projects/${pid}/generations`, { provider: 'procedural', simulate: 'upstream_timeout_always' })
    expect(r.status).toBe(202)
    await page.reload()
    await page.getByRole('button', { name: '取消' }).click({ timeout: 30_000 })
    await expect.poll(async () => (await apiJson(page, 'GET', `/api/v1/jobs/${r.json.job.id}`)).json.status, { timeout: 60_000 }).toBe('cancelled')
  })

  test('会话隔离：别人的项目不可见（404，不泄露存在性）', async ({ page, browser }, info) => {
    info.annotations.push({ type: 'allow-failed-requests', description: '预期 404' })
    const pid = await newProject(page, '胜利街', ['红砖'])
    const other = await browser.newPage()
    await other.goto(`/?project=${pid}&tab=create`)
    await expect(other.getByText(/项目不存在或不属于当前会话/)).toBeVisible({ timeout: 30_000 })
    await other.close()
  })
})
