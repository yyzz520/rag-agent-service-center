"""生成侧评测：负样本拒答率 + 正样本答案正确性/引用率。

与 eval.py 的分工：
- eval.py 只重放检索，不调生成模型，测 recall@k / MRR；
- 这里真跑 RAG 生成链路，测"答得对不对、该拒答时拒没拒、该引用时引没引"。

正样本用 LLM-as-judge 对照参考答案判定；负样本用拒答话术 + 是否带引用做确定性判定。
评测会整体绕过检索缓存，保证打的是真实链路。
"""
import json
import re
import time
from pathlib import Path

from app.ai.providers import primary_llm
from app.config import settings
from app.rag import cache, manifest, prompts
from app.rag.chain import run_rag
from app.rag.json_utils import extract_json
from app.rag.prompts import get_prompt
from app.rag.refusal import REFUSAL_MARKERS
from app.rag.stats import bootstrap_ci, stability
from app.rag.trace import rotate_jsonl_if_needed

EVAL_DIR = Path(settings.persist_dir).parent / "eval"
GOLDEN_PATH = EVAL_DIR / "golden_generation.json"
REPORTS_PATH = EVAL_DIR / "gen_reports.jsonl"

_JUDGE_PROMPT = get_prompt("judge").text


def load_golden() -> list[dict]:
    if not GOLDEN_PATH.exists():
        return []
    return json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))


def _text(msg) -> str:
    content = getattr(msg, "content", "")
    return content if isinstance(content, str) else str(content)


def _judge(question: str, expected: str, answer: str) -> dict:
    try:
        msg = primary_llm(0.0).invoke(
            _JUDGE_PROMPT.format(question=question, expected=expected, answer=answer)
        )
        text = _text(msg)
        data = extract_json(text)
        if not isinstance(data, dict):
            return {"correct": None, "reason": f"judge 未返回 JSON: {text[:120]}", "error": True}
        return {
            "correct": bool(data.get("correct")),
            "reason": str(data.get("reason", ""))[:300],
            "error": False,
        }
    except Exception as exc:
        return {"correct": None, "reason": f"judge 失败: {exc}", "error": True}


def _run_item(item: dict) -> dict:
    question = item["question"]
    category = item.get("category", "positive")
    try:
        # 跳过检索缓存，确保测的是当前检索 + 生成链路
        with cache.bypass():
            out = run_rag(question)
        answer = out.get("answer", "")
        sources = out.get("sources", [])
    except Exception as exc:
        return {
            "question": question,
            "category": category,
            "answer": "",
            "sources": 0,
            "cited": False,
            "cited_ids": [],
            "citation_correct": False,
            "correct": False,
            "reason": f"生成失败: {exc}",
            "judge_error": False,
        }

    cited_ids = sorted({int(n) for n in re.findall(r"\[(\d+)\]", answer)})
    cited_sources = [s for s in sources if s.get("id") in cited_ids]
    cited = bool(cited_ids) and bool(sources)
    expect_source = item.get("expect_source") or ""
    citation_correct = (
        bool(cited_sources)
        and bool(expect_source)
        and any(expect_source in (s.get("source") or "") for s in cited_sources)
    )
    if category == "negative":
        refused = any(marker in answer for marker in REFUSAL_MARKERS)
        correct = refused and not cited
        reason = "refused" if correct else ("refused_but_cited" if refused else "not_refused")
        return {
            "question": question,
            "category": category,
            "answer": answer[:2000],
            "sources": len(sources),
            "cited": cited,
            "cited_ids": cited_ids,
            "citation_correct": False,
            "correct": correct,
            "reason": reason,
            "judge_error": False,
        }

    judged = _judge(question, item.get("expected_answer", ""), answer)
    return {
        "question": question,
        "category": category,
        "answer": answer[:2000],
        "sources": len(sources),
        "cited": cited,
        "cited_ids": cited_ids,
        "citation_correct": citation_correct,
        "correct": bool(judged.get("correct")),
        "reason": judged.get("reason", ""),
        "judge_error": bool(judged.get("error")),
    }


def _metrics(results: list[dict]) -> dict:
    positive = [r for r in results if r.get("category") == "positive"]
    negative = [r for r in results if r.get("category") == "negative"]
    clean_refused = sum(1 for r in negative if r.get("reason") == "refused")
    any_refused = sum(1 for r in negative if r.get("reason") in ("refused", "refused_but_cited"))
    return {
        "total": len(results),
        "positive_total": len(positive),
        "positive_correct": sum(1 for r in positive if r["correct"]),
        "correct_rate": round(sum(1 for r in positive if r["correct"]) / len(positive), 3) if positive else 0.0,
        "citation_rate": round(sum(1 for r in positive if r["cited"]) / len(positive), 3) if positive else 0.0,
        "citation_correct_rate": round(
            sum(1 for r in positive if r.get("citation_correct")) / len(positive), 3
        ) if positive else 0.0,
        "citation_wrong_rate": round(
            sum(1 for r in positive if r.get("cited") and not r.get("citation_correct")) / len(positive), 3
        ) if positive else 0.0,
        "citation_missing_rate": round(
            sum(1 for r in positive if not r.get("cited")) / len(positive), 3
        ) if positive else 0.0,
        "negative_total": len(negative),
        "negative_refused": clean_refused,
        "refusal_rate": round(clean_refused / len(negative), 3) if negative else 0.0,
        "negative_refused_any": any_refused,
        "refusal_any_rate": round(any_refused / len(negative), 3) if negative else 0.0,
        "negative_cited_rate": round(sum(1 for r in negative if r["cited"]) / len(negative), 3) if negative else 0.0,
        "judge_errors": sum(1 for r in positive if r.get("judge_error")),
        "ci95": {
            "correct_rate": bootstrap_ci([1.0 if r["correct"] else 0.0 for r in positive]),
            "citation_rate": bootstrap_ci([1.0 if r["cited"] else 0.0 for r in positive]),
            "refusal_rate": bootstrap_ci(
                [1.0 if r.get("reason") == "refused" else 0.0 for r in negative]
            ),
        },
    }


def run_gen_eval(note: str | None = None, repeat: int = 1) -> dict:
    """repeat>1：同一组题真跑 N 轮，给 min/max/std 的稳定性指标（成本 ×N，按需开）。"""
    golden = load_golden()
    if not golden:
        raise ValueError(f"没有生成评测集：请先建 {GOLDEN_PATH}")
    repeat = max(1, repeat)
    runs = [[_run_item(item) for item in golden] for _ in range(repeat)]
    results = [item for run in runs for item in run]
    report = {
        "ts": time.time(),
        "note": note,
        "repeat": repeat,
        "prompt_version": prompts.versions(("citation", "judge")),
        "dataset": manifest.dataset_manifest(GOLDEN_PATH),
        "models": {"llm": settings.llm_model, "embedding": settings.embed_model, "rerank": settings.rerank_model},
        "metrics": _metrics(results),
        "items": results,
    }
    if repeat > 1:
        run_metrics = [_metrics(run) for run in runs]
        report["stability"] = {
            key: stability([m[key] for m in run_metrics])
            for key in ("correct_rate", "citation_rate", "refusal_rate")
        }
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    with REPORTS_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(report, ensure_ascii=False) + "\n")
    rotate_jsonl_if_needed(REPORTS_PATH)
    return report


def read_gen_reports() -> list[dict]:
    if not REPORTS_PATH.exists():
        return []
    return [
        json.loads(line)
        for line in REPORTS_PATH.read_text(encoding="utf-8").splitlines()
    ]
