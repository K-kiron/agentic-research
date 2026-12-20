// Node + Playwright. The standalone document is supplied to a new isolated,
// offline browser context. There is no server, experiment runner or model call.
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_PATH || 'playwright');
const capture=process.env.CAPTURE_GRAPHS;
async function run(){
  const html=fs.readFileSync(path.join(__dirname,'Xunzheng.html'),'utf8');
  const browser=await chromium.launch({headless:true,executablePath:process.env.CHROME_PATH||undefined});
  const errors=[];
  const url='http://127.0.0.1:48219/';
  try{
    const ctx=await browser.newContext({offline:true,serviceWorkers:'block'});
    await ctx.route('**/*',route=>{
      if(route.request().url()===url)return route.fulfill({contentType:'text/html; charset=utf-8',body:html});
      errors.push('Unexpected request '+route.request().url());return route.abort();
    });
    const page=await ctx.newPage();
    page.setDefaultTimeout(5000);
    page.on('pageerror',err=>errors.push(String(err)));
    page.on('console',msg=>{if(msg.type()==='error')errors.push(msg.text())});
    const snap=async name=>{
      if(!capture)return;
      fs.mkdirSync(capture,{recursive:true});
      await page.screenshot({path:path.join(capture,name+'.png')});
    };
    const pick=i=>page.selectOption('.gv-menu',String(i));
    await page.setViewportSize({width:1440,height:900});
    await page.goto(url);
    assert.deepEqual(errors,[]);
    await snap('flow-home');
    await page.click('#page [data-do="graph"]');
    assert.equal(await page.locator('.gv-menu option').count(),108);
    assert.equal(await page.locator('.gv-missing.gv-node').count(),2);
    await snap('flow-18S3');
    await page.click('.gv-node[aria-pressed=true]');
    assert.match(await page.innerText('.gv-texts'),/rank correlation/);
    await page.click('.gv-pop>.gv-btn');
    await page.click('.gv-tools>.gv-btn');
    assert.equal(await page.locator('.gv-node').count(),8);
    await page.click('.gv-tools>.gv-btn');
    await pick(7);
    await snap('flow-02P2');
    await page.click('.gv-node.gv-critical');
    const text=await page.innerText('.gv-texts');
    assert.match(text,/at least four neighbors/);
    assert.match(text,/when most disagree/);
    assert.ok(await page.locator('.gv-part mark').count()>0);
    await page.click('.gv-terms button');
    assert.equal(await page.locator('.gv-part mark').count(),0);
    await page.click('.gv-terms button');
    await snap('flow-02P2-evidence');
    await page.click('.gv-part:last-child button');
    assert.match(await page.innerText('#panel .sel'),/when most disagree/);
    await page.keyboard.press('Escape');
    await page.click('.gv-pop>.gv-btn');
    await page.click('.gv-nav button:nth-child(3)');
    assert.equal(await page.innerText('.gv-nav button:nth-child(2)'),'120%');
    await page.click('.gv-nav button:last-child');
    await page.click('.gv-modes button:nth-child(2)');
    await page.click('.gv-pager button:last-child');
    assert.equal(await page.inputValue('.gv-menu'),'8');
    assert.equal(await page.innerText('.gv-modes [aria-pressed=true]'),'匿名稿');
    await page.click('.gv-pager button:first-child');
    await page.click('.gv-modes button:last-child');
    for(const [i,key] of [[13,'03P2'],[65,'11S3'],[52,'09S2'],[88,'15S2'],[90,'16P1'],[93,'16S1'],[100,'17S2']]){
      await pick(i);await snap('flow-'+key);
    }
    for(const [width,height] of [[1440,900],[1366,768],[390,844]]){
      await page.setViewportSize({width,height});
      await pick(7);
      await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
      if(width<600){await snap('flow-phone');await pick(93);await snap('flow-phone-16S1')}
      const stats=await page.evaluate(()=>{
        const stats={views:0,nodes:0,anchors:0,issues:[],steps:0,types:{},unique:0};
        const unique=new Set();
        if(new Set([...Object.keys(FLOW1),...Object.keys(FLOW2),...Object.keys(FLOW3)]).size!==107)throw Error('card count');
        const $=s=>document.querySelector(s), list=s=>[...document.querySelectorAll(s)];
        const rect=e=>e.getBoundingClientRect();
        const overlap=(a,b)=>a.left<b.right-1&&a.right>b.left+1&&a.top<b.bottom-1&&a.bottom>b.top+1;
        for(const [qi,c] of TRIALS.entries())for(const [ci,a] of c.cards.entries()){
          const key=c.q+a.label;
          const menu=$('.gv-menu');menu.value=String(qi*6+ci);menu.dispatchEvent(new Event('change'));
          for(const [i,mode] of ['original','final','compare'].entries()){
            const error=msg=>{if(stats.issues.length<20)stats.issues.push(key+' '+mode+' '+msg)};
            list('.gv-modes button')[i].click();
            const nodes=list('.gv-node');
            const shapes=nodes.map(rect);
            const over=['.gv-legend','.gv-map','.gv-nav'].map(s=>rect($(s)));
            const canvas=rect($('.gv-canvas'));
            stats.views++;stats.nodes+=nodes.length;
            if(!document.title.includes(a.label)||$('.gv-subject').textContent!==NOTES[qi][ci].title)error('wrong proposal');
            if(nodes.length<4)error('not enough steps');
            if(key!=='18S3'){
              const cols=proposalFlow(c,a,mode);
              if(cols.flat().length!==nodes.length)error('unexpected node count');
              if(cols.some((col,j)=>col.length>1&&cols[j+1]?.length>1))error('ambiguous connection');
              if(mode==='compare'&&cols.some(col=>col.some(it=>it.type==='critical'))!==(a.level==='实质变化'))error('check interpretation');
            }
            if(mode==='compare'){
              stats.steps+=nodes.length;
              unique.add(nodes.map(b=>b.innerText).join('/'));
            }
            for(const row of list('.gv-head,.gv-tools,.gv-nav,.gv-legend')){
              if(row.scrollWidth>row.clientWidth+2||rect(row).right>innerWidth+1)error('toolbar overflow '+row.className);
            }
            for(const [j,node] of nodes.entries()){
              const box=shapes[j], inner=node.querySelector('.gv-inner');
              const label=node.innerText.replaceAll('\n',' ').slice(0,58);
              if(box.top<canvas.top-1||box.bottom>canvas.bottom+1||box.left<canvas.left-1||box.right>canvas.right+1)error('outside canvas '+label);
              if(over.some(b=>overlap(b,box)))error('covered '+label);
              if(shapes.some((b,k)=>k!==j&&overlap(b,box)))error('overlap '+label);
              if(inner.scrollHeight>inner.clientHeight+1||inner.scrollWidth>inner.clientWidth+1)error('overflow '+label);
              const kids=[...inner.children].map(rect);
              if(kids.some((r,k)=>r.left<box.left||r.right>box.right+1||r.top<box.top-1||r.bottom>box.bottom+1||(k&&overlap(r,kids[k-1]))))error('clipping '+label);
              if(key!=='18S3'){
                for(const wire of list('.gv-links>path')){
                  const [x1,y1,x2,y2]=wire.getAttribute('d').match(/-?[\d.]+/g).map(Number);
                  const extent={left:Math.min(x1,x2),top:Math.min(y1,y2),right:Math.max(x1,x2),bottom:Math.max(y1,y2)};
                  const original={left:node.offsetLeft,top:node.offsetTop,right:node.offsetLeft+node.offsetWidth,bottom:node.offsetTop+node.offsetHeight};
                  if(overlap(extent,original))error('wire through '+label);
                }
              }
              if(mode!=='compare')continue;
              if(key==='18S3'){
                if(node.getAttribute('aria-pressed')!=='true')node.click();
                node.click();
                if(list('.gv-part')[0].querySelector('p').textContent!==a.original.insight)error('bad original field');
                stats.anchors++;
                if(['同一候选池','监督训练','半监督训练','比较查询排序'].includes(node.innerText)){
                  if(list('.gv-part')[1].querySelector('p').textContent!==a.final.mechanism)error('bad final field');
                  stats.anchors++;
                }else if(list('.gv-part')[1].querySelector('button'))error('bad omission');
                $('.gv-pop>.gv-btn').click();continue;
              }
              const item=proposalFlow(c,a).flat().find(v=>v.id===node.dataset.step);
              stats.types[item.type]=(stats.types[item.type]||0)+1;
              if(node.getAttribute('aria-pressed')!=='true')node.click();
              node.click();
              for(const [idx,ver] of ['original','final'].entries()){
                const part=list('.gv-part')[idx];
                if(item[ver]){
                  if(part.querySelector('p').textContent!==a[ver][item[ver].field])error('wrong field '+ver+' '+label);
                  stats.anchors++;
                }else if(part.querySelector('button'))error('invented anchor');
              }
              $('.gv-pop>.gv-btn').click();
            }
          }
        }
        stats.unique=unique.size;return stats;
      });
      console.log(width,JSON.stringify(stats));
      assert.equal(stats.views,324);assert.equal(stats.unique,108);
      if(stats.issues.length)errors.push(width+' '+stats.issues.join(' / '));
    }
    await page.click('.gv-head>button:first-child');
    assert.match(await page.title(),/Q18 S3/);
    assert.equal(await page.isVisible('#detail'),true);
    assert.deepEqual(errors,[]);
  }finally{await browser.close()}
}
run().catch(err=>{console.error(err);process.exitCode=1});
