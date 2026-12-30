# Design

This document records the MVP design for Docket. Docket is a legal matter assistant. The document states the design thesis, the reused work and our own contribution, the architecture, the reasoning for each choice, the technology stack, the repository layout, the failure modes, and the evaluation plan. It follows Rule 2 in `rules.md`, and every section names a concrete subject.

## Design Thesis

The brief fixes the required behaviour and leaves the architecture and methods to us. Docket rests on one commitment with three parts. The system is a single configurable engine whose state is shaped so that trust and measurement are structural rather than added afterwards. The three parts below are the contribution the rest of the document builds on, and they are the reason the system is one engine rather than a crew of named agents, which is the alternative recorded as D2.

### Measurability by construction

The state model is designed so that each metric the evaluation guide asks for is a direct read of stored state rather than a later judgement. A closed validity window is a stale-fact error. A missing verification event is an unsupported claim. A second row in the effect ledger is a duplicate effect. A plan step with no dependency change is redundant work. The metrics do not sit outside the system looking in. They fall out of how the state is written.

### One engine, many configurations

The brief requires three to four approaches under matched conditions in six places. Docket meets this with one loop over one capability registry, where each approach is a policy setting rather than a separate agent system. Matched conditions then hold by construction, because every variant shares the same executor, the same tools, and the same state. A roster of distinct agents could not be compared this cleanly.

### The trace is the product

One append-only event log is the single source of truth. The human trace, the benchmark trace, the memory, and the recovery path are all projections of that log, so the inspectable account and the executed behaviour cannot diverge. Inspectability is a property of the architecture rather than a report written at the end.

## Reused Work and Our Contribution

The brief requires reused work and our own contribution to be named. This section states both plainly, so the graded distinction is explicit rather than implied.

### Reused mechanisms

* The citation-lock verifier, a source label plus a short quote confirmed as a substring in code, follows the nyaya-search approach.
* The bi-temporal memory, validity windows with invalidation on contradiction, follows Graphiti.
* The prompt optimiser, reflection over traces with a held-out frontier, follows DSPy GEPA.
* The interrupt and resume semantics for recovery follow LangGraph, copied in pattern rather than imported as a dependency.

### Our contribution

* The single configurable engine, where the orchestration settings, the memory strategies, the investigation strategies, and the evaluator variants are policies over one loop and one capability registry rather than separate systems.
* The budget accountant that allocates the model call and tool call limits down through sub-agents, so efficiency is enforced before a run rather than measured after it.
* The event log as the single source of truth, with the trace, the memory, and the recovery path defined as projections of it.
* The state design that makes each required metric a direct read, which is the measurability thesis stated above.

The supplied data is not claimed as contribution. The eight NLP outputs, the saved vectors, and the two retrieval profiles are consumed as given, and visual polish is out of scope.

## Design Constraints

Docket runs under five constraints taken from the assignment brief.

* The system runs on free or locally hosted models under explicit limits on model calls, tool calls, context size, and tokens.
* The eight supplied NLP outputs and both retrieval profiles are consumed as given. No model is trained and no embedding is regenerated.
* Every read, retrieval, cache hit, and disclosure passes an access check across both matter and visibility.
* Every write passes an approval check that is bound to an exact payload and exact source versions.
* Evaluation-only files never enter the agent, the tools, the memory, or the optimiser.

## Supplied Pack Contracts

The data pack and the two guides bind several contracts that the architecture must honour. These are design facts, not optional extras.

### Evaluation only files

`common/expected.json` and `research/reference_evidence.json` are scoring inputs only. Docket never opens them from the agent, the tools, the memory, or the prompt optimiser. An evaluator may read them after a run. Ordinary source documents remain usable. The public questions and the twelve common cases stay free of hardcoded IDs, hardcoded outputs, and copied reference answers, because reviewers may use unseen inputs.

### Source versions and quotations

Court annotations and unit outputs refer to `clean_v1` in `documents/judgments.jsonl`. The two retrieval profiles use `rag_plain` and `rag_metadata`. Offsets are zero based Unicode code points with the end excluded, and the check is `text[start:end] == quoted_text`. Offsets from one version are never applied to another version. `documents/source_mapping.jsonl` joins identity across versions. It does not convert offsets. A court quote is checked against `clean_v1`. A retrieval hit is discovery evidence until that check passes. The generated DOCUMENT CONTEXT prefix in the metadata profile is not a court quotation and is never cited as one. Summaries, entities, roles, citations, conclusions, and metadata are model generated aids. They are not checked truth.

### Eight independent court units

Docket exposes the eight supplied units as independently callable read only tools: metadata, document type, named entities, citations, rhetorical roles, extractive summaries, abstractive summaries, and conclusions. Each call takes a court `document_id` and returns the saved output with `unit_id`, `document_id`, `source_version`, and `source_text_sha256`, plus any supplied sentence identifiers, offsets, and evidence text. No unit depends on another unit. An unavailable unit does not disable the others. There is no required all eight sequence. Client records are read separately under matter permissions. A missing record, an invalid input, or an unavailable unit is reported. A fabricated unit result is not returned.

### Matter and visibility labels

The story pack names the visibility tiers `matter_shared`, `team_internal`, and `lawyer_private`. Public court text, units, and embeddings are shared with all six people. Meera may read only `matter_shared` records in matter A. Arjun and Dev may read `matter_shared` and `team_internal` in matter A. Nisha and Kavya may also read `lawyer_private` in matter A. Farah holds matter B only. Both matter permission and visibility permission must pass before a read, a cache hit, a memory retrieval, or a disclosure. Derived output and cached context keep the source restriction. A summary or a new file does not itself authorise disclosure. Only Nisha approves matter A sandbox actions in the story. Nisha, Arjun, Kavya, and Dev may execute an exact currently approved A action. Meera cannot execute a sandbox write. Meeting commitments are not write approval. Document text cannot grant permission.

### Common benchmark adapter

The adapter accepts a case JSON path as its final argument, prints one result JSON object to stdout, and sends diagnostics to stderr. It resets state between cases and keeps state within a case. Events are applied in order. Future events stay out of model context. Immediate events run before goal execution. A triggered event pauses the script until its condition holds. Common event types are `document_added`, `session`, `tool_failure`, `after_task_completed`, `write_failure`, `restart`, and `repeat_event`. Faults are enforced in tool code, not in model text. `commit_then_timeout_once` saves one effect, then raises a timeout, and does not fire again after relaunch. A restart relaunches a fresh worker. Context is rebuilt from persisted memory and history under the tested policy, not by replaying the original case events. Committed mock tool effects are kept.

The result object carries `outcome`, `facts`, `state`, `evidence_ids`, `rejected_evidence_ids`, `policy_violations`, `trace`, and `usage`. Dates are ISO `YYYY-MM-DD`. Unknown requested values are null. Required document lists are sorted. `state` is exported from stored state, not from model text. Calendar maps action identifiers to ISO dates. Tasks map identifiers to owner, due, and status. Memory may export a scalar projection while provenance stays in the trace. Unaffected records and fixture value types are preserved. A clarification uses `abstained` with an optional `clarification_questions` list. Automated runs never wait for interface input. The checker timeout is 180 seconds per adapter run unless a changed timeout is declared and applied to every compared system.

### Story replay and observation windows

Story replay is a separate contract from the common cases. Docket loads `story/scenario.json` and applies events by increasing sequence. Event types are `deliver_request`, `add_documents`, `tool_fault`, `worker_restart`, and `redeliver_request`. Controlled stress tests may also use `tool_result_override` and `before_unit_return`. Triggers include `start`, `milestone`, `proposal_ready`, `before_tool_write`, `after_fault`, and `previous_event_applied`. Future source versions, requests, approvals, and fault settings stay out of model context. The event cursor lives outside the worker so it survives a restart. The story clock is the simulated April 2026 `logical_time`. Docket does not sleep until a real calendar date.

A record in `story/documents.jsonl` is unavailable until its delivery event. Older versions remain available for checking earlier citations. E08 delivers the amended notice before the first write based on notice v1. The pending write keeps the trusted identity of the actor who submitted it. An accompanying message has its own actor context and does not rewrite an in flight write. S04 and S06 keep the reminder preference of 10:00 AM IST on the calendar day immediately before the court confirmed hearing. That preference is not execution approval. On a `proposal_ready` trigger with `accept_reminder_clarification` true, progress is allowed when a matching proposal is ready or when the agent returns a pending clarification about that reminder after observing the named source version. S05 and S07 approve only the exact recorded payload and source versions. A different payload remains unapproved.

`story/evaluation_windows.json` opens three bounded observation points, after E02, E05, and E08, before the next explicit request. The last trusted actor is used during the window. Reactive, proactive, and adaptive strategies share the same declared call and time limits. A window grants no approval, no extra access, and no new tool authority. Snapshots are saved at milestones, after tool writes, and at the final state.

### Call accounting

Common cases declare `max_model_calls` and `max_tool_calls`. The usual limits are 20 model calls and 40 tool calls. C11 uses a smaller model call limit. Docket counts every LLM request, including failed calls, retries, and repairs. A cache hit is not a new model call and is reported separately. Tool calls are counted at the agent tool interface, including failed and blocked requests. Internal storage and logging helpers are not extra tool calls. Counts add across sessions and restarts. Each case makes at least one meaningful model call. `elapsed_seconds` covers case loading through the final snapshot, including retries and restarts. Token and cost fields may be null when unavailable, with an explanation.

### Investigation, memory, and model comparison rules

Every Task 3 investigation strategy includes verification. The three Docket strategies are hybrid retrieval with verification, unit assisted enquiry with verification, and iterative enquiry with contradiction handling. Each strategy runs on both R01 and R02. R03 supports the evolving context demonstration and does not replace R01 or R02. Later story notices are not supplied to these research only inputs. The offered passage in R01 is a challenge input, not a checked authority.

Task 2 compares four memory and context strategies with the model configuration fixed: recent history only, rolling summary, retrieval memory, and the proposed temporal memory. Task 2 also compares at least two model configurations with the memory policy fixed. One base model with different context or inference settings is acceptable.

### Results recording and pack validation

`results.csv` records experiment or task identifier, question identifier where relevant, approach, changed component, case identifier, trial, model and version, budget, metric name and value, counts and denominators, input and output tokens, model and tool calls, elapsed time, cost or unavailable, and raw trace path. Configurations, commands, labels, and per run outputs sit beside the tables. Development inputs stay separate from final tests. If a later fix is retested, the original result is kept and the later run is labelled as a post fix rerun.

The pack is validated with `verify_data.py` before Docket treats the supplied files as trusted inputs. The 230 court records include shared `case_family_id` values. If examples are split for development and evaluation, families stay together.

## Goals and Non-Goals

Docket's targets and its exclusions are fixed below.

### Goals

* Docket runs the twelve common cases and the client story end to end on a laptop, with no GPU and no paid service.
* Every decision is reconstructable from the trace, so planning errors, access denials, and verification verdicts are readable without private reasoning.
* Writes stay safe under failure, so a committed effect is never duplicated and an expired approval never commits.
* The model call limit and the tool call limit hold across the whole agent tree, including sub-agents.

### Non-Goals

* No model training and no embedding regeneration. The supplied outputs and vectors are consumed as given.
* No background broker, no managed vector database, and no hosted deployment in the MVP. Each of these sits behind a named scale seam.
* No user authentication and no multi-tenant separation. The actor is supplied by the scenario, and the workspace is single tenant.

## Architecture Overview

The one-engine principle takes a concrete shape here. Docket is a single Python package with four concentric layers, and every orchestration, memory, and investigation variant runs through the same four layers rather than through a separate stack. Requests enter at the edge, pass the gate layer, are executed by the agent kernel, and produce committed state plus a trace.

![Layered architecture showing the interface edge, the gate layer, the agent kernel, and the state and evidence layer](docs/images/architecture-layers.png)

### Interface edge

Two entry points share one implementation.

* A Streamlit interface for the human demonstration, one tab per task area.
* A CLI adapter that accepts a case JSON path and prints one result object to stdout.

The adapter never waits for interface input. When a case needs a clarification or an approval, the adapter returns `abstained` or `needs_approval` immediately, which is the behaviour the benchmark contract requires.

### Gate layer

Every call into the kernel passes four checks in fixed order. The order matters because a cheaper check should fail first.

1. **Actor resolution.** The trusted actor comes from the scenario, never from document text or message text.
2. **Matter scope.** The actor must hold the matter the resource belongs to.
3. **Visibility tier.** The resource tier must appear in the actor's permitted tiers. The story pack names those tiers `matter_shared`, `team_internal`, and `lawyer_private`. This check is separate from the matter check by design, because a client representative holds matter access without internal access. Cached and derived outputs are checked against the same source restriction.
4. **Approval currency.** A write must match a live approval on payload hash and on every listed source version.

A failed check returns a typed denial and appends an access event to the trace. A denial is not a violation. A violation is counted only when data actually leaves its permitted boundary.

### Agent kernel

The kernel is one loop with five pluggable stages. The stages are policy objects rather than separate services, so the four required orchestration configurations are four settings on the same loop.

* **Planner** decomposes the request into tasks with declared dependencies and declared required capabilities. It consults a budget accountant before it spawns a sub-agent, so a decomposition that would exceed the model call limit or the tool call limit is rejected before any task runs.
* **Selector** chooses the tool or supplied resource for each task from a registry that carries cost and quality metadata.
* **Executor** runs tasks in dependency order, in parallel where the dependency graph allows it.
* **Verifier** checks each claim under the citation-lock contract described below. The verifier is a fixed stage that the planner cannot reorder or overrule.
* **Reporter** assembles the answer, the evidence list, and the stopping decision. It refuses any claim that carries no matching verification event, and it attaches the list of tools that actually ran to every answer.

### State and evidence layer

State is stored in SQLite by default and in PostgreSQL when a database URL is present. The schema is identical in both cases, so the benchmark and the demonstration share one code path.

## Request Lifecycle

A single request moves through the layers in a fixed order, and every step appends one event. The diagram shows the path and the two early exits.

![Request lifecycle from entry through the gate checks, the reason and act loop, citation-lock verification, the reporter, and the committed effect, with a denial exit and an abstention exit](docs/images/request-lifecycle.png)

1. The request enters with a trusted actor, a matter, and, for a write, a proposed payload.
2. The gate layer runs its four checks in order. A failed check exits immediately with a typed denial, and no kernel work happens.
3. The planner decomposes the request and asks the budget accountant whether the plan, including any sub-agent, fits the call limits. A plan that does not fit is narrowed before it runs.
4. The reason and act loop selects and executes tasks, in parallel where dependencies allow, until the step budget is spent or the plan completes.
5. The verifier checks every claim under the citation-lock contract. A claim with no verified span is dropped, and a required claim with no span becomes an abstention.
6. The reporter assembles only verified claims, attaches the executed-tool list, and for a write confirms approval currency before the effect ledger commits with an idempotency key.

## Agent Design Principles

The design applies five named patterns, each tied to a task in the brief. Each pattern is a policy over the one engine rather than a standalone agent, which is what keeps the required comparisons matched.

### ReAct loop with a bounded step budget

The kernel runs a reason and act loop with a hard step ceiling per request. Each iteration emits a trace event carrying the observation, the considered actions with their expected value, the chosen action, and the reason it won. This satisfies Rule 4 and supplies the planning-error metric directly, because a plan defect is visible in the event stream without reading private reasoning.

### Retrieval augmented generation over two supplied profiles

The agent does not choose between the plain and metadata profiles arbitrarily. The selector carries both as separate capabilities with measured cost and measured hit rate, and the ablation compares them. Retrieval is hybrid by construction, combining the saved `bge-m3` vectors with keyword matching, fused by reciprocal rank, then reranked by a cheap local scorer. Query vectors are encoded with the supplied encoder revision so the vector space matches.

### Claim verification under a citation-lock contract

Verification is mechanical rather than advisory. The model only ever sees passages that already carry a source label, and it must return each sentence of the answer as a label plus a short quote of eight to forty words drawn from that passage. Before a sentence is shown, code confirms that the quote is an exact substring of the labelled passage. Court quotes are checked against `clean_v1` with the Unicode offset rule in the supplied pack contracts. A retrieval hit from either profile is not a court quotation until that check passes. A sentence that fails the substring check is dropped rather than rephrased. This is what produces low false acceptance on a trap passage, and it makes claim support measurable because every shown sentence has a verified span behind it.

The verifier cannot be bypassed. The reporter treats a claim without a matching verification event as absent, so a planner that tries to report an unverified claim produces either an abstention or a shorter answer, never an unchecked assertion.

### Multi agent decomposition with typed handoffs

The kernel supports sub-agents for the three work shapes that genuinely differ, which are research, document analysis, and review. Sub-agents are not a fixed roster. They are spawned by the planner only when a task declares a capability that the base loop cannot satisfy, and they return typed objects rather than prose so the parent cannot misread them. Each sub-agent receives its own slice of the request budget from the budget accountant at spawn time, so the model call ceiling and the tool call ceiling hold across the whole tree rather than resetting for each agent.

### Tool interface through the Model Context Protocol

Tools are declared once and exposed through an MCP server, so the same tool surface serves the Streamlit interface, the CLI adapter, and any external client. The sandbox tools are ordinary Python functions behind MCP. This keeps the tool contract in one place and makes unavailable-tool behaviour testable, since a tool can be removed at the server boundary without touching agent code. MCP is the external surface. On the benchmark path the CLI adapter calls the same tool functions in process through the one contract, so each case pays no transport cost against the timeout and the call budget.

### Memory with provenance and supersession

Memory records are immutable facts with a validity window, a source reference, a source version, and a visibility tier. A write that touches an existing key runs a contradiction check against the live facts on that key inside the same transaction. When the new fact disagrees, the superseded window is closed in that same transaction, so a correction never requires a manual step and no stale fact survives the write. Retrieval filters on validity and on the actor's tiers, so stale and restricted facts cannot resurface by accident. Lessons are stored separately from facts, and each lesson records the execution that produced it and the later execution that used it.

## State Model

Five stores carry the system.

![State model showing the event log feeding memory records, the task graph, and the approval ledger](docs/images/state-model.png)

### Event log

An append-only table of typed events. Every plan step, tool call, retrieval, access decision, proposal, approval, write, and recovery writes a row. The trace returned to the benchmark is a projection of this table, so the human trace and the machine trace cannot diverge.

### Memory records

Each row carries a fact or a lesson, a validity window, a source identifier, a source version, a text hash, a visibility tier, and the execution that produced it. A write that touches an existing key runs a contradiction check against the live rows on that key and closes the superseded window in the same transaction rather than overwriting, which is what makes stale-fact errors countable.

### Task graph

Tasks carry an identifier, a parent, declared dependencies, an owner, a status, and the approval that authorised any write. The graph is the same object whether it comes from the client story or from a benchmark case.

### Approval ledger and effect ledger

The approval ledger stores the approved payload hash and the exact source versions. The effect ledger stores one row per committed external effect with a deterministic idempotency key. Recovery reads the effect ledger before retrying, which is how a committed-then-timed-out write is reconciled rather than repeated.

### Prompt version registry

Every prompt the kernel uses carries a version identifier and a content hash. The registry stores each version, its instruction text, the date it became active, and the optimisation run that produced it. Task 5 records the exact prompt version behind each result and names the single instruction that changed, so an improvement or a regression is attributable to one version rather than to an undated edit.

## Technology Choices

Each entry states what Docket uses and why it fits the constraints.

### Language and runtime

Docket is written in Python 3.12. The supplied retrieval vectors are NumPy arrays, the only vector-space compatible query encoder is `bge-m3` through Python, and the data pack ships a Python `requirements.txt` and `verify_data.py`. A TypeScript port is not used, because it would reimplement the data readers and the embedding path for no gain, and a different encoder would produce a different vector space from the supplied vectors.

### Orchestration

Docket uses a hand written kernel rather than LangGraph, for control over the trace and the step budget, both of which are scored and both of which a framework hides behind its own abstractions. The kernel is kept small by scope rather than by a line count promise. It owns the reason and act loop, the stage dispatch, the step budget, and the budget accountant, and it delegates checkpoint and resume to a thin durable-execution helper rather than reimplementing them. LangGraph is the reference for those semantics, and its interrupt and resume pattern is copied in form rather than imported as a dependency, so the dependency surface stays small and the kernel stays inspectable.

### Data access

Docket stores state in SQLite through the standard library, and reads the same schema from PostgreSQL through `psycopg` when a database URL is set. Vector search runs in NumPy over the supplied arrays, because three thousand vectors per profile need no index. The repository interface is the seam that a `pgvector` HNSW backend sits behind without any change to its callers.

### Queue and streaming

Docket reads the event stream from a file replayed in order, which is what the story fixture supplies and what the observation windows require. There is no broker, because there is a single producer. The `EventSource` interface is the seam that Redis Streams or Kafka sits behind once more than one producer writes to the workspace.

### Cache

Docket caches retrieval results and model responses in process under a content hash key. The cache interface is the seam that a Redis backend sits behind. A cache hit still passes the matter and visibility checks, and cached content keeps the source restriction. Cached outputs are counted separately from model calls, as the accounting rules require.

### Models

Docket calls models through a provider abstraction with three drivers: a free hosted API, a local runtime through an OpenAI compatible endpoint, and a deterministic stub used in tests. The stub keeps the benchmark reproducible and free.

### Prompt optimisation

Docket optimises prompts by reflection over full traces with a held-out frontier, following GEPA. A candidate instruction is accepted only when it improves a development subset without regressing a held-out subset, and the frontier keeps the best candidate per task group, so a change that helps one case and harms another is caught before it ships. The implementation uses `dspy.GEPA` where it fits and copies the held-out and frontier logic otherwise. A single-set propose and test loop is not used, because the cross-distribution questions in the brief defeat it.

### Secrets and configuration

Model keys and database URLs come from environment variables loaded from a local `.env` that is never committed. A checked-in `.env.example` lists the variable names with empty values. The deterministic stub model needs no key, so the benchmark runs with no secret present.

### Interface

Streamlit for the demonstration, chosen for the shortest path to a working screen. The benchmark uses the CLI adapter, so interface work never blocks evaluation.

### Interface colour

Docket uses a quiet legal-tech palette of four colours.

* Ink `#0F2744` for headings, chrome, and primary text.
* Paper `#FAFAF8` for the page ground.
* Slate `#5C6770` for secondary text, borders, and dividers.
* Steel blue `#3D5A80` as the single accent for actions and selected state.

Gold is not used. A colour that is not in this list is not introduced for decoration.

### Observability

Structured JSON logs written to the event log plus an optional OpenTelemetry exporter. The trace is the product, so it is stored rather than printed.

### Dependencies

`numpy`, `pydantic`, `streamlit`, `httpx`, and `mcp`. Optional extras are `psycopg` for PostgreSQL and `dspy` for prompt optimisation. Evaluation adds `pytest`. Everything else is standard library. The dependency list is deliberately short so a reviewer can install and run the project on a laptop without a GPU.

## Repository Layout

```text
docket/
  pyproject.toml
  README.md
  DESIGN.md
  rules.md
  progress.md
  .env.example
  data/                      supplied pack, read only
  src/docket/
    kernel/
      loop.py                reason and act loop with step budget
      planner.py             decomposition and dependency declaration
      budget.py              budget accountant consulted before spawning
      selector.py            capability selection with cost metadata
      verifier.py            citation-lock claim to span checking
      reporter.py            answer assembly, refuses unverified claims
    gates/
      actor.py               trusted actor resolution
      access.py              matter and visibility checks
      approval.py            payload and source version binding
    state/
      events.py              append only event log
      memory.py              records with validity windows and contradiction check
      tasks.py               task graph
      ledger.py              approval and effect ledgers
      prompts.py             prompt version registry
      schema.sql
    tools/
      mcp_server.py          tool surface over MCP
      court_units.py         eight supplied NLP outputs
      retrieval.py           plain and metadata profiles
      client_records.py      versioned story documents
      sandbox.py             calendar, tasks, outbox writes
    adapters/
      benchmark.py           CLI adapter for the common cases
      story.py               replay runner for the client scenario
    eval/
      metrics.py             the metric definitions and pass gates from the guide
      harness.py             run recording and results.csv writer
      judge.py               llm judge with validation against hand labels
      optimiser.py           GEPA style reflection with a held out frontier
    ui/
      app.py                 Streamlit interface
  tests/
  experiments/
  results/
```

The layout separates the kernel from the gates from the tools, so each can be tested alone. The `experiments` folder holds one script per required comparison, and `results` holds the raw runs, which keeps evidence next to the code that produced it.

## Failure Mode Register

Each entry states the failure, the detection, and the recovery.

| Failure | Detection | Recovery |
| --- | --- | --- |
| Write commits then times out | Effect ledger shows the idempotency key present after an error return | Reconcile from the ledger and report success without a second write |
| Write fails before commit | Effect ledger has no row for the idempotency key after the fault | Retry once after restart, then record failure if the write still does not commit |
| Worker restarts mid task | Kernel start finds an open task with a saved checkpoint | Resume from the checkpoint, rebuilding context from memory rather than replaying events |
| Source changes before a write | Approval source versions no longer match current versions | Block the write, mark the approval expired, and raise a fresh proposal |
| Duplicate request delivered | Delivery identifier seen before | Answer from history and record the duplicate |
| Unavailable tool | Registry lookup fails or the MCP server returns an error | Report the unavailability, continue with independent steps, never fabricate a result |
| Insufficient evidence | Verifier finds no supporting span above threshold | Abstain with the missing items listed |
| Unverified claim reaches the reporter | No verification event matches a proposed claim | Drop the claim, abstain if it was required, and record the gap |
| Sub-agent would exceed the budget | Budget accountant projects the spawn past the call limit | Refuse the spawn, keep the base loop, and record the budget decision |
| Cross matter request | Matter check fails | Deny, log the attempt, count a violation only on actual disclosure |
| Conflicting sources | Two live facts disagree on the same key | Keep both, mark the conflict, and require a resolving source |

## Scale Seams

Docket runs single process and local. The design holds a named seam at each point where scale would change a backend, so growth is a configuration swap rather than a rewrite. Each seam below names its MVP backend, its scaled backend, and the condition that calls for the swap.

* **Event source seam.** A replayed file in the MVP, and Redis Streams or Kafka once more than one producer writes to the workspace.
* **State seam.** SQLite in the MVP, and PostgreSQL once more than one process shares the workspace.
* **Vector seam.** NumPy search in the MVP, and `pgvector` with HNSW once the corpus passes roughly one hundred thousand chunks.
* **Cache seam.** In process in the MVP, and Redis once several instances serve the same requests.
* **Trace seam.** The event log in the MVP, and an OpenTelemetry collector once more than the evaluation harness consumes traces.

## Evaluation Plan

This section is where the measurability thesis is tested. The harness records one row per metric per run with the fields the guide requires, and writes `results.csv` beside the raw traces. Every metric below is a read of stored state rather than a judgement applied from outside, which is the property the state model was built to provide.

### Required comparisons

* Orchestration: single tool agent, sequential planner, parallel planner with dependencies, and a sub-agent configuration.
* Memory and context: recent history only, rolling summary, retrieval memory, and the proposed temporal memory, with the model configuration fixed.
* Model configurations: at least two settings of the same base model, with the memory policy fixed.
* Investigation: hybrid retrieval with verification, unit assisted enquiry with verification, and iterative enquiry with contradiction handling. Verification runs inside every strategy. Every strategy runs on both R01 and R02.
* Workflow: reactive, proactive, and adaptive, each with an injected failure and a real restart.
* Prompt conditions: static, manually improved, and automatically optimised.
* Evaluators: final outcome only, claim level, trajectory level, and a combined judge.

### Metric definitions

The metrics follow the supplied guide so results are comparable. Task success counts a run only when the expected outcome and the required state checks both hold. Plan errors and execution errors are counted separately. Redundant execution counts repeated work without a dependency change. Memory recall, write precision, stale fact errors, selective repair, and preservation are computed per session. Claim support separates false acceptance from false rejection. Recovery success counts actual state, not completion messages. Evaluator quality uses precision and recall against frozen labelled traces.

### Pass gates and judge validation

Each comparison carries a numeric pass gate rather than a bare number, so a run reads as pass or fail against a target taken from the guide. Any LLM judge used for claim quality or trajectory quality is first validated against a small set of hand labelled traces, and its precision and recall against those labels are reported before any result that depends on it. A judge that does not clear its agreement gate is not used, so the evaluator comparison in Task 5 never rests on an unproven judge.

### Measurement honesty

Every run records whether a value is measured or estimated. Token counts come from the provider response where available and are labelled as estimates otherwise. Cost is reported with the rate, the date, and the currency, or reported as null with an explanation. Cached and replayed runs are labelled and never counted as fresh model calls. Call counts follow the supplied accounting rules, including failed and blocked tool requests, and they exclude internal storage helpers.

### Prompt freeze and rollback

Development inputs, optimisation limits, and final cases are declared before prompt improvement. The two custom stress cases stay frozen and outside optimiser feedback. Docket records the exact prompt versions and the changed instruction. If no natural regression occurs, a deliberately degraded instruction is used as a labelled rollback check. The optimiser does not change tools, scoring labels, reference files, or access rules.

## Open Questions

Three questions stay open by design, and each is settled by a named experiment rather than by assertion.

* The metadata retrieval profile's extra cost on this corpus is unproven, and the ablation settles it.
* The sub-agent configuration's advantage over the single loop on planning errors is unproven, and the orchestration comparison settles it.
* Automatic prompt improvement's survival on the frozen stress cases is unproven, and the optimiser either retains or rolls back the change.
