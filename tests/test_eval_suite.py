from app.rag import eval_suite


def _report(metrics):
    return {
        "metrics": metrics,
        "dataset": {"sha256": "same"},
        "prompt_version": {"x": "v1"},
    }


def test_run_suite_collects_all_layers(tmp_path, monkeypatch):
    monkeypatch.setattr(eval_suite, "EVAL_DIR", tmp_path)
    monkeypatch.setattr(eval_suite, "REPORTS_PATH", tmp_path / "suite.jsonl")
    monkeypatch.setattr(eval_suite, "run_router_eval", lambda note=None: _report({"accuracy": 1.0}))
    monkeypatch.setattr(eval_suite, "run_eval", lambda note=None, overrides=None: _report({"recall@1": 0.9, "mrr": 0.9}))
    monkeypatch.setattr(eval_suite, "run_gen_eval", lambda note=None: _report({"correct_rate": 0.9, "citation_rate": 1.0, "refusal_rate": 1.0}))
    monkeypatch.setattr(eval_suite, "run_agent_eval", lambda note=None: _report({"tool_route_accuracy": 1.0}))
    monkeypatch.setattr(eval_suite, "run_plan_eval", lambda note=None: _report({"success_rate": 1.0}))
    monkeypatch.setattr(eval_suite, "run_experiment", lambda name, note=None: _report({"comparison": {}}))

    report = eval_suite.run_suite(with_llm=True, experiments=("rerank",), note="test")

    assert report["ok"] is True
    names = [item["name"] for item in report["items"]]
    assert names == ["router", "retrieval", "generation", "agent", "plan", "experiment:rerank"]
    assert eval_suite.read_suite_reports()[-1]["note"] == "test"


def test_run_suite_keeps_going_after_one_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(eval_suite, "EVAL_DIR", tmp_path)
    monkeypatch.setattr(eval_suite, "REPORTS_PATH", tmp_path / "suite.jsonl")

    def boom(note=None):
        raise RuntimeError("provider down")

    monkeypatch.setattr(eval_suite, "run_router_eval", boom)
    monkeypatch.setattr(eval_suite, "run_eval", lambda note=None: _report({"recall@1": 1.0}))

    report = eval_suite.run_suite()

    assert report["ok"] is False
    assert report["items"][0]["ok"] is False
    assert "provider down" in report["items"][0]["error"]
    assert report["items"][1]["ok"] is True


def test_gate_failures_mark_suite_failed(tmp_path, monkeypatch):
    monkeypatch.setattr(eval_suite, "EVAL_DIR", tmp_path)
    monkeypatch.setattr(eval_suite, "REPORTS_PATH", tmp_path / "suite.jsonl")
    monkeypatch.setattr(eval_suite, "run_router_eval", lambda note=None: _report({"accuracy": 1.0}))
    monkeypatch.setattr(eval_suite, "run_eval", lambda note=None: _report({"recall@1": 0.1, "mrr": 0.1}))
    monkeypatch.setattr(eval_suite, "run_gen_eval", lambda note=None: _report({
        "correct_rate": 0.1, "citation_rate": 0.1, "refusal_rate": 0.1,
    }))
    monkeypatch.setattr(eval_suite, "run_agent_eval", lambda note=None: _report({}))
    monkeypatch.setattr(eval_suite, "run_plan_eval", lambda note=None: _report({}))

    report = eval_suite.run_suite(with_llm=True, gate=True)

    assert report["ok"] is False
    layers = {(f["layer"], f["metric"]) for f in report["gate_failures"]}
    assert ("retrieval", "recall@1") in layers
    assert ("generation", "correct_rate") in layers
