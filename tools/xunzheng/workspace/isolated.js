'use strict';
// Only this view knows about container runs and generic paired measurements.
// The workspace owns navigation, the PI draft and the committed event stream.
window.isolatedTools = ({el, button, section, source, select, verdicts}) => {
  const number = value => Number.isFinite(value) ? String(Number(value.toPrecision(6))) : '—';
  const value = (n,plan) => number(n) + (plan.unit ? ' ' + plan.unit : '');
  const target = plan => (plan.threshold === 0 ? '> ' : '≥ ') + plan.threshold + ' ' + plan.unit;
  const headline = lab => '改善量 ' + value(lab.result.effect,lab.plan);
  const status = lab => '试跑 ' + lab.attempts.length + ' 次';
  const label = run => '第 ' + run.iteration + ' 轮 · ' +
    (run.repair ? '自动修复 ' + run.repair : '首次运行');
  const warning = message => el('p',message,'runWarning');
  const limits = '批准一轮试跑，即允许实验员在同一方案下自动修复最多 2 次。锁定后只在留出集运行一次，不能自动修复或重跑。';
  const sampling = '系统随机分配两组互不重叠的种子。试跑复用开发集，留出集在锁定后才交给程序。若方案指定了固定种子，请在首次试跑前退回修改。';

  function option(group, saeAvailable) {
    const field = el('label','实验方式');
    const menu = el('select');
    menu.id = 'experimentType';
    menu.append(new Option('常规研究流程',''),new Option('通用隔离实验 · Docker','isolated'));
    if (saeAvailable) menu.append(new Option('首字母实验 · GPT-2 Small + SAE','sae'));
    const note = el('small');
    note.setAttribute('aria-live','polite');
    const descriptions = {
      '':'沿用原有的规划和实验审批流程。',
      isolated:'实验员编写完整 Python 程序，PI 核对方案与代码后在禁网容器中试跑。' + limits,
      sae:'仅用于首字母任务，检验按 A/B 与提示长短分组后，探针预测误差能否降低至少 50%。'
    };
    menu.onchange = () => { note.textContent = descriptions[menu.value]; };
    menu.onchange();
    field.append(menu,note);
    group.append(field);
    return () => menu.value === 'sae' ? true : menu.value;
  }

  function criterion(plan) {
    const direction = plan.direction === 'lower' ? '越低越好' : '越高越好';
    return plan.metric + ' · ' + direction + ' · 目标改善量 ' + target(plan) +
      ' · 每个数据集 ' + plan.samples + ' 对观测';
  }

  function environment(box, runtime) {
    if (!runtime) return;
    const cfg = runtime.limits;
    box.append(el('h3','Docker · ' + runtime.image),
      el('p','禁网 · 只读根文件系统 · 非特权用户 · 无主机目录挂载','sub'));
    if (cfg) {
      const tags = el('div',null,'runLimits');
      for (const text of [cfg.cpus + ' CPU',cfg.memory_mb + ' MB 内存',cfg.tmpfs_mb + ' MB 临时空间',
                          cfg.pids + ' 个进程',cfg.timeout_seconds + ' 秒上限']) {
        tags.append(el('span',text));
      }
      box.append(tags);
    }
    if (runtime.image_id) box.append(el('p','镜像 ID · ' + runtime.image_id,'sub'));
  }

  function settings(box,lab) {
    box.append(el('h3','预设判据'),el('p',criterion(lab.plan)),
      el('p',sampling,'sub'),
      el('p','留出集改善量的 95% 配对自助法区间下界达标才支持假设。若上界仍未达标，则不支持。其余情况为证据不足。','sub'));
    if (Object.keys(lab.plan.parameters || {}).length) {
      box.append(el('h3','输入参数'),el('pre',JSON.stringify(lab.plan.parameters,null,2),'inputCode'));
    }
    environment(box,lab.runtime);
    box.append(el('p',limits,'sub'));
  }

  function comparison(plan, summary, final) {
    const box = el('div',null,'labMetrics runMetrics');
    box.append(el('strong',final ? verdicts[summary.verdict] : '开发集 · 仅供调试'),
      el('span','改善量 ' + value(summary.effect,plan),'labValue'));
    const lower = plan.direction === 'lower';
    box.append(el('p',plan.metric + (lower ? '越低越好' : '越高越好') + ' · ' + summary.n + ' 对观测 · 改善量 = ' +
      (lower ? '基线 − 候选' : '候选 − 基线'),'sub'));
    // Draw both means from the same zero, including negative-valued metrics.
    const low = Math.min(0,summary.baseline,summary.candidate);
    const high = Math.max(0,summary.baseline,summary.candidate);
    const scale = (high - low) || 1;
    for (const [name,n] of [['基线',summary.baseline],['候选',summary.candidate]]) {
      const row = el('div',null,'labBar');
      const track = el('span'), fill = el('i');
      track.setAttribute('aria-hidden','true');
      track.style.setProperty('--zero',(0-low)/scale*100 + '%');
      fill.style.marginLeft = (Math.min(0,n)-low)/scale*100 + '%';
      fill.style.width = Math.abs(n)/scale*100 + '%';
      track.append(fill);
      row.append(el('b',name),track,el('b',value(n,plan)));
      box.append(row);
    }
    if (summary.ci?.length === 2) {
      // Keep endpoints precise when they lie just above or below the registered threshold.
      box.append(el('p','改善量的 95% 配对自助法区间 · ' + summary.ci.join(' 至 ') + ' ' + plan.unit));
    }
    box.append(el('p','预设目标 ' + target(plan) +
      (final ? '。区间下界达标才支持假设。' : '。试跑结果不能作为正式结论。'),'sub'));
    return box;
  }

  function output(box,run,title) {
    if (run.error) box.append(warning(run.error));
    if (Number.isFinite(run.elapsed_ms)) {
      box.append(el('p','本次耗时 ' + number(run.elapsed_ms) + ' ms' +
        (Number.isInteger(run.exit_code) ? ' · 退出码 ' + run.exit_code : ''),'sub'));
    }
    for (const [key,name] of [['stderr','标准错误'],['stdout','标准输出']]) {
      if (!run[key]) continue;
      const details = el('details',null,'labCode');
      details.open = !run.ok && key === 'stderr';
      details.append(el('summary',title + ' · ' + name),el('pre',run[key],'inputCode'));
      box.append(details);
    }
  }

  function attempts(lab) {
    if (!lab.attempts.length) return section('等待试跑','PI 批准后，这里会保留每次运行的程序、输出和错误。');
    const list = document.createDocumentFragment();
    for (const run of [...lab.attempts].reverse()) {
      const title = label(run);
      const box = section(title + (run.ok ? ' · 通过' : ' · 失败'));
      if (run.summary) box.append(comparison(lab.plan,run.summary,false));
      if (run.review) box.append(el('h3','评审分析'),el('p',run.review.analysis),
        el('h3','下一步建议'),el('p',run.review.next_step));
      output(box,run,title);
      source(box,run,false,title + ' · 实验代码');
      list.append(box);
    }
    return list;
  }

  function resultDetails(box,lab) {
    box.append(el('p',lab.model,'sub'),comparison(lab.plan,lab.result,true));
    if (lab.final_run) output(box,lab.final_run,'留出集');
  }

  function pending(lab) {
    const box = section('尚无正式结果',lab.reason || 'PI 锁定后，使用通过试跑的程序验证独立留出集。');
    if (lab.final_run) output(box,lab.final_run,'留出集');
    return box;
  }

  function approval(box,lab,attempt) {
    if (lab.reason) box.append(warning(lab.reason));
    if (lab.result) {
      box.append(comparison(lab.plan,lab.result,true));
      if (lab.analysis?.finding) box.append(el('p',lab.analysis.finding));
    } else if (lab.final_run) {
      output(box,lab.final_run,'留出集');
    } else if (lab.plan) {
      box.append(el('p',lab.plan.hypothesis),el('p',criterion(lab.plan),'sub'));
      if (!lab.attempts.length) box.append(el('p',sampling,'sub'));
      if (attempt?.iteration === lab.iteration) {
        if (attempt.summary) box.append(comparison(lab.plan,attempt.summary,false));
        if (attempt.error) box.append(warning(attempt.error));
        if (attempt.review?.next_step) box.append(el('p','建议 · ' + attempt.review.next_step));
      }
      environment(box,lab.runtime);
      box.append(el('p',limits,'sub'));
    }
  }

  function current(board,title,lab,run) {
    if (lab.plan) title.append(el('p',criterion(lab.plan),'sub'));
    if (lab.reason) title.append(warning(lab.reason));
    if (lab.result || lab.final_run) {
      const box = section('正式验证 · 留出集');
      if (lab.result) box.append(comparison(lab.plan,lab.result,true));
      if (lab.final_run?.error) box.append(warning(lab.final_run.error));
      box.append(button('核对结果与证据 ›', () => select(3),'tool'));
      board.append(box);
    } else if (run) {
      const box = section('最近试跑 · ' + label(run));
      if (run.summary) box.append(comparison(lab.plan,run.summary,false));
      if (run.error) box.append(warning(run.error));
      if (run.review?.next_step) box.append(el('p','建议 · ' + run.review.next_step));
      box.append(button('查看代码和运行日志 ›', () => select(2),'tool'));
      board.append(box);
    } else if (lab.plan) {
      const box = section('待检验假设',lab.plan.hypothesis);
      box.append(button('核对方案、代码与隔离环境 ›', () => select(1),'tool'));
      board.append(box);
    }
  }

  return {option, headline, status, approval, settings, current, attempts, pending, resultDetails};
};
