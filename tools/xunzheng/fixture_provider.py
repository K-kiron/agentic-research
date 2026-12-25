"""Loopback regression fixture for the launcher's compatible provider.

Run with the package installed and use the printed base URL without a key.
Select fixture-reader, fixture-research or fixture-review. Use fixture-fail
to exercise a rejected probe with a usage receipt. Requests, token counts and
model names belong to a scripted rTaste replay. No upstream service is used.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json

from agentic_research.contracts import strict_loads
from agentic_research.taste import TasteDriver
from agentic_research.team_demo import OBJECTIVE, _objective, _vote
from agentic_research.workspace_demo import OBJECTIVES, proposals
from agentic_research.workspace_team import FOCUS


MODELS = {"fixture-reader": "sim-verify", "fixture-research": "sim-explore",
          "fixture-review": "sim-balanced"}
NOTE = proposals()["cards"][0]["quote"]


def replay(model, request):
    role = request["role"]
    if model == "fixture-fail" and role == "connection":
        return {"ok": False}
    profile = MODELS[model]
    if role == "connection":
        return {"ok": True}
    data = request["payload"]
    if role in {"agenda", "judge"}:
        lens = next(k for k, v in FOCUS.items() if v == data["research_strategy"]["focus"])
        if role == "judge":
            return _vote({"lens": lens, "profile": profile}, data)
    if role in {"agenda", "literature"}:
        sid, = data["sources"]
        spans = data["sources"][sid]["text"]
        excerpt = next(k for k, v in spans.items() if v == NOTE)
        if role == "agenda":
            card = next(c for c in proposals()["cards"] if c["id"] == OBJECTIVE[lens])
            del card["source_ids"]
            return {"cards": [dict(card, quote=excerpt)]}
        result = TasteDriver("good_bno").respond(role, data)
        result["works"][0].update(source_id=sid, quote=excerpt)
        return result

    if role in {"ideate", "implement", "review"}:
        # Restrict the archive to three policies that use pre-experiment judgments.
        card = data["task"]
        data = dict(data, cycle=data["cycle"] + 1)
    else:
        card = data["selected_card"]
    driver = TasteDriver(OBJECTIVES[_objective(card["question"])])
    driver.question = card["question"]
    result = driver.respond(role, data)
    if role == "gap":
        result["gaps"][0]["source_ids"] = card["source_ids"]
    for item in result.get("answers", []) + result.get("gaps", []) + result.get("hypotheses", []):
        item["rq_id"] = card["id"]
    if role == "design":
        experiment, = result["experiments"]
        experiment["task"]["budget"] = {"cycles": 3}
        experiment["comparison"] = "Compare uniform selection with proposer rank, mean judge rank and forecast."
        result["limitations"].append("Scripted offline fixture with simulated token receipts.")
    if role == "synthesis" and not data["search_summary"]["selection"]["distinct_candidate"]:
        result["answers"][0].update(verdict="inconclusive", answer="No distinct candidate replaced the baseline.")
        result["contributions"][0]["status"] = "unresolved"
    return result


class Handler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def do_POST(self):
        if (self.path != "/v1/chat/completions" or "Authorization" in self.headers
                or "Origin" in self.headers or "Transfer-Encoding" in self.headers
                or self.headers.get_content_type() != "application/json"):
            return self.send_error(403)
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 2_097_152:
                raise ValueError
            body = strict_loads(self.rfile.read(size).decode("utf-8"))
            model = body["model"]
            request = strict_loads(body["messages"][-1]["content"])
            result = replay(model, request)
        except (AttributeError, IndexError, KeyError, RecursionError, StopIteration, TypeError, ValueError):
            return self.send_error(400)
        probe = request["role"] == "connection"
        content = json.dumps(result, ensure_ascii=False)
        response = json.dumps({
            "model": model,
            "choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 64 if probe else 1000, "completion_tokens": 8 if probe else 500},
        }, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(response)))
        self.end_headers()
        self.wfile.write(response)


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        print(f"http://127.0.0.1:{server.server_port}/v1", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
