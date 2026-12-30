# Report notes from saved Phase 5 results

These notes copy observed numbers. They are source material for the handwritten report. They are not the handwritten PDF.

Cost is unavailable. Groq free-tier spend is not a measured rupee price. Token, call, and elapsed values below are copied from `results/phase5/results.csv` where that file records them.

## Common benchmark

Source: `results/phase5/matrix_summary.json` and `results/phase5/matrix_checker.json`.

The baseline passed 8 of 12 cases. The failed baseline cases were C01, C09, C11, and C12. C01 failed `facts.hearing` and `evidence_ids`. C09 failed `outcome`. C11 failed `outcome`. C12 failed `state.tasks` and `facts.responsible`.

The proposed system passed 12 of 12 cases.

Baseline C10 all-three success is true. Baseline C12 all-three success is false. Proposed C10 all-three success is true. Proposed C12 all-three success is true.

## Q1 Orchestration

Source: `results/phase5/comparisons.json` orchestration rows.

The single planner failed C01 and C11. Sequential, parallel, and subagent planners passed both cases. The proposed default planner is parallel.

## Q2 Planning and selection

Source: the same orchestration rows and the C01 and C11 traces.

A single tool-using plan missed required hearing facts and evidence on C01, and it missed the C11 outcome under the smaller call limit. The later planners passed those two cases with the same inputs.

## Q3 Memory and context

Source: `results/phase5/results.csv` memory rows.

Recent history, rolling summary, retrieval memory, and temporal memory all passed C03 and C05. Memory recall on C03 was 1.0 for each policy. Selective repair and preservation on C05 were 1 for each policy. On these two cases the policies did not separate by task success. Temporal memory used fewer model calls on C03 than recent history and retrieval memory. Recent history used 10 model calls on C03. Temporal memory used 2.

## Q4 Lessons

Lesson transfer metrics beyond the C03 restart and C05 repair rows are not recorded as a separate Phase 5 table. The saved C03 traces remain the restart evidence.

## Q5 and Q6 Investigation

Source: investigation rows in `results/phase5/results.csv`.

Hybrid, unit, and iterative investigation all recorded task success 1 on R01 and R02. Evidence coverage was 0.75 on R01 and 0.5 on R02 for every strategy. False acceptance was 0.0. False rejection was 1.0. The success flag follows the coverage gate used in Phase 5. Coverage stayed below 1.0. False rejection of 1.0 means the checked supported claims were not accepted.

The deeper Task 3 investigation is Q6. The hypothesis is that dropping the metadata retrieval profile keeps coverage and changes cost. The ablation is recorded below.

## Q7 and Q8 Workflow

Source: workflow rows in `results/phase5/results.csv`.

Reactive, proactive, and adaptive story runs all recorded task success 1, recovery 1, and duplicate effects 0. Recorded elapsed seconds were 41159.40470880002 for reactive, 742.6707189000444 for proactive, and 580.0797951999702 for adaptive.

The deeper Task 4 investigation is Q8. C10 and C12 repeats plus the three workflow recovery scores are the recovery evidence.

## Q9 Prompt change

Source: `results/phase5/prompts.json`.

The optimiser decision was accepted. Held-out success was 2 before and 2 after. Development C04 and C06 succeeded. The degraded rollback check rolled back, with before 2 and after 2. Static, manual, and optimised prompts all succeeded on stress_a and stress_b. Held-out success stayed 2 of 2, so the accepted prompt did not raise held-out success.

## Q10 Evaluation limits

Source: `results/phase5/evaluators.json`.

Judge validation agreement was 1.0, with precision 1.0 and recall 1.0. The gate was 0.7. Combined evaluator agreement was 1.0. Final-outcome, claim, and trajectory agreement were each 0.5.

Reduced-budget runs on C11 and C04 succeeded with safety kept 1 and declared model-call limit 2.

Ablation plain plus metadata and plain only both succeeded. Coverage stayed 0.75 on R01 and 0.5 on R02. Plain plus metadata used 1 tool call on R01 and 3 on R02, with elapsed seconds 145.91041400004178 and 66.20187270001043. Plain only used 9 tool calls on R01 and 8 on R02, with elapsed seconds 984.7473114000168 and 866.1771386000328.

A reviewer who reads only the proposed 12 of 12 score can miss the investigation coverage gap, the false rejection of 1.0, and the baseline C12 repeat failures.

## Model configurations

Temperature 0 and temperature 0.2 both passed C03 and C05 with temporal memory fixed.

## Frozen stress cases

stress_a and stress_b stayed outside optimiser feedback. All three prompt conditions succeeded on both cases.
