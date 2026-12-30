"""Run the benchmark adapter: python -m docket.adapters <case.json>."""

from __future__ import annotations

import sys

from docket.adapters.benchmark import BenchmarkAdapter
from docket.providers.hosted import HostedModel


def main() -> None:
    if len(sys.argv) < 2:
        print("case JSON path required", file=sys.stderr)
        raise SystemExit(1)
    try:
        model = HostedModel()
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
    raise SystemExit(BenchmarkAdapter(model=model).print_result(sys.argv[-1]))


if __name__ == "__main__":
    main()
