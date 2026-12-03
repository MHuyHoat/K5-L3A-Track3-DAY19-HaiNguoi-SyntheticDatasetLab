"""Recompute every number the README quotes, from the committed rollouts.

Also checks the lab's own claim about difficulty: a task with pass rate p and k
samples is "useful" with probability 1 - p^k - (1-p)^k (it shows both PASS and
FAIL). Comparing that prediction with what actually happened is a check on the
honesty of the measured p, not a decoration.

    python3 scripts/report.py            # writes runs/report.md + assets/report/*.svg
    python3 scripts/report.py --print    # just print the numbers
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROLLOUTS = ROOT / "runs" / "rollouts.jsonl"


def load() -> list[dict]:
    return [json.loads(line) for line in ROLLOUTS.read_text().splitlines() if line]


def mixed_probability(p: float, k: int) -> float:
    return 1.0 - p ** k - (1.0 - p) ** k


def bar_svg(per_task: dict[str, list[bool]], out: Path) -> None:
    """A small dependency-free bar chart of per-task pass rate."""
    width, row_h, pad = 760, 22, 8
    rows = [(t, (sum(v), len(v))) for t, v in sorted(per_task.items())]
    height = len(rows) * row_h + 46
    label_w, bar_w = 240, width - 240 - 90
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="ui-monospace,monospace" '
        f'font-size="12">',
        f'<rect width="{width}" height="{height}" fill="#fbfaf7"/>',
        f'<text x="16" y="22" font-size="14" font-weight="700" fill="#1c1a17">'
        f'Per-task pass rate (k samples each)</text>',
    ]
    for i, (task, (p, n)) in enumerate(rows):
        y = 40 + i * row_h
        frac = p / n if n else 0
        colour = "#3f8f5f" if frac >= 0.5 else ("#c9852f" if frac > 0 else "#b8493f")
        parts.append(
            f'<text x="16" y="{y + 12}" fill="#4a453d">{task}</text>'
            f'<rect x="{label_w}" y="{y + 3}" width="{bar_w}" height="12" '
            f'rx="3" fill="#e8e4dc"/>'
            f'<rect x="{label_w}" y="{y + 3}" width="{bar_w * frac:.1f}" height="12" '
            f'rx="3" fill="{colour}"/>'
            f'<text x="{label_w + bar_w + 10}" y="{y + 13}" fill="#4a453d">'
            f'{p}/{n}</text>'
        )
    parts.append("</svg>")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(parts))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--print", action="store_true")
    args = ap.parse_args()

    records = load()
    by_task: dict[str, list[bool]] = defaultdict(list)
    for r in records:
        by_task[r["task_id"]].append(bool(r["verdict"]["passed"]))

    k = len(next(iter(by_task.values())))
    total = sum(len(v) for v in by_task.values())
    passed = sum(sum(v) for v in by_task.values())

    lines = [
        "# Rollout report",
        "",
        f"Model `{records[0]['model']}`, temperature {records[0]['temperature']}, "
        f"k={k} samples/task, {len(by_task)} tasks, {total} rollouts.",
        "",
        f"**Overall pass rate: {passed}/{total} = {passed / total:.1%}**",
        "",
        "| task | pass | rate | both PASS & FAIL? | predicted by 1-p^k-(1-p)^k |",
        "|---|---|---|---|---|",
    ]
    rows = []
    mixed_observed = 0
    predicted_total = 0.0
    for task, v in sorted(by_task.items()):
        p, n = sum(v), len(v)
        rate = p / n
        mixed = 0 < p < n
        mixed_observed += mixed
        predicted = mixed_probability(rate, n)
        predicted_total += predicted
        mark = "yes" if mixed else ("no (all pass)" if p == n else "no (all fail)")
        lines.append(f"| `{task}` | {p}/{n} | {rate:.0%} | {mark} | {predicted:.2f} |")


    lines += [
        "",
        f"- Tasks showing **both** PASS and FAIL: **{mixed_observed}/{len(by_task)}**",
        f"- Expected from the measured per-task rates: **{predicted_total:.2f}**",
        f"- Tasks all-pass: {sum(1 for v in by_task.values() if all(v))}, "
        f"all-fail: {sum(1 for v in by_task.values() if not any(v))}",
        "",
        "## Rejection reasons",
        "",
        "| reason | count |",
        "|---|---|",
    ]
    for reason, count in Counter(r["verdict"]["reason"] for r in records).most_common():
        lines.append(f"| `{reason}` | {count} |")

    report = "\n".join(lines) + "\n"
    if args.print:
        print(report)
    else:
        (ROOT / "runs" / "report.md").write_text(report)
        bar_svg(by_task, ROOT / "assets" / "report" / "pass-rate.svg")
        print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
