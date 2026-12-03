"""Environment + verifier.

The model is handed a prompt, and its single action is `submit(sql)`. The
verifier decides PASS/FAIL in code, in four layers:

1. **Extraction** — pull exactly one SQL statement out of the reply.
2. **Static guard** — must be a single read-only SELECT. A SQLite authorizer plus
   a function/opcode denylist makes the read-only promise enforceable instead of
   trusting the string.
3. **Execution** — run the model's query on `visible` (the DB the model was told
   about) and on two held-out databases it has never seen.
4. **Comparison** — the reference query is executed on the same three databases
   and the results must match on *all three*, so memorised answers die. Results
   must also be stable across two runs (no clock/random functions), and column
   names/shape must match the question.

Every rejection carries a machine-readable reason code, which is what the
dataset pipeline stores for rejected samples.
"""

from __future__ import annotations

import re
import sqlite3
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from . import fixtures
from .tasks import TASKS, TASK_BY_ID, Task

DB_NAMES = ("visible", "heldout_a", "heldout_b")

# Seeds are fixed so that the fixtures, and therefore every number in the
# README and the committed dataset, are reproducible from the repo alone.
DB_SEEDS = {"visible": 3, "heldout_a": 11, "heldout_b": 23}

MAX_SQL_CHARS = 4000
MAX_ROWS = 2000
MAX_SECONDS = 2.0

_BANNED_FUNCTIONS = {
    "load_extension",
    "readfile",
    "writefile",
    "edit",
    "random",
    "randomblob",
    "changes",
    "last_insert_rowid",
    "total_changes",
}

# Write/DDL keywords are rejected unless the word is just an identifier or a
# column alias the question asked for (t16 needs `AS order_id`, t10 `AS total`).
# The SQLite authorizer is the real defence; this list exists to fail fast with
# a readable reason.
_FORBIDDEN_WORDS = re.compile(
    r"\b(insert|update|delete|drop|alter|create|replace|attach|detach|pragma|"
    r"vacuum|reindex|analyze|begin|commit|rollback|savepoint|release|trigger)\b",
    re.IGNORECASE,
)
_ALIAS_CONTEXT = re.compile(r"\bas\s*[\"`\[]?$", re.IGNORECASE)

_FENCE = re.compile(r"```(?:sql|sqlite)?\s*\n(.*?)```", re.IGNORECASE | re.DOTALL)


@dataclass
class Verdict:
    passed: bool
    reason: str
    detail: str = ""
    checks: dict[str, bool] = field(default_factory=dict)
    sql: str = ""
    elapsed_ms: int = 0

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "reason": self.reason,
            "detail": self.detail,
            "checks": self.checks,
            "sql": self.sql,
            "elapsed_ms": self.elapsed_ms,
        }


class VerifierError(Exception):
    pass


def _strip_string_literals(sql: str) -> str:
    """Replace '..' literals with '' so keywords inside data are not flagged."""
    return re.sub(r"'(?:[^']|'')*'", "''", sql)


def _is_identifier(sql: str, match: re.Match) -> bool:
    """True when the keyword is used as a name, e.g. `o.create_time` or a bare
    column called `release`. A keyword followed by `(` or in statement position
    is a real statement keyword."""
    end = match.end()
    if end < len(sql) and sql[end] == "(":
        return False
    return bool(re.match(r"\s*(\.|,|=|\s|\)|;|$)", sql[end:]))


def extract_sql(reply: str) -> tuple[str | None, str]:
    """Return (sql, reason). Reason is empty when a statement was found."""
    if not isinstance(reply, str) or not reply.strip():
        return None, "no_sql: empty reply"
    blocks = _FENCE.findall(reply)
    candidate = None
    if blocks:
        for block in blocks:
            text = block.strip()
            if text:
                candidate = text
                break
    else:
        # Fallback for models that ignore the fence instruction.
        match = re.search(r"(?is)\b(select|with)\b.*", reply)
        if match:
            candidate = match.group(0).strip()
    if not candidate:
        return None, "no_sql: no SQL statement found in reply"
    candidate = candidate.strip().rstrip(";").strip()
    if not candidate:
        return None, "no_sql: empty SQL block"
    if len(candidate) > MAX_SQL_CHARS:
        return None, f"not_select: query longer than {MAX_SQL_CHARS} chars"
    return candidate, ""


def _authorizer(action, arg1, arg2, dbname, source):  # noqa: ANN001
    if action in (
        sqlite3.SQLITE_SELECT,
        sqlite3.SQLITE_READ,
        sqlite3.SQLITE_FUNCTION,
        sqlite3.SQLITE_RECURSIVE,
    ):
        if action == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() in _BANNED_FUNCTIONS:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    # Everything else (writes, DDL, PRAGMA, ATTACH, transactions) is refused.
    return sqlite3.SQLITE_DENY


class Environment:
    """A tiny stateful environment: reset(seed) -> task, submit(sql) -> verdict."""

    def __init__(self, db_dir: Path | str = "db"):
        self.db_dir = Path(db_dir)
        self._paths: dict[str, Path] = {}
        self.task: Task | None = None
        self.seed: int = -1
        self.trajectory: list[dict] = []

    # --- lifecycle -----------------------------------------------------
    def build(self, force: bool = False) -> dict[str, Path]:
        for name in DB_NAMES:
            path = self.db_dir / f"{name}.db"
            if force or not path.exists():
                fixtures.write_database(path, DB_SEEDS[name])
            self._paths[name] = path
        return dict(self._paths)

    def reset(self, seed: int | str) -> str:
        """Load a task; returns the prompt the model receives."""
        self.build()
        task = TASK_BY_ID[seed] if isinstance(seed, str) else TASKS[seed]
        self.task = task
        self.seed = TASKS.index(task)
        self.trajectory = [{"role": "task", "task_id": task.task_id, "prompt": task.prompt}]
        return task.statement(fixtures.SCHEMA_DOC, self._sample_text())

    def _sample_text(self) -> str:
        rows = fixtures.sample_rows(DB_SEEDS["visible"], per_table=2)
        lines = []
        for table, table_rows in rows.items():
            lines.append(f"{table} ({len(table_rows)} of ? rows):")
            for row in table_rows:
                lines.append("  " + str(row))
        return "\n".join(lines)

    # --- action --------------------------------------------------------
    def step(self, reply: str) -> dict:
        if self.task is None:
            raise VerifierError("call reset() before step()")
        verdict = self.verify(reply)
        self.trajectory.append({"role": "model", "reply": reply})
        self.trajectory.append({"role": "verifier", **verdict.to_dict()})
        return verdict.to_dict()

    # --- verification --------------------------------------------------
    def verify(self, reply: str) -> Verdict:
        started = time.perf_counter()
        sql, reason = extract_sql(reply)
        if sql is None:
            return Verdict(False, reason.split(":")[0], reason, {"extract": False},
                           elapsed_ms=_ms(started))

        checks: dict[str, bool] = {"extract": True, "static_guard": False,
                                   "executes": False, "deterministic": False,
                                   "shape": False, "matches_visible": False,
                                   "matches_heldout": False}

        guard_problem = self._static_guard(sql)
        if guard_problem:
            return Verdict(False, "not_select", guard_problem, checks, sql,
                           _ms(started))
        checks["static_guard"] = True

        expected = {}
        try:
            for name in DB_NAMES:
                conn = self._connect(name)
                try:
                    expected[name] = self._run(conn, self.task.reference)
                finally:
                    conn.close()
        except sqlite3.Error as exc:  # a broken reference is our bug, not the model's
            raise VerifierError(f"reference query failed: {exc}") from exc

        actual = {}
        for name in DB_NAMES:
            conn = self._connect(name)
            try:
                actual[name] = self._run(conn, sql)
            except sqlite3.DatabaseError as exc:
                msg = str(exc)
                reason = "timeout" if "interrupted" in msg else (
                    "not_select" if "not authorized" in msg else "sql_error")
                return Verdict(False, reason, f"{name}: {msg}", checks, sql,
                               _ms(started))
            except VerifierError as exc:
                return Verdict(False, str(exc).split(":")[0], str(exc), checks, sql,
                               _ms(started))
            finally:
                conn.close()
        checks["executes"] = True

        # Same query twice on the visible DB: clock/random answers flip here.
        conn = self._connect("visible")
        try:
            again = self._run(conn, sql)
        finally:
            conn.close()
        if again != actual["visible"]:
            return Verdict(False, "nondeterministic",
                           "two runs of the same query returned different rows",
                           checks, sql, _ms(started))
        checks["deterministic"] = True

        act_cols = [c[0] for c in self._describe("visible", sql)]
        wanted = self.task.output_columns
        if wanted is not None:
            got = [c.strip().lower() for c in act_cols]
            if got != list(wanted):
                return Verdict(False, "shape_mismatch",
                               f"expected columns {list(wanted)}, got {act_cols}",
                               checks, sql, _ms(started))
        elif len(act_cols) != 1:
            return Verdict(False, "shape_mismatch",
                           f"expected a single value, got {len(act_cols)} columns "
                           f"{act_cols}", checks, sql, _ms(started))
        checks["shape"] = True

        for name in DB_NAMES:
            ok = _same_rows(expected[name], actual[name], self.task.ordered)
            if name == "visible":
                checks["matches_visible"] = ok
            if not ok:
                label = "heldout" if name.startswith("heldout") else "visible"
                return Verdict(
                    False,
                    "wrong_result" if label == "visible" else "wrong_on_heldout",
                    f"{name}: expected {_preview(expected[name])}, "
                    f"got {_preview(actual[name])}",
                    checks, sql, _ms(started),
                )
        checks["matches_heldout"] = True
        return Verdict(True, "ok", "matches reference on all 3 databases", checks, sql,
                       _ms(started))

    # --- helpers -------------------------------------------------------
    def _connect(self, name: str) -> sqlite3.Connection:
        path = self._paths.get(name) or (self.db_dir / f"{name}.db")
        uri = f"file:{path.resolve().as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        conn.set_authorizer(_authorizer)
        return conn

    def _static_guard(self, sql: str) -> str:
        body = sql.strip()
        if ";" in body:
            return "only one statement is allowed (found ';')"
        if not re.match(r"(?is)^\(*\s*(select|with)\b", body):
            return "statement must start with SELECT or WITH"
        scrubbed = _strip_string_literals(body)
        for match in _FORBIDDEN_WORDS.finditer(scrubbed):
            before = scrubbed[: match.start()]
            if _ALIAS_CONTEXT.search(before) or _is_identifier(scrubbed, match):
                continue
            return f"statement contains the keyword '{match.group(1).lower()}'"
        return ""

    def _run(self, conn: sqlite3.Connection, sql: str) -> list[tuple]:
        deadline = time.perf_counter() + MAX_SECONDS

        def _progress() -> int:
            return 1 if time.perf_counter() > deadline else 0

        conn.set_progress_handler(_progress, 1000)
        try:
            # A wrapping LIMIT stops a runaway cartesian join from ever
            # materialising a huge result.
            cur = conn.execute(f"SELECT * FROM ({sql}) LIMIT {MAX_ROWS + 1}")
            rows = cur.fetchall()
        finally:
            conn.set_progress_handler(None, 0)
        if len(rows) > MAX_ROWS:
            raise VerifierError(f"too_many_rows: more than {MAX_ROWS} rows returned")
        return [tuple(r) for r in rows]

    def _describe(self, name: str, sql: str) -> list[tuple]:
        conn = self._connect(name)
        try:
            cur = conn.execute(f"SELECT * FROM ({sql}) LIMIT 0")
            return list(cur.description)
        finally:
            conn.close()


# --- comparison ------------------------------------------------------------
# Money answers are asked for "rounded to 2 decimals". Rounding twice (SQL
# ROUND on a value that is exactly x.xx5, then our own comparison) can differ by
# one cent, so numeric cells compare with a one-cent tolerance. That still
# rejects 349.0 vs 349.5, and it stops a correct query from failing on float
# noise.
MONEY_TOLERANCE = 0.01 + 1e-9


def _norm(value):  # noqa: ANN001
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if isinstance(value, str):
        return value.strip()
    return value


def _same_cell(a, b) -> bool:  # noqa: ANN001
    a, b = _norm(a), _norm(b)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= MONEY_TOLERANCE
    if isinstance(a, str) and isinstance(b, str):
        return a == b
    return False


def _same_row(a: tuple, b: tuple) -> bool:
    return len(a) == len(b) and all(_same_cell(x, y) for x, y in zip(a, b))


def _same_rows(expected: list[tuple], actual: list[tuple], ordered: bool) -> bool:
    if len(expected) != len(actual):
        return False
    if ordered:
        return all(_same_row(e, a) for e, a in zip(expected, actual))
    # Order-insensitive: greedy maximum matching, since tolerance means we
    # cannot simply sort-and-compare. Result sets here are <= ~50 rows.
    remaining = list(actual)
    for row in expected:
        for i, candidate in enumerate(remaining):
            if _same_row(row, candidate):
                remaining.pop(i)
                break
        else:
            return False
    return True


def _preview(rows: list[tuple], limit: int = 3) -> str:
    head = rows[:limit]
    text = ", ".join(str(r) for r in head)
    if len(rows) > limit:
        text += f", ... ({len(rows)} rows)"
    return "[" + text + "]"


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
