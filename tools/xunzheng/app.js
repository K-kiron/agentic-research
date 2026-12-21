(() => {
'use strict';
const $=sel=>document.querySelector(sel);
const page=$('#page'), panel=$('#panel'), shell=$('#shell'), diagram=$('#diagram');
const notes=window.NOTES;
const cases=window.TRIALS.map((task,i)=>({...task,cards:task.cards.map((card,j)=>
  notes[i][j].review?{...card,note:notes[i][j].review}:card)}));
const esc=x=>String(x??'').replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
const roles=['撰写员','编辑员','评审员','分析员'];
const fields={problem:'问题',gap:'研究缺口',insight:'洞察',mechanism:'机制',why:'意义与判据'};
const stageLabels=['生成','改写','评审','复盘'];
const dims=['重要性','新颖性','非显然性','信息增益','可行性'];
const edits={original:'提案原文',draft:'匿名初稿',pre:'送审前压缩稿',post:'审核修订稿（推导）',final:'评委所见'};
const arms={A:'普通 + 直排',B:'Spark + 直排',C:'普通 + Arena',D:'Spark + Arena',E:'D 前二 + 预实验'};
const sprites={
  locomotive:[34,9,84,63],home:[329,20,54,44],bulb:[556,13,44,51],books:[779,13,56,49],team:[1011,14,57,47],playback:[1275,21,49,36],gear:[1512,15,55,47],
  p0:[43,630,118,106],p1:[511,630,118,106],p2:[43,776,118,106],p3:[511,776,118,106],
  r0:[182,631,41,35],r1:[645,631,44,38],r2:[181,771,41,46],r3:[656,774,39,39],ballot:[1012,444,82,67],log:[1001,529,56,56],copy:[1010,795,69,62],ticket:[1290,793,79,62],
  edit:[517,287,63,64,1],blind:[1261,295,74,58,1],paper:[66,388,65,56,1],letter:[833,388,75,56,1],glass:[91,737,63,61,1],pencil:[517,287,63,64,1],vote:[896,288,75,63,1]
};
const icon=(key,size=1.38)=>{
  const [x,y,w,h,alt]=sprites[key],W=alt?1585:1586,H=992;
  return `<i aria-hidden="true" class="icon sym-${key}${alt?' alt':''}" style="width:${size*w/h}em;height:${size}em;background-size:${W/w*100}% ${H/h*100}%;background-position:${x/(W-w)*100}% ${y/(H-h)*100}%"></i>`;
};
window.portrait=i=>icon('p'+i,1.56);
const btn=(op,label,cl='tool',title='',extra='')=>`<button type="button" data-do="${op}" class="${cl}" ${title?'aria-label="'+esc(title)+'" title="'+esc(title)+'"':''} ${extra}>${label}</button>`;
const badge=t=>`<span class="badge">${esc(t)}</span>`, strQ=q=>'Q'+String(q).padStart(2,'0');
const num=x=>Number(x).toFixed(2);
function grid(head,lines){
  return `<div class="hscroll"><table><thead><tr>${head.map(t=>'<th>'+t+'</th>').join('')}</tr></thead><tbody>${lines.map(r=>`<tr class="${r.sel?'sel':''}">${r.map(x=>'<td>'+x+'</td>').join('')}</tr>`).join('')}</tbody></table></div>`;
}
const save=(k,v)=>{try{localStorage.setItem('xz-v1-'+k,JSON.stringify(v))}catch{}};
const read=(k,f)=>{try{return JSON.parse(localStorage.getItem('xz-v1-'+k)??'null')??f}catch{return f}};
let qi=17,ci=5,view='home',tab='compare',step=0,playing=false,timer,cleanScene,cleanGraph;
let speed=read('speed',1),still=read('still',matchMedia('(prefers-reduced-motion: reduce)').matches),scope='card',raw=false;
let c,a,n,events,e,phase,reviewed,active,live;
const pageOffsets=new Map();
function remember(){
  if(view!=='detail')return;
  const positions=[...page.querySelectorAll('.tabBody,.paper')].map(el=>el.scrollTop);
  if(positions.length)pageOffsets.set([qi,ci,tab,raw].join('/'),positions);
}
function restore(){
  const pos=pageOffsets.get([qi,ci,tab,raw].join('/'));
  if(pos)page.querySelectorAll('.tabBody,.paper').forEach((el,i)=>el.scrollTop=pos[i]||0);
}
const sName={card:'本卡',topic:'本题',all:'整轮'};
const speeds=[.5,1,2,4,8];
const phaseNames=['材料与生成','匿名改写','评审与选择','复盘与验证'];
function buildEvents(cs){
  const list=[];
  function add(stage,key,title,detail,agent=stage,target=''){
    list.push({stage,key,title,detail,agent,target});
  }
  add(0,'brief','研究问题与边界',cs.topic,0,'topic');
  add(0,'refs','文献材料已载入','4 篇背景文献与 4 篇独立参照',0,'library');
  add(0,'plain','普通池生成完成','P1、P2、P3 三张原始提案',0,'plain');
  cs.spark.forEach((x,i)=>add(0,'spark'+i,x.label,'IdeaSpark　'+(i+1)+' / '+cs.spark.length,0,'spark:'+i));
  add(0,'ready','六张原卡已锁定','两池各 3 张，进入独立选择流程',0,'cards');
  add(0,'direct','两池直接排名完成','A 选 '+cs.cards[cs.choices.A].label+'　B 选 '+cs.cards[cs.choices.B].label,0,'direct');
  add(1,'draft','生成匿名初稿','隐藏身份，提炼五项研究信息',1,'draft');
  add(1,'pre','编辑器压缩字段','长短句组合与长度平衡',1,'pre');
  add(1,'final','匿名稿已提交','审核与长度调整完成',1,'final');
  const picks=scope==='card'?[ci]:[0,1,2,3,4,5];
  picks.forEach(ix=>{
    for(let j=1;j<=3;j++){
      let v=cs.cards[ix].votes[j-1];
      add(2,'vote'+j,(scope==='card'?'':cs.cards[ix].label+' · ')+'第'+['一','二','三'][j-1]+'轮投票完成','本轮第 '+v.rank+' 名，共 5 张卡',2,'vote:'+(j-1));
      Object.assign(list.at(-1),{ix,round:j});
    }
  });
  add(2,'rank','Arena 已完成排名','C 选 '+cs.cards[cs.choices.C].label+'　D 选 '+cs.cards[cs.choices.D].label,2,'results');
  for(let i=0;i<4;i++)add(3,'review'+i,['4.1 首轮评价','4.1 反序评价','5.4 首轮评价','5.4 反序评价'][i],'原卡独立盲评　'+(i+1)+' / 4',3,'blind');
  add(3,'seal','冻结 A–D 选择','两组原稿直排与两组匿名评审',3,'results');
  if(cs.final){
    add(3,'pilot','预实验选出 E 组','从 D 前两名中选出 '+cs.cards[cs.choices.E].label,3,'measured');
    add(3,'finaltest','留出实验完成','独立数据池 · 三个随机种子',3,'measured');
  }
  add(3,'summary','本题复盘完成',cs.final?'盲评与实测已汇总':'开放题仅盲评，无实测',3,'results');
  return list;
}
function sync(){
  c=cases[qi];events=buildEvents(c);step=Math.max(0,Math.min(step,events.length-1));e=events[step];
  if(e.ix!=null)ci=e.ix;
  a=c.cards[ci];n=notes[qi][ci];phase=e.stage;active=e.agent;
  reviewed=e.round??(e.key==='rank'||phase===3?3:0);
}
function jumpKey(k){events=buildEvents(cases[qi]);const ix=events.findIndex(ev=>ev.key===k&&(ev.ix==null||ev.ix===ci));step=Math.max(0,ix);sync()}
function status(){return e.key==='summary'?'复盘完成':e.round?'评审中　'+reviewed+' / 3 票':e.key==='rank'?'排名已锁定':stageLabels[phase]+'中'}
const topicName=()=> '课题 '+String(qi+1).padStart(2,'0')+'　'+c.name.split(' · ')[0]+(c.final?' · '+c.name.split(' · ')[1]:'');
function meters(){
  const start=events.findIndex(x=>x.stage===1),analysis=events.findIndex(x=>x.stage===3);
  const total=events.length-analysis;
  return [
    [phase>0?'提案生成':e.key.startsWith('spark')?'IdeaSpark':'生成步骤',Math.min(start,step+1),start,phase>0?'6/6':''],
    ['匿名改写',phase>1?3:phase===1?step-start+1:0,3],
    ['本卡投票',reviewed,3],
    [phase<3?'等待评审':e.key==='summary'?'复盘完成':'结果分析',Math.max(0,step-analysis+1),total,phase<3?' ':null]
  ];
}
function agentBox(i,metric){
  const [task,v,total,alias]=metric;
  const count=total>6?3:total;
  let r='';
  for(let j=0;j<count;j++)r+=`<i class="${j<Math.ceil(v*count/total)?v===total?'ok':'live':''}"></i>`;
  return btn('agent:'+i,`<span class="portraitBox">${icon('p'+i,3.83)}</span><span class="partyInfo"><b>${icon('r'+i,1.16)}${roles[i]}</b><span>${task}<strong>${alias||v+'/'+total}</strong></span><span class="meter">${r}</span></span>`,'party '+(i===active?'working':''),'查看'+roles[i]+'的任务与记录');
}
function nav(){
  const links=[['home','home','总览'],['topics','bulb','课题'],['library','books','文献库'],['team','team','团队']];
  $('#nav').innerHTML=btn('home',icon('locomotive',1.25)+'寻证号','logo','回到总览')+
    links.map(([op,key,title])=>btn(op,icon(key,1.27)+title,'tab '+((view===op||(view==='detail'&&op==='topics'))?'active':''))).join('')+
    '<div class="modeTabs">'+btn('live','<i></i> LIVE','modeLive','进入实时模拟')+btn('playlist','REPLAY','modeReplay current','实验回放 · 范围、从头播放与调用日志')+'</div>'+btn('settings',icon('gear',1.3),'tab gear','设置与数据来源');
}
function transport(){
  if(live)return;
  const bar=$('#transport');
  if(!bar.childElementCount){
    bar.innerHTML=btn('prev','<span class="glyph">◀◀</span>','','上一步')+btn('play','','gold','播放')+btn('next','<span class="glyph">▶▶</span>','','下一步')+
    '<span class="divide"></span>'+btn('timeline','回放','marker','打开步骤列表')+'<input type="range" id="seek" min="0" aria-label="回放步骤"><span class="times"></span>'+btn('speed','','','切换速度');
    $('#seek').oninput=ev=>{pause();step=+ev.target.value;render()};
  }
  const toggle=bar.querySelector('[data-do="play"]');
  toggle.innerHTML=playing?'❚❚':'<span class="playmark">▶</span>';
  toggle.title=playing?'暂停':'播放';toggle.setAttribute('aria-label',toggle.title);
  const seek=$('#seek');
  seek.max=events.length-1;seek.value=step;seek.title=e.title;seek.setAttribute('aria-valuetext',e.title);
  seek.style.setProperty('--p',(100*step/(events.length-1))+'%');
  bar.querySelector('.times').textContent=(step+1)+' / '+events.length;
  bar.querySelector('[data-do="speed"]').textContent=speed+'×';
  bar.querySelector('[data-do="prev"]').disabled=step===0&&(scope!=='all'||qi===0);
  bar.querySelector('[data-do="next"]').disabled=step===events.length-1&&(scope!=='all'||qi===17);
  bar.querySelector('[data-do="timeline"]').textContent=scope==='card'?'回放':scope==='topic'?'本题':'整轮';
}
function home(){
  const latest=events.slice(Math.max(0,step-2),step+1).reverse();
  page.innerHTML=`<section id="homeLeft">
    <div id="station"><canvas width="352" height="184" aria-label="晴岬站 · 角色活动示意"></canvas>
      ${[[26,48],[44,48],[76,81],[74,48]].map(([x,y],i)=>`<button aria-label="${roles[i]}" title="${roles[i]}" style="left:${x}%;top:${y}%"></button>`).join('')}
    </div><div class="partyGrid">${meters().map((m,i)=>agentBox(i,m)).join('')}</div></section>
    <section id="overview" class="frame">
      <div class="boardTitle">${btn('case:-1','◀','arrow','上一题')}${btn('topics',esc(topicName()),'','浏览全部课题')}${btn('case:1','▶','arrow','下一题')}</div>
      ${btn('cards',badge(a.label)+'<strong>'+esc(n.title)+'</strong><small class="toggleCards">切换提案 ▾</small>','subject','切换本题 6 张候选提案')}
      <div class="path" style="--pct:${phase/3*100}%">${stageLabels.map((s,i)=>btn('stage:'+i,`<span class="orb">${i<phase||e.key==='summary'?'✔':''}</span>${s}`,i<phase||e.key==='summary'?'past':i===phase?'now':'','跳转到'+s)).join('')}</div>
      ${btn('focus',icon(e.round?'ballot':'r'+active,1.72)+'<span>'+esc(e.round?'评审中　已收 '+reviewed+' / 3 票':e.title)+'</span>','noteBar','查看当前步骤的详细记录')}
      <div class="feed">${btn('timeline',icon('log',1.45)+'活动记录<small>全部步骤 ▶</small>','ribbon')}
      ${latest.map((it,i)=>btn('event:'+(step-i),icon('r'+it.agent,1.29)+'<b>'+roles[it.agent]+'</b><span>'+esc(it.title)+'</span>','event')).join('')}
      </div>
      <div class="pair">${btn('detail:compare',icon('copy',1.55)+'对比原稿','cmd')}${btn('graph',icon('r3',1.45)+'图解','cmd mapCmd','图解画布')}${btn(phase===3?'detail:results':'detail:votes',icon('ticket',1.54)+(phase===3?'查看结果':'查看选票'),'cmd gold')}</div>
    </section>`;
  cleanScene=window.station($('#station'),active,i=>act('agent:'+i),still);
}
function render(){
  sync();cleanScene?.();cleanScene=null;
  nav();
  if(view==='home')home();else if(view==='detail'){detail();restore()}else if(view==='topics')topics();else if(view==='library')library();else if(view==='team')team();else if(view==='story')story();
  transport();
  document.title='寻证号 · '+strQ(c.q)+' '+a.label+' · '+n.title;
  save('resume',[qi,ci,step,scope]);
}
function start(){
  if(step===events.length-1){if(scope==='all')qi=(qi+1)%18;step=0;render()}
  playing=true;transport();schedule();
}
function schedule(){
  clearTimeout(timer);if(playing)timer=setTimeout(()=>{advance(1);if(playing)schedule()},2600/speed);
}
function pause(){clearTimeout(timer);playing=false;transport()}
function advance(d){
  remember();
  let next=step+d;
  if(next>=events.length||next<0){
    if(scope==='all'&&cases[qi+d]){qi+=d;ci=5;step=d>0?0:buildEvents(cases[qi]).length-1}
    else {pause();return}
  } else step=next;
  if(step===buildEvents(cases[qi]).length-1&&(scope!=='all'||qi===17))pause();
  render();
}
function phrases(s){
  return s.replace(/改变|监督训练|下游收益|比较|查询顺序|评审员|提案生成|标签效率|固定分类器|排序的|半监督学习|监督与半监督训练|候选池/g,word=>'<span class="term">'+word+'</span>');
}
function highlight(s,tags){
  let text=esc(s);
  for(const tag of [...tags].sort((x,y)=>y.length-x.length))if(tag&&text.includes(esc(tag)))text=text.replace(esc(tag),'<mark>'+esc(tag)+'</mark>');
  return text;
}
function textCard(obj){
  return Object.entries(fields).map(([k,v])=>`<div class="entry" id="source-${k}"><strong>${v}</strong><p class="english" lang="en">${esc(obj[k])}</p></div>`).join('');
}
function comparison(){
  const panels=[['原始提案','original',n.before,'paper'],['评委所见','final',n.after,'letter']];
  return `<div class="compare">${panels.map(([title,key,summary,sym],i)=>`<div class="paper"><div class="ribbon">${icon(sym,1.29)}${title}${btn('raw',raw?'英文原文 ⇄':'中文摘译 ⇄','tool','切换中文摘译和五栏英文原文')}</div>
    ${raw?'<div class="article">'+textCard(a[key])+'</div>':'<p>'+(phrases(i?esc(summary):highlight(summary,n.tags)))+'</p>'}</div>`).join('')}</div>`;
}
function changes(){
  return `<div class="article"><div class="info"><b>${esc(a.level)} · 提案对照</b>　${esc(a.note)}</div>
  <div class="barRow">${Object.keys(edits).map(key=>btn('source:'+key,edits[key])).join('')}</div>
  <p class="sub">按整卡复核。内容可能移到其他栏。审核修订稿由送审前文本与 fixes 合并推导，最后一栏才是评委收到的文本。</p>
  ${Object.entries(fields).map(([f,v])=>`<details class="entry" ${f==='mechanism'?'open':''}><summary>${v} · ${f}　${a.fixes[f]?'有审核建议':''}</summary>
    <details class="info"><summary>编辑器的两种措辞 · 送审选用${a.pre[f]===a.variants[f][0]?'长句':'短句'}</summary>
    ${a.variants[f].map((line,j)=>`<p class="english"><b>${j?'短句':'长句'}　</b>${esc(line)}</p>`).join('')}
    ${a.fixes[f]?'<p>审核建议　'+esc(a.fixes[f])+'</p>':''}</details>
  ${Object.entries(edits).map(([k,s])=>`<div class="entry"><strong>${s}</strong><p lang="en">${esc(a[k][f])}</p></div>`).join('')}</details>`).join('')}</div>`;
}
function voteItem(v,j,full=false){
  return `<section class="entry ${j+1===reviewed?'sel':''}"><div class="barRow">${badge('第 '+(j+1)+' 轮')} <b>${a.label}　当轮代号 ${v.letter}　排名 ${v.rank} / 5</b> ${btn('goVote:'+j,'回到此轮','tool push')}</div>
    <div class="barRow">${v.sequence.map((name,i)=>btn(name.startsWith('R')?'ref:'+name.slice(1):'source:final',v.order[i]+' · '+name,'chip '+(name===a.label?'gold':''))).join(' › ')}</div>
    <p lang="en" class="english">${esc(v.reason)}</p>
    <details><summary>查看本轮五张卡的完整评语</summary>${v.reasons.map((reason,k)=>`<p class="english"><strong>${k+1} · ${v.order[k]} / ${v.sequence[k]}　</strong>${esc(reason)}</p>`).join('')}</details>
    ${full?'<p class="sub">候选卡与四张参照卡分别以当轮随机字母显示，点击代号可查评委所见。</p>':''}</section>`;
}
function votes(){
  return `<div class="article"><h3>${a.label}　名次和 ${a.rank.reduce((x,y)=>x+y,0)}　·　池内第 ${a.arank} / 3</h3>
  <p class="sub">归档全票 · 回放位置已到第 ${reviewed} 轮。每轮仅一张候选与四张同题参照比较。字母为随机代号，R1–R4 为论文参照。点击代号查看原卡。</p>
  ${a.votes.map((v,j)=>voteItem(v,j)).join('')}</div>`;
}
function blind(){
  const models=['GPT-4.1 首轮','GPT-4.1 反序','GPT-5.4 首轮','GPT-5.4 反序'];
  const avg=arr=>arr.reduce((t,x)=>t+x,0)/arr.length;
  const rows=a.review.map((v,j)=>[models[j],...v,num(avg(v))]);
  rows.push(['四次均值',...dims.map((_,j)=>num(avg(a.review.map(v=>v[j])))),num(a.score)]);
  return `<div class="article"><h3>原稿综合分　${num(a.score)} / 5</h3><p>两种外评模型各做正反两次独立评价，五项等权。评价对象是六张原卡，不使用 Arena 的匿名改写稿。</p>
  ${grid(['盲评',...dims,'均分'],rows)}
  ${a.caveats.map((v,j)=>`<div class="entry"><b>${models[j]} · 评语</b><p class="english" lang="en">${esc(v)}</p></div>`).join('')}</div>`;
}
function protocols(){
  if(!c.final)return '';
  const f=c.final;
  const entries=Object.entries(f.scores).sort((a,b)=>b[1]-a[1]);
  return `<div class="entry"><h3>六种登记方法 · 留出均值</h3><p class="sub">图中条长为百分位。展开任一行可核对登记方式与三次测量。未入选的协议也参与排名。</p>
    ${entries.map(([pid,score])=>{
      const matching=c.cards.filter(x=>x.protocol===pid);
      const pct=entries.reduce((sum,[name,s])=>sum+(name===pid?0:score-s>1e-12?20:Math.abs(score-s)<=1e-12?10:0),0);
      return `<details class="method"><summary><span>${esc(pid)}</span><span>${matching.map(x=>x.label).join(' / ')||'未入选'}</span><span class="percent"><i style="width:${pct}%"></i></span><b>${pct}</b><span>${score.toFixed(5)}</span></summary>
        <p class="english">${esc(c.protocols[pid])}</p><p>留出实验　${f.per_seed.map(x=>'种子 '+x.seed+'　'+x.scores[pid].toFixed(5)).join('　 | 　')}</p></details>`;
    }).join('')}</div>`;
}
function measured(){
  if(!c.final)return '<div class="info">开放题只保留提案与盲评，未开展预实验和留出实验，不生成实测分。</div>';
  const f=c.final,p=c.pilot;
  const sd=(s,pid)=>s.per_seed.map(r=>r.scores[pid]?.toFixed(5)??'—');
  return `<h3>留出实测 · ${c.q===5||c.q===6?'1 − 概率均方误差':'平衡准确率'}</h3>
    <p>基线 ${f.baseline.toFixed(5)}。分母为本题六种登记方法。每种方法与另外五种比较，每胜一种加 20 点，平一种加 10 点。同协议的卡共享百分位。与基线的差值以百分点展示。</p>
    ${grid(['提案','协议','百分位','预实验','留出均值','较基线'],c.cards.map(x=>[btn('pick:'+x.index,x.label,'cellButton'),esc(x.protocol),x.percent,p.scores[x.protocol]?.toFixed(5)??'—',f.scores[x.protocol].toFixed(5),(x.delta>0?'+':'')+x.delta.toFixed(3)]))}
    ${protocols()}${[f,p].map((v,i)=>`<details class="entry" ${i===0?'open':''}><summary>${i?'预实验':'留出实验'} · 三个种子</summary>
    <p class="sub">${i?'只对 D 前两名的登记协议进行了预实验。其他卡片如有相同协议，展示相同数据。':'仅测量登记协议，不代表已验证提案中的全部主张。'}</p>
    ${grid(['卡号',...v.per_seed.map(r=>'种子 '+r.seed)],c.cards.map(x=>[x.label,...sd(v,x.protocol)]))}</details>`).join('')}`;
}
function direct(){
  return c.directWhy.map((d,j)=>`<div class="entry"><h3>${j?'IdeaSpark':'普通生成'} · 原稿直排</h3>
    <p>${c.rankings.direct[j].map(i=>c.cards[i].label).join(' ＞ ')}　|　${Object.entries(d.map).map(([k,l])=>k+'＝'+l).join('　')}</p><p class="english">${esc(d.why)}</p></div>`).join('');
}
function cardCompare(){
  function side(index){
    const x=c.cards[index],no=notes[qi][index];
    return `<div class="entry"><h3>${x.label} · ${esc(no.title)}</h3><p>${esc(no.before)}</p><b>匿名稿摘译</b><p>${esc(no.after)}</p>
      <p class="info">${esc(x.note)}</p><b>五维盲评 · ${num(x.score)}</b>
      ${dims.map((d,j)=>{const val=x.review.reduce((s,r)=>s+r[j],0)/4;return `<div class="dim"><span>${d}</span><span class="percent"><i style="width:${val*20}%"></i></span><span>${num(val)}</span></div>`}).join('')}
      <p>直排第 ${x.direct}　Arena 第 ${x.arank}　${c.final?'实测百分位 '+x.percent:'开放题'}</p>
      <details><summary>展开英文原文</summary>${textCard(x.original)}</details></div>`;
  }
  let sel=(key,chosen)=>`<select aria-label="候选${key}" id="compare${key}">${c.cards.map((x,i)=>`<option value="${i}" ${i===chosen?'selected':''}>${x.label} · ${x.index<3?'普通':'Spark'}</option>`).join('')}</select>`;
  dialog('同题对照 · '+strQ(c.q),`<div class="barRow">${sel('L',ci)} 与 ${sel('R',ci===c.choices.D?c.choices.A:c.choices.D)}</div><div class="duo"></div>`);
  const redraw=()=>{panel.querySelector('.duo').innerHTML=side(+$('#compareL').value)+side(+$('#compareR').value)};
  $('#compareL').onchange=$('#compareR').onchange=redraw;redraw();
}
function results(){
  return `<div class="article"><div class="barRow"><h3>${strQ(c.q)} 归档结果　·　${c.final?'固定题':'开放题'}</h3>${btn('versus','同题对照','tool push')}${btn('overall','五组汇总')}</div><div class="info">选题复盘　${esc(c.comment)}</div>
    ${grid(['实验组','选择方案','入选','盲评','实测百分位'],Object.entries(c.choices).map(([l,i])=>[badge(l),arms[l],btn('pick:'+i,c.cards[i].label,'cellButton'),num(c.cards[i].score),c.cards[i].percent??'—']))}
    <p class="sub">P1–P3 普通池，S1–S3 为 Spark 池。Arena 在池内按三轮名次和从低到高选择，同分采用存档中的破平结果。</p>
    ${grid(['候选','盲评','直排','三轮名次','名次和','Arena','入选组'],c.cards.map(x=>{const row=[btn('pick:'+x.index,x.label,'cellButton'),num(x.score),x.direct,x.rank.join(' / '),x.rank.reduce((s,r)=>s+r,0),x.arank,x.arms||'—'];row.sel=x.index===ci;return row}))}
    ${direct()}${measured()}</div>`;
}
const tabDefs=[['compare','copy','原稿对比'],['changes','pencil','改写过程'],['votes','vote','选票'],['blind','blind','盲评'],['results','r3','结果']];
function detail(){
  let tagRows=n.tags.map((t,i)=>btn('loss:'+i,esc(t),'tag')).join('');
  page.innerHTML=`<section id="detail" class="frame">
  <div class="boardTitle">${btn('home','◀ 返回')}${btn('cards',a.label+' ▾','badge','浏览本题 6 张卡')} ${btn('topics',esc(topicName()),'')}<span class="status">${window.portrait(active)}${badge(status())}</span></div>
  <h1>${esc(n.title)}</h1>
  <div class="tabs">${tabDefs.map(([id,s,l])=>btn('detail:'+id,icon(s,1.21)+l,'tab '+(tab===id?'active':''))).join('')}</div>
  <div class="tabBody">${({compare:comparison,changes,votes,blind,results})[tab]()}</div>
  ${tab==='compare'?`<div class="loss">${icon('glass',1.35)}${btn('loss',n.tags.length?'改写差异':'核心保留','line')}${tagRows}${btn('loss','查看分析 ›','push')}</div>`:''}
  <div class="bottomRow">${btn('switch:-1','◀ 上一张','tool','上一张',ci===0?'disabled':'')}<b>0${ci+1} / 06</b>${btn('switch:1','下一张 ▶','tool','下一张',ci===5?'disabled':'')}
  ${btn('graph',icon('r3',1.28)+'图解画布','tool push') }${btn(tab==='votes'?'detail:results':'detail:votes',icon('ticket',1.22)+(tab==='votes'?'查看结果':'查看选票'),'tool gold')}</div></section>`;
}
function sheet(title,body,action=''){
  page.innerHTML=`<section class="sheet"><div class="ribbon">${btn('home','◀ 总览')}<h2>${title}</h2>${action||'<span></span>'}</div>${body}</section>`;
}
function topics(){
  sheet('课题 · 18 题 / 108 张提案',`<div class="barRow"><input id="find" type="search" placeholder="搜索题号、主题、提案内容" aria-label="搜索课题"><select id="type" aria-label="课题类型"><option>全部</option><option>固定题</option><option>开放题</option></select>${btn('overall','五组汇总','tool gold')}</div>
  <div class="scroll"><div id="topics" class="tiles"></div></div>`,btn('playlist','整轮回放'));
  function update(){
    const word=$('#find').value.toLowerCase().trim(),t=$('#type').selectedIndex;
    $('#topics').innerHTML=cases.filter(x=>(!t||(t===1)===!!x.final)&&[strQ(x.q),x.name,x.id,x.topic,...notes[x.q-1].map(t=>t.title)].join(' ').toLowerCase().includes(word)).map(x=>btn('topic:'+(x.q-1),`<span class="line">${badge(strQ(x.q))} <b>${esc(x.name)}</b></span><span>${esc(notes[x.q-1][5].title)}</span><span class="sub">6 张提案 · 18 票 · ${x.final?'含三种子实测':'仅原稿盲评'}</span>`,'qitem '+(x===c?'sel':''))).join('')||'未找到匹配的课题。';
  }$('#find').oninput=update;$('#type').onchange=update;update();
}
function library(){
  const list=[];
  for(const cs of [c,...cases]){
    [...cs.refs,...cs.peers].forEach((paper,i)=>{
      if(!list.some(x=>x.url===paper.url))list.push({...paper,role:i<4?'背景':'参照',index:i%4+1,cs});
    });
  }
  sheet('文献库 · '+list.length+' 篇',`<div class="barRow"><input id="find" placeholder="搜索题名或摘要" type="search" aria-label="搜索文献"><select id="type" aria-label="文献筛选"><option>当前课题</option><option>全部文献</option><option>背景文献</option><option>Arena 参照</option></select></div>
  <div class="scroll"><p class="sub">摘要来自存档中的文献归纳。出处链接按需在浏览器新标签打开，回放过程无需联网。</p><div id="papers"></div></div>`,btn('home',strQ(c.q)+' · '+c.name));
  function update(){
    const s=$('#find').value.toLowerCase().trim(),t=$('#type').selectedIndex;
    $('#papers').innerHTML=list.filter(x=>([x.cs===c,true,x.role==='背景',x.role==='参照'][t])&&(x.title+x.summary).toLowerCase().includes(s)).map(p=>`<details class="entry"><summary><span class="chip">${p.cs.name.split(' · ')[0]} · ${p.role} ${p.index}</span> ${esc(p.title)}</summary><p class="english">${esc(p.summary)}</p>${paperLink(p)}${p.text?'<details><summary>参照匿名稿</summary>'+textCard(p.text)+'</details>':''}</details>`).join('')||'未找到匹配的文献。';
  }
  $('#find').oninput=update;$('#type').onchange=update;update();
}
function paperLink(p){return /^https?:\/\//.test(p.url)?`<a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">查看论文出处 ↗</a>`:''}
const desc=['普通生成与 IdeaSpark 候选撰写、审核、修订和直接排名','匿名初稿、压缩、审查和投票稿交付','对同题四张论文参照投三轮票，每轮重新分配字母','原始提案盲评、组间比较与登记协议的结果汇总'];
function team(){
  sheet('团队 · 本题角色分工',`<div class="scroll"><p class="info">角色是研究步骤的可视化映射。生成、直排与 Arena 使用 gpt-5.4-mini，外评使用 GPT-4.1、GPT-5.4。时间线按步骤重建，各并发任务的原始完成顺序可查调用日志。</p><div class="tiles">
    ${roles.map((r,i)=>btn('agent:'+i,`<span class="line">${icon('p'+i,3.35)} <b>${r}　${i===active?'◀ 当前':''}</b></span>${desc[i]}<span class="chip">${meters()[i][0]} · ${meters()[i][1]} / ${meters()[i][2]}</span>`,'qitem '+(i===active?'sel':''))).join('')}</div></div>`,btn('ledger','调用日志'));
}
function dialog(title,content){
  pause();
  panel.innerHTML=`<div class="modalTop"><h2 id="panelName">${esc(title)}</h2>${btn('close','关闭 ×')}</div><div class="modalBody">${content}</div>`;
  if(!panel.open)panel.showModal();
  panel.querySelector('.modalBody').scrollTop=0;
}
function cardsDialog(){
  dialog(strQ(c.q)+' · '+c.name+'　选择候选',`<p class="english">${esc(c.topic)}</p><div class="barRow">${btn('versus','同题对照')}${btn('detail:results','五组选择与结果','tool gold')}</div><div class="tiles">${c.cards.map((v,i)=>btn('pick:'+i,`<span class="line">${badge(v.label)}<b>${i<3?'普通生成':'IdeaSpark'}</b></span><span>${esc(notes[qi][i].title)}</span><span class="sub">原稿盲评 ${num(v.score)}　直排 #${v.direct}　Arena #${v.arank}</span>`,'qitem '+(ci===i?'sel':''))).join('')}</div>`);
}
function eventList(filter=-1){
  return events.map((ev,j)=>filter>=0&&ev.agent!==filter?'':btn('goto:'+j,`<time>${String(j+1).padStart(2,'0')}</time><span>${esc(ev.title)}</span><small>${roles[ev.agent]} ${j===step?'◀':''}</small>`,'log '+(j===step?'sel':''))).join('');
}
function source(key,field){
  dialog(a.label+'　'+edits[key],`<div class="barRow">${Object.keys(edits).map(id=>btn('source:'+id,edits[id],id===key?'tool gold':'tool')).join('')}</div><p class="sub">${esc(c.id)} / ${a.label} · ${key==='post'?'送审稿叠加审核意见推导，未经独立投票':'归档五字段原文'}</p>${textCard(a[key])}`);
  if(field&&fields[field]){
    const el=panel.querySelector('#source-'+field);
    el.classList.add('sel');el.scrollIntoView({block:'center'});
  }
}
function ledger(all=false){
  const filtered=all?cases:[c];
  const rows=filtered.flatMap(cs=>cs.ledger.map(x=>({...x,q:cs.q}))).sort((x,y)=>x.seq-y.seq);
  dialog('成功请求 · '+(all?'全局':strQ(c.q))+' · '+rows.length+' 条',`<div class="barRow">${btn('ledger','当前课题',!all?'tool gold':'tool')}${btn('ledger:all','全部课题',all?'tool gold':'tool')}<input id="filterLog" placeholder="搜索请求标签" aria-label="搜索请求标签"></div>
    <p>seq 是原始 usage.jsonl 的成功记录写入顺序。任务可能并发，记录不包含可复原的起止时间。两次失败请求未计入。</p>
    <div id="ledgerRows"></div>`);
  const refresh=()=>{const word=$('#filterLog').value.toLowerCase();$('#ledgerRows').innerHTML=grid(['seq','题号','阶段标签','模型','输入 token','输出 token'],rows.filter(r=>r.tag.toLowerCase().includes(word)).map(r=>[r.seq,strQ(r.q),esc(r.tag),esc(r.model),r.inputTokens,r.outputTokens]))};
  $('#filterLog').oninput=refresh;refresh();
}
function stageAnswer(item){
  let body;
  try{
    const answer=JSON.parse(item.content);
    const values=Object.values(answer)[0];
    const blocks=Array.isArray(values)?values:[values];
    body=blocks.map((record,j)=>`<div class="entry"><b>${item.label} · ${j+1}</b>${Object.entries(record).map(([k,v])=>`<p class="english"><strong>${esc(fields[k]||k)}　</strong>${esc(typeof v==='string'?v:JSON.stringify(v))}</p>`).join('')}</div>`).join('');
  }catch{body='<pre>'+esc(item.content)+'</pre>'}
  return `<p class="sub">存档响应　${esc(item.tag)} · 输入文献 S1–S4 为文献编号，与最终卡号分开。</p>${body}`;
}
function eventBody(){
  if(e.key==='brief')return `<h3>${esc(c.name)}</h3><p class="english">${esc(c.topic)}</p><p>普通生成和 IdeaSpark 各生成三张候选。${c.final?'固定题比较登记的分类实验。':'开放题评估新问题，未运行下游研究。'}</p>`;
  if(e.key==='refs')return [c.refs,c.peers].map((items,j)=>'<h3>'+['背景文献','评审参照'][j]+'</h3>'+items.map(x=>`<details class="entry"><summary>${esc(x.title)}</summary><p>${esc(x.summary)}</p></details>`).join('')).join('');
  if(e.key==='plain'||e.key.startsWith('spark'))return stageAnswer(e.key==='plain'?c.plain[0]:c.spark[Number(e.key.slice(5))]);
  if(e.key==='ready')return c.cards.map((v,i)=>`<div class="entry"><b>${v.label}　${esc(notes[qi][i].title)}</b><p>${esc(notes[qi][i].before)}</p></div>`).join('');
  if(e.key==='direct')return direct();
  if(e.stage===1)return `<p>${a.label} · ${esc(n.title)}　${btn('detail:changes','逐栏对比')}</p>`+textCard(a[e.key]);
  if(e.round)return voteItem(a.votes[e.round-1],e.round-1,true)+'<details><summary>本轮送审文本</summary>'+textCard(a.final)+'</details>';
  if(e.key.startsWith('review')){
    const i=Number(e.key.slice(6));
    return '<h3>原稿盲评 · '+e.title+'</h3>'+grid(['卡号',...dims],c.cards.map(x=>[x.label,...x.review[i]]))+c.cards.map(x=>`<p class="entry">${x.label} · ${esc(x.caveats[i])}</p>`).join('');
  }
  if(e.key==='pilot')return `<p>比较 Spark 在 Arena 的前两名。平分保留 D。</p>`+grid(['候选','协议','预实验均值','E'],c.rankings.arena[1].slice(0,2).map(i=>[c.cards[i].label,esc(c.cards[i].protocol),c.pilot.scores[c.cards[i].protocol].toFixed(5),c.choices.E===i?'已选':'—']));
  if(e.key==='rank'||e.key==='seal')return grid(['候选','直排','三轮名次','Arena','入选组'],c.cards.map(x=>[x.label,x.direct,x.rank.join(' · '),x.arank,x.arms.replace('E','')||'—']))+direct();
  if(e.key==='finaltest')return measured();
  return results();
}
function story(){
  sheet(strQ(c.q)+' · '+c.name+'　'+a.label,`<div class="story"><aside>${eventList()}</aside><div class="scroll"><div class="barRow">${badge(phaseNames[phase])}<h3>${esc(e.title)}</h3></div>${eventBody()}</div></div>`,btn('playlist','回放范围'));
  const selected=page.querySelector('.log.sel');
  if(selected)selected.parentElement.scrollTop=selected.offsetTop-selected.parentElement.offsetTop-selected.parentElement.clientHeight*.38;
}
function overall(){
  const row=l=>{
    const av=(cs,prop)=>cs.reduce((s,t)=>s+t.cards[t.choices[l]][prop],0)/cs.length;
    return [l,arms[l],av(cases.slice(0,12),'score').toFixed(4),av(cases.slice(0,12),'percent').toFixed(1),l==='E'?'—':av(cases.slice(12),'score').toFixed(4)];
  };
  dialog('首轮配对消融 · A–E',grid(['组','方案','固定题盲评','实测百分位','开放题盲评'],Object.keys(arms).map(row))+'<p>12 道固定题和 6 道开放题分开统计。独立盲评对象为原卡，百分位只适用于固定题。E 组额外使用预实验。六个主题重复使用两套数据，本次只作描述性比较。</p>'+btn('playlist','回放研究流程','tool gold'));
}
function replayDialog(){
  dialog('实验回放 · '+strQ(c.q)+' '+a.label,`<p>当前范围　<b>${sName[scope]}</b>　·　步骤 ${step+1} / ${events.length}　·　${speed}×</p>
    <p class="info">按研究步骤编排，方便逐步阅读。原实验存在并发，动画与停留时长为演示。每个阶段均可查原始文本或存档结果。</p>
    <div class="barRow">${btn('resume','继续播放','tool gold') }${btn('story','逐步阅读')}${btn('timeline','定位步骤')}${btn('ledger','调用日志')}</div>
    <div class="tiles">
    ${[['card','本卡从头播放','从文献输入到 '+a.label+' 的三轮投票与本题结论'],['topic','本题完整回放','依次展示 6 张卡的全部 18 票，再进入盲评和结果'],['all','整轮完整回放','从 Q01 开始连续回放 18 题、108 卡及 324 票']].map(([k,t,sub])=>btn('begin:'+k,'<b>▶ '+t+'</b><span class="sub">'+sub+'</span>','qitem')).join('')}
    </div><p class="sub">空格播放或暂停，左右方向键逐步浏览。逐步阅读显示每一阶段的原始材料，返回总览可继续观察站台动画。</p>`);
}
function settings(){
  dialog('设置与来源',`<label><input id="quiet" type="checkbox" ${still?'checked':''}>减少动画，静止显示人物与场景</label>
  <label>播放速度 <select id="rate">${speeds.map(s=>`<option ${speed===s?'selected':''} value="${s}">${s}×</option>`).join('')}</select></label>
  <div class="barRow">${btn('reset','返回 Q18 示例')}${btn('overall','五组汇总')}${btn('ledger:all','原始调用顺序')}</div>
  <div class="info">本地离线版 · PR #6 首轮 A–E　<br>18 道题 · 108 张卡 · 324 张锁定票 · 72 轮原卡盲评。不会运行模型或重新训练。只有主动点击文献出处才会访问外部页面。</div>
  <p>数据来自 Taste_Ablation_Evidence.zip 中的 trials/。英文五字段、评语、排名和分数来自存档。中文提案标题、摘译、差异标签与流程图为复盘辅助。可在对比页点击“中文摘译”切回英文原文。</p>
  <p>总览呈现的是回放位置。详情与结果可以提前查看完整存档。固定题有预实验和留出验证，开放题不显示虚构实测。</p>
  <p class="sub">冻结选择 SHA-256<br>4f1675e8430d4f4cd7d7ff3514a18d4af76f6a181777b73578af7591a458b7d6</p>`);
  $('#quiet').onchange=ev=>{still=ev.target.checked;document.body.classList.toggle('still',still);save('still',still);render()};
  $('#rate').onchange=ev=>{speed=Number(ev.target.value);save('speed',speed);transport()};
}
function closeDiagram(){
  if(diagram.hidden)return;
  cleanGraph?.();diagram.replaceChildren();diagram.hidden=true;shell.hidden=false;
  window.scrollTo(0,shell.dataset.scroll||0);
  page.querySelector('[data-do="graph"]')?.focus({preventScroll:true});
}
function openDiagram(startMode){
  shell.dataset.scroll=window.scrollY;shell.hidden=true;diagram.hidden=false;
  cleanGraph=window.showDiagram(diagram,{c,a,n,status:status(),back:closeDiagram,startMode,
    locate:(f,key)=>source(key==='final'?'final':'original',f),
    pick:(index,mode)=>{
      const key=e.key;
      cleanGraph?.();shell.hidden=false;diagram.hidden=true;
      qi=Math.floor(index/6);ci=index%6;
      jumpKey(key);view='detail';render();openDiagram(mode);
    }
  });
}
function enterLive(){
  pause();remember();cleanScene?.();cleanScene=null;
  live=window.liveStation({cases,notes,roles,fields,edits,dims,icon,btn,esc,strQ,grid,stageAnswer,dialog,
    still,quiet(value){still=value;save('still',still);document.body.classList.toggle('still',still)},
    exit(target){
      live.destroy();live=null;
      $('#transport').replaceChildren();
      if(target){
        qi=target.q-1;ci=target.ci;scope='card';view='home';
        jumpKey(target.key);
      }
      render();
    }
  });
  live.mount();
}
function act(command){
  const [op,v]=command.split(':'),i=Number(v);
  if(panel.open&&!['source','ledger','ref'].includes(op))panel.close();
  if(op==='close')return;
  if(op==='speed'){speed=speeds[(speeds.indexOf(speed)+1)%speeds.length];save('speed',speed);transport();schedule();return}
  if(op==='play'||op==='resume'){if(!['home','story','detail'].includes(view)){view='home';render()}playing?pause():start();return}
  pause();
  if(op==='prev'||op==='next'){remember();advance(op==='next'?1:-1);return}
  if(op==='live'){enterLive();return}
  if(op==='settings'){settings();return}
  if(op==='graph'){openDiagram();return}
  if(op==='raw'){remember();raw=!raw;render();return}
  if(op==='playlist'){replayDialog();return}
  if(op==='overall'){overall();return}
  if(op==='versus'){cardCompare();return}
  if(op==='ledger'){ledger(v==='all');return}
  if(op==='cards'){cardsDialog();return}
  if(op==='source'){source(v);return}
  if(op==='ref'){const r=c.peers[i-1];dialog('R'+v+'　参照匿名稿',`<h3>${esc(r.title)}</h3>${paperLink(r)}${textCard(r.text)}`);return}
  if(op==='loss'){dialog(a.label+' · '+a.level,`<p>${esc(a.note)}</p><p class="sub">文本对照。部分细节可能转移到其他栏，未验证这些变化是否导致改选。</p><div class="barRow">${btn('detail:changes','逐栏追踪')}${btn('source:original','原稿全文')}${btn('graph','打开图解','tool gold')}</div>`);return}
  if(op==='agent'){
    const m=meters()[i];
    dialog(roles[i]+' · '+strQ(c.q)+' '+a.label,`<div class="barRow">${icon('p'+i,3)}<b>${m[0]}　${m[1]} / ${m[2]}</b></div><p>${desc[i]}</p><p class="sub">点击步骤可将时间线定位到对应的记录。当前高亮为回放位置。</p>${eventList(i)}`);return
  }
  if(op==='timeline'){
    dialog('步骤导航 · '+strQ(c.q)+' '+a.label,`<div class="barRow">${btn('story','逐步阅读','tool gold')}${btn('playlist','回放范围')}${btn('ledger','实际调用日志')}</div>${eventList()}`);
    panel.querySelector('.log.sel')?.scrollIntoView({block:'center'});return
  }
  if(op==='focus'||op==='event'){
    if(op==='event'){step=i;render()}
    dialog(strQ(c.q)+'　'+a.label+'　·　'+e.title,`<div class="barRow">${btn('story','逐步阅读') }${btn('timeline','全部步骤')}</div>${eventBody()}`);return
  }
  remember();
  if(['home','topics','library','team','story'].includes(op)){view=op}
  if(op==='detail'){view='detail';tab=v}
  if(op==='goto'){step=i;if(view!=='story')view='home'}
  if(op==='reset'){view='home';qi=17;ci=5;scope='card';raw=false;jumpKey('vote2')}
  if(op==='stage'){view='home';step=events.findIndex(it=>it.stage===i&&(it.ix==null||it.ix===ci))}
  if(op==='case'||op==='topic'){qi=op==='case'?(qi+i+18)%18:i;ci=5;scope='card';view='home';step=0}
  if(op==='pick'||op==='switch'){
    ci=op==='pick'?i:ci+i;
    if(view==='topics')view='home';
    jumpKey(e.key);
  }
  if(op==='goVote'){jumpKey('vote'+(i+1));view='home'}
  if(op==='begin'){
    scope=v;if(scope==='all'){qi=0;ci=0}
    step=0;view=view==='story'?'story':'home';render();start();return
  }
  render();
}
document.addEventListener('click',ev=>{
  if(live){live.click(ev);return}
  const b=ev.target.closest('button[data-do]');
  if(b&&!b.disabled)act(b.dataset.do);
  if(ev.target===panel){
    const r=panel.getBoundingClientRect();
    if(ev.clientX<r.left||ev.clientX>r.right||ev.clientY<r.top||ev.clientY>r.bottom)panel.close();
  }
});
document.addEventListener('keydown',ev=>{
  if(live){live.key(ev);return}
  if(panel.open||ev.target.closest('input:not([type=range]),select,textarea')||ev.altKey||ev.ctrlKey||ev.metaKey)return;
  if(!diagram.hidden){if(ev.key==='Escape'){ev.preventDefault();closeDiagram()}return}
  if(ev.key==='Escape'&&view!=='home')act('home');
  if(ev.code==='Space'&&(!ev.target.closest('button')||ev.target.closest('#transport'))){ev.preventDefault();act('play')}
  if(ev.key==='ArrowLeft'||ev.key==='ArrowRight'){ev.preventDefault();act(ev.key==='ArrowLeft'?'prev':'next')}
});
document.addEventListener('visibilitychange',()=>{if(document.hidden&&playing)pause();live?.visibility()});
const saved=read('resume',null);
if(Array.isArray(saved)&&cases[saved[0]]?.cards[saved[1]]&&Number.isInteger(saved[2])&&Object.hasOwn(sName,saved[3]))[qi,ci,step,scope]=saved;
else jumpKey('vote2');
document.body.classList.toggle('still',still);
render();
if(window.hasLocalJournal())enterLive();
})();
