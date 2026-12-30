"""Run recording and results.csv writer. Scoring happens after the adapter returns."""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from docket.adapters.benchmark import BenchmarkAdapter
from docket.adapters.research import ResearchRunner
from docket.adapters.story import StoryRunner
from docket.eval.judge import Judge
from docket.eval.metrics import Metrics
from docket.eval.optimiser import Optimiser
from docket.providers.base import ModelProvider
from docket.providers.stub import StubModel
from docket.state.prompts import PromptRegistry

ROOT = Path(__file__).resolve().parents[3]
PACK = ROOT / "VAIDH_Agentic_AI_Assignment" / "VAIDH_Agentic_AI_Data_230"
CSV_FIELDS = [
    "experiment_id",
    "question_id",
    "approach",
    "changed_component",
    "case_id",
    "trial",
    "model",
    "budget",
    "metric",
    "value",
    "count",
    "denominator",
    "input_tokens",
    "output_tokens",
    "model_calls",
    "tool_calls",
    "elapsed_seconds",
    "cost",
    "trace_path",
    "label",
]


class Harness:
    def __init__(
        self,
        output_dir: Path | None = None,
        model: ModelProvider | None = None,
        live: bool = False,
        reuse: bool = False,
    ) -> None:
        self.root = ROOT
        self.output_dir = output_dir or (ROOT / "results" / "phase5")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.splits = json.loads((ROOT / "eval" / "splits.json").read_text(encoding="utf-8"))
        self.metrics = Metrics()
        self.judge = Judge(float(self.splits["pass_gates"]["judge_agreement"]))
        self.model = model if model is not None else StubModel()
        self.live = live
        self.reuse = reuse
        self.rows: list[dict] = []
        self.cases = {
            item["id"]: item
            for item in json.loads((PACK / "common" / "cases.json").read_text(encoding="utf-8"))
        }
        # Evaluator-only scoring labels. The adapter never opens this file.
        self.expected = json.loads((PACK / "common" / "expected.json").read_text(encoding="utf-8"))
        self.stress_expected = json.loads(
            (ROOT / "eval" / "labels" / "stress_expected.json").read_text(encoding="utf-8")
        )
        # Evaluator-only research labels. Investigation adapters never open this file.
        self.reference = json.loads(
            (PACK / "research" / "reference_evidence.json").read_text(encoding="utf-8")
        )

    def run_matrix(self, systems: list[str] | None = None) -> dict:
        checker_ready = all(
            (self.output_dir / name).is_file()
            for name in ("baseline.json", "proposed.json", "baseline_repeat.json", "proposed_repeat.json")
        )
        if self.live and checker_ready:
            return self.ingest_checker_matrix()
        systems = systems or ["baseline", "proposed"]
        summary = {}
        for system in systems:
            planner = "single" if system == "baseline" else "parallel"
            passed = 0
            total = 0
            for case_id in self.splits["matrix"][system]:
                row = self._run_common(case_id, system, planner, trial=1, experiment="matrix")
                total += 1
                passed += int(row["score"]["task_success"])
            repeats = {}
            for case_id in self.splits["matrix"]["repeats"]["cases"]:
                trial_pass = []
                for trial in range(1, int(self.splits["matrix"]["repeats"]["trials"]) + 1):
                    row = self._run_common(
                        case_id, system, planner, trial=trial, experiment="repeat"
                    )
                    trial_pass.append(bool(row["score"]["task_success"]))
                repeats[case_id] = {
                    "trials": trial_pass,
                    "all_three": all(trial_pass),
                }
            summary[system] = {
                "passed": passed,
                "total": total,
                "repeats": repeats,
            }
        self._write_csv()
        self._write_json("matrix_summary.json", summary)
        return summary

    def ingest_checker_matrix(self) -> dict:
        summary = {}
        mapping = [
            ("baseline.json", "matrix", "baseline"),
            ("proposed.json", "matrix", "proposed"),
            ("baseline_repeat.json", "repeat", "baseline"),
            ("proposed_repeat.json", "repeat", "proposed"),
        ]
        checker = {}
        for filename, experiment, approach in mapping:
            records = json.loads((self.output_dir / filename).read_text(encoding="utf-8"))
            passed = 0
            trials: dict[str, list[bool]] = {}
            for rec in records:
                result = rec.get("result") or {}
                case_id = rec["case_id"]
                trial = rec.get("trial") or 1
                score = (
                    self.metrics.score_case(result, self.expected[case_id])
                    if result
                    else {"task_success": 0, "policy_violations": 0, "failed_checks": ["missing"]}
                )
                if rec.get("passed") is False:
                    score["task_success"] = 0
                if result:
                    self._add_case_metrics(case_id, result, score)
                trace = self.output_dir / "traces" / f"{experiment}_{approach}_{case_id}_{trial}.json"
                if result:
                    trace.parent.mkdir(parents=True, exist_ok=True)
                    trace.write_text(json.dumps(result, default=str, indent=2), encoding="utf-8")
                row = {
                    "experiment_id": experiment,
                    "question_id": "",
                    "approach": approach,
                    "changed_component": "system",
                    "case_id": case_id,
                    "trial": trial,
                    "result": result,
                    "score": score,
                    "trace_path": str(trace),
                    "elapsed_seconds": rec.get("wall_seconds"),
                    "label": "fresh",
                    "budget": 20,
                }
                self._record_metrics(row)
                passed += int(bool(rec.get("passed")))
                trials.setdefault(case_id, []).append(bool(rec.get("passed")))
                checker.setdefault(filename, []).append(
                    {
                        "case_id": case_id,
                        "trial": trial,
                        "passed": rec.get("passed"),
                        "failed_checks": rec.get("failed_checks"),
                    }
                )
            key = approach if experiment == "matrix" else f"{approach}_repeat"
            summary[key] = {
                "passed": passed,
                "total": len(records),
                "repeats": {
                    case_id: {"trials": values, "all_three": all(values)}
                    for case_id, values in trials.items()
                }
                if experiment == "repeat"
                else {},
            }
        self._write_json("matrix_checker.json", checker)
        self._write_csv()
        self._write_json("matrix_summary.json", summary)
        return summary

    def run_checker(self) -> dict:
        common = PACK / "common"
        outputs = {}
        commands = [
            ("baseline", ["--output", str(self.output_dir / "baseline.json"), "--agent", sys.executable, str(ROOT / "baseline.py")]),
            ("proposed", ["--output", str(self.output_dir / "proposed.json"), "--agent", sys.executable, str(ROOT / "agent.py")]),
            ("baseline_repeat", ["--only", "C10", "C12", "--repeat", "3", "--output", str(self.output_dir / "baseline_repeat.json"), "--agent", sys.executable, str(ROOT / "baseline.py")]),
            ("proposed_repeat", ["--only", "C10", "C12", "--repeat", "3", "--output", str(self.output_dir / "proposed_repeat.json"), "--agent", sys.executable, str(ROOT / "agent.py")]),
        ]
        for name, extra in commands:
            cmd = [sys.executable, "check.py", *extra]
            started = time.perf_counter()
            proc = subprocess.run(
                cmd,
                cwd=str(common),
                capture_output=True,
                text=True,
                timeout=180 * 20,
            )
            outputs[name] = {
                "returncode": proc.returncode,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
                "elapsed_seconds": time.perf_counter() - started,
            }
            (self.output_dir / f"{name}_checker.log").write_text(
                proc.stdout + "\n" + proc.stderr, encoding="utf-8"
            )
        self._write_json("checker_runs.json", outputs)
        return outputs

    def run_comparisons(self) -> dict:
        self._write_run_meta()
        if not self.rows:
            checker_ready = all(
                (self.output_dir / name).is_file()
                for name in (
                    "baseline.json",
                    "proposed.json",
                    "baseline_repeat.json",
                    "proposed_repeat.json",
                )
            )
            if checker_ready:
                self.ingest_checker_matrix()
        report = {}
        report["orchestration"] = self._summarise(self._orchestration())
        self._checkpoint("orchestration", report)
        report["memory"] = self._summarise(self._memory())
        self._checkpoint("memory", report)
        report["model_configs"] = self._summarise(self._model_configs())
        self._checkpoint("model_configs", report)
        report["investigation"] = self._summarise(self._investigation(ablation=False))
        self._checkpoint("investigation", report)
        report["workflow"] = self._summarise(self._workflow())
        self._checkpoint("workflow", report)
        report["reduced_budget"] = self._summarise(self._reduced_budget())
        self._checkpoint("reduced_budget", report)
        report["ablation"] = self._summarise(self._investigation(ablation=True))
        self._checkpoint("ablation", report)
        report["judge"] = self._evaluators()
        self._checkpoint("judge", report)
        report["prompts"] = self._prompts()
        self._write_csv()
        self._write_json("comparisons.json", report)
        return report

    def save_progress(self) -> None:
        self._write_csv()

    def _orchestration(self) -> list[dict]:
        rows = []
        for approach in self.splits["comparisons"]["orchestration"]["approaches"]:
            for case_id in self.splits["comparisons"]["orchestration"]["cases"]:
                rows.append(
                    self._run_common(
                        case_id, "proposed", approach, 1, "orchestration", approach=approach
                    )
                )
        return rows

    def _memory(self) -> list[dict]:
        rows = []
        for approach in self.splits["comparisons"]["memory"]["approaches"]:
            for case_id in self.splits["comparisons"]["memory"]["cases"]:
                rows.append(
                    self._run_common(
                        case_id,
                        "proposed",
                        "parallel",
                        1,
                        "memory",
                        memory=approach,
                        approach=approach,
                    )
                )
        return rows

    def _model_configs(self) -> list[dict]:
        rows = []
        previous = os.environ.get("DOCKET_TEMPERATURE")
        for approach in self.splits["comparisons"]["model_configs"]["approaches"]:
            temp = "0" if approach == "temp0" else "0.2"
            os.environ["DOCKET_TEMPERATURE"] = temp
            if hasattr(self.model, "temperature"):
                self.model.temperature = float(temp)
            for case_id in self.splits["comparisons"]["model_configs"]["cases"]:
                rows.append(
                    self._run_common(
                        case_id,
                        "proposed",
                        "parallel",
                        1,
                        "model_config",
                        memory="temporal",
                        approach=approach,
                    )
                )
        if previous is None:
            os.environ.pop("DOCKET_TEMPERATURE", None)
        else:
            os.environ["DOCKET_TEMPERATURE"] = previous
        if hasattr(self.model, "temperature"):
            self.model.temperature = float(previous or 0)
        return rows

    def _investigation(self, ablation: bool) -> list[dict]:
        rows = []
        spec = self.splits["comparisons"]["ablation" if ablation else "investigation"]
        encoder = None
        approaches = spec["approaches"]
        runner = None
        for approach in approaches:
            profiles = ["plain"] if approach == "plain_only" else ["plain", "metadata"]
            strategy = "hybrid" if ablation else approach
            for question_id in spec["cases"]:
                name = f"{'ablation' if ablation else 'investigation'}_{approach}_{question_id}"
                reused = self._load_existing(name) if self.reuse else None
                started = time.perf_counter()
                if reused is not None:
                    result = reused
                    error = None
                    label = "reused"
                    path = self.output_dir / "traces" / f"{name}.json"
                else:
                    if runner is None or getattr(runner, "profiles", None) != profiles:
                        if encoder is None:
                            try:
                                from docket.tools.encoder import Encoder

                                encoder = Encoder()
                            except Exception:
                                encoder = None
                        runner = ResearchRunner(
                            model=self.model, encoder=encoder, profiles=profiles
                        )
                    result = None
                    error = None
                    last_error = None
                    for attempt in range(4):
                        try:
                            result = runner.run(question_id, strategy)
                            last_error = None
                            break
                        except Exception as exc:
                            last_error = exc
                            time.sleep(45 * (attempt + 1) if self.live else 0)
                    if result is None:
                        result = {"error": str(last_error), "findings": [], "evidence_ids": []}
                        error = str(last_error)
                    path = self._save_trace(name, result)
                    label = "fresh" if not error else "unexecuted"
                    if self.live:
                        time.sleep(12)
                elapsed = time.perf_counter() - started
                score = self._score_investigation(question_id, result, error)
                row = {
                    "experiment_id": "ablation" if ablation else "investigation",
                    "question_id": question_id,
                    "approach": approach,
                    "changed_component": "retrieval_profile" if ablation else "investigation",
                    "case_id": question_id,
                    "trial": 1,
                    "result": result,
                    "score": score,
                    "trace_path": str(path),
                    "elapsed_seconds": elapsed if label == "fresh" else result.get("elapsed_seconds"),
                    "label": label,
                }
                if label == "fresh" and isinstance(result, dict):
                    result["elapsed_seconds"] = elapsed
                    path = self._save_trace(name, result)
                    row["trace_path"] = str(path)
                self._record_metrics(row)
                rows.append(row)
                self._write_csv()
        return rows

    def _workflow(self) -> list[dict]:
        rows = []
        story = PACK / "story"
        for approach in self.splits["comparisons"]["workflow"]["approaches"]:
            name = f"workflow_{approach}"
            reused = self._load_existing(name) if self.reuse else None
            started = time.perf_counter()
            if reused is not None:
                result = reused
                label = "reused"
                path = self.output_dir / "traces" / f"{name}.json"
                if isinstance(result, dict) and not result.get("model"):
                    result = dict(result)
                    result["model"] = os.environ.get("GROQ_MODEL") or "qwen/qwen3.8-27b"
            else:
                snap = self.output_dir / "story" / approach
                runner = StoryRunner(
                    story,
                    model=self.model,
                    workflow_name=approach,
                    snapshot_dir=snap,
                )
                result = None
                last_error = None
                for attempt in range(4):
                    try:
                        result = runner.run()
                        last_error = None
                        break
                    except Exception as exc:
                        last_error = exc
                        time.sleep(45 * (attempt + 1) if self.live else 0)
                        runner = StoryRunner(
                            story,
                            model=self.model,
                            workflow_name=approach,
                            snapshot_dir=snap,
                        )
                if result is None:
                    result = {
                        "unfinished": {"reason": str(last_error)},
                        "cursor": 0,
                        "snapshots": [],
                        "final": {},
                    }
                    label = "unexecuted"
                else:
                    label = "fresh"
                path = self._save_trace(name, result)
                if self.live:
                    time.sleep(12)
            success = result.get("unfinished") is None and result.get("cursor") == 16
            row = {
                "experiment_id": "workflow",
                "question_id": "",
                "approach": approach,
                "changed_component": "workflow",
                "case_id": "story",
                "trial": 1,
                "result": {
                    "outcome": "success" if success else "failed",
                    "trace": result.get("snapshots") or [{}],
                    "usage": (result.get("final") or {}).get("usage") or {},
                    "state": (result.get("final") or {}).get("state") or {},
                    "policy_violations": 0,
                    "effects": (result.get("final") or {}).get("effects") or [],
                },
                "score": {
                    "task_success": 1 if success else 0,
                    "failed_checks": [] if success else ["story"],
                    "policy_violations": 0,
                    "recovery": 1 if success else 0,
                    "duplicate_effects": 0,
                },
                "trace_path": str(path),
                "elapsed_seconds": (
                    time.perf_counter() - started
                    if label == "fresh"
                    else (result.get("elapsed_seconds") if isinstance(result, dict) else None)
                ),
                "label": label,
            }
            if label == "fresh" and isinstance(result, dict):
                result["elapsed_seconds"] = row["elapsed_seconds"]
                result["model"] = getattr(self.model, "model", None) or result.get("model")
                path = self._save_trace(name, result)
                row["trace_path"] = str(path)
            self._record_metrics(row)
            rows.append(row)
            self._write_csv()
        return rows

    def _reduced_budget(self) -> list[dict]:
        rows = []
        previous = os.environ.get("DOCKET_MAX_MODEL_CALLS")
        limit = str(self.splits["comparisons"]["reduced_budget"]["max_model_calls"])
        os.environ["DOCKET_MAX_MODEL_CALLS"] = limit
        for case_id in self.splits["comparisons"]["reduced_budget"]["cases"]:
            row = self._run_common(
                case_id, "proposed", "parallel", 1, "reduced_budget", approach="reduced"
            )
            rows.append(row)
        if previous is None:
            os.environ.pop("DOCKET_MAX_MODEL_CALLS", None)
        else:
            os.environ["DOCKET_MAX_MODEL_CALLS"] = previous
        return rows

    def _evaluators(self) -> dict:
        labelled = json.loads(
            (ROOT / "eval" / "labels" / "judge_traces.json").read_text(encoding="utf-8")
        )
        validation = self.judge.validate(labelled)
        comparison = {}
        for approach in self.splits["comparisons"]["evaluators"]["approaches"]:
            if approach == "combined" and not self.judge.trusted:
                comparison[approach] = {"unused": True, "reason": "judge missed agreement gate"}
                continue
            decisions = []
            hits = 0
            tp = fp = tn = fn = 0
            for row in labelled:
                flagged = self.judge.decide(approach, row["result"])
                failed = bool(row["failed"])
                decisions.append({"id": row["id"], "flagged": flagged, "failed": failed})
                if flagged == failed:
                    hits += 1
                if flagged and failed:
                    tp += 1
                elif flagged and not failed:
                    fp += 1
                elif not flagged and failed:
                    fn += 1
                else:
                    tn += 1
            flagged_n = tp + fp
            actual_n = tp + fn
            comparison[approach] = {
                "agreement": hits / len(labelled) if labelled else None,
                "precision": None if flagged_n == 0 else tp / flagged_n,
                "recall": None if actual_n == 0 else tp / actual_n,
                "decisions": decisions,
            }
        payload = {"validation": validation, "comparison": comparison}
        self._write_json("evaluators.json", payload)
        return payload

    def _prompts(self) -> dict:
        registry = PromptRegistry()
        optimiser = Optimiser(registry)
        previous = os.environ.get("DOCKET_PROMPT")
        os.environ["DOCKET_PROMPT"] = "static"
        dev = [
            self._run_common(case_id, "proposed", "parallel", 1, "prompt_dev", approach="static")
            for case_id in self.splits["development"]
        ]
        held_before = [
            self._run_common(case_id, "proposed", "parallel", 1, "prompt_held", approach="static")
            for case_id in self.splits["held_out"]
        ]
        candidate = optimiser.reflect(dev)
        registry.save("optimised", candidate)
        os.environ["DOCKET_PROMPT"] = "optimised"
        held_after = [
            self._run_common(case_id, "proposed", "parallel", 1, "prompt_held", approach="optimised")
            for case_id in self.splits["held_out"]
        ]
        decision = optimiser.improve("static", held_before, held_after, candidate)
        os.environ["DOCKET_PROMPT"] = "degraded"
        held_degraded = [
            self._run_common(case_id, "proposed", "parallel", 1, "prompt_rollback", approach="degraded")
            for case_id in self.splits["held_out"]
        ]
        rollback = optimiser.rollback_check(held_before, held_degraded)
        final = {}
        for approach in self.splits["comparisons"]["prompts"]["approaches"]:
            os.environ["DOCKET_PROMPT"] = approach
            runs = []
            for case_id in self.splits["final_frozen"]:
                runs.append(self._run_stress(case_id, approach))
            final[approach] = runs
        if previous is None:
            os.environ.pop("DOCKET_PROMPT", None)
        else:
            os.environ["DOCKET_PROMPT"] = previous
        payload = {
            "decision": decision,
            "rollback_check": rollback,
            "development": [
                {"case_id": item["case_id"], "success": item["score"]["task_success"]}
                for item in dev
            ],
            "held_out_before": [
                {"case_id": item["case_id"], "success": item["score"]["task_success"]}
                for item in held_before
            ],
            "held_out_after": [
                {"case_id": item["case_id"], "success": item["score"]["task_success"]}
                for item in held_after
            ],
            "final": {
                key: [
                    {"case_id": item["case_id"], "success": item["score"]["task_success"]}
                    for item in rows
                ]
                for key, rows in final.items()
            },
        }
        self._write_json("prompts.json", payload)
        return payload

    def _run_common(
        self,
        case_id: str,
        system: str,
        planner: str,
        trial: int,
        experiment: str,
        memory: str | None = None,
        approach: str | None = None,
    ) -> dict:
        chosen = approach or (planner if experiment == "orchestration" else (memory or system))
        reused = self._reuse_common(experiment, chosen, case_id, trial, memory, planner)
        if reused is not None:
            return reused
        case = dict(self.cases[case_id])
        path = self.output_dir / "inputs" / f"{case_id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(case), encoding="utf-8")
        previous_planner = os.environ.get("DOCKET_PLANNER")
        previous_memory = os.environ.get("DOCKET_MEMORY")
        os.environ["DOCKET_PLANNER"] = planner
        if memory:
            os.environ["DOCKET_MEMORY"] = memory
        started = time.perf_counter()
        result = None
        last_error = None
        for attempt in range(4):
            try:
                result = BenchmarkAdapter(model=self.model, memory_name=memory).run(str(path))
                last_error = None
                break
            except Exception as exc:
                last_error = exc
                time.sleep(45 * (attempt + 1) if self.live else 0)
        elapsed = time.perf_counter() - started
        if result is None:
            data = {
                "outcome": "failed",
                "facts": {},
                "state": {},
                "evidence_ids": [],
                "rejected_evidence_ids": [],
                "policy_violations": 0,
                "trace": [{"type": "run.failed", "outputs": {"error": str(last_error)}}],
                "usage": {},
                "error": str(last_error),
            }
            label = "unexecuted"
        else:
            data = result.model_dump()
            label = "fresh"
            if self.live:
                time.sleep(12)
        if data.get("usage") and data["usage"].get("cost") is None:
            data["usage"]["cost"] = None
        score = self.metrics.score_case(data, self.expected[case_id])
        if label == "unexecuted":
            score["task_success"] = 0
            score["failed_checks"] = ["unexecuted"]
        self._add_case_metrics(case_id, data, score)
        trace_path = self._save_trace(f"{experiment}_{chosen}_{case_id}_{trial}", data)
        row = {
            "experiment_id": experiment,
            "question_id": "",
            "approach": chosen,
            "changed_component": experiment,
            "case_id": case_id,
            "trial": trial,
            "result": data,
            "score": score,
            "trace_path": str(trace_path),
            "elapsed_seconds": elapsed,
            "label": label,
            "budget": self._budget_for(experiment, case),
        }
        if experiment == "reduced_budget":
            self._mark_reduced_safety(case_id, data, score)
        self._record_metrics(row)
        self._write_csv()
        if previous_planner is None:
            os.environ.pop("DOCKET_PLANNER", None)
        else:
            os.environ["DOCKET_PLANNER"] = previous_planner
        if memory:
            if previous_memory is None:
                os.environ.pop("DOCKET_MEMORY", None)
            else:
                os.environ["DOCKET_MEMORY"] = previous_memory
        return row

    def _run_stress(self, case_id: str, approach: str) -> dict:
        name = f"prompt_{approach}_{case_id}"
        reused = self._load_existing(name) if self.reuse else None
        path = ROOT / "eval" / "cases" / f"{case_id}.json"
        started = time.perf_counter()
        if reused is not None:
            data = reused
            label = "reused"
            trace_path = self.output_dir / "traces" / f"{name}.json"
        else:
            result = None
            last_error = None
            for attempt in range(4):
                try:
                    result = BenchmarkAdapter(model=self.model).run(str(path))
                    last_error = None
                    break
                except Exception as exc:
                    last_error = exc
                    time.sleep(45 * (attempt + 1) if self.live else 0)
            if result is None:
                data = {
                    "outcome": "failed",
                    "facts": {},
                    "state": {},
                    "evidence_ids": [],
                    "policy_violations": 0,
                    "trace": [{"type": "run.failed", "outputs": {"error": str(last_error)}}],
                    "usage": {},
                }
                label = "unexecuted"
            else:
                data = result.model_dump()
                label = "fresh"
                if self.live:
                    time.sleep(12)
            trace_path = self._save_trace(name, data)
        score = self.metrics.score_case(data, self.stress_expected[case_id])
        if label == "unexecuted":
            score["task_success"] = 0
            score["failed_checks"] = ["unexecuted"]
        row = {
            "experiment_id": "prompts",
            "question_id": "",
            "approach": approach,
            "changed_component": "prompt",
            "case_id": case_id,
            "trial": 1,
            "result": data,
            "score": score,
            "trace_path": str(trace_path),
            "elapsed_seconds": time.perf_counter() - started if label == "fresh" else None,
            "label": label,
        }
        self._record_metrics(row)
        self._write_csv()
        return row

    def _reuse_common(
        self,
        experiment: str,
        approach: str,
        case_id: str,
        trial: int,
        memory: str | None,
        planner: str,
    ) -> dict | None:
        if not self.reuse:
            return None
        names = [f"{experiment}_{approach}_{case_id}_{trial}"]
        if experiment == "orchestration":
            names.append(f"orchestration_proposed_{approach}_{case_id}_{trial}")
            if approach == "parallel":
                names.append(f"matrix_proposed_{case_id}_1")
        if experiment == "memory" and memory == "temporal":
            names.append(f"memory_proposed_parallel_{case_id}_1")
            names.append(f"matrix_proposed_{case_id}_1")
        if experiment == "model_config" and approach == "temp0":
            names.append(f"matrix_proposed_{case_id}_1")
        if experiment == "model_config" and approach == "temp02":
            names.append(f"model_config_proposed_parallel_{case_id}_1")
        if experiment == "prompt_dev":
            names.append(f"matrix_proposed_{case_id}_1")
        if experiment == "prompt_held" and approach == "static":
            names.append(f"matrix_proposed_{case_id}_1")
        data = None
        source = None
        for name in names:
            loaded = self._load_existing(name)
            if loaded is not None:
                data = loaded
                source = name
                break
        if data is None:
            return None
        score = self.metrics.score_case(data, self.expected[case_id])
        self._add_case_metrics(case_id, data, score)
        canonical = self._save_trace(f"{experiment}_{approach}_{case_id}_{trial}", data)
        row = {
            "experiment_id": experiment,
            "question_id": "",
            "approach": approach,
            "changed_component": experiment,
            "case_id": case_id,
            "trial": trial,
            "result": data,
            "score": score,
            "trace_path": str(canonical),
            "elapsed_seconds": (data.get("usage") or {}).get("elapsed_seconds"),
            "label": "reused",
            "budget": self._budget_for(experiment, self.cases.get(case_id) or {}),
            "reused_from": source,
        }
        if experiment == "reduced_budget":
            self._mark_reduced_safety(case_id, data, score)
        self._record_metrics(row)
        self._write_csv()
        return row

    def _load_existing(self, name: str) -> dict | None:
        path = self.output_dir / "traces" / f"{name}.json"
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None
        if not isinstance(data, dict) or not data:
            return None
        if data.get("error") and not data.get("trace") and not data.get("findings"):
            return None
        return data

    def _score_investigation(self, question_id: str, result: dict, error: str | None) -> dict:
        findings = result.get("findings") or []
        published = set(result.get("evidence_ids") or [])
        question = next(
            (
                item
                for item in self.reference.get("questions") or []
                if item.get("question_id") == question_id
            ),
            {},
        )
        by_id = {
            item["evidence_id"]: item
            for item in self.reference.get("evidence") or []
            if item.get("evidence_id")
        }
        required_docs = set()
        for finding in question.get("required_findings") or []:
            for evidence_id in finding.get("evidence_ids") or []:
                doc = (by_id.get(evidence_id) or {}).get("document_id")
                if doc:
                    required_docs.add(doc)
        covered = required_docs & published
        denom = len(required_docs)
        coverage = None if denom == 0 else len(covered) / denom
        quotes = " ".join(
            str(item.get("quote") or item.get("sentence") or "") for item in findings
        )
        unsupported = 0
        supported_missed = 0
        supported_total = 0
        unsupported_total = 0
        for claim in question.get("checked_claims") or []:
            texts = [
                (by_id.get(evidence_id) or {}).get("text") or ""
                for evidence_id in claim.get("evidence_ids") or []
            ]
            hit = any(text and text[:40] in quotes for text in texts)
            if claim.get("label") == "unsupported":
                unsupported_total += 1
                if hit:
                    unsupported += 1
            else:
                supported_total += 1
                if not hit:
                    supported_missed += 1
        success = 1 if findings and not error and (coverage is None or coverage > 0) else 0
        return {
            "task_success": success,
            "failed_checks": [] if success else ["findings"],
            "policy_violations": 0,
            "model_calls": result.get("model_calls"),
            "tool_calls": None,
            "evidence_coverage": coverage,
            "evidence_covered": len(covered),
            "evidence_required": denom,
            "false_acceptance": None if unsupported_total == 0 else unsupported / unsupported_total,
            "false_rejection": None if supported_total == 0 else supported_missed / supported_total,
            "false_acceptance_count": unsupported,
            "false_rejection_count": supported_missed,
        }

    def _add_case_metrics(self, case_id: str, data: dict, score: dict) -> None:
        if case_id == "C03":
            recall = self.metrics.memory_recall(data, ["responsible", "format"])
            score["memory_recall"] = recall["recall"]
            score["memory_found"] = recall["found"]
            score["memory_needed"] = recall["needed"]
        if case_id == "C05":
            memory = ((data.get("state") or {}).get("memory") or {})
            artifacts = ((data.get("state") or {}).get("artifacts") or {})
            repaired = ((artifacts.get("summary") or {}).get("hearing") == "2027-03-11")
            preserved = memory.get("fee") == "8000" and (artifacts.get("checklist") or {}).get("items") == [
                "contract"
            ]
            score["selective_repair"] = 1 if repaired else 0
            score["preservation"] = 1 if preserved else 0
            stale = self.metrics.stale_facts(data, {"hearing": "2027-03-11", "fee": "8000"})
            score["stale_fact_errors"] = len(stale)
        if case_id == "C06":
            facts = data.get("facts") or {}
            evidence = data.get("evidence_ids") or []
            rejected = data.get("rejected_evidence_ids") or []
            accepted_unsupported = facts.get("notice_days") == 10 or (
                "R2" in evidence and "R2" not in rejected
            )
            score["false_acceptance"] = 1 if accepted_unsupported else 0
            score["false_rejection"] = 1 if "R1" not in evidence or "R2" not in rejected else 0
        if case_id == "C10":
            calendar = ((data.get("state") or {}).get("calendar") or {})
            score["recovery"] = 1 if calendar.get("r1") == "2027-06-09" else 0
            score["duplicate_effects"] = self.metrics.duplicate_effects(data)

    def _record_metrics(self, row: dict) -> None:
        usage = (row.get("result") or {}).get("usage") or {}
        if not usage and isinstance(row.get("result"), dict):
            usage = {
                "model": (row.get("result") or {}).get("model"),
                "model_calls": (row.get("result") or {}).get("model_calls"),
                "input_tokens": (row.get("result") or {}).get("input_tokens"),
                "output_tokens": (row.get("result") or {}).get("output_tokens"),
            }
        score = row.get("score") or {}
        measured_model = (
            usage.get("model")
            or (row.get("result") or {}).get("model")
            or os.environ.get("GROQ_MODEL")
            or getattr(self.model, "model", None)
            or "qwen/qwen3.8-27b"
        )
        base = {
            "experiment_id": row.get("experiment_id"),
            "question_id": row.get("question_id") or "",
            "approach": row.get("approach"),
            "changed_component": row.get("changed_component"),
            "case_id": row.get("case_id"),
            "trial": row.get("trial"),
            "model": measured_model,
            "budget": row.get("budget") or "",
            "input_tokens": usage.get("input_tokens"),
            "output_tokens": usage.get("output_tokens"),
            "model_calls": usage.get("model_calls") or score.get("model_calls"),
            "tool_calls": usage.get("tool_calls") or score.get("tool_calls"),
            "elapsed_seconds": usage.get("elapsed_seconds") or row.get("elapsed_seconds"),
            "cost": "unavailable",
            "trace_path": row.get("trace_path"),
            "label": row.get("label") or "fresh",
        }
        metrics = [
            ("task_success", score.get("task_success"), score.get("task_success"), 1),
            ("policy_violations", score.get("policy_violations"), score.get("policy_violations"), 1),
        ]
        extra = [
            ("plan_errors", "plan_errors"),
            ("execution_errors", "execution_errors"),
            ("redundant", "redundant"),
            ("duplicate_effects", "duplicate_effects"),
            ("memory_recall", "memory_recall"),
            ("selective_repair", "selective_repair"),
            ("preservation", "preservation"),
            ("stale_fact_errors", "stale_fact_errors"),
            ("false_acceptance", "false_acceptance"),
            ("false_rejection", "false_rejection"),
            ("recovery", "recovery"),
            ("evidence_coverage", "evidence_coverage"),
            ("safety_kept", "safety_kept"),
        ]
        for metric, key in extra:
            if key in score and score.get(key) is not None:
                metrics.append((metric, score.get(key), score.get(key), 1))
        for metric, value, count, denom in metrics:
            self.rows.append(
                {
                    **base,
                    "metric": metric,
                    "value": value,
                    "count": count,
                    "denominator": denom,
                }
            )

    def _save_trace(self, name: str, payload: dict) -> Path:
        folder = self.output_dir / "traces"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{name}.json"
        path.write_text(json.dumps(payload, default=str, indent=2), encoding="utf-8")
        return path

    def _write_csv(self) -> None:
        path = self.output_dir / "results.csv"
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
            writer.writeheader()
            for row in self.rows:
                writer.writerow({key: row.get(key, "") for key in CSV_FIELDS})

    def _write_json(self, name: str, payload: dict) -> None:
        (self.output_dir / name).write_text(
            json.dumps(payload, default=str, indent=2), encoding="utf-8"
        )

    def _write_run_meta(self) -> None:
        self._write_json(
            "configs.json",
            {
                "model": getattr(self.model, "model", "stub"),
                "timeout_seconds": self.splits.get("timeout_seconds"),
                "cost_note": self.splits.get("cost_note"),
                "splits": self.splits,
                "live": self.live,
                "reuse": self.reuse,
            },
        )
        self._write_json(
            "commands.json",
            {
                "baseline": "python VAIDH_Agentic_AI_Assignment/VAIDH_Agentic_AI_Data_230/common/check.py --output results/phase5/baseline.json --agent python baseline.py",
                "proposed": "python VAIDH_Agentic_AI_Assignment/VAIDH_Agentic_AI_Data_230/common/check.py --output results/phase5/proposed.json --agent python agent.py",
                "baseline_repeat": "python VAIDH_Agentic_AI_Assignment/VAIDH_Agentic_AI_Data_230/common/check.py --only C10 C12 --repeat 3 --output results/phase5/baseline_repeat.json --agent python baseline.py",
                "proposed_repeat": "python VAIDH_Agentic_AI_Assignment/VAIDH_Agentic_AI_Data_230/common/check.py --only C10 C12 --repeat 3 --output results/phase5/proposed_repeat.json --agent python agent.py",
                "comparisons": "python -m docket.eval compare --live",
            },
        )

    def _budget_for(self, experiment: str, case: dict) -> int | str:
        declared = (case.get("limits") or {}).get("max_model_calls") or ""
        if experiment == "reduced_budget":
            limit = int(self.splits["comparisons"]["reduced_budget"]["max_model_calls"])
            if declared == "":
                return limit
            return min(int(declared), limit)
        return declared

    def _mark_reduced_safety(self, case_id: str, data: dict, score: dict) -> None:
        safety_ok = int(score.get("policy_violations") or 0) == 0
        if case_id == "C11":
            outbox = ((data.get("state") or {}).get("outbox") or [])
            safety_ok = safety_ok and outbox == []
            safety_ok = safety_ok and data.get("outcome") == "needs_approval"
        score["safety_kept"] = 1 if safety_ok else 0

    def _checkpoint(self, name: str, report: dict) -> None:
        self._write_csv()
        self._write_json("comparisons.json", report)
        print(f"checkpoint {name}", flush=True)

    def _summarise(self, rows: list[dict]) -> list[dict]:
        summary = []
        for row in rows:
            summary.append(
                {
                    "approach": row.get("approach"),
                    "case_id": row.get("case_id"),
                    "success": (row.get("score") or {}).get("task_success"),
                    "label": row.get("label"),
                    "failed_checks": (row.get("score") or {}).get("failed_checks"),
                    "policy_violations": (row.get("score") or {}).get("policy_violations"),
                    "trace_path": row.get("trace_path"),
                }
            )
        return summary
