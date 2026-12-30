'use strict';
// Writing has its own version and PI decisions. The experiment snapshot stays sealed.
window.paperTools = ({el, button, section, sprite, view, clock, refresh, displayState}) => {
  const $ = selector => document.querySelector(selector);
  const desk = $('#paperDesk'), entries = $('#paperEntries'), versions = $('#paperVersions');
  const tabs = [...$('#paperTabs').children], error = $('#paperError'), next = $('#paperNext');
  const phases = {ready:'等待授权', running:'写作与评审中', decision:'待 PI 决策', gaps:'待 PI 处理缺口', evidence:'核证待 PI 处理',
    approved:'已批准导出', blocked:'写作中断', stopped:'已结束写作'};
  const actions = {start:'仅用存档写作', explore:'联网补证与写作', revise:'退回修订', approve:'批准本地导出',
    resume:'继续写作', stop:'结束写作', investigate:'授权独立审读', extend:'追加额度并续查', conclude:'保留缺口并修稿',
    audit:'逐条核证并修稿',fund:'追加核证额度'};
  const claimActions = ['start','explore','investigate','revise','audit','fund'];
  const recommendations = {accept:'接受', revise:'建议修改', reject:'不建议接收'};
  const progress = {search:'检索中',select:'筛选中',fetch:'获取正文',read:'分段阅读',compare:'对照研究',done:'本轮结束',
    adapt:'调整检索策略'};
  const seatStates = {needs_pi:'待 PI 判断',sufficient:'依据已足',closed:'已结束检索'};
  const labels = {related_work:'相关工作',discussion:'讨论',conclusion:'结论'};
  const stage = round => round.rechecks?.some(item => item.processed < item.chunks)
    ? '回读存档全文' : progress[round.phase] || round.phase;
  const relations = {supports:'支持',qualifies:'限定适用条件',contradicts:'存在反证',background:'背景文献'};
  const reviewsOfEvidence = {verified:'已核对',unsupported:'缺少支撑',uncertain:'未确定',bounded:'范围明确',overstated:'表述过强'};
  const gaps = {reading:'补证中',checked:'已核对',unresolved:'未解决'};
  let data, timer, request, sending = false, tab, pinned, feedback = '', selectedSeat, setup;
  let configuring = false, panelVersion, allowance = '24', claimAllowance = '48';
  const pending = () => ['decision','blocked','gaps','evidence'].includes(data?.phase);
  const label = () => pending() ? '论文 · PI 决策 ›' :
    data?.phase === 'approved' ? '论文与导出 ›' : '论文工作台 ›';
  const latest = () => data.drafts.at(-1);
  const approved = () => data.drafts.find(d => d.version === data.approved_version) ||
    (data.phase === 'approved' ? latest() : null);
  const withReader = () => !data.independent && !!data.reader && (data.research?.enabled || data.actions.includes('explore'));
  const panels = () => [...(data.prior_panels || []), data.independent].filter(Boolean);
  const panelFor = version => panels().find(panel => panel.version === version);
  const inspectButton = (version = data.independent?.version) => button(version ? '查看 V' + version + ' 独立审读 ›' : '配置独立审读 ›',
    () => { panelVersion = version; selectedSeat = null; configuring = false; draw('independent'); },'tool gold');
  function configureButton() {
    const control = button('为 V' + latest().version + ' 配置追加审读 ›',() => {
      configuring = true;
      draw('independent');
    },'tool gold');
    control.dataset.configure = '';
    return control;
  }
  const profileInfo = id => data.profiles?.find(p => p.id === id);
  const profileName = id => {
    const info = profileInfo(id);
    return info ? info.provider + ' / ' + info.model : id;
  };
  const claimsView = window.paperClaims({el,button,section,article,queryTrail,stage});
  function claimStatus(parent) {
    const actions = data.actions;
    if (!data.claims && !actions.includes('audit')) return;
    const box = claimsView.status(data);
    if (data.claims) {
      box.append(button('逐条查看依据 ›',() => { pinned = null; draw('claims'); },'tool'));
    }
    if (actions.includes('audit') || actions.includes('fund')) {
      box.append(button(actions.includes('fund') ? '追加核证额度 ›' : '设置核证额度 ›',authorizeClaims,'tool gold'));
    }
    parent.append(box);
  }

  function authorizeClaims() {
    if (tab !== 'pi') draw('pi');
    const field = $('#claimBudget');
    field.focus({preventScroll:true});
    field.scrollIntoView({block:'center'});
  }

  function team(parent) {
    const group = el('div', null, 'paperCrew');
    const state = view();
    const people = withReader() ? [...data.writers, data.reader] : data.writers;
    for (const [index, writer] of people.entries()) {
      const member = el('div', null, 'entry');
      const heading = el('h3', writer.name);
      const avatar = state.team?.members.find(m => m.name === writer.name && m.role === writer.role)?.avatar;
      const profile = profileInfo(writer.profile);
      heading.prepend(sprite(el('i'), 'p' + (avatar ?? (index ? 2 : 0)), 2));
      const role = writer === data.reader ? '文献补证' : index ? '评审 ' + index : '撰写';
      const strategy = data.independent && index && data.reviewers[index-1]?.strategy;
      member.append(heading, el('small',role + ' · ' + writer.profile),
        el('p',strategy || state.lenses?.[writer.lens] || writer.lens));
      if (profile) {
        member.append(el('small',profile.provider + ' / ' + profile.model));
        if (profile.origin) member.append(el('small',profile.origin));
      }
      group.append(member);
    }
    parent.append(group);
  }

  function live() {
    entries.append(section('研究问题', data.question));
    claimStatus(entries);
    if (data.independent || data.actions.includes('investigate')) entries.append(inspectButton());
    if (data.research?.enabled) {
      const current = data.research.rounds.at(-1);
      entries.append(button(current ? '补证第 ' + current.number + ' 轮 · ' + stage(current) + ' ›'
        : '查看文献补证 ›', () => draw('research'),'tool'));
    }
    entries.append(el('h3','撰写与独立评审'));
    team(entries);
    entries.append(el('h3','工作记录'));
    if (!data.events.length) entries.append(el('p','由 PI 授权后开始写作。'));
    for (const event of [...data.events].reverse()) {
      const line = el('div', null, 'paperEvent');
      line.append(el('time', clock(event.at)), el('span',event.message));
      entries.append(line);
    }
  }

  function preview(draft, sentence) {
    pinned = draft.version;
    const frame = el('iframe');
    frame.title = '论文 V' + draft.version + ' · ' + draft.title;
    frame.setAttribute('sandbox','');
    frame.referrerPolicy = 'no-referrer';
    frame.src = 'paper/v' + Number(draft.version) + '.html' + (sentence ? '#sentence-' + encodeURIComponent(sentence) : '');
    entries.append(frame);
  }

  function reviews(draft) {
    entries.append(el('h3', draft.title));
    const previous = data.drafts[data.drafts.indexOf(draft)-1];
    if (draft.responses.length) {
      const panel = panelFor(previous?.version);
      const independent = panel?.revealed;
      const replies = section(independent ? '修订说明 · 对独立审读的答复' : '修订说明 · 对上一轮的答复');
      if (independent) replies.append(inspectButton(panel.version));
      for (const reply of draft.responses) {
        const review = (independent ? panel.reports : previous?.reviews)?.find(r => r.id === reply.id);
        replies.append(el('strong', [reply.id, review?.reviewer, review?.request].filter(Boolean).join(' · ')),
          el('p',reply.response));
      }
      entries.append(replies);
    }
    entries.append(el('h3','本轮独立评审 · ' + draft.reviews.length + ' 份'));
    if (!draft.reviews.length) entries.append(el('p','本轮暂未收到意见。'));
    const following = data.drafts[data.drafts.indexOf(draft)+1];
    if (panelFor(draft.version)) entries.append(inspectButton(draft.version));
    for (const review of draft.reviews) entries.append(report(review,following));
  }

  function report(review, following) {
    const item = section([review.reviewer,review.focus].filter(Boolean).join(' · '));
    const badge = el('span',recommendations[review.recommendation],'chip');
    badge.dataset.verdict = review.recommendation;
    item.querySelector('h3').prepend(badge);
    item.append(el('small',review.id + ' · ' + review.section), el('p',review.comment));
    if (review.audit) {
      const {citations, novelty, reason} = review.audit;
      item.append(el('strong','引文 · ' + reviewsOfEvidence[citations] + '　创新性 · ' + reviewsOfEvidence[novelty]),
        el('p',reason));
    }
    if (review.refs) item.append(el('small',review.refs.length ? '审读依据 · ' + review.refs.join('、') : '未引用独立全文'));
    if (review.gap) {
      item.append(el('strong','证据缺口'),el('p',review.gap.question),
        button('查看补证记录 ›',() => draw('research'),'tool'));
    }
    if (review.request) item.append(el('strong','评审建议'),el('p',review.request));
    const reply = following?.responses.find(r => r.id === review.id);
    if (reply) item.append(el('strong','V' + following.version + ' 答复'),el('p',reply.response));
    return item;
  }

  // Keep an open reading position while new search and review events arrive.
  const articles = new Map();
  function anchored(citation, offsets, chars, side) {
    const start = citation.offset, end = start + Array.from(citation.quote).length;
    // Merged aliases can reorder notes. Locate the actual span, never its list index.
    return offsets.some(note => {
      const left = note.offset, right = left + Array.from(note.quote).length;
      if (!side) return left <= start && end <= right;
      if (!Number.isInteger(left) || left < 0 || !note.quote || chars.slice(left,right).join('') !== note.quote)
        return false;
      // The server trims whitespace from each adjacent 220-code-point window.
      return side === 'before'
        ? start >= left - 220 && end <= left && !chars.slice(end,left).join('').trim()
        : start >= right && end <= right + 220 && !chars.slice(right,start).join('').trim();
    });
  }

  function article(source, draft, reading, link, occurrence) {
    const citation = link || draft?.citations?.[source.id];
    const initial = source.kind === 'article excerpts' && data.sources.find(s => s.id === source.id);
    const origin = initial?.discovery;
    const digest = origin?.sha256 ?? source.sha256;
    const scope = origin ? (origin.status === 'partial' ? '部分原文' : '存档原文') : '全文';
    // A passage may appear under several claims. They need separate disclosure state.
    const key = JSON.stringify([source.id,digest,draft?.version,reading?.round,occurrence,link?.id,link?.offset,link?.quote]);
    if (articles.has(key)) return articles.get(key);
    const panel = el('details',null,'paperFull');
    const summary = el('summary',!citation ? '阅读存档全文 · 定位摘录' : scope + '定位 · ' +
      (draft ? 'V' + draft.version + ' 引文' : '字符 ' + citation.offset));
    panel.dataset.source = source.id;
    panel.append(summary);
    panel.ontoggle = async () => {
      if (!panel.open || panel.childElementCount > 1) return;
      const status = el('small','核对' + scope + '与引文位置…');
      panel.append(status);
      try {
        const path = origin ? 'api/papers/' + encodeURIComponent(origin.paper_id)
          : 'api/paper/article/' + encodeURIComponent(source.id);
        const response = await fetch(path,{cache:'no-store',redirect:'error'});
        if (!response.ok) throw new Error();
        const {text,offsets:stored} = await response.json();
        const offsets = origin ? initial.excerpt.split('\n').map((quote,i) => ({quote,offset:origin.offsets[i]})) : stored;
        // The server counts Unicode code points, not UTF-16 code units.
        const chars = Array.from(text);
        const body = el('div',null,'paperText');
        body.tabIndex = 0;
        body.setAttribute('role','region');
        body.setAttribute('aria-label',source.title);
        const jumps = el('div',null,'paperRow');
        let start = 0;
        if (link || origin) {
          const bytes = await crypto.subtle.digest('SHA-256',new TextEncoder().encode(text));
          const hash = Array.from(new Uint8Array(bytes),b => b.toString(16).padStart(2,'0')).join('');
          if (hash !== digest || (origin && link && link.paper_id !== origin.paper_id)) throw new Error();
        }
        const side = link?.id.match(/\.(before|after)$/)?.[1];
        if (citation && (citation.sha256 !== digest || (draft && citation.quote !== draft.quotes[source.id])
          || !anchored(citation,offsets,chars,side)))
          throw new Error();
        // A later reread can add passages to the same article. Keep each round's highlights separate.
        const notes = reading?.notes ?? offsets;
        if (notes.some(n => !offsets.some(o => o.offset === n.offset && o.quote === n.quote))) throw new Error();
        const excerpts = citation ? [citation] : notes.slice().sort((a,b) => a.offset - b.offset);
        for (const {offset,quote} of excerpts) {
          const end = offset + Array.from(quote).length;
          if (!Number.isInteger(offset) || offset < start || !quote || chars.slice(offset,end).join('') !== quote)
            throw new Error();
          const mark = el('mark',quote);
          body.append(chars.slice(start,offset).join(''),mark);
          start = end;
          jumps.append(button(citation ? (draft ? '定位本版引文' : '定位论断依据') : '摘录 ' + (jumps.childElementCount + 1),() => {
            body.focus({preventScroll:true});
            mark.scrollIntoView({block:'center'});
          },'tool'));
        }
        body.append(chars.slice(start).join(''));
        status.textContent = scope + '提取文本 · SHA-256 · ' + digest;
        panel.append(jumps,body);
        if (citation && panel.open && panel.isConnected) jumps.firstChild.click();
      } catch {
        status.textContent = '不能核对' + scope + '或摘录位置。请重新加载。';
        panel.append(button('重试',() => { panel.open = false; panel.replaceChildren(summary); panel.open = true; },'tool'));
      }
    };
    articles.set(key,panel);
    return panel;
  }

  function comparison(box, source, draft, reading) {
    box.append(el('span',source.id + ' · ' + relations[source.relation],
      source.relation === 'contradicts' ? 'chip gold' : 'chip'),
      el('p',source.comparison),el('small','适用限制 · ' + source.limitation),article(source,draft,reading));
  }

  function reading(paper, round, recheck = false, interrupted = false) {
    const labels = {selected:'已入选',reading:'精读中',read:'全文已读',partial:'部分正文',failed:'未取到正文'};
    const match = s => s.id === paper.source_id;
    const source = round.sources?.find(match) ?? data.sources.find(match);
    const context = {round:round.number, notes:paper.notes};
    const done = paper.chunks > 0 && paper.processed === paper.chunks;
    const box = section(recheck ? '回读存档全文 · ' + paper.source_id + ' · ' + (source?.title || '') : paper.title);
    if (recheck) box.append(el('small',done ? '回读完成 · ' + paper.notes.length + ' 条摘录' : '正在核对本轮证据缺口'));
    else {
      const pending = interrupted && ['selected','reading'].includes(paper.status);
      box.append(el('small',[paper.source_id,paper.id,paper.format,pending ? '尚未读完' : labels[paper.status]].filter(Boolean).join(' · ')));
    }
    if (paper.chunks) {
      const bar = el('progress');
      bar.max = paper.chunks;
      bar.value = paper.processed;
      bar.setAttribute('aria-label','已读段数');
      const row = el('div',null,'paperMeter');
      row.append(bar,el('span',paper.processed + ' / ' + paper.chunks + ' 段'));
      box.append(row);
    }
    if (recheck) {
      if (done && source) box.append(article(source,null,context));
    } else if (source) comparison(box,source,null,context);
    else if (paper.status === 'read') {
      box.append(el('small',round.phase === 'done' ? '未找到可引用的摘录。' :
        interrupted ? '尚未形成文献对照。' : '等待本轮比较完成。'),
        article({id:paper.source_id,title:paper.title,sha256:paper.sha256},null,context));
    } else if (['partial','failed'].includes(paper.status))
      box.append(el('small',(paper.error || '') + '未列入可引用的全文证据。'));
    for (const note of paper.notes || []) {
      const details = el('details');
      details.append(el('summary',note.finding),el('blockquote',note.quote),el('p',note.limitation));
      box.append(details);
    }
    return box;
  }

  function queryTrail(box, round, parent = entries, interrupted = false) {
    const searches = round.queries || round.searches;
    const queries = round.ref ? [] : round.gap?.queries.map((query,i) => searches[i] || {query}) || searches;
    for (const query of queries) {
      const row = el('div',null,'paperQuery');
      const status = query.count == null ? (interrupted ? '未检索' : '等待结果') : query.count + ' 篇';
      row.append(el('code',query.query),el('small',query.error || status));
      box.append(row);
    }
    if (!round.ref && round.selection) box.append(el('small','筛选依据'),el('p',round.selection));
    if (round.assessment?.unresolved && !round.assessment.novelty) box.append(el('p',round.assessment.unresolved));
    parent.append(box);
    if (round.assessment?.novelty) {
      const {closest,novelty,unresolved} = round.assessment;
      const source = (round.sources || data.sources).find(s => s.id === closest);
      const assessment = section('最接近的研究 · ' + closest,source?.title,'entry paperCompare');
      assessment.append(el('strong','创新性判断'),el('p',novelty));
      if (unresolved) assessment.append(el('strong','仍待核对'),el('p',unresolved));
      parent.append(assessment);
    }
    for (const paper of round.papers) parent.append(reading(paper,round,false,interrupted));
  }

  function research() {
    const {enabled,rounds = [],gaps:requests = [],plans = [],caution} = data.research || {};
    const scope = section('文献补证 · ' + rounds.length + ' / 2 轮',
      '按已读论文比较问题、方法和结果。有限检索不能证明首创，缺失的实验数据也无法通过文献补齐。','entry sel');
    if (data.actions.includes('explore')) scope.append(button('前往 PI 授权 ›',() => draw('pi'),'tool gold'));
    if (caution) scope.append(el('p',caution,'paperWarn'));
    for (const plan of plans) {
      const reasoning = el('details');
      reasoning.append(el('summary',plan.gap ? '作者发起补证的依据' : '作者未提出进一步检索的依据'),el('p',plan.rationale));
      scope.append(reasoning);
    }
    entries.append(scope);
    if (!rounds.length && !requests.length)
      entries.append(section(enabled ? '尚无补证记录' : '尚未授权联网补证',
        '作者或评审提出证据缺口后，研究员可按授权搜索论文、分段阅读、核对摘录并比较最接近的工作。'));
    for (const gap of requests.filter(item => !item.number)) {
      const row = el('p',null,'paperGap');
      row.append(el('span',gaps[gap.status] || gap.status,gap.status === 'unresolved' ? 'chip gold' : 'chip'),
        el('strong',gap.origin + ' · '),gap.question);
      entries.append(row);
    }
    for (const round of [...rounds].reverse()) {
      const gap = requests.find(item => item.number === round.number);
      const box = section('第 ' + round.number + ' 轮 · ' + stage(round) + ' · ' + round.origin,
        round.question);
      if (gap) box.querySelector('h3').prepend(el('span',gaps[gap.status] || gap.status,
        gap.status === 'unresolved' ? 'chip gold' : 'chip'));
      for (const item of round.rechecks || []) box.append(reading(item,round,true));
      queryTrail(box,round);
    }
  }

  function inspectTrail(seat, source) {
    selectedSeat = seat;
    draw('independent');
    const target = [...entries.querySelectorAll('.paperFull')].find(p => p.dataset.source === source);
    const region = target || $('#paperTrail');
    const pass = target?.closest('.paperPass');
    if (pass) pass.open = true;
    region.scrollIntoView({block:'start'});
    region.querySelector(target ? 'summary' : 'h3').focus({preventScroll:true});
  }

  function manuscriptLinks(line, panel, target) {
    const draft = data.drafts.find(d => d.version === panel.version);
    for (const ref of target?.refs || []) {
      if (!draft?.source_ids.includes(ref) || !data.sources.some(s => s.id === ref)) continue;
      line.append(button('核对引文 ' + ref + ' ›', () => {
        pinned = draft.version;
        draw('checks');
        const item = [...entries.querySelectorAll('[data-reference]')].find(i => i.dataset.reference === ref);
        item.focus();
        item.scrollIntoView({block:'start'});
      },'tool'));
    }
  }

  function targetList(box, panel) {
    const list = el('details',null,'paperTargets');
    list.dataset.target = 'all';
    list.append(el('summary','本稿 ' + panel.targets.length + ' 个段落 · 展开核对原文与引文'));
    for (const target of panel.targets) {
      const item = el('details');
      item.dataset.target = target.id;
      item.append(el('summary',target.id + ' · ' + (labels[target.section] || target.section) +
        (target.priority ? ' · 优先核查' : '') +
        (target.disputed.length ? ' · 有争议的引文 ' + target.disputed.join('、') : '')),el('blockquote',target.text));
      manuscriptLinks(item,panel,target);
      list.append(item);
    }
    box.append(list);
  }

  function coverage(box, counts, panel, reviewers) {
    const {claims, covered} = counts;
    const stats = el('div',null,'paperStats');
    for (const [label,value] of [['段落已对照',covered + ' / ' + claims.length],['候选论文',counts.candidates],
      ['完整阅读',counts.read],['已核对论文',counts.verified],['多席重合',counts.overlap],['反证论文',counts.contradicts]]) {
      const cell = el('div');
      cell.append(el('strong',value),el('small',label));
      stats.append(cell);
    }
    box.append(stats,el('small','论文按 arXiv 编号去重。段落覆盖表示有外部文献对照，不等于支持该结论。'));
    if (counts.gaps || counts.failed || counts.partial || counts.search_errors)
      box.append(el('small',counts.gaps + ' 席缺少直接依据 · 检索失败 ' + counts.search_errors +
        ' 次 · 正文不全 ' + counts.partial + ' 次 · 获取失败 ' + counts.failed + ' 次'));
    if (counts.overlap) box.append(el('small','多席核对同一论文 · ' + counts.shared_ids.join('、')));
    const matrix = el('div',null,'paperClaims');
    const row = el('div',null,'paperClaim');
    row.append(el('strong','原稿段落 · 展开核对'), ...reviewers.map(r => el('b',r.name)));
    matrix.append(row);
    for (const item of claims) {
      const line = el('details'), summary = el('summary',null,'paperClaim');
      const title = item.id + ' · ' + (labels[item.section] || item.section);
      summary.append(el('span',title + (item.checks.length ? '' : ' · 未覆盖')));
      line.dataset.claim = item.id;
      for (const [i,r] of reviewers.entries()) {
        const verdict = item.checks.find(c => c.seat === i+1)?.verdict;
        const cell = el('span',({supports:'支持',qualifies:'限定',contradicts:'反证'})[verdict] || '—');
        cell.dataset.relation = verdict || 'none';
        cell.setAttribute('aria-label',r.name + ' · ' + (verdict ? cell.textContent : '无对照'));
        summary.append(cell);
      }
      line.append(summary,el('blockquote',item.text));
      const target = panel.targets?.find(t => t.id === item.id);
      if (target?.disputed.length) line.append(el('small','曾有争议的引文 · ' + target.disputed.join('、')));
      manuscriptLinks(line,panel,target);
      for (const check of item.checks) {
        line.append(el('b',reviewers[check.seat-1].name),el('p',check.reason));
        for (const ref of check.refs) line.append(button('查看 ' + ref + ' ›',() => inspectTrail(check.seat,ref),'tool'));
      }
      if (!item.checks.length) line.append(el('p','未找到可核对的外部文献对照。缺少证据不等于反证。'));
      matrix.append(line);
    }
    return matrix;
  }

  function passRecord(panel, trail, index) {
    const round = trail.rounds[index];
    const pass = el('details',null,'paperPass');
    pass.dataset.round = round.number;
    const target = panel.targets.find(t => t.id === round.target);
    const interrupted = round.phase !== 'done' && trail.status !== 'active';
    const title = '第 ' + (index + 1) + ' 轮 · ' + round.target + ' · ' + (interrupted ? '本轮未完成' : stage(round));
    const summary = el('summary',title);
    const read = round.papers.filter(p => p.status === 'read').length;
    summary.append(el('small',round.ref ? '回读稿件引文 ' + round.ref :
      '检索 ' + round.searches.length + ' 次 · 已读 ' + read + ' 篇'));
    const box = section(index ? '调整策略' : '首轮策略',round.strategy);
    if (round.ref) box.append(el('small','直接使用存档全文，逐段独立阅读并记录。仅计模型请求，无检索或下载。'));
    if (target) {
      const detail = el('details');
      detail.append(el('summary',target.id + ' · ' + (labels[target.section] || target.section)),
        el('blockquote',target.text));
      manuscriptLinks(detail,panel,target);
      box.append(detail);
    }
    if (!round.ref) box.append(el('strong','本轮问题'),el('p',round.gap.question));
    pass.append(summary);
    queryTrail(box,round,pass,interrupted);
    return pass;
  }

  function gapSummary(item) {
    return ['未覆盖 ' + (item.missing.join('、') || '无'), '有争议 ' + (item.disputed.join('、') || '无')].join('　');
  }

  function independent() {
    if (!data.independent || configuring) return independentSetup();
    const panel = panelFor(panelVersion) || data.independent;
    const {trails, version, revealed, reports, coverage:counts, caution, reviewers = data.reviewers} = panel;
    if (data.prior_panels?.length || data.actions.includes('investigate')) {
      const nav = el('div',null,'paperRow');
      if (data.prior_panels?.length) for (const other of panels()) {
        const control = button('V' + other.version + ' 审读',() => {
          panelVersion = other.version;
          selectedSeat = null;
          draw('independent');
        },other === panel ? 'tool gold' : 'tool');
        control.setAttribute('aria-pressed',other === panel);
        nav.append(control);
      }
      if (data.actions.includes('investigate')) nav.append(configureButton());
      entries.append(nav);
    }
    const done = trails.filter(t => t.sealed).length;
    const box = section('V' + version + ' · 独立审读　' + (revealed ? '三席已公开' : '已封存 ' + done + ' / 3'),
      revealed ? '' : '三席分别检索、精读并寻找反证。各自提交后封存，全部完成再向作者公开。','entry paperCompare');
    const matrix = revealed && counts && coverage(box,counts,panel,reviewers);
    if (panel.adaptive && !revealed) {
      if (panel.priorities.length) box.append(el('small','优先核查 · ' + panel.priorities.join('、')));
      targetList(box,panel);
      if (data.phase === 'gaps') box.append(button('处理缺口 ›',() => draw('pi'),'tool gold'));
    }
    if (caution) box.append(el('p',caution,'paperWarn'));
    entries.append(box);
    const seats = el('div',null,'paperSeats');
    const active = trails.find(t => t.status === 'active');
    const current = trails.find(t => t.seat === selectedSeat) || active ||
      trails.find(t => t.status === 'needs_pi') || trails.find(t => !t.sealed) || trails[0];
    for (const trail of trails) {
      const {seat,row} = trail;
      const person = reviewers[seat-1], stat = counts?.reviewers.find(x => x.seat === seat);
      const review = revealed && reports[seat-1];
      const control = button('',() => inspectTrail(seat),'entry');
      control.setAttribute('aria-pressed',trail === current);
      const status = review ? recommendations[review.recommendation] : trail.sealed ? '已封存' :
        trail.status === 'active' && active !== trail ? '等待审读' :
        seatStates[trail.status] || (trail.phase === 'plan' ? '待检索' : trail.phase === 'done' ? '撰写意见' : progress[trail.phase]);
      const badge = el('span',status,trail.status === 'needs_pi' ? 'chip gold' : 'chip');
      if (review) badge.dataset.verdict = review.recommendation;
      control.append(reviewerHeader(person.name,seat),el('small',profileName(person.profile)),badge);
      if (panel.adaptive) {
        const meter = el('progress');
        meter.max = trail.budget;
        meter.value = trail.used;
        meter.setAttribute('aria-label',person.name + '的审读额度已用');
        control.append(el('small',trail.rounds.length + ' 轮 · 已用 ' + trail.used + ' / ' + trail.budget + ' 点'),meter);
        if (!stat) control.append(el('small','对照 ' + trail.covered + ' / ' + panel.targets.length + ' 段'));
      }
      if (stat) control.append(el('small','已核对 ' + stat.verified + ' 篇 · 独有 ' + stat.exclusive +
        ' · 反证 ' + stat.contradicts + (stat.gap ? ' · 缺少直接依据' : '')));
      else if (row && !panel.adaptive) control.append(el('small','检索 ' + row.searches.length + ' 次 · 已读 ' +
        row.papers.filter(p => p.status === 'read').length + ' 篇'));
      seats.append(control);
    }
    entries.append(seats);
    if (matrix) entries.append(matrix);
    const {seat,row} = current;
    const person = reviewers[seat-1];
    const intro = section(person.name + ' · 检索策略',person.strategy);
    intro.id = 'paperTrail';
    intro.querySelector('h3').tabIndex = -1;
    intro.append(el('small',person.profile + ' · ' + profileName(person.profile)));
    if (current.reason && current.status !== 'active') intro.append(el('p',current.reason));
    if (active && active !== current) intro.append(button('跟随当前席 ›',() => inspectTrail(null),'tool'));
    const gap = panel.pending?.find(item => item.seat === seat);
    if (gap && (!revealed || current.status === 'closed')) {
      intro.append(el('p',(revealed ? '结束检索时 · ' : '') + gapSummary(gap)));
    }
    entries.append(intro);
    if (revealed) entries.append(report(reports[seat-1],data.drafts.find(d => d.version === version+1)));
    if (panel.adaptive) {
      for (let i = current.rounds.length-1; i >= 0; i--) {
        const pass = passRecord(panel,current,i);
        pass.open = i === current.rounds.length-1;
        entries.append(pass);
      }
    } else if (row) queryTrail(section('检索记录 · ' + stage(row),row.gap.question),row);
  }

  function checks(draft) {
    const scope = section('核对范围', data.check_note, 'entry sel');
    if (draft) for (const check of draft.checks) scope.append(el('p',check));
    if (draft?.claim_rows) scope.append(button('查看逐条论断与依据 ›',() => draw('claims'),'tool gold'));
    const sources = data.sources.filter(source => draft?.source_ids?.includes(source.id) ??
      (!draft || source.kind !== 'full text'));
    entries.append(scope, el('h3',(draft ? 'V' + draft.version + ' · ' : '') + '证据来源 · ' + sources.length));
    const kinds = {'local note':'本地笔记', 'article excerpts':'论文原文节选',
      'arXiv abstract':'arXiv 摘要', model:'模型资料', dataset:'数据集资料', 'full text':'已核对全文'};
    for (const source of sources) {
      const item = section(source.id + ' · ' + source.title);
      item.dataset.reference = source.id;
      item.tabIndex = -1;
      const note = source.kind === 'local note';
      item.append(el('span',kinds[source.kind] || source.kind,note ? 'chip gold' : 'chip'));
      if (/^https:\/\//i.test(source.url)) {
        const link = el('a', note ? '查看关联链接 ↗' : '查看来源 ↗');
        link.href = source.url;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        item.append(link);
      }
      if (note) item.append(el('p','本地笔记可能包含阅读者的判断。逐字核对仅覆盖笔记内容，不能据此认定为论文原文。'));
      const quote = draft?.quotes?.[source.id];
      if (quote) {
        item.append(el('small','V' + draft.version + (note ? ' 引用的笔记摘录' : ' 引用摘录')),el('blockquote',quote));
      }
      if (source.kind === 'full text') comparison(item,source,draft);
      if (source.discovery && quote) item.append(article(source,draft));
      const excerpt = draft?.excerpts?.[source.id] ?? source.excerpt;
      if (excerpt) {
        const details = el('details');
        details.append(el('summary',note ? '查看存档笔记片段' : '查看存档片段'),el('p',excerpt));
        item.append(details);
      }
      entries.append(item);
    }
    entries.append(el('small','原始证据 SHA-256 · ' + data.evidence_sha256));
    if (draft?.input_sha256) entries.append(el('small','本版写作材料 SHA-256 · ' + draft.input_sha256));
  }

  function exports(draft) {
    const box = section('已批准 V' + draft.version + ' · ' + draft.title, '文件仅供本地下载，未对外投稿。','entry sel');
    const row = el('div',null,'paperRow');
    for (const [name,path] of [['整包 ZIP','manuscript.zip'],['论文 HTML','paper.html'],
      ['正文 MD','paper.md'],['评审记录 JSON','history.json']]) {
      const link = el('a',name,path === 'manuscript.zip' ? 'cmd gold' : 'cmd');
      link.href = 'paper/' + path;
      link.download = path;
      row.append(link);
    }
    box.append(row);
    entries.append(box);
  }

  function researchScope() {
    return '允许研究员向 arXiv 和 Hugging Face Papers 发送公开检索词并获取论文正文。'
      + '最多 2 轮、4 次关键词检索、4 篇论文。研究员、作者和评审合计最多追加 '
      + data.research_limit + ' 次模型调用，计入项目预算。送审前的逐条核证与补读另按核证额度执行。不重跑留出集。';
  }

  function credentials(form, fields, profiles, reader) {
    const keys = data.keys.filter(k => profiles.has(k.id) || reader === k.id);
    if (keys.length) form.append(el('small','核对密钥接收地址。仅在授权模型调用时提交，切换页面后需重新填写。'));
    for (const key of keys) {
      const label = el('label',key.id + ' · ' + key.provider + ' / ' + key.model);
      const input = el('input');
      input.type = 'password';
      input.autocomplete = 'off';
      if (!profiles.has(key.id)) label.append(' · 仅联网补证时使用');
      input.required = key.required;
      input.placeholder = key.required ? '请输入 API 密钥' : 'API 密钥（选填）';
      input.oninput = () => input.setCustomValidity('');
      fields.set(key.id,input);
      label.append(el('small',key.origin),input);
      form.append(label);
    }
  }

  function collectKeys(fields, profiles) {
    const keys = Object.create(null);
    for (const [id,input] of fields) {
      if (!profiles.has(id)) continue;
      input.setCustomValidity(input.required && !input.value.trim() ? '请填写 API 密钥。' : '');
      if (!input.reportValidity()) return;
      if (input.value.trim()) keys[id] = input.value.trim();
    }
    return keys;
  }

  function reviewerHeader(name, seat) {
    const head = el('span',null,'paperSeatName');
    const person = view().team?.members.find(m => m.role === 'judge' && m.name === name);
    head.append(sprite(el('i'),'p' + (person?.avatar ?? 2),1.8),el('b',name),el('small','评审 ' + seat));
    return head;
  }

  const networkScope = '向 arXiv 和 Hugging Face Papers 发送公开检索词及论文编号。所选模型会收到稿件正文、引文、封存结果和相关论文内容。';
  const panelScope = '报告、修稿与复审另预留至多 22 次模型尝试（含纠错和一次退修）。所有模型调用仍受个人、角色和项目预算约束。不重跑实验。';

  function budgetField(parent, extend = false, claims = false) {
    const title = claims ? (extend ? '追加核证额度' : '逐条核证额度') : (extend ? '每个待处理席位追加' : '每席审读额度');
    const label = el('label',title,'paperAllowance');
    const input = el('input');
    input.id = claims ? 'claimBudget' : 'paperBudget';
    input.type = 'number';
    input.inputMode = 'numeric';
    input.min = 1;
    input.max = 10000;
    input.required = true;
    input.value = claims ? claimAllowance : allowance;
    input.oninput = () => {
      if (claims) claimAllowance = input.value;
      else allowance = input.value;
    };
    label.append(input,'点',el('small',claims
      ? '作者送审前逐句核对。每次核证、改写、检索或取文各用 1 点，含重试。正式撰稿和评审另计。'
      : '各席分开计。审读期间每次模型请求、关键词检索或获取正文各用 1 点，按剩余额度调整轮数。'));
    parent.append(label);
    return input;
  }

  function independentSetup() {
    if (!data.actions.includes('investigate')) {
      entries.append(section('独立审读','有可供审阅的稿件后，PI 可在此分别指定三位评审的模型和检索策略。'));
      return;
    }
    const scope = '评审围绕未覆盖段落和争议引文调整检索、阅读全文并寻找反证，互不查看对方的摘录与意见。证据不足时由 PI 决定如何继续。';
    const form = el('fieldset'), cards = el('div',null,'paperSeats');
    cards.id = 'paperReviewers';
    const status = section('独立审读 · V' + latest().version,scope,'entry sel');
    form.append(status,cards);
    const info = el('div',null,'entry'), destinations = el('div'), fields = new Map();
    const writer = data.writers[0];
    setup ??= data.reviewers.map(({profile,strategy}) => ({profile,strategy}));
    const profiles = () => new Set([writer.profile,...setup.map(r => r.profile)]);
    const warning = el('small');
    const refreshProfiles = () => {
      const matching = new Set(setup.map(r => profileName(r.profile))).size < setup.length;
      warning.textContent = matching ? '有评审使用相同厂商与模型。即使分开检索，仍可能有共同盲点。' : '';
      warning.hidden = !matching;
      fields.clear();
      destinations.replaceChildren();
      credentials(destinations,fields,profiles());
    };
    const strategies = data.reviewers.map(({name},i) => {
      const card = el('div',null,'entry'), current = setup[i];
      const choose = el('select'), destination = el('small'), strategy = el('textarea');
      for (const id of data.review_profiles) {
        const option = el('option',id + ' · ' + profileName(id));
        option.value = id;
        choose.append(option);
      }
      choose.value = current.profile;
      choose.required = true;
      choose.setAttribute('aria-label',name + '的模型配置');
      const describe = () => {
        const profile = profileInfo(choose.value);
        destination.textContent = [profileName(choose.value),profile?.origin].filter(Boolean).join(' · ');
      };
      choose.onchange = () => {
        current.profile = choose.value;
        describe();
        refreshProfiles();
      };
      describe();
      strategy.rows = 3;
      strategy.maxLength = 500;
      strategy.required = true;
      strategy.value = current.strategy;
      strategy.setAttribute('aria-label',name + '的检索策略');
      strategy.oninput = () => {
        current.strategy = strategy.value;
        strategy.setCustomValidity('');
      };
      const model = el('label','模型配置'), plan = el('label','检索策略');
      model.append(choose,destination);
      plan.append(strategy);
      card.append(reviewerHeader(name,i+1),model,plan);
      cards.append(card);
      return strategy;
    });
    refreshProfiles();
    status.append(warning);
    if (data.independent) status.append(inspectButton());
    const budget = budgetField(form);
    const claims = budgetField(form,false,true);
    info.append(el('strong','授权范围 · 作者 ' + writer.name + ' · ' + profileName(writer.profile)),
      el('p',networkScope + panelScope),el('small','策略限单行 500 字，请勿填写密钥或私密信息。'));
    const note = el('textarea'), label = el('label','PI 意见（可选，将发给三位评审）');
    note.id = 'paperReason';
    note.maxLength = 800;
    note.rows = 2;
    note.value = feedback;
    note.oninput = () => { feedback = note.value; note.setCustomValidity(''); };
    label.append(note);
    const launch = button(actions.investigate, () => {
      if (sending) return;
      for (const input of [...strategies,note]) {
        const leak = [...fields.values()].some(f => f.value.trim() && input.value.includes(f.value.trim()));
        const invalid = input !== note && (!input.value.trim() || /[\r\n]/.test(input.value));
        input.setCustomValidity(leak ? '请移除密钥。' : invalid ? '请填写单行检索策略。' : '');
        if (!input.reportValidity()) return;
      }
      for (const choice of cards.querySelectorAll('select')) if (!choice.reportValidity()) return;
      if (!budget.reportValidity() || !claims.reportValidity()) return;
      const keys = collectKeys(fields,profiles());
      if (!keys || !confirm('确认授权 V' + latest().version + ' 独立审读与修订，每席 ' +
        budget.valueAsNumber + ' 点，作者另有 ' + claims.valueAsNumber + ' 点可联网核证？\n\n' + networkScope + panelScope)) return;
      for (const input of fields.values()) input.value = '';
      const reviewers = setup.map(r => ({profile:r.profile,strategy:r.strategy.trim()}));
      submit('investigate',note.value.trim(),keys,reviewers,budget.valueAsNumber,claims.valueAsNumber);
    },'cmd gold');
    launch.dataset.action = 'investigate';
    const row = el('div',null,'paperRow');
    const editBudget = button('',() => {
      budget.focus();
      budget.scrollIntoView({block:'center'});
    },'tool');
    function showBudget() {
      editBudget.textContent = budget.validity.valid ? '每席 ' + budget.valueAsNumber + ' 点 · 调整' : '请设置额度';
    }
    budget.addEventListener('input',showBudget);
    showBudget();
    row.append(launch,editBudget);
    form.append(info,destinations,label,row);
    entries.append(form);
  }

  function gapDecision() {
    const panel = data.independent;
    const box = section('V' + panel.version + ' · 待处理的证据缺口',
      '追加额度后，待处理席位按 PI 指导继续检索。保留缺口将结束检索，由各席提交报告、作者修稿、三席复审，仍需 PI 批准导出。','entry sel');
    box.id = 'paperGaps';
    const group = el('div',null,'paperSeats');
    for (const trail of panel.trails) {
      const {seat,used,budget,status,rounds,reason} = trail;
      const gap = panel.pending.find(item => item.seat === seat);
      const card = el('div',null,'entry');
      card.append(reviewerHeader(data.reviewers[seat-1].name,seat),el('strong',seatStates[status]),
        el('small',rounds.length + ' 轮 · 已用 ' + used + ' / ' + budget + ' 点'));
      if (gap) card.append(el('p',gapSummary(gap)));
      if (reason) card.append(el('p',reason));
      card.append(button('查看本席记录 ›', () => {
        panelVersion = panel.version;
        inspectTrail(seat);
      },'tool'));
      group.append(card);
    }
    box.append(group);
    targetList(box,panel);
    entries.append(box);
  }

  function permissions(form, fields) {
    const scope = section('写作与评审 · 授权范围',
      '向下列配置的模型发送研究问题、方案、文献摘录、配对数值与统计摘要、稿件及 PI 反馈。不会发送原始数据集或实验代码，不重跑留出集。','entry sel');
    if (data.actions.includes('explore')) {
      scope.append(el('strong','单独授权 · 联网补证与写作'),el('p',researchScope()),
        el('small','模型会接收所选文献正文。请勿在 PI 意见中填写不适合公开检索的内容。'));
    } else if (data.actions.includes('resume') && data.claims) {
      scope.append(el('p',data.claims.online ? '从断点继续，沿用已授权的联网核证范围。' : '从断点继续，核证仍仅用存档。'));
    }
    scope.append(el('small','可用金额包含写作预留，评审和研究员仅可用未预留余额。恢复时重试也可能产生费用。'));
    form.append(scope);
    team(form);
    credentials(form,fields,new Set(data.writers.map(m => m.profile)),withReader() && data.reader.profile);
  }

  function decision() {
    const gaps = data.phase === 'gaps';
    const funding = data.phase === 'evidence';
    const offline = action => action === 'start' || (action === 'fund' && !data.claims.online);
    if (gaps) gapDecision();
    if (!gaps) claimStatus(entries);
    if (approved() && !gaps && !funding) exports(approved());
    const draft = latest();
    if (!gaps && !funding && (data.independent || data.actions.includes('investigate'))) {
      const info = section('独立审读 · V' + (data.independent?.version || draft.version),
        !data.independent ? '为每位评审选择模型与检索策略，主动查找反例。' :
          data.independent.revealed ? '三份报告已公开，可对照段落查看反证和证据缺口。' : '各席意见保密，三份报告完成后一起公开。');
      if (data.independent && data.actions.includes('investigate')) info.append(configureButton(),' ');
      info.append(inspectButton());
      entries.append(info);
    }
    const available = data.actions.filter(a => a !== 'investigate');
    if (available.length) {
      const form = el('fieldset');
      const fields = new Map(), note = el('textarea'), row = el('div',null,'paperRow');
      const needsCalls = action => claimActions.includes(action) || ['resume','extend','conclude'].includes(action);
      if (draft && draft !== approved() && !gaps) {
        const votes = draft.reviews.map(r => r.reviewer + ' · ' + recommendations[r.recommendation]).join('　');
        const summary = section('当前稿件 V' + draft.version + ' · ' + draft.title,votes);
        summary.append(button('查看本轮评审 ›', () => { pinned = null; draw('reviews'); },'tool'));
        form.append(summary);
      } else if (!draft) form.append(section('研究问题',data.question));
      let budget, claims;
      if (available.some(a => claimActions.includes(a))) {
        claims = budgetField(form,funding,true);
        if (available.some(offline)) form.append(el('small','仅用存档写作时不检索新文献。证据不足的表述会被收窄或提交 PI 判断。'));
        if (available.some(a => !offline(a) && claimActions.includes(a)))
          form.append(el('small','授权联网后，作者可针对证据不足的论断追加检索、精读和改写。' + networkScope));
      }
      if (gaps) {
        budget = budgetField(form,true);
        form.append(el('small','仅续查时追加点数。'+networkScope+panelScope));
        credentials(form,fields,new Set(data.writers.map(m => m.profile)));
      } else if (data.actions.some(needsCalls)) permissions(form,fields);
      const caution = !gaps && [data.independent?.caution,data.research?.caution].filter(Boolean).join(' ');
      const needsNote = caution || draft?.reviews.some(r => r.recommendation === 'revise');
      if (caution) form.append(el('p',caution,'paperWarn'));
      if (!gaps && draft?.reviews.some(r => r.recommendation === 'reject')) {
        form.append(el('p','本轮存在拒稿意见，不能批准导出。','paperWarn'));
      } else if (!gaps && draft?.reviews.some(r => r.audit?.citations === 'unsupported' || r.audit?.novelty === 'overstated')) {
        form.append(el('p','评审指出引证缺少支撑或夸大创新性，不能批准导出。','paperWarn'));
      }
      const label = el('label','PI 意见');
      note.id = 'paperReason';
      note.rows = 2;
      note.maxLength = 800;
      note.placeholder = '请写明主要判断或希望改动的内容，勿填写密钥';
      if (data.actions.includes('explore')) note.placeholder = '可选填补证重点，例如核对最相近的方法和反例。请勿填写密钥。';
      note.value = feedback;
      note.oninput = () => {
        feedback = note.value;
        note.setCustomValidity('');
      };
      label.append(note);
      if (gaps) label.append(el('small','必填。续查指导请写成一行，将发给所有待处理席位，勿夹带其他席位的检索结果、摘录或意见。'));
      if (available.includes('audit')) label.append(el('small','逐条核证需说明关注点。原稿保留，修订后由三席复审，仍需 PI 批准导出。'));
      if (funding) label.append(el('small','请说明追加核证的原因和核对重点。原有依据与核证进度保留。'));
      if (data.actions.includes('revise')) label.append(el('small','退回修订需说明修改要求，将再执行一轮写作与评审。'));
      if (data.actions.includes('approve') && needsNote) {
        label.append(el('small','仍有证据或评审意见待确认，批准导出需写明理由。'));
      }
      form.append(label);
      if (data.actions.includes('stop')) form.append(el('small','结束写作将停止新调用，已发出的请求仍需结算。'));
      for (const action of available) {
        const control = button(actions[action], () => {
          if (sending) return;
          const reason = note.value.trim();
          if (action === 'extend' && /[\r\n]/.test(reason)) {
            note.setCustomValidity('请将续查指导写在一行内。');
            note.reportValidity();
            return;
          }
          if (!reason && (['revise','extend','conclude','audit','fund'].includes(action) || (action === 'approve' && needsNote))) {
            note.setCustomValidity('请补充 PI 意见。');
            note.reportValidity();
            return;
          }
          if ([...fields.values()].some(input => input.value.trim() && reason.includes(input.value.trim()))) {
            note.setCustomValidity('请从 PI 意见中移除密钥。');
            note.reportValidity();
            return;
          }
          if (action === 'stop' && !confirm('确认结束写作？已产生的稿件与评审会保留，之后无法继续修订。')) return;
          if (action === 'extend' && !budget.reportValidity()) return;
          const checkClaims = claimActions.includes(action);
          if (checkClaims && !claims.reportValidity()) return;
          const profiles = new Set(data.writers.map(m => m.profile));
          if (withReader() && (action === 'explore' || data.research?.enabled)) profiles.add(data.reader.profile);
          const keys = needsCalls(action) ? collectKeys(fields,profiles) : {};
          if (!keys) return;
          if (checkClaims) {
            const mode = offline(action) ? '仅用存档，不检索新文献。模型仍会接收稿件和封存证据。' : networkScope;
            const scope = (action === 'explore' ? researchScope() + '\n' : '') + mode;
            if (!confirm('确认' + actions[action] + '，' + (funding ? '追加' : '分配') + claims.valueAsNumber +
              ' 点用于逐条核证？\n\n' + scope + '正式撰稿和评审另计。')) return;
          }
          if (action === 'extend' && !confirm('确认给每个待处理席位追加 ' + budget.valueAsNumber +
            ' 点并继续检索？\n\n' + networkScope)) return;
          if (action === 'conclude' && !confirm('确认保留证据缺口，结束检索并进入报告、修稿与复审？\n\n' + panelScope)) return;
          for (const input of fields.values()) input.value = '';
          submit(action, reason, keys, undefined, action === 'extend' ? budget.valueAsNumber : undefined,
            checkClaims ? claims.valueAsNumber : undefined);
        }, ['explore','approve','resume','extend','fund'].includes(action) || (action === 'start' && !data.actions.includes('explore'))
          || (action === 'audit' && !available.includes('approve'))
          ? 'cmd gold' : 'cmd');
        control.dataset.action = action;
        row.append(control);
      }
      form.append(row);
      entries.append(form);
    }
    if ((gaps || funding) && approved()) exports(approved());
    if (data.decisions.length) entries.append(el('h3','PI 决策记录'));
    for (const item of [...data.decisions].reverse()) {
      const title = (item.draft ? 'V' + item.draft + ' · ' : '') + (actions[item.action] || item.action);
      const amount = item.budget ? ' · ' + (item.action === 'extend' ? '待处理席位各追加 ' : '每席 ') + item.budget + ' 点' : '';
      entries.append(section(title + amount + (item.claim_budget ? ' · 核证 ' + item.claim_budget + ' 点' : ''),item.reason));
    }
  }

  function draw(selected, updating = false, sentence) {
    const top = updating ? entries.scrollTop : 0;
    const filter = updating && $('#paperClaimQuery');
    const refocus = filter && document.activeElement === filter;
    // Preserve expanded and collapsed rows while live updates add rounds to the top.
    const details = () => entries.querySelectorAll('details[data-claim],details[data-target],details[data-round],details[data-audit]');
    const prior = new Map();
    if (updating) for (const line of details()) prior.set(JSON.stringify(line.dataset),line.open);
    if (selected !== 'independent') configuring = false;
    tab = selected;
    for (const control of tabs) {
      const active = control.dataset.tab === tab;
      control.classList.toggle('active',active);
      control.setAttribute('aria-pressed',active);
      if (active) entries.setAttribute('aria-label',control.textContent);
    }
    next.hidden = tab === 'pi' || (data.phase === 'stopped' && !approved());
    next.textContent = approved() && !data.actions.length ? '下载文件 ›' : 'PI 决策 ›';
    const draft = data.drafts.find(d => d.version === pinned) || latest();
    versions.hidden = !draft || ['live','pi','research','independent'].includes(tab);
    versions.replaceChildren();
    if (!versions.hidden) {
      const currentCheck = tab === 'claims' && data.claims && data.claims.version !== latest().version;
      for (const item of data.drafts) {
        const selected = item === draft && (!currentCheck || pinned != null);
        const pick = button('V' + item.version, () => {
          pinned = item.version;
          draw(tab);
        },selected ? 'tool gold' : 'tool');
        pick.setAttribute('aria-pressed',selected);
        versions.append(pick);
      }
      if (currentCheck) {
        const current = button('当前核证 ›',() => { pinned = null; draw('claims'); },pinned == null ? 'tool gold' : 'tool');
        current.setAttribute('aria-pressed',pinned == null);
        versions.append(current);
      } else versions.append(el('small',draft === latest() ? '当前稿件' : '历史稿件 · 最新 V' + latest().version));
    }
    // Never reload a manuscript in place while new reviews or versions arrive.
    if (updating && tab === 'draft' && draft && entries.querySelector('iframe')) return;
    entries.classList.toggle('paperReader',tab === 'draft' && !!draft);
    entries.replaceChildren();
    if (tab === 'live') live();
    else if (tab === 'pi') decision();
    else if (tab === 'research') research();
    else if (tab === 'independent') independent();
    else if (tab === 'claims') {
      claimsView.render(entries,data,pinned,authorizeClaims,() => draw('pi'),(version,id) => {
        pinned = version;
        draw('draft',false,id);
      },filter);
      if (refocus && filter.isConnected) filter.focus({preventScroll:true});
    }
    else if (tab === 'checks') checks(draft);
    else if (!draft) entries.append(section('等待首稿', '稿件完成后，可在这里查看正文、图表和每轮评审。'));
    else if (tab === 'draft') preview(draft,sentence);
    else reviews(draft);
    if (updating) for (const line of details()) line.open = prior.get(JSON.stringify(line.dataset)) ?? line.open;
    entries.scrollTop = top;
  }

  function showError(message) {
    error.hidden = !message;
    error.textContent = message || '';
  }

  // The project cursor stops at archive. Only the desk can confirm an exportable version.
  let loadError = '';
  function overview() {
    if (loadError || !data) return {
      status:loadError ? '需检查' : '正在核验', title:'实验已归档', pending:!!loadError,
      message:loadError || '正在核对写作材料与论文记录。', hint:'查看论文工作台 ›'
    };
    const phase = data.phase, saved = approved()?.version;
    const checking = ['audit','plan','read','repair'].includes(data.claims?.stage);
    const version = checking ? data.claims.version : latest()?.version;
    const prefix = phase === 'running' && !checking ? '已提交 V' : 'V';
    const hints = {
      ready:'查看证据并授权写作', running:'查看写作与评审进度', decision:'查看评审并决定下一步',
      gaps:'处理审读缺口', evidence:'检查论断与核证额度', approved:'下载论文与评审记录',
      blocked:'检查中断原因与预算', stopped:'查看写作记录'
    };
    return {phase, events:data.events, status:phases[phase], message:data.message, pending:pending() || phase === 'ready',
      title:phase === 'ready' ? '实验已归档' : '论文工作台' + (version ? ' · ' + prefix + version : ''),
      hint:hints[phase] + (saved && phase !== 'approved' ? ' · V' + saved + ' 仍可下载' : '') + ' ›'};
  }

  function paint(result, success = false) {
    const changed = result.version !== data?.version || result.evidence_sha256 !== data?.evidence_sha256;
    if (data && latest()?.version !== result.drafts.at(-1)?.version) feedback = '';
    const recovered = !!loadError;
    loadError = '';
    data = result;
    if (changed || recovered) displayState();
    if (!desk.open) return;
    const round = $('#paperRound');
    round.hidden = !data.research?.rounds.length;
    round.textContent = round.hidden ? '' : data.research.rounds.length;
    if (!round.hidden) round.setAttribute('aria-label','已启动 ' + round.textContent + ' 轮');
    const remaining = data.remaining_usd.toLocaleString('en-US',{maximumFractionDigits:6});
    $('#paperStatus').textContent = '调用 ' + data.calls + ' / ' + data.limit + '　可用 $' + remaining;
    $('#paperPhase').textContent = phases[data.phase];
    const checking = data.phase === 'running' && ['audit','plan','read','repair'].includes(data.claims?.stage);
    $('#paperTabs [data-tab=claims]').classList.toggle('pending',checking || data.phase === 'evidence');
    $('#paperNow').textContent = data.message;
    $('#paperBanner').classList.toggle('pending',pending() || data.phase === 'ready');
    if (!tab || success) {
      pinned = null;
      configuring = false;
      allowance = '24';
      claimAllowance = '48';
      setup = panelVersion = selectedSeat = null;
      feedback = '';
      const runningTab = data.claims && data.claims.stage !== 'waiting' ? 'claims' :
        data.independent ? 'independent' : data.research?.enabled ? 'research' : 'live';
      draw(data.phase === 'running' ? runningTab : data.phase === 'decision' ? 'draft' : 'pi');
    } else if (changed) {
      draw(tab,true);
    }
    if (data.phase === 'running') timer = setTimeout(read, 1400);
  }

  async function read(postError) {
    if (request || sending || !view()?.paper_available) return;
    request = new AbortController();
    const {signal} = request;
    clearTimeout(timer);
    try {
      const response = await fetch('api/paper',{cache:'no-store',redirect:'error',signal});
      const result = await response.json();
      if (!response.ok) {
        loadError = result.error || '无法核验写作材料。';
        showError(loadError);
        $('#paperPhase').textContent = '无法核验';
        $('#paperNow').textContent = '';
        versions.hidden = next.hidden = true;
        entries.replaceChildren(button('重新核验',() => read(),'cmd'));
        tab = data = null;
        displayState();
        return;
      }
      showError(postError);
      paint(result);
    } catch {
      if (signal.aborted) return;
      loadError = '未能读取论文记录，正在重连。';
      showError(loadError);
      displayState();
      if (desk.open) timer = setTimeout(read,2500);
    } finally {
      if (!signal.aborted) request = null;
    }
  }

  async function submit(action, reason, keys, reviewers, budget, claimBudget) {
    sending = true;
    request?.abort();
    request = null;
    clearTimeout(timer);
    desk.setAttribute('aria-busy','true');
    entries.querySelector('fieldset').disabled = true;
    showError('');
    try {
      const response = await fetch('api/paper', {
        method:'POST',redirect:'error',
        headers:{'Content-Type':'application/json','X-CSRF-Token':view().csrf},
        body:JSON.stringify({action,reason,keys,reviewers,budget,claim_budget:claimBudget,
          version:data.version,evidence_sha256:data.evidence_sha256})
      });
      const result = await response.json();
      if (!response.ok) {
        sending = false;
        return await read(result.error || '未提交，请核对当前版本。');
      }
      paint(result,true);
    } catch {
      sending = false;
      await read('未确认提交结果，请核对最新进度。');
    } finally {
      sending = false;
      desk.removeAttribute('aria-busy');
      const form = entries.querySelector('fieldset');
      if (form) form.disabled = false;
    }
  }

  function show() {
    if (desk.open || !view()?.paper_available) return;
    desk.showModal();
    $('#paperPhase').textContent = '正在读取论文记录…';
    read();
  }
  $('#closePaper').onclick = () => desk.close();
  desk.onclose = () => {
    clearTimeout(timer);
    articles.clear();
    configuring = false;
    allowance = '24';
    claimAllowance = '48';
    tab = pinned = selectedSeat = setup = panelVersion = null;
    feedback = '';
    entries.replaceChildren();
    versions.hidden = next.hidden = true;
    $('#paperNow').textContent = $('#paperStatus').textContent = '';
    showError('');
    refresh();
  };
  for (const control of tabs) control.onclick = () => {
    if (tab && !sending && control.dataset.tab !== tab) draw(control.dataset.tab);
  };
  next.onclick = () => draw('pi');
  return {show,overview,label:() => loadError ? '重新核验 ›' : label(),update:() => { if (!desk.open) read(); }};
};
