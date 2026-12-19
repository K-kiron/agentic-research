"""Exercise the generation protocols with recorded, local stub responses."""

from copy import deepcopy
import json

import pytest

from agentic_research.taste_spark import (
    PATTERNS, UPSTREAM, _triage, generate_plain, generate_spark,
)


def packet():
    return {
        "topic": "Forecast a target from sparse observations",
        "domain": "prediction",
        "objective": "error",
        "sources": [{"id": s, "title": "Sample", "abstract": "Synthetic study.", "private": "hidden"}
                    for s in ("A", "B", "C")],
        "protocols": [{"id": p, "description": f"study method {p}", "observed": "hidden"}
                      for p in ("tiny", "large", "adapt", "unused")],
        "peers": ["hidden"],
        "final_measurements": ["hidden"],
    }


def cards(pids):
    text = "Compare the same two protocols on the same data by measuring the average error on a fresh test sample."
    return [{"problem": text, "gap": text, "insight": text, "mechanism": text, "why": text,
             "protocol_id": p, "source_ids": ["A", "B"]} for p in pids]


class Stub:
    def __init__(self, open_ended=False):
        self.tags = []
        self.payloads = {}
        self.pids = ["route1", "route2", "route3"] if open_ended else ["tiny", "large", "adapt"]

    def __call__(self, tag, instruction, data):
        assert tag not in self.tags
        assert "hidden" not in json.dumps(data)
        self.tags.append(tag)
        self.payloads[tag] = deepcopy(data)
        if data.get("open_ended"):
            assert "Open-ended mode" in instruction
            assert all(not p["description"] for p in data["protocols"])
        if tag == "spark_map":
            return {"papers": [{"source_id": sid, "relevance": "core" if sid != "C" else "off_topic",
                                "patterns": ["controlled_diagnostic_design"],
                                "finding": "finding", "residue": "missing"}
                               for sid in ("B", "A", "C")]}
        if tag == "spark_diagnose":
            return {"gaps": [{"bottleneck": p, "stakes": "compute", "alternative": "overfit",
                              "source_ids": ["A", "B"]} for p in self.pids]}
        if tag == "spark_select_draft":
            return {"drafts": [{"protocol_id": p, "source_ids": ["A", "B"], "claim": "claim",
                                "pattern": "controlled_diagnostic_design", "tactic": "C02",
                                "reason": "isolate", "mechanism": "project", "naive": "average",
                                "falsifier": "no change"} for p in self.pids]}
        if tag == "spark_overlap":
            return {"checks": [{"protocol_id": p, "matches": {"A": "0000", "B": "111?", "C": "0010"},
                                "delta": "narrower"} for p in self.pids]}
        if tag == "spark_audit":
            return {"reviews": [{"protocol_id": p, "problem": "open", "method": "testable",
                                 "fit": "fit", "naive_check": "match", "change": "bound"}
                                for p in self.pids]}
        if tag.startswith("spark_recheck"):
            return {"checks": [{"protocol_id": p, "status": "ok", "reason": "testable"}
                               for p in self.pids]}
        assert tag in ("plain_generate", "spark_revise") or tag.startswith("spark_repair")
        return {"cards": cards(self.pids)}


def test_patterns_have_stable_parent_bindings():
    assert len(UPSTREAM) == 40
    assert len(PATTERNS) == 15
    codes = [code for _, tactics in PATTERNS.values() for code in tactics]
    assert sorted(codes) == [f"C{n:02d}" for n in range(31)]
    assert "C11" in PATTERNS["assumption_audit_and_pivot"][1]


@pytest.mark.parametrize("open_ended", [True, False])
def test_same_card_contract_and_no_reference_leakage(open_ended):
    original = dict(packet(), open_ended=open_ended)
    plain, spark = Stub(open_ended), Stub(open_ended)
    assert generate_plain(original, plain) == generate_spark(original, spark) == cards(spark.pids)
    assert plain.tags == ["plain_generate"]
    assert spark.tags == ["spark_map", "spark_diagnose", "spark_select_draft", "spark_overlap",
                          "spark_audit", "spark_revise", "spark_recheck"]
    assert spark.payloads["spark_diagnose"]["literature"]["frequency"] == {"controlled_diagnostic_design": 2}
    assert len(spark.payloads["spark_revise"]["sources"]) == 2
    assert len(spark.payloads["spark_overlap"]["sources"]) == 3
    assert "patterns" not in plain.payloads["plain_generate"]
    assert "peers" in original and original["protocols"] == packet()["protocols"]


def test_prior_art_uses_most_threatening_source_and_treats_uncertainty_separately():
    result = {"checks": [{"protocol_id": "p", "matches": {"A": "1000", "B": "?1??", "C": "0011"},
                          "delta": "uncertain"}]}
    check, = _triage(result, ["p"], ["A", "B", "C"])
    assert check["closest"]["source_id"] == "C"
    assert check["closest"]["level"] == 3
    assert check["possible_level"] == 1
    with pytest.raises(ValueError, match="cover every source"):
        _triage(result, ["p"], ["A", "B", "C", "missing"])
    result["checks"][0]["matches"]["B"] = "1111"
    check, = _triage(result, ["p"], ["A", "B", "C"])
    assert check["closest"]["level"] == 1


def test_independent_review_must_revisit_a_repaired_card():
    stub = Stub()

    def review(tag, instruction, data):
        result = stub(tag, instruction, data)
        if tag == "spark_recheck":
            result["checks"][0]["status"] = "repair"
        return result

    assert generate_spark(packet(), review) == cards(stub.pids)
    assert stub.tags[-3:] == ["spark_recheck", "spark_repair", "spark_recheck_final"]
    assert len(stub.payloads["spark_repair"]["findings"]) == 1


def test_unresolved_contradiction_stops_generation():
    stub = Stub()

    def review(tag, instruction, data):
        result = stub(tag, instruction, data)
        if tag.startswith("spark_recheck"):
            result["checks"][1]["status"] = "repair"
        return result

    with pytest.raises(ValueError, match="Unresolved"):
        generate_spark(packet(), review)


@pytest.mark.parametrize("fault", ["wrong_protocol", "unknown_source", "oversize", "duplicate"])
def test_plain_invalid_card_attempts_are_bounded(fault):
    tags = []

    def invalid(tag, instruction, data):
        tags.append(tag)
        proposed = cards(["tiny", "large", "adapt"])
        if fault == "wrong_protocol":
            proposed[0]["protocol_id"] = "unknown"
        elif fault == "unknown_source":
            proposed[0]["source_ids"] = ["unknown"]
        elif fault == "oversize":
            proposed[0]["gap"] = "a " * 200
        else:
            proposed[0]["protocol_id"] = "large"
        return {"cards": proposed}

    with pytest.raises(ValueError, match="plain_generate validation failed"):
        generate_plain(packet(), invalid)
    assert len([t for t in tags if "_length" in t]) == (5 if fault == "oversize" else 0)
    assert [t for t in tags if "_length" not in t] == ["plain_generate"] + [f"plain_generate_fix{i}" for i in range(1, 9)]


def test_wrong_parent_tactic_repaired_in_fresh_request():
    stub = Stub()
    corrected = []

    def generate(tag, instruction, data):
        if tag == "spark_select_draft_fix1":
            assert "Use a tactic" in data["correction"]
            corrected.append(tag)
            data["previous_response"]["drafts"][0]["tactic"] = None
            return data["previous_response"]
        result = stub(tag, instruction, data)
        if tag == "spark_select_draft":
            result["drafts"][0]["tactic"] = "C07"
        return result

    assert generate_spark(packet(), generate) == cards(stub.pids)
    assert corrected == ["spark_select_draft_fix1"]


def test_transport_error_does_not_retry():
    calls = []

    def offline(tag, instruction, data):
        calls.append(tag)
        raise RuntimeError("transport failed")

    with pytest.raises(RuntimeError, match="transport"):
        generate_spark(packet(), offline)
    assert calls == ["spark_map"]



def test_qualified_tactic_decoded_without_mutating_original_response():
    stub = Stub()
    raw = []

    def generate(tag, instruction, data):
        result = stub(tag, instruction, data)
        if tag == "spark_select_draft":
            result["drafts"][0].update(pattern="controlled_diagnostic_design/C02", tactic=None)
            raw.append(result)
        return result

    generate_spark(packet(), generate)
    first = stub.payloads["spark_overlap"]["drafts"][0]
    assert first["pattern"] == "controlled_diagnostic_design" and first["tactic"] == "C02"
    assert raw[0]["drafts"][0]["tactic"] is None
