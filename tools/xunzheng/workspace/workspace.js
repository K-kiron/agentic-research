// The server owns the project. SSE only invalidates the view; snapshots pair public data
// with a committed cursor. The first-trial archive and its clock are never loaded here.
(() => {
  'use strict';
  const $ = selector => document.querySelector(selector);
  const panel = $('#panel'), body = $('.modalBody');
  const stages = {reading:'文献', review:'评审', design:'设计', experiment:'实验', writing:'写作'};
  const statuses = {running:'研究中', waiting:'待 PI 决策', complete:'已完成', stopped:'已停止', blocked:'需检查'};
  const verbs = {select:'确认选题', supplement:'补充证据', revise:'修改题目', execute:'批准实验',
    increase:'增加预算', stop:'停止研究', pause:'暂停研究', resume:'继续研究',
    save_team:'保存团队', launch:'启动研究', reconfigure:'重新组队', retry_search:'继续检索',
    provision:'批准准备环境', pilot:'批准试跑', iterate:'迭代实验', redesign:'重新设计', retry:'重新检查环境',
    seal:'锁定方案并验证', analyze:'重新分析', finish:'归档实验'};
  const crew = [
    ['撰写员', '拟题与写作', ['agenda', 'proposal', 'synthesis']],
    ['研究员', '文献与设计', ['literature', 'gap', 'design']],
    ['评审员', '投票与复核', ['judge', 'review']],
    ['实验员', '实现与评估', ['ideate', 'implement', 'evaluator']]
  ];
  const roleIndex = role => crew.findIndex(([, , roles]) => roles.includes(role));
  const roleName = role => role === 'connection' ? '连接测试' : crew[roleIndex(role)]?.[0] || role || '项目';
  const usd = n => '$' + (n / 1e6).toLocaleString('en-US', {minimumFractionDigits:2, maximumFractionDigits:6});
  const clock = at => new Date(at).toLocaleTimeString('zh-CN', {hour12:false});
  let current, held, writing, stream, refreshing, retry, pending = false, online = false, activeDecision;
  const view = () => held || current;
  const canSend = () => current && online && !pending && !held;
  const finished = state => ['complete','blocked','stopped'].includes(state.status);

  function el(tag, text, cls) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }
  function button(label, click, cls='cmd') {
    const node = el('button', label, cls);
    node.type = 'button';
    node.onclick = click;
    return node;
  }

  // Coordinates in the existing Xunzheng sprite sheets.
  const sprites = {
    locomotive:[34,9,84,63], books:[779,13,56,49], bulb:[556,13,44,51],
    log:[1001,529,56,56], ticket:[1290,793,79,62], letter:[833,388,75,56],
    p0:[43,630,118,106], p1:[511,630,118,106], p2:[43,776,118,106], p3:[511,776,118,106],
    r0:[182,631,41,35], r1:[645,631,44,38], r2:[181,771,41,46], r3:[656,774,39,39]
  };
  function sprite(node, key, height) {
    const [x,y,w,h] = sprites[key], alt = key === 'letter', width = alt ? 1585 : 1586;
    node.classList.add('icon', 'sym-' + key);
    if (alt) node.classList.add('alt');
    node.setAttribute('aria-hidden', 'true');
    node.style.width = height*w/h + 'em';
    node.style.height = height + 'em';
    node.style.backgroundSize = (width/w*100) + '% ' + (992/h*100) + '%';
    node.style.backgroundPosition = (x/(width-w)*100) + '% ' + (y/(992-h)*100) + '%';
    return node;
  }
  document.querySelectorAll('i[class^="sym-"]').forEach(node =>
    sprite(node, node.className.slice(4), 1.25));
  const teams = window.teamTools({el, button, sprite, open, body, panel, section, submit, view, notice,
    usd, figure, canSend, bind:id => {activeDecision = id; displayState();}});
  const paper = window.paperTools({el, button, section, sprite, view, clock, refresh, displayState});
  const showPaper = () => held ? inbox() : paper.show();
  const lab = window.experimentTools({el, button, section, view, clock, inbox, showPaper,
    editing:() => panel.open && activeDecision && activeDecision === view().decision?.id});
  function inspectCrew(i) {
    if (!view()) return;
    if (view().team) teams.show(i);
    else openLog(i);
  }
  const parties = crew.map(([name, job], i) => {
    const hit = el('button');
    hit.setAttribute('aria-label', name);
    hit.title = name;
    $('#station').append(hit);
    const portrait = el('span', null, 'portraitBox');
    portrait.append(sprite(el('i'), 'p'+i, 3.42));
    const info = el('span', null, 'partyInfo');
    const title = el('b'), status = el('small'), line = el('span', job, 'taskLine');
    const label = document.createTextNode(name);
    title.append(sprite(el('i'), 'r'+i, 1.04), label, status);
    const count = el('span', null, 'roleCount');
    info.append(title, line, count);
    const card = button('', () => inspectCrew(i), 'party');
    card.append(portrait, info);
    $('.partyGrid').append(card);
    return {card, line, count, status, label, hit};
  });
  const scene = window.station($('#station'), -1, inspectCrew, matchMedia('(prefers-reduced-motion: reduce)').matches);
  const steps = Object.values(stages).map(name => {
    const node = el('li');
    node.append(el('span', '', 'orb'), name);
    $('.path').append(node);
    return node;
  });

  function progress(state) {
    const complete = writing ? writing.phase === 'approved' : state.status === 'complete';
    const idx = complete ? steps.length : writing ? steps.length - 1 : Object.keys(stages).indexOf(state.stage);
    const archiveOnly = state.lab && !['isolated','configured','hub'].includes(state.lab.kind);
    steps.at(-1).lastChild.textContent = archiveOnly ? '归档' : writing ? '论文' : stages.writing;
    steps.forEach((node, i) => {
      node.className = i < idx ? 'past' : i === idx ? 'now' : '';
      node.firstChild.textContent = i < idx ? '✓' : i+1;
      if (i === idx) node.setAttribute('aria-current','step');
      else node.removeAttribute('aria-current');
    });
    $('.path').style.setProperty('--pct', Math.max(0, Math.min(1, idx/(steps.length-1)))*100 + '%');
    const active = state.status === 'running' && !state.safe_paused ?
      teams.crewIndex(state) ?? roleIndex(state.role) : -1;
    const latest = state.events.at(-1);
    parties.forEach(({card, line, count, status}, i) => {
      const own = state.events.filter(e => roleIndex(e.role) === i);
      card.classList.toggle('working', i === active);
      status.textContent = i === active ? '进行中' : (own.length ? '待命' : '等待');
      line.textContent = own.at(-1)?.message || crew[i][1];
      count.textContent = own.length ? '近期动态 · ' + own.length : '查看分工';
      card.title = line.textContent;
    });
    if (state.team) teams.progress(state,parties,active);
    scene.update({
      busy: active < 0 ? [] : [active], focus: active, seq:state.seq, paused: !!held || !online,
      kind: complete ? 'done' : latest?.kind,
      status: complete ? 'derived' : (writing?.phase || state.status) === 'blocked' ? 'failed' : ''
    });
  }

  function showBudget(state) {
    const b = state.budget;
    $('#balance').textContent = !b ? '正在读取预算' :
      (state.demo ? '模拟预算' : '模型预算') + '　' + usd(b.spent) + ' / ' + usd(b.cap)
      + '　可用 ' + usd(b.available);
    const amounts = b ? [b.spent,b.reserved,b.unknown,b.holdback] : [];
    document.querySelectorAll('#budget i').forEach((part, i) => {
      const pct = b?.cap ? amounts[i] / b.cap * 100 : 0;
      part.style.width = Math.min(100, pct) + '%';
    });
  }

  function displayState() {
    const state = view();
    const status = $('#signal');
    status.dataset.level = !online ? 'error' : held ? 'hold' : 'ok';
    $('#signal span').textContent = !online ? '重连中' : held ? '画面暂停 · +' + (current.seq-held.seq) : 'LIVE · 已连接';
    if (!held) writing = state?.paper_available && paper.overview();
    const hasDecision = !!current?.decision || writing?.pending;
    $('#inbox span').textContent = hasDecision ? '1' : '';
    $('#inbox').classList.toggle('active', !!hasDecision);
    if (!state) return;
    $('#display').textContent = held ? '▶ 回到现场' : 'Ⅱ 暂停显示';
    $('#display').title = held ? '恢复显示最新状态' : '只冻结画面，后台继续运行';
    $('#display').classList.toggle('gold', !!held);
    const pause = $('#pause');
    const canResume = state.paused && (state.safe_paused || !!state.decision);
    pause.textContent = canResume ? '继续研究' : state.paused ? '暂停中…' : '暂停研究';
    pause.title = state.paused ? '允许后台继续派发' : '停止新派发，已发出的请求仍需结算';
    pause.disabled = !canSend() || finished(state) || (!canResume && (!!state.decision || state.paused));
    if (activeDecision) {
      const expired = activeDecision !== current.decision?.id;
      const message = expired ? '该决定已处理，请关闭并查看最新进度。' : current.paused ? '研究已暂停，请先继续研究。' :
        !online ? '连接中断，恢复后再提交。' : held ? '当前画面暂停，请回到现场再提交。' : '';
      if (message || $('#notice').dataset.transient) notice(message, true);
      $('#panel fieldset').disabled = expired || current.paused || !canSend();
    }
    teams.update(state);
    lab.update(state, !online ? '重连中' : held ? '画面暂停' : state.paused ? '研究暂停中' : 'LIVE · 已连接');
    if ($('#library').open) libraryStatus(state);
    progress(state);
    if (writing && !held) {
      $('#status').textContent = writing.status;
      $('#status').dataset.pending = writing.pending;
      $('#focus').dataset.pending = writing.pending;
      const result = writing.phase === 'ready' && verdict(state);
      $('#focus strong').textContent = writing.title + (result ? ' · ' + result : '');
      $('#focus span').textContent = writing.message;
      $('#focus small').textContent = writing.hint;
      $('#primary').textContent = paper.label();
      recentEvents(state);
    }
  }

  function researchFocus(state) {
    const {decision, events, selected, status} = state;
    $('#status').textContent = state.safe_paused ? '研究已暂停' :
      state.paused ? '等待安全暂停' : (statuses[status] || status);
    $('#status').dataset.pending = !!decision;
    const card = state.cards?.find(c => c.id === selected);
    const latestScore = state.metrics?.at(-1);
    const focus = $('#focus');
    focus.dataset.pending = !!decision;
    focus.querySelector('strong').textContent = decision ? 'PI · ' + decision.title :
      state.verdict ? '研究结论 · ' + verdict(state) : card ? '已选定 · ' + card.id : '当前阶段 · ' + (stages[state.stage] || $('#status').textContent);
    focus.querySelector('span').textContent = decision?.summary || state.answer || card?.question || events.at(-1)?.message || '等待读取项目';
    focus.querySelector('small').textContent = decision?.kind === 'team' ? teams.summary(state) + '　配置成员 ›' :
      decision?.kind === 'review' ?
      state.cards.length + ' 个问题　·　' + state.ballots.length + ' 份评审　·　' + (state.supplement ? '已补证' : '查看提案详情') + ' ›' :
      decision ? '查看依据与可选操作 ›' : status === 'complete' ? '查看证据与草稿 ›' :
        latestScore ? latestScore.label + '　' + latestScore.score.toFixed(4) + '　查看成绩 ›' : '查看研究档案 ›';
    $('#primary').textContent = decision?.kind === 'team' ? '配置研究团队 ›' :
      decision ? '处理 PI 决策 ›' : status === 'complete' ? '查看研究结果 ›' : '查看研究档案 ›';
    if (readingNow(state)) {
      const d = state.discovery;
      focus.querySelector('strong').textContent = roundLabel(d) + ' · ' + phases[d.phase];
      focus.querySelector('span').textContent = latestSearch(state) || state.topic;
      focus.querySelector('small').textContent = coverage(d) + ' ›';
    }
    if (state.lab && !decision) lab.focus(state, focus);
  }

  function render() {
    displayState();
    const state = view();
    if (!state || held) return;
    $('#team').hidden = !state.team;
    $('#shell').classList.toggle('hasTeam', !!state.team);
    $('#shell').classList.toggle('hasPaper', !!state.paper_available);
    const track = state.paper_available && state.selected ? state.selected : 'V' + (state.revision || 1);
    $('#mode').textContent = (state.demo ? '离线演示 · 模拟模型' : '研究项目') + '　/　' + track;
    $('#topic').textContent = state.topic || state.project;
    $('#topic').title = $('#topic').textContent;
    if (state.paper_available) paper.update();
    else researchFocus(state);
    $('#choices').disabled = !state.cards?.length;
    $('#choices').hidden = !!state.lab || (!!state.discovery && !state.cards?.length);
    $('#experiment').hidden = !state.lab;
    $('#literature').hidden = !state.discovery;
    if (state.discovery && $('#library').open) drawLibrary(state);
    if (!writing) recentEvents(state);
    showBudget(state);
    if (panel.open) updateFigures(state);
  }

  function recentEvents(state) {
    const journal = writing?.events;
    const writingNow = !!journal?.length;
    $('#position').textContent = writingNow ? '论文 · ' + journal.length + ' 条' : '第 ' + state.seq + ' 条';
    const events = writingNow ? journal : state.events;
    $('#latest').replaceChildren(...events.slice(-3).reverse().map(event => {
      const node = button('', writingNow ? showPaper : () => openLog(null,event.seq), 'event');
      const owner = writingNow ? '论文' : teams.name(state,event);
      const prefix = owner + ' · ';
      const message = owner && event.message.startsWith(prefix) ? event.message.slice(prefix.length) : event.message;
      node.append(el('time',clock(event.at)), el('b',owner || roleName(event.role)), el('span',message));
      node.title = event.message;
      return node;
    }));
  }

  function verdict(state) {
    return ({supported:'支持假设', not_supported:'不支持假设', inconclusive:'证据不足'})[state.verdict] || state.verdict;
  }
  function notice(message, transient=false) {
    const node = $('#notice');
    node.hidden = !message;
    node.textContent = message;
    node.dataset.transient = transient && message ? 'yes' : '';
  }
  function open(title) {
    activeDecision = null;
    teams.clear();
    notice('');
    $('#panelName').textContent = title;
    body.replaceChildren();
    body.scrollTop = 0;
    if (!panel.open) panel.showModal();
    else $('#close').focus();
  }
  function section(title, text, cls='entry') {
    const box = el('div', null, cls);
    box.append(el('h3',title));
    if (text) box.append(el('p',text));
    return box;
  }

  // The live library opens over PI forms so checking an excerpt never discards a decision draft.
  const phases = {pending:'等待启动', planning:'制定检索策略', searching:'检索与追引', selecting:'筛选论文',
    reading:'分段精读', assessing:'核查证据缺口', ready:'调研完成', insufficient:'证据不足'};
  const paperLabels = {found:'已检索',fetching:'获取正文',reading:'精读中',read:'已读全文',partial:'部分阅读',failed:'未能读取'};
  const readingNow = s => s.discovery && s.stage === 'reading' && s.status === 'running' && s.discovery.phase !== 'ready';
  const latestSearch = s => s.events.findLast(e => e.kind?.startsWith('discovery.'))?.message;
  const roundLabel = d => d.round ? '第 ' + d.round + ' / ' + d.max_rounds + ' 轮' : '自主调研';
  const noteCount = d => d.papers.reduce((sum,p) => sum + (p.notes?.length || 0),0);
  function coverage(d) {
    const n = status => d.papers.filter(p => p.status === status).length;
    return d.papers.length + ' 篇文献 · 全文 ' + n('read') + (n('partial') ? ' · 部分 ' + n('partial') : '') +
      (n('failed') ? ' · 失败 ' + n('failed') : '') + ' · 摘录 ' + noteCount(d);
  }
  const library = $('#library'), entries = $('#libraryEntries');
  const libraryTabs = [...$('#libraryTabs').children];
  let page = 0, lastLibrary;
  function libraryStatus(state) {
    const d = state.discovery;
    const status = !online ? '重连中' : held ? '画面暂停' : state.safe_paused ? '已暂停' : state.paused ? '已请求暂停' :
      state.status === 'running' ? 'LIVE' : writing?.status || statuses[state.status];
    $('#libraryStatus').textContent = status + ' · ' + phases[d.phase];
    const now = $('#libraryNow');
    now.textContent = readingNow(state) ? latestSearch(state) || '' : '';
    now.title = now.textContent;
  }

  function paperLink(id, label=id) {
    const paper = view().discovery.papers.find(p => p.id === id);
    if (paper) {
      const link = button(label, () => showLibrary(1,id),'chip');
      link.title = paper.title;
      return link;
    }
    return arxiv(id,label + ' ↗');
  }
  function arxiv(id, label, path='abs') {
    if (!/^\d{4}\.\d{4,5}(?:v\d+)?$/.test(id)) return el('span',id,'chip');
    const link = el('a',label,'chip');
    link.href = 'https://arxiv.org/' + path + '/' + id;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    return link;
  }
  function results(ids, label, key) {
    const rows = el('details');
    rows.dataset.key = key;
    rows.append(el('summary',label + ' · ' + ids.length + ' 篇'));
    for (const id of ids) {
      const p = view().discovery.papers.find(p => p.id === id);
      rows.append(paperLink(id,p ? paperLabels[p.status] + '　' + p.title : id));
    }
    return rows;
  }
  function assessment(box, round) {
    if (round.question) box.append(el('p','候选问题 · ' + round.question));
    if (round.gap) box.append(el('p','证据缺口 · ' + round.gap,'info'));
    if (round.reason) box.append(el('p','判断依据 · ' + round.reason));
    for (const id of round.evidence || []) box.append(paperLink(id,'核对证据 · ' + id + ' ›'));
  }
  function roundEntry(round) {
    const box = section('第 ' + round.number + ' 轮 · 检索策略',round.strategy || '正在制定检索策略…');
    for (const hit of round.queries) {
      const row = el('div',null,'searchRow');
      row.append(el('code',hit.query));
      if (hit.pending) row.append(el('small','正在检索…'));
      else if (hit.error) row.append(el('p',hit.error,'searchError'));
      else if (hit.ids?.length) row.append(results(hit.ids,hit.index || '检索结果','query-' + hit.query));
      else row.append(el('small','暂无结果'));
      box.append(row);
    }
    if (round.citations?.length) box.append(results(round.citations,'引文追踪','refs-' + round.number));
    if (round.citation_error) box.append(el('p',round.citation_error,'searchError'));
    if (round.selection) box.append(el('p','筛选依据 · ' + round.selection));
    for (const id of round.selected || []) box.append(paperLink(id,'精读 ' + id + ' ›'));
    assessment(box,round);
    return box;
  }
  const article = $('#article'), articleText = $('#articleText');
  let articleRequest;
  async function showArticle(p, note) {
    if (!/^\d{4}\.\d{4,5}$/.test(p.id)) return;
    const request = new AbortController();
    articleRequest = request;
    const status = $('#articleStatus');
    $('#articleTitle').textContent = '提取正文 · ' + p.id;
    status.textContent = '正在核对本地记录…';
    articleText.replaceChildren();
    article.showModal();
    try {
      const response = await fetch('api/papers/' + p.id, {
        signal:request.signal, cache:'no-store', redirect:'error'
      });
      if (!response.ok) throw Error();
      const {text} = await response.json();
      if (request.signal.aborted) return;
      if (typeof text !== 'string' || !text) throw Error();
      status.textContent = paperLabels[p.status] + ' · ' + p.title;
      if (!note) {
        articleText.textContent = text;
        articleText.scrollTop = 0;
        return;
      }
      // Python records Unicode code points. JS string indices count UTF-16 code units.
      const before = Array.from(text).slice(0,note.offset).join('');
      if (!text.startsWith(note.quote,before.length)) throw Error();
      const mark = el('mark',note.quote);
      articleText.append(before,mark,text.slice(before.length + note.quote.length));
      mark.scrollIntoView({block:'center'});
    } catch {
      if (!request.signal.aborted) status.textContent = '无法核对正文或摘录位置，请检查本地证据记录。';
    }
  }
  $('#closeArticle').onclick = () => article.close();
  article.onclose = () => {
    if (article.open) return;
    articleRequest.abort();
    articleText.replaceChildren();
  };
  function noteEntry(p, note) {
    const box = el('div',null,'readingNote');
    const title = el('div',null,'noteTitle');
    title.append(el('strong',note.reader + ' · 第 ' + note.chunk + ' 段'));
    if (Number.isInteger(note.offset) && note.offset >= 0) {
      title.append(el('small','第 ' + (note.offset + 1).toLocaleString() + ' 字符起'),
        button('定位原文 ›',() => showArticle(p,note),'tool'));
    }
    box.append(title,el('blockquote',note.quote),el('p','发现 · ' + note.finding));
    if (note.limitation) box.append(el('p','局限 · ' + note.limitation,'sub'));
    return box;
  }
  function paperEntry(p) {
    const row = el('details',null,'entry paperEntry');
    row.dataset.key = p.id;
    const label = el('summary');
    const badge = el('b',paperLabels[p.status],'readingBadge');
    badge.dataset.status = p.status;
    const byline = [p.source_id, p.id, p.index, '第 ' + p.round + ' 轮发现', p.read_round && '第 ' + p.read_round + ' 轮选读',
      p.format?.toUpperCase(), p.accessed,
      p.chars && p.chars.toLocaleString() + ' 字符', p.chunks && (p.processed || 0) + '/' + p.chunks + ' 段'];
    label.append(badge,el('span',p.title),el('small',byline.filter(Boolean).join(' · ')));
    if (p.chunks) {
      const bar = el('span',null,'percent');
      const progress = el('i');
      progress.style.width = Math.min(100,100*(p.processed || 0)/p.chunks) + '%';
      bar.append(progress);
      label.append(bar);
    }
    row.append(label);
    if (['read','partial','reading'].includes(p.status)) {
      row.append(button('查看提取正文 ›',() => showArticle(p),'tool'));
    }
    row.append(arxiv(p.id,'arXiv 摘要 ↗'));
    const text = /^https:\/\/arxiv\.org\/(html|pdf)\/(\d{4}\.\d{4,5})(v\d+)?$/.exec(p.text_url);
    if (text && text[2] === p.id) {
      const version = text[3] || '';
      row.append(arxiv(p.id + version,'原文 ' + text[1].toUpperCase() + ' ' + version + ' ↗',text[1]));
    }
    if (p.via) row.append(paperLink(p.via,'追引自 ' + p.via + ' ›'));
    if (p.error) row.append(el('p',p.error,'searchError'));
    if (p.abstract) {
      const abstract = el('details');
      abstract.dataset.key = 'abstract-' + p.id;
      abstract.open = !p.notes?.length;
      abstract.append(el('summary','论文摘要'),el('p',p.abstract,'sub'));
      row.append(abstract);
    }
    if (p.references?.length) {
      const refs = el('details');
      refs.dataset.key = 'paper-refs-' + p.id;
      refs.append(el('summary','参考文献 · ' + p.references.length + ' 条 arXiv 线索'));
      for (const id of p.references) refs.append(paperLink(id));
      row.append(refs);
    }
    for (const note of p.notes || []) row.append(noteEntry(p,note));
    return row;
  }

  function drawLibrary(state) {
    const d = state.discovery;
    const signature = JSON.stringify([page,d]);
    if (signature === lastLibrary) return;
    lastLibrary = signature;
    const counts = [d.round + '/' + d.max_rounds,d.papers.length,noteCount(d)];
    libraryTabs.forEach((tab,i) => {
      tab.setAttribute('aria-pressed',i === page);
      tab.classList.toggle('active',i === page);
      tab.querySelector('b').textContent = counts[i];
    });
    $('#libraryProgress').textContent = roundLabel(d) + '　' + coverage(d);
    const list = [];
    if (page === 0) {
      for (const round of d.rounds.slice().reverse()) list.push(roundEntry(round));
    } else if (page === 1) {
      if (d.papers.length) list.push(el('p','全文按可提取的正文统计，图像内容需人工核查。点击论文查看引用和摘录。','sub'));
      for (const paper of d.papers) list.push(paperEntry(paper));
    } else {
      for (const p of d.papers) {
        if (!p.notes?.length) continue;
        const box = section(p.title);
        box.append(paperLink(p.id,'查看来源 · ' + p.id + ' ›'));
        for (const note of p.notes) box.append(noteEntry(p,note));
        list.push(box);
      }
    }
    if (!list.length) list.push(el('p',[
      '团队启动后，检索策略和每轮结果会陆续显示在这里。',
      '尚未找到论文。检索后可在这里查看阅读进度和引用关系。',
      '暂无已核对的摘录。精读后可在这里检查原文和局限。'
    ][page],'info'));
    if (page === 2 && d.phase === 'ready') {
      const conclusion = section('调研形成的问题',null,'entry sel');
      assessment(conclusion,d.rounds.at(-1));
      list.unshift(conclusion);
    } else if (d.phase === 'insufficient') {
      list.unshift(section('证据不足',d.reason,'entry sel'));
    }
    // Update only changed records and preserve expanded papers and scroll across events.
    const top = entries.scrollTop;
    const expanded = new Map([...entries.querySelectorAll('details')].map(node => [node.dataset.key,node.open]));
    const restore = node => {if (expanded.has(node.dataset.key)) node.open = expanded.get(node.dataset.key);};
    list.forEach((next,i) => {
      restore(next);
      next.querySelectorAll('details').forEach(restore);
      const prev = entries.children[i];
      if (!prev) return entries.append(next);
      if (!prev.isEqualNode(next)) prev.replaceWith(next);
    });
    while (entries.childElementCount > list.length) entries.lastChild.remove();
    entries.scrollTop = top;
  }
  function showLibrary(index=0,paper=null) {
    const state = view();
    if (!state?.discovery) return;
    if (!library.open || page !== index) {
      page = index;
      entries.replaceChildren();
      lastLibrary = null;
    }
    if (!library.open) library.showModal();
    libraryStatus(state);
    drawLibrary(state);
    if (paper) {
      const row = [...entries.children].find(el => el.dataset.key === paper);
      if (row) {
        row.open = true;
        row.firstChild.focus({preventScroll:true});
        row.scrollIntoView({block:'start'});
      }
    }
  }
  libraryTabs.forEach((tab,i) => {tab.onclick = () => showLibrary(i);});
  $('#closeLibrary').onclick = () => library.close();
  function libraryButton(state) {
    if (state.discovery) body.append(button('文献追踪 · ' + coverage(state.discovery),() => showLibrary(2),'tool viewEvidence'));
  }

  function openLog(role=null, seq=null) {
    const state = view();
    const rows = state.events.filter(e => role === null || roleIndex(e.role) === role);
    open(role === null ? '事件簿 · 只读回看' : crew[role][0] + ' · ' + crew[role][1]);
    const first = state.events[0]?.seq;
    body.append(el('p', '截至第 ' + state.seq + ' 条事件' + (first > 1 ? '，仅列出最近的 ' + state.events.length + ' 条' : '')
      + '。回看不会重新派发任务。', 'sub'));
    if (!rows.length) {
      body.append(el('p','当前记录中还没有这个角色的活动。','info'));
      return;
    }
    const selected = el('div',null,'entry sel');
    const items = el('div',null,'logList');
    const prev = button('上一条', () => pick(index-1), 'tool');
    const next = button('下一条', () => pick(index+1), 'tool');
    const bar = el('div',null,'actions');
    bar.append(prev,next,button('最新记录', () => openLog(role), 'tool'));
    let index;
    function pick(i) {
      index = i;
      const row = rows[i];
      selected.replaceChildren(el('h3','#' + row.seq + ' · ' + (teams.name(state,row) || roleName(row.role)) + ' · ' + clock(row.at)),
        el('p',row.message), el('small', row.kind));
      prev.disabled = !i;
      next.disabled = i === rows.length - 1;
      [...items.children].forEach((node,n) => node.classList.toggle('sel', rows.length-1-n === i));
      items.querySelector('.sel').scrollIntoView({block:'nearest'});
    }
    rows.forEach((row,i) => {
      const entry = button('', () => pick(i), 'log');
      entry.append(el('small','#' + row.seq), el('span',row.message), el('time',clock(row.at)));
      items.prepend(entry);
    });
    body.append(selected,bar,items);
    pick(seq === null ? rows.length-1 : rows.findIndex(row => row.seq === seq));
  }

  function figure(label, value, detail) {
    const row = el('div');
    row.append(el('dt',label), el('dd',value));
    if (detail) row.lastChild.append(el('small',detail));
    return row;
  }

  function receipt(row) {
    const status = {reserved:'在途预留', unknown:'待核对', settled:'已结算'}[row.status];
    const role = roleIndex(row.role) < 0 ? '模型调用' : roleName(row.role) + ' · ' + row.role;
    const tokens = row.tokens == null ? '' : ' · ' + row.tokens.toLocaleString('zh-CN') + ' tokens';
    const owner = teams.name(view(),row);
    const item = figure(owner ? owner + ' · ' + row.role + ' · T' + row.version : role, status + (row.amount == null ? '' : ' ' + usd(row.amount)),
      '预留 ' + usd(row.hold) + tokens);
    const created = row.created.replace(/^(\d{4}-\d{2}-\d{2}) (\d\d:\d\d:\d\d)$/, '$1T$2Z');
    const stamp = el('small',clock(created));
    if (/^[a-f0-9]{32}$/i.test(row.id)) {
      stamp.append(' · #' + row.id.slice(0,8));
      stamp.title = row.id;
    }
    item.firstChild.append(stamp);
    item.dataset.status = row.status;
    return item;
  }

  // Replace only the figures. A new event must never dismiss a dialog or reset a PI draft.
  function updateFigures(state) {
    const scores = $('#scores'), costs = $('#costs');
    if (scores && state.metrics?.length) {
      const rows = el('dl', null, 'figures');
      for (const metric of state.metrics) {
        const score = state.demo ? (metric.score * 100).toFixed(2) + '%' : Number(metric.score.toPrecision(6));
        rows.append(figure(metric.label,score));
      }
      scores.replaceChildren(el('h3','实验成绩'),rows);
    }
    if (!costs) return;
    const b = state.budget;
    const receipts = $('#receipts');
    receipts.hidden = !b?.receipts?.length;
    if (!receipts.hidden) {
      receipts.firstChild.textContent = '逐笔明细 · 最近 ' + b.receipts.length + ' 次请求';
      receipts.lastChild.replaceChildren(...b.receipts.map(receipt));
    }
    if (!b) return costs.replaceChildren(el('p','暂无费用记录。'));
    const summary = el('div',null,'money');
    for (const [key,name] of Object.entries({cap:'总额度',spent:'已结算',reserved:'在途预留',
      unknown:'待核对',holdback:'收尾保留',available:'探索可用'})) {
      const entry = el('div',name,'entry');
      entry.append(el('b',usd(b[key])));
      summary.append(entry);
    }
    const usage = row => row.requests + ' 次请求 · ' + row.tokens.toLocaleString('zh-CN') + ' tokens';
    costs.replaceChildren(summary,el('p',usage(b)));
    if (b.unknown) costs.append(el('p','有未确认费用，额度暂时冻结，核对前请勿重复发起相同调用。','info warn'));
    if (state.team) teams.ledger(costs,state);
    if (b.breakdown?.length) {
      const rows = el('dl', null, 'figures');
      for (const row of b.breakdown) {
        const label = roleIndex(row.role) < 0 ? row.role : roleName(row.role) + ' · ' + row.role;
        const extra = (row.reserved ? ' · 在途 ' + usd(row.reserved) : '') +
          (row.unknown ? ' · 待核对 ' + usd(row.unknown) : '');
        rows.append(figure(label,usd(row.spent),usage(row) + extra));
      }
      costs.append(el('h3','按角色查看已结算费用'),rows);
    }
  }

  function ledger() {
    const state = view();
    open('预算账本 · ' + (state.demo ? '离线模拟' : '美元估算'));
    const costs = el('div'), receipts = el('details');
    costs.id = 'costs';
    receipts.id = 'receipts';
    receipts.append(el('summary'),el('dl',null,'figures'));
    body.append(el('p', state.demo ? '演示使用模拟用量和费率，不会调用计费服务。' :
      '按项目费率与已返回用量估算，实际收费以供应商账单为准。', 'info'), costs, receipts);
    updateFigures(state);
    body.append(el('p','探索可用额度已扣除结算、在途、待核对和收尾保留。重启和修订不会重置用量。','sub'));
    body.append(button('查看事件簿', () => openLog(), 'tool'));
  }

  function reportLinks(state) {
    const links = el('div',null,'actions');
    for (const [label,path] of [['研究报告',state.report],['论文草稿',state.draft]]) {
      if (!/^reports\/[\w.-]+$/.test(path || '') || path === 'reports/..') continue;
      const link = el('a',label,'cmd');
      link.href = path;
      link.target = '_blank';
      link.rel = 'noopener';
      links.append(link);
    }
    return links;
  }

  function project() {
    const state = view();
    open(state.status === 'complete' ? '研究结果与档案' : '研究档案');
    if (state.verdict || state.answer) {
      body.append(section(verdict(state) || '研究结论',state.answer,'entry sel'));
    }
    const scores = el('div');
    scores.id = 'scores';
    body.append(reportLinks(state),scores,section(state.project || '研究方向',state.topic));
    libraryButton(state);
    if (state.lab) lab.link(body, state.lab);
    if (state.paper_available) body.append(button('论文工作台 ›', showPaper, 'cmd gold'));
    updateFigures(state);
    if (state.cards?.length) {
      const chosen = state.cards.find(c => c.id === state.selected);
      if (chosen) body.append(section('当前选题 · ' + chosen.id,chosen.question));
      body.append(button('查看问题与选票', () => review(), 'tool'));
    }
    if (state.supplement) body.append(section('补充证据', state.supplement));
    if (state.reading) body.append(section('首轮阅读',state.reading));
    if (state.plan) body.append(section('实验设计',state.plan));
    if (state.sources?.length) body.append(el('h3','参考资料'));
    for (const source of state.sources || []) body.append(section(source.id + ' · ' + source.title,source.excerpt));
    historyEntries(state);
  }

  function historyEntries(state) {
    body.append(el('h3','PI 决策记录'));
    if (!state.history?.length) body.append(el('p','暂无已提交的决策。','sub'));
    for (const row of [...(state.history || [])].reverse()) {
      const action = state.demo && row.action === 'revise' ? '提出改题' : verbs[row.action] || row.action;
      const title = ['V'+row.revision, row.team_version && '团队 T'+row.team_version, action, row.selected,
        row.experiment && ({isolated:'通用隔离实验',configured:'实证实验',hub:'Hugging Face 自主检索'}[row.experiment] ||
          '首字母实验')].filter(Boolean);
      const notes = [...new Set([row.previous && '原题 · ' + row.previous,row.question,row.reason,row.amount && usd(row.amount)])].filter(Boolean);
      const entry = section(title.join(' · '), notes.join('\n'));
      if (row.cards?.length) teams.archive(entry,row);
      if (row.ballots?.length) entry.append(ballotDetails(row.ballots, row.team_version));
      body.append(entry);
    }
  }

  function ballotDetails(ballots, version) {
    const details = el('details');
    details.append(el('summary','查看 ' + ballots.length + ' 份评审的排序、异议与建议'));
    ballots.forEach((row,i) => {
      const reviewer = teams.name(view(), {...row,version});
      const card = section((reviewer ? reviewer + ' · ' + view().lenses[row.lens] : '评审 ' + (i+1)) + '　' + row.ranking.join(' › '),
        '赞成 · ' + (row.fund.join('、') || '无'));
      if (row.objection) card.append(el('p','异议 · ' + row.objection));
      if (row.test) card.append(el('p','建议 · ' + row.test));
      details.append(card);
    });
    return details;
  }

  function review(decision=null, preferred=null) {
    const state = view();
    open(decision ? 'PI 决策 · ' + decision.title : '选题与评审 · V' + state.revision);
    if (decision) body.append(el('p',decision.summary,'info warn'));
    libraryButton(state);
    if (state.team) teams.review(state);
    if (state.supplement) body.append(section('补充证据',state.supplement,'entry sel'));
    const choices = el('div', null, 'rq'), preview = el('div',null,'entry');
    let choice = state.cards.find(c => c.id === (preferred || state.selected)) || state.cards[0];
    function choose(card) {
      choice = card;
      [...choices.children].forEach((node,i) => {
        node.classList.toggle('active', state.cards[i] === card);
        node.setAttribute('aria-pressed',String(state.cards[i] === card));
      });
      const fields = el('details');
      fields.append(el('summary','研究缺口与可行性'));
      for (const [key,name] of Object.entries({
        gap:'研究缺口', mechanism:'机制', test:'检验', alternative:'其他解释', consequence:'负结果的影响',
        feasibility:'可行性', quote:'摘录'
      })) {
        if (choice[key]) fields.append(el('p',name + ' · ' + choice[key]));
      }
      preview.replaceChildren(el('h3',choice.id + '　' + choice.question), el('p',choice.importance));
      if (state.team) teams.scores(preview,state,choice);
      preview.append(fields);
      if (state.discovery) {
        for (const paper of state.discovery.papers) {
          if (paper.source_id && choice.source_ids?.includes(paper.source_id))
            preview.append(paperLink(paper.id,'核对来源 · ' + paper.source_id + ' ›'));
        }
      }
      if (choice.runnable === false) preview.append(el('p','当前材料不足以运行此问题。','info warn'));
    }
    for (const card of state.cards) {
      const votes = state.ballots.filter(b => b.fund.includes(card.id)).length;
      const label = card.id + (state.ballots.length ? ' · ' + votes + '/' + state.ballots.length + ' 赞成' : '');
      choices.append(button(label, () => choose(card),'tab'));
    }
    body.append(choices,preview);
    if (choice) choose(choice);
    if (state.ballots.length) body.append(ballotDetails(state.ballots));
    if (decision) body.append(el('p','确认选题后进入实验设计，执行前还需单独批准。','sub'));
    if (decision) actions(decision, () => choice);
    else if (state.decision?.kind === 'review' && !held)
      body.append(button('处理 PI 决策', () => {
        if (state.decision.id === current.decision?.id) review(current.decision,choice?.id);
        else inbox();
      }, 'cmd gold'));
    historyEntries(state);
  }

  function inbox() {
    const state = view(), decision = state.decision;
    if (held) {
      open('回看中 · 暂停决策');
      body.append(el('p','回到现场查看最新依据，再处理待办。','info'),
        button('回到现场', () => {toggleDisplay(); inbox();}, 'cmd gold'));
      return;
    }
    if (decision?.kind === 'review') return review(decision);
    if (decision?.kind === 'team') return teams.show();
    open(decision ? 'PI 决策 · ' + decision.title : 'PI 收件箱');
    if (decision) {
      body.append(el('p',decision.summary,'info warn'));
      libraryButton(state);
      if (state.lab) lab.link(body, state.lab, decision.kind === 'lab');
      if (decision.kind === 'execution') {
        if (state.plan) body.append(section('实验设计',state.plan));
        if (state.inputs) {
          for (const [name, source] of Object.entries(state.inputs)) {
            const details = el('details');
            details.append(el('summary',name),el('pre',source,'inputCode'));
            body.append(details);
          }
          if (!decision.actions.some(a => a.id === 'execute')) {
            body.append(button('返回开题页 · 本地项目', () => history.back(), 'cmd'));
          }
        }
        body.append(reportLinks(state));
        body.append(el('p', state.demo ? '批准后运行内置的本地评估程序。' :
          '请先在隔离环境核查全部实验输入和生成代码。批准后会以本机账户权限执行。', 'sub'));
      }
      if (decision.kind === 'budget') body.append(el('p','当前总额 ' + usd(state.budget.cap) + '，探索可用 ' + usd(state.budget.available)));
      actions(decision);
    } else if (state.paper_available) {
      body.append(button(paper.label(), showPaper, 'cmd gold'));
    } else body.append(el('p','当前没有等待处理的事项。','info'));
    historyEntries(state);
  }

  function actions(decision, choice = () => null) {
    const group = el('fieldset'), bar = el('div', null, 'actions');
    group.append(el('legend','提交决定'));
    const experiment = decision.kind === 'review' ? lab.option(group, view()) : null;
    const analysisMode = view().lab?.config && decision.actions.some(a => a.id === 'pilot')
      ? lab.analysisChoice(group, view().lab.config) : null;
    const label = el('label',decision.kind === 'review' ? 'PI 意见（改题时请在此填写新问题）' :
      decision.actions.some(a => a.id === 'redesign') ? 'PI 意见（退回时请填写修改意见）' : 'PI 意见（选填）');
    const reason = el('textarea');
    reason.rows = 2;
    reason.maxLength = 2000;
    reason.placeholder = decision.kind === 'review' ? '例如，补充比较不同选择策略的反例。' : '记录本次决定的依据';
    label.append(reason);
    group.append(label);
    const amount = el('input');
    if (decision.kind === 'budget') {
      const cost = el('label','追加额度（美元）');
      amount.type = 'number';
      amount.min = '0.000001';
      amount.step = '0.000001';
      amount.required = true;
      cost.append(amount);
      group.append(cost);
    }
    function act(action) {
      if (!canSend() || activeDecision !== current.decision?.id) return;
      const cmd = {action, decision_id:decision.id};
      if (action === 'pilot' && analysisMode) {
        if (!analysisMode.reportValidity()) return;
        cmd.analysis_mode = analysisMode.value;
      }
      if (['select','revise'].includes(action)) {
        const card = choice();
        if (!card || (action === 'select' && card.runnable === false))
          return notice('请选择能用当前材料验证的问题。');
        cmd.choice = card.id;
        const type = experiment?.();
        if (action === 'select' && type) cmd.experiment = type;
      }
      if (reason.value.trim()) cmd.reason = reason.value.trim();
      if (action === 'redesign' && !cmd.reason) {
        reason.focus();
        return notice('请在 PI 意见中填写需要修改的实验条件。');
      }
      if (action === 'revise' && !cmd.reason) {
        reason.focus();
        return notice('请在 PI 意见中填写修改后的研究问题。');
      }
      if (action === 'increase') {
        if (!amount.reportValidity()) return;
        cmd.amount = amount.valueAsNumber;
        if (!confirm('确认增加 ' + usd(Math.round(cmd.amount * 1e6)) + ' 的预算？')) return;
      }
      if (action === 'stop' && !confirm('确认停止本项目的研究？已产生的费用和已有证据将保留。')) return;
      if (action === 'provision') {
        const {kind,environment,resources} = view().lab;
        const scope = kind === 'hub' ? '请核对资源许可和使用条件。\n' +
          [environment.model,environment.dataset,environment.filename].filter(Boolean).join(' · ') +
          '\n预计下载 ' + resources.download_mb + ' MB。' : '';
        const access = environment.device === 'cuda' ? '允许访问本机 GPU，显存未单独限额。' : '';
        if (!confirm(scope + '确认按清单下载资源、安装依赖并检查本机设备？' + access + '实验代码仍需单独批准后才能试跑。')) return;
      }
      if (action === 'execute' && !confirm('批准本次实验设计并执行本地程序？')) return;
      if (action === 'seal' && !confirm('锁定当前方案，使用留出集进行一次正式验证？锁定后不能再调参或重跑。')) return;
      submit(cmd);
    }
    for (const action of decision.actions) {
      const cls = action.id === 'stop' ? 'stop' :
        ['select','execute','increase','provision','pilot','seal','finish'].includes(action.id) ? 'cmd gold' : 'cmd';
      const item = button(action.label, () => act(action.id), cls);
      if (action.id === 'reconfigure') item.id = 'reconfigureTeam';
      bar.append(item);
    }
    group.append(bar);
    body.append(group);
    activeDecision = decision.id;
    displayState();
  }

  async function submit(command) {
    if (!canSend()) return;
    let showLab = false;
    pending = true;
    displayState();
    try {
      const response = await fetch('api/commands', {
        method:'POST', redirect:'error',
        headers:{'Content-Type':'application/json','X-CSRF-Token':current.csrf},
        body:JSON.stringify({id:crypto.randomUUID(), ...command})
      });
      const result = await response.json();
      if (response.ok && result.ok) {
        if (command.decision_id && command.decision_id === activeDecision) {
          panel.close();
          showLab = command.experiment || ['provision','pilot','iterate','redesign','retry','seal','analyze','finish'].includes(command.action);
        }
      } else {
        if (!panel.open) open('指令未生效');
        notice(result.error || '提交失败，请检查最新状态。');
      }
    } catch {
      if (!panel.open) open('确认研究状态');
      notice('未收到指令回执，请查看最新事件和决策记录，避免重复操作。');
    } finally {
      await refresh();
      pending = false;
      displayState();
      if (showLab && current.lab && !panel.open && !held) lab.show();
    }
  }

  function toggleDisplay() {
    held = held ? null : current;
    render();
  }

  // Coalesce bursts but re-read once if an event arrived during the snapshot request.
  let dirty = false;
  function connect() {
    const events = new EventSource('api/events?after=' + current.seq);
    stream = events;
    events.onmessage = event => {
      if (stream === events && Number(event.lastEventId) > current.seq) refresh();
    };
    events.onerror = () => {
      if (stream !== events) return;
      events.close();
      stream = null;
      offline();
    };
  }

  function offline() {
    online = false;
    displayState();
    clearTimeout(retry);
    retry = setTimeout(refresh, 1600);
  }

  function refresh() {
    dirty = true;
    if (refreshing) return refreshing;
    refreshing = (async () => {
      do {
        dirty = false;
        try {
          const response = await fetch('api/snapshot', {cache:'no-store',redirect:'error'});
          if (!response.ok) throw Error('snapshot');
          const state = await response.json();
          if (current && state.seq < current.seq) throw Error('stale snapshot');
          current = state;
          online = true;
          if (!stream) connect();
        } catch {
          offline();
          return;
        }
        render();
        if (location.hash === '#paper' && current.paper_available) {
          history.replaceState(null,'',location.pathname);
          showPaper();
        } else if (location.hash === '#experiment' && current.lab) {
          history.replaceState(null,'',location.pathname);
          lab.show();
        } else if (location.hash === '#literature') {
          history.replaceState(null,'',location.pathname);
          showLibrary();
        } else if (['#team','#pi'].includes(location.hash)) {
          history.replaceState(null,'',location.pathname);
          if (current.decision || current.paper_available) inbox();
        }
      } while (dirty);
    })().finally(() => { refreshing = null; });
    return refreshing;
  }

  $('#close').onclick = () => panel.close();
  panel.onclose = () => { if (!panel.open) { activeDecision = null; teams.clear(); } };
  const primary = () => view()?.decision ? inbox() : view()?.paper_available ? showPaper() : project();
  for (const [key, fn] of Object.entries({
    primary, focus:() => view().lab && !view().paper_available && !view().decision ? lab.show() :
      readingNow(view()) ? showLibrary() : primary(),
    literature:() => showLibrary(), experiment:() => lab.show(),
    inbox, project, team:() => teams.show(), topic:project, journal:() => openLog(),
    ledger, budget:ledger, choices:() => review(), display:toggleDisplay,
    pause:() => submit({action:current.paused ? 'resume' : 'pause'})
  })) {
    $('#' + key).onclick = () => { if (current) fn(); };
  }
  // A headless process can share the budget without producing project events.
  setInterval(() => {
    if (online && !current?.demo && !document.hidden && !held) refresh();
  }, 5000);
  refresh();
})();
