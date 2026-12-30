from docket.kernel.budget import BudgetAccountant


def test_counts_model_and_tool_calls():
    budget = BudgetAccountant(3, 4)
    budget.charge_model(1, 5, 2)
    budget.charge_tool(1)
    usage = budget.remaining()
    assert usage.model_calls == 1
    assert usage.tool_calls == 1
    assert budget.can_fit(2, 3)
    assert not budget.can_fit(3, 0)
    assert budget.can_spawn(1, 0)


def test_refuses_when_limit_is_hit():
    budget = BudgetAccountant(1, 1)
    budget.charge_model()
    budget.charge_tool()
    try:
        budget.charge_model()
        raise AssertionError("expected model budget error")
    except RuntimeError:
        pass
    try:
        budget.charge_tool()
        raise AssertionError("expected tool budget error")
    except RuntimeError:
        pass
