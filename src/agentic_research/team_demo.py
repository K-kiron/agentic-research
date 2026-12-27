"""Offline team profiles for the bundled, finite rTaste objectives."""

from time import sleep
from uuid import uuid4

from .workspace_demo import DemoRouter, QUESTIONS, proposals

PROFILES = {
    "sim-balanced": ("均衡型", 50_000),
    "sim-explore": ("探索型", 60_000),
    "sim-verify": ("核查型", 40_000),
}
OBJECTIVE = {
    "novelty": "RQ1", "transfer": "RQ1", "feasibility": "RQ2",
    "evidence": "RQ2", "contrarian": "RQ3", "rigor": "RQ3",
}


def _objective(question):
    # The PI chooses a pool ID. Authors may have been added, reordered or removed.
    return next(key for key, values in QUESTIONS.items() if values[0] == question)


def _vote(member, packet):
    preference = OBJECTIVE[member["lens"]]
    strengths = {"RQ1": "novelty", "RQ2": "feasibility", "RQ3": "rigor"}
    by_label = {label: _objective(c["question"]) for label, c in packet["cards"].items()}
    ratings = {}
    for label, key in by_label.items():
        row = {"novelty": 3, "rigor": 3, "feasibility": 3}
        row[strengths[key]] = 5
        if key != preference:
            row[strengths[preference]] = 2
        if member["profile"] == "sim-explore":
            row["novelty"] = min(5, row["novelty"] + 1)
        elif member["profile"] == "sim-verify":
            row["rigor"] = min(5, row["rigor"] + 1)
        ratings[label] = row
    ranking = sorted(by_label, key=lambda label: (
        by_label[label] != preference, -sum(ratings[label].values()), by_label[label]))
    best = by_label[ranking[0]]
    check = {"RQ1": "检查高分是否只源于提案的措辞。",
             "RQ2": "把达标率和研究价值并列比较。",
             "RQ3": "按论文分组复核失败实验的信息量。"}
    return dict(ranking=ranking, fund=ranking[:1], objection=QUESTIONS[best][2],
                test=check[best], scores=ratings)


class DemoTeam(DemoRouter):
    name = "offline-rtaste-team-v1"
    objective_key = "RQ1"

    def public_profiles(self):
        return [dict(id=key, provider="离线模拟", model=value[0]) for key, value in PROFILES.items()]

    def profile(self, role, judge_index=None):
        if judge_index:
            return list(PROFILES)[judge_index - 1]
        return {"agenda": "sim-explore", "literature": "sim-verify"}.get(role, "sim-balanced")

    def select(self, state):
        self.selected = state["selected"]
        card = next(c for c in state["cards"] if c["id"] == self.selected)
        self.objective_key = _objective(card["question"])

    def respond_member(self, role, payload, member, *, group_limit, version, max_micros=None):
        attempt = uuid4().hex
        profile = member["profile"]
        _, amount = PROFILES[profile]
        self.budget.reserve(attempt, role, amount * 2, final=role == "synthesis", member=member,
                            group_limit=group_limit, version=version, details=dict(profile=profile))
        fields = dict(attempt_id=attempt, member_id=member["id"], version=version, role=role)
        try:
            self.emit("budget.reserved", "离线演示 · 预留模拟费用", **fields)
            sleep(self.delay)
            if role == "agenda":
                topic = OBJECTIVE[member["lens"]]
                card = next(c for c in proposals()["cards"] if c["id"] == topic)
                if member["lens"] == "transfer":
                    card["importance"] = "关注跨论文迁移时仍能保留的研究价值。"
                if profile == "sim-verify":
                    card["alternative"] += "需要逐篇检查结果是否被单篇论文主导。"
                if profile == "sim-balanced":
                    card["consequence"] += "同时记录相对基线失败的情形。"
                return {"cards": [card]}
            if role == "judge":
                return _vote(member, payload)
            result = self._result(role, payload, 0, objective_key=self.objective_key)
            if role == "literature" and "focus" not in payload:
                work = result["works"][0]
                if member["lens"] in {"contrarian", "rigor"}:
                    work.update(quote="Research quality labels come from models.",
                                findings="研究质量由模型打标。",
                                limitations="多个实验共享论文，标签也可能存在共同偏差。")
                else:
                    work.update(findings="7 篇论文的 83 组记录包含实验前预测和实际结果。",
                                limitations="数据只支持对归档记录的回顾比较。")
            return result
        finally:
            self.budget.settle(attempt, amount)
            self.emit("budget.settled", "离线演示 · 已结算模拟费用", **fields)
