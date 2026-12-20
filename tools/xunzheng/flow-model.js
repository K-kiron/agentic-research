// Each research step is linked to the source field on the corresponding card.
// | joins successive stages, comma separates siblings, > maps the two versions.
// ^ starts treatment-only steps. The controls bypass them up to the next fork.
// A slash maps retained content across fields. A dash represents no explicit match.
(() => {
  'use strict';
  const keys={p:'problem',g:'gap',i:'insight',m:'mechanism',w:'why'};
  const plans=new Map();
  for(const bank of [window.FLOW1,window.FLOW2,window.FLOW3]){
    for(const [key,raw] of Object.entries(bank)){
      if(plans.has(key))throw Error('Duplicate proposal '+key);
      plans.set(key,raw);
    }
  }
  function decode(key,card,raw){
    function source(spec,version){
      if(spec==='-')return null;
      const match=/^([pgimw])(?:\/([pgimw]))?:(.+)$/u.exec(spec);
      if(!match)throw Error(key+' invalid node '+spec);
      const field=keys[version==='final'&&match[2]||match[1]];
      if(!card[version][field]?.trim())throw Error(key+' missing '+version+' '+field);
      return {field,text:match[3].trim()};
    }
    const stages=raw.split('|');
    return stages.map((col,i)=>col.split(',').map((step,j)=>{
      let fork=-1;
      if(step.startsWith('^')){
        step=step.slice(1);
        fork=stages.findIndex((s,k)=>k>i&&s.includes(','));
        if(i===0||fork<0||col.includes(','))throw Error(key+' invalid branch');
      }
      const critical=step.startsWith('!');
      const [left,right=left,...rest]=step.slice(+critical).split('>');
      const original=source(left,'original'),final=source(right,'final');
      if(rest.length||(!original&&!final))throw Error(key+' invalid step '+step);
      const type=!original?'added':!final?'missing':critical?'critical':
        original.text===final.text?'same':'changed';
      return {id:'s'+i+'n'+j,original,final,type,stage:i,fork};
    }));
  }
  const flows=new Map();
  for(const c of window.TRIALS)for(const a of c.cards){
    const key=c.q+a.label;
    if(key==='18S3')continue; // This card uses a shared classifier enclosure.
    if(!plans.has(key))throw Error('Missing diagram '+key);
    flows.set(key,decode(key,a,plans.get(key)));
  }
  if(flows.size!==plans.size)throw Error('Unknown proposal in diagrams');
  // The evidence ZIP has no private review notes. Describe the authored diagram
  // and frozen choices in that case, without manufacturing a reviewer verdict.
  for(const c of window.TRIALS){
    c.comment??=Object.entries(c.choices).map(([arm,index])=>arm+' 选中 '+c.cards[index].label).join(' · ');
    for(const a of c.cards){
      if(a.note&&a.level)continue;
      const changes=(flows.get(c.q+a.label)||[]).flat().filter(step=>step.type!=='same');
      a.level=changes.some(step=>step.type==='critical')?'实质变化':'图解对照';
      a.note=c.q===18&&a.label==='S3'?'匿名稿未明确写出固定分类器、秩相关性与下游标签效率。':
        changes.map(step=>(step.original?.text||'原稿未写明')+' → '+(step.final?.text||'匿名稿未写明')).join(' · ')||'图示步骤在两版均有提及。';
    }
  }
  window.proposalFlow=(c,a,mode='compare')=>{
    const cols=flows.get(c.q+a.label);
    if(mode==='compare')return cols;
    return cols.map(col=>col.filter(node=>node[mode])).filter(col=>col.length);
  };
})();
