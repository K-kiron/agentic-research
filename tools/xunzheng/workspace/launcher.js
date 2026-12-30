'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const fields = {
    id:'alias', provider:'provider', model:'model', base_url:'endpoint', key:'key',
    input_per_million:'inputRate', output_per_million:'outputRate', max_output_tokens:'maxTokens'
  };
  const vendors = {openai:'OpenAI',anthropic:'Anthropic',google:'Google',compatible:'兼容接口'};
  const statuses = {running:'进行中',waiting:'待 PI 决策',complete:'已完成',blocked:'受阻',stopped:'已停止'};
  const scene = window.station($('station'), -1, null, matchMedia('(prefers-reduced-motion: reduce)').matches);
  const dollars = value => '$' + (value/1e6).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:6});
  const micros = id => Math.round($(id).valueAsNumber * 1e6);
  const funding = () => ({cap:$('cap').value, holdback:$('holdback').value});
  const profiles = [], tests = new Map();
  let session, active, saved, pending = false, mode = 'discovery';
  const fixture = p => session.sample && (session.presets || []).some(
    row => row.provider === p.provider && row.base_url === p.base_url);
  const onlyFixtures = () => profiles.every(fixture);

  function element(tag, text, cls) {
    const node = document.createElement(tag);
    node.textContent = text;
    if (cls) node.className = cls;
    return node;
  }

  function notice(message = '', error = false) {
    if ($('panel').open) {
      $('resumeError').textContent = message;
      return;
    }
    const step = $('models').hidden ?
      '下一步将保存模型与价格，进入研究团队。' : '添加一个或多个模型，之后可为每位成员单独分配。';
    $('notice').textContent = message || (onlyFixtures() ? '本地模拟 · 不调用厂商。' + step : step);
    $('notice').classList.toggle('error',error);
  }

  function busy(on) {
    pending = on;
    $('shell').inert = on;
    $('panel').querySelectorAll('button,input').forEach(node => {node.disabled = on;});
  }

  function balance() {
    const b = session.budget;
    const cap = micros('cap'), hold = micros('holdback');
    const spent = b?.spent || 0, unknown = b?.unknown || 0, reserved = b?.reserved || 0;
    const available = cap - spent - unknown - reserved - hold;
    $('spent').textContent = dollars(spent);
    $('available').textContent = Number.isFinite(available) ? dollars(Math.max(0,available)) : '—';
    const shares = [spent+unknown+reserved,available,hold];
    document.querySelectorAll('#totals .meter i').forEach((bar,i) => {
      const ratio = cap > 0 ? shares[i] / cap : 0;
      bar.style.width = 100*Math.min(1,Math.max(0,ratio || 0)) + '%';
    });
    $('account').textContent = unknown || reserved ?
      '待核对 ' + dollars(unknown) + ' · 预留中 ' + dollars(reserved) + '。请先核对厂商账单，避免重复扣费。' :
      '测试与研究共用预算，按所填单价估算。实际费用以厂商账单为准。';
    if (session.damaged) $('account').textContent = '上次创建未完成，请核对账本。另建项目会保留已有记录。';
    $('reset').hidden = !unknown && !session.damaged;
  }

  // A lost response may already have incurred a charge. Never replay POSTs.
  async function submit(payload, message) {
    if (pending) return;
    const body = JSON.stringify({...payload,revision:session.revision});
    if (new TextEncoder().encode(body).length > 65536) {
      notice('提交内容超过 64 KiB，请缩短材料或减少模型配置。',true);
      return;
    }
    busy(true);
    notice(message);
    let leaving = false;
    try {
      const response = await fetch('api/setup',{
        method:'POST', cache:'no-store',
        headers:{'Content-Type':'application/json','X-CSRF-Token':session.csrf},
        body
      });
      const result = await response.json();
      if ('budget' in result) session.budget = result.budget;
      if ('damaged' in result) session.damaged = result.damaged;
      if (Number.isInteger(result.revision)) session.revision = result.revision;
      balance();
      if (!response.ok || result.error) {
        notice(result.error || '操作失败，请刷新后核对本地记录。',true);
        return;
      }
      if (result.url) {
        const url = new URL(result.url,location.href);
        if (url.protocol !== location.protocol || url.hostname !== location.hostname) throw Error();
        if (payload.action === 'resume' && saved?.paper_available && !url.hash) url.hash = 'paper';
        window.history.replaceState(null,'','#projects');
        location.assign(url.href);
        leaving = true;
      } else notice();
      return result;
    } catch {
      notice('未收到确认，请刷新页面核对项目和账单后再试。',true);
    } finally {
      if (!leaving) busy(false);
    }
  }

  function blank() {
    let n = 1;
    while (profiles.some(row => row.id === 'model-' + n)) n++;
    return {id:'model-'+n,provider:'openai',model:'',base_url:'',key:'',
      input_per_million:'',output_per_million:'',max_output_tokens:8192};
  }

  function localEndpoint(row) {
    if (row.provider !== 'compatible') return false;
    try {
      return ['localhost','127.0.0.1','[::1]'].includes(new URL(row.base_url).hostname);
    } catch {
      return false;
    }
  }

  function cards() {
    $('profileCount').textContent = '· ' + profiles.length + ' 个配置';
    $('addProfile').disabled = profiles.length >= 32;
    $('removeProfile').hidden = profiles.length === 1;
    const list = $('profiles');
    const scroll = list.scrollTop;
    list.replaceChildren();
    profiles.forEach((p,index) => {
      const selected = p === active;
      const button = element('button','');
      button.setAttribute('aria-pressed',selected);
      const result = tests.get(p);
      button.dataset.state = result?.state || '';
      const number = result?.state === 'ok' ? '✓' : result?.state === 'error' ? '!' : index + 1;
      const name = element('span','');
      name.append(element('strong',p.id || '待命名'),
        element('small',fixture(p) ? '本地模拟' : vendors[p.provider] + ' · ' + (p.model || '待填写')));
      button.append(element('b',number,'number'),name);
      button.title = p.model + ' · ' + (result?.message || '未测试');
      button.onclick = () => {
        select(p);
        list.querySelector('[aria-pressed=true]').focus();
      };
      list.append(button);
    });
    list.scrollTop = scroll;
    const result = tests.get(active);
    $('testResult').textContent = result?.message || '尚未测试';
    $('testResult').dataset.state = result?.state || '';
    $('chargeHint').textContent = fixture(active) ? '本地模拟 · 不调用厂商' :
      '测试会发送一次简短请求，可能产生费用。';
  }

  function connection() {
    const compatible = active.provider === 'compatible';
    $('endpointField').hidden = !compatible;
    $('endpoint').required = compatible;
    const loopback = localEndpoint(active);
    $('key').required = !loopback;
    $('key').placeholder = loopback ? '无需认证时可留空' : '粘贴 API Key';
    $('keyHint').textContent = '仅本次运行使用，不保存到项目';
  }

  function select(row, reveal = true) {
    active = row;
    for (const [prop,id] of Object.entries(fields)) $(id).value = row[prop] ?? '';
    connection();
    cards();
    if (reveal) $('profiles').querySelector('[aria-pressed=true]').scrollIntoView({block:'nearest'});
    notice();
  }

  function read() {
    const changed = active.provider !== $('provider').value ||
      active.base_url !== $('endpoint').value.trim() || active.model !== $('model').value.trim();
    const cleared = changed && !!$('key').value;
    if (changed) $('key').value = '';
    for (const [prop,id] of Object.entries(fields)) {
      const field = $(id);
      const value = field.type === 'number' && field.value !== '' ? field.valueAsNumber : field.value.trim();
      if (active[prop] !== value) tests.delete(active);
      active[prop] = value;
    }
    return cleared;
  }

  function useProfiles(rows) {
    tests.clear();
    profiles.length = 0;
    for (const row of rows) profiles.push({base_url:'',...row,key:''});
    if (!profiles.length) profiles.push(blank());
    select(profiles[0],false);
  }

  $('editor').oninput = event => {
    const changed = event.target.id;
    if (changed === 'provider') $('endpoint').value = '';
    const cleared = read();
    connection();
    if (cleared) $('keyHint').textContent = '目标已更改，请重新填写密钥';
    tests.delete(active);
    cards();
    notice();
  };

  $('addProfile').onclick = () => {
    profiles.push(blank());
    select(profiles.at(-1));
    $('provider').focus();
  };
  $('removeProfile').onclick = () => {
    if (profiles.length <= 1 || !confirm('移除此模型配置？已产生的费用仍会计入预算。')) return;
    tests.delete(active);
    const index = profiles.indexOf(active);
    profiles.splice(index,1);
    select(profiles[Math.min(index,profiles.length-1)]);
  };
  $('money').oninput = () => {
    $('cap').setCustomValidity('');
    balance();
    notice();
  };

  function validBudget() {
    const cap = $('cap');
    cap.setCustomValidity('');
    if (!cap.reportValidity() || !$('holdback').reportValidity()) return false;
    const budget = session.budget;
    if (budget?.unknown || budget?.reserved) {
      notice('有尚未核实的测试费用，请先核对账单。',true);
      return false;
    }
    if (micros('cap') <= micros('holdback') + (budget?.spent || 0)) {
      cap.setCustomValidity('总上限需高于写作预留与已有测试费用之和。');
    }
    return cap.reportValidity();
  }

  function validModel() {
    read();
    const duplicate = profiles.some(row => row !== active && row.id === active.id);
    $('alias').setCustomValidity(duplicate ? '每个模型需要独立的配置别名。' : '');
    $('model').setCustomValidity(/^[A-Za-z0-9_.:/-]+$/.test(active.model) ? '' : '请填写有效的模型 ID。');
    $('key').setCustomValidity($('key').required && !active.key ? '请填写 API 密钥。' : '');
    for (const id of Object.values(fields)) {
      if (!$(id).reportValidity()) return false;
    }
    return true;
  }

  $('test').onclick = async () => {
    if (!validBudget() || !validModel()) return;
    tests.set(active,{message:'正在测试…'});
    cards();
    const result = await submit({action:'test',profile:active,...funding()},'正在发送一次测试请求…');
    tests.set(active,result?.ok ?
      {state:'ok',message:'连接成功 · ' + result.latency_ms + ' ms · ' + result.tokens + ' tokens · ' + dollars(result.cost)} :
      {state:'error',message:'连接未确认，请检查配置。'});
    cards();
  };

  $('reset').onclick = async () => {
    if (!confirm('当前测试账本将单独归档，已有费用仍需向厂商核对。另建一个全新预算的项目？')) return;
    if (await submit({action:'reset'},'正在归档测试账本…')) {
      tests.clear();
      cards();
    }
  };

  function page(direction) {
    $('models').hidden = $('next').hidden = direction;
    $('study').hidden = $('create').hidden = $('back').hidden = !direction;
    document.querySelectorAll('#nav li').forEach((li,i) => {
      if (i === Number(direction)) li.setAttribute('aria-current','step');
      else li.removeAttribute('aria-current');
    });
    $('sample').hidden = !onlyFixtures();
    const passed = profiles.filter(p => tests.get(p)?.state === 'ok').length;
    $('summary').textContent = profiles.length + ' 个模型配置 · ' + passed + ' 个通过连接测试';
    notice();
    if (direction) $('topic').focus();
    else $('profiles').querySelector('[aria-pressed=true]').focus();
  }

  $('next').onclick = () => {
    if (!validBudget() || !validModel()) return;
    const current = active;
    for (const row of profiles) {
      if (row === current) continue;
      select(row,false);
      if (!validModel()) return;
    }
    if (active !== current) select(current,false);
    page(true);
  };
  $('back').onclick = () => page(false);

  function source(id) {
    mode = id;
    document.querySelectorAll('.sourceChoice button').forEach(node =>
      node.setAttribute('aria-pressed',node.id === mode));
    $('discoverySource').hidden = mode !== 'discovery';
    $('searchSource').hidden = mode !== 'arxiv';
    $('pasteSource').hidden = mode !== 'local';
    notice();
  }
  document.querySelectorAll('.sourceChoice button').forEach(node => {
    node.onclick = () => source(node.id);
  });
  $('create').onclick = async () => {
    if (!validBudget()) return;
    const ids = {discovery:[], arxiv:['query','limit'], local:['sourceTitle','sourceUrl','sourceText']};
    for (const id of ['topic', 'agentCalls', ...ids[mode]]) {
      const field = $(id);
      field.setCustomValidity(field.required && !field.value.trim() ? '请填写此项。' : '');
      if (!field.reportValidity()) return;
    }
    const topic = $('topic').value.trim();
    const project = {action:'create',profiles,topic,agent_calls:$('agentCalls').valueAsNumber,...funding()};
    if (mode === 'discovery') {
      await submit({...project,discovery:true},'正在保存研究方向并创建团队…');
      return;
    }
    if (mode === 'local') {
      const material = {title:$('sourceTitle').value.trim(),url:$('sourceUrl').value.trim(),
        text:$('sourceText').value.trim()};
      await submit({...project,source:material},'正在保存资料并创建团队…');
      return;
    }
    const query = $('query').value.trim();
    if (!query && topic.length > 1024) {
      notice('研究方向超过 1024 字，请填写较短的 arXiv 检索式。',true);
      $('query').focus();
      return;
    }
    await submit({...project,query,limit:$('limit').valueAsNumber},'正在从 arXiv 获取摘要…');
  };
  $('demo').onclick = () => submit({action:'demo'},'正在打开独立的离线演示…');

  function projectList() {
    $('projects').hidden = false;
    $('reopen').hidden = true;
    $('resumeKeys').replaceChildren();
    $('resumeError').textContent = '';
    $('allowExecution').checked = false;
  }
  function choose(project) {
    saved = project;
    $('projects').hidden = true;
    $('reopen').hidden = false;
    $('projectName').textContent = project.topic;
    $('copy').hidden = project.demo;
    $('execution').hidden = !project.execution || project.demo;
    $('allowExecution').checked = false;
    const keys = $('resumeKeys');
    keys.replaceChildren();
    const counts = project.profiles?.length || 0;
    $('projectSummary').textContent = project.demo ? '离线演示 · 不调用厂商' :
      counts + ' 个模型配置 · 项目上限 ' + dollars(project.cap) + ' · 写作预留 ' + dollars(project.holdback) +
      (project.paper_available ? ' · 实验已封存，查看论文无需密钥。继续写作或评审需另行授权。' :
        project.archived ? ' · 只读查看，无需密钥' :
        project.active ? ' · 当前进程已打开' : '。恢复时沿用原有价格、模型与预算，密钥需重新填写。');
    if (!project.active && !project.archived && !project.demo) {
      project.profiles.forEach(row => {
        const label = element('label',row.id + ' · ' + vendors[row.provider] + ' / ' + row.model +
          (row.base_url ? ' · ' + row.base_url : ''));
        const input = document.createElement('input');
        input.type = 'password';
        input.maxLength = 4096;
        input.autocomplete = 'off';
        input.required = !localEndpoint(row);
        input.placeholder = input.required ? '重新输入 API Key' : '无需认证时可留空';
        label.append(input);
        keys.append(label);
      });
    }
    $('projectsBack').focus();
  }

  async function snapshot() {
    const response = await fetch('api/setup',{cache:'no-store'});
    if (!response.ok) throw Error();
    return response.json();
  }

  async function showHistory(refresh) {
    projectList();
    if (refresh) {
      busy(true);
      try {
        session.projects = (await snapshot()).projects;
      } catch {
        notice('项目列表读取失败，请检查本地服务。',true);
        return;
      } finally {
        busy(false);
      }
    }
    const list = $('projects');
    list.replaceChildren();
    if (!session.projects.length) list.append(element('p','暂无项目。开始研究后，可在这里重新打开。'));
    for (const project of session.projects) {
      const row = element('button','','entry');
      const status = project.paper_available ? '实验归档 · 论文工作台' : statuses[project.status] || project.status;
      const mode = project.demo ? '离线演示' : project.profiles.every(fixture) ? '本地模拟' : '模型项目';
      row.append(element('small',mode + ' · ' + status + ' · ' + project.id.slice(0,8)),
        element('strong',project.topic));
      row.onclick = () => choose(project);
      list.append(row);
    }
    $('panel').showModal();
  }
  $('history').onclick = () => showHistory(true);
  $('close').onclick = () => $('panel').close();
  $('projectsBack').onclick = projectList;
  $('panel').onclose = projectList;
  $('panel').oncancel = event => {if (pending) event.preventDefault();};
  $('copy').onclick = () => {
    if (!confirm('沿用模型和单价，替换本页模型清单？需要重新填写密钥，当前测试账本保持不变。')) return;
    $('panel').close();
    useProfiles(saved.profiles);
    page(false);
    notice('已复制模型和单价。请检查当前费率并重新填写密钥。');
  };
  $('resume').onclick = async () => {
    const inputs = [...$('resumeKeys').querySelectorAll('input')];
    if (!inputs.every(field => field.reportValidity())) return;
    const allow = !$('execution').hidden && $('allowExecution').checked;
    const rows = inputs.map((input,i) => ({...saved.profiles[i],key:input.value.trim()}));
    const payload = {action:'resume',id:saved.id,profiles:rows,allow_execution:allow};
    if (allow) payload.execution_id = saved.execution_id;
    await submit(payload,saved.paper_available ? '正在打开论文工作台…' : '正在打开本地项目…');
  };

  async function start() {
    try {
      session = await snapshot();
      if (session.budget) {
        $('cap').value = session.budget.cap/1e6;
        $('holdback').value = session.budget.holdback/1e6;
      }
      useProfiles(session.presets || []);
      if (session.sample) {
        $('topic').value = session.sample.topic;
        if (session.sample.source) {
          $('sourceTitle').value = session.sample.source.title;
          $('sourceUrl').value = session.sample.source.url;
          $('sourceText').value = session.sample.source.text;
          source('local');
        }
      }
      balance();
      busy(false);
      if (location.hash === '#projects') {
        window.history.replaceState(null,'',location.pathname);
        await showHistory(false);
      }
    } catch {
      $('notice').textContent = '本机服务未响应，请检查服务并刷新页面。';
    }
  }

  window.addEventListener('pagehide',() => {
    $('key').value = '';
    for (const row of profiles) row.key = '';
    $('resumeKeys').replaceChildren();
    scene();
  });
  window.addEventListener('pageshow',event => {
    if (event.persisted) location.reload();
  });
  start();
})();
