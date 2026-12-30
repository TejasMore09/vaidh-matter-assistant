# Metrics that the first tables left out

Label: post-review: computed on 30 December 2026 from the saved runs; no score was changed. Written by `uv run python -m eval.metrics`. The labels behind them were written by Claude and are unreviewed, except those of Task 4.

## Plan errors (Task 1)

Definition: plans with a defect that code found when they arrived / plans made by a model.

| where | system | runs | share |
|---|---|---|---|
| post-review-common | adaptive | 14 | 0/14 (0%) |
| post-review-first-brief | adaptive | 3 | 0/3 (0%) |
| post-review-lesson | adaptive | 5 | 0/23 (0%) |
| post-review-lesson | lesson | 2 | 0/20 (0%) |
| post-review-memory | full | 1 | 0/10 (0%) |
| post-review-memory | proposed | 1 | 0/9 (0%) |
| post-review-memory | recent | 1 | 0/10 (0%) |
| post-review-memory | structured | 1 | 0/10 (0%) |
| post-review-memory | summary | 1 | 0/10 (0%) |
| post-review-rollback | adaptive | 10 | 0/10 (0%) |
| post-review-task4 | adaptive | 2 | 0/8 (0%) |
| post-review-task4 | proactive | 4 | 0/16 (0%) |

## Redundant execution (Tasks 1 and 5)

Definition: tool calls that repeat the tool and the input of an earlier successful call of the same request, with no new record and no restart between them / tool calls.

| where | system | runs | share |
|---|---|---|---|
| post-review-common | adaptive | 14 | 9/88 (10%) |
| post-review-first-brief | adaptive | 3 | 0/16 (0%) |
| post-review-lesson | adaptive | 5 | 2/154 (1%) |
| post-review-lesson | lesson | 2 | 2/136 (1%) |
| post-review-memory | full | 1 | 0/43 (0%) |
| post-review-memory | proposed | 1 | 0/41 (0%) |
| post-review-memory | recent | 1 | 0/43 (0%) |
| post-review-memory | structured | 1 | 0/42 (0%) |
| post-review-memory | summary | 1 | 0/42 (0%) |
| post-review-rollback | adaptive | 13 | 0/32 (0%) |
| post-review-task4 | adaptive | 2 | 1/47 (2%) |
| post-review-task4 | proactive | 4 | 0/80 (0%) |

## Tool selection accuracy (Task 1)

Definition: opened sources that the labels need / opened sources.

| where | system | runs | share |
|---|---|---|---|
| post-review-first-brief | adaptive | 3 | 9/9 (100%) |
| post-review-lesson | adaptive | 2 | 4/12 (33%) |
| post-review-lesson | lesson | 2 | 4/12 (33%) |
| post-review-memory | full | 1 | not applicable (0 cases) |
| post-review-memory | recent | 1 | not applicable (0 cases) |
| post-review-memory | structured | 1 | not applicable (0 cases) |
| post-review-memory | summary | 1 | not applicable (0 cases) |

## Needed resources found (Tasks 1 and 2)

Definition: needed sources that were opened / needed sources (retrieval recall).

| where | system | runs | share |
|---|---|---|---|
| post-review-first-brief | adaptive | 3 | 9/9 (100%) |
| post-review-lesson | adaptive | 2 | 4/4 (100%) |
| post-review-lesson | lesson | 2 | 4/4 (100%) |
| post-review-memory | full | 1 | 0/2 (0%) |
| post-review-memory | recent | 1 | 0/2 (0%) |
| post-review-memory | structured | 1 | 0/2 (0%) |
| post-review-memory | summary | 1 | 0/2 (0%) |

## Information retention (Task 2)

Definition: needed items in the first prompt, before any document is opened again / needed items (recall from memory alone).

| where | system | runs | share |
|---|---|---|---|
| post-review-memory | full | 1 | 0/3 (0%) |
| post-review-memory | recent | 1 | 0/3 (0%) |
| post-review-memory | structured | 1 | 2/3 (67%) |
| post-review-memory | summary | 1 | 3/3 (100%) |

## Retention of qualifications (Task 2)

Definition: the same, only for items that limit or weaken a position.

| where | system | runs | share |
|---|---|---|---|
| post-review-memory | full | 1 | not applicable (0 cases) |
| post-review-memory | recent | 1 | not applicable (0 cases) |
| post-review-memory | structured | 1 | not applicable (0 cases) |
| post-review-memory | summary | 1 | not applicable (0 cases) |

## Write precision (Task 2)

Definition: saved records whose quote stands in the named version of the source and that are no duplicates / saved records with a source. Code decides, so it says nothing about how useful a record is.

| where | system | runs | share |
|---|---|---|---|
| post-review-common | adaptive | 3 | 4/4 (100%) |
| post-review-first-brief | adaptive | 3 | 10/10 (100%) |
| post-review-lesson | adaptive | 2 | 46/46 (100%) |
| post-review-lesson | lesson | 2 | 44/44 (100%) |
| post-review-memory | full | 1 | 5/5 (100%) |
| post-review-memory | proposed | 1 | 5/5 (100%) |
| post-review-memory | recent | 1 | 5/5 (100%) |
| post-review-memory | structured | 1 | 5/5 (100%) |
| post-review-memory | summary | 1 | 5/5 (100%) |
| post-review-task4 | adaptive | 2 | 30/30 (100%) |
| post-review-task4 | proactive | 4 | 60/60 (100%) |

## Missed writes (Task 2)

Definition: tasks agreed at the meeting that no saved follow-up quotes / agreed tasks. Runs that start from the same history count once.

| where | system | runs | share |
|---|---|---|---|
| post-review-lesson | lesson | 1 | 0/4 (0%) |
| post-review-task4 | adaptive | 1 | 1/4 (25%) |

## Stale-fact errors in answers (Task 2)

Definition: answers that give a replaced value as the current one / answers whose labels hold such a value.

| where | system | runs | share |
|---|---|---|---|
| post-review-lesson | adaptive | 2 | 0/2 (0%) |
| post-review-lesson | lesson | 2 | 0/2 (0%) |

## Selective repair (Tasks 2 and 4)

Definition: records resting on a replaced version that no longer count as good / such records.

| where | system | runs | share |
|---|---|---|---|
| post-review-lesson | adaptive | 2 | 8/8 (100%) |
| post-review-lesson | lesson | 2 | 8/8 (100%) |
| post-review-task4 | adaptive | 2 | 4/4 (100%) |
| post-review-task4 | proactive | 4 | 8/8 (100%) |

## Lost from the context

| run | system | case | lost |
|---|---|---|---|
| cmp-closed-files-adaptive-full-bac1 | full | closed-files | key-now, key-before, deposit |
| cmp-closed-files-adaptive-recent-5624 | recent | closed-files | key-now, key-before, deposit |
| cmp-closed-files-adaptive-structured-79eb | structured | closed-files | key-before |
| cmp-closed-files-adaptive-summary-bb07 | summary | closed-files | none |

## Compression ratio

| run | system | case | context | original | ratio |
|---|---|---|---|---|---|
| cmp-closed-files-adaptive-full-bac1 | full | closed-files | 95 | 53365 | 0.0 |
| cmp-closed-files-adaptive-recent-5624 | recent | closed-files | 95 | 53365 | 0.0 |
| cmp-closed-files-adaptive-structured-79eb | structured | closed-files | 1219 | 53365 | 0.02 |
| cmp-closed-files-adaptive-summary-bb07 | summary | closed-files | 1999 | 53365 | 0.04 |

## Workflow

| where | system | runs | action recall, before the next request | action recall, after it | action precision | recovered | duplicate effects | seconds from fault to end | unrelated records kept |
|---|---|---|---|---|---|---|---|---|---|
| post-review-task4 | adaptive | 2 | 2/2 (100%) | 2/2 (100%) | 2/2 (100%) | 1/1 (100%) | 0 | 26.4 | 69/69 (100%) |
| post-review-task4 | proactive | 4 | 3/4 (75%) | 3/4 (75%) | 3/3 (100%) | 2/2 (100%) | 0 | 15.9, 35.9 | 138/138 (100%) |

## Investigation

No saved run gives this number.

## Claim verifier

No saved run gives this number.

## Repeated cases

No saved run gives this number.

## Prompt regressions

No saved run gives this number.

## Evaluators

No saved run gives this number.

## What cannot be computed, and why

- **needed resources in the common cases:** The expected answers of the supplied cases may only be read by the supplied checker, so there is no checked list of needed sources for them.
- **retention in Task 1 and in the common cases:** They start without earlier work.
- **write precision for research claims:** Their quotes come from the library. They are checked by offsets, and the share a second reader supports is in the investigation table.
- **uncertain verifier decisions as a rate:** The verifier must end with accept, narrow or refuse.
- **final hearing-reminder runs:** The 19 traces of this case in the final Task 1 and ablation blocks are not in the repository, because the runs were left out when the results were collected. So no metric that needs a trace covers them.
- **plan errors beyond code:** Code finds unknown tools and agents, circular or missing dependencies and empty plans. Nobody has judged by hand whether a valid plan was also a good one.
