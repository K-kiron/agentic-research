"""Read-only replay starts from a completed, internally consistent experiment."""

from copy import deepcopy
import json

import pytest
from test_hub_lab import provider  # noqa: F401
from test_isolated_lab import advance, command, lab  # noqa: F401

from agentic_research import isolated_runner
from agentic_research.core import _hash, _json
from agentic_research.experiment_evidence import verified_final
from agentic_research.study import Study


@pytest.fixture
def archived(lab):  # noqa: F811
    project, log = lab
    if advance(project)["phase"] == "resources":
        command(project, "provision")
        assert advance(project)["phase"] == "protocol"
    log["outcomes"] = ["crash", "success"]
    command(project, "pilot", reason="Original registration")
    assert advance(project)["phase"] == "lock"
    command(project, "seal", reason="One evaluation")
    assert advance(project)["phase"] == "done"
    command(project, "finish", reason="Archive")
    advance(project)
    return Study(project.study.directory), project.store.snapshot()


@pytest.mark.parametrize("lab", ["isolated", "hub"], indirect=True)
@pytest.mark.usefixtures("provider")
def test_read_only_evidence_after_repair(archived, monkeypatch):
    study, state = archived
    monkeypatch.setattr(isolated_runner, "run_program", lambda *_: pytest.fail("unexpected dispatch"))

    def snapshot():
        return {p: (p.stat().st_mtime_ns, _hash(p)) for p in study.directory.rglob("*") if p.is_file()}

    before, original = snapshot(), deepcopy(state)
    for _ in range(2):
        result = verified_final(study, state)
        assert result == state["lab"]["final_run"]
        result["inputs"]["seeds"].clear()
    assert snapshot() == before and state == original


def test_reject_changed_snapshot_or_approval(archived):
    study, state = archived
    for change in (
        lambda s: s.update(status="running"),
        lambda s: s["history"].pop(-2),
        lambda s: s["history"][-3].update(reason="new statistical rule"),
        lambda s: s["history"][-2].update(protocol="changed"),
        lambda s: s["history"][-1].update(reason="new conclusion"),
        lambda s: s["lab"]["attempts"].pop(0),
        lambda s: s["lab"]["attempts"][-1].update(ok=False),
        lambda s: s["lab"]["plan"].update(threshold=1),
        lambda s: s["lab"]["result"].update(verdict="inconclusive"),
        lambda s: s["lab"]["final_run"]["inputs"].update(seeds=s["lab"]["attempts"][0]["inputs"]["seeds"]),
    ):
        altered = deepcopy(state)
        change(altered)
        with pytest.raises(ValueError):
            verified_final(study, altered)


def test_reject_missing_or_inconsistent_artifact_even_with_updated_checksum(archived):
    study, state = archived
    manifest = json.loads(study.state_path.read_bytes())
    path = "review/lab/final-started.json"
    marker = study.directory / path
    original = marker.read_bytes()
    dispatch = json.loads(original)
    dispatch["approval"]["reason"] = "modified"
    marker.write_text(json.dumps(dispatch), encoding="utf-8")
    assert not study.audit()["ok"]
    with pytest.raises(ValueError):
        verified_final(study, state)
    manifest["artifacts"][path] = _hash(marker)
    study.state_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert study.audit()["ok"]
    with pytest.raises(ValueError):
        verified_final(study, state)
    marker.write_bytes(original)
    del manifest["artifacts"][path]
    study.state_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError):
        verified_final(study, state)


def test_reject_score_mismatch_despite_consistent_snapshot_and_report(archived):
    study, state = archived
    manifest = json.loads(study.state_path.read_bytes())
    for name in ("final", "report"):
        path = f"review/lab/{name}.json"
        file = study.directory / path
        value = json.loads(file.read_bytes())
        value["summary"]["effect"] += 1
        file.write_text(_json(value), encoding="utf-8")
        manifest["artifacts"][path] = _hash(file)
    study.state_path.write_text(_json(manifest), encoding="utf-8")
    state["lab"]["result"]["effect"] += 1
    state["lab"]["final_run"]["summary"]["effect"] += 1
    assert study.audit()["ok"]
    with pytest.raises(ValueError):
        verified_final(study, state)
