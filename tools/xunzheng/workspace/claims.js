'use strict';
// Sentence coverage, individual judgments and PI authorization are separate signals.
window.paperClaims = ({el,button,section,article,queryTrail,stage}) => {
  const stages = {waiting:'等待稿件',audit:'逐句核对',plan:'选择补证策略',read:'补读文献',repair:'依证改写',passed:'核证完成'};
  const sections = {title:'标题',abstract:'摘要',introduction:'引言',related_work:'相关工作',methods:'方法',
    results:'结果',discussion:'讨论',limitations:'局限',conclusion:'结论'};
  const verdicts = {supported:'证据支持',qualified:'有限推断',insufficient:'依据不足',contradicted:'原文冲突'};
  const kinds = {protocol:'研究问题与方案',results:'封存观测与分析',model:'模型资料',dataset:'数据集资料',
    'full text':'论文原文','article excerpts':'论文节选','arXiv abstract':'摘要','local note':'本地笔记'};
  const unresolved = c => c.verdict === 'insufficient' || c.verdict === 'contradicted';
  const gaps = rows => rows.flatMap(r => r.claims).filter(unresolved);

  function status(data) {
    const check = data.claims;
    if (!check) return section('送审前逐条核证',
      '逐句拆分论断，核对实际引用的原文。发现缺口后，作者可以补读、收窄表述或请 PI 判断。','entry sel paperAudit');
    const missing = gaps(check.rows).length;
    const heading = 'V' + check.version + ' · ' + stages[check.stage];
    const box = section(heading,null,'entry paperAudit ' + (missing || data.phase === 'evidence' ? 'sel' : 'paperCompare'));
    const meter = el('div',null,'paperMeter');
    const bar = el('progress');
    bar.max = check.budget;
    bar.value = check.used;
    bar.setAttribute('aria-label','已用核证额度');
    meter.append(el('span','核证额度'),bar,el('b',check.used + ' / ' + check.budget + ' 点'));
    const items = [check.online ? '已授权联网' : '仅用存档'];
    if (check.total) items.push('已核对 ' + check.rows.length + ' / ' + check.total + ' 句');
    if (missing) items.push('待处理 ' + missing + ' 条');
    if (check.rounds.length) items.push('累计补读 ' + check.rounds.length + ' 轮');
    box.append(meter,el('small',items.join('　')));
    if (check.reason) box.append(el('p',check.reason));
    if (data.phase === 'evidence') box.append(el('p','核证暂停。未解决的论断不能进入复审，请 PI 决定是否继续。','paperWarn'));
    return box;
  }

  function passage(link, occurrence) {
    const card = el('div',null,'paperPassage');
    const label = link.id + ' · ' + (kinds[link.kind] || link.kind);
    card.append(el('strong',label));
    if (link.title) card.append(el('small',link.title));
    card.append(el('blockquote',link.quote));
    if (link.kind === 'full text' || (link.kind === 'article excerpts' && link.paper_id)) {
      card.append(article({...link,id:link.ref},null,null,link,occurrence));
    } else {
      const detail = el('details');
      detail.append(el('summary','核对存档标识'),el('small','SHA-256 · ' + link.sha256));
      card.append(detail);
    }
    return card;
  }

  function unit(row, attempt, locate) {
    const item = el('details',null,'paperUnit');
    const key = attempt + '/' + row.id;
    item.dataset.audit = key;
    item.dataset.unit = row.id;
    const head = el('summary');
    const loc = [row.id,sections[row.section] || row.section];
    if (row.paragraph) loc.push('第 ' + row.paragraph + ' 段');
    const missing = row.claims.filter(unresolved).length;
    const count = el('span',row.claims.length + ' 条论断' + (missing ? ' · ' + missing + ' 条待处理' : ''),'chip');
    if (missing) {
      item.classList.add('needsEvidence');
      count.dataset.verdict = 'reject';
    }
    head.append(el('b',loc.join(' · ')),count,el('span',row.text,'paperSentence'));
    item.append(head);
    if (locate) item.append(button('在稿件中定位 ' + row.id + ' ›',() => locate(row.id),'tool'));
    for (const [i,c] of row.claims.entries()) {
      const box = el('div',null,'entry');
      box.dataset.support = c.verdict;
      const badge = el('span',verdicts[c.verdict],'chip');
      badge.dataset.verdict = unresolved(c) ? 'reject' : c.verdict === 'qualified' ? 'revise' : 'accept';
      box.append(badge,el('strong',c.text),el('p',c.reason));
      for (const link of c.links) box.append(passage(link,key + '/' + i));
      if (!c.links.length) box.append(el('small','尚无可定位的直接依据。'));
      item.append(box);
    }
    return item;
  }

  function render(entries,data,pinned,authorize,pi,locate,filter) {
    const {claims:check} = data;
    const current = check && (pinned == null || check.version === pinned);
    const draft = data.drafts.find(d => d.version === pinned) || data.drafts.at(-1);
    const version = current ? check.version : draft?.version;
    if (!current && !draft?.claim_rows) {
      const box = section(version ? 'V' + version + ' · 尚无逐条核证记录' : '送审前逐条核证',
        version ? '这版仅保留原有核对记录，不能据此判定每条论断都成立。'
          : '写作或修订时，作者会拆分论断，逐条核对原文，必要时补读或收窄表述。');
      if (data.actions.includes('audit')) box.append(button('授权核证 V' + data.drafts.at(-1).version + ' ›',authorize,'tool gold'));
      else if (data.phase === 'ready') box.append(button('前往 PI 授权 ›',pi,'tool gold'));
      entries.append(box);
      return;
    }
    if (current) {
      const box = status(data);
      if (data.actions.includes('fund')) box.append(button('追加核证额度 ›',authorize,'tool gold'));
      entries.append(box);
    }
    const rows = current ? check.rows : draft.claim_rows;
    const claims = rows.flatMap(row => row.claims);
    const history = (check?.history || []).filter(h => h.version === version);
    if (claims.length) {
      const stats = el('div',null,'paperStats paperTally');
      for (const [key,title] of Object.entries(verdicts)) {
        const box = el('div');
        box.append(el('strong',claims.filter(c => c.verdict === key).length),el('small',title));
        stats.append(box);
      }
      entries.append(stats,el('small','核证由模型判断。有限推断保留了不确定性，依据不足或原文冲突需修正后再核对。'));
    }
    if (check) {
      const rounds = check.rounds.filter(round => round.origin === 'V' + version);
      for (const [index,round] of rounds.entries()) {
        const item = el('details',null,'paperPass');
        item.dataset.audit = 'read/' + round.number;
        item.dataset.search = round.number;
        item.open = round.phase !== 'done';
        item.append(el('summary','论断补证 · 第 ' + (index+1) + ' 轮 · ' + stage(round)));
        const intro = section(round.origin,round.gap.question);
        queryTrail(intro,round,item);
        entries.append(item);
      }
    }
    for (const [i,h] of history.entries()) {
      const item = el('details',null,'paperPass');
      const key = version + '/before/' + i;
      item.dataset.history = i+1;
      item.dataset.audit = key;
      const unresolvedRows = h.rows.filter(r => r.claims.some(unresolved));
      item.append(el('summary','第 ' + (i+1) + ' 次改写前 · ' + gaps(h.rows).length + ' 条待处理'));
      if (h.strategy) item.append(section('处理策略',h.strategy));
      item.append(section('改写说明',h.reason));
      for (const row of unresolvedRows) item.append(unit(row,key));
      entries.append(item);
    }
    if (!rows.length) return;
    entries.append(el('h3','V' + version + ' · 当前已核对 ' + claims.length + ' 条论断'));
    const missing = rows.filter(row => row.claims.some(unresolved));
    const key = version + '/pass/' + history.length;
    const input = filter || el('input');
    input.id = 'paperClaimQuery';
    input.type = 'search';
    input.placeholder = '筛选原句、章节、论断或来源编号';
    input.setAttribute('aria-label',input.placeholder);
    const empty = el('small','本次核证中未找到匹配的句子。');
    entries.append(input,empty);
    const matches = [];
    const jump = draft?.version === version && draft.claim_rows && (id => locate(version,id));
    // Surface problems first, while retaining the original sentence identifiers.
    for (const row of [...missing,...rows.filter(r => !r.claims.some(unresolved))]) {
      const item = unit(row,key,jump);
      item.open = row === missing[0];
      const ids = row.claims.flatMap(c => [verdicts[c.verdict], ...c.links.map(link => link.id)]);
      matches.push({item,text:[row.id,sections[row.section],row.text,...ids].join(' ').toLowerCase()});
      entries.append(item);
    }
    input.oninput = () => {
      const q = input.value.trim().toLowerCase();
      for (const {item,text} of matches) item.hidden = !text.includes(q);
      empty.hidden = matches.some(m => !m.item.hidden);
    };
    input.oninput();
  }

  return {render,status};
};
