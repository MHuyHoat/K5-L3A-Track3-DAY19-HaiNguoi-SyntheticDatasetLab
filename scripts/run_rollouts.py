"""Run the model inside the environment and record every trajectory.

Each rollout is the model's *only* action: one SQL reply, graded by the
verifier. Responses are cached on disk keyed by (model, prompt hash, sample
index) so re-running rebuilds the dataset without re-calling the model, and so
the numbers in the README are reproducible by anyone.

    python3 scripts/run_rollouts.py --model qwen2.5-coder:1.5b --k 4
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sql_lab.env import Environment  # noqa: E402
from sql_lab.tasks import TASKS  # noqa: E402

OLLAMA = "http://localhost:11434/api/generate"
CACHE = Path("runs/cache")
# Bump when the generation options change, so old cache entries are not reused.
PROMPT_VERSION = "v2"
OUT = Path("runs/rollouts.jsonl")


def ask_ollama(model: str, prompt: str, sample_index: int,
               temperature: float = 0.8) -> tuple[str, str]:
    """Return (reply, error). Temperature > 0 is what makes samples differ."""
    key = hashlib.sha256(
        f"{PROMPT_VERSION}\0{model}\0{prompt}\0{sample_index}\0{temperature}".encode()
    ).hexdigest()[:24]
    cache_file = CACHE / f"{key}.json"
    if cache_file.exists():
        return json.loads(cache_file.read_text())["reply"], ""
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": temperature,
            "top_p": 0.95,
            "num_predict": 400,
            "seed": sample_index,
        },
    }
    req = urllib.request.Request(
        OLLAMA, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            body = json.loads(resp.read())
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return "", f"{type(exc).__name__}: {exc}"
    reply = body.get("response", "")
    CACHE.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps({"reply": reply, "model": model}))
    return reply, ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen2.5-coder:1.5b")
    ap.add_argument("--k", type=int, default=4, help="samples per task")
    ap.add_argument("--temperature", type=float, default=0.8)
    ap.add_argument("--only", default="", help="comma-separated task ids")
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()

    env = Environment("db")
    env.build(force=True)
    tasks = [t for t in TASKS
             if not args.only or t.task_id in args.only.split(",")]

    started = time.time()
    records = []
    for task in tasks:
        prompt = env.reset(task.task_id)
        passed = 0
        for i in range(args.k):
            reply, error = ask_ollama(args.model, prompt, i, args.temperature)
            record = {
                "model": args.model,
                "task_id": task.task_id,
                "sample": i,
                "temperature": args.temperature,
                "prompt": prompt,
                "reply": reply,
                "error": error,
            }
            if error:
                record["verdict"] = {"passed": False, "reason": "model_error",
                                     "detail": error, "checks": {}, "sql": ""}
            else:
                env.reset(task.task_id)
                record["verdict"] = env.step(reply)
            passed += bool(record["verdict"]["passed"])
            records.append(record)
            status = "PASS" if record["verdict"]["passed"] else record["verdict"]["reason"]
            print(f"{task.task_id:32s} s{i} {status}", flush=True)
        print(f"  -> {passed}/{args.k} pass\n", flush=True)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n")
    print(f"wrote {len(records)} rollouts to {out} in {time.time() - started:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
