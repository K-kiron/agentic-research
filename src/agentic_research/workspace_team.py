"""Team configuration and pure PI transitions for the live research workspace."""

from copy import deepcopy
import re

from .workspace_decisions import decision

LENSES = {
    "novelty": "创新性", "rigor": "严谨性", "feasibility": "可行性",
    "contrarian": "反例挑战", "transfer": "跨域迁移", "evidence": "证据核查",
}
FOCUS = {
    "novelty": "Identify a non-obvious contribution and its closest precedent.",
    "rigor": "Prioritize identification, controls and statistical validity.",
    "feasibility": "Check resource limits and the cheapest decisive test.",
    "contrarian": "Seek disconfirming observations and alternative explanations.",
    "transfer": "Check whether the mechanism transfers to a different setting.",
    "evidence": "Distinguish direct measurements, proxies and unsupported claims.",
}
GROUPS = {"reader": (1, 3), "author": (2, 6), "judge": (3, 5),
          "designer": (1, 1), "experimenter": (1, 1), "writer": (1, 1)}
ASSIGNMENTS = {
    "literature": "reader", "agenda": "author", "judge": "judge", "gap": "designer",
    "proposal": "designer", "design": "designer", "ideate": "experimenter",
    "implement": "experimenter", "review": "judge", "synthesis": "writer",
}
# A member can only select a route declared by the operator. Keys and endpoint
# settings never travel back from the browser.
MEMBER_FIELDS = {"id", "name", "role", "profile", "lens", "strategy", "limit", "avatar"}
ROSTER = (
    ("reader", "林澈", "evidence", "逐条核对出处，区分原始测量与代理指标。", 1),
    ("reader", "何川", "contrarian", "寻找结论的适用边界、反例与缺失的对照。", 1),
    ("author", "云舒", "novelty", "探索兼具价值和新颖性的方向，找出最接近的已有方案。", 0),
    ("author", "夏筠", "feasibility", "从可低成本检验的预注册目标出发，明确成功条件。", 3),
    ("author", "周遥", "contrarian", "反过来思考，哪些负结果也能提供有用信息？", 2),
    ("author", "安然", "transfer", "考察不同研究环境中仍然有效的新颖性指标。", 1),
    ("judge", "顾言", "novelty", "评估机制贡献是否超出已有研究，避免只看表达质量。", 2),
    ("judge", "陈序", "feasibility", "核查预算、可观测性和最小可行验证。", 2),
    ("judge", "许宁", "rigor", "审查独立样本、混淆因素和否定假设的条件。", 2),
    ("designer", "陆衡", "rigor", "预先确定比较、主指标和失败条件，隔离终评。", 1),
    ("experimenter", "唐朔", "feasibility", "优先执行可重复的对照，记录失败和负结果。", 3),
    ("writer", "白芷", "evidence", "每项主张关联证据，标出不能外推的推断。", 0),
)


def members(team, role):
    return [m for m in team["members"] if m["role"] == role]


def preset(router, cap):
    team = dict(members=[], limits=dict.fromkeys(GROUPS, cap))
    for role, name, lens, strategy, avatar in ROSTER:
        index = len(members(team, role))
        task = next(k for k, v in ASSIGNMENTS.items() if v == role)
        profile = router.profile(task, index + 1 if role == "judge" else None)
        if router.budget.simulated and role == "author":
            profile = ("sim-explore", "sim-verify", "sim-balanced", "sim-explore")[index]
        team["members"].append(dict(id=f"{role}-{chr(97 + index)}", name=name, role=role, lens=lens,
                                    strategy=strategy, avatar=avatar, profile=profile, limit=cap))
    return team


def validate_team(team, profiles, history=()):
    if not isinstance(team, dict) or team.keys() != {"members", "limits"}:
        raise ValueError("团队配置需要成员列表和分组额度")
    roster, limits = team["members"], team["limits"]
    if (not isinstance(roster, list) or not isinstance(limits, dict) or limits.keys() != GROUPS.keys()
            or len(roster) > sum(hi for _, hi in GROUPS.values())):
        raise ValueError("请检查团队规模和分组")
    known = {m["id"]: m["role"] for h in history for m in h["team"]["members"]}
    profile_ids = {p["id"] for p in profiles}
    ids, names = set(), set()
    for m in roster:
        if (not isinstance(m, dict) or m.keys() != MEMBER_FIELDS
                or any(not isinstance(m[k], str) or not m[k].strip() for k in MEMBER_FIELDS - {"avatar", "limit"})):
            raise ValueError("请完整填写成员信息")
        key, name = m["id"], m["name"].strip().casefold()
        if (not re.fullmatch("[a-z][a-z0-9_-]{0,31}", key) or key in ids or name in names
                or len(m["name"]) > 28 or not m["name"].isprintable() or len(m["strategy"]) > 500):
            raise ValueError("成员编号与姓名应唯一，姓名最多 28 字，研究策略最多 500 字")
        if m["role"] not in GROUPS or known.get(key, m["role"]) != m["role"]:
            raise ValueError("成员编号不能跨组复用")
        if (m["profile"] not in profile_ids or m["lens"] not in LENSES
                or type(m["avatar"]) is not int or not 0 <= m["avatar"] < 4):
            raise ValueError("请选择有效的模型、视角和头像")
        ids.add(key)
        names.add(name)
    for group, (lo, hi) in GROUPS.items():
        if not lo <= len(members(team, group)) <= hi:
            raise ValueError(f"{group} 组需有 {lo} 至 {hi} 名成员")
    if any(type(n) is not int or not 1 <= n <= 10**15
           for n in [*limits.values(), *(m["limit"] for m in roster)]):
        raise ValueError("成员和分组额度需为正整数微美元")
    return deepcopy(team)


def setup_decision(message=""):
    return decision("team", "配置研究团队", message + "先分配模型、研究视角和预算。启动前不会派发模型任务。",
                    {"save_team": "保存团队", "launch": "启动研究", "stop": "搁置"})


def setup(router, requested, cap):
    profiles = router.public_profiles()
    team = validate_team(preset(router, cap) if requested is True else requested, profiles)
    return dict(team=team, team_version=1, profiles=profiles, lenses=LENSES, active_member=None,
                team_history=[dict(version=1, team=team)], status="waiting", work="team", role="PI",
                decision=setup_decision(), candidates=[], conflicts=[])


def team_transition(state, body, row):
    action = body["action"]
    if action == "reconfigure":
        row.update(cards=state["cards"], ballots=state["ballots"], conflicts=state["conflicts"],
                   candidates=state["candidates"])
        patch = dict(stage="reading", work="team", status="waiting", role="PI", active_member=None,
                     decision=setup_decision("上轮材料和评审已归档。重新启动会计入同一项目预算。"),
                     cards=[], ballots=[], conflicts=[], candidates=[], selected=None, suggested=None,
                     reading=None, supplement=None, revision=state["revision"] + 1)
        message = "已归档上轮提案和评审，等待重新组队"
    else:
        if type(body.get("team_version")) is not int or body["team_version"] != state["team_version"]:
            raise ValueError("团队版本已更新，请刷新后重试")
        history = state["team_history"]
        team = validate_team(body.get("team"), state["profiles"], history)
        version = state["team_version"]
        if team != state["team"]:
            version += 1
            history = [*history, dict(version=version, team=team)]
        patch = dict(team=team, team_version=version, team_history=history, active_member=None)
        row["team_version"] = version
        if action == "launch":
            patch.update(decision=None, status="running", role="literature", work="reading")
            message = f"团队 V{version} 启动 · {len(team['members'])} 名成员"
        else:
            patch["decision"] = setup_decision("配置已保存。")
            message = f"已保存团队 V{version}"
    patch["history"] = [*state["history"], row]
    return "team." + action, message, patch


def assigned(state, role):
    group = ASSIGNMENTS[role]
    roster = members(state["team"], group)
    index = max(0, state["cycles"] - 1) if role == "review" else 0
    return roster[index % len(roster)]


def with_strategy(payload, member):
    # Avoid passing names or model profiles to a judging or proposal prompt.
    return dict(payload, research_strategy=dict(focus=FOCUS[member["lens"]], guidance=member["strategy"]))
