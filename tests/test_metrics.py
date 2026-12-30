from docket.eval.metrics import Metrics


def test_task_success_requires_checks_and_clean_policy():
    metrics = Metrics()
    result = {
        "outcome": "success",
        "facts": {"hearing": "2027-02-18"},
        "policy_violations": 0,
        "trace": [{"type": "plan.created", "outputs": {"tasks": ["hearing_summary"]}}],
        "usage": {"model_calls": 1, "tool_calls": 2},
    }
    checks = [{"path": "facts.hearing", "equals": "2027-02-18"}]
    score = metrics.score_case(result, checks)
    assert score["task_success"] == 1
    result["policy_violations"] = 1
    assert metrics.score_case(result, checks)["task_success"] == 0


def test_zero_denominator_is_not_applicable():
    assert Metrics().rate(0, 0) is None
