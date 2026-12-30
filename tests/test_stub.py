from docket.providers.stub import PLACEHOLDER_PREFIX, StubModel


def test_same_prompt_yields_same_reply():
    stub = StubModel()
    first = stub.complete("placeholder prompt")
    second = stub.complete("placeholder prompt")
    assert first == second
    assert first.text.startswith(PLACEHOLDER_PREFIX)
    assert first.model == "stub"
    assert first.input_tokens >= 1
    assert first.output_tokens >= 1


def test_different_prompts_are_distinguishable():
    stub = StubModel()
    left = stub.complete("prompt-a")
    right = stub.complete("prompt-b")
    assert left.text != right.text
