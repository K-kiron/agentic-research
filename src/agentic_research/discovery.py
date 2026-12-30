"""Topic-only evidence discovery before a team proposes research questions."""

from datetime import datetime, timezone
import hashlib
import re

from . import paper_sources
from .contracts import strict_loads
from .core import _atomic, _load
from .research_contracts import validate_brief
from .study import Study
from .workspace_decisions import decision
from .workspace_team import members

_ROUNDS = 3
_SEARCH = """Plan this round's search. Return {"strategy":string,"queries":[string]}.
Give a short public search objective, not private reasoning. Supply 1 or 2 different short
English arXiv keyword searches (2-4 terms each, plain text, no field syntax or operators).
Prefer precise field terms over long phrases. Adapt to earlier results and the missing evidence.
In later rounds specifically look for counterevidence, confounds or the closest competing method.
Do not repeat a query. Send only relevant scientific keywords, never personal information."""
_SELECT = """Select one or two previously unread papers from candidates, using their exact IDs.
Return {"ids":[string],"reason":string}. Prefer direct evidence for the question and a strong
alternative. When relevant include a cited paper (via) to check the original claim. Use [] if
none is relevant. Give a brief public justification. Never invent identifiers."""
_READ = """Read all supplied body passages in order. Return {"notes":[{"span":string,
"finding":string,"limitation":string}]}. Select 1-3 decisive passage IDs such as s4 as anchors
for findings, methods or counterevidence. Preserve exact keys. Distinguish measurements,
prior work, limitations and hypotheses. Do not infer findings from references or headings.
Return [] for notes if nothing here bears on the question. Keep each field under 400 characters."""
_ASSESS = """Assess whether an unresolved, valuable and falsifiable question is supported.
Return {"ready":boolean,"question":string,"evidence":[string],"gap":string,"reason":string}.
Use exact paper IDs from the supplied evidence, at least two for ready. Name a concrete
intervention, comparator and measurable outcome in the question. Describe the missing control
or contrary evidence to search for next in gap. Give a short public rationale referring to the
sources and boundaries. The first round is exploratory. Never claim novelty is established.
Set ready=false and question="" when evidence is inadequate. Do not force a result at the limit."""


def topic_brief(folder, topic, calls):
    """Record a direction only. The team searches after the PI starts it."""
    topic = topic.strip()
    if not 1 <= len(topic) <= 2000 or not 6 <= calls <= 16:
        raise ValueError("Supply a topic of 1–2000 characters and 6–16 experiment calls")
    brief = validate_brief(dict(version=1, name=topic[:80], topic=topic,
                                as_of=datetime.now(timezone.utc).date().isoformat(),
                                sources=[], budget={"agent_calls": calls}))
    folder.mkdir()
    _atomic(folder / "brief.json", brief)
    return folder / "brief.json"


def pending():
    return dict(phase="pending", round=0, max_rounds=_ROUNDS, rounds=[], papers=[])


def article_text(store, identifier):
    """Expose only the verified body, never a caller-supplied path or raw model traffic."""
    papers = store.snapshot().get("discovery", {}).get("papers", [])
    paper = next((p for p in papers if p["id"] == identifier), None)
    if not paper or "artifact" not in paper:
        return None
    key = paper["artifact"]
    study = Study(store.root / "study")
    if (study.directory != store.root / "study" or
            not re.fullmatch(r"review/discovery/v[0-9]+/r[1-3]/article-[01]\.json", key)):
        raise ValueError("Invalid paper path")
    digest = _load(study._path("state.json"))["artifacts"].get(key)
    with study._path(key).open("rb") as stream:
        data = stream.read(2_097_153)
    if len(data) > 2_097_152 or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Paper extraction changed")
    result = strict_loads(data.decode("utf-8"))["result"]
    if result["url"] != paper["text_url"]:
        raise ValueError("Paper identity changed")
    return result["text"]


def _string(value, limit=1000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise InvalidResponse
    return value.strip()


def _choices(items, allowed, maximum):
    if not isinstance(items, list) or len(items) > maximum or any(
            not isinstance(item, str) or item not in allowed for item in items):
        raise InvalidResponse
    return list(dict.fromkeys(items))


class InvalidResponse(ValueError):
    """An unusable answer must not become evidence or a trusted network request."""


def _chunks(text):
    # Keep a reversible offset in the retained extraction for each public quote.
    for start in range(0, len(text), 25000):
        section = text[start:start + 25000]
        spans, offsets = {}, {}
        for match in re.finditer(r".{1,220}(?=\s|$)|.{1,220}", section):
            if match.group().strip():
                key = f"s{len(spans) + 1}"
                spans[key] = match.group()
                offsets[key] = start + match.start()
        if spans:
            yield spans, offsets


class Discovery:
    """One bounded batch. Rebuild from immutable results, never from a browser snapshot."""

    def __init__(self, panel, state):
        self.panel = panel
        self.project = panel.project
        self.readers = members(state["team"], "reader")
        self.topic = panel.packet["topic"]
        self.root = f"discovery/v{state['revision']}"
        self.view = pending()
        self.papers = {}
        self.retry = None
        retry = next((h for h in reversed(state["history"]) if h["action"] == "retry_search"), None)
        if retry:
            previous = panel._read(f"discovery/v{retry['revision']}/result")
            self.retry = dict(pi_focus=retry["reason"], previous_rounds=previous["rounds"],
                              stop_reason=previous["reason"])

    def publish(self, phase, message, **patch):
        self.view["phase"] = phase
        self.panel.store.publish("discovery." + phase, message, patch=dict(discovery=self.view, **patch),
                                 role="literature", round=self.view["round"])

    def model(self, key, task, instructions, member, **data):
        request = dict(topic=self.topic, discovery_task=task, instructions=instructions,
                       round=self.view["round"], max_rounds=_ROUNDS, **data)
        return self.panel._call(self.prefix + key, "literature", request, member=member)

    def retrieve(self, key, fn, *args):
        path = self.prefix + key
        saved = self.panel._read(path)
        if saved is None:
            self.project.checkpoint()
            try:
                saved = dict(result=fn(*args), accessed=datetime.now(timezone.utc).date().isoformat())
            except ValueError:
                saved = dict(error="来源暂不可用或未取得可用正文")
            self.panel._save(path, saved)
        return saved

    def evidence(self):
        return [dict(id=p["id"], title=p["title"], status=p["status"], notes=p["notes"])
                for p in self.papers.values() if p.get("notes")]

    def add(self, found, via=None):
        for item in found:
            pid = item["id"]
            if pid not in self.papers:
                paper = dict(item, round=self.view["round"], status="found")
                self.papers[pid] = paper
                self.view["papers"].append(paper)
            if via and pid in via:
                self.papers[pid]["via"] = via[pid]

    def search(self, row, reader):
        self.publish("planning", f"第 {row['number']} 轮 · {reader['name']} 制定检索策略")
        plan = self.model("plan", "plan", _SEARCH, reader,
                          previous=self.view["rounds"][:-1], evidence=self.evidence(), retry=self.retry)
        row["strategy"] = _string(plan.get("strategy"))
        queries = plan.get("queries")
        if not isinstance(queries, list) or not 1 <= len(queries) <= 2:
            raise InvalidResponse
        used = {q["query"].casefold() for r in self.view["rounds"] for q in r["queries"]}
        for index, value in enumerate(queries):
            query = " ".join(_string(value, 120).split())
            if not re.fullmatch(r"[\w +.\-]+", query) or len(query) < 2:
                raise InvalidResponse
            if query.casefold() in used:
                continue
            used.add(query.casefold())
            entry = dict(query=query, ids=[], pending=True)
            row["queries"].append(entry)
            self.publish("searching", f"检索 · {query}")
            result = self.retrieve(f"search-{index}", paper_sources.search, query, 6)
            entry["pending"] = False
            if "error" in result:
                entry["error"] = result["error"]
            else:
                self.add(result["result"])
                entry["ids"] = [p["id"] for p in result["result"]]
                if entry["ids"]:
                    entry["index"] = result["result"][0].get("index")
            self.publish("searching", f"检索返回 {len(entry['ids'])} 篇 · {query}")

    def citations(self, row):
        # Interleave references from the previous round so one long bibliography cannot starve the rest.
        parents = [p for p in self.papers.values() if p.get("read_round") == row["number"] - 1]
        via = {}
        for n in range(8):
            for paper in parents:
                refs = paper.get("references", [])
                if n < len(refs) and (refs[n] not in self.papers or self.papers[refs[n]]["status"] == "found"):
                    via.setdefault(refs[n], paper["id"])
        if not via:
            return
        self.publish("searching", f"追踪 {min(8, len(via))} 条论文引用")
        result = self.retrieve("citations", paper_sources.resolve, list(via)[:8])
        if "error" in result:
            row["citation_error"] = result["error"]
        found = [p for p in result.get("result", []) if p["id"] in via]
        self.add(found, via)
        row["citations"] = [p["id"] for p in found]
        self.publish("searching", f"已核对 {len(found)} 篇引用文献")

    def select(self, row, reader):
        options = {p["id"]: dict(id=p["id"], title=p["title"], abstract=p["abstract"][:700], via=p.get("via"))
                   for p in self.papers.values() if p["status"] == "found"}
        if not options:
            return []
        self.publish("selecting", f"从 {len(options)} 篇候选中选择精读材料")
        choice = self.model("select", "select", _SELECT, reader, strategy=row["strategy"],
                            candidates=list(options.values()), prior_evidence=self.evidence())
        row["selection"] = _string(choice.get("reason"))
        row["selected"] = _choices(choice.get("ids"), options, 2)
        return [self.papers[pid] for pid in row["selected"]]

    def read(self, paper, index, reader):
        pid = paper["id"]
        paper.update(status="fetching", read_round=self.view["round"])
        self.publish("reading", f"获取正文 · {paper['title']}")
        key = f"article-{index}"
        result = self.retrieve(key, paper_sources.read, {k: paper[k] for k in ("id", "url", "title", "abstract")})
        if "error" in result:
            paper.update(status="failed", error=result["error"])
            self.publish("reading", f"{pid} 未取到正文，保留摘要")
            return
        doc = result["result"]
        chunks = list(_chunks(doc["text"]))
        if not chunks:
            raise InvalidResponse
        paper.update(status="reading", format=doc["format"], chars=len(doc["text"]), chunks=len(chunks),
                     processed=0, notes=[], references=doc["references"], text_url=doc["url"],
                     accessed=result["accessed"],
                     artifact=f"review/{self.prefix}{key}.json")
        for n, (spans, offsets) in enumerate(chunks, 1):
            self.publish("reading", f"{reader['name']} 正在精读 {pid} · {n}/{len(chunks)}")
            answer = self.model(f"{key}-{n}", "read", _READ, reader, id=pid, title=paper["title"],
                                chunk=n, chunks=len(chunks), passages=spans)
            notes = answer.get("notes")
            if not isinstance(notes, list) or len(notes) > 3:
                raise InvalidResponse
            validated = []
            for note in notes:
                if not isinstance(note, dict) or _string(note.get("span")) not in spans:
                    raise InvalidResponse
                span = note["span"].strip()
                validated.append(dict(quote=spans[span], offset=offsets[span], chunk=n, reader=reader["name"],
                                      finding=_string(note.get("finding")),
                                      limitation=_string(note.get("limitation"))))
            paper["notes"].extend(validated)
            paper["processed"] = n
        paper["status"] = "read" if doc["complete"] else "partial"
        label = "正文读完" if doc["complete"] else "部分正文"
        self.publish("reading", f"{pid} · {label} · {len(paper['notes'])} 条摘录")

    def assess(self, row, reader):
        evidence = self.evidence()
        if not evidence:
            row.update(gap="未取得带原文定位的证据，请调整关键词或改选可读论文。", reason="尚无可核对的摘录")
            return False
        self.publish("assessing", f"{reader['name']} 核查证据缺口和反例")
        answer = self.model("assess", "assess", _ASSESS, reader, evidence=evidence,
                            searches=self.view["rounds"])
        ids = _choices(answer.get("evidence"), {p["id"] for p in evidence}, len(evidence))
        question = answer.get("question")
        if type(answer.get("ready")) is not bool or not isinstance(question, str) or len(question) > 1000:
            raise InvalidResponse
        row.update(evidence=ids, question=question.strip(), reason=_string(answer.get("reason")),
                   gap=_string(answer.get("gap")))
        completed = sum(any(q["ids"] for q in r["queries"]) for r in self.view["rounds"])
        if not (answer["ready"] and row["question"] and completed >= 2 and len(ids) >= 2
                and any(self.papers[pid]["status"] == "read" for pid in ids)):
            return False
        return True

    def freeze(self, row):
        sources, preview, mapping = [], [], {}
        # Only exact text from the extracted articles can be quoted downstream.
        # Model interpretations stay in a separate context, never in the primary sources.
        for index, item in enumerate(self.evidence(), 1):
            paper = self.papers[item["id"]]
            sid = f"p{index}"
            paper["source_id"] = sid
            mapping[sid] = item
            text = "\n".join(n["quote"] for n in paper["notes"])
            path = f"sources/{sid}.txt"
            study = self.panel.study
            if path not in study.state["artifacts"]:
                study._artifact(path, text)
                study._save()
            elif study._path(path).read_text(encoding="utf-8") != text:
                raise ValueError("Changed discovery source")
            sources.append(dict(id=sid, title=paper["title"], url=paper["text_url"], published=None,
                                accessed=paper["accessed"], path=path))
            preview.append(dict(id=sid, title=paper["title"], excerpt=text[:900]))
        self.view.update(question=row["question"], reason=row["reason"], phase="ready")
        self.panel._save("discovery/context", dict(question=row["question"], gap=row["gap"],
                         evidence=row["evidence"], papers=mapping,
                         scope="Sources are exact extracted passages. Notes are interpretations. "
                               "Use the gap to propose independent, falsifiable alternatives."))
        self.panel._save(self.root + "/result", self.view)
        brief = self.panel._read("discovery/brief") or dict(self.panel.study.brief, sources=sources,
                                                         as_of=datetime.now(timezone.utc).date().isoformat())
        self.panel._save("discovery/brief", validate_brief(brief))
        self.publish("ready", f"已冻结 {len(sources)} 篇证据摘录，进入交叉核读与独立拟题", sources=preview)

    def run(self):
        try:
            for number in range(1, _ROUNDS + 1):
                self.prefix = f"{self.root}/r{number}/"
                self.view["round"] = number
                row = dict(number=number, strategy="", queries=[])
                self.view["rounds"].append(row)
                reader = self.readers[(number - 1) % len(self.readers)]
                self.search(row, reader)
                if number > 1:
                    self.citations(row)
                selected = self.select(row, reader)
                for index, paper in enumerate(selected):
                    self.read(paper, index, self.readers[(number - 1 + index) % len(self.readers)])
                if self.assess(row, self.readers[number % len(self.readers)]):
                    return self.freeze(row)
                self.publish("assessing", f"第 {number} 轮缺口 · {row['gap']}")
            reason = ("达到三轮上限。需要两轮有效检索、至少两篇有摘录的证据、至少一篇完整读取，"
                      "并由研究员提出可检验的问题。" + row["gap"])
        except InvalidResponse:
            reason = "模型未按检索协议返回有效字段或原文标识。未采纳该响应，请核查模型与记录。"
        self.view.update(phase="insufficient", reason=reason)
        self.panel._save(self.root + "/result", self.view)
        self.publish("insufficient", "证据尚不足，等待 PI 决定", role="PI", status="waiting", active_member=None,
                     decision=decision("discovery", "未形成有依据的研究问题", reason + "新批次会重新计费。",
                                       {"retry_search": "再检索一批", "stop": "搁置"}))
