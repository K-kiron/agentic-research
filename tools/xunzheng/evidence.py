"""Verified, read-only access to the archived first paired trial."""

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from statistics import mean
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile, ZipFile

ROOT = "Taste_Ablation/"
MANIFEST_SHA256 = "4742d5040be2b4b10b9f5d1f86f21a13180ec9af71c35aa24b658d8229eba7fa"
CHOICES_SHA256 = "4f1675e8430d4f4cd7d7ff3514a18d4af76f6a181777b73578af7591a458b7d6"
FIELDS = ("problem", "gap", "insight", "mechanism", "why")


def check(condition, *context):
    if not condition:
        raise ValueError("Evidence check failed: " + " ".join(map(str, context)))


def digest(value):
    return hashlib.sha256(value).hexdigest()


def fingerprint(value):
    encoded = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2)
    return digest((encoded + "\n").encode())


def story(proposal):
    return {field: proposal[field] for field in FIELDS}


def verified_files(path):
    """Read members in memory. The trusted manifest is independent of the ZIP's own checksums."""
    files = {}
    with ZipFile(path) as archive:
        names = archive.namelist()
        check(len(names) == len(set(names)), "duplicate member")
        check(sum(item.file_size for item in archive.infolist()) <= 32 * 1024**2, "unexpected archive size")
        check(ROOT + "manifest.sha256" in names, "missing archive manifest")
        manifest = archive.read(ROOT + "manifest.sha256")
        check(digest(manifest) == MANIFEST_SHA256, "unknown first-trial manifest")
        entries = [line.split("  ", 1) for line in manifest.decode().splitlines()]
        check(len(names) == len(entries) + 1, "unlisted member")
        for expected, name in entries:
            content = archive.read(ROOT + name)
            check(digest(content) == expected, "member digest", name)
            if name.startswith("trials/"):
                files[name.removeprefix("trials/")] = content
    return files


class Evidence:
    def __init__(self, path):
        self.files = verified_files(path)
        self.rows = self.read("rows.json")
        self.usage = [json.loads(line) for line in self.files["usage.jsonl"].splitlines()]
        self.calls = {}
        for name, data in self.files.items():
            if name.startswith("calls/"):
                record = json.loads(data)
                request = record["request"]
                key = request["case"], request["tag"]
                check(key not in self.calls and fingerprint(record["answer"]) == record["hash"], "response")
                self.calls[key] = record
        self.check_ledger()
        self.check_selection()

    def read(self, path):
        return json.loads(self.files[path])

    def case_file(self, case, path):
        return self.read(f"{case}/{path}")

    def answer(self, case, tag):
        return self.calls[case, tag]["answer"]

    def inputs(self, case, tag):
        return json.loads(self.calls[case, tag]["request"]["input_json"])

    def check_ledger(self):
        pending, successes = {}, set()
        self.numbers = {}
        for n, event in enumerate(self.usage, 1):
            uid, key = event["id"], (event["case"], event["tag"])
            identity = key, event["key"], event["model"]
            if event["status"] == "reserved":
                check(uid not in self.numbers, "duplicate reservation", n)
                self.numbers[uid] = len(self.numbers) + 1
                pending[uid] = identity
                continue
            check(pending.pop(uid, None) == identity, "settlement", n)
            if event["status"] == "ok":
                req = self.calls[key]["request"]
                check(key not in successes and event["requests"] == 1, "duplicate successful call", n)
                check(fingerprint(req) == event["key"] and req["model"] == event["model"], "request", n)
                successes.add(key)
        check(not pending and successes == set(self.calls), "incomplete ledger")
        check(Counter(e["status"] for e in self.usage) == {"reserved": 927, "ok": 925, "failed": 2},
              "ledger counts")

    def check_selection(self):
        frozen = self.read("choices.json")
        nominees = self.read("nominations.json")
        check(fingerprint(frozen["blocks"]) == frozen["hash"] == nominees["choices_hash"] == CHOICES_SHA256,
              "frozen choices")
        ids = [r["id"] for r in self.rows]
        check(len(set(ids)) == len(ids) == 18 and ids == self.read("design.json")["ids"], "case order")
        pilots = {r["id"]: r["pilot"] for r in self.rows if not r["open_ended"]}
        check(len(pilots) == 12 and fingerprint(pilots) == nominees["pilot_hash"], "pilot results")
        for row, selected in zip(self.rows, frozen["blocks"], strict=True):
            case = row["id"]
            base = {k: v for k, v in row.items() if k not in {"pilot", "final"}}
            base["choices"] = {k: v for k, v in row["choices"].items() if k != "E"}
            check(base == selected == self.case_file(case, "selection.json"), "selection", case)
            check(fingerprint(row["proposals"]) == self.case_file(case, "candidate_set.json")["hash"],
                  "candidate list", case)
            totals = [sum(a["ranks"]) for a in row["arena"]]
            for kind, arms in (("direct", "AB"), ("arena", "CD")):
                for half, arm in enumerate(arms):
                    order = row["rankings"][kind][half]
                    check(sorted(order) == list(range(3 * half, 3 * half + 3)) and
                          order[0] == row["choices"][arm], "selected card", case, arm)
                    if kind == "arena":
                        ranks = [totals[i] for i in order]
                        check(ranks == sorted(ranks), "arena order", case)
            if not row["open_ended"]:
                self.check_measurements(row, nominees["E"][case])

    def check_measurements(self, row, nominee):
        case = row["id"]
        for stage in ("pilot", "final"):
            result = self.case_file(case, stage + ".json")
            value = row[stage]
            check(value == result["value"] and fingerprint(value) == result["hash"], case, stage)
            check(value["case_id"] == case and value["split"] == stage, "split", case)
            for protocol, score in value["scores"].items():
                average = mean(s["scores"][protocol] for s in value["per_seed"])
                check(abs(average - score) < 1e-12, "seed aggregate", case, protocol)
        pair = row["rankings"]["arena"][1][:2]
        scores = row["pilot"]["scores"]
        # max preserves D on a tied pilot.
        best = max(pair, key=lambda i: scores[row["proposals"][i]["protocol_id"]])
        check(nominee == row["choices"]["E"] == best, "pilot nomination", case)


def run_cli(filename, variable, build):
    """Require both paths. Publish a complete script only after validation."""
    parser = argparse.ArgumentParser(description=f"Build offline {filename} from the first trial.")
    parser.add_argument("archive", type=Path)
    parser.add_argument("output_directory", type=Path)
    args = parser.parse_args()
    if not args.archive.is_file() or not args.output_directory.is_dir():
        parser.error("Supply an existing evidence ZIP and an existing output directory.")
    destination = args.output_directory / filename
    try:
        check(args.archive.resolve() != destination.resolve(), "input and output must differ")
        data = build(Evidence(args.archive), args.output_directory)
        payload = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        check(not re.search(r"(?i)sk-[a-z0-9_-]{20,}|bearer\s+[a-z0-9_-]{15,}|api[_-]?key|"
                            r'"(?:request|ticket|authorization|input_json|system|key|hash)"\s*:', payload),
              "private fields")
        payload = payload.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
        script = f"window.{variable}={payload};\n".encode()
        handle = NamedTemporaryFile(dir=args.output_directory, delete=False)
        temp = Path(handle.name)
        try:
            with handle:
                handle.write(script)
            check(temp.read_bytes() == script, "output readback")
            temp.replace(destination)
        finally:
            temp.unlink(missing_ok=True)
        print(f"Wrote {filename} ({len(data)} records).")
    except (BadZipFile, OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        parser.error(str(exc))
