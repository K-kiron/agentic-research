"""One local project's append-only model ledger. All amounts are integer micro-USD."""

from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3
import uuid


class BudgetExceeded(ValueError):
    """No dispatch was authorized."""

    def __init__(self, message, *, increasable=True):
        super().__init__(message)
        self.increasable = increasable


def _amount(value, minimum=0):
    if type(value) is not int or not minimum <= value <= 10**15:
        raise ValueError("Expected a bounded integer quantity")
    return value


def _identifier(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise ValueError("Expected a short nonempty identifier")
    return value


# An unknown record remains in the journal even after manual reconciliation.
_SCHEMA = """
CREATE TABLE IF NOT EXISTS budget (id INTEGER PRIMARY KEY, cap INTEGER, holdback INTEGER);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS increases (
    command TEXT PRIMARY KEY, amount INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS overruns (id TEXT PRIMARY KEY, funding_round INTEGER);
CREATE TABLE IF NOT EXISTS attempts (
    id TEXT PRIMARY KEY, role TEXT, hold INTEGER, closing INTEGER, details TEXT,
    created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS external_workers (id TEXT PRIMARY KEY REFERENCES attempts(id));
CREATE TABLE IF NOT EXISTS uncertain (
    id TEXT PRIMARY KEY REFERENCES attempts(id), created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS settlements (
    id TEXT PRIMARY KEY REFERENCES attempts(id), amount INTEGER, tokens INTEGER, usage TEXT,
    created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE VIEW IF NOT EXISTS charges AS
    SELECT a.*, s.tokens, s.amount, u.id IS NOT NULL AND s.id IS NULL AS pending,
           coalesce(s.amount, a.hold) AS cost
    FROM attempts a LEFT JOIN settlements s ON s.id=a.id LEFT JOIN uncertain u ON u.id=a.id;
"""


class Budget:
    """One DB per project, shared across runs, judges and revisions."""

    def __init__(self, root: Path, *, cap: int, holdback: int = 0, simulated: bool = False):
        if type(simulated) is not bool:
            raise ValueError("Expected an explicit budget mode")
        self.simulated = simulated
        _amount(cap, 1)
        if _amount(holdback) > cap:
            raise ValueError("Holdback exceeds budget")
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        self.path = root / "budget.sqlite3"
        if self.path.is_symlink():
            raise ValueError("Expected a local project budget")
        with self._connection() as db:
            db.executescript(_SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT OR IGNORE INTO settings VALUES ('project_id', ?)", (uuid.uuid4().hex,))
            self.project_id = db.execute("SELECT value FROM settings WHERE key='project_id'").fetchone()[0]
            db.execute("INSERT OR IGNORE INTO budget VALUES (1, ?, ?)", (cap, holdback))
            if db.execute("SELECT cap, holdback FROM budget WHERE id=1").fetchone() != (cap, holdback):
                raise ValueError("Use the original project budget and explicit increases")
            mode = "simulated" if simulated else "live"
            db.execute("INSERT OR IGNORE INTO settings VALUES ('mode', ?)", (mode,))
            if db.execute("SELECT value FROM settings WHERE key='mode'").fetchone() != (mode,):
                raise ValueError("Cannot switch a project between simulated and live budgets")

    @classmethod
    def open(cls, root: Path):
        """Attach to an existing project. Never create a fresh allowance for a misspelled path."""
        path = Path(root) / "budget.sqlite3"
        if not path.is_file() or path.is_symlink():
            raise ValueError("Expected an existing project budget")
        try:
            with closing(sqlite3.connect(path)) as db:
                row = db.execute("SELECT cap, holdback, value FROM budget JOIN settings ON key='mode' "
                                 "WHERE id=1").fetchone()
        except sqlite3.Error:
            raise ValueError("Cannot read the project budget") from None
        if not row or row[2] not in ("simulated", "live"):
            raise ValueError("Missing project budget")
        return cls(root, cap=row[0], holdback=row[1], simulated=row[2] == "simulated")

    @contextmanager
    def _connection(self, write=False):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def bind(self, key, value):
        """Pin a configuration digest without storing any credentials."""
        with self._connection(write=True) as db:
            db.execute("INSERT OR IGNORE INTO settings VALUES (?, ?)", (_identifier(key), _identifier(value)))
            if db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()[0] != value:
                raise ValueError("Project model routes or prices changed")

    @staticmethod
    def _summary(db):
        cap, spent, reserved, unknown, closing, holdback, requests, tokens = db.execute("""
            SELECT (SELECT cap FROM budget) + (SELECT coalesce(sum(amount),0) FROM increases),
                   coalesce(sum(amount),0),
                   coalesce(sum(hold) FILTER (WHERE amount IS NULL AND NOT pending),0),
                   coalesce(sum(hold) FILTER (WHERE pending),0),
                   coalesce(sum(cost) FILTER (WHERE closing),0),
                   (SELECT holdback FROM budget), count(*), coalesce(sum(tokens),0)
            FROM charges
        """).fetchone()
        protected = max(0, holdback - closing)
        return dict(cap=cap, spent=spent, reserved=reserved, unknown=unknown, holdback=protected,
                    available=max(0, cap - spent - reserved - unknown - protected),
                    requests=requests, tokens=tokens)

    def summary(self):
        with self._connection() as db:
            return self._summary(db)

    def breakdown(self):
        """Public per-role totals with no request IDs, endpoint or judge identities."""
        with self._connection() as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute("""
                SELECT role, count(*) AS requests, coalesce(sum(amount),0) AS spent,
                       coalesce(sum(hold) FILTER (WHERE amount IS NULL AND NOT pending),0) AS reserved,
                       coalesce(sum(hold) FILTER (WHERE pending),0) AS unknown,
                       coalesce(sum(tokens),0) AS tokens
                FROM charges GROUP BY role ORDER BY role
            """)]

    def receipts(self):
        """Public view of the latest 100 attempts, newest reservation first.

        Creation times are UTC. Unsettled attempts have no amount and zero recorded tokens.
        Keep model and provider details private, including the identities of blind judges.
        """
        with self._connection() as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute("""
                SELECT a.id, a.role, a.hold, s.amount, coalesce(s.tokens, 0) AS tokens,
                       CASE WHEN s.id IS NOT NULL THEN 'settled'
                            WHEN u.id IS NOT NULL THEN 'unknown'
                            ELSE 'reserved' END AS status, a.created
                FROM attempts a LEFT JOIN settlements s ON s.id=a.id LEFT JOIN uncertain u ON u.id=a.id
                ORDER BY a.rowid DESC LIMIT 100
            """)]

    def increase(self, amount: int, command_id: str):
        _amount(amount, 1)
        with self._connection(write=True) as db:
            row = db.execute("SELECT amount FROM increases WHERE command=?", (_identifier(command_id),)).fetchone()
            if row is not None:
                if row != (amount,):
                    raise ValueError("Conflicting increase command")
                return
            _amount(self._summary(db)["cap"] + amount)
            db.execute("INSERT INTO increases(command,amount) VALUES (?,?)", (command_id, amount))

    def reserve(self, attempt_id: str, role: str, amount: int, *, final=False, details=None,
                role_limit=None, shared=False):
        _amount(amount)
        _identifier(attempt_id)
        _identifier(role)
        if type(final) is not bool or type(shared) is not bool:
            raise ValueError("Expected boolean closing and sharing flags")
        with self._connection(write=True) as db:
            if db.execute("SELECT id FROM attempts WHERE id=?", (attempt_id,)).fetchone():
                raise ValueError("Duplicate attempt")
            summary = self._summary(db)
            if db.execute("SELECT 1 FROM charges WHERE pending LIMIT 1").fetchone():
                raise BudgetExceeded("Unresolved model charge. Reconcile before dispatch.", increasable=False)
            if db.execute("SELECT 1 FROM overruns WHERE funding_round=(SELECT count(*) FROM increases)").fetchone():
                raise BudgetExceeded("A charge exceeded its reservation. PI review required")
            remaining = summary["cap"] - summary["spent"] - summary["reserved"]
            if not final:
                remaining -= summary["holdback"]
            if role_limit is not None:
                used = db.execute("SELECT coalesce(sum(cost),0) FROM charges WHERE role=?", (role,)).fetchone()[0]
                if amount > _amount(role_limit) - used:
                    raise BudgetExceeded("Insufficient role budget", increasable=False)
            if amount > remaining:
                raise BudgetExceeded("Insufficient project budget")
            db.execute("INSERT INTO attempts(id,role,hold,closing,details) VALUES (?,?,?,?,?)",
                       (attempt_id, role, amount, final, json.dumps(details or {}, allow_nan=False)))
            if shared:
                db.execute("INSERT INTO external_workers VALUES (?)", (attempt_id,))

    def settle(self, attempt_id: str, amount: int | None, *, tokens: int = 0, usage=None):
        """A missing receipt never releases the hold. Only a known cost can supersede it."""
        _identifier(attempt_id)
        _amount(tokens)
        with self._connection(write=True) as db:
            attempt = db.execute("SELECT hold FROM attempts WHERE id=?", (attempt_id,)).fetchone()
            if not attempt:
                raise ValueError("Unknown attempt")
            row = db.execute("SELECT amount,tokens FROM settlements WHERE id=?", (attempt_id,)).fetchone()
            if amount is None:
                if not row:
                    db.execute("INSERT OR IGNORE INTO uncertain(id) VALUES (?)", (attempt_id,))
                return
            _amount(amount)
            if row:
                if row != (amount, tokens):
                    raise ValueError("Conflicting settlement")
                return
            db.execute("INSERT INTO settlements(id,amount,tokens,usage) VALUES (?,?,?,?)",
                       (attempt_id, amount, tokens, json.dumps(usage or {}, allow_nan=False)))
            if amount > attempt[0]:
                db.execute("INSERT INTO overruns SELECT ?,count(*) FROM increases", (attempt_id,))

    def recover(self, *, include_shared=False):
        """Only include external workers after confirming those processes have stopped as well."""
        with self._connection(write=True) as db:
            db.execute("INSERT OR IGNORE INTO uncertain(id) SELECT id FROM charges "
                       "WHERE amount IS NULL AND (id NOT IN (SELECT id FROM external_workers) OR ?)",
                       (include_shared,))

    def unresolved(self):
        with self._connection() as db:
            db.row_factory = sqlite3.Row
            return [dict(r) for r in db.execute(
                "SELECT id,role,hold,created,pending FROM charges WHERE amount IS NULL"
            )]
