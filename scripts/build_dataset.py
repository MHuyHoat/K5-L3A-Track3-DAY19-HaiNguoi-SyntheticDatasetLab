"""Turn rollouts into a dataset: keep what the verifier accepted, keep the
rejects with their reasons, and pair PASS/FAIL on the same task for DPO.

    python3 scripts/build_dataset.py

Outputs (all committed):
    dataset/sft.jsonl        one accepted (prompt, sql) per line, deduplicated
    dataset/dpo.jsonl        {prompt, chosen, rejected, task_id} pairs
    dataset/rejected.jsonl   rejected samples with a machine-readable reason
    dataset/stats.json       every number the README quotes, recomputed here
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROLLOUTS = ROOT / "runs" / "rollouts.jsonl"
OUT = ROOT / "dataset"

REASON_HELP = {
    "ok": "passed every check",
    "sql_error": "SQLite rejected the query (bad alias, missing column, syntax)",
    "wrong_result": "ran, but the result differs from the reference on the visible DB",
    "wrong_on_heldout": (
        "matched the visible DB but not a held-out DB: either hardcoded, or the "
        "logic only holds for the data the model could see"
    ),
    "shape_mismatch": "wrong number of columns, or column aliases not as asked",
    "not_select": "not a single read-only SELECT (write/DDL/stacked/extension)",
    "no_sql": "reply contained no SQL code block",
    "nondeterministic": "two runs of the same query disagreed",
    "timeout": "exceeded the per-query time budget",
    "model_error": "the model call itself failed",
}


def normalise_sql(sql: str) -> str:
    """A cheap dedup key: case, whitespace and trailing semicolons folded."""
    return re.sub(r"\s+", " ", sql.strip().rstrip(";")).lower()


def main() -> int:
    records = [json.loads(line) for line in ROLLOUTS.read_text().splitlines() if line]
    OUT.mkdir(exist_ok=True)

    sft, rejected = [], []
    by_task: dict[str, dict] = defaultdict(lambda: {"pass": [], "fail": []})

    for r in records:
        verdict = r["verdict"]
        sql = verdict.get("sql", "") or ""
        if verdict["passed"]:
            sft.append({
                "task_id": r["task_id"],
                "model": r["model"],
                "sample": r["sample"],
                "prompt": r["prompt"],
                "sql": sql,
                "dedup_key": normalise_sql(sql),
            })
            by_task[r["task_id"]]["pass"].append(sql)
        else:
            rejected.append({
                "task_id": r["task_id"],
                "model": r["model"],
                "sample": r["sample"],
                "reason": verdict["reason"],
                "reason_help": REASON_HELP.get(verdict["reason"], ""),
                "detail": verdict.get("detail", ""),
                "sql": sql,
            })
            by_task[r["task_id"]]["fail"].append(sql)

    # Deduplicate accepted samples: the same query found twice is one example.
    seen, unique_sft = set(), []
    for row in sft:
        key = (row["task_id"], row["dedup_key"])
        if key in seen:
            continue
        seen.add(key)
        unique_sft.append(row)

    # DPO: for one task, each distinct accepted query against each distinct
    # rejected query. Pairs stay on the same task, so the only difference the
    # model is taught is the SQL itself.
    dpo = []
    for task_id, buckets in by_task.items():
        chosen = sorted({normalise_sql(s): s for s in buckets["pass"]}.items())
        rejected_q = sorted({normalise_sql(s): s for s in buckets["fail"]}.items())
        for chosen_key, chosen_sql in chosen:
            for rejected_key, rejected_sql in rejected_q:
                if chosen_key == rejected_key:
                    continue
                dpo.append({
                    "task_id": task_id,
                    "prompt": next(r["prompt"] for r in records
                                   if r["task_id"] == task_id),
                    "chosen": chosen_sql,
                    "rejected": rejected_sql,
                })

    # Stats, recomputed from the rollouts (never typed by hand).
    per_task = {}
    for task_id, buckets in sorted(by_task.items()):
        p, n = len(buckets["pass"]), len(buckets["pass"]) + len(buckets["fail"])
        per_task[task_id] = {"passed": p, "total": n, "pass_rate": round(p / n, 4)}

    stats = {
        "model": records[0]["model"] if records else "",
        "rollouts": len(records),
        "samples_per_task": len({r["task_id"] for r in records}) and (
            len(records) // len(by_task) if by_task else 0),
        "tasks": len(by_task),
        "temperature": records[0]["temperature"] if records else None,
        "passed": sum(r["verdict"]["passed"] for r in records),
        "pass_rate": round(
            sum(r["verdict"]["passed"] for r in records) / len(records), 4),
        "reasons": dict(Counter(r["verdict"]["reason"] for r in records)),
        "per_task": per_task,
        "tasks_mixed": sum(1 for v in per_task.values() if 0 < v["passed"] < v["total"]),
        "tasks_always_pass": sum(
            1 for v in per_task.values() if v["passed"] == v["total"]),
        "tasks_always_fail": sum(1 for v in per_task.values() if v["passed"] == 0),
        "dataset": {
            "sft_raw": len(sft),
            "sft_unique": len(unique_sft),
            "dpo_pairs": len(dpo),
            "rejected": len(rejected),
        },
    }

    (OUT / "sft.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in unique_sft) + "\n")
    (OUT / "dpo.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in dpo) + "\n")
    (OUT / "rejected.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rejected) + "\n")
    (OUT / "stats.json").write_text(json.dumps(stats, indent=2, ensure_ascii=False) + "\n")

    print(json.dumps({k: v for k, v in stats.items() if k != "per_task"}, indent=2))
    print(f"\nwrote sft={len(unique_sft)} dpo={len(dpo)} rejected={len(rejected)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
