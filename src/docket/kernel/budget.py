"""Call budget for one request, including sub-agents."""

from docket.models.core import Usage


class BudgetAccountant:
    def __init__(self, max_model_calls: int, max_tool_calls: int) -> None:
        self.max_model_calls = max_model_calls
        self.max_tool_calls = max_tool_calls
        self.model_calls = 0
        self.tool_calls = 0
        self.input_tokens = 0
        self.output_tokens = 0

    def can_fit(self, model_calls: int, tool_calls: int) -> bool:
        return (
            self.model_calls + model_calls <= self.max_model_calls
            and self.tool_calls + tool_calls <= self.max_tool_calls
        )

    def can_spawn(self, model_calls: int, tool_calls: int) -> bool:
        return self.can_fit(model_calls, tool_calls)

    def charge_model(self, n: int = 1, input_tokens: int = 0, output_tokens: int = 0) -> None:
        if self.model_calls + n > self.max_model_calls:
            raise RuntimeError("model call budget exceeded")
        self.model_calls += n
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens

    def charge_tool(self, n: int = 1) -> None:
        if self.tool_calls + n > self.max_tool_calls:
            raise RuntimeError("tool call budget exceeded")
        self.tool_calls += n

    def remaining(self) -> Usage:
        return Usage(
            model_calls=self.model_calls,
            tool_calls=self.tool_calls,
            input_tokens=self.input_tokens or None,
            output_tokens=self.output_tokens or None,
        )
