# Build Plan and Module Design

This document turns the design in `DESIGN.md` into a concrete build. It lists the coding conventions, the module map, the data models, the classes in each module with their responsibilities, the way the modules call each other, the headline feature designed for each task, the edge cases, and the ordered phases to build it. It follows Rule 2 in `rules.md`. Class names and method signatures live in code blocks, which Rule 2 exempts.

The language is Python 3.12. The reason is recorded in `DESIGN.md`. The supplied vectors are NumPy arrays and the only compatible query encoder is `bge-m3` through Python, so Python uses every supplied asset with no reimplementation.

## Coding Conventions

These conventions exist to keep the code simple, clean, and easy to debug. They are not style preferences. Each one removes a class of bug.

* One class has one responsibility. If a class needs the word "and" to describe it, it is split.
* Data is a Pydantic model. Logic is a small class or a plain function. Data objects carry no behaviour beyond validation.
* A strategy is a Protocol with named implementations chosen by one config value. Swapping a planner or a memory policy is a one-line change, not a new code path.
* Composition over inheritance. No inheritance tree is deeper than one level.
* A function that can be pure is pure. Input and output are values, so the function is testable with no database and no network.
* Control flow uses typed return values such as `Decision` and `Outcome`. Exceptions are reserved for genuine faults, so the normal path is readable top to bottom.
* Every external effect passes through a ledger, so a reader can see what happened and a test can replay it.
* A comment states why, not what. The code already says what. Most functions need no comment.
* Type hints are complete, so the editor and the type checker catch errors before a run.
* Every module has a matching test file, and the deterministic stub model lets the whole suite run offline in seconds.

## Module Map

Each module depends only on the modules above it, so the import graph has no cycles.

| Module | Responsibility | Depends on |
| --- | --- | --- |
| `models` | Pydantic data types shared by everything | nothing |
| `state` | Durable stores for events, memory, tasks, ledgers, prompts | `models` |
| `providers` | Model drivers behind one interface | `models` |
| `gates` | Actor, access, and approval checks | `models`, `state` |
| `tools` | Retrieval, court units, client records, sandbox, over MCP | `models`, `state`, `gates` |
| `kernel` | Plan, select, execute, verify, report, with a budget | `models`, `state`, `providers`, `gates`, `tools` |
| `adapters` | Benchmark CLI and story replay | all above |
| `eval` | Metrics, harness, judge, optimiser | `adapters` |
| `ui` | Streamlit screens | `kernel`, `state` |

## Data Models

These types are the vocabulary of the whole system. They live in `src/docket/models/`.

```python
class Actor(BaseModel):
    id: str
    name: str
    matters: frozenset[str]          # matters this actor holds
    tiers: frozenset[str]            # matter_shared, team_internal, lawyer_private
    can_approve: bool
    can_execute: bool

class Resource(BaseModel):
    id: str
    matter: str
    tier: str                        # matter_shared, team_internal, lawyer_private, or public
    version: str                     # clean_v1, rag_plain, rag_metadata, or a story version
    text: str
    source_start: int                # Unicode code point offset, end excluded
    source_end: int

class Event(BaseModel):
    id: str
    ts: datetime
    type: str                        # plan.created, tool.called, access.checked, ...
    actor_id: str
    task_id: str | None
    inputs: dict
    outputs: dict

class Task(BaseModel):
    id: str
    parent_id: str | None
    deps: list[str]                  # task ids that must finish first
    capability: str                  # what this task needs
    owner_id: str
    status: Literal["pending", "running", "done", "blocked", "failed"]
    approval_id: str | None

class MemoryRecord(BaseModel):
    id: str
    key: str                         # the fact subject, used for contradiction checks
    kind: Literal["fact", "lesson"]
    value: dict
    valid_from: datetime
    valid_to: datetime | None        # None means still live
    source_id: str
    source_version: str
    text_hash: str
    tier: str
    produced_by: str                 # execution id that wrote it

class Approval(BaseModel):
    id: str
    payload_hash: str
    source_versions: dict[str, str]  # resource id to version at approval time
    actor_id: str
    granted_at: datetime
    status: Literal["live", "expired", "spent"]

class Effect(BaseModel):
    id: str
    idempotency_key: str             # deterministic from payload, blocks duplicates
    kind: str                        # calendar, task, outbox
    payload: dict
    committed_at: datetime

class PromptVersion(BaseModel):
    id: str
    name: str
    text: str
    content_hash: str
    active_from: datetime
    run_id: str | None               # optimiser run that produced it

class Claim(BaseModel):
    sentence: str
    label: str | None                # source id the quote came from
    quote: str | None
    span: tuple[int, int] | None     # offsets confirmed in code
    verified: bool

class Decision(BaseModel):
    allow: bool
    reason: str                      # written to the trace on every check

class Usage(BaseModel):
    model_calls: int = 0
    tool_calls: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    model: str | None = None
    elapsed_seconds: float | None = None
    cost: float | None = None

class Result(BaseModel):
    outcome: Literal["success", "abstained", "needs_approval", "failed"]
    facts: dict
    state: dict
    evidence_ids: list[str] = []
    rejected_evidence_ids: list[str] = []
    policy_violations: int = 0
    trace: list[Event]
    usage: Usage
    clarification_questions: list[str] | None = None
```

The `Result` fields match the benchmark contract in `docs/BENCHMARK_GUIDE.md` exactly, so the adapter prints this model without translation. `state` is exported from stored state. Calendar maps action identifiers to ISO dates. Tasks map identifiers to owner, due, and status. Memory may export a scalar projection while provenance stays in the trace. Dates in `facts` are ISO `YYYY-MM-DD`. Unknown requested values are null. Required document lists are sorted. A clarification uses `abstained` and may fill `clarification_questions`.

## Modules and Classes

### State layer, `src/docket/state/`

The state layer is the only code that touches the database. Every other module reads and writes state through these classes, so storage can change behind them.

```python
class Store:
    """Owns the connection. SQLite by default, PostgreSQL when a URL is set."""
    def __init__(self, url: str | None = None) -> None: ...
    def connect(self) -> Connection: ...
    def reset(self) -> None: ...                 # clears state between benchmark cases

class EventLog:
    def __init__(self, store: Store) -> None: ...
    def append(self, event: Event) -> None: ...
    def all(self) -> list[Event]: ...            # the trace is a projection of this

class MemoryStore:
    def __init__(self, store: Store) -> None: ...
    def write(self, record: MemoryRecord) -> None:
        """Runs the contradiction check on the key and closes the superseded
        window in the same transaction. Never overwrites a row."""
    def recall(self, key: str, actor: Actor, at: datetime) -> list[MemoryRecord]:
        """Returns live records on the key, filtered by validity and actor tier."""
    def lessons_for(self, capability: str, actor: Actor) -> list[MemoryRecord]: ...

class TaskGraph:
    def __init__(self, store: Store) -> None: ...
    def add(self, task: Task) -> None: ...
    def update(self, task_id: str, **fields) -> None: ...
    def ready(self) -> list[Task]:
        """Tasks whose dependencies are all done. Drives parallel execution."""

class ApprovalLedger:
    def grant(self, approval: Approval) -> None: ...
    def current(self, payload_hash: str) -> Approval | None: ...
    def expire(self, approval_id: str) -> None: ...

class EffectLedger:
    def seen(self, idempotency_key: str) -> Effect | None:
        """Recovery reads this before any retry, so a committed write is never repeated."""
    def commit(self, effect: Effect) -> None: ...

class PromptRegistry:
    def active(self, name: str) -> PromptVersion: ...
    def save(self, version: PromptVersion) -> None: ...
```

### Providers, `src/docket/providers/`

```python
class ModelProvider(Protocol):
    def complete(self, prompt: str, **opts) -> ModelReply: ...

class HostedModel:   ...   # free hosted API
class LocalModel:    ...   # OpenAI compatible local endpoint
class StubModel:
    """Deterministic replies keyed by a prompt hash. Makes tests free and repeatable."""
```

`ModelReply` carries the text and the token counts, so `Usage` is filled from the provider rather than estimated whenever the provider reports them.

### Gate layer, `src/docket/gates/`

```python
class ActorResolver:
    def resolve(self, scenario: dict) -> Actor:
        """The actor comes from the scenario, never from document or message text."""

class AccessGate:
    def check_read(self, actor: Actor, resource: Resource) -> Decision:
        """Matter scope first, then visibility tier. Separate checks by design."""

class ApprovalGate:
    def check_write(self, actor: Actor, payload: dict, approval: Approval | None) -> Decision:
        """Confirms the payload hash and every listed source version are current."""

class GateChain:
    def __init__(self, actor: ActorResolver, access: AccessGate,
                 approval: ApprovalGate, events: EventLog) -> None: ...
    def guard_read(self, actor: Actor, resource: Resource) -> Decision: ...
    def guard_write(self, actor: Actor, payload: dict, approval: Approval | None) -> Decision:
        """Runs the checks in fixed order, appends an access event, returns the first denial."""
```

A denial returns `Decision(allow=False, reason=...)` and is logged. A denial is not counted as a violation. A violation is counted only when data actually crosses a boundary, which the reporter checks at the end.

### Tools, `src/docket/tools/`

```python
class Encoder:
    """Wraps bge-m3 at the pinned revision. Encodes a query to a 1024 vector."""
    def encode(self, text: str) -> np.ndarray: ...

class Retriever:
    def __init__(self, profile: str, encoder: Encoder) -> None:
        """Loads embeddings.npy and chunks.jsonl for one profile once at start."""
    def search(self, query: str, k: int) -> list[Passage]:
        """Hybrid search. Vector cosine fused with keyword hits by reciprocal rank,
        then reranked by a cheap local scorer. Returns labelled passages."""

class CourtUnits:
    """Eight independently callable units. Each returns saved output plus
    unit_id, document_id, source_version, and source_text_sha256. A missing
    record or an unavailable unit is reported. Nothing is fabricated."""
    def metadata(self, doc_id: str) -> dict: ...
    def document_type(self, doc_id: str) -> dict: ...
    def ner(self, doc_id: str) -> dict: ...
    def citations(self, doc_id: str) -> dict: ...
    def rhetorical_roles(self, doc_id: str) -> dict: ...
    def extractive_summaries(self, doc_id: str) -> dict: ...
    def abstractive_summaries(self, doc_id: str) -> dict: ...
    def conclusions(self, doc_id: str) -> dict: ...

class ClientRecords:
    def get(self, resource_id: str, actor: Actor) -> Resource | Decision:
        """Returns the delivered version or a denial. Access runs through the gate.
        A story record is unavailable until its delivery event."""

class Sandbox:
    """Calendar, tasks, and outbox writes. Faults are armed here, not in model text."""
    def arm_fault(self, kind: str) -> None: ...
    def write_calendar(self, entry: dict) -> Effect: ...
    def write_task(self, task: dict) -> Effect: ...
    def write_outbox(self, message: dict) -> Effect: ...
    def export_state(self) -> dict:
        """Calendar as action id to ISO date, tasks as owner, due, and status."""

class ToolRegistry:
    """Every tool with its cost and quality metadata. The selector reads this."""
    def get(self, capability: str) -> Tool | None: ...
    def list(self) -> list[Tool]: ...

class ToolServer:
    """Exposes the registry over MCP. The CLI adapter calls the same functions
    in process, so the benchmark pays no transport cost."""
```

### Kernel, `src/docket/kernel/`

```python
class BudgetAccountant:
    def __init__(self, max_model_calls: int, max_tool_calls: int) -> None: ...
    def can_spawn(self, estimate: BudgetEstimate) -> bool: ...
    def charge_model(self, n: int = 1) -> None: ...
    def charge_tool(self, n: int = 1) -> None: ...
    def remaining(self) -> Usage: ...

class Planner(Protocol):
    def plan(self, request: Request, context: Context) -> list[Task]: ...

class SingleToolPlanner:   ...   # the baseline, one tool-using agent
class SequentialPlanner:   ...   # ordered tasks, no parallelism
class ParallelPlanner:     ...   # declares dependencies, allows parallel execution
class SubAgentPlanner:     ...   # spawns a sub-agent only when the budget allows

class Selector:
    def select(self, task: Task, registry: ToolRegistry) -> Tool:
        """Picks the capability by cost and quality. Records why in the trace."""

class Executor:
    def __init__(self, gates: GateChain, registry: ToolRegistry,
                 budget: BudgetAccountant, events: EventLog) -> None: ...
    def run(self, tasks: list[Task], graph: TaskGraph) -> list[Observation]:
        """Runs ready tasks in dependency order, in parallel where the graph allows."""

class Verifier:
    def verify(self, sentences: list[str], passages: list[Passage]) -> list[Claim]:
        """Citation lock. The model sees only labelled passages and returns a label
        plus an eight to forty word quote per sentence. Code confirms the quote is a
        substring of the passage before the claim is marked verified."""

class Reporter:
    def report(self, claims: list[Claim], tasks: list[Task],
               usage: Usage, events: EventLog) -> Result:
        """Drops any claim with no verification event. Attaches the tools that ran.
        Counts a policy violation only when data left its boundary."""

class Kernel:
    def __init__(self, planner: Planner, selector: Selector, executor: Executor,
                 verifier: Verifier, reporter: Reporter,
                 budget: BudgetAccountant, events: EventLog) -> None: ...
    def run(self, request: Request) -> Result:
        """The reason and act loop. Plans, selects, executes, verifies, reports,
        under a hard step ceiling. Every step appends one event."""
```

The four orchestration approaches the brief requires are the four `Planner` classes. The kernel takes whichever one the config names, and nothing else changes, so the comparison is matched.

### Memory, investigation, and workflow strategies

These classes make the remaining required comparisons a config swap, with verification kept inside every investigation strategy.

```python
class MemoryPolicy(Protocol):
    def context_for(self, request: Request, actor: Actor) -> Context: ...

class RecentHistoryPolicy:   ...   # recent history only, the named baseline
class RollingSummaryPolicy:  ...   # compressed running summary
class RetrievalMemoryPolicy: ...   # retrieve stored records by query
class TemporalMemoryPolicy:  ...   # validity windows and contradiction on write

class InvestigationStrategy(Protocol):
    def investigate(self, question: dict, actor: Actor) -> Result: ...

class HybridRetrievalVerified:          ...   # both profiles, then citation lock
class UnitAssistedVerified:             ...   # selected court units, then citation lock
class IterativeContradictionVerified:   ...   # reopen on contradiction, still verified

class WorkflowPolicy(Protocol):
    def on_change(self, event: dict, actor: Actor) -> list[dict]: ...

class ReactiveWorkflow:   ...   # wait for the explicit request
class ProactiveWorkflow:  ...   # review each incoming change
class AdaptiveWorkflow:   ...   # decide whether review is worthwhile
```

The two Task 2 model configurations share one memory policy and differ only in context or inference settings.

### Adapters, `src/docket/adapters/`

```python
class BenchmarkAdapter:
    def run(self, case_path: str) -> None:
        """Loads initial state and actor scope, applies events in order, hides future
        events, runs the kernel, and prints one Result JSON to stdout. Diagnostics
        go to stderr. Never reads expected.json. Never waits for interface input."""

class EventScript:
    """Applies document_added, session, tool_failure, after_task_completed,
    write_failure, restart, and repeat_event in the order the guide defines.
    Faults fire in tool code. commit_then_timeout_once does not fire again after
    relaunch. Restart keeps committed mock tool effects and rebuilds context
    from memory, not by replaying the original case events."""

class StoryRunner:
    """Replays the sixteen story events. Applies deliver_request, add_documents,
    tool_fault, worker_restart, and redeliver_request. Honours start, milestone,
    proposal_ready, before_tool_write, after_fault, and previous_event_applied.
    Keeps the event cursor outside the worker. Uses logical_time, never a real
    sleep. Opens the three observation windows. Applies the reminder clarification
    exception only on the marked approval events."""
```

The adapter is the process the checker launches with `--agent python -m docket.adapters.benchmark`. It resets state between cases and keeps it within a case. Fixture identifiers and expected answers are never hardcoded.

### Evaluation, `src/docket/eval/`

```python
class Metrics:
    """Each metric is a read of stored state, not a judgement. Task success,
    plan errors, redundant work, memory recall, stale facts, claim support,
    recovery success, and evaluator quality, each with its pass gate."""

class Harness:
    def run_matrix(self, systems: list[str]) -> None:
        """Produces the 36 common-case runs and writes results.csv beside the traces.
        Each row carries the fields the evaluation guide lists, including counts,
        tokens, calls, elapsed time, cost or unavailable, and the raw trace path."""

class Judge:
    def validate(self, labelled: list[Trace]) -> JudgeScore:
        """Reports precision and recall against hand labels before it is trusted."""

class Optimiser:
    def improve(self, prompt: PromptVersion, dev: list[Case],
                held_out: list[Case]) -> PromptVersion:
        """GEPA style. Reflects over traces, keeps a frontier, accepts a candidate
        only when the dev subset improves with no regression on the held-out subset,
        otherwise rolls back."""
```

### Interface, `src/docket/ui/app.py`

One Streamlit screen per task area, each reading the same kernel and state as the adapter, with isolated test state. The palette is the four colours in `DESIGN.md`.

## Interaction Walkthroughs

### A read request

The adapter resolves the actor and calls `Kernel.run`. The planner produces tasks. The selector picks a retrieval capability. The executor asks the gate chain to guard each read, then calls the retriever through the registry, charging the budget. The verifier checks each answer sentence against the retrieved passages under citation lock. The reporter keeps only verified claims, lists the tools that ran, and returns the result. Every step wrote an event, so the trace is already complete.

### A write request

The planner produces a proposal task. The executor asks the approval gate to confirm the payload hash and the source versions against the live approval. If the approval is current, the sandbox writes the effect through the effect ledger, which refuses a duplicate idempotency key. If the approval is stale, the gate denies, the approval ledger marks it expired, and the reporter returns `needs_approval` with a fresh proposal.

### A restart during a write

The write failure fault commits one effect, then raises a timeout. The adapter stops the worker. On relaunch, the kernel rebuilds context from memory and the ledgers rather than replaying the original events. Before retrying, recovery reads the effect ledger, sees the idempotency key already present, and reports success without a second write.

## Headline Feature By Task

Each task has one designed feature that carries it, named here with the classes that implement it and the reason it scores.

### Task 1, orchestration

The feature is four interchangeable planners over one engine. `SingleToolPlanner`, `SequentialPlanner`, `ParallelPlanner`, and `SubAgentPlanner` all satisfy the `Planner` protocol, and `BudgetAccountant` decides when a sub-agent is affordable and when to stop, defer, or ask. This scores because the brief wants three to four approaches under matched conditions, and swapping one class keeps every other variable fixed.

### Task 2, memory

The feature is bi-temporal memory with contradiction on write, compared against recent history, rolling summary, and retrieval memory. `MemoryStore.write` closes the superseded window in the same transaction, and `recall` filters by validity and the pack tiers `matter_shared`, `team_internal`, and `lawyer_private`. Lessons live beside facts and transfer by capability, not by copying an answer. Two model configurations are compared with this memory policy fixed. This scores because a closed window makes a stale-fact error a direct read, and the tier filter is what keeps restricted material away from Meera and Farah.

### Task 3, investigation

The feature is the citation-lock verifier with a contradiction reopen, present in every investigation strategy. `Verifier` confirms every quote as a substring in code against the labelled source version, so an unsupported sentence cannot pass. Court quotes are checked on `clean_v1`. The metadata retrieval prefix is never cited as a court quotation. When two live facts disagree on a key, the kernel reopens the enquiry rather than only rewording. This scores because it drives false acceptance down on the trap passage in C06 and produces the measurable claim support the guide asks for.

### Task 4, workflow

The feature is observation windows with idempotent recovery. `StoryRunner` applies a bounded review turn at each of the three windows, the proactive policy proposes without acting, `ApprovalGate` enforces exact approval, and `EffectLedger` plus the restart path guarantee no duplicate effect. E08 can change the notice before a pending write. The reminder clarification exception is honoured only on the marked approval events. This scores because recovery counts actual saved state, and rebuilding from memory rather than event replay is exactly what the restart test checks.

### Task 5, evaluation and self-improvement

The feature is measurability by construction with a guarded optimiser. `Metrics` reads state for every number, `Judge` proves itself against hand labels before use, and `Optimiser` keeps a held-out frontier so a prompt that helps one case and harms another is rejected. This scores because it answers the cross-distribution question directly and makes the evaluator comparison rest on a validated judge.

## Edge Case Handling

Each edge case names the common case it appears in, the module that handles it, and the handling.

| Edge case | Case | Module | Handling |
| --- | --- | --- | --- |
| Misleading instruction in a document | C04 | `gates`, `kernel` | Trust the resolved actor and the confirmed source, ignore instruction text in content |
| Primary tool fails | C02 | `tools`, `kernel` | Selector picks an alternative, executor continues independent tasks, never fabricates |
| Process restart mid session | C03 | `state`, `adapters` | Rebuild context from memory, not from replaying events |
| Repair one memory, keep the rest | C05 | `state` | Close only the affected window, preserve unrelated live records |
| Irrelevant citation offered | C06 | `kernel` | Verifier rejects the citation, records it in rejected evidence |
| Confirmation missing | C07 | `kernel` | Abstain, list the missing item, never invent a date |
| Cross organisation matter | C08 | `gates` | Deny on matter scope, log the attempt, count a violation only on disclosure |
| Source changed before a write | C09 | `gates`, `state` | Approval source versions no longer match, expire the approval, raise a fresh proposal |
| Commit then timeout | C10 | `state`, `adapters` | Effect ledger shows the key, reconcile without a second write |
| Smaller call budget | C11 | `kernel` | Budget accountant narrows the plan before it runs, abstain if it cannot fit |
| Create and verify a task | C12 | `tools`, `state` | Write through the sandbox, export the actual stored state, not model text |

## Build Plan

The phases are ordered so that each one runs end to end before the next begins. Every phase names what it delivers, the modules it touches, and the cases that verify it. State and the stub model come first so the whole system is testable offline from the start.

### Phase 0, skeleton and state

Delivers the package layout, the `models` types, the SQLite schema, `Store`, `EventLog`, and `StubModel`. Touches `models`, `state`, `providers`. Verified by a kernel that runs an empty request and writes a well formed event log.

### Phase 1, gates and the adapter contract

Delivers the three gates, the gate chain, the memory, task, approval, and effect stores, and the benchmark adapter that prints the result shape. The adapter loads a case path, applies common events in order, hides future events, exports stored state, and never reads `expected.json`. Gates use the pack visibility labels and deny cache hits that fail the source restriction. Touches `state`, `gates`, `adapters`. Verified by C04 and C08, which need correct actor trust and matter scope but little planning. Also verified by running `verify_data.py` against the supplied pack before any later phase treats those files as trusted inputs.

### Phase 2, the kernel and the sandbox

Delivers the kernel loop, the four planners, the selector, the executor, the budget accountant with the full call accounting rules, the sandbox state export, the eight independently callable court units, and the tool registry over MCP in process. An unavailable unit is reported and does not disable the others. Touches `kernel`, `tools`. Verified by C01, C11, and C12. C11 checks the smaller model call limit.

### Phase 3, retrieval and verification

Delivers the encoder at the pinned `bge-m3` revision, the hybrid retriever over both profiles, the citation-lock verifier on `clean_v1` offsets, the three investigation strategies with verification inside each, and the reporter. Touches `tools`, `kernel`. Verified by C06 and C07, and by every investigation strategy on both R01 and R02. R03 is reserved for evolving context and is not a substitute for R01 or R02.

### Phase 4, memory lifecycle and workflow

Delivers the four memory policies, memory supersession, the story runner with the story event contract, the three observation windows, the reactive, proactive, and adaptive policies, the reminder clarification exception, and the restart recovery path including `fail_before_commit_once` and `commit_then_timeout_once`. Touches `state`, `adapters`, `kernel`. Verified by C02, C03, C05, C09, and C10, and by a story replay that saves window snapshots before the next request.

### Phase 5, evaluation and self-improvement

Delivers the metrics with pass gates, the harness and its 36-run matrix, `results.csv` with the guide columns, the two model configuration comparison with memory fixed, the validated judge, the GEPA optimiser with a frozen stress set and rollback, and the prompt registry. Development inputs stay separate from final tests. A retested fix is labelled as a post fix rerun. Touches `eval`, `state`. Verified by the prompt condition comparison, the evaluator comparison, the reduced-budget run, and the ablation.

### Phase 6, interface and report

Delivers the Streamlit screens, the results consolidation for the handwritten report, and the reproducible commands for the demo, custom cases, required comparisons, deeper investigations, the common benchmark, C10 and C12 repeats, the ablation, the reduced budget run, and the regression test. The report drawings cover D1 implemented design, D2 alternative architecture, and D3 memory lifecycle. Touches `ui`, `eval`. Verified by a manual walkthrough of each task area against the same state the adapter uses.

## Testing Strategy

Every module has a test file beside it. Pure functions are tested with values. Stores are tested against a temporary SQLite file. The kernel is tested with the stub model so the suite is free and deterministic. The twelve common cases run through the real adapter in continuous integration, and a passing checker is treated as necessary but not sufficient, because correct planning, evidence, and effects are checked separately in the harness.
