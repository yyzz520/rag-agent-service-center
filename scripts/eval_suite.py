"""评测套件入口：make eval-suite [ARGS="--with-llm --gate --experiment rerank"]。"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.rag.eval_suite import run_suite  # noqa: E402
from app.rag.experiments import EXPERIMENTS  # noqa: E402

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--with-llm", action="store_true", help="包含生成/Agent/计划（有 token 花费）")
    parser.add_argument("--experiment", action="append", default=[], choices=sorted(EXPERIMENTS))
    parser.add_argument("--gate", action="store_true", help="跑 retrieval+generation 门禁")
    parser.add_argument("--note", default=None)
    args = parser.parse_args()
    report = run_suite(
        with_llm=args.with_llm,
        experiments=tuple(args.experiment),
        gate=args.gate,
        note=args.note,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report["ok"] else 1)
