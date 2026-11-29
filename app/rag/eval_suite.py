"""评测套件：一次跑多组评测，产出统一汇总；可选门禁。

默认只跑低成本项（路由 + 检索重放）；--with-llm 才跑生成/Agent/计划。
每项独立捕获异常，单项失败不阻断其余项，但汇总 ok=False。
"""
import json
import time
from pathlib import Path

from app.config import settings
from app.rag import eval_gate
from app.rag.agent_eval import run_agent_eval
from app.rag.eval import run_eval
from app.rag.experiments import EXPERIMENTS, run_experiment
from app.rag.gen_eval import run_gen_eval
from app.rag.plan_eval import run_plan_eval
from app.rag.router_eval import run_router_eval
from app.rag.trace import rotate_jsonl_if_needed

EVAL_DIR = Path(settings.persist_dir).parent / "eval"
REPORTS_PATH = EVAL_DIR / "suite_reports.jsonl"


def _snapshot(name: str, report: dict, ms: float) -> dict:
    return {
        "name": name,
        "ok": True,
        "metrics": report.get("metrics"),
        "dataset": report.get("dataset"),
        "prompt_version": report.get("prompt_version"),
        "ms": round(ms, 1),
    }


def run_suite(
    *,
    with_llm: bool = False,
    experiments: tuple[str, ...] = (),
    gate: bool = False,
    note: str | None = None,
) -> dict:
    for name in experiments:
        if name not in EXPERIMENTS:
            raise ValueError(f"未知实验：{name}（可选：{', '.join(EXPERIMENTS)}）")

    tasks: list[tuple[str, object]] = [
        ("router", lambda: run_router_eval(note=f"suite:{note or '-'}")),
        ("retrieval", lambda: run_eval(note=f"suite:{note or '-'}")),
    ]
    if with_llm:
        tasks += [
            ("generation", lambda: run_gen_eval(note=f"suite:{note or '-'}")),
            ("agent", lambda: run_agent_eval(note=f"suite:{note or '-'}")),
            ("plan", lambda: run_plan_eval(note=f"suite:{note or '-'}")),
        ]
    for name in experiments:
        tasks.append((f"experiment:{name}", lambda n=name: run_experiment(n, note=f"suite:{note or '-'}")))

    items = []
    for name, fn in tasks:
        start = time.perf_counter()
        try:
            report = fn()
            items.append(_snapshot(name, report, (time.perf_counter() - start) * 1000))
        except Exception as e:
            items.append({
                "name": name,
                "ok": False,
                "error": f"{type(e).__name__}: {e}",
                "ms": round((time.perf_counter() - start) * 1000, 1),
            })

    gate_failures = []
    if gate:
        metrics = {item["name"]: item.get("metrics") or {} for item in items}
        if metrics.get("retrieval") and metrics.get("generation"):
            gate_failures = eval_gate.check(metrics["retrieval"], metrics["generation"])
        else:
            gate_failures = [{
                "layer": "gate",
                "metric": "inputs",
                "actual": None,
                "threshold": "需要 retrieval + generation（--with-llm --gate）",
            }]

    report = {
        "ts": time.time(),
        "note": note,
        "with_llm": with_llm,
        "experiments": list(experiments),
        "items": items,
        "gate_failures": gate_failures,
        "ok": all(item["ok"] for item in items) and not gate_failures,
    }
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    with REPORTS_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(report, ensure_ascii=False) + "\n")
    rotate_jsonl_if_needed(REPORTS_PATH)
    return report


def read_suite_reports() -> list[dict]:
    if not REPORTS_PATH.exists():
        return []
    return [
        json.loads(line)
        for line in REPORTS_PATH.read_text(encoding="utf-8").splitlines()
    ]
