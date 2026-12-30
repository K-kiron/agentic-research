'use strict';
// Only this view knows about isolated runs and generic paired measurements.
// The workspace owns navigation, the PI draft and the committed event stream.
window.isolatedTools = ({el, button, section, source, select, verdicts}) => {
  const number = value => Number.isFinite(value) ? String(Number(value.toPrecision(6))) : '—';
  const value = (n,plan) => number(n) + (plan.unit ? ' ' + plan.unit : '');
  const methods = {
    paired_bootstrap:'配对自助法',paired_t:'配对 t 检验',sign:'精确符号检验',mcnemar:'精确 McNemar 检验'
  };
  const test = plan => plan.analysis?.test || 'paired_bootstrap';
  const byWins = plan => ['mcnemar','sign'].includes(test(plan));
  const direction = plan => plan.direction === 'lower' ? '越低越好' : '越高越好';
  const target = plan => byWins(plan) ? '非平局中的候选胜率 > 50%' :
    '目标改善量 ' + (test(plan) === 'paired_t' || plan.threshold === 0 ? '> ' : '≥ ') + plan.threshold + ' ' + plan.unit;
  const wins = s => '候选 ' + s.wins + ' 胜 · ' + s.losses + ' 负 · ' + s.ties + ' 平';
  const estimate = (plan,summary) => byWins(plan) ? wins(summary) : '平均改善量 ' + value(summary.effect,plan);
  const headline = lab => estimate(lab.plan,lab.result);
  const status = lab => '试跑 ' + lab.attempts.length + ' 次';
  const label = run => '第 ' + run.iteration + ' 轮 · ' +
    (run.repair ? '自动修复 ' + run.repair : '首次运行');
  const warning = message => el('p',message,'runWarning');
  const limits = '批准一轮试跑，即允许实验员在同一方案下自动修复最多 2 次。锁定后只在留出集运行一次，不能自动修复或重跑。';
  const sampling = '系统随机分配两组互不重叠的实验种子。试跑复用开发集，留出集在锁定后才交给程序。统计重采样的种子与实验种子相互独立。';
  const split = lab => lab.environment?.dataset ?
    '每个种子对应一条记录。开发集与留出集的记录互不重叠，试跑只使用开发集。请核实记录能否视为独立样本。' : sampling;

  function option(group, saeAvailable) {
    const field = el('label','实验方式');
    const menu = el('select');
    menu.id = 'experimentType';
    menu.append(new Option('常规研究流程',''),new Option('通用隔离实验 · Docker','isolated'),
      new Option('实证实验 · 数据与 GPU','configured'),new Option('Hugging Face · 自主检索','hub'));
    if (saeAvailable) menu.append(new Option('首字母实验 · GPT-2 Small + SAE','sae'));
    const note = el('small');
    note.setAttribute('aria-live','polite');
    const descriptions = {
      '':'常规流程生成报告与初稿。要继续核证、评审和导出论文，请选通用隔离实验、实证实验或 Hugging Face 自主检索。',
      isolated:'实验员编写完整 Python 程序，PI 核对方案与代码后在禁网容器中试跑。' + limits,
      configured:'团队从内置目录选择依赖、数据、模型和设备，提出统计方法。先批准准备资源，再核对方案和程序。需在 Linux 或 WSL 使用 Bubblewrap 隔离试跑。',
      hub:'确认选题后，团队会向 Hugging Face 发送检索词，并向 PyPI 查询依赖信息。请勿在问题或意见中包含敏感内容。PI 核准资源后才下载和安装，隔离试跑需另批。需 Linux 或 WSL 环境。',
      sae:'仅用于首字母任务，检验按 A/B 与提示长短分组后，探针预测误差能否降低至少 50%。实验归档后结束，不进入论文工作台。'
    };
    menu.onchange = () => {
      const paired = menu.value && menu.value !== 'sae';
      note.textContent = descriptions[menu.value] + (paired ? '实验归档后可进入论文工作台，写作与导出分别由 PI 批准。' : '');
    };
    menu.onchange();
    field.append(menu,note);
    group.append(field);
    return () => menu.value === 'sae' ? true : menu.value;
  }

  function criterion(plan) {
    return [plan.metric,direction(plan),methods[test(plan)],target(plan),'每组 ' + plan.samples + ' 对观测'].join(' · ');
  }

  function rule(plan) {
    const cutoff = 'p ≤ ' + (plan.analysis?.alpha ?? 0.05);
    if (byWins(plan)) return '排除平局。' + cutoff + ' 且胜多于负才支持假设，显著反向则不支持。';
    if (test(plan) === 'paired_t') return cutoff + ' 且均值差超过阈值才支持假设，显著反向则不支持。';
    return '区间下界达标才支持假设，上界未达标则不支持。';
  }

  const confidence = spec => number((1-(spec.alpha ?? 0.05))*100) + '%';

  function inference(box,spec,unit) {
    // Keep endpoints precise where rounding could move them across the threshold.
    if (spec.ci) box.append(el('p',confidence(spec) + ' 改善量区间 · ' + spec.ci.join(' 至 ') + ' ' + unit));
    if (spec.win_ci) box.append(el('p',confidence(spec) + ' 胜率精确区间 · ' +
      spec.win_ci.map(n => number(n*100) + '%').join(' 至 ')));
    if (Number.isFinite(spec.p_value)) box.append(el('p','双侧 p = ' + spec.p_value));
    if (spec.reason === 'all_ties') box.append(warning('全部配对持平，无法估计非平局胜率。'));
    if (spec.reason === 'zero_variance') box.append(warning('配对差值的方差为零，无法做 t 检验。'));
  }

  function analysisPair(box,plan,summary) {
    const pair = el('div',null,'analysisPair');
    const spec = summary || plan.analysis;
    const primary = summary ? summary.primary : spec;
    const final = summary && summary.verdict !== 'pilot';
    for (const [label,part] of [['主分析',primary],['敏感性复核',spec.sensitivity]]) {
      const card = el('div');
      const heading = el('div',null,'analysisHeading');
      heading.append(el('b',label + ' · ' + methods[part.test]));
      if (final) heading.append(el('b',verdicts[part.verdict],'chip'));
      card.append(heading,el('p','双侧 · α = ' + part.alpha + (final ? '' : ' · ' + confidence(part) + ' 置信区间'),'sub'));
      if (part.test === 'paired_bootstrap') {
        card.append(el('p','配对重采样 ' + part.resamples.toLocaleString('zh-CN') + ' 次 · 随机种子 ' + part.seed,'sub'));
      }
      if (final) inference(card,part,plan.unit);
      const method = {...plan,analysis:part};
      card.append(el('p',target(method) + '。' + rule(method),'sub'));
      pair.append(card);
    }
    box.append(pair);
    const agreement = final ? (summary.agreement ? '两项判定一致。' : '两项判定不一致。') : '';
    const decision = spec.rule === 'require_agreement' ? '有分歧时按证据不足判定。' :
      '以主分析为准，敏感性复核仅供报告。';
    const text = agreement + decision + '两项检验共用一次留出测量。';
    box.append(final && !summary.agreement ? warning(text) : el('p',text,'sub'));
  }

  function analysis(box,plan) {
    if (plan.analysis?.sensitivity) {
      box.append(el('h3','预注册统计方案'),el('p','配对单位 · ' + plan.analysis.unit));
      analysisPair(box,plan);
      box.append(el('p',plan.analysis.rationale));
      return;
    }
    if (plan.analysis) {
      box.append(el('h3',methods[test(plan)]),el('p','配对单位 · ' + plan.analysis.unit),
        el('p',plan.analysis.rationale));
    }
    box.append(el('p',rule(plan),'sub'));
  }

  function badges(box, labels) {
    const tags = el('div',null,'runLimits');
    for (const text of labels) tags.append(el('span',text));
    box.append(tags);
  }

  function capacity(box,cfg) {
    if (cfg) badges(box,[cfg.cpus + ' CPU',cfg.memory_mb + ' MB 内存',cfg.tmpfs_mb + ' MB 临时空间',
      cfg.pids + ' 个进程',cfg.timeout_seconds + ' 秒上限']);
  }

  function origin(box, address, label, hosts, name) {
    if (!URL.canParse(address)) return;
    const url = new URL(address);
    if (url.protocol !== 'https:' || url.username || url.password || url.port || !hosts.includes(url.hostname)) return;
    const link = el('a',label + ' ↗','chip');
    link.setAttribute('aria-label',label + ' · ' + name);
    link.href = url.href;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    box.append(link);
  }

  function sourceCard(heading, item) {
    const box = el('div',null,'runOrigin');
    const title = item.repo || item.title;
    box.append(el('strong',heading + ' · ' + title),el('p','声明许可 · ' + item.license,'sub'));
    if (item.architecture) box.append(el('p','模型架构 · ' + item.architecture,'sub'));
    if (item.unit) box.append(el('p','数据单位 · ' + item.unit,'sub'));
    const hosts = item.repo ? ['huggingface.co'] : ['github.com','archive.ics.uci.edu','huggingface.co'];
    origin(box,item.source,heading + '来源',hosts,title);
    origin(box,item.license_source,heading + '许可声明',['huggingface.co'],title);
    const details = el('details',null,'labCode');
    details.append(el('summary',heading + '说明、版本与校验值'));
    if (item.description) details.append(el('p',item.description));
    if (item.license_note) details.append(el('p',item.license_note,'sub'));
    details.append(el('p','版本 · ' + item.revision,'sub'));
    for (const file of item.files) {
      const checksum = file.sha256 ? 'SHA-256 · ' + file.sha256 : 'Git blob SHA-1 · ' + file.git_sha1;
      details.append(el('b',file.name + ' · ' + file.bytes.toLocaleString() + ' 字节'),el('p',checksum,'sub'));
    }
    box.append(details);
    return box;
  }

  function hubSearch(box,lab) {
    const {queries,candidates,environment:env,previous} = lab;
    const search = el('div',null,'hubSearch');
    const stages = {search:'拟词',discover:'比选',resolve:'锁定',resources:'审批',provision:'准备'};
    const step = Object.keys(stages).indexOf(lab.phase);
    if (step >= 0) {
      const path = el('ol',null,'hubPath');
      path.setAttribute('aria-label','资源准备进度');
      Object.values(stages).forEach((name,i) => {
        const stage = el('li',null,i < step ? 'past' : '');
        if (i === step) stage.setAttribute('aria-current','step');
        stage.append(el('span',i < step ? '✓' : i + 1),name);
        path.append(stage);
      });
      search.append(path);
    }
    const groups = [['models','模型',env?.model],['datasets','数据集',env?.dataset]];
    if (previous?.queries) {
      const earlier = el('details',null,'labCode');
      earlier.append(el('summary','第 2 轮检索 · 查看上轮调整原因'),el('p',previous.reason));
      for (const [key,label] of groups) earlier.append(el('p',label + ' · ' + previous.queries[key].join('、'),'sub'));
      search.append(earlier);
    }
    if (queries) {
      for (const [key,label] of groups) {
        const terms = el('div',null,'hubTerms');
        terms.append(el('b',label));
        for (const term of queries[key]) terms.append(el('span',term,'chip'));
        search.append(terms);
      }
      if (!env && queries.rationale) search.append(el('p',queries.rationale,'sub'));
    }
    if (candidates?.models && candidates.datasets) {
      const list = el('details',null,'labCode hubCandidates');
      list.open = !env;
      list.append(el('summary','候选比较 · ' + groups.map(([k,label]) => label + ' ' + candidates[k].length).join(' · ')));
      if (env && queries?.rationale) list.append(el('p',queries.rationale,'sub'));
      const grid = el('div',null,'runOrigins');
      for (const [key,label,choice] of groups) {
        const stack = el('div');
        stack.append(el('strong',label));
        if (!candidates[key].length) stack.append(el('p','暂无符合条件的候选。','sub'));
        for (const entry of candidates[key]) {
          const row = el('div',null,'hubCandidate');
          if (choice === entry.id) row.append(el('span','已选','chip gold'));
          row.append(el('b',entry.id),el('p',entry.license + ' · ' + entry.revision.slice(0,12),'sub'));
          if (entry.architecture) row.append(el('p',entry.architecture,'sub'));
          const files = el('details',null,'labCode');
          files.dataset.key = key + '/' + entry.id;
          files.append(el('summary','查看说明与文件 · ' + entry.files.length + ' 项'));
          if (entry.description) files.append(el('p',entry.description,'sub'));
          for (const file of entry.files) {
            files.append(el('p',file.name + ' · ' + file.bytes.toLocaleString() + ' 字节','sub'));
          }
          row.append(files);
          origin(row,entry.source,'查看来源',['huggingface.co'],entry.id);
          stack.append(row);
        }
        grid.append(stack);
      }
      list.append(grid);
      search.append(list);
    }
    if (!lab.resources && env) {
      search.append(el('p','模型 · ' + env.model),el('p','数据集 · ' + env.dataset + ' / ' + env.filename),
        el('p',env.rationale));
      badges(search,env.packages);
    }
    box.append(search);
  }

  function packages(box,spec) {
    const wheels = Object.entries(spec.wheels);
    const added = wheels.filter(([,item]) => item.license);
    if (added.length) {
      box.append(warning('清单包含内置目录外的第三方代码。请核对包名、发布来源和用途，版本锁定不能保证代码安全。'));
      for (const [name,item] of added) {
        const row = el('p',name + '==' + item.version + ' · ' + item.license + ' ','sub');
        origin(row,item.source,'PyPI',['pypi.org'],name);
        box.append(row);
      }
    }
    const list = el('details',null,'labCode hubWheels');
    list.append(el('summary','依赖清单 · ' + wheels.length + ' 个包 · 新增 ' + added.length),
      el('p','清单摘要 · ' + spec.lock,'sub'));
    for (const [name,item] of wheels) {
      const details = el('details',null,'labCode hubWheel');
      const info = item.license ? item : spec.bundled_licenses?.[name];
      details.append(el('summary',name + '==' + item.version + ' · ' + (info?.license || '内置版本 · 许可待核对')),
        el('p',item.bytes.toLocaleString() + ' 字节 · SHA-256 · ' + item.sha256,'sub'));
      if (info?.metadata_sha256) details.append(el('p','元数据 SHA-256 · ' + info.metadata_sha256,'sub'));
      if (item.requires.length) details.append(el('p','直接依赖 · ' + item.requires.join('、'),'sub'));
      origin(details,info?.source,'PyPI 来源',['pypi.org'],name);
      list.append(details);
    }
    box.append(list);
  }

  function resources(box,lab) {
    const {environment:env,resources:spec} = lab;
    const hub = lab.kind === 'hub';
    if (hub) hubSearch(box,lab);
    if (!env || !spec) {
      if (!lab.reason) box.append(el('p',lab.preparation || '团队正在根据问题选择运行环境和数据。','runProgress'));
      return;
    }
    const device = env.device === 'cuda' ? 'GPU · CUDA' : 'CPU';
    box.append(el('h3',device + ' · 预计下载 ' + number(spec.download_mb) + '\u00a0MB'),
      el('p',env.rationale));
    if (lab.preparation) {
      const note = el('p',lab.preparation,'runProgress');
      note.setAttribute('role','status');
      box.append(note);
    }
    if (hub) {
      if (env.filename) box.append(el('p','选定文件 · ' + env.filename,'sub'));
      box.append(el('p','许可来自发布者声明，未经独立法律核查。请核对源文件、上游授权、署名及再分发条件。','sub'));
    }
    const origins = el('div',null,'runOrigins');
    if (spec.dataset) origins.append(sourceCard('数据集',spec.dataset));
    if (spec.model) origins.append(sourceCard('模型',spec.model));
    if (origins.childElementCount) box.append(origins);
    if (spec.packages.length) badges(box,spec.packages);
    if (hub) packages(box,spec);
    if (env.device === 'cuda') box.append(warning('此环境可访问本机 GPU，显存未单独限额。'));
    if (lab.phase === 'resources') box.append(el('p','批准后将下载资源并在专用缓存中安装依赖。请核对来源、许可和资源占用。','sub'));
    if (!lab.plan) environment(box,lab);
  }

  function environment(box, lab) {
    const runtime = lab.runtime;
    const configured = lab.kind === 'configured' || lab.kind === 'hub';
    if (configured) {
      box.append(el('h3',runtime?.image || 'Linux 或 WSL · Bubblewrap'),
        el('p','程序运行时禁网，使用非特权用户。运行环境、依赖和模型只读，临时目录独立可写。','sub'));
      if (runtime?.gpu) box.append(el('p','已检测 GPU · ' + runtime.gpu));
    } else if (runtime) {
      box.append(el('h3','Docker · ' + runtime.image),
        el('p','禁网 · 只读根文件系统 · 非特权用户 · 无主机目录挂载','sub'));
    }
    capacity(box,runtime?.limits || lab.resources?.limits);
    if (runtime?.image_id) box.append(el('p',(configured ? '环境摘要 · ' : '镜像 ID · ') + runtime.image_id,'sub'));
  }

  function settings(box,lab) {
    box.append(el('h3','预设判据'),el('p',criterion(lab.plan)),el('p',split(lab),'sub'));
    analysis(box,lab.plan);
    if (Object.keys(lab.plan.parameters || {}).length) {
      box.append(el('h3','输入参数'),el('pre',JSON.stringify(lab.plan.parameters,null,2),'inputCode'));
    }
    if (lab.resources) resources(box,lab);
    environment(box,lab);
    box.append(el('p',limits,'sub'));
  }

  function comparison(plan, summary, final) {
    const box = el('div',null,'labMetrics runMetrics');
    const exact = byWins(plan);
    box.append(el('strong',final ? verdicts[summary.verdict] : '开发集 · 仅供调试'),
      el('span',estimate(plan,summary),'labValue'));
    const lower = plan.direction === 'lower';
    box.append(el('p',[plan.metric,direction(plan),summary.n + ' 对观测',methods[test(plan)]].join(' · '),'sub'),
      el('p',(exact ? '描述性均值差' : '改善量') + ' = ' + (lower ? '基线 − 候选' : '候选 − 基线') +
        (exact ? ' = ' + value(summary.effect,plan) : ''),'sub'));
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
    if (final && exact && Number.isFinite(summary.win_rate)) {
      box.append(el('p','非平局 ' + summary.effective_n + ' 对 · 候选胜率 ' + number(summary.win_rate*100) + '%'));
    }
    if (summary.primary) {
      analysisPair(box,plan,summary);
    } else {
      if (final) inference(box,summary,plan.unit);
      box.append(el('p',target(plan) + '。' + (final ? rule(plan) : '试跑结果不能作为正式结论。'),'sub'));
    }
    return box;
  }

  function output(box,run,title) {
    if (run.error) box.append(warning(run.error));
    if (run.gpu) {
      const peak = Number.isFinite(run.peak_bytes) ? ' · PyTorch 峰值显存分配 ' +
        number(run.peak_bytes / 2**20) + ' MiB' : '';
      box.append(el('p','本次设备 · ' + run.gpu + peak,'sub'));
    }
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

  function reviewPanel(lab) {
    const box = section('归档统计核验','只读取封存观测，核对审批记录并重算统计量。不会运行实验程序或改写原报告。');
    const result = el('div');
    result.id = 'analysisReview';
    result.setAttribute('aria-live','polite');
    const render = data => {
      const names = {registered:'预注册方案核验', retrospective:'事后复核', original_only:'仅核验原判定'};
      const {mode,summary} = data;
      if (!Object.hasOwn(names,mode) || !Object.hasOwn(verdicts,summary.verdict)) throw new Error();
      const record = el('div');
      record.append(el('h3',names[mode] + ' · ' + verdicts[summary.verdict] + ' · ' + summary.n +
        ' 对观测 · ' + estimate(lab.plan,summary)),el('p',data.note,'sub'));
      if (summary.primary) analysisPair(record,lab.plan,summary);
      const proof = el('details',null,'labCode');
      proof.append(el('summary','封存证据 · SHA-256'),el('p','观测 · ' + data.observations_sha256,'sub'),
        el('p','方案 · ' + data.protocol_sha256,'sub'));
      const download = button('下载核验报告 · JSON',() => {
        const link = el('a');
        link.download = 'analysis-review.json';
        link.href = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href),1000);
      },'tool');
      download.id = 'downloadReview';
      record.append(proof,download);
      result.replaceChildren(record);
    };
    if (lab.analysis_review) {
      render(lab.analysis_review);
    } else {
      const check = button('核验封存观测 ›',async () => {
        check.disabled = true;
        result.textContent = '正在核对记录与统计结果…';
        try {
          const response = await fetch('api/analysis-review',{cache:'no-store',redirect:'error'});
          if (!response.ok) throw new Error();
          render(await response.json());
        } catch {
          result.replaceChildren(warning('核验未完成。请检查本地连接和归档证据的完整性。'));
        } finally {
          check.disabled = false;
        }
      },'tool gold');
      check.id = 'reviewAnalysis';
      box.querySelector('h3').append(check);
    }
    box.append(result);
    return box;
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
      if (!lab.attempts.length) {
        box.append(el('p',split(lab),'sub'));
        if (lab.plan.analysis) analysis(box,lab.plan);
      }
      if (attempt?.iteration === lab.iteration) {
        if (attempt.summary) box.append(comparison(lab.plan,attempt.summary,false));
        if (attempt.error) box.append(warning(attempt.error));
        if (attempt.review?.next_step) box.append(el('p','建议 · ' + attempt.review.next_step));
      }
      environment(box,lab);
      box.append(el('p',limits,'sub'));
    } else if (lab.resources || lab.kind === 'hub') {
      resources(box,lab);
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
    } else if (lab.kind === 'hub' || (lab.kind === 'configured' && (lab.resources || !lab.reason))) {
      const box = section(lab.kind === 'hub' ? 'Hugging Face · 资源检索' : '运行环境与数据');
      resources(box,lab);
      board.append(box);
    }
  }

  return {option, headline, status, approval, settings, current, attempts, pending, resultDetails, reviewPanel, resources};
};
