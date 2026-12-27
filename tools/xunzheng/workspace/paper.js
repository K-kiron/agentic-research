'use strict';
// Writing has its own version and PI decisions. The experiment snapshot stays sealed.
window.paperTools = ({el, button, section, sprite, view, clock, refresh, displayState}) => {
  const $ = selector => document.querySelector(selector);
  const desk = $('#paperDesk'), entries = $('#paperEntries'), versions = $('#paperVersions');
  const tabs = [...$('#paperTabs').children], error = $('#paperError'), next = $('#paperNext');
  const phases = {ready:'等待授权', running:'写作与评审中', decision:'待 PI 决策',
    approved:'已批准导出', blocked:'写作中断', stopped:'已结束写作'};
  const actions = {start:'批准写作', revise:'退回修订', approve:'批准本地导出', resume:'继续写作', stop:'结束写作'};
  const recommendations = {accept:'接受', revise:'建议修改', reject:'不建议接收'};
  let data, timer, request, sending = false, tab, pinned, feedback = '';
  const pending = () => ['decision','blocked'].includes(data?.phase);
  const label = () => pending() ? '论文 · PI 决策 ›' :
    data?.phase === 'approved' ? '论文与导出 ›' : '论文工作台 ›';
  const latest = () => data.drafts.at(-1);

  function team(parent) {
    const group = el('div', null, 'paperCrew');
    const state = view();
    for (const [index, writer] of data.writers.entries()) {
      const member = el('div', null, 'entry');
      const heading = el('h3', writer.name);
      const avatar = state.team?.members.find(m => m.name === writer.name && m.role === writer.role)?.avatar;
      const profile = data.profiles?.find(p => p.id === writer.profile);
      heading.prepend(sprite(el('i'), 'p' + (avatar ?? (index ? 2 : 0)), 2));
      member.append(heading, el('small',(index ? '评审 ' + index : '撰写') + ' · ' + writer.profile),
        el('p',state.lenses?.[writer.lens] || writer.lens));
      if (profile) {
        member.append(el('small',profile.provider + ' / ' + profile.model));
        if (profile.origin) member.append(el('small',profile.origin));
      }
      group.append(member);
    }
    parent.append(group);
  }

  function live() {
    entries.append(section('研究问题', data.question), el('h3','撰写与独立评审'));
    team(entries);
    entries.append(el('h3','工作记录'));
    if (!data.events.length) entries.append(el('p','由 PI 授权后开始写作。'));
    for (const event of [...data.events].reverse()) {
      const line = el('div', null, 'paperEvent');
      line.append(el('time', clock(event.at)), el('span',event.message));
      entries.append(line);
    }
  }

  function preview(draft) {
    pinned = draft.version;
    const frame = el('iframe');
    frame.title = '论文 V' + draft.version + ' · ' + draft.title;
    frame.setAttribute('sandbox','');
    frame.referrerPolicy = 'no-referrer';
    frame.src = 'paper/v' + Number(draft.version) + '.html';
    entries.append(frame);
  }

  function reviews(draft) {
    entries.append(el('h3', draft.title));
    const previous = data.drafts[data.drafts.indexOf(draft)-1];
    if (draft.responses.length) {
      const replies = section('修订说明 · 对上一轮的答复');
      for (const reply of draft.responses) {
        const review = previous?.reviews.find(r => r.id === reply.id);
        replies.append(el('strong', [reply.id, review?.reviewer, review?.request].filter(Boolean).join(' · ')),
          el('p',reply.response));
      }
      entries.append(replies);
    }
    entries.append(el('h3','本轮独立评审 · ' + draft.reviews.length + ' 份'));
    if (!draft.reviews.length) entries.append(el('p','本轮暂未收到意见。'));
    const following = data.drafts[data.drafts.indexOf(draft)+1];
    for (const review of draft.reviews) {
      const item = section(review.reviewer + ' · ' + review.focus);
      const badge = el('span',recommendations[review.recommendation],'chip');
      badge.dataset.verdict = review.recommendation;
      item.querySelector('h3').prepend(badge);
      item.append(el('small',review.id + ' · ' + review.section), el('p',review.comment));
      if (review.request) item.append(el('strong','评审建议'),el('p',review.request));
      const reply = following?.responses.find(r => r.id === review.id);
      if (reply) item.append(el('strong','V' + following.version + ' 答复'),el('p',reply.response));
      entries.append(item);
    }
  }

  function checks(draft) {
    const scope = section('核对范围', data.check_note, 'entry sel');
    if (draft) for (const check of draft.checks) scope.append(el('p',check));
    entries.append(scope, el('h3','证据来源 · ' + data.sources.length));
    const kinds = {'local note':'本地笔记', 'article excerpts':'论文原文节选',
      'arXiv abstract':'arXiv 摘要', model:'模型资料', dataset:'数据集资料'};
    for (const source of data.sources) {
      const item = section(source.id + ' · ' + source.title);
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
      if (source.excerpt) {
        const details = el('details');
        details.append(el('summary',note ? '查看存档笔记片段' : '查看存档片段'),el('p',source.excerpt));
        item.append(details);
      }
      entries.append(item);
    }
    entries.append(el('small','证据 SHA-256 · ' + data.evidence_sha256));
  }

  function exports() {
    const box = section('已批准 V' + latest().version + ' · ' + latest().title, '文件仅供本地下载，未对外投稿。','entry sel');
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

  function permissions(form, fields) {
    const scope = section('授权范围 · 仅写作与评审',
      '向下列配置的模型发送研究问题、方案、文献摘录、配对数值与统计摘要、稿件及 PI 反馈。不会发送原始数据集或实验代码，不重跑留出集。','entry sel');
    scope.append(el('p','首稿经独立评审后自动修订，再次评审后交给 PI。每次调用计入项目预算，恢复时重试也可能产生费用。'),
      el('small','可用金额包含写作预留，评审仅可用未预留余额。'));
    form.append(scope);
    team(form);
    if (data.keys.length) {
      form.append(el('small','请核对密钥接收地址。仅在启动、继续或修订时提交密钥，切换页面后需重新填写。'));
    }
    for (const key of data.keys) {
      const label = el('label',key.id + ' · ' + key.provider + ' / ' + key.model);
      const input = el('input');
      input.type = 'password';
      input.autocomplete = 'off';
      input.required = key.required;
      input.placeholder = key.required ? '请输入 API 密钥' : 'API 密钥（选填）';
      fields.set(key.id,input);
      label.append(el('small',key.origin),input);
      form.append(label);
    }
  }

  function decision() {
    if (data.phase === 'approved') exports();
    const draft = latest();
    if (data.actions.length) {
      const form = el('fieldset');
      const fields = new Map(), note = el('textarea'), row = el('div',null,'paperRow');
      const needsCalls = action => ['start','resume','revise'].includes(action);
      if (draft) {
        const votes = draft.reviews.map(r => r.reviewer + ' · ' + recommendations[r.recommendation]).join('　');
        const summary = section('当前稿件 V' + draft.version + ' · ' + draft.title,votes);
        summary.append(button('查看本轮评审 ›', () => { pinned = null; draw('reviews'); },'tool'));
        form.append(summary);
      } else form.append(section('研究问题',data.question));
      if (data.actions.some(needsCalls)) permissions(form,fields);
      const needsNote = draft?.reviews.some(r => r.recommendation === 'revise');
      if (draft?.reviews.some(r => r.recommendation === 'reject')) {
        form.append(el('p','本轮存在拒稿意见，不能批准导出。','paperWarn'));
      }
      const label = el('label','PI 意见');
      note.id = 'paperReason';
      note.rows = 2;
      note.maxLength = 800;
      note.placeholder = '请写明主要判断或希望改动的内容，勿填写密钥';
      note.value = feedback;
      note.oninput = () => {
        feedback = note.value;
        note.setCustomValidity('');
      };
      label.append(note);
      if (data.actions.includes('revise')) label.append(el('small','退回修订需说明修改要求，将再执行一轮写作与评审。'));
      if (data.actions.includes('approve') && needsNote) {
        label.append(el('small','仍有修改建议，批准导出需写明理由。'));
      }
      form.append(label);
      if (data.actions.includes('stop')) form.append(el('small','结束写作将停止新调用，已发出的请求仍需结算。'));
      for (const action of data.actions) {
        const control = button(actions[action], () => {
          if (sending) return;
          const reason = note.value.trim();
          if (!reason && (action === 'revise' || (action === 'approve' && needsNote))) {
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
          const keys = Object.create(null);
          if (needsCalls(action)) {
            for (const [id,input] of fields) {
              input.setCustomValidity(input.required && !input.value.trim() ? '请填写 API 密钥。' : '');
              if (!input.reportValidity()) return;
              if (input.value.trim()) keys[id] = input.value.trim();
            }
          }
          for (const input of fields.values()) input.value = '';
          submit(action, reason, keys);
        }, ['start','approve','resume'].includes(action) ? 'cmd gold' : 'cmd');
        control.dataset.action = action;
        row.append(control);
      }
      form.append(row);
      entries.append(form);
    }
    if (data.decisions.length) entries.append(el('h3','PI 决策记录'));
    for (const item of [...data.decisions].reverse()) {
      const title = (item.draft ? 'V' + item.draft + ' · ' : '') + (actions[item.action] || item.action);
      entries.append(section(title,item.reason));
    }
  }

  function draw(selected, updating = false) {
    const top = updating ? entries.scrollTop : 0;
    tab = selected;
    for (const control of tabs) {
      const active = control.dataset.tab === tab;
      control.classList.toggle('active',active);
      control.setAttribute('aria-pressed',active);
      if (active) entries.setAttribute('aria-label',control.textContent);
    }
    next.hidden = tab === 'pi' || data.phase === 'stopped';
    next.textContent = data.phase === 'approved' ? '下载文件 ›' : 'PI 决策 ›';
    const draft = data.drafts.find(d => d.version === pinned) || latest();
    versions.hidden = !draft || ['live','pi'].includes(tab);
    versions.replaceChildren();
    if (!versions.hidden) {
      for (const item of data.drafts) {
        const pick = button('V' + item.version, () => {
          pinned = item.version;
          draw(tab);
        },item === draft ? 'tool gold' : 'tool');
        pick.setAttribute('aria-pressed',item === draft);
        versions.append(pick);
      }
      versions.append(el('small',draft === latest() ? '当前稿件' : '历史稿件 · 最新 V' + latest().version));
    }
    // Never reload a manuscript in place while new reviews or versions arrive.
    if (updating && tab === 'draft' && draft && entries.querySelector('iframe')) return;
    entries.classList.toggle('paperReader',tab === 'draft' && !!draft);
    entries.replaceChildren();
    if (tab === 'live') live();
    else if (tab === 'pi') decision();
    else if (tab === 'checks') checks(draft);
    else if (!draft) entries.append(section('等待首稿', '稿件完成后，可在这里查看正文、图表和每轮评审。'));
    else if (tab === 'draft') preview(draft);
    else reviews(draft);
    entries.scrollTop = top;
  }

  function showError(message) {
    error.hidden = !message;
    error.textContent = message || '';
  }

  function paint(result, success = false) {
    const changed = result.version !== data?.version || result.evidence_sha256 !== data?.evidence_sha256;
    if (data && latest()?.version !== result.drafts.at(-1)?.version) feedback = '';
    const previousLabel = label();
    data = result;
    if (label() !== previousLabel) displayState();
    if (!desk.open) return;
    const remaining = data.remaining_usd.toLocaleString('en-US',{maximumFractionDigits:6});
    $('#paperStatus').textContent = '调用 ' + data.calls + ' / ' + data.limit + '　可用 $' + remaining;
    $('#paperPhase').textContent = phases[data.phase];
    $('#paperNow').textContent = data.message;
    $('#paperBanner').classList.toggle('pending',pending() || data.phase === 'ready');
    if (!tab || success) {
      pinned = null;
      feedback = '';
      draw(data.phase === 'running' ? 'live' : data.phase === 'decision' ? 'draft' : 'pi');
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
        showError(result.error || '无法核验写作材料。');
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
      showError('未能读取论文记录，正在重连。');
      if (desk.open) timer = setTimeout(read,2500);
    } finally {
      if (!signal.aborted) request = null;
    }
  }

  async function submit(action, reason, keys) {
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
        body:JSON.stringify({action,reason,keys,version:data.version,evidence_sha256:data.evidence_sha256})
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
    tab = pinned = null;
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
  return {show,pending,label,update:() => { if (!desk.open) read(); }};
};
