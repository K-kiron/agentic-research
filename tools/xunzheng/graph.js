(() => {
  'use strict';
  const fields = {problem:'问题', gap:'缺口', insight:'思路', mechanism:'机制', why:'依据与决策'};
  const domains = {active:'主动学习',label_noise:'标签噪声',imbalance:'类别不平衡',calibration:'概率校准',missing:'缺失值',feature:'特征选择'};
  const pix = {
    flow:'<path d="M15 12v6M6 25v-7h19v7" fill="none"/><path d="M10 3h11v10H10zM1 21h11v9H1zM20 21h11v9H20z" fill="#ffe896"/>',
    db:'<path fill="#9ecfff" d="M4 6v20q12 9 24 0V6Z"/><path fill="#effbff" d="M6 8h5v19H6z" stroke="none"/><ellipse fill="#c7e8ff" cx="16" cy="6" rx="12" ry="5"/><path d="M4 14q12 9 24 0M4 20q12 9 24 0" fill="none"/>',
    school:'<path fill="#28528f" d="M7 14v9l9 4 9-4v-9Z"/><path fill="#497acc" d="m1 12 15-7 15 7-15 7Z"/><path fill="none" stroke="#ffbd19" d="m16 12 11 4v8"/><path fill="#ffbc0c" d="M25 22h4v5h-4Z"/>',
    chart:'<path fill="#397acf" d="M1 2h30v7H1Z"/><path fill="#80b5ff" d="M1 13h22v7H1Z"/><path fill="#badbff" d="M1 24h15v6H1Z"/>',
    lens:'<circle cx="19" cy="12" r="10" fill="#ffca18"/><circle cx="19" cy="12" r="6" fill="#fffcef"/><path fill="#ed9821" d="m11 18 3 3L5 31l-4-4Z"/>',
    ticket:'<path fill="#fff7c7" d="m1 16 24-11 2 5-1 3 4 2 1 3-24 11-2-5 1-3-3-1Z"/><path fill="none" stroke="#d46f06" d="m10 18 13-6M12 22l12-6"/>',
    select:'<path d="M1 5h30v2L18 26h-4L1 7Z" fill="#ffbb13"/><path stroke="#fff89d" d="M4 7h24"/>'
  };
  function el(tag,cls,txt) {
    const x=document.createElement(tag);
    if(cls) x.className='gv-'+cls;
    if(txt!=null) x.textContent=String(txt);
    return x;
  }
  function btn(cls,label,fn,title=label) {
    const b=el('button',cls,label);
    b.type='button';
    if(title){ b.title=title; b.setAttribute('aria-label',title); }
    if(fn)b.addEventListener('click',fn);
    return b;
  }
  function sv(tag,attrs) {
    const x=document.createElementNS('http://www.w3.org/2000/svg',tag);
    for(const [k,v] of Object.entries(attrs)) x.setAttribute(k,v);
    return x;
  }
  function icon(key){
    const s=sv('svg',{viewBox:'0 0 32 32','aria-hidden':true,stroke:'#09162b','stroke-width':1.6,'stroke-linejoin':'round'});
    s.innerHTML=pix[key]; // Static artwork only.
    return s;
  }
  const clamp=(v,lo,hi)=>Math.max(lo,Math.min(v,hi));

  window.showDiagram=function(host,{c,a,n,status,back,locate,pick,startMode='compare'}){
    let W,H,vertical;
    let mode=startMode, overview=false, inset=false, active, nodes, wires, shapes, initial;
    let scale=1, zoom=1, tx=0, ty=0, pan, lastPoint, skip=false;
    const special=Number(c.q)===18 && a.label==='S3';
    const domain=Object.keys(domains).find(k=>(c.id||'').startsWith(k+'_'));
    const name=c.q<=12&&c.name?c.name:domains[domain]||c.name||'研究提案';
    const root=el('section'); root.className='graph-view';
    const head=el('header','head'), bar=el('div','tools'), area=el('div','area'), foot=el('footer','foot');
    const legend=el('div','legend'), canvas=el('div','canvas'), world=el('div','world');
    const nav=el('div','nav'), map=el('div','map'), pop=el('aside','pop');
    const title=el('h2','title'), badge=el('span','hint'), modes=el('div','modes');
    const flow=btn('btn','全流程',()=>{overview=!overview; render();});
    const exit=btn('btn','◀  返回',()=>back());
    const less=btn('btn','−',()=>{
      inset=!inset; root.classList.toggle('gv-solo',inset);
      less.textContent=inset?'＋':'−'; less.title=inset?'显示工具和说明':'折叠工具和说明';
      less.setAttribute('aria-label',less.title);
      if(inset)close();
    },'折叠工具和说明');
    const avatar=el('div','avatar');
    if(typeof window.portrait==='function'){
      const art=window.portrait(status.includes('复盘')?3:status.includes('生成')?0:status.includes('改写')?1:2);
      if(art instanceof Node) avatar.append(art);
      else if(typeof art==='string') avatar.innerHTML=art; // Trusted fixed local avatar, no trial data.
    }
    const q=el('div','subject',n.title||name);
    const pager=el('div','pager'), menu=el('select','menu');
    const pos=(c.q-1)*6+c.cards.indexOf(a);
    const previous=btn('btn','◀',()=>pick(pos-1,mode),'上一张提案图');
    const next=btn('btn','▶',()=>pick(pos+1,mode),'下一张提案图');
    previous.disabled=pos===0; next.disabled=pos===window.TRIALS.length*6-1;
    const chip=el('label','chip','Q'+String(c.q).padStart(2,'0')+' '+a.label+' ▾');
    menu.setAttribute('aria-label','跳转到任意提案图');
    if(pick)for(const [ix,t] of window.TRIALS.entries()){
      const group=el('optgroup');group.label='Q'+String(t.q).padStart(2,'0')+' · '+t.name;
      for(const [j,card] of t.cards.entries()){
        const option=el('option',null,card.label+'  '+window.NOTES[ix][j].title);
        option.value=ix*6+j;group.append(option);
      }
      menu.append(group);
    }
    if(!pick){previous.hidden=true;next.hidden=true;chip.textContent=chip.textContent.replace(' ▾','');}
    menu.value=pos;menu.onchange=()=>pick(Number(menu.value),mode);
    if(pick)chip.append(menu);
    chip.title=pick?'跳转到任意提案图':'实时模拟 · 当前提案';pager.append(previous,chip,next);
    q.title=n.title+' · '+(c.topic||name);
    head.append(exit,pager,q,el('i','div'),avatar,el('b','status',status),less);
    const toggles={};
    for(const [id,label] of [['original','原稿'],['final','匿名稿'],['compare','对比']]){
      const b=btn('btn',label,()=>{ if(mode!==id){mode=id;render();} });
      toggles[id]=b; modes.append(b);
    }
    bar.append(icon('flow'),title,el('i','div'),badge,flow,modes);
    const pct=btn('btn','100%',()=>fit(),'重置缩放');
    const minus=btn('btn','−',()=>magnify(1/1.2),'缩小'), plus=btn('btn','＋',()=>magnify(1.2),'放大');
    nav.append(minus,pct,plus,el('i','div'),btn('btn','适应画布',fit));
    canvas.tabIndex=0;canvas.setAttribute('aria-label','流程画布。拖动平移，滚轮或加减键缩放，方向键平移，Home 键适应画布。');
    canvas.append(world); area.append(canvas,legend,nav,map,pop);
    const lens=btn('desc','',()=>showInfo(),'展开当前节点说明');
    const what=el('strong','what'), why=el('span','why');
    lens.append(icon('lens'),what,el('i','div'),why);
    const jump=btn('btn','定位原文',()=>{ if(overview)showInfo();else locate(sourceField(active,version()),version()); });
    foot.append(lens,jump);
    pop.hidden=true;
    root.append(head,bar,area,foot);
    host.replaceChildren(root);
    const version=()=>mode==='compare'?(active.ver||'original'):mode;
    const sourceField=(item,version)=>item.refs?item.refs[version]:(item.field||'mechanism');
    function close(){pop.hidden=true;pop.replaceChildren();lens.setAttribute('aria-expanded','false');}
    function markTerms(content){
      const lines=[...content.querySelectorAll('p[lang=en]')];
      if(lines.length!==2)return;
      const parts=lines.map(line=>line.textContent.split(/(\b[a-z0-9]+(?:[.'-][a-z0-9]+)*%?)/ig));
      const words=parts.map(chunks=>new Set(chunks.filter((_,j)=>j%2).map(x=>x.toLowerCase())));
      const changed=parts.map((chunks,i)=>chunks.map((x,j)=>j%2&&!words[1-i].has(x.toLowerCase())));
      if(!changed.flat().some(Boolean))return;
      const button=btn('btn','标出不同用词',()=>{
        const on=button.getAttribute('aria-pressed')!=='true';
        button.setAttribute('aria-pressed',String(on));
        for(const [i,line] of lines.entries()){
          line.replaceChildren(...parts[i].map((x,j)=>on&&changed[i][j]?el('mark',null,x):x));
        }
      });
      button.setAttribute('aria-pressed','false');
      const row=el('div','terms');
      row.append(button,el('span',null,'仅标出另一栏未出现的英文词和数字，含义请结合上下文判断。'));
      content.after(row);
      if(changed.flat().filter(Boolean).length<=.65*(words[0].size+words[1].size))button.click();
    }
    function showInfo(){
      if(!pop.hidden){close();return;}
      pop.hidden=false; lens.setAttribute('aria-expanded','true');
      const x=btn('btn','×',()=>{close();lens.focus();},'关闭说明');
      pop.append(x,el('h3',null,active.title));
      if(active.kind!=='science'||(mode==='compare'&&!active.pair))pop.append(el('p',null,active.desc));
      if(!overview){
        const row=el('div','fields');
        const content=el('div','texts');
        const update=k=>{
          pop.querySelector('.gv-terms')?.remove();
          content.replaceChildren();
          for(const b of row.children) b.setAttribute('aria-pressed',String(b.dataset.key===k));
          for(const [id,label] of [['original','原稿'],['final','匿名稿']]){
            if(mode!=='compare'&&mode!==id)continue;
            const part=el('div','part');
            const field=k==='node'?sourceField(active,id):k;
            if(field){
              const text=el('p',null,a[id][field]);text.lang='en';
              part.append(btn('btn',label+' · '+fields[field]+' ↗',()=>locate(field,id),'定位'+label+'的'+fields[field]),text);
            }else{
              part.append(el('b',null,label),el('p',null,'未找到这项内容的明确表述。可切换上方五个字段核对全文。'));
            }
            content.append(part);
          }
          if(mode==='compare')markTerms(content);
        };
        const current=btn('btn','节点对应原文',()=>update('node'));current.dataset.key='node';row.append(current);
        for(const [k,label] of Object.entries(fields)){
          const b=btn('btn',label,()=>update(k)); b.dataset.key=k; row.append(b);
        }
        pop.append(row,content);
        update('node');
        if(a.note)pop.append(el('p','audit','整卡复核 · '+a.note));
      }else if(active.extra)pop.append(el('p',null,active.extra));
      x.focus({preventScroll:true});
    }
    function node(id,x,y,w,h,title,desc,opts={}){
      nodes.push({id,x,y,w,h,title,desc,...opts});
    }
    function link(from,to,mid){
      const a=nodes.find(v=>v.id===from), b=nodes.find(v=>v.id===to);
      const start=a.x+a.w, y1=a.y+a.h/2, y2=b.y+b.h/2;
      const m=mid??(start+b.x)/2;
      wires.push('M'+start+' '+y1+'H'+m+'V'+y2+'H'+b.x);
    }
    function custom(){
      const isFinal=mode==='final', diff=mode==='compare';
      const off=isFinal?194:0;
      const common={refs:{original:'insight',final:'mechanism'}};
      const absent={refs:{original:'insight',final:null}};
      if(!isFinal){
        shapes.push([385,74,352,351,diff]);
        node('fixed',450,43,222,52,'固定分类器',diff?'只改变训练方式，避免分类器不同干扰比较。匿名稿没有明确固定分类器。':'只改变训练方式，避免分类器不同干扰比较。',{...absent,kind:'group'});
      }
      node('pool',42+off,197,292,108,'同一候选池','两种训练方式从同一批候选样本中选择下一个标注对象。',{...common,icon:'db'});
      node('sup',417+off,116,291,103,'监督训练','在监督训练下得到候选样本的查询排序。',{...common,icon:'school'});
      node('semi',417+off,284,291,103,'半监督训练','考察加入未标注数据后，查询排序是否发生变化。',{...common,icon:'school'});
      node('sort',806+off,197,324,108,'比较查询排序','比较两种训练方式下的样本顺序，区分排序变化和置信度变化。',{...common,icon:'chart'});
      link('pool','sup',365+off);link('pool','semi',365+off);link('sup','sort',759+off);link('semi','sort',759+off);
      if(!isFinal){
        node('rank',1222,108,300,110,'秩相关性','用于判断两种训练方式的查询排序是否一致。',{...absent,missing:diff});
        node('eff',1222,284,300,106,'下游标签效率','用于检查查询策略在同一标注预算下能带来多少下游收益。',{...absent,missing:diff});
        link('sort','rank',1172);link('sort','eff',1172);
      }
      initial=isFinal?'sort':'rank';
    }
    const criticalNotes={
      '2P2':'5 个近邻中，3 个反对就满足多数，原稿要求至少 4 个。',
      '5P3':'两版指向不同的偏差来源，基线模型变成了逻辑再校准器。',
      '12P1':'从本题尚需验证，扩大为过去没有与随机采样比较。',
      '12P3':'本题收益未明，被改写成前人没有测试过密度加权。',
      '16S1':'相对掩码组还有增益，变成掩码组本身有收益。'
    };
    const labels={same:'保留',changed:'表述变化',critical:'含义变化',missing:'未写明',added:'新增'};
    function article(){
      const cols=window.proposalFlow(c,a,mode);
      const diff=mode==='compare', all=cols.flat(), maxRows=Math.max(...cols.map(col=>col.length));
      if(diff){
        for(const [type,label] of Object.entries(labels)){
          const count=all.filter(item=>item.type===type).length;
          if(count)legend.append(el('span','key gv-'+type,label+' '+count));
        }
      }else legend.append(el('span',null,(mode==='original'?'原稿':'匿名稿')+' · 研究设想　点选步骤查看原文'));
      const gap=vertical?60:64, edge=10;
      const stepH=vertical?180:182;
      W=vertical?(maxRows===3?864:740):1560;
      H=vertical?cols.length*(stepH+gap)-gap+2*edge:maxRows===3?550:450;
      const dx=(W-2*edge+gap)/cols.length;
      const first=cols.findIndex(col=>col[0].fork>=0);
      const last=first>0?cols.findIndex(col=>col[0].stage===cols[first][0].fork&&col.length>1):-1;
      const layout=cols.map((col,i)=>{
        const slots=i>=first&&i<last?cols[last].length:col.length;
        const width=vertical?Math.min(556,(W-2*edge+22)/slots-22):dx-gap;
        const dy=vertical?stepH:Math.min(232,H/col.length);
        return col.map((item,j)=>{
          const {original,final,type,id}=item;
          const pair=diff&&(type==='changed'||type==='critical');
          const text=(mode==='final'?final:original||final).text;
          const title=pair?original.text+' → '+final.text:text;
          const note=type==='missing'?'匿名稿未明确写出「'+text+'」。':
            type==='added'?'仅匿名稿明确写出「'+text+'」。':
            type==='same'?'两版均提及「'+text+'」。':
            type==='critical'?'研究含义有变化。'+a.note:
            '原稿「'+original.text+'」→ 匿名稿「'+final.text+'」。';
          const refs={original:original?.field,final:final?.field};
          const desc=diff?note:(mode==='original'?'原稿':'匿名稿')+' · '+fields[refs[mode]]+'　'+a[mode][refs[mode]];
          const h=Math.min(dy-(vertical?0:20),pair?184:143);
          const x=vertical?(W-width)/2+(j-(col.length-1)/2)*(width+22):edge+i*dx;
          const y=vertical?edge+i*(stepH+gap)+(stepH-h)/2:(H-h)/2+(j-(col.length-1)/2)*dy;
          const mark=i===0?'db':i===cols.length-1?'chart':col.length>1?'school':'lens';
          node(id,x,y,width,h,title,desc,{kind:'science',refs,ver:original?'original':'final',
            type:diff?type:'same',missing:diff&&type==='missing',pair:pair?item:null,mark});
          return nodes.at(-1);
        });
      });
      // A control must not pass through a treatment-only operation, e.g.,
      // the unmodified baseline never needs to compute a five-neighbor vote.
      if(last>first){
        const anchor=layout[last][0];
        for(let j=first;j<last;j++){
          const v=layout[j][0];
          if(vertical)v.x=anchor.x+(anchor.w-v.w)/2;
          else v.y=anchor.y+(anchor.h-v.h)/2;
        }
      }
      // One split or join per boundary. Siblings are parallel checks or branches.
      for(let i=1;i<layout.length;i++){
        const left=layout[i-1];
        let right=layout[i];
        if(last>first){
          if(i===first)right=right.concat(layout[last].slice(1));
          if(i===last)right=right.slice(0,1);
        }
        const along=(v,end)=>vertical?v.y+(end?v.h:0):v.x+(end?v.w:0);
        const across=v=>vertical?v.x+v.w/2:v.y+v.h/2;
        const line=(u,v,a,b,head=false)=>{
          const d=vertical?'M'+v+' '+u+'L'+b+' '+a:'M'+u+' '+v+'L'+a+' '+b;
          wires.push({d,head});
        };
        const points=left.concat(right).map(across);
        const mid=(Math.max(...left.map(v=>along(v,true)))+Math.min(...right.map(v=>along(v,false))))/2;
        for(const v of left)line(along(v,true),across(v),mid,across(v));
        if(Math.min(...points)!==Math.max(...points))line(mid,Math.min(...points),mid,Math.max(...points));
        for(const v of right)line(mid,across(v),along(v,false),across(v),true);
      }
      initial=(nodes.find(v=>v.type==='critical')||nodes.find(v=>v.missing)||
        nodes.find(v=>v.type!=='same')||nodes[0]).id;
    }
    function scienceLabel(item,inner){
      const unit=s=>[...s].reduce((sum,ch)=>sum+(ch.charCodeAt(0)>255?1:.57),0);
      const label=(cls,s,max)=>{
        const text=el('strong',cls,s);
        const limit=item.w-29;
        const len=unit(s);
        const size=len*max<=limit?max:len*(max-4)<=limit?Math.floor(limit/len):
          Math.min(max,Math.floor(limit*1.8/len));
        text.style.fontSize=size+'px';
        inner.append(text);
      };
      if(item.pair){
        const max=item.h<170?26:29;
        label('old',item.pair.original.text,max);
        inner.append(el('span','to','▼'));
        label('new',item.pair.final.text,max);
      }else{
        if(item.type==='missing'||item.type==='added'){
          inner.append(el('span','flag',item.missing?'−  未写明':'＋  新增'));
        }else inner.append(icon(item.mark));
        label('single',item.title,32);
      }
    }
    function trial(){
      node('start',12,166,210,168,'18 个任务','6 个主题，每个主题有 2 个固定任务与 1 个开放问题。',{body:'12 固定\n6 开放',extra:'每个主题提供 4 篇背景摘要，另留 4 篇已发表论文供 Arena 比较。固定任务从 6 个已登记方法中选 3 个，开放题不提供方法菜单。'});
      node('authors',282,133,250,234,'生成候选池','两种写法各提交 3 张提案，生成器都能看到同一份背景材料。',{body:'普通提示 3 张\nIdeaSpark 3 张',extra:'普通提示一次生成三张卡。IdeaSpark 依次梳理文献、诊断缺口、选择方案、检查重合、批评、修订和复查。两条路径的推理成本不同。'});
      node('direct',607,17,286,126,'A / B · 直接排名','每个池分别打乱三张匿名原卡，根据原题直接选一张。',{body:'A 普通  ·  B Spark',extra:'每次看到一个池的三张提案。评选关注研究价值、新颖性、实用性和可行性。'});
      node('arena',607,187,286,126,'C / D · Arena','每张改写卡和同一组四篇论文进行三轮盲排，再按名次和分别在两池内选优。',{body:'C 普通  ·  D Spark',extra:'匿名编辑、长度平衡与身份线索检查后，每张候选卡单独与参照比较。同一模型投三票，名次和越小越好，同分按预设随机规则处理。'});
      node('rate',607,357,286,126,'独立盲评分','两种评审模型各看一次随机排列和一次逆序，给全部六张匿名原卡评分。',{body:'6 张原卡 · 5 项指标',extra:'重要性、新颖性、非显然性、信息增益和可行性各 1–5 分，等权平均。评审看不到生成路径、选中结果或实测表现。盲评分不参与选题。'});
      node('freeze',956,125,217,250,'冻结记录','先锁定 A–D 的选择及盲评分，之后才运行小试。',{body:'保留全部提案\n及评审记录',extra:'18 个任务共 108 张提案、324 轮 Arena 投票。6 个开放问题的比较到此结束，没有小试或留出数据上的实测结果。'});
      node('pilot',1251,40,286,175,'E · 小试复选','仅固定任务使用 D 路径前两名的小试成绩，平局沿用 D。',{body:'仅 12 个固定任务',extra:'比较的是登记方法的小试收益。额外证据与额外计算都可能影响选择，不能把 E 的效果单独归因于 Arena。'});
      node('hold',1251,298,286,168,'留出评估','所有小试选择锁定后，用独立留出样本评估登记方法与任务基线。',{body:'六种方法 + 基线',extra:'比较选中方法在六个登记方法中的百分位和是否超过该任务的基线。结果针对登记实现，不能验证提案中的所有研究主张。'});
      link('start','authors');
      for(const k of ['direct','arena','rate']){link('authors',k);link(k,'freeze');}
      link('freeze','pilot');wires.push('M1394 215V298');initial='authors';
    }

    function upright(){
      wires=[];shapes=[];
      function move(id,x,y,w,h){const item=nodes.find(v=>v.id===id);if(item)Object.assign(item,{x,y,w,h});}
      function down(from,to,mid){
        const a=nodes.find(v=>v.id===from), b=nodes.find(v=>v.id===to);
        const start=a.y+a.h, x1=a.x+a.w/2, x2=b.x+b.w/2;
        const m=mid??(start+b.y)/2;
        wires.push('M'+x1+' '+start+'V'+m+'H'+x2+'V'+b.y);
      }
      if(overview){
        W=820; H=1120;
        move('start',42,35,298,139);move('authors',440,10,336,189);
        link('start','authors');
        ['direct','arena','rate'].forEach((id,i)=>move(id,5+i*273,302,260,158));
        move('freeze',240,562,340,150);
        for(const k of ['direct','arena','rate']){down('authors',k,250);down(k,'freeze');}
        move('pilot',240,777,340,130);move('hold',240,975,340,130);
        down('freeze','pilot');down('pilot','hold');
      }else if(special){
        W=740;H=mode==='final'?690:948;
        move('pool',202,32,336,114);
        move('sup',50,296,300,104);move('semi',390,296,300,104);
        if(mode!=='final'){
          shapes.push([19,223,702,217,mode==='compare']);
          move('fixed',257,200,226,51);
        }
        move('sort',193,532,354,118);
        for(const k of ['sup','semi']){down('pool',k,175);down(k,'sort',485);}
        if(mode!=='final'){
          move('rank',37,793,305,112);move('eff',398,793,305,112);
          down('sort','rank');down('sort','eff');
        }
      }
    }
    function isUpright(){
      return canvas.clientWidth>0&&canvas.clientHeight>canvas.clientWidth*.86;
    }
    function select(item){
      active=item;
      for(const v of nodes) v.button.setAttribute('aria-pressed',String(v===item));
      what.textContent=item.title;why.textContent=item.desc;
      if(item.kind==='science'&&mode==='compare'){
        what.textContent=labels[item.type]+' · 查看原文';
        why.textContent=item.type==='critical'?criticalNotes[c.q+a.label]||item.title:item.title;
      }
      lens.title='展开说明 · '+item.desc;
      if(map.firstChild)for(const r of map.querySelectorAll('rect[data-id]'))r.setAttribute('fill',r.dataset.id===item.id?'#ffdd76':'#fcfffc');
      jump.replaceChildren(icon('ticket'),el('span',null,overview?'展开步骤':'定位原文'));
      jump.title=overview?'展开步骤':'定位'+(version()==='original'?'原稿':'匿名稿')+' · '+fields[sourceField(item,version())];
      jump.setAttribute('aria-label',jump.title);
      jump.classList.add('gv-gold');
    }
    function render(){
      const prior=active?.id;
      close(); world.replaceChildren();legend.replaceChildren();map.replaceChildren();
      nodes=[];wires=[];shapes=[];
      root.classList.toggle('gv-bigflow',overview);
      W=1560;H=500;vertical=isUpright();
      root.classList.toggle('gv-proposal',!overview&&!special);
      title.textContent=overview?'消融实验流程':'实验流程图';
      badge.textContent=overview?'根据首轮记录绘制':special||mode!=='compare'?'根据提案绘制':'上为原稿 · 下为匿名稿';
      flow.textContent=overview?'◀ 提案图':'全流程';
      flow.title=overview?'查看当前提案':'展开本轮 A–E 实验流程';
      flow.setAttribute('aria-label',flow.title);
      modes.hidden=overview;
      for(const id in toggles)toggles[id].setAttribute('aria-pressed',String(mode===id));
      if(overview){
        legend.append(el('span',null,'A–D 选题与盲评分并行，小试只用于 E。点击节点查看细节。'));
        trial();
      }else if(special){
        if(mode==='compare'){
          legend.append(el('i','solid'),el('span',null,'保留'),el('i','dash'),el('span',null,'匿名稿未提及'));
        }else legend.append(el('span',null,mode==='original'?'原稿 · 实验设想':'匿名稿 · 未列明具体度量'));
        custom();
      }else article();
      if(vertical&&(overview||special))upright();
      root.classList.toggle('gv-upright',vertical);
      Object.assign(world.style,{width:W+'px',height:H+'px'});
      const svg=sv('svg',{viewBox:'0 0 '+W+' '+H,'aria-hidden':true,class:'gv-links'});
      const mini=sv('svg',{viewBox:'-76 -47 '+(W+152)+' '+(H+94),'aria-hidden':true});
      const defs=sv('defs',{}), marker=sv('marker',{id:'gv-arrow',markerWidth:18,markerHeight:26,refX:17,refY:13,orient:'auto',markerUnits:'userSpaceOnUse'});
      marker.append(sv('path',{d:'M0 0L18 13L0 26Z',fill:'#071839'}));
      defs.append(marker);svg.append(defs);
      for(const [x,y,width,height,dash] of shapes){
        const rect=sv('rect',{x,y,width,height,rx:14,fill:'none',stroke:dash?'#e37a04':'#007884','stroke-width':5,'stroke-dasharray':dash?'13 8':'none'});
        svg.append(rect);mini.append(sv('rect',{x,y,width,height,fill:'none',stroke:dash?'#df860e':'#007884','stroke-width':12}));
      }
      for(const wire of wires){
        const {d,head}=typeof wire==='string'?{d:wire,head:true}:wire;
        svg.append(sv('path',{d,fill:'none',stroke:'#071839','stroke-width':5,'stroke-linecap':'square','marker-end':head?'url(#gv-arrow)':'none'}));
        mini.append(sv('path',{d,fill:'none',stroke:'#071839','stroke-width':15}));
      }
      world.append(svg);
      for(const item of nodes){
        const b=btn('node','',()=>{
          if(skip)return;
          if(active===item)showInfo();else{close();select(item);}
        },item.title+' · '+item.desc);
        item.button=b;
        Object.assign(b.style,{left:item.x+'px',top:item.y+'px',width:item.w+'px',height:item.h+'px'});
        if(item.kind)b.classList.add('gv-'+item.kind);
        if(item.missing)b.classList.add('gv-missing');
        const inner=el('div','inner');
        if(item.icon)inner.append(icon(item.icon));
        if(item.kind==='science'){
          b.dataset.step=item.id;b.dataset.type=item.type;
          b.classList.add('gv-'+item.type);
          if(item.pair)b.classList.add('gv-pair');
          scienceLabel(item,inner);
        }else inner.append(el('strong',null,item.title));
        if(item.body){
          b.classList.add('gv-long');
          const copy=el('span','copy',item.body);
          inner.append(copy);
          const estimate=String(item.body).length;
          inner.style.setProperty('--gv-copy',overview?'23px':(estimate>64?'20px':estimate>59?'23px':estimate>42?'25px':'29px'));
        }
        b.append(inner);
        if(item.kind!=='group') b.append(icon('select'));
        b.addEventListener('focus',()=>{
          if(pan||zoom<=1)return;
          const x=tx+item.x*scale,y=ty+item.y*scale;
          if(x<0||x+item.w*scale>canvas.clientWidth||y<0||y+item.h*scale>canvas.clientHeight){
            tx=canvas.clientWidth/2-(item.x+item.w/2)*scale;
            ty=canvas.clientHeight/2-(item.y+item.h/2)*scale;
            draw();
          }
        });
        world.append(b);
        if(item.kind!=='group')mini.append(sv('rect',{x:item.x,y:item.y,width:item.w,height:item.h,'data-id':item.id,fill:'white',stroke:({changed:'#3971bc',critical:'#c53737',missing:'#df7807',added:'#823ab3'})[item.type]||'#006674','stroke-width':15}));
      }
      map.append(mini);
      mini.append(sv('rect',{class:'gv-window',fill:'#05ddbb0c',stroke:'#00cec6','stroke-width':18}));
      map.title='在缩略图中定位';
      select(nodes.find(v=>v.id===prior)||nodes.find(v=>v.id===initial));
      fit();
    }
    function bounds(){
      const top=legend.offsetTop+legend.offsetHeight+8;
      const bottom=Math.min(nav.offsetTop,map.offsetTop)-15;
      return {top,bottom};
    }
    function updateFit(){
      const w=canvas.clientWidth, h=canvas.clientHeight;
      if(!overview&&!special){
        const {top,bottom}=bounds();
        return Math.max(.01,Math.min((w-16)/W,(bottom-top)/H));
      }
      let usable=h-Math.min(124,h*.25);
      if(!vertical){
        const reserve=Math.max(0,h-map.offsetTop+9);
        const top=Math.max(0,legend.offsetTop+legend.offsetHeight);
        usable=Math.min(usable,(h-top-reserve)*H/(overview?471:435));
      }
      return Math.max(.01,Math.min((w-18)/W,usable/H));
    }
    function draw(){
      const w=canvas.clientWidth,h=canvas.clientHeight;
      tx=clamp(tx,Math.min(w/2-W*scale,-0.1*w),Math.max(w/2,w-W*scale+0.1*w));
      ty=clamp(ty,Math.min(h/2-H*scale,-0.1*h),Math.max(h/2,h-H*scale+0.1*h));
      world.style.transform='translate('+tx+'px,'+ty+'px) scale('+scale+')';
      const view=map.querySelector('.gv-window');
      const left=clamp(-tx/scale,-45,W),top=clamp(-ty/scale,-25,H);
      const right=clamp((w-tx)/scale,0,W+45),bottom=clamp((h-ty)/scale,0,H+25);
      for(const [k,v] of Object.entries({x:left,y:top,width:right-left,height:bottom-top}))view?.setAttribute(k,v);
      pct.textContent=Math.round(zoom*100)+'%';
      minus.disabled=zoom<=.45;plus.disabled=zoom>=6;
    }
    function fit(){
      zoom=1;scale=updateFit();
      tx=(canvas.clientWidth-W*scale)/2;ty=(canvas.clientHeight-H*scale)/2-3;
      if(!overview&&!special){
        const {top,bottom}=bounds();ty=(top+bottom-H*scale)/2;
      }else if(!vertical)ty=Math.min(ty,map.offsetTop-17-(overview?468:426)*scale);
      draw();
    }
    function magnify(factor,x=canvas.clientWidth/2,y=canvas.clientHeight/2){
      const old=scale;zoom=clamp(zoom*factor,.45,6);scale=updateFit()*zoom;
      tx=x-(x-tx)*scale/old;ty=y-(y-ty)*scale/old;draw();
    }
    canvas.addEventListener('wheel',e=>{
      e.preventDefault();
      const box=canvas.getBoundingClientRect();
      magnify(Math.exp(clamp(-e.deltaY*.002,-.35,.35)),(e.clientX-box.left)*canvas.clientWidth/box.width,(e.clientY-box.top)*canvas.clientHeight/box.height);
    },{passive:false});
    canvas.addEventListener('pointerdown',e=>{
      if(!e.isPrimary||e.button!==0)return;
      skip=false;
      const rect=canvas.getBoundingClientRect();
      pan={id:e.pointerId,x:e.clientX,y:e.clientY,tx,ty,ratio:canvas.clientWidth/rect.width};
    });
    canvas.addEventListener('pointermove',e=>{
      if(!pan||e.pointerId!==pan.id)return;
      const dx=e.clientX-pan.x,dy=e.clientY-pan.y;
      if(!skip&&Math.hypot(dx,dy)<5)return;
      if(!skip){canvas.setPointerCapture(e.pointerId);canvas.classList.add('gv-drag');}
      skip=true;
      tx=pan.tx+dx*pan.ratio;ty=pan.ty+dy*pan.ratio;draw();
    });
    const endPan=e=>{
      if(!pan||pan.id!==e.pointerId)return;
      pan=null;canvas.classList.remove('gv-drag');
      if(skip)setTimeout(()=>{skip=false;},0);
    };
    for(const ev of ['pointerup','pointercancel','lostpointercapture'])canvas.addEventListener(ev,endPan);
    canvas.addEventListener('pointerleave',e=>{if(!skip)endPan(e);});
    map.addEventListener('pointerdown',e=>{
      e.preventDefault();map.setPointerCapture(e.pointerId);
      lastPoint=e.pointerId;recenter(e);
    });
    map.addEventListener('pointermove',e=>{if(lastPoint===e.pointerId)recenter(e);});
    map.addEventListener('lostpointercapture',()=>{lastPoint=null;});
    function recenter(e){
      const matrix=map.firstChild.getScreenCTM();
      if(!matrix)return;
      const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(matrix.inverse());
      tx=canvas.clientWidth/2-p.x*scale;ty=canvas.clientHeight/2-p.y*scale;draw();
    }
    root.addEventListener('keydown',e=>{
      if(e.ctrlKey||e.metaKey||e.altKey||e.target===menu)return;
      if(e.key==='Escape'){
        if(!pop.hidden){close();lens.focus();}
        else if(overview){overview=false;render();}
        else back();
      }else if(['+','='].includes(e.key))magnify(1.2);
      else if(e.key==='-')magnify(1/1.2);
      else if(e.key==='Home'||e.key==='0')fit();
      else if(['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)&&pop.hidden){
        tx+=e.key==='ArrowLeft'?48:e.key==='ArrowRight'?-48:0;
        ty+=e.key==='ArrowUp'?48:e.key==='ArrowDown'?-48:0;draw();
      }else return;
      e.stopPropagation();e.preventDefault();
    });
    render();
    const ro=new ResizeObserver(()=>{if(vertical!==isUpright())render();else fit();});ro.observe(canvas);
    canvas.focus({preventScroll:true});
    return ()=>ro.disconnect();
  };
})();
