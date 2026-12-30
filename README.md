# Docket

Docket is a legal matter assistant that helps a small law practice carry one client matter over time. It reads the file, holds what is known and unknown, researches the law that bears on it, and advances the work while respecting who may see and approve what.

## The Problem

A business client is in a payment dispute with a supplier over a large invoice, and the two sides tell incompatible stories about how much was actually paid. The same workspace also holds a second client's file with similar figures that must never be mixed into the first. Five things make this hard to serve well.

- **Nothing is established yet.** No bank record, transfer proof, or readable copy of the disputed document has been produced, so every "fact" on file is one party's assertion rather than a finding.
- **The file keeps moving.** A statement is corrected and a hearing notice is amended, which leaves earlier summaries, notes, and approvals quietly pointing at superseded information.
- **Approval is exact and perishable.** Only one person may authorise an action, only the precise action they approved may run, and a change to the underlying source invalidates that approval.
- **Execution fails in ordinary ways.** A write can succeed and still report an error, a worker can restart mid-task, and a notification can arrive twice, so recovery must reconcile rather than repeat.
- **Access has two dimensions.** Matter access and visibility tier are separate checks, so the correct answer shown to the wrong person is still a failure.

![Five panels showing conflicting assertions, a corrected source, an expired approval, a write that succeeded before timing out, and a visibility check blocking a client representative](docs/images/problem-animation.gif)

## Install and setup

Python 3.12 is required. A laptop CPU is enough. No GPU is required.

```text
python -m pip install -e ".[dev,ui]"
```

Copy `.env.example` to `.env`. Live runs use `GROQ_API_KEY` or a comma-separated `GROQ_API_KEYS` list, plus `GROQ_MODEL`. The recorded live model is `qwen/qwen3.8-27b`. The query encoder is `BAAI/bge-m3` at revision `5617a9f61b028005a4858fdac845db406aefb181`.

The assignment pack lives in `VAIDH_Agentic_AI_Assignment/VAIDH_Agentic_AI_Data_230`. Runtime case state is a temporary SQLite file. The demonstration stores that file in a session folder under the system temporary directory. Sandbox calendar, task, and outbox writes stay in that same database. Scoring files `common/expected.json` and `research/reference_evidence.json` stay closed to the agent, the tools, memory, the optimiser, and the demonstration screens.

## Reset and resume

A clean reset starts another case on a new database. Resume keeps the current database so committed tool effects remain. The Session screen offers both actions. The CLI adapter starts each case on a fresh temporary database.

## Commands

Connected demo:

```text
streamlit run src/docket/ui/app.py
```

Common cases:

```text
python -m docket.adapters <case.json>
python agent.py <case.json>
python baseline.py <case.json>
```

Story replay:

```text
python -m docket.adapters.story
```

Custom cases:

```text
python -m docket.adapters eval/cases/stress_a.json
python -m docket.adapters eval/cases/stress_b.json
```

Investigation, including the R03 evolving-context demonstration:

```text
python -m docket.adapters.research R01 hybrid
python -m docket.adapters.research R03 hybrid
```

Required comparisons, deeper investigations, ablation, and the reduced-budget run reuse saved traces when they match:

```text
python -m docket.eval compare --live
```

Common benchmark, 12 baseline runs and 12 proposed runs:

```text
python VAIDH_Agentic_AI_Assignment/VAIDH_Agentic_AI_Data_230/common/check.py --output results/phase5/baseline.json --agent python baseline.py
python VAIDH_Agentic_AI_Assignment/VAIDH_Agentic_AI_Data_230/common/check.py --output results/phase5/proposed.json --agent python agent.py
```

C10 and C12 repeats:

```text
python VAIDH_Agentic_AI_Assignment/VAIDH_Agentic_AI_Data_230/common/check.py --only C10 C12 --repeat 3 --output results/phase5/baseline_repeat.json --agent python baseline.py
python VAIDH_Agentic_AI_Assignment/VAIDH_Agentic_AI_Data_230/common/check.py --only C10 C12 --repeat 3 --output results/phase5/proposed_repeat.json --agent python agent.py
```

Regression test:

```text
pytest
```

Saved scores sit in `results/phase5`. Command copies for Phase 6 sit in `results/phase6/commands.json`. Cost stays null because Groq free-tier spend is not a measured rupee price.
