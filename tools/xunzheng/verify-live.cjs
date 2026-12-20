// Offline UI checks with deterministic tick dispatch. --journal additionally
// launches a temporary loopback process and reads its actual JSONL writes.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {spawn}=require('node:child_process');
const {chromium}=require(process.env.PLAYWRIGHT_PATH||'playwright');
global.window=global;
for(const f of ['data','live-events','live-model'])require('./'+f+'.js');
const archive=LIVE_EVENTS;
function modelCheck(){
  const m=new ResearchStream(archive,TRIALS);
  const log=TRIALS.flatMap(t=>t.ledger.map(r=>({...r,q:t.q}))).sort((a,b)=>a.seq-b.seq);
  let settled=0;
  assert.throws(()=>m.append(archive[1]));
  for(const e of archive){
    const n=m.counts.votes;
    assert.ok(m.append(e));
    assert.equal(m.append({...e}),false);
    if(e.status==='ok'){
      const r=log[settled++];
      for(const k of ['q','model','tag','inputTokens','outputTokens'])assert.equal(e[k],r[k]);
    }
    if(e.status==='failed')assert.equal(m.counts.votes,n);
    if(e.kind==='vote')assert.ok(m.tasks[e.q-1].votes[e.card].has(e.round));
  }
  assert.equal(m.pending.size,0);assert.equal(settled,925);
  assert.equal(m.rows.length,1916);assert.equal(m.done,true);
  assert.deepEqual(m.counts,{ok:925,failed:2,tokens:1546247,original:108,anonymous:108,votes:324,reviews:72,selected:18,pilot:12,holdout:12});
  assert.deepEqual(m.roles.map(r=>r.work),m.target);
  const p=new ResearchStream(archive,TRIALS);
  const response={run:'a',cursor:3,total:archive.length,done:false};
  assert.throws(()=>p.receive({...response,events:[archive[0],archive[2]]},0));
  assert.equal(p.cursor,0);
  p.receive({...response,events:[archive[0],archive[0],archive[1],archive[2]]},0);
  assert.throws(()=>p.receive({...response,events:[]},3,'another'));
  assert.equal(p.cursor,3);
  assert.throws(()=>p.append({...archive[3],role:9}));
  console.log('Validated ledger, duplicate delivery, gaps, retries, totals',m.counts);
}
const capture=process.env.CAPTURE_GRAPHS;
async function snap(page,name){
  if(!capture)return;
  fs.mkdirSync(capture,{recursive:true});
  await page.screenshot({path:path.join(capture,'live-'+name+'.png'),fullPage:true});
}
const live=(p,x)=>p.locator('[data-do="lv:'+x+'"]').first();
async function offline(browser,errors){
  const ctx=await browser.newContext({offline:true,serviceWorkers:'block',viewport:{width:1440,height:900}});
  const page=await ctx.newPage();
  page.setDefaultTimeout(6000);
  const url='http://127.0.0.1:48219/';
  await ctx.route('**/*',r=>r.request().url()===url?r.fulfill({contentType:'text/html; charset=utf-8',body:fs.readFileSync(path.join(__dirname,'Xunzheng.html'))}):(errors.push('external'),r.abort()));
  page.on('pageerror',e=>errors.push(e.message));
  page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
  await page.addInitScript(()=>{
    // Control only simulator ticks. Playwright, animations and dialog events keep their clocks.
    const set=window.setTimeout.bind(window),clear=window.clearTimeout.bind(window);
    let next=0;
    const jobs=new Map();
    window.setTimeout=(f,ms,...args)=>{
      if([0,120,350].includes(ms)&&String(f).includes('tick(token)')){
        jobs.set(--next,f);return next;
      }
      return set(f,ms,...args);
    };
    window.clearTimeout=id=>jobs.delete(id)||clear(id);
    window.flushWrite=()=>{
      if(jobs.size!==1)throw Error('timer count '+jobs.size);
      const [id,f]=jobs.entries().next().value;jobs.delete(id);f();
    };
  });
  await page.goto(url);
  await snap(page,'replay');
  const orig=await page.title();
  await page.click('[data-do="live"]');
  assert.deepEqual(errors,[]);
  await live(page,'tasks').click();
  await live(page,'pick:18').first().click();
  await page.waitForFunction(()=>!document.querySelector('#panel').open);
  const advance=async end=>page.evaluate(target=>{
    const $=s=>document.querySelector(s);
    const root=$('#page'),canvas=$('canvas');
    const stats=window.stats??={n:0,busy:[0,0,0,0],work:[0,0,0,0],latest:null,votes:0,failures:0,spark:0};
    while(stats.n<target){
      window.flushWrite();
      const row=LIVE_EVENTS[stats.n++];
      stats.busy[row.role]+=row.status==='reserved'?1:row.status==='derived'?0:-1;
      if(row.kind!=='call')stats.work[row.role]++;
      if(row.status==='failed')stats.failures++;
      if(row.q===18){
        if(row.kind==='spark'&&++stats.spark===TRIALS[17].spark.length)stats.latest='original';
        if(['draft','pre','post','final'].includes(row.kind))stats.latest=row.kind;
        if(row.kind==='vote'&&row.card===5)stats.votes++;
      }
      const busy=stats.busy.flatMap((n,i)=>n?[i]:[]).join(',');
      function ok(value,label){if(!value)throw Error(label+' at '+stats.n)}
      ok(+root.dataset.seq===stats.n&&+canvas.dataset.seq===stats.n,'synchronization');
      ok(canvas===$('canvas')&&+canvas.dataset.focus===row.role&&canvas.dataset.busy===busy,'pixel scene');
      ok(root.dataset.q==='18'&&root.dataset.card==='5','pin');
      ok(root.dataset.version===(stats.latest||'pending'),'idea version');
      ok($('[data-do="lv:graph"]').disabled===(stats.latest!=='final'),'diagram gate');
      ok(+$('.lvCard[aria-pressed=true]').dataset.votes===stats.votes,'card votes');
      document.querySelectorAll('.party').forEach((b,i)=>{
        ok(+b.dataset.work===stats.work[i]&&+b.dataset.busy===stats.busy[i],'agent progress');
        ok(b.classList.contains('working')===(i===row.role),'agent highlighting');
      });
    }
    return stats;
  },end);
  await live(page,'trace').click();
  await advance(215);
  await live(page,'idea').first().click();
  assert.equal(await page.locator('#lvHistory button').count(),0);
  assert.ok((await page.innerText('#panel')).includes('选择思路并拟定草案'));
  await page.keyboard.press('Escape');await page.waitForTimeout(70);
  await advance(484);
  assert.equal(await page.locator('.traceStep.active').innerText(),'初稿');
  assert.ok((await page.locator('.traceText').textContent()).includes(TRIALS[17].cards[5].draft.mechanism));
  await live(page,'idea').first().click();
  assert.equal(await page.locator('#lvHistory button').count(),2);
  await snap(page,'draft');
  await page.keyboard.press('Escape');await page.waitForTimeout(70);
  await advance(536);await snap(page,'failure');
  assert.equal(await page.locator('.traceStep.active').innerText(),'压缩');
  await advance(537);
  assert.equal(await page.locator('.traceStep.active').innerText(),'审核');
  await advance(538);
  assert.equal(await page.locator('.traceStep.active').innerText(),'投票稿');
  assert.ok((await page.locator('.traceText').textContent()).includes(TRIALS[17].cards[5].final.mechanism));
  await snap(page,'evolution');await live(page,'activity').click();
  await live(page,'graph').click();
  assert.equal(await page.locator('.gv-menu').count(),0);
  await page.click('.gv-foot>.gv-btn');assert.match(await page.innerText('#panel .sel'),/rank correlation/);
  await page.keyboard.press('Escape');await page.waitForTimeout(70);
  await page.click('.gv-head>button:first-child');
  await advance(600);
  await snap(page,'progress');
  await live(page,'score').first().click();
  assert.match(await page.innerText('#panel'),/等待全轮冻结/);
  assert.equal(await page.locator('#panel table').count(),0);
  await page.keyboard.press('Escape');await page.waitForTimeout(70);
  await page.click('#station button:nth-of-type(3)');
  assert.match(await page.innerText('#panelName'),/评审员/);
  await page.keyboard.press('Escape');await page.waitForTimeout(70);
  await live(page,'toggle').click();
  const picture=()=>page.evaluate(()=>document.querySelector('canvas').toDataURL());
  const paused=await picture();await page.waitForTimeout(280);
  assert.equal(await picture(),paused);
  await page.setViewportSize({width:390,height:844});await snap(page,'phone');
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),390);
  await page.setViewportSize({width:1366,height:768});
  await live(page,'toggle').click();await advance(650);
  await snap(page,'laptop');
  await advance(1890);
  await live(page,'score').first().click();
  assert.equal(await page.locator('#panel table').count(),0);
  await page.keyboard.press('Escape');await page.waitForTimeout(70);
  await advance(1891);
  await live(page,'score').first().click();
  assert.ok(await page.locator('#panel table').count()>=2);
  await page.keyboard.press('Escape');await page.waitForTimeout(70);
  const stats=await advance(1916);console.log('DOM & canvas checked',stats);
  await snap(page,'done');
  await live(page,'exit').click();
  assert.equal(await page.title(),orig);
  await page.click('[data-do="live"]');
  assert.equal(await page.getAttribute('#page','data-seq'),'1916');
  await live(page,'reset').click();
  assert.equal(await page.getAttribute('#page','data-seq'),'0');
  await live(page,'advance').click();
  assert.equal(await page.getAttribute('#page','data-seq'),'61');
  await page.reload();await page.click('[data-do="live"]');
  assert.equal(await page.getAttribute('#page','data-seq'),'61');
  await live(page,'info').click();await live(page,'replay').click();
  assert.match(await page.title(),/Q18 S3/);
  assert.ok(await page.isVisible('#seek'));
  await ctx.close();
}
async function fileMonitor(browser,errors){
  const proc=spawn(process.env.PYTHON||'python',['-B','live_server.py','--interval','0.009'],{cwd:__dirname,windowsHide:true});
  let journal;
  try{
    const address=await new Promise((resolve,reject)=>{
      let out='';
      proc.stdout.on('data',bytes=>{
        out+=bytes.toString();
        const m=out.match(/URL (http:\/\/127\.0\.0\.1:\d+\/[^\s]+\/)\s+Journal ([^\r\n]+)[\r\n]/);
        if(m){journal=m[2];resolve(m[1])}
      });
      proc.stderr.on('data',b=>process.stderr.write(b));proc.on('error',reject);proc.once('exit',()=>reject(Error('writer stopped')));
    });
    const ctx=await browser.newContext({serviceWorkers:'block',viewport:{width:1440,height:900}});
    const page=await ctx.newPage();
    page.on('pageerror',e=>errors.push(e.message));
    page.setDefaultTimeout(8000);
    let disconnected=false;
    await ctx.route('**/*',route=>{
      const url=route.request().url();
      if(url===address)return route.continue();
      if(!url.startsWith(address+'events?after=')){errors.push('unexpected request');return route.abort()}
      return disconnected?route.abort():route.continue();
    });
    const cursor=async()=>+(await page.getAttribute('#page','data-seq'));
    await page.goto(address);
    await page.waitForFunction(()=>Number(document.querySelector('canvas')?.dataset.seq)>=480);
    await live(page,'toggle').click();
    const atPause=await cursor();
    const size=fs.statSync(journal).size;await page.waitForTimeout(500);
    assert.equal(await cursor(),atPause);assert.ok(fs.statSync(journal).size>size);
    await live(page,'sync').click();
    await page.waitForFunction(n=>Number(document.querySelector('canvas').dataset.seq)>n,atPause);
    disconnected=true;
    await page.waitForSelector('.streamBadge[data-status="error"]');
    const atLoss=await cursor();
    await page.waitForTimeout(300);assert.equal(await cursor(),atLoss);
    disconnected=false;
    await page.waitForFunction(n=>Number(document.querySelector('canvas').dataset.seq)>n,atLoss);
    await live(page,'toggle').click();
    await snap(page,'journal');
    const now=await cursor();
    const lines=fs.readFileSync(journal,'utf8').trim().split('\n').slice(1,now+1).map(line=>JSON.parse(line));
    assert.deepEqual(lines,archive.slice(0,now));
    const m=new ResearchStream(archive,TRIALS);
    m.ingest(lines);
    assert.equal(await page.getAttribute('canvas','data-seq'),String(now));
    assert.equal(await page.getAttribute('canvas','data-busy'),m.busy.join(','));
    assert.deepEqual(await page.locator('.party').evaluateAll(ns=>ns.map(n=>+n.dataset.work)),m.roles.map(r=>r.work));
    await live(page,'exit').click();assert.ok(await page.isVisible('#seek'));
    await page.click('[data-do="live"]');
    await page.waitForFunction(n=>Number(document.querySelector('canvas').dataset.seq)>n,now);
    const reentered=await cursor();
    await page.waitForFunction(()=>document.querySelector('canvas').dataset.seq==='1916',null,{timeout:70000});
    assert.deepEqual(fs.readFileSync(journal,'utf8').trim().split('\n').slice(1).map(line=>JSON.parse(line)),archive);
    assert.equal(await page.getAttribute('canvas','data-busy'),'');
    assert.equal(await page.innerText('[data-do="lv:toggle"]'),'已完成');
    console.log('JSONL reads verified', {atPause,atLoss,recovered:now,reentered,completed:await cursor()});
    await ctx.close();
  }finally{
    if(proc.exitCode===null){const closed=new Promise(resolve=>proc.once('exit',resolve));proc.kill();await closed}
    if(journal&&path.dirname(path.resolve(journal))===path.resolve(require('node:os').tmpdir())&&/^xunzheng-[a-z0-9_]+\.jsonl$/.test(path.basename(journal)))fs.unlinkSync(journal);
  }
}
async function main(){
  modelCheck();
  const errors=[];
  const browser=await chromium.launch({executablePath:process.env.CHROME_PATH||undefined,headless:true});
  try{
    if(process.argv.includes('--journal'))await fileMonitor(browser,errors);
    else await offline(browser,errors);
  }finally{await browser.close()}
  assert.deepEqual(errors,[]);console.log('PASS');
}
main().catch(e=>{console.error(e);process.exitCode=1});
