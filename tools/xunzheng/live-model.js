// One ordered reducer drives all LIVE views. Only the validated prefix is visible.
// The packet stream references (but never re-runs) the frozen trial.
(() => {
  'use strict';
  const versions=['draft','pre','post','final'];
  const completed=e=>e.kind!=='call'&&['ok','derived'].includes(e.status);
  const requireState=(ok,name)=>{if(!ok)throw Error('事件不一致 · '+name)};
  const equal=(a,b)=>a&&b&&Object.keys(a).length===Object.keys(b).length&&Object.keys(a).every(k=>a[k]===b[k]);
  class ResearchStream{
    constructor(archive,trials){
      this.archive=archive;this.trials=trials;
      this.target=[0,0,0,0];
      for(const e of archive)if(completed(e))this.target[e.role]++;
      this.clear();
    }
    clear(){
      this.rows=[];this.pending=new Map();this.settled=new Set();
      this.roles=Array.from({length:4},()=>({work:0,ok:0,failed:0,busy:0,latest:null}));
      this.tasks=this.trials.map(c=>({
        q:c.q,plain:false,spark:[],versions:[],direct:new Set(),reviews:new Set(),
        votes:c.cards.map(()=>new Set()),selection:false,pilot:false,holdout:false,
        latest:null,history:[]
      }));
      this.counts={ok:0,failed:0,tokens:0,original:0,anonymous:0,votes:0,reviews:0,selected:0,pilot:0,holdout:0};
      this.frozen=false;this.done=false;
    }
    get cursor(){return this.rows.length}
    get last(){return this.rows.at(-1)}
    get busy(){return this.roles.flatMap((r,i)=>r.busy?[i]:[])}
    ready(q,ci){
      const t=this.tasks[q-1];
      return ci<3?t.plain:t.spark.length===this.trials[q-1].spark.length;
    }
    append(packet){
      const e=this.archive[packet.seq-1];
      requireState(equal(e,packet),'记录与首轮档案不符');
      if(e.seq<=this.cursor)return false; // Reconnects may resend a prefix.
      requireState(e.seq===this.cursor+1&&!this.done,'缺少第 '+(this.cursor+1)+' 条');
      const r=this.roles[e.role],t=this.tasks[e.q-1],n=this.counts;
      requireState(r&&(t||e.q===0),'角色或课题');
      if(e.status==='reserved'){
        requireState(!this.pending.has(e.id)&&!this.settled.has(e.id),'重复发起');
        this.pending.set(e.id,e);r.busy++;
      }else if(e.status==='ok'||e.status==='failed'){
        const start=this.pending.get(e.id);
        requireState(start&&start.role===e.role&&start.q===e.q&&start.tag===e.tag,'请求配对');
        this.pending.delete(e.id);this.settled.add(e.id);r.busy--;r[e.status]++;n[e.status]++;
        n.tokens+=(e.inputTokens||0)+(e.outputTokens||0);
      }else requireState(e.status==='derived','事件状态');
      if(completed(e)){
        switch(e.kind){
          case 'plain':requireState(!t.plain,'普通原稿');t.plain=true;n.original+=3;break;
          case 'spark':
            requireState(t.spark.length===e.stage&&this.trials[t.q-1].spark[e.stage]?.tag===e.tag,'IdeaSpark 步骤');
            t.spark.push(e);
            if(this.ready(t.q,3))n.original+=3;
            break;
          case 'direct':requireState(!t.direct.has(e.half),'直排');t.direct.add(e.half);break;
          case 'draft':case 'pre':case 'post':case 'final':
            requireState(this.ready(t.q,0)&&this.ready(t.q,3)&&versions[t.versions.length]===e.kind,'改写次序');
            t.versions.push(e.kind);
            if(e.kind==='final')n.anonymous+=6;
            break;
          case 'vote':
            requireState(t.versions.includes('final')&&t.votes[e.card]&&[1,2,3].includes(e.round)&&!t.votes[e.card].has(e.round),'锁定票');
            t.votes[e.card].add(e.round);n.votes++;break;
          case 'review':
            requireState(!t.reviews.has(e.review)&&e.review>=0&&e.review<4,'独立盲评');
            t.reviews.add(e.review);n.reviews++;break;
          case 'selection':
            requireState(t.votes.every(v=>v.size===3)&&t.reviews.size===4&&t.direct.size===2,'课题锁定');
            t.selection=true;n.selected++;break;
          case 'freeze':
            requireState(n.selected===this.tasks.length&&!this.pending.size,'A–D 冻结');
            this.frozen=true;break;
          case 'pilot':
            requireState(this.frozen&&this.trials[t.q-1].pilot&&!t.pilot,'小试');
            t.pilot=true;n.pilot++;break;
          case 'holdout':
            requireState(t.pilot&&n.pilot===this.trials.filter(c=>c.pilot).length&&!t.holdout,'留出评估');
            t.holdout=true;n.holdout++;break;
          case 'done':
            requireState(this.frozen&&this.tasks.every((s,i)=>!this.trials[i].final||s.holdout)&&e.seq===this.archive.length,'完成');
            this.done=true;break;
          default:throw Error('未知里程碑 '+e.kind);
        }
        r.work++;
      }
      if(t){t.latest=e;t.history.push(e)}
      r.latest=e;this.rows.push(e);return true;
    }
    ingest(batch){for(const e of batch)this.append(e)}
    extend(end){
      requireState(Number.isInteger(end)&&end>=this.cursor&&end<=this.archive.length,'写入边界');
      this.ingest(this.archive.slice(this.cursor,end));
    }
    // Source is a static, local research archive. Do not accept arbitrary event payloads.
    receive(data,after,run){
      requireState(data.run&&(!run||run===data.run),'写入会话已变更');
      requireState(data.total===this.archive.length&&Array.isArray(data.events)&&
        Number.isInteger(data.cursor)&&data.cursor>=after&&data.cursor<=data.total&&
        data.done===(data.cursor===data.total),'事件边界');
      let seq=after;
      for(const row of data.events){
        requireState(equal(this.archive[row.seq-1],row)&&row.seq<=seq+1,'数据冲突或缺行');
        seq=Math.max(seq,row.seq);
      }
      requireState(seq===data.cursor,'不完整批次');
      this.ingest(data.events);
    }
  }
  window.ResearchStream=ResearchStream;
})();
