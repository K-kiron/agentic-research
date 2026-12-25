'use strict';
// The editor keeps its own draft. Live updates can refresh usage, never overwrite a PI's edits.
window.teamTools = function({el,button,sprite,open,body,panel,section,submit,view,notice,
                             usd,figure,canSend,bind}) {
  const roles = {
    reader: ['文献研究',1,3,1], author: ['独立拟题',2,6,0], judge: ['匿名评审',3,5,2],
    designer: ['实验设计',1,1,1], experimenter: ['策略实验',1,1,3], writer: ['综合写作',1,1,0]
  };
  const groups = ['创作组','研究组','评审组','实验组'];
  const group = m => roles[m.role][3];
  const find = (team,id) => team.members.find(m => m.id === id);
  const at = (state,version) => state.team_history?.find(t => t.version === version)?.team || state.team;
  const name = (state,row) => row.member_id && state.team ?
    find(at(state,row.version),row.member_id)?.name || row.member_id : '';
  const summary = state => {
    const members = state.team.members;
    return members.length + ' 名成员 · ' + new Set(members.map(m => m.profile)).size + ' 种配置 · ' +
      new Set(members.map(m => m.lens)).size + ' 种视角';
  };
  const crewIndex = state => {
    const member = state.team && find(state.team,state.active_member);
    return member ? group(member) : null;
  };
  function progress(state,parties,active) {
    parties.forEach(({card,label,line,count,hit,status},i) => {
      const members = state.team.members.filter(m => group(m) === i);
      const working = i === active && members.find(m => m.id === state.active_member);
      const names = members.map(m => m.name).join('、');
      label.nodeValue = groups[i];
      status.textContent = working ? '进行中' : members.length + ' 人';
      line.textContent = working ? working.name + ' · ' + state.lenses[working.lens] : names;
      const usage = state.budget.members.filter(r => members.some(m => m.id === r.member_id));
      const calls = usage.reduce((sum,r) => sum + r.requests, 0);
      count.textContent = (calls ? calls + ' 次调用' : members.map(m => state.lenses[m.lens]).slice(0,2).join(' · ')) + '　成员 ›';
      hit.title = card.title = groups[i] + ' · ' + names;
      hit.setAttribute('aria-label',hit.title);
    });
  }

  let sync;
  function clear() {
    sync = null;
    panel.classList.remove('teamPanel');
  }
  function option(value,label) {
    const item = el('option',label);
    item.value = value;
    return item;
  }
  function show(index) {
    const state = view();
    const gate = state.decision?.kind === 'team' ? state.decision : null;
    const version = state.team_version;
    const draft = structuredClone(state.team);
    let shown = draft, editable = !!gate;
    let id = (find(draft,state.active_member) && crewIndex(state) === index ? state.active_member :
      draft.members.find(m => index == null ? m.role === 'author' : group(m) === index)?.id) || draft.members[0].id;
    open(gate ? '配置研究团队' : '研究团队');
    panel.classList.add('teamPanel');
    const top = el('div',null,'teamTop'), stats = el('strong');
    const versions = el('select');
    versions.setAttribute('aria-label','团队版本');
    versions.append(option(version,'当前团队 · T' + version));
    for (const row of [...state.team_history].reverse()) {
      if (row.version !== version) versions.append(option(row.version,'历史团队 · T' + row.version));
    }
    versions.disabled = versions.options.length === 1;
    const download = button('导出配置', () => {
      const url = URL.createObjectURL(new Blob([JSON.stringify(shown,null,2) + '\n'],{type:'application/json'}));
      const link = el('a');
      link.href = url;
      link.download = 'research-team.json';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    },'tool');
    download.id = 'exportTeam';
    download.title = '导出当前显示的成员、策略与额度。没有密钥或接口地址。';
    top.append(stats,download,versions);
    const area = el('fieldset');
    area.id = 'teamEditor';
    area.setAttribute('aria-label','成员与策略');
    const list = el('div',null,'teamList');
    const mobile = el('select',null,'mobileRoster');
    mobile.setAttribute('aria-label','选择成员');
    const detail = el('div',null,'teamDetail');
    const footer = el('div',null,'teamFooter');
    const remark = el('div',null,'sub');
    const controls = el('div',null,'teamButtons');
    footer.append(remark,controls);
    area.append(list,mobile,detail);
    body.append(top,area,footer);
    const choices = state.profiles.map(p => [p.id,p.provider + ' · ' + p.model + (p.id===p.model ? '' : '  / ' + p.id)]);
    const filled = m => m.name.trim() && m.strategy.trim() && m.limit > 0 && shown.limits[m.role] > 0;
    const currentRows = new Map();
    let usage, running, budgetLabel;

    function syncUsage(live) {
      const current = live.team_version === version && shown === draft;
      const active = current && live.status === 'running' && !live.safe_paused && live.active_member;
      const members = live.budget.members;
      const selected = find(shown,id);
      const own = members.find(r => r.member_id === id);
      const spent = members.filter(r => r.group_name === selected.role).reduce((sum,r) => sum + r.spent,0);
      for (const [key,item] of currentRows) item.classList.toggle('running',key === active);
      running.textContent = !current ? '历史配置' : active === id ? '工作中' :
        editable ? '待出发' : live.status === 'complete' ? '已结束' : '待命';
      usage.textContent = '累计 ' + (own?.requests || 0) + ' 次 · 已结算 ' + usd(own?.spent || 0) +
        ' · 在途 ' + usd(own?.reserved || 0) + (own?.unknown ? ' · 待核对 ' + usd(own.unknown) : '');
      budgetLabel.textContent = '组内已用 ' + usd(spent) + '　项目可用 ' + usd(live.budget.available);
      for (const node of controls.children) node.disabled = area.disabled;
    }

    function updateRoster() {
      stats.textContent = summary({team:shown});
      for (const member of shown.members) {
        const item = currentRows.get(member.id);
        item.querySelector('strong').textContent = member.name || '待命名';
        item.querySelector('small').textContent = state.lenses[member.lens] + ' · ' + member.profile;
        item.classList.toggle('incomplete',!filled(member));
        item.title = member.name + ' · ' + member.id;
        item.setAttribute('aria-pressed', member.id === id);
      }
    }
    function renderRoster() {
      const y = list.scrollTop;
      currentRows.clear();
      list.replaceChildren();
      mobile.replaceChildren();
      for (const [role,[label,,max]] of Object.entries(roles)) {
        const members = shown.members.filter(m => m.role === role);
        const heading = el('h3',label);
        heading.append(el('small',members.length + ' / ' + max));
        list.append(heading);
        for (const m of members) {
          const row = button('', () => select(m.id),'teamMember');
          row.dataset.id = m.id;
          const description = el('span');
          description.append(el('strong'),el('small'));
          row.append(sprite(el('i'),'p'+m.avatar,2.32),description);
          currentRows.set(m.id,row);
          list.append(row);
          mobile.append(option(m.id,label + '  /  ' + m.name));
        }
      }
      list.scrollTop = y;
      updateRoster();
      mobile.value = id;
    }
    function select(next) {
      id = next;
      updateRoster();
      mobile.value = id;
      drawDetail();
      currentRows.get(id).scrollIntoView({block:'nearest'});
    }
    mobile.onchange = () => select(mobile.value);
    function changeRoster(next) {
      id = next;
      renderRoster();
      select(next);
    }

    function drawDetail() {
      const m = find(shown,id);
      const [role,min,max] = roles[m.role];
      const same = shown.members.filter(item => item.role === m.role);
      const heading = el('div',null,'teamHeading');
      const who = el('div');
      running = el('small');
      const title = el('h3',role);
      title.append(running);
      who.append(title,el('small',m.id,'memberId'));
      heading.append(who);
      const groupActions = el('div',null,'teamButtons');
      if (max > 1 && editable) {
        const add = button('＋ 增员', () => {
          const key = m.role + '-' + crypto.randomUUID().slice(0,8);
          const other = Object.keys(state.lenses).find(l => !same.some(peer => peer.lens === l));
          const profile = state.profiles.find(p => !same.some(peer => peer.profile === p.id));
          let n = same.length+1;
          while (shown.members.some(member => member.name === role + '员 ' + n)) n++;
          shown.members.push({...m,id:key,name:role + '员 ' + n,
            avatar:(m.avatar+1)%4,lens:other || m.lens,profile:profile?.id || m.profile});
          changeRoster(key);
        },'tool');
        add.id = 'addMember';
        add.title = '继承当前成员的策略与限额，优先采用组内未选的模型和视角';
        add.disabled = same.length >= max;
        const remove = button('移出', () => {
          if (!confirm('从本轮团队中移出「' + m.name + '」？历史记录和费用将保留。')) return;
          shown.members.splice(shown.members.indexOf(m),1);
          changeRoster(same.find(other => other !== m).id);
        },'tool');
        remove.id = 'removeMember';
        remove.disabled = same.length <= min;
        groupActions.append(add,remove);
      }
      heading.append(groupActions);
      const grid = el('div',null,'teamFields');
      function field(key,label,value,change,options) {
        const wrap = el('label',label);
        const control = el(options ? 'select' : key==='memberStrategy' ? 'textarea' : 'input');
        control.id = key;
        if (options) {
          for (const [k,v] of options) control.append(option(k,v));
          control.disabled = !editable;
        } else {
          control.readOnly = !editable;
          control.required = true;
        }
        if (key.endsWith('Limit')) {
          control.type = 'number';
          control.step = control.min = '0.000001';
          control.max = '1000000000';
          control.value = value ? value / 1e6 : '';
        } else control.value = value;
        control.oninput = () => {
          change(key.endsWith('Limit') ? (control.validity.valid ? Math.round(control.valueAsNumber*1e6) : 0) : control.value);
          updateRoster();
        };
        wrap.append(control);
        grid.append(wrap);
        return control;
      }
      field('memberName','成员名',m.name,v => {
        m.name = v;
        mobile.selectedOptions[0].textContent = role + '  /  ' + v;
      }).maxLength = 28;
      const avatars = el('div',null,'teamAvatars');
      avatars.append(el('span','像素头像'));
      const picks = el('div');
      for (let i=0; i<4; i++) {
        const item = button('',() => {
          m.avatar = i;
          [...picks.children].forEach((pick,j) => pick.setAttribute('aria-pressed',i===j));
          currentRows.get(id).firstChild.replaceWith(sprite(el('i'),'p'+i,2.32));
        },'avatarPick');
        item.setAttribute('aria-label','头像 ' + (i+1));
        item.setAttribute('aria-pressed',m.avatar === i);
        item.disabled = !editable;
        item.append(sprite(el('i'),'p'+i,1.85));
        picks.append(item);
      }
      avatars.append(picks);
      grid.append(avatars);
      field('memberProfile','模型配置',m.profile,v => { m.profile = v; },choices);
      field('memberLens','研究视角',m.lens,v => { m.lens = v; },Object.entries(state.lenses));
      const strategy = field('memberStrategy','研究策略',m.strategy,v => { m.strategy = v; });
      strategy.maxLength = 500;
      strategy.rows = 3;
      strategy.parentNode.className = 'teamStrategy';
      field('memberLimit','个人上限（美元）',m.limit,v => { m.limit = v; });
      field('groupLimit',role + '组上限（美元）',shown.limits[m.role],v => { shown.limits[m.role] = v; });
      usage = el('div');
      budgetLabel = el('div');
      const balance = el('div',null,'teamBalance');
      balance.append(usage,budgetLabel);
      detail.replaceChildren(heading,grid,balance);
      detail.scrollTop = 0;
      syncUsage(view());
    }

    function send(action) {
      if (!canSend() || area.disabled) return;
      const missing = draft.members.find(m => !filled(m));
      if (action !== 'stop' && missing) {
        select(missing.id);
        notice('请填写成员名、研究策略和正数限额。美元金额最多保留六位小数。');
        return;
      }
      if (action === 'launch' && !state.demo &&
          !confirm('保存当前配置并向所选模型发送研究资料？本轮调用将消耗项目预算。')) return;
      if (action === 'stop' && !confirm('确认搁置研究？已有记录将保留。')) return;
      submit({action,decision_id:gate.id,team_version:version,...(action==='stop' ? {} : {team:draft})});
    }
    function draw() {
      renderRoster();
      controls.replaceChildren();
      if (editable) {
        for (const action of gate.actions) {
          const node = button(action.label,() => send(action.id),action.id==='launch' ? 'cmd gold' :
            action.id==='stop' ? 'teamStop' : 'cmd');
          node.id = {launch:'launchTeam',save_team:'saveTeam',stop:'stopTeam'}[action.id];
          controls.append(node);
        }
        remark.textContent = state.demo ? '离线模拟按模型配置与视角运行。自定义策略会保留，接入真实模型后生效。' :
          '启动后锁定配置并按成员派发。各项限额跨团队版本累计。';
      } else {
        remark.textContent = '此版本仅供查看。费用按成员 ID 跨版本累计，重新组队不会重置预算。';
        if (gate) controls.append(button('返回当前团队', () => {
          versions.value = String(version);
          versions.onchange();
        },'cmd'));
      }
      drawDetail();
      currentRows.get(id).scrollIntoView({block:'nearest'});
    }
    versions.onchange = () => {
      shown = Number(versions.value) === version ? draft : at(state,Number(versions.value));
      editable = !!gate && shown === draft;
      if (!find(shown,id)) id = shown.members[0].id;
      draw();
    };
    sync = syncUsage;
    draw();
    if (gate) bind(gate.id);
  }

  function ledger(costs,state) {
    const rows = el('dl',null,'figures');
    for (const r of state.budget.members) {
      const m = find(state.team,r.member_id);
      rows.append(figure((m?.name || r.member_id) + ' · ' + roles[r.group_name][0],usd(r.spent),
        r.requests + ' 次 · 在途 ' + usd(r.reserved) + (r.unknown ? ' · 待核对 ' + usd(r.unknown) : '')));
    }
    if (rows.childElementCount) costs.append(el('h3','按成员查看累计费用'),rows);
  }
  function review(state) {
    if (state.conflicts?.length) {
      const flags = el('div',null,'conflictList');
      flags.id = 'reviewConflicts';
      flags.append(el('h3','评审分歧'));
      for (const row of state.conflicts) {
        flags.append(el('p',row.rq_id + (row.minority ? ' · 少数意见　' : '　') + row.reason));
      }
      body.append(flags);
    }
    if (state.candidates?.length) {
      const pool = el('details');
      pool.id = 'candidatePool';
      pool.append(el('summary','候选池 · ' + state.candidates.length + ' 份原稿 › ' + state.cards.length + ' 个问题'));
      for (const item of state.candidates) {
        const author = find(state.team,item.member_id);
        const title = [name(state,item),state.lenses[author.lens],item.rq_id,item.duplicate ? '合并' : '保留'].join(' · ');
        const entry = section(title,item.card.question);
        const detail = el('details');
        detail.append(el('summary','查看原稿与依据'));
        for (const [key,label] of Object.entries({gap:'缺口',mechanism:'机制',alternative:'其他解释',test:'验证',
          consequence:'负结果的影响',feasibility:'可行性',source_ids:'来源',quote:'摘录'})) {
          if (item.card[key]) detail.append(el('p',label + ' · ' + item.card[key]));
        }
        entry.append(el('p',item.card.importance),el('small',item.reason),detail);
        pool.append(entry);
      }
      body.append(pool);
    }
  }
  function scores(preview,state,choice) {
    const source = state.candidates?.filter(item => item.rq_id === choice.id).map(item => name(state,item));
    if (source?.length) preview.append(el('small','提案成员 · ' + source.join('、')));
    const ballots = state.ballots.filter(row => row.scores?.[choice.id]);
    if (!ballots.length) return;
    const table = el('table',null,'peerScores');
    table.append(el('caption','评审打分 · 满分 5 分'));
    const head = table.createTHead().insertRow();
    for (const title of ['评审 / 视角','创新性','严谨性','可行性','资助']) head.append(el('th',title));
    const rows = table.createTBody();
    for (const ballot of ballots) {
      const row = rows.insertRow();
      const values = ballot.scores[choice.id];
      const reviewer = el('th',name(state,ballot));
      reviewer.append(el('small',state.lenses[ballot.lens]));
      row.append(reviewer);
      for (const key of ['novelty','rigor','feasibility']) row.append(el('td',values[key]));
      row.append(el('td',ballot.fund.includes(choice.id) ? '赞成' : '保留'));
    }
    preview.append(table);
  }
  function archive(entry,row) {
    const archived = el('details');
    archived.append(el('summary','团队 T' + row.team_version + ' 的问题与分歧'));
    for (const card of row.cards) archived.append(el('p',card.id + ' · ' + card.question));
    for (const dispute of row.conflicts || []) archived.append(el('p',dispute.rq_id + ' · ' + dispute.reason));
    entry.append(archived);
  }
  return {show,clear,update:state => sync?.(state),progress,name,summary,crewIndex,ledger,review,scores,archive};
};
