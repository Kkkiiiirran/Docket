# Drawing briefs for D1, D2, and D3

Draw these by hand for the scanned report. Mark D2 as design only.

## D1 Implemented system design

Boxes:

- Streamlit screens
- CLI adapter
- Gate chain: actor, matter, visibility, approval
- Kernel: planner, selector, executor, verifier, reporter, budget
- Tools: retrieval, eight court units, client records, sandbox
- SQLite state: events, memory, tasks, approvals, effects
- Model provider

Arrows:

- Streamlit and CLI both enter the gate chain
- Gate chain allows a read or a write into the kernel
- Kernel calls tools through the registry
- Kernel writes events, memory, tasks, approvals, and effects
- Reporter returns the result object from stored state
- A denial returns from the gate chain and writes an access event
- Approval that no longer matches the source versions expires and returns needs_approval

Trust boundary: document text cannot grant actor rights. Meera cannot read team internal or lawyer private records. Farah cannot read matter A.

## D2 Alternative architecture

This drawing is design only. It does not count as an executed Task 1 comparison.

Boxes:

- Separate task agents for briefing, memory, investigation, and workflow
- A shared message bus
- A coordinator that waits on agent replies
- Separate stores per agent

Trade-offs to label:

- Separate agents can specialise, and they add hop cost and duplicate state
- A shared bus can hide which step wrote a fact
- The implemented one-engine loop keeps one event log and one budget

## D3 Memory lifecycle

Boxes and arrows:

- Source document and source version enter a write
- Write stores key, value, tier, source, and open validity window
- A contradicting write closes the old window in the same step
- Retrieval keeps live rows and filters by actor tier and matter
- Correction updates the affected key and keeps unrelated live facts
- Restart rebuilds context from saved memory and ledgers
- Committed sandbox effects stay after restart and are not written twice
