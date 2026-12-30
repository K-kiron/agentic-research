"""A round of independent readings, proposals and sealed reviews."""

from . import team_review
from .budget import BudgetExceeded
from .research_contracts import STAGE_INSTRUCTIONS, validate_stage
from .workspace_decisions import review_decision
from .workspace_panel import Panel
from .workspace_team import members, setup_decision


class TeamPanel(Panel):
    def advance(self, state):
        try:
            super().advance(state)
        except BudgetExceeded as exc:
            if str(exc) not in {"Insufficient member budget", "Insufficient group budget"}:
                raise
            # Changing a cap starts a new round. Never charge or mutate a retained draft retroactively.
            message = "成员或分组额度不足，本次未派发。请调整额度后重新启动一轮。"
            self.store.publish("team.denied", message, patch=dict(
                status="waiting", role="PI", active_member=None, decision=setup_decision(message),
                revision=state["revision"] + 1, work="team", stage="reading", cards=[], ballots=[],
                candidates=[], conflicts=[], selected=None, suggested=None, reading=None, supplement=None))

    def _freeze(self, state):
        self._save(f"v{state['revision']}/team", dict(
            version=state["team_version"], team=state["team"], profiles=state["profiles"]))

    def _prior_reading(self, state):
        return self._read(f"v{state['revision']}/readings")

    def _reading(self, state):
        self._freeze(state)
        if "discovery" in state and state["discovery"]["phase"] != "ready":
            from .discovery import Discovery
            return Discovery(self, state).run()
        if state["work"] == "supplement":
            return super()._reading(state)
        prefix = f"v{state['revision']}/"
        request = dict(self.packet, documents={}, instructions=STAGE_INSTRUCTIONS["literature"])
        if "discovery" in request:
            # Cross-check the papers without seeding the readers with the planner's preferred question.
            request["discovery"] = {"papers": request["discovery"]["papers"]}
        notes, excerpts = [], []
        for index, reader in enumerate(members(state["team"], "reader"), 1):
            note = self._call(prefix + f"reader-{index}", "literature", request, member=reader)
            # Some readers echo the envelope role alongside the literature report.
            # Keep the original response on disk and validate every report field as usual.
            if isinstance(note, dict) and note.get("role") == "literature":
                note = {k: v for k, v in note.items() if k != "role"}
            validate_stage("literature", note, {}, self.sources)
            notes.append(note)
            excerpt = "\n".join(f"{w['source_id']} · {w['findings']} {w['limitations']} “{w['quote']}”"
                                for w in note["works"]) or " ".join(note["coverage_limits"])
            excerpts.append(reader["name"] + " · " + excerpt)
        self._save(prefix + "readings", notes)
        self.store.publish("reading.completed", f"已核对 {len(notes)} 份独立阅读记录，开始分头拟题",
                           patch=dict(reading="\n\n".join(excerpts), stage="review", work="review"))

    def _review(self, state):
        self._freeze(state)
        prefix = f"v{state['revision']}/"
        cards, candidates = state["cards"], state["candidates"]
        if not cards:
            # Each author sees only frozen sources and one reading, never the other drafts.
            readings = self._prior_reading(state)
            entries = []
            for i, author in enumerate(members(state["team"], "author")):
                request = dict(self.packet, independent_proposal=True, constraints=self.project.config["limits"],
                               instructions=team_review.proposal_instructions(),
                               prior_reading=readings[i % len(readings)])
                if context := request.get("discovery"):
                    papers = context["papers"]
                    # One author tests the lead. Give the others independent starting points.
                    order = sorted(papers, key=lambda sid: papers[sid]["id"] != context["evidence"][0])
                    if i:
                        request["discovery"] = {"papers": papers}
                    request["primary_source"] = order[i % len(order)]
                response = self._call(prefix + f"author-{i+1}", "agenda", request, member=author)
                entries.append((author["id"], team_review.validate_proposal(response, self.sources)))
            cards, candidates = team_review.pool(entries)
            self.store.publish("agenda.proposed", f"{len(entries)} 份独立提案形成 {len(cards)} 个待评问题",
                               patch=dict(cards=cards, candidates=candidates))
        elif not self._prior_reading(state):
            # A PI revision changes the reviewed question, not its original proposal.
            self._save(prefix + "readings", self._read(f"v{state['revision'] - 1}/readings"))
        self._save(prefix + "pool", candidates)
        self._save(prefix + "cards", cards)
        judges = members(state["team"], "judge")
        packets = team_review.judge_packets(cards, len(judges), self.project.config["seed"])
        ballots = []
        for i, (judge, (packet, mapping)) in enumerate(zip(judges, packets, strict=True), 1):
            packet["constraints"] = self.project.config["limits"]
            vote = self._call(prefix + f"judge-{i}", "judge", packet, member=judge)
            ballots.append(dict(team_review.ballot(vote, mapping), member_id=judge["id"], lens=judge["lens"]))
        result = team_review.tally(cards, ballots)
        self._save(prefix + "panel", dict(ballots=ballots, result=result))
        suggested = result["selected"]
        conflicts = result["conflicts"]
        message = f"{len(judges)} 份评审已锁定，{len(conflicts)} 个问题存在分歧。"
        self.store.publish("review.completed", message, patch=dict(
            status="waiting", ballots=ballots, conflicts=conflicts, suggested=suggested,
            selected=suggested, role="PI", active_member=None,
            decision=review_decision(state["demo"], suggested, message, team=True)))
