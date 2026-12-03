"""python3 -m sql_lab -- a 30-second tour of the environment."""

from __future__ import annotations

from .env import Environment
from .tasks import TASKS


def main() -> int:
    env = Environment("db")
    env.build()
    print(f"{len(TASKS)} tasks, {len(env._paths)} databases\n")

    task = TASKS[0]
    prompt = env.reset(task.task_id)
    print(prompt)
    print("--- model replies with a wrong-but-plausible query:")
    verdict = env.step("```sql\nSELECT COUNT(*) AS n FROM customers WHERE id < 10\n```")
    print(f"    -> FAIL [{verdict['reason']}] {verdict['detail']}\n")

    env.reset(task.task_id)
    verdict = env.step(f"```sql\n{task.reference}\n```")
    print("--- model replies with the reference query:")
    print(f"    -> PASS [{verdict['reason']}] {verdict['detail']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
