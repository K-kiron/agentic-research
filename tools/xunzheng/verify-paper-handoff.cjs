// Browser-only fixtures exercise the workspace and desk together without a project or model.
'use strict';
const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require(process.env.PLAYWRIGHT_PATH || 'playwright');

async function run() {
  const browser = await chromium.launch({executablePath:process.env.CHROME_PATH, headless:true});
  try {
    const page = await browser.newPage({offline:true, serviceWorkers:'block', reducedMotion:'reduce'});
    page.setDefaultTimeout(5000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const origin = 'http://127.0.0.1:57891';
    const question = 'How does a paired intervention change the measured loss?';
    const topic = 'How do model interventions behave on paired text samples?';
    const decision = {kind:'review', id:'pick', title:'确认选题', actions:[{id:'select', label:'确认选题'}]};
    const team = {members:[{id:'writer',name:'撰写员',role:'writer',profile:'local'}]};
    const state = {status:'waiting', seq:1, stage:'review', topic, team, lenses:{}, decision,
      budget:{members:[],cap:2000000,spent:0,reserved:0,unknown:0,holdback:0,available:2000000},
      cards:[{id:'RQ1',question}], ballots:[], events:[], history:[],
      discovery:{papers:[],phase:'ready'}, isolated_available:true, experiment_available:true};
    const lab = {kind:'configured',question,phase:'done',iteration:1,attempts:[],
      plan:{metric:'Loss',unit:'nats',threshold:0,direction:'lower'},
      result:{verdict:'inconclusive',baseline:1,candidate:1,effect:0,n:8}};
    const paper = {phase:'ready',version:0,question,message:'材料已核验，等待 PI 启动写作。',drafts:[],
      actions:['start','explore'],writers:team.members,keys:[],decisions:[],research:{enabled:false,rounds:[]},
      remaining_usd:2,calls:0,limit:16,sources:[]};
    // Trigger an ordinary snapshot refresh while keeping the sealed project cursor fixed.
    await page.addInitScript(() => {window.EventSource = class {constructor() {window.events = this;}};});
    await page.route('**/*', route => {
      const request = route.request(), url = new URL(request.url()), name = url.pathname.slice(1) || 'index.html';
      if (url.origin !== origin || request.method() !== 'GET') {
        errors.push(request.method() + ' ' + request.url());
        return route.abort();
      }
      if (name === 'api/snapshot') return route.fulfill({json:state});
      if (name === 'api/paper') return paper.phase === 'error'
        ? route.fulfill({status:409,json:{error:'核验失败'}}) : route.fulfill({json:paper});
      if (!/^(art\/)?[\w-]+\.(css|js|html|png)$/.test(name)) return route.abort();
      const shared = name.startsWith('art/') || ['style.css','scene.js'].includes(name);
      return route.fulfill({path:path.join(__dirname, shared ? '' : 'workspace', name)});
    });
    await page.goto(origin);
    await page.locator('#primary').filter({hasText:'处理 PI 决策'}).click();
    const note = page.locator('#experimentType + small');
    assert.match(await note.innerText(), /通用隔离实验、实证实验或 Hugging Face/);
    for (const kind of ['isolated','configured','hub','sae']) {
      await page.selectOption('#experimentType', kind);
      assert.match(await note.innerText(), kind === 'sae' ? /不进入论文工作台/ : /可进入论文工作台/);
    }
    await page.click('#close');
    Object.assign(state, {seq:2, lab, status:'complete', stage:'complete', decision:null, selected:'RQ1',
      verdict:lab.result.verdict, paper_available:true});
    async function phase(name, status, pending) {
      paper.phase = name;
      paper.version++;
      await page.evaluate(() => window.events.onmessage({lastEventId:3}));
      await page.waitForFunction(text => document.querySelector('#status').textContent === text, status);
      assert.equal(await page.textContent('#inbox span'), pending ? '1' : '');
      assert.equal(await page.locator('.path .past').count(),name === 'approved' ? 5 : 4);
      if (name !== 'approved') assert.match(await page.textContent('.path [aria-current=step]'),/论文/);
    }
    await phase('ready','等待授权',true);
    assert.match(await page.textContent('#focus strong'), /实验已归档 · 证据不足/);
    await page.click('#experiment');
    await page.click('#labDecision');
    await page.locator('#paperDesk [data-action=start]').waitFor();
    await page.click('#closePaper');
    paper.message = '对照原文逐条核证';
    paper.events = [{at:'2026-01-01T00:00:00Z',message:paper.message}];
    await phase('running','写作与评审中',false);
    assert.equal(await page.textContent('#focus span'),paper.message);
    assert.match(await page.textContent('#latest'),/对照原文逐条核证/);
    assert.equal(await page.textContent('#position'),'论文 · 1 条');
    paper.claims = {version:2,stage:'audit'};
    paper.message = '核对修订稿';
    await phase('running','写作与评审中',false);
    await page.locator('#focus span').filter({hasText:paper.message}).waitFor();
    assert.match(await page.textContent('#focus strong'),/V2/);
    delete paper.claims;
    await phase('gaps','待 PI 处理缺口',true);
    await phase('evidence','核证待 PI 处理',true);
    await phase('blocked','写作中断',true);
    await phase('stopped','已结束写作',false);
    paper.drafts.push({version:1,title:question});
    await phase('decision','待 PI 决策',true);
    for (const [width,height] of [[1366,800],[850,600],[686,580],[620,560],[390,844],[320,570],[568,320]]) {
      await page.setViewportSize({width,height});
      const overflow = await page.evaluate(() => ['#overview','#status','#focus','.path','.pair','#primary']
        .filter(selector => {const n = document.querySelector(selector);return n.scrollWidth > n.clientWidth + 1;}));
      assert.deepEqual(overflow,[], 'Horizontal overflow at ' + width + 'px for ' + overflow.join(', '));
      const footer = await page.locator('#transport').boundingBox();
      const primary = await page.locator('#primary').boundingBox();
      assert.ok(footer.y >= primary.y + primary.height, 'Footer covers the next step at ' + width + 'px');
    }
    paper.approved_version = 1;
    paper.actions = [];
    await phase('approved','已批准导出',false);
    await page.reload();
    await page.locator('#status').filter({hasText:'已批准导出'}).waitFor();
    await page.click('#focus');
    await page.locator('a[download="manuscript.zip"]').waitFor();
    await page.click('#closePaper');
    await phase('error','需检查',true);
    assert.equal(await page.textContent('#focus span'),'核验失败');
    await phase('approved','已批准导出',false);
    assert.deepEqual(errors,[]);
    console.log('Offline manuscript handoff passed at seven viewport sizes.');
  } finally {
    await browser.close();
  }
}

run().catch(error => {console.error(error); process.exitCode = 1;});
