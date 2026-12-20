// Local-only LIVE. Both the in-tab simulator and JSONL monitor append the same
// observed records. Replay owns a separate cursor and can always open the archive.
(() => {
'use strict';
const $=s=>document.querySelector(s);
window.hasLocalJournal=()=>location.hostname==='127.0.0.1'&&location.protocol==='http:'&&
  location.pathname.endsWith('/')&&$('meta[http-equiv="Content-Security-Policy"]').content.includes("connect-src 'self'");
const eventNames={plain:'普通池三份原稿完成',draft:'匿名初稿齐备',pre:'压缩稿已送审',post:'审核修订完成',final:'投票稿就绪',
  selection:'本题选择锁定',freeze:'A–D 全部冻结',pilot:'小试记录到达',holdout:'留出结果到达',done:'首轮记录已全部写入'};
const methodNames={plain_generate:'普通池生成',spark_map:'文献梳理',spark_diagnose:'诊断缺口',spark_overlap:'重合检查',
  spark_select_draft:'选择与拟稿',spark_audit:'批评审查',spark_revise:'修订提案',spark_repair:'修复提案',
  spark_recheck:'复核提案',direct:'原稿直排',arena_draft:'匿名改写',arena_edit:'平衡长度',arena_audit:'匿名审查',
  arena_confirm:'确认修订',review:'独立盲评'};
const labels=['P1','P2','P3','S1','S2','S3'];
const recordKey=e=>e.kind==='spark'?'spark'+e.stage:e.kind==='vote'?'vote'+e.round:e.kind==='review'?'review'+e.review:
  ({selection:'rank',freeze:'seal',holdout:'finaltest',done:'summary',post:'final'})[e.kind]||e.kind;
function name(e,cases){
  if(!e)return '等待第一条记录';
  if(e.kind==='spark')return cases[e.q-1].spark[e.stage].label;
  if(e.kind==='direct')return (e.half?'IdeaSpark':'普通池')+'直排完成';
  if(e.kind==='vote')return labels[e.card]+' · 第 '+e.round+' 轮投票锁定';
  if(e.kind==='review')return '原稿盲评 '+(e.review+1)+' 已收';
  if(eventNames[e.kind])return eventNames[e.kind];
  const match=e.tag.match(/^arena_(\d+)_judge_(\d+)/);
  const base=match?labels[+match[1]]+' · 第 '+match[2]+' 轮投票':
    methodNames[Object.keys(methodNames).find(k=>e.tag.startsWith(k))]||e.tag;
  return base+(e.status==='failed'?'失败':e.status==='reserved'?'中':'已响应');
}
const key='xz-live-20261220-v1';
const readLocal=()=>{try{return JSON.parse(localStorage.getItem(key))||{}}catch{return {}}};
window.liveStation=function({cases,notes,roles,fields,edits,dims,icon,btn,esc,strQ,grid,stageAnswer,dialog,still,quiet,exit}){
  const source=window.LIVE_EVENTS, model=new window.ResearchStream(source,cases);
  const remote=window.hasLocalJournal(),cache=remote?{}:readLocal();
  const page=$('#page'),panel=$('#panel'),bar=$('#transport'),shell=$('#shell'),diagram=$('#diagram');
  const rates=[0.5,1,4,16,64];
  let tracing=false;
  let speed=rates.includes(cache.speed)?cache.speed:1;
  let pinned=Number.isInteger(cache.q)&&cases[cache.q-1]?cache.q:0;
  let card=Number.isInteger(cache.card)&&labels[cache.card]?cache.card:5;
  let stopScene,stopGraph,run,err='',timer,controller,generation=0,destroyed=false,open=false,graph=false;
  let frozen=false,paused=!!cache.paused,followQ=source[0].q,followCard=0;
  const save=()=>{
    if(remote)return;
    try{localStorage.setItem(key,JSON.stringify({cursor:model.cursor,speed,q:pinned,card,paused}))}catch{}
  };
  function updateFollow(old){
    for(let j=old;j<model.cursor;j++){
      const row=model.rows[j];
      if(!row.q)continue;
      followQ=row.q;
      if(row.card!=null)followCard=row.card;
      else if(row.kind==='plain'||row.tag.startsWith('plain_'))followCard=0;
      else if(row.kind==='spark'||row.tag.startsWith('spark_'))followCard=5;
      else if(row.kind==='direct')followCard=row.half*3;
      else if(row.kind==='pilot'||row.kind==='holdout')followCard=cases[row.q-1].choices.D;
      else if(row.tag.match(/^arena_\d+_judge/))followCard=Number(row.tag.split('_')[1]);
    }
  }
  function current(){
    const q=pinned||followQ,ci=pinned?card:followCard,t=model.tasks[q-1],c=cases[q-1],a=c.cards[ci];
    const ready=model.ready(q,ci),v=t.versions.at(-1)||(ready?'original':null);
    const votes=t.votes[ci].size;
    const finished=t.holdout||(!c.final&&t.selection);
    const phase=finished?4:t.selection?3:v==='final'?2:ready?1:0;
    const stage=finished?(c.final?'留出已验证':'开放题已归档'):t.pilot?'小试已记录':t.selection?'等待小试':
      phase===2?'已收 '+votes+'/3 票':v?edits[v]:ci>=3&&t.spark.length?'Spark '+t.spark.length+'/'+c.spark.length:'等待原稿';
    return {q,ci,c,a,t,v,ready,votes,phase,stage,n:notes[q-1][ci]};
  }
  const hold=()=>paused||open||graph||document.hidden||model.done||frozen;
  function frame(){
    const last=model.last;
    return {focus:last?.role??-1,busy:model.busy,seq:model.cursor,paused:hold()||!!err,kind:last?.kind||'',status:last?.status||''};
  }
  function scene(){
    stopScene?.();
    stopScene=window.station($('#station'),frame(),i=>interact('agent',i),still);
  }
  function mount(){
    shell.classList.add('observing');
    if(!remote&&Number.isInteger(cache.cursor)&&cache.cursor>=0&&cache.cursor<=source.length)model.extend(cache.cursor);
    updateFollow(0);
    $('#nav').innerHTML=`<div class="logo">${icon('locomotive',1.25)}寻证号</div>
      ${btn('lv:tasks',icon('bulb',1.2)+'课题总览','tab')}
      ${btn('lv:log',icon('log',1.16)+'事件簿','tab')}
      <button type="button" class="streamBadge" data-do="lv:info"><i></i><span></span></button>
      <div class="modeTabs">${btn('lv:info','<i></i> LIVE','modeLive current','实时模拟 · 数据来源')}${btn('lv:exit','REPLAY','modeReplay','返回原回放位置')}</div>
      ${btn('lv:info',icon('gear',1.3),'tab gear','写入信息与设置')}`;
    page.innerHTML=`<section id="homeLeft"><div id="station">
      <canvas width="352" height="184" aria-label="晴岬站 · 按事件同步活动"></canvas>
      ${roles.map((r,i)=>`<button type="button" aria-label="${r}" title="${r}" style="left:${[26,44,76,74][i]}%;top:${[48,48,81,48][i]}%"></button>`).join('')}
      </div><div class="partyGrid">${roles.map((r,i)=>btn('lv:agent:'+i,
      `<span class="portraitBox">${icon('p'+i,3.83)}</span><span class="partyInfo">
        <b>${icon('r'+i,1.16)}${r}<small></small></b><span class="taskLine"></span>
        <span class="meter"><i></i></span></span>`,'party','查看全轮'+r+'进度')).join('')}</div></section>
      <section id="overview" class="frame">
        <div class="boardTitle">${btn('lv:prev','◀','arrow','上一题')}${btn('lv:tasks','','lvTopic','选择课题')}${btn('lv:next','▶','arrow','下一题')}${btn('lv:pin','','lvFollow')}</div>
        <div class="lvCards">${labels.map((l,i)=>btn('lv:card:'+i,l+'<i></i>','lvCard')).join('')}</div>
        ${btn('lv:idea','<strong></strong><small></small>','lvSubject','查看提案演化')}
        <div class="path">${['生成','改写','评审','归档'].map((s,i)=>btn(i<2?'lv:idea':'lv:score','<span class="orb"></span>'+s)).join('')}</div>
        ${btn('lv:context','<span></span><small></small>','noteBar')}
        <div class="feed"><div class="ribbon">${btn('lv:activity','全轮动态','lvTab')}${btn('lv:trace','本卡演化','lvTab')}${btn('lv:log','<small></small>','lvStats','全部事件')}</div>
        <div class="lvFeed"></div></div>
        <div class="pair">${btn('lv:idea',icon('copy',1.32)+'提案演化','cmd') }${btn('lv:graph',icon('r3',1.35)+'图解','cmd mapCmd') }${btn('lv:score',icon('ballot',1.32)+'评审结果','cmd gold')}</div>
      </section>`;
    bar.innerHTML=`${btn('lv:toggle','','gold')}${remote?btn('lv:sync','追至最新'):btn('lv:advance','下一节点')}
      <div class="writeRail"><b></b><div role="progressbar" aria-label="已写入的档案事件" aria-valuemin="0" aria-valuemax="${source.length}"><i></i></div></div>
      <div class="lvCount"></div>${remote?'':btn('lv:speed','','','切换写入速度')}
      ${remote?btn('lv:replay','转回放'):btn('lv:reset','重置','','重置模拟进度')}`;
    panel.addEventListener('close',closed);
    scene();paint();schedule(remote?0:120);
  }
  function paint(){
    const {c,q,t,a,ci,n,phase,v,ready,stage,votes}=current(),e=model.last;
    const totals=model.counts;
    page.dataset.seq=model.cursor;page.dataset.q=q;page.dataset.card=ci;page.dataset.version=v||'pending';
    const status=err?'连接中断':model.done?'已完成':hold()?'已暂停':remote&&!run?'正在连接':'写入中';
    $('.streamBadge span').textContent=(remote?'文件模拟':'本机模拟')+' · '+status;
    $('.streamBadge').dataset.status=err?'error':hold()?'paused':'on';
    shell.classList.toggle('livePaused',hold()||!!err);
    for(const [i,b] of [...page.querySelectorAll('.party')].entries()){
      const r=model.roles[i];
      b.classList.toggle('working',e?.role===i);
      b.classList.toggle('occupied',r.busy>0);
      b.dataset.busy=r.busy;b.dataset.work=r.work;
      b.querySelector('small').textContent=r.busy?r.busy+' 进行中':r.work===model.target[i]?'完成':r.work?'待命':'等待';
      b.querySelector('.taskLine').innerHTML=['生成与直排','改写版本','投票与锁定','盲评与复盘'][i]+'<strong>'+r.work+'/'+model.target[i]+'</strong>';
      const meter=b.querySelector('.meter i');meter.className=r.work===model.target[i]?'ok':'live';
      meter.style.width=r.work/model.target[i]*100+'%';
      b.title=name(r.latest,cases)+' · '+r.ok+' 次成功 / '+r.failed+' 次失败';
    }
    $('.lvTopic').textContent=strQ(q)+' · '+c.name;
    $('.lvFollow').textContent=pinned?'已锁定':'跟随中';
    $('.lvFollow').title=pinned?'恢复跟随最新事件':'锁定当前课题与提案';
    $('.lvFollow').setAttribute('aria-pressed',String(!!pinned));
    for(const [i,b] of [...page.querySelectorAll('.lvCard')].entries()){
      b.setAttribute('aria-pressed',String(ci===i));
      b.dataset.ready=String(model.ready(q,i));b.dataset.votes=t.votes[i].size;
      b.querySelector('i').style.width=t.votes[i].size/3*100+'%';
      b.title=(model.ready(q,i)?notes[q-1][i].title:'尚未定稿')+' · 已收 '+t.votes[i].size+'/3 票';
    }
    $('.lvSubject strong').textContent=ready?n.title:ci<3?'普通池 · 等待三份原稿':
      'IdeaSpark · '+(t.spark.length?name(t.spark.at(-1),cases):'等待研究构思');
    $('.lvSubject small').textContent=stage;
    $('.path').style.setProperty('--pct',Math.min(phase,3)/3*100+'%');
    page.querySelectorAll('.path button').forEach((b,i)=>{
      b.className=i<phase?'past':i===phase?'now':'';
      b.firstChild.textContent=i<phase?'✓':i===2&&v==='final'?votes:'';
    });
    const latest=t.latest;
    $('.noteBar span').textContent=err||name(latest,cases);
    $('.noteBar small').textContent=err?'查看连接 ›':'本题 '+t.votes.reduce((s,k)=>s+k.size,0)+'/18 票 ›';
    $('.feed .ribbon small').textContent='原 '+totals.original+' · 匿 '+totals.anonymous+' · 票 '+totals.votes+' ›';
    $('[data-do="lv:activity"]').setAttribute('aria-pressed',String(!tracing));
    $('[data-do="lv:trace"]').setAttribute('aria-pressed',String(tracing));
    const feed=$('.lvFeed');feed.classList.toggle('tracing',tracing);
    if(tracing){
      const keys=['original','draft','pre','post','final'];
      const index=keys.indexOf(v);
      const copy=ready?a[v].mechanism:ci<3?'等待普通池完成生成':t.spark.length?name(t.spark.at(-1),cases)+' · 打开查看已到达的生成记录':'等待 IdeaSpark 生成';
      const changes=index>0?Object.keys(fields).filter(k=>a[v][k]!==a[keys[index-1]][k]).length:null;
      const steps=keys.map((k,j)=>btn('lv:version:'+k,['原稿','初稿','压缩','审核','投票稿'][j],'traceStep'+(j===index?' active':''),edits[k],j>index?'disabled':'')).join('');
      feed.innerHTML='<div class="traceSteps">'+steps+'</div>'+btn('lv:idea',
        '<b>'+labels[ci]+(ready?' · 机制':' · 生成中')+(changes==null?'':' · '+changes+'/5 栏文本改变')+' ›</b> '+esc(copy),'traceText');
    }else feed.innerHTML=model.rows.slice(-3).reverse().map(row=>btn('lv:event:'+row.seq,
      icon('r'+row.role,1.16)+'<b>'+(row.q?strQ(row.q):'整轮')+' '+roles[row.role]+'</b><span>'+esc(name(row,cases))+'</span>','event'+(row.status==='failed'?' lvFail':''))).join('')||'<span class="lvEmpty">等待首轮事件写入…</span>';
    const map=$('[data-do="lv:graph"]');map.disabled=v!=='final';map.title=map.disabled?'投票稿到达后开放图解':'打开当前提案的图解';
    const on=$('[data-do="lv:toggle"]');
    on.textContent=model.done?(remote?'已完成':'重新模拟'):frozen?'重新接入':paused?'▶ 继续':remote?'Ⅱ 暂停显示':'Ⅱ 暂停';
    on.disabled=remote&&model.done;
    if(!remote){
      $('[data-do="lv:advance"]').disabled=model.done;
      $('[data-do="lv:speed"]').textContent=speed+'×';
    }
    $('.writeRail b').textContent=err|| (model.done?'全部记录已写入':(pinned?'锁定 '+strQ(q)+' '+labels[ci]+' · ':'')+(remote?'本机文件':'档案模拟')+' · '+totals.ok+' 成功 / '+totals.failed+' 失败');
    $('.writeRail i').style.width=model.cursor/source.length*100+'%';
    $('.writeRail [role]').setAttribute('aria-valuenow',model.cursor);
    $('.lvCount').textContent=model.cursor+' / '+source.length;
    document.title='寻证号 · LIVE 模拟 · '+strQ(q)+' '+labels[ci]+' · '+stage;
    stopScene.update(frame());
    save();
  }

  function cancel(){
    generation++;clearTimeout(timer);controller?.abort();controller=null;
  }
  function schedule(delay){
    cancel();
    if(destroyed||hold())return;
    const token=generation;
    timer=setTimeout(()=>tick(token),delay??(remote?(err?1200:160):350/speed));
  }
  async function tick(token){
    if(token!==generation||destroyed||hold())return;
    const old=model.cursor;
    try{
      if(remote){
        controller=new AbortController();
        const deadline=setTimeout(()=>controller?.abort(),4000);
        let data;
        try{
          const reply=await fetch('events?after='+old,{signal:controller.signal,cache:'no-store',redirect:'error',credentials:'omit'});
          if(!reply.ok)throw Error('read');
          data=await reply.json();
        }finally{clearTimeout(deadline)}
        if(token!==generation||destroyed||hold())return;
        try{model.receive(data,old,run)}catch(ex){frozen=true;throw ex}
        run=data.run;
      }else model.append(source[old]);
      const changed=err||old!==model.cursor||!model.cursor;
      err='';updateFollow(old);if(changed)paint();
    }catch(ex){
      if(token!==generation||destroyed)return;
      if(!remote)frozen=true;
      err=frozen?'校验失败 · 已停止接收':'连接中断 · 正在重试';
      console.warn('LIVE',ex.message);paint();
    }
    schedule();
  }
  function pop(title,body){
    open=true;cancel();paint();dialog(title,body);
  }
  function closed(){
    open=false;
    if(!destroyed&&!graph){paint();schedule()}
  }
  function closePanel(){if(panel.open)panel.close()}
  function jumpTask(q,ci){
    pinned=q;card=ci;closePanel();paint();
  }
  function logRow(row){
    return btn('lv:event:'+row.seq,`<time>#${row.seq}</time><span>${row.q?strQ(row.q):'整轮'} · ${roles[row.role]}　${esc(name(row,cases))}</span><small>${({ok:'响应',reserved:'发起',failed:'失败',derived:'推导'})[row.status]}</small>`,'log'+(row.status==='failed'?' lvFail':''));
  }
  function showLog(role){
    const r=model.roles[role],n=model.counts;
    const stats=r?'有效进度 '+r.work+'/'+model.target[role]+' · 进行中 '+r.busy+' · 成功 '+r.ok+' · 失败 '+r.failed:
      '已生成 '+n.original+' 张 · 匿名稿 '+n.anonymous+' 张 · 投票 '+n.votes+' · 盲评 '+n.reviews+' · 锁定 '+n.selected+' 题';
    const list=model.rows.filter(row=>!r||row.role===role).reverse();
    pop(r?roles[role]+' · 全轮进度':'事件簿 · 已写入 '+model.cursor+' 条',
      '<div class="info">'+stats+'</div>'+
      (r?'<p>'+['普通池生成、IdeaSpark 已通过检查的各步和两池直排。','每题记录初稿、压缩、审核修订和投票稿四个节点。','每题 18 张锁定票，另计 1 次本题选择锁定。','每题 4 次原稿盲评，另计全局冻结、小试、留出评估和结束。'][role]+' 重试不重复增加进度。</p>':'')+
      `<div class="barRow"><input type="search" id="lvFind" placeholder="搜索题号、阶段、请求标签" aria-label="搜索已收到的记录">
      <select id="lvFilter" aria-label="筛选事件"><option value="">全部事件</option><option value="milestone">有效节点</option><option value="failed">失败</option><option value="pending">正在请求</option><option value="derived">推导步骤</option></select></div><div id="lvRows"></div>`);
    function filter(){
      const w=$('#lvFind').value.trim().toLowerCase(),f=$('#lvFilter').value;
      const shown=list.filter(e=>(!f||f===e.status||f==='milestone'&&e.kind!=='call'||f==='pending'&&model.pending.has(e.id))&&
        (!w||[e.seq,strQ(e.q),roles[e.role],name(e,cases),e.tag].join(' ').toLowerCase().includes(w)));
      $('#lvRows').innerHTML=shown.map(logRow).join('')||'<p>没有符合条件的已写入记录。</p>';
    }
    $('#lvFind').oninput=filter;$('#lvFilter').onchange=filter;filter();
  }
  function showTasks(){
    const v=current();
    pop('锁定课题 · 首轮 18 题',`<div class="barRow">${btn('lv:auto','跟随最新事件','tool gold')}${btn('lv:pick:18','锁定 Q18 · S3')}</div>
      <p>锁定后右侧保留当前提案，左侧角色与全轮动态仍跟随所有事件。</p>
      <div class="tiles">${model.tasks.map(t=>{
        const original=(t.plain?3:0)+(model.ready(t.q,3)?3:0);
        return btn('lv:pick:'+t.q,`<b>${strQ(t.q)} · ${esc(cases[t.q-1].name)}</b><span>原稿 ${original}/6　改写 ${t.versions.length}/4</span>
          <span>投票 ${t.votes.reduce((s,v)=>s+v.size,0)}/18　盲评 ${t.reviews.size}/4</span>
          <small>${t.latest?esc(name(t.latest,cases)):'尚未开始'}</small>`,'qitem'+(v.q===t.q?' sel':''));
      }).join('')}</div>`);
  }
  function textVersion(a,v){
    return Object.entries(fields).map(([k,label])=>`<div class="entry" data-lv-field="${k}"><b>${label}</b><p lang="en">${esc(a[v][k])}</p></div>`).join('');
  }
  function idea(ver){
    const {c,q,a,ci,t,n,ready,v}=current(),versions=ready?['original',...t.versions]:[];
    const chosen=versions.includes(ver)?ver:v;
    const spark=ci>=3?t.spark:[];
    const trace=spark.map(e=>`<details class="entry"><summary>#${e.seq} · ${esc(name(e,cases))}</summary>${stageAnswer(c.spark[e.stage])}</details>`).join('');
    const tabs=versions.map(k=>btn('lv:version:'+k,edits[k],k===chosen?'tool gold':'tool')).join('');
    const history=`<details class="entry" ${ready?'':'open'}><summary>${ci<3?'普通池':'IdeaSpark'} · 已到达的生成记录</summary>${ci<3&&ready?stageAnswer(c.plain[0]):trace||'等待生成响应'}</details>`;
    pop(strQ(q)+' '+a.label+' · 提案演化',
      `<p>${ready?esc(n.title):'等待原稿锁定。未到达的版本不会提前显示。'}</p>
      <p class="sub">${esc(c.topic)}</p>${history}
      <div class="barRow" id="lvHistory">${tabs}</div>
      ${chosen?`<div class="info">${edits[chosen]} · ${chosen==='post'?'根据送审内容和审核修订推导':'当时版本的五字段原文'}</div>${textVersion(a,chosen)}`:''}
      <div class="barRow">${v==='final'?btn('lv:graph','对比图解','tool gold'):''}${btn('lv:score','已到达的评审')}${btn('lv:replay','进入完整回放 ↗')}</div>`);
  }
  function score(){
    const {c,q,a,ci,t}=current();
    let body=`<div class="info">本卡锁定票 ${t.votes[ci].size}/3 · 本题独立盲评 ${t.reviews.size}/4 · ${model.frozen?'已揭盲':'等待全轮冻结'}</div>`;
    body+=t.votes[ci].size?[...t.votes[ci]].map(k=>`<span class="chip">第 ${k} 轮已收</span>`).join(''):'<p>投票尚未到达。</p>';
    if(!model.frozen)body+='<p>评审与改写可能并行。LIVE 只显示已到达的轮次和数量，全轮 A–D 冻结后才展示排名、身份映射与评语。</p>';
    else{
      body+='<h3>已冻结选择</h3>'+grid(['路径','入选提案'],Object.entries(c.choices).filter(([k])=>k!=='E'||model.counts.pilot===12).map(([k,i])=>[k,c.cards[i].label]));
      body+='<h3>本卡名次与评语</h3>'+a.votes.map((v,i)=>`<details class="entry"><summary>第 ${i+1} 轮 · 第 ${v.rank} 名</summary><p lang="en">${esc(v.reason)}</p></details>`).join('');
      body+='<h3>独立盲评</h3>'+grid(['轮次',...dims],a.review.map((row,j)=>[j+1,...row]));
      if(t.pilot)body+='<h3>小试均值</h3>'+grid(['协议','均值'],Object.entries(c.pilot.scores).map(([k,x])=>[esc(k),x.toFixed(5)]));
      if(t.holdout)body+='<h3>留出评估</h3>'+grid(['协议','均值'],Object.entries(c.final.scores).map(([k,x])=>[esc(k),x.toFixed(5)]));
      if(!c.final)body+='<p>开放题未执行下游小试和留出评估。</p>';
    }
    pop(strQ(q)+' '+a.label+' · 已到达的结果',body+btn('lv:replay','进入完整回放 ↗','tool gold'));
  }
  function showEvent(e){
    if(!e)return;
    const c=cases[e.q-1];
    const text=e.status==='derived'?'里程碑按记录依赖和实验协议插入，没有实测时间戳。':
      '原始账本第 '+e.ledgerSeq+' 行 · 请求 '+e.id+' · '+esc(e.model)+' · '+({reserved:'已发起',ok:'响应成功',failed:'失败，未增加有效进度'})[e.status];
    let detail=e.status==='ok'?'输入 '+e.inputTokens+' / 输出 '+e.outputTokens+' tokens':'';
    if(e.kind==='spark'||e.kind==='plain')detail+=stageAnswer(e.kind==='plain'?c.plain[0]:c.spark[e.stage]);
    if(['draft','pre','post','final'].includes(e.kind)){
      detail+='<p>'+edits[e.kind]+' · 六张候选</p>'+c.cards.map(a=>`<details class="entry"><summary>${a.label}</summary>${textVersion(a,e.kind)}</details>`).join('');
    }
    pop('#'+e.seq+' · '+(c?strQ(e.q)+' ':'')+name(e,cases),`<div class="info">${text}</div><p>${roles[e.role]} · ${esc(e.tag)}</p>
      <div class="barRow">${btn('lv:log','事件簿') }${c?btn('lv:focus:'+e.seq,'锁定此题','tool gold'):''}</div>${detail}`);
  }
  function info(){
    const n=model.counts;
    pop('LIVE 模拟 · 首轮真实记录',`<div class="info">${remote?'本机 JSONL 文件正在按序写入。暂停只冻结本页显示，继续时补读新增记录。':'浏览器按顺序向内存日志添加事件。1× 每条约 350 毫秒，本机仅保存进度。'} 无模型调用。</div>
      <p>已接收 ${model.cursor} / ${source.length} 条。发起 ${model.pending.size+n.ok+n.failed} 次，成功 ${n.ok} 次，失败 ${n.failed} 次，当前有 ${model.pending.size} 次未返回。已记录 ${n.tokens.toLocaleString()} tokens。</p>
      <p>原稿 ${n.original} · 匿名稿 ${n.anonymous} · 投票 ${n.votes} · 独立盲评 ${n.reviews} · 已锁定 ${n.selected} 题 · 小试 ${n.pilot} · 留出 ${n.holdout}。</p>
      <p>按 usage.jsonl 顺序保留 1,854 行，另有 62 个依协议推导位置的里程碑。动画和时间间隔用于演示。进度条统计有效步骤，预留和重试不重复计入。</p>
      <p>选择提案可锁定单卡。打开详情时冻结显示。切换 REPLAY 可访问完整档案及全部图解。</p>
      <div class="barRow">${btn('lv:quiet',still?'启用动画':'减少动画') }${btn('lv:log','事件簿') }${btn('lv:replay','从当前提案转入回放','tool gold')}</div>`);
  }

  function graphView(){
    const {c,a,n,stage,v}=current();if(v!=='final')return;
    graph=true;cancel();closePanel();paint();shell.hidden=true;diagram.hidden=false;
    const back=()=>{
      stopGraph?.();stopGraph=null;
      diagram.replaceChildren();diagram.hidden=true;shell.hidden=false;graph=false;
      paint();schedule();$('[data-do="lv:graph"]').focus({preventScroll:true});
    };
    stopGraph=window.showDiagram(diagram,{c,a,n,status:stage,back,locate:(f,ver)=>{
      pop(a.label+' · '+edits[ver],textVersion(a,ver));
      const line=panel.querySelector('[data-lv-field="'+f+'"]');
      line?.classList.add('sel');line?.scrollIntoView({block:'center'});
    }});
  }
  function reset(play){
    cancel();model.clear();run=null;err='';frozen=false;paused=!play;followQ=source[0].q;followCard=0;
    scene();paint();schedule(0);
  }
  function interact(op,i){
    const {q,ci,t}=current();
    if(op==='close'){closePanel();return}
    if(op==='exit'){exit();return}
    if(op==='replay'){
      const milestone=t.history.findLast(e=>e.kind!=='call'&&(e.card==null||e.card===ci));
      const next=model.done?'summary':model.frozen&&!t.pilot?'seal':milestone?recordKey(milestone):'brief';
      exit({q,ci,key:next});return;
    }
    if(op==='toggle'){
      if(model.done||frozen){reset(true);return}
      paused=!paused;paint();schedule(0);return;
    }
    if(op==='reset'&&!remote){reset(false);return}
    if(op==='sync'&&remote){paused=false;paint();schedule(0);return}
    if(op==='advance'&&!remote&&!model.done){
      cancel();paused=true;
      const before=model.cursor;
      const j=source.findIndex((e,k)=>k>=before&&(!pinned||e.q===pinned||!e.q)&&
        (!pinned||e.card==null||e.card===card)&&(e.kind!=='call'||e.status==='failed'));
      model.extend(j===-1?source.length:j+1);updateFollow(before);paint();return;
    }
    if(op==='speed'&&!remote){speed=rates[(rates.indexOf(speed)+1)%rates.length];paint();schedule();return}
    if(op==='activity'||op==='trace'){
      tracing=op==='trace';if(tracing&&!pinned){pinned=q;card=ci}
      paint();return;
    }
    if(op==='tasks'){showTasks();return}
    if(op==='auto'){jumpTask(0,ci);return}
    if(op==='pin'){jumpTask(pinned?0:q,ci);return}
    if(op==='pick'){jumpTask(+i,String(i)==='18'?5:ci);return}
    if(op==='prev'||op==='next'){jumpTask((q-1+(op==='prev'?17:1))%18+1,ci);return}
    if(op==='card'){jumpTask(q,+i);return}
    if(op==='focus'){
      const row=model.rows[+i-1];
      if(row?.q)jumpTask(row.q,row.card??(row.kind==='plain'?0:5));return;
    }
    if(op==='idea'||op==='version'){idea(i);return}
    if(op==='graph'){graphView();return}
    if(op==='score'){score();return}
    if(op==='log'){showLog();return}
    if(op==='agent'){showLog(+i);return}
    if(op==='event'){showEvent(model.rows[+i-1]);return}
    if(op==='context'){if(err)info();else if(t.latest)showEvent(t.latest);else idea();return}
    if(op==='info'){info();return}
    if(op==='quiet'){still=!still;quiet(still);scene();info()}
  }
  return {
    mount,
    destroy(){
      destroyed=true;cancel();save();stopScene?.();stopGraph?.();
      panel.removeEventListener('close',closed);closePanel();
      shell.classList.remove('observing','livePaused');
      for(const k of ['seq','q','card','version'])delete page.dataset[k];
    },
    visibility(){paint();schedule(0)},
    click(ev){
      if(ev.target===panel){
        const r=panel.getBoundingClientRect();
        if(ev.clientX<r.left||ev.clientX>r.right||ev.clientY<r.top||ev.clientY>r.bottom)closePanel();
        return;
      }
      const b=ev.target.closest('button[data-do]');if(!b||b.disabled)return;
      const [prefix,op,i]=b.dataset.do.split(':');
      if(prefix==='close')closePanel();
      else if(prefix==='lv')interact(op,i);
    },
    key(ev){
      if(panel.open||graph||ev.ctrlKey||ev.altKey||ev.metaKey)return;
      if(ev.code==='Space'&&!ev.target.closest('button')){ev.preventDefault();interact('toggle')}
      if(ev.key==='ArrowRight'&&!remote){ev.preventDefault();interact('advance')}
    }
  };
};
})();
