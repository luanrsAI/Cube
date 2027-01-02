const assert = require('node:assert/strict')
const {chromium} = require('playwright-core')

async function test() {
  const browser = await chromium.launch({timeout: 8000})
  try {
    const page = await browser.newPage()
    page.setDefaultTimeout(4000)
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    const button = key => page.locator(`[data-act="${key}"]`)
    const input = name => page.locator(`[name="${name}"]`)
    const submit = page.locator('form .primary')
    const post = path => page.waitForResponse(r =>
      r.request().method() === 'POST' && r.url().endsWith('/api/' + path))
    await page.goto(process.argv[2])
    await page.locator('.bot').waitFor()
    assert.match(await page.locator('.bot').innerText(), /39%/)
    const reset = post('calibrate')
    await button('ready-scout').click()
    assert.deepEqual((await reset).request().postDataJSON(), {core:'scout', reset_now:true})
    await page.getByText('已重置 · 待激活', {exact:true}).waitFor({timeout:1800})
    assert.match(await page.locator('.bot').innerText(), /39%/)
    await button('new').click()
    await input('workspace').fill('project')
    await input('role').selectOption('grok-bot')
    assert.equal(await input('workspace').isDisabled(), true)
    assert.equal(await input('tier').inputValue(), 't1')
    await input('tier').selectOption('t2')
    const brief = '界'.repeat(2048)
    await input('brief').fill(brief + 'x')
    assert.equal(await page.locator('#bytes').innerText(), '6145 / 6144 B')
    assert.equal(await submit.isDisabled(), true)
    await input('brief').fill(brief)
    assert.equal(await page.locator('#bytes').innerText(), '6144 / 6144 B')
    const dispatch = post('tasks')
    await submit.click()
    const response = await dispatch
    assert.deepEqual(response.request().postDataJSON(), {role:'grok-bot', brief, tier:'t2', run:false})
    const task = await response.json()
    await button('detail-' + task.id).waitFor()
    const reply = await page.request.post(`${process.argv[2]}/api/tasks/${task.id}/action`,
      {data:{action:'draft'}})
    assert.equal(reply.status(), 200)
    await page.reload()
    await button('status-active').click()
    assert.equal(await page.locator('.task .badge').innerText(), '待确认')
    await button('lang').click()
    await page.locator('html[lang=en] .task .badge').waitFor()
    assert.equal(await page.locator('.task .badge').innerText(), 'Awaiting confirmation')
    for (const width of [1440, 1024, 760, 390]) {
      await page.setViewportSize({width, height:720})
      const overflow = await page.evaluate(() =>
        [...document.querySelectorAll('.card,.card *')].filter(el =>
          el.clientWidth && (el.scrollWidth > el.clientWidth+1 || el.scrollHeight > el.clientHeight+1)
        ).map(el => el.outerHTML.slice(0,80)))
      assert.deepEqual(overflow, [], `Width ${width}: ${overflow}`)
    }
    await page.setViewportSize({width:1280, height:800})
    // Capture opt-in payloads without starting a worker.
    await page.route('**/api/tasks', route => route.fulfill({json:{}}))
    for (const [role, workspace] of [['executor','project'],['executor','   '],['scout','']]) {
      await button('new').click()
      await input('role').selectOption('grok-bot')
      await input('role').selectOption(role)
      assert.equal(await input('tier').isDisabled(), true)
      if (workspace) await input('workspace').fill(workspace)
      await input('brief').fill('inspect')
      await input('run').check()
      const run = post('tasks')
      const refresh = page.waitForResponse(r => r.url().includes('/api/state?'))
      await submit.click()
      const expected = {role, brief:'inspect', run:true}
      if (workspace.trim()) expected.workspace = workspace
      assert.deepEqual((await run).request().postDataJSON(), expected)
      await (await refresh).finished()
      await page.locator('dialog').waitFor({state:'hidden'})
    }
    assert.deepEqual(errors, [])
  } finally {
    await browser.close()
  }
}
test().catch(error => { console.error(error); process.exitCode = 1 })
