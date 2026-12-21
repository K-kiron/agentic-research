const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_PATH||'playwright');
(async()=>{
const browser=await chromium.launch({headless:true,executablePath:process.env.CHROME_PATH||undefined});
try{
 const html=fs.readFileSync('Xunzheng.html');
 const errors=[];
 for(const mode of ['inline','journal']){
 const file=mode==='journal';
 const ctx=await browser.newContext({isMobile:true,hasTouch:true,offline:true,serviceWorkers:'block'});
 const page=await ctx.newPage();page.on('pageerror',e=>errors.push(e.message));
 await ctx.route('**/*',route=>{
  const u=route.request().url();
  if(u==='http://127.0.0.1:48763/phone/')return route.fulfill({contentType:'text/html; charset=utf-8',body:file?html.toString().replace("connect-src 'none'","connect-src 'self'"):html});
  if(file&&u.includes('events?after='))return route.fulfill({json:{run:'mobile',total:1916,cursor:600,events:u.endsWith('=0')?events.slice(0,600):[],done:false}});
  errors.push('extra request');return route.abort()
 });
 const events=JSON.parse(fs.readFileSync('live-events.js','utf8').replace(/^[^=]+=/,'').trim().replace(/;$/,''));
 await page.addInitScript(()=>localStorage.setItem('xz-live-20261220-v1',JSON.stringify({cursor:600,speed:1,paused:true,q:18,card:5})));
 await page.setViewportSize({width:390,height:844});await page.goto('http://127.0.0.1:48763/phone/');
 if(!file)await page.tap('[data-do="live"]');
 else {await page.waitForSelector('#page[data-seq="600"]');await page.tap('[data-do="lv:toggle"]')}
 await page.waitForTimeout(330);
 for(let [width,height] of [[390,844],[320,568],[360,780],[375,667],[393,852],[412,915],[430,932],[768,1024]]){
  await page.setViewportSize({width,height});
  await page.evaluate(()=>{scrollTo(0,document.documentElement.scrollHeight)});
  await page.waitForTimeout(75);
  const metrics=await page.evaluate(()=>{
   const get=s=>document.querySelector(s),rect=s=>get(s).getBoundingClientRect(),issues=[];
   const b=rect('#transport'),pair=rect('.pair'),feed=rect('.feed'),last=[...document.querySelectorAll('.lvFeed button')].filter(b=>b.offsetHeight).at(-1).getBoundingClientRect();
   if(b.top<pair.bottom-1||last.bottom>pair.top||last.bottom>feed.bottom+2)issues.push('overlap');
   if(document.documentElement.scrollWidth>innerWidth)issues.push('page too wide');
   for(const node of document.querySelectorAll('#transport button,#transport .lvCount,#overview .pair button,.lvFeed button,.lvStats,.lvTab,.lvCards button,.boardTitle button,#nav button')){
    if(!node.offsetHeight)continue;const box=node.getBoundingClientRect();
    if(box.left<0||box.right>innerWidth+1||node.scrollWidth>node.clientWidth+1)issues.push('clip '+node.innerText);
    if(box.top>=0&&box.bottom<=innerHeight){
       const hit=document.elementFromPoint(box.left+box.width/2,box.top+box.height/2);
       if(!node.contains(hit))issues.push('blocked '+node.className);
    }
   }
   const buttons=[...document.querySelectorAll('#transport button')].map(node=>node.getBoundingClientRect());
   if(buttons.some(b=>b.height<39||b.top!==buttons[0].top))issues.push('button dimensions');
   return [document.documentElement.scrollHeight,Math.round(b.bottom-pair.bottom),issues];
  });
  console.log(mode,width,JSON.stringify(metrics));
  if(metrics[2].length)errors.push([width,metrics]);
  if(process.env.CAPTURE_GRAPHS&&[390,320,430].includes(width)){
    fs.mkdirSync(process.env.CAPTURE_GRAPHS,{recursive:true});
    await page.screenshot({path:path.join(process.env.CAPTURE_GRAPHS,'live-'+mode+'-'+width+'.png'),fullPage:true});
  }
 }
 await page.setViewportSize({width:390,height:844});
 await page.tap('.pair [data-do="lv:idea"]');await page.waitForSelector('#lvHistory');
 await page.tap('#panel [data-do="close"]');
 await page.tap('[data-do="lv:toggle"]');
 assert.match(await page.innerText('[data-do="lv:toggle"]'),/暂停/);
 await ctx.close();
 }
 assert.deepEqual(errors,[]);
}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
