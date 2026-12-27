"""PI commands are pure transitions. The store commits them with a unique receipt."""

from decimal import Decimal, InvalidOperation
from uuid import uuid4


def micros(value):
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("Invalid USD amount") from None
    if not number.is_finite() or not 0 <= number <= 10**9 or number.as_tuple().exponent < -6:
        raise ValueError("Use a nonnegative USD amount with at most six decimal places")
    return int(number * 1_000_000)


def decision(kind, title, summary, actions):
    return dict(id=uuid4().hex, kind=kind, title=title, summary=summary,
                actions=[dict(id=key, label=label) for key, label in actions.items()])


def review_decision(demo, suggested, extra="", *, team=False):
    title = "评审未达成共识，请选择方向" if not suggested else f"评审推荐 {suggested}，请确认选题"
    summary = "补读只复核已保存的材料，费用上限为 2 美元。" if not demo else (
        "三个指标对应三种研究目标。补读会复核本地档案。演示可记录新问题，仅能执行原有三个实验。"
    )
    actions = {"select": "确认选题", "supplement": "补读材料", "revise": "提出改题" if demo else "修改并重评"}
    if team:
        actions["reconfigure"] = "重新组队"
        if demo:
            summary = "按创新性、严谨性与可行性独立盲评。可选少数支持的方案。离线改题仅记录意见。"
    return decision("review", title, extra + summary, dict(actions, stop="搁置"))


def transition(state, body):
    action = body["action"]
    if state["status"] not in {"running", "waiting"}:
        raise ValueError("该项目已结束")
    if action in {"pause", "resume"}:
        if state["paused"] == (action == "pause"):
            raise ValueError("运行状态已变更")
        return ("research." + action, "请求在安全点暂停" if action == "pause" else "继续研究",
                dict(paused=action == "pause", safe_paused=False))
    item = state["decision"]
    if not item or item["id"] != body.get("decision_id") or action not in [a["id"] for a in item["actions"]]:
        raise ValueError("请刷新待办，当前决策已失效")
    if state["paused"] and action != "stop":
        raise ValueError("请先继续研究")
    reason = body.get("reason", "")
    if not isinstance(reason, str) or len(reason) > 2000:
        raise ValueError("意见最多 2000 字")
    reason = reason.strip()
    row = dict(action=action, reason=reason, revision=state["revision"], selected=state.get("selected"),
               decision_id=item["id"], command_id=body["id"])
    if "team" in state:
        row["team_version"] = state["team_version"]
        if action in {"launch", "save_team", "reconfigure"}:
            from .workspace_team import team_transition
            return team_transition(state, body, row)
    patch = dict(status="running", decision=None, role="PI")
    if action == "stop":
        patch.update(status="stopped", work="done", paused=False, safe_paused=False)
        message = "PI 搁置研究，保留已完成的记录"
    elif item["kind"] == "lab":
        from .workspace_lab import lab_transition
        changes, message = lab_transition(state, body, row)
        patch.update(changes)
    elif action == "retry_search":
        from .discovery import pending
        patch.update(work="reading", stage="reading", revision=state["revision"] + 1,
                     role="literature", discovery=pending())
        message = "PI 已批准新一轮检索，保留上批记录及费用"
    elif action == "increase":
        amount = micros(body.get("amount"))
        if amount < 1:
            raise ValueError("请填写增加的金额")
        row.update(amount=amount)
        patch["increase"] = {"amount": amount, "id": body["id"]}
        message = "PI 已授权追加预算"
    elif action == "execute":
        patch.update(work="execute", stage="experiment", approval=item["design_digest"])
        message = "PI 已批准当前版本的实验方案"
    elif action == "supplement":
        patch.update(work="supplement", stage="reading")
        message = "PI 要求复核材料，尚未授权实验"
    else:
        card = next((c for c in state["cards"] if c["id"] == body.get("choice")), None)
        if card is None:
            raise ValueError("请选择有效的研究问题")
        row.update(selected=card["id"], question=card["question"])
        if action == "select":
            patch.update(work="plan", selected=card["id"], stage="design")
            if body.get("experiment") is not None and body["experiment"] is not False:
                from .workspace_lab import initial
                patch.update(work="lab", lab=initial(state, card, body["experiment"]))
                row.update(experiment=body["experiment"])
            message = f"PI 选择 {card['id']}，进入实验设计"
        else:
            normalized = " ".join(reason.casefold().split())
            if not reason or any(normalized == " ".join(c["question"].casefold().split()) for c in state["cards"]):
                raise ValueError("请输入不同的新问题")
            row.update(question=reason, previous=card["question"], ballots=state["ballots"])
            if state["demo"]:
                patch.update(status="waiting", decision=review_decision(
                    True, None, "新提议已存入历史。离线评审保留原始问题。", team="team" in state))
                message = "已记录备选问题，演示任务仍使用固定协议"
            else:
                patch.update(work="review", revision=state["revision"] + 1, ballots=[], selected=None,
                             cards=[{**c, "question": reason} if c is card else c for c in state["cards"]])
                if "team" in state:
                    row.update(conflicts=state["conflicts"], cards=state["cards"])
                    patch.update(conflicts=[], suggested=None)
                message = "已保存新问题版本，将重新盲评并保留原始选票"
    patch["history"] = [*state["history"], row]
    return "decision." + action, message, patch
