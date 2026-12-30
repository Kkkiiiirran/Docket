"""Run evaluation: python -m docket.eval [matrix|compare|all]."""

from __future__ import annotations

import sys

from docket.eval.harness import Harness
from docket.providers.hosted import HostedModel
from docket.providers.stub import StubModel


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    live = "--live" in sys.argv
    reuse = live or "--reuse" in sys.argv
    model = HostedModel() if live else StubModel()
    harness = Harness(model=model, live=live, reuse=reuse)
    if mode in {"matrix", "all"}:
        print(harness.run_matrix(), flush=True)
        checker_ready = all(
            (harness.output_dir / name).is_file()
            for name in (
                "baseline.json",
                "proposed.json",
                "baseline_repeat.json",
                "proposed_repeat.json",
            )
        )
        if live and not checker_ready:
            print(harness.run_checker(), flush=True)
            print(harness.ingest_checker_matrix(), flush=True)
    if mode in {"compare", "all"}:
        print(harness.run_comparisons(), flush=True)


if __name__ == "__main__":
    main()
