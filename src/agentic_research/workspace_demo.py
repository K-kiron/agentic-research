"""Fixed, offline rTaste roles. Only the objective changes with the PI selection."""

from time import sleep
from uuid import uuid4

from .taste import TasteDriver

OBJECTIVES = {"RQ1": "good_bno", "RQ2": "event", "RQ3": "informative"}
QUESTIONS = {
    "RQ1": ("哪种选题策略更容易找到有价值且不显而易见的实验？", "优先资助值得探索的新方向",
            "创意评价依赖模型打分，可能偏好特定写法。"),
    "RQ2": ("按成功概率挑选，能否更常达到预先登记的目标？", "优先完成事先承诺的目标",
            "容易达到的目标未必有研究价值。"),
    "RQ3": ("在实验机会有限时，哪种策略带来更多有信息量的结果？", "让负结果也能帮助下一步判断",
            "信息量标签来自模型，需要人工复核。"),
}


def proposals():
    return {"cards": [
        dict(id=key, question=question, importance=why, alternative=risk,
             gap="在一组实验上选出的策略，换到未参与选择的论文上能否继续有效？",
             mechanism="利用实验前的排序和概率预测分配一次验证机会。",
             test="在四篇论文上选出策略，冻结后在另三篇上与均匀随机选择比较。",
             consequence="若不能超过随机选择，就保留简单基线。",
             feasibility="已有七篇论文的 83 组记录，每组五个实验。",
             source_ids=["rtaste"],
             quote="The released data contains 83 groups of five registered experiments on seven seed papers.")
        for key, (question, why, risk) in QUESTIONS.items()
    ]}


def ballot(index, payload):
    by_question = {c["question"]: key for key, c in payload["cards"].items()}
    order = (("RQ1", "RQ2", "RQ3"), ("RQ2", "RQ1", "RQ3"), ("RQ3", "RQ1", "RQ2"))[index - 1]
    ranking = [by_question[QUESTIONS[key][0]] for key in order]
    return dict(ranking=ranking, fund=ranking[:1], objection=QUESTIONS[order[0]][2],
                test="比较冻结策略与随机选择，按论文等权统计。")


class DemoRouter:
    name = "offline-rtaste-panel-v1"

    def __init__(self, budget, emit, delay):
        self.budget, self.emit, self.delay = budget, emit, delay
        self.selected = "RQ1"

    def judge(self, index):
        return _Judge(self, index)

    def respond(self, role, payload, *, index=0):
        attempt = uuid4().hex
        self.budget.reserve(attempt, role, 100_000, final=role == "synthesis")
        self.emit("budget.reserved", "离线演示 · 预留模拟费用", role=role)
        try:
            sleep(self.delay)
            result = self._result(role, payload, index)
        finally:
            self.budget.settle(attempt, 50_000)
            self.emit("budget.settled", "离线演示 · 已结算模拟费用", role=role)
        return result

    def _result(self, role, payload, index, objective_key=None):
        if role == "agenda":
            return proposals()
        if role == "judge":
            return ballot(index, payload)
        key = objective_key or self.selected
        driver = TasteDriver(OBJECTIVES[key])
        driver.question = QUESTIONS[key][0]
        result = driver.respond(role, payload)
        for item in result.get("answers", []) + result.get("gaps", []) + result.get("hypotheses", []):
            item["rq_id"] = self.selected
        if role == "literature" and "focus" in payload:
            note = result["works"][0]
            note.update(quote="Research quality labels come from models.",
                        findings="档案把达标、研究价值和信息量分开记录。达到目标并不能证明一个方案值得探索。",
                        limitations="同一篇论文有多组实验，不能把 415 条记录当成独立论文。建议按论文划分。")
        return result


class _Judge:
    def __init__(self, router, index):
        self.router, self.index = router, index
        self.name = f"Offline judge {index}"

    def respond(self, role, payload):
        return self.router.respond(role, payload, index=self.index)
