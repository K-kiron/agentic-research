// Completes one fresh offline workspace (classic or --team) via the PI interface.
// node tools/xunzheng/verify-workspace.cjs <loopback-workspace-url> [RQ1|RQ2|RQ3]
'use strict';
const assert = require('node:assert/strict');

async function run(url, choice) {
  if (!/^http:\/\/127\.0\.0\.1:\d+\/[\w-]{32}\/$/.test(url) || !/^RQ[123]$/.test(choice))
    throw Error('Expected the printed loopback workspace URL and optionally RQ1, RQ2 or RQ3');
  const { chromium } = require(process.env.PLAYWRIGHT_PATH || 'playwright');
  const browser = await chromium.launch({executablePath: process.env.CHROME_PATH, headless: true});
  const errors = [], commands = [];
  try {
    const ctx = await browser.newContext({serviceWorkers:'block', viewport:{width:1440,height:900}});
    ctx.setDefaultTimeout(30000);
    async function snapshot() {
      const reply = await ctx.request.get(url + 'api/snapshot', {maxRedirects:0});
      assert.equal(reply.status(), 200);
      const state = await reply.json();
      assert.equal(state.demo, true, 'Only offline demo projects may be driven by this check');
      return state;
    }
    const start = await snapshot();
    assert.ok(!start.paused && !start.history.length && ['running','waiting'].includes(start.status),
      'Start a fresh demo with sufficient simulated budget');
    const setup = start.team ? ['save_team','launch'] : [];
    const expected = [...setup,'supplement','select','execute'];
    await ctx.route('**/*', route => {
      const request = route.request();
      if (!request.url().startsWith(url)) return route.abort();
      if (request.method() === 'POST') {
        const action = request.postDataJSON().action;
        if (request.url() !== url+'api/commands' || action !== expected[commands.length])
          return route.abort();
        commands.push(action);
      }
      return route.continue();
    });
    const open = async () => {
      const page = await ctx.newPage();
      page.on('pageerror', error => errors.push(error.message));
      await page.goto(url, {waitUntil:'domcontentloaded'});
      await page.locator('#mode').filter({hasText:'离线演示'}).waitFor();
      return page;
    };
    const actor = await open();
    const panel = actor.locator('#panel');
    const waiting = page => page.locator('#focus small').filter({hasText:'3 份评审'}).waitFor();
    const cursor = async page => Number(await page.getAttribute('#station canvas','data-seq'));
    const submit = async (state, action) => {
      const name = state.decision.actions.find(a => a.id === action).label;
      const [reply] = await Promise.all([
        actor.waitForResponse(r => r.url() === url+'api/commands' && r.request().method() === 'POST'),
        panel.getByRole('button',{name,exact:true}).click()
      ]);
      assert.equal(reply.status(), 200);
      assert.equal((await reply.json()).ok, true);
      await panel.waitFor({state:'hidden'});
    };

    if (start.team) {
      assert.equal(start.decision.kind, 'team');
      await actor.click('#team');
      await panel.locator('.teamMember[data-id="author-a"]').click();
      await actor.selectOption('#memberProfile','sim-verify');
      await actor.fill('#memberStrategy','逐条核对最接近的先例，说明为什么仍值得探索。');
      await actor.fill('#memberLimit','0.8');
      await actor.fill('#groupLimit','2');
      const [file] = await Promise.all([actor.waitForEvent('download'), actor.click('#exportTeam')]);
      const exported = JSON.parse(await require('node:fs/promises').readFile(await file.path(),'utf8'));
      await submit(start,'save_team');
      const saved = await snapshot();
      assert.deepEqual(exported,saved.team);
      assert.equal(saved.budget.requests,0);
      assert.equal(saved.team_version,2);
      assert.equal(saved.team.limits.author,2000000);
      const author = saved.team.members.find(m => m.id === 'author-a');
      assert.equal(author.profile,'sim-verify');
      assert.equal(author.limit,800000);
      await actor.reload({waitUntil:'domcontentloaded'});
      await actor.click('#primary');
      assert.equal(await actor.inputValue('#memberStrategy'),author.strategy);
      await submit(saved,'launch');
    }
    await waiting(actor);
    const review = await snapshot();
    assert.equal(review.decision.kind, 'review');
    assert.equal(review.ballots.length, 3);
    assert.equal(review.cards.length, 3);
    await actor.click('#inbox');
    if (start.team) {
      assert.equal(review.candidates.length,4);
      assert.ok(review.candidates.some(c => c.duplicate));
      assert.equal(new Set(review.ballots.map(b => b.member_id)).size,3);
      assert.equal(await panel.locator('.peerScores tbody tr').count(),3);
      assert.ok((await panel.locator('#reviewConflicts').innerText()).includes('少数'));
      await panel.locator('#candidatePool summary').first().click();
      assert.ok((await panel.locator('#candidatePool').innerText()).includes('合并'));
      await panel.locator('#candidatePool summary').first().click();
    }
    await panel.locator('summary').filter({hasText:'3 份评审'}).click();
    for (const ballot of review.ballots) assert.ok((await panel.innerText()).includes(ballot.objection));

    // Observe a real event on a second tab whose display is paused. Research must keep moving.
    const observer = await open();
    await waiting(observer);
    await observer.click('#display');
    const frozen = await cursor(observer);
    assert.equal(frozen, review.seq);
    const reason = '请区分达标和研究价值。';
    await panel.locator('textarea').fill(reason);
    await submit(review, 'supplement');
    await actor.locator('#focus small').filter({hasText:'已补证'}).waitFor();
    const supplemented = await snapshot();
    assert.equal(supplemented.decision.kind, 'review');
    assert.notEqual(supplemented.decision.id, review.decision.id);
    assert.deepEqual(supplemented.ballots, review.ballots);
    assert.equal(supplemented.history.at(-1).reason, reason);
    assert.ok(supplemented.budget.spent > review.budget.spent);
    await observer.locator('#signal').filter({hasText:'+' + (supplemented.seq - frozen)}).waitFor();
    assert.equal(await cursor(observer), frozen);
    assert.ok(await observer.isDisabled('#pause'));
    await observer.click('#display');
    assert.equal(await cursor(observer), supplemented.seq);
    await observer.reload({waitUntil:'domcontentloaded'});
    await observer.locator('#focus small').filter({hasText:'已补证'}).waitFor();
    assert.equal(await cursor(observer), supplemented.seq);

    await actor.reload({waitUntil:'domcontentloaded'});
    await actor.locator('#focus small').filter({hasText:'已补证'}).waitFor();
    assert.equal((await snapshot()).decision.id, supplemented.decision.id);
    await actor.click('#primary');
    assert.ok((await panel.textContent()).includes(supplemented.supplement));
    await panel.locator('.rq button').filter({hasText:choice}).click();
    await submit(supplemented, 'select');
    await actor.locator('#focus small').filter({hasText:'查看依据与可选操作'}).waitFor();
    const plan = await snapshot();
    await observer.reload({waitUntil:'domcontentloaded'});
    await observer.locator('#focus small').filter({hasText:'查看依据与可选操作'}).waitFor();
    assert.equal(await cursor(observer), plan.seq);
    await observer.close();
    await actor.evaluate(() => {
      const canvas = document.querySelector('#station canvas');
      window.observed = [];
      new MutationObserver(() => window.observed.push([Number(canvas.dataset.seq), Date.now()]))
        .observe(canvas, {attributes:true, attributeFilter:['data-seq']});
    });
    assert.equal(plan.decision.kind, 'execution');
    assert.equal(plan.selected, choice);
    assert.ok(plan.plan && !plan.approval && !plan.cycles);
    await actor.click('#inbox');
    assert.ok((await panel.textContent()).includes(plan.plan));

    // Cancelling confirmation must leave the exact same plan pending.
    const confirm = accept => actor.once('dialog', dialog => {
      if (dialog.type() === 'confirm' && dialog.message().includes('执行本地程序') && accept)
        return dialog.accept();
      return dialog.dismiss();
    });
    const execute = plan.decision.actions.find(a => a.id === 'execute').label;
    confirm(false);
    await panel.getByRole('button',{name:execute,exact:true}).click();
    assert.equal((await snapshot()).decision.id, plan.decision.id);
    assert.deepEqual(commands, expected.slice(0,-1));
    confirm(true);
    await submit(plan, 'execute');
    await actor.locator('#status').filter({hasText:/已完成|需检查|已停止/}).waitFor({timeout:180000});
    const done = await snapshot();
    assert.equal(done.status, 'complete');
    assert.equal(done.approval, plan.decision.design_digest);
    assert.deepEqual(done.history.map(r => r.action), commands);
    assert.equal(done.selected, choice);
    assert.ok(done.cycles > 0 && done.events.some(event => event.kind === 'evidence.sealed'));
    assert.equal(done.budget.reserved + done.budget.unknown, 0);
    assert.ok(done.budget.spent > plan.budget.spent && done.budget.spent <= done.budget.cap);
    assert.equal(done.budget.receipts.reduce((n,r) => n + r.amount, 0), done.budget.spent);
    assert.equal(done.budget.breakdown.reduce((n,r) => n + r.spent, 0), done.budget.spent);
    if (start.team) {
      assert.equal(done.budget.members.length,done.team.members.length);
      assert.equal(done.budget.members.reduce((n,r) => n + r.spent,0),done.budget.spent);
      assert.ok(done.budget.receipts.every(r => r.version === 2 && r.member_id));
    }
    assert.equal(new Set(done.events.map(e => e.seq)).size, done.seq);
    const observed = await actor.evaluate(() => window.observed);
    const delays = done.events.filter(e => e.seq > plan.seq)
      .map(e => observed.find(([seq]) => seq >= e.seq)[1] - Date.parse(e.at)).sort((a,b) => a-b);
    const p95ms = delays[Math.ceil(delays.length * .95) - 1];
    await actor.click('#budget');
    await panel.locator('#receipts summary').click();
    assert.equal(await panel.locator('#receipts [data-status="settled"]').count(), done.budget.requests);
    await actor.click('#close');
    await actor.click('#primary');
    assert.ok(done.answer && (await panel.textContent()).includes(done.answer));
    const question = review.cards.find(c => c.id === choice).question;
    for (const [label, path] of [['研究报告',done.report],['论文草稿',done.draft]]) {
      const link = panel.getByRole('link',{name:label});
      assert.equal(await link.getAttribute('href'), path);
      const [page] = await Promise.all([ctx.waitForEvent('page'), link.click()]);
      await page.waitForLoadState('domcontentloaded');
      assert.equal(page.url(), url + path);
      assert.ok((await page.textContent('body')).includes(question));
      if (path === done.report) {
        const evidence = page.locator('a[href="evidence.json"]').first();
        await Promise.all([page.waitForURL(url + 'reports/evidence.json'), evidence.click()]);
        const registry = JSON.parse(await page.innerText('body'));
        assert.ok(registry.experiments.length > 0);
        assert.ok(registry.experiments.every(e => e.final_correct && e.observations.length >= 2));
      } else {
        assert.match(await page.innerText('body'), /## Final measurements[\s\S]+Baseline score/);
      }
      await page.close();
    }
    assert.deepEqual(errors, []);
    console.log('PASS', {choice, commands, events:done.seq, verdict:done.verdict,
      simulatedMicroUSD:done.budget.spent, experimentEvents:delays.length, p95ms});
  } finally {
    await browser.close();
  }
}

run(process.argv[2], process.argv[3] || 'RQ2').catch(error => {
  // Playwright diagnostics can include the private session URL.
  console.error(error.message.replaceAll(process.argv[2] || '<missing>', '<workspace>/'));
  process.exitCode = 1;
});
