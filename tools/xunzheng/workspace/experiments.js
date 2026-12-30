'use strict';
// A separate dialog keeps the PI's unsent feedback intact while the experiment
// continues to receive committed snapshots from the workspace.
window.experimentTools = ({el, button, section, view, clock, inbox, editing, showPaper}) => {
  const $ = selector => document.querySelector(selector);
  const desk = $('#lab'), entries = $('#labEntries'), decision = $('#labDecision');
  const tabs = [...$('#labTabs').children];
  const phases = {design:'设计实验', protocol:'核对方案', pilot:'本地试跑', review:'复核试跑',
    search:'拟定资源检索词', discover:'搜索与比较资源', resolve:'锁定版本与依赖',
    environment:'选择运行环境', resources:'核对实验资源', provision:'准备实验环境',
    lock:'锁定方案', final:'留出集验证', analysis:'分析正式结果', archive:'归档中', done:'实验结束', blocked:'需检查',
    repair:'自动调试', revise:'迭代实验', runtime:'检查隔离环境'};
  const verdicts = {pilot:'仅用于调试', supported:'支持假设', not_supported:'不支持假设', inconclusive:'证据不足'};
  const percent = n => Number.isFinite(n) ? (n * 100).toFixed(1) + '%' : '—';
  const precise = n => Number.isFinite(n) ? Number((n * 100).toPrecision(5)) + '%' : '—';
  const cellName = name => name.replace('short','短').replace('long','长');
  const metric = n => Number.isFinite(n) ? String(Number(n.toPrecision(4))) : '—';
  const phase = lab => ['search','discover','resolve','environment','resources','provision'].includes(lab.phase)
    ? phases[lab.phase] : '第 ' + lab.iteration + ' 轮 · ' + (phases[lab.phase] || lab.phase);
  const latest = lab => lab.attempts?.at(-1);
  const isolated = window.isolatedTools?.({el, button, section, source, select, verdicts});
  const provisioned = lab => lab.kind === 'configured' || lab.kind === 'hub';
  const adapter = lab => lab.kind === 'isolated' || provisioned(lab) ? isolated : sae;
  const methods = {full:'全步长主分析 · 半步长单列 · 逐格检查稳定性',
    joint:'两种步长合算 · 按方向整体检查稳定性'};

  function analysisChoice(group, config) {
    const label = el('label','确认主分析方式 · 首次试跑后不能更换');
    const select = el('select');
    select.id = 'analysisMode';
    select.required = true;
    select.append(new Option('请核对设计员的建议后选择', ''));
    for (const [id, name] of Object.entries(methods)) {
      select.append(new Option(name + (id === config.analysis_mode ? '（建议）' : ''), id));
    }
    label.append(select,el('small','实际计算以本次选择为准。若与方案有冲突，可先退回修订。'));
    group.append(label);
    return select;
  }
  const progress = state => state.decision?.title || state.lab.reason ||
    (['search','discover','resolve','provision'].includes(state.lab.phase) && state.lab.preparation) ||
    (['pilot','final'].includes(state.lab.phase) && state.lab.progress?.message) ||
    state.lab.analysis?.finding || state.events.at(-1)?.message || state.lab.question;
  let tab, stamp, connection;

  function option(group, state) {
    if (state.isolated_available === true && state.team) return isolated.option(group, state.experiment_available === true);
    if (!state.discovery || state.experiment_available !== true) return null;
    const label = el('label', null, 'labOption');
    const input = el('input');
    input.type = 'checkbox';
    input.id = 'experimentMode';
    const text = el('span', '本地真实实验 · 首字母任务（GPT-2 small + SAE）');
    text.append(el('small','仅用于检验按 A/B 和提示长短分组后，探针预测误差能否降低至少 50%。确认选题后先设计方案，由 PI 批准试跑，再决定是否锁定验证。'));
    label.append(input, text);
    group.append(label);
    return () => input.checked;
  }

  function focus(state, node) {
    const lab = state.lab;
    const title = lab.result ? '正式验证 · ' + verdicts[lab.result.verdict] : phase(lab);
    node.querySelector('strong').textContent = '实验台 · ' + title;
    node.querySelector('span').textContent = progress(state);
    node.querySelector('small').textContent = lab.result ? adapter(lab).headline(lab) + '　查看结果与证据 ›' :
      '已试跑 ' + lab.attempts.length + ' 次　查看实验现场 ›';
  }

  function files(parent, lab) {
    const links = el('div', null, 'labFiles');
    for (const file of lab.files || []) {
      if (!/^reports\/(?:[\w-][\w.-]*\/)*[\w-][\w.-]*$/.test(file.url)) continue;
      const link = el('a', file.name, 'tool');
      link.href = file.url;
      link.target = '_blank';
      link.rel = 'noopener';
      links.append(link);
    }
    if (links.childElementCount) parent.append(links);
  }

  function link(parent, lab, deciding = false) {
    const attempt = latest(lab);
    const box = section(phase(lab), lab.question);
    const nav = el('div', null, 'labFiles');
    nav.append(button('查看实验台 ›', () => show(), 'tool'));
    if (lab.code || lab.plan) nav.append(button('核对方案与代码 ›', () => show(1), 'tool'));
    else if (lab.resources) nav.append(button('核对实验资源 ›', () => show(1), 'tool'));
    if (attempt) nav.append(button('试跑记录 · ' + lab.attempts.length + ' ›', () => show(2), 'tool'));
    box.append(nav);
    if (deciding) adapter(lab).approval(box,lab,attempt);
    files(box, lab);
    parent.append(box);
  }

  function approval(box, lab, attempt) {
    if (lab.result) {
      box.append(measurements(lab.result, true));
      if (lab.analysis?.finding) box.append(el('p',lab.analysis.finding));
      box.append(el('p','正式验证已锁定。请先核对诊断、证据和结论，不能再次使用留出集调参。','sub'));
    } else if (attempt && attempt.iteration === lab.iteration) {
      box.append(measurements(attempt.summary, false));
      diagnostics(box, attempt.summary);
      if (attempt.review?.next_step) box.append(el('p','建议 · ' + attempt.review.next_step));
      box.append(el('p','试跑仅用于诊断，最多 3 轮。锁定后只在留出集上验证一次。','sub'));
    } else if (lab.plan) {
      box.append(el('p',lab.plan.hypothesis), el('p',parameters(lab.config),'sub'),
        el('p','本机只运行受限实验指令，不能执行任意 Python 代码。','sub'));
    }
  }

  function parameters(config) {
    if (!config) return '';
    return '种子 ' + config.seed + ' · 开发集和留出集每组各 ' + config.n_per_group + ' 条 · ε ' + config.epsilon +
      ' 个激活标准差 · 自助抽样 ' + config.bootstrap + ' 次\n' + (methods[config.analysis_mode] || '分析方式待 PI 确认');
  }

  function source(parent, run, expanded = false, title = '实验代码 · 第 ' + run.iteration + ' 轮') {
    if (!run.code) return;
    const code = el('details', null, 'labCode');
    code.open = expanded;
    code.append(el('summary',title), el('pre',run.code,'inputCode'));
    if (run.digest) code.append(el('p','SHA-256 · ' + run.digest, 'sub'));
    parent.append(code);
  }

  function protocol(lab) {
    const box = section(lab.model, lab.question);
    if (!lab.plan) {
      if (lab.reason) box.append(el('p',lab.reason,'runWarning'));
      if (provisioned(lab)) isolated.resources(box,lab);
      else box.append(el('p','等待研究员提交假设、方法与对照。','sub'));
      return box;
    }
    for (const [key, label] of Object.entries({hypothesis:'研究假设',method:'实验方法',controls:'对照',limits:'局限'})) {
      if (lab.plan[key]) box.append(el('h3',label), el('p',lab.plan[key]));
    }
    adapter(lab).settings(box,lab);
    source(box, lab, true);
    return box;
  }

  function measurements(s, final) {
    const box = el('div',null,'labMetrics');
    const badge = el('strong',final ? verdicts[s.verdict] : '试跑 · 仅用于调试');
    if (!s.valid) badge.textContent += ' · 诊断未通过';
    box.append(badge, el('span','MAE 降幅 ' + (final ? precise : percent)(s.reduction),'labValue'));
    const maximum = Math.max(s.pooled_mae, s.within_mae);
    for (const [name, value] of [['合并探针', s.pooled_mae], ['层内探针', s.within_mae]]) {
      const row = el('div',null,'labBar'), track = el('span'), bar = el('i');
      if (maximum > 0 && Number.isFinite(value)) bar.style.width = 100 * value / maximum + '%';
      track.append(bar);
      row.append(el('b',name), track, el('b',metric(value)));
      box.append(row);
    }
    if (final) {
      const interval = s.ci ? s.ci.map(precise).join(' 至 ') : '不可用';
      box.append(el('p','降幅的 95% 分层配对自助法区间 · ' + interval),
        el('p','诊断通过时，区间下界 ≥ 50% 支持假设，上界 < 50% 不支持，跨越阈值时证据不足。','sub'));
    }
    if (s.analysis_mode) box.append(el('p',methods[s.analysis_mode],'sub'));
    const half = s.sensitivity;
    if (half && s.analysis_mode === 'full') {
      box.append(el('p','半步长敏感性 · MAE ' + metric(half.pooled_mae) + ' → ' +
        metric(half.within_mae) + ' · 降幅 ' + (final ? precise : percent)(half.reduction)));
    }
    box.append(el('p','预测编辑后 A−B logit 差的变化。条形越短，平均绝对误差（MAE）越小。层内探针先在 A/B × 长短四组中分别去均值。' +
      (s.reduction < 0 ? '降幅为负，说明分组后误差增大。' : ''),'sub'));
    for (const warning of s.warnings || []) box.append(el('p',warning,'labWarning'));
    if (s.analysis_mode === 'full' && !s.valid) {
      for (const direction of s.by_direction || []) {
        for (const [name,value] of Object.entries(direction.cell_stability || {})) {
          if (value === null || value > s.stability_limit) {
            const detail = value === null ? '半步长导数为零' : precise(value) + ' > ' + percent(s.stability_limit);
            box.append(el('p','特征 ' + direction.id + ' · ' + cellName(name) + '提示 · ' + detail, 'labWarning'));
          }
        }
      }
    }
    return box;
  }

  function diagnostics(box, s) {
    if (s.verdict === 'pilot' && s.selected?.length) {
      box.append(el('p','开发集筛出的方向 · ' + s.selected.join('、') + '　仅试跑首个方向。'));
    }
    box.append(el('p', s.n + ' 条提示 · ' + s.groups + ' 组 · SAE 特征 ' + (s.directions.join('、') || '—') + ' · ' + s.calls + ' 批测量','sub'),
      el('p','A/B 准确率 ' + percent(s.accuracy) + ' · 导数相对偏差 ' + percent(s.stability) +
        '（上限 ' + percent(s.stability_limit) + '）','sub'));
    if (s.by_direction?.length) {
      const details = el('details');
      details.append(el('summary','逐方向测量 · 合并 MAE → 层内 MAE'));
      for (const d of s.by_direction) {
        details.append(el('p','特征 ' + d.id + '　' + metric(d.pooled_mae) + ' → ' +
          metric(d.within_mae) + '　导数相对偏差 ' + percent(d.stability)));
        if (d.cell_stability) {
          const cells = Object.entries(d.cell_stability).map(([name, value]) => cellName(name) + ' ' + precise(value));
          details.append(el('p',cells.join('　'), 'sub'));
        }
      }
      box.append(details);
    }
  }

  function attempts(lab) {
    if (!latest(lab)) return section('等待首次试跑','先由 PI 核对方案，再测试单个特征方向。');
    const list = document.createDocumentFragment();
    for (const attempt of [...lab.attempts].reverse()) {
      const box = section('第 ' + attempt.iteration + ' 轮', parameters(attempt.config));
      box.append(measurements(attempt.summary, false));
      diagnostics(box, attempt.summary);
      if (attempt.review) box.append(el('h3','分析'),el('p',attempt.review.analysis),
        el('h3','下一步建议'),el('p',attempt.review.next_step));
      if (attempt.review?.next_epsilon) box.append(el('p','建议步长 ε · ' + attempt.review.next_epsilon,'sub'));
      source(box, attempt);
      list.append(box);
    }
    return list;
  }

  function result(lab, history, complete) {
    if (!lab.result) {
      const box = adapter(lab).pending(lab);
      files(box,lab);
      return box;
    }
    const archived = adapter(lab) === isolated && lab.phase === 'done' && (complete || lab.analysis_review);
    const box = section(archived ? '原始报告 · 留出集一次性验证' : '留出集 · 一次性验证', lab.question);
    adapter(lab).resultDetails(box,lab);
    if (adapter(lab) === isolated) {
      const labels = {select:'选题',redesign:'退回修改',provision:'准备环境',pilot:'批准试跑',
        iterate:'迭代',seal:'锁定验证',finish:'归档'};
      const notes = history.filter(row => Object.hasOwn(labels,row.action) && row.reason);
      if (notes.length) {
        const record = el('details',null,'labCode');
        record.append(el('summary','PI 决策记录 · ' + notes.length));
        for (const row of notes) record.append(el('p',labels[row.action] + ' · ' + row.reason));
        box.append(record);
      }
    }
    if (lab.analysis) {
      for (const [key, label] of Object.entries({finding:'研究发现', limitations:'局限', next_step:'后续建议'})) {
        if (lab.analysis[key]) box.append(el('h3',label),el('p',lab.analysis[key]));
      }
    }
    files(box, lab);
    if (archived) {
      const archive = document.createDocumentFragment();
      archive.append(isolated.reviewPanel(lab),box);
      return archive;
    }
    return box;
  }

  function live(state) {
    const lab = state.lab, attempt = latest(lab);
    const board = el('div');
    const title = section((state.selected || '选题') + ' · ' + lab.model, lab.question);
    board.append(title);
    adapter(lab).current(board,title,lab,attempt);
    const log = section('项目动态 · 最近 8 条');
    for (const event of state.events.slice(-8).reverse()) {
      const row = el('div', null, 'labEvent');
      row.append(el('time',clock(event.at)), el('span',event.message));
      log.append(row);
    }
    board.append(log);
    return board;
  }

  function current(board,title,lab,attempt) {
    if (lab.config) title.append(el('p',parameters(lab.config),'sub'));
    if (lab.result) {
      const box = section('正式验证 · 留出集');
      box.append(measurements(lab.result, true),button('核对结果与证据 ›', () => select(3),'tool'));
      board.append(box);
    } else if (attempt) {
      const box = section('最近试跑 · 第 ' + attempt.iteration + ' 轮');
      box.append(measurements(attempt.summary, false));
      if (attempt.review?.next_step) box.append(el('p','建议 · ' + attempt.review.next_step));
      board.append(box);
    } else if (lab.plan) {
      const box = section('待检验假设',lab.plan.hypothesis);
      box.append(button('查看实验代码与对照 ›', () => select(1),'tool'));
      board.append(box);
    }
  }

  const sae = {
    approval, current, attempts,
    headline:lab => '误差降幅 ' + percent(lab.result.reduction),
    status:lab => '已试跑 ' + lab.attempts.length + '/3',
    pending:() => section('尚无正式结果','PI 锁定方案后，在留出集上验证四个特征方向。试跑数据不会作为正式结论。'),
    settings(box,lab) {
      if (lab.config) box.append(el('h3','运行配置'), el('p',parameters(lab.config)));
      box.append(el('p','实验员编写斜率与中心差分函数。本机只解释通过校验的算术表达式，不能执行任意 Python。','sub'));
    },
    resultDetails(box,lab) {
      box.append(el('p',lab.model + ' · ' + parameters(lab.config), 'sub'));
      box.append(measurements(lab.result, true));
      diagnostics(box, lab.result);
    }
  };

  function update(state, signal) {
    connection = signal;
    if (!desk.open) return;
    if (!state.lab) return desk.close();
    const {lab} = state;
    $('#labStatus').textContent = signal + ' · ' + adapter(lab).status(lab);
    $('#labPhase').textContent = phase(lab);
    const meter = $('#labProgress'), now = $('#labNow');
    meter.hidden = !lab.progress?.total || !['pilot','final'].includes(lab.phase);
    let count = '';
    if (!meter.hidden) {
      meter.max = lab.progress.total;
      meter.value = lab.progress.completed;
      count = meter.value + '/' + meter.max + ' · ';
    }
    now.textContent = count + progress(state);
    now.title = now.textContent;
    decision.hidden = !state.decision && !state.paper_available;
    decision.textContent = state.paper_available ? '论文工作台 ›' : editing() ? '返回 PI 草稿 ›' : '处理 PI 决策 ›';
    $('#labBanner').classList.toggle('pending', !!state.decision);
    // Running progress does not disturb inspection of code, earlier pilots or evidence.
    const next = JSON.stringify([tab, [state.seq, [lab.plan,lab.config,lab.code,lab.iteration,lab.digest,lab.runtime,
      lab.resources,lab.environment,lab.preparation,lab.queries,lab.candidates,lab.previous,lab.reason,!lab.plan && lab.phase],
      lab.attempts, [lab.result,lab.analysis,lab.files,lab.final_run,lab.reason,state.history,
        state.status,lab.phase,lab.analysis_review]][tab]]);
    if (stamp === next) return;
    const top = entries.scrollTop;
    const key = item => item.dataset.key || item.firstChild.textContent;
    const opened = new Map([...entries.querySelectorAll('.labCode')].map(d => [key(d),d.open]));
    entries.replaceChildren([() => live(state), protocol, adapter(lab).attempts,
      () => result(lab, state.history || [],state.status === 'complete')][tab](lab));
    for (const d of entries.querySelectorAll('.labCode')) d.open = opened.get(key(d)) ?? d.open;
    entries.scrollTop = top;
    stamp = next;
  }

  function select(index) {
    tab = index;
    entries.setAttribute('aria-label',tabs[tab].textContent);
    tabs.forEach((node,i) => {
      node.classList.toggle('active',i === tab);
      node.setAttribute('aria-pressed',String(i === tab));
    });
    entries.replaceChildren();
    stamp = null;
    update(view(),connection);
  }

  function show(index) {
    if (!view()?.lab) return;
    if (!desk.open) desk.showModal();
    select(index ?? (view().lab.result ? 3 : 0));
  }
  decision.onclick = () => {
    desk.close();
    if (view().paper_available) return showPaper();
    if (!editing()) inbox();
  };
  tabs.forEach((node,index) => {node.onclick = () => select(index);});
  $('#closeLab').onclick = () => desk.close();
  return {option, analysisChoice, focus, link, show, update};
};
