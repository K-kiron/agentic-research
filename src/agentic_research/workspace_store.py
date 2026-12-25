"""Durable, project-local public state, its event cursor and PI command receipts."""

from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3


def _encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


class ProjectStore:
    """Publish only public fields. Raw provider, blinded and evaluator data live elsewhere."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "project.sqlite3"
        if self.path.is_symlink():
            raise ValueError("Expected a local project database")
        with self._transaction(write=True) as db:
            db.execute("CREATE TABLE IF NOT EXISTS workspace (id INTEGER PRIMARY KEY, state TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO workspace VALUES (1, '{}')")
            db.execute("CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY, event TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS commands (id TEXT PRIMARY KEY, body TEXT NOT NULL, "
                       "seq INTEGER NOT NULL REFERENCES events(seq))")

    @contextmanager
    def _transaction(self, *, write=False):
        # A short-lived connection per operation supports both worker and HTTP threads.
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    @staticmethod
    def _state(db):
        return json.loads(db.execute("SELECT state FROM workspace WHERE id=1").fetchone()[0])

    @staticmethod
    def _sequence(db):
        return db.execute("SELECT coalesce(max(seq), 0) FROM events").fetchone()[0]

    @staticmethod
    def _events(db, after, limit):
        rows = db.execute("SELECT seq, event FROM events WHERE seq > ? ORDER BY seq LIMIT ?", (after, limit))
        return [dict(json.loads(event), seq=seq) for seq, event in rows]

    def events(self, after: int, limit: int = 200):
        """Fetch a committed prefix after the supplied cursor, excluding the cursor."""
        with self._transaction() as db:
            if type(after) is not int or not 0 <= after <= self._sequence(db):
                raise ValueError("Invalid project cursor")
            if type(limit) is not int or not 1 <= limit <= 1000:
                raise ValueError("Invalid batch size")
            return self._events(db, after, limit)

    def _snapshot(self, db):
        seq = self._sequence(db)
        return dict(self._state(db), seq=seq, events=self._events(db, max(0, seq - 200), 200))

    def snapshot(self):
        with self._transaction() as db:
            return self._snapshot(db)

    def _publish(self, db, kind, message, patch, fields):
        if patch is not None:
            if not isinstance(patch, dict) or {"events", "seq", "csrf"} & patch.keys():
                raise ValueError("Invalid project update")
            state = self._state(db)
            state.update(patch)
            db.execute("UPDATE workspace SET state=? WHERE id=1", (_encode(state),))
        event = dict(fields, kind=kind, message=message, at=datetime.now(timezone.utc).isoformat())
        seq = db.execute("INSERT INTO events (event) VALUES (?)", (_encode(event),)).lastrowid
        return dict(event, seq=seq)

    def publish(self, kind, message, *, patch=None, **fields):
        with self._transaction(write=True) as db:
            return self._publish(db, kind, message, patch, fields)

    def command(self, body, apply):
        """Run a pure transition once. The event, state update and receipt commit together."""
        if not isinstance(body, dict) or any(
            not isinstance(body.get(k), str) or not body[k].strip() or len(body[k]) > 128
            for k in ("id", "action")
        ):
            raise ValueError("Expected a command id and action")
        encoded = _encode(body)
        with self._transaction(write=True) as db:
            previous = db.execute("SELECT body,seq FROM commands WHERE id=?", (body["id"],)).fetchone()
            if previous is not None:
                if previous[0] != encoded:
                    raise ValueError("Command id already used for a different request")
                return {"ok": True, "seq": previous[1]}
            snapshot = self._snapshot(db)
            decision = snapshot.get("decision")
            if "decision_id" in body and (not decision or body["decision_id"] != decision["id"]):
                raise ValueError("This decision is no longer current")
            kind, message, patch = apply(snapshot, body)
            event = self._publish(db, kind, message, patch, {
                "command_id": body["id"], "action": body["action"],
            })
            db.execute("INSERT INTO commands VALUES (?,?,?)", (body["id"], encoded, event["seq"]))
            return {"ok": True, "seq": event["seq"]}
