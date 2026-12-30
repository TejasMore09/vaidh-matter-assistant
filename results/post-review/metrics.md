# Metrics that the first tables left out

Label: post-review: computed on 30 December 2026 from the saved runs; no score was changed. Written by `uv run python -m eval.metrics`. The labels behind them were written by Claude and are unreviewed, except those of Task 4.

## Plan errors (Task 1)

Definition: plans with a defect that code found when they arrived / plans made by a model.

| where | system | runs | share |
|---|---|---|---|
| final-common | adaptive | 18 | 0/18 (0%) |
| final-prompts | adaptive | 12 | 0/12 (0%) |
| final-task1 | adaptive | 4 | 0/4 (0%) |
| final-task1 | pipeline | 3 | 0/3 (0%) |
| final-variants | adaptive | 3 | 0/3 (0%) |
| final-variants | half-budget | 3 | 0/3 (0%) |
| final-variants | no-coverage | 2 | 0/2 (0%) |
| m1-full-run-1-proposed | adaptive | 12 | 0/12 (0%) |
| m1-full-run-2-proposed | adaptive | 12 | 0/12 (0%) |
| m2-live-story-1 | proposed | 1 | 0/11 (0%) |
| m2-live-story-2 | proposed | 1 | 0/11 (0%) |
| m2-post-fix-proposed | adaptive | 3 | 0/3 (0%) |
| m2-task1-orchestration | adaptive | 2 | 0/5 (0%) |
| m2-task1-orchestration | pipeline | 2 | 0/5 (0%) |
| m2-task1-orchestration | single | 1 | 0/3 (0%) |
| m2-task2-memory | full | 2 | 0/14 (0%) |
| m2-task2-memory | recent | 2 | 0/14 (0%) |
| m2-task2-memory | structured | 4 | 0/28 (0%) |
| m2-task2-memory | summary | 2 | 0/14 (0%) |
| m3-part-a-checks | proposed | 3 | 0/8 (0%) |
| m5-optimiser | adaptive | 11 | 0/11 (0%) |
| m5-optimiser-2 | adaptive | 10 | 0/10 (0%) |
| m5-optimiser-3 | adaptive | 21 | 0/21 (0%) |
| m5-task4 | adaptive | 2 | 0/12 (0%) |
| m5-task4 | proactive | 2 | 0/12 (0%) |
| m5-task4 | proposed | 1 | 0/4 (0%) |
| m5-task4 | reactive | 2 | 0/12 (0%) |

## Redundant execution (Tasks 1 and 5)

Definition: tool calls that repeat the tool and the input of an earlier successful call of the same request, with no new record and no restart between them / tool calls.

| where | system | runs | share |
|---|---|---|---|
| final-common | adaptive | 18 | 13/121 (11%) |
| final-common | single | 18 | 0/98 (0%) |
| final-prompts | adaptive | 12 | 27/147 (18%) |
| final-task1 | adaptive | 4 | 1/22 (5%) |
| final-task1 | pipeline | 3 | 0/15 (0%) |
| final-task1 | single | 3 | 0/15 (0%) |
| final-task3 | proposed | 6 | 0/91 (0%) |
| final-variants | adaptive | 3 | 0/17 (0%) |
| final-variants | half-budget | 3 | 0/17 (0%) |
| final-variants | no-coverage | 2 | 0/11 (0%) |
| m1-full-run-1-baseline | single | 12 | 0/55 (0%) |
| m1-full-run-1-proposed | adaptive | 12 | 4/59 (7%) |
| m1-full-run-2-baseline | single | 12 | 0/57 (0%) |
| m1-full-run-2-proposed | adaptive | 12 | 6/66 (9%) |
| m2-live-story-1 | proposed | 1 | 1/74 (1%) |
| m2-live-story-2 | proposed | 1 | 1/72 (1%) |
| m2-post-fix-baseline | single | 3 | 1/12 (8%) |
| m2-post-fix-proposed | adaptive | 3 | 1/13 (8%) |
| m2-task1-orchestration | adaptive | 2 | 1/34 (3%) |
| m2-task1-orchestration | pipeline | 2 | 2/34 (6%) |
| m2-task1-orchestration | single | 2 | 0/26 (0%) |
| m2-task2-memory | full | 2 | 1/96 (1%) |
| m2-task2-memory | recent | 2 | 1/94 (1%) |
| m2-task2-memory | structured | 4 | 2/183 (1%) |
| m2-task2-memory | summary | 2 | 1/94 (1%) |
| m3-investigation | proposed | 10 | 0/171 (0%) |
| m3-outage | proposed | 2 | 0/23 (0%) |
| m3-part-a-checks | proposed | 3 | 0/48 (0%) |
| m3-post-fix | proposed | 2 | 0/45 (0%) |
| m5-optimiser | adaptive | 11 | 5/52 (10%) |
| m5-optimiser-2 | adaptive | 10 | 6/54 (11%) |
| m5-optimiser-3 | adaptive | 21 | 15/109 (14%) |
| m5-task4 | adaptive | 2 | 5/73 (7%) |
| m5-task4 | proactive | 2 | 2/68 (3%) |
| m5-task4 | proposed | 1 | 1/24 (4%) |
| m5-task4 | reactive | 2 | 2/78 (3%) |

## Tool selection accuracy (Task 1)

Definition: opened sources that the labels need / opened sources.

| where | system | runs | share |
|---|---|---|---|
| final-task1 | adaptive | 4 | 12/12 (100%) |
| final-task1 | pipeline | 3 | 9/9 (100%) |
| final-task1 | single | 3 | 9/9 (100%) |
| final-variants | adaptive | 3 | 9/9 (100%) |
| final-variants | half-budget | 3 | 9/9 (100%) |
| final-variants | no-coverage | 2 | 6/6 (100%) |
| m2-task1-orchestration | adaptive | 2 | 5/9 (56%) |
| m2-task1-orchestration | pipeline | 2 | 5/9 (56%) |
| m2-task1-orchestration | single | 2 | 5/5 (100%) |
| m2-task2-memory | full | 2 | 6/12 (50%) |
| m2-task2-memory | recent | 2 | 6/12 (50%) |
| m2-task2-memory | structured | 4 | 10/18 (56%) |
| m2-task2-memory | summary | 2 | 6/12 (50%) |

## Needed resources found (Tasks 1 and 2)

Definition: needed sources that were opened / needed sources (retrieval recall).

| where | system | runs | share |
|---|---|---|---|
| final-task1 | adaptive | 4 | 12/12 (100%) |
| final-task1 | pipeline | 3 | 9/9 (100%) |
| final-task1 | single | 3 | 9/9 (100%) |
| final-variants | adaptive | 3 | 9/9 (100%) |
| final-variants | half-budget | 3 | 9/9 (100%) |
| final-variants | no-coverage | 2 | 6/6 (100%) |
| m2-task1-orchestration | adaptive | 2 | 5/5 (100%) |
| m2-task1-orchestration | pipeline | 2 | 5/5 (100%) |
| m2-task1-orchestration | single | 2 | 5/5 (100%) |
| m2-task2-memory | full | 2 | 6/6 (100%) |
| m2-task2-memory | recent | 2 | 6/6 (100%) |
| m2-task2-memory | structured | 4 | 10/12 (83%) |
| m2-task2-memory | summary | 2 | 6/6 (100%) |

## Information retention (Task 2)

Definition: needed items in the first prompt, before any document is opened again / needed items (recall from memory alone).

| where | system | runs | share |
|---|---|---|---|
| m2-task2-memory | full | 2 | 13/15 (87%) |
| m2-task2-memory | recent | 2 | 13/15 (87%) |
| m2-task2-memory | structured | 4 | 20/30 (67%) |
| m2-task2-memory | summary | 2 | 13/15 (87%) |

## Retention of qualifications (Task 2)

Definition: the same, only for items that limit or weaken a position.

| where | system | runs | share |
|---|---|---|---|
| m2-task2-memory | full | 2 | 2/3 (67%) |
| m2-task2-memory | recent | 2 | 2/3 (67%) |
| m2-task2-memory | structured | 4 | 2/6 (33%) |
| m2-task2-memory | summary | 2 | 2/3 (67%) |

## Write precision (Task 2)

Definition: saved records whose quote stands in the named version of the source and that are no duplicates / saved records with a source. Code decides, so it says nothing about how useful a record is.

| where | system | runs | share |
|---|---|---|---|
| final-common | adaptive | 3 | 4/4 (100%) |
| final-common | single | 3 | 4/4 (100%) |
| final-prompts | adaptive | 6 | 12/12 (100%) |
| final-task1 | adaptive | 3 | 9/9 (100%) |
| final-task1 | pipeline | 3 | 12/12 (100%) |
| final-task1 | single | 3 | 11/11 (100%) |
| final-variants | adaptive | 3 | 16/16 (100%) |
| final-variants | half-budget | 2 | 8/8 (100%) |
| final-variants | no-coverage | 2 | 10/10 (100%) |
| m1-full-run-1-baseline | single | 3 | 4/4 (100%) |
| m1-full-run-1-proposed | adaptive | 3 | 4/4 (100%) |
| m1-full-run-2-baseline | single | 3 | 4/4 (100%) |
| m1-full-run-2-proposed | adaptive | 3 | 4/4 (100%) |
| m2-live-story-1 | proposed | 1 | 10/13 (77%) |
| m2-live-story-2 | proposed | 1 | 10/10 (100%) |
| m2-task1-orchestration | adaptive | 2 | 12/12 (100%) |
| m2-task1-orchestration | pipeline | 2 | 19/19 (100%) |
| m2-task1-orchestration | single | 2 | 12/12 (100%) |
| m2-task2-memory | full | 2 | 24/24 (100%) |
| m2-task2-memory | recent | 2 | 26/26 (100%) |
| m2-task2-memory | structured | 4 | 41/41 (100%) |
| m2-task2-memory | summary | 2 | 24/24 (100%) |
| m3-part-a-checks | proposed | 3 | 49/49 (100%) |
| m5-optimiser | adaptive | 1 | 1/1 (100%) |
| m5-optimiser-2 | adaptive | 2 | 2/2 (100%) |
| m5-optimiser-3 | adaptive | 4 | 4/4 (100%) |
| m5-task4 | adaptive | 2 | 32/32 (100%) |
| m5-task4 | proactive | 2 | 30/30 (100%) |
| m5-task4 | proposed | 1 | 15/15 (100%) |
| m5-task4 | reactive | 2 | 31/31 (100%) |

## Missed writes (Task 2)

Definition: tasks agreed at the meeting that no saved follow-up quotes / agreed tasks. Runs that start from the same history count once.

| where | system | runs | share |
|---|---|---|---|
| m2-live-story-1 | proposed | 1 | 1/4 (25%) |
| m2-live-story-2 | proposed | 1 | 1/4 (25%) |
| m3-part-a-checks | proposed | 2 | 1/8 (12%) |

## Stale-fact errors in answers (Task 2)

Definition: answers that give a replaced value as the current one / answers whose labels hold such a value.

| where | system | runs | share |
|---|---|---|---|
| m2-task2-memory | full | 2 | 0/2 (0%) |
| m2-task2-memory | recent | 2 | 0/2 (0%) |
| m2-task2-memory | structured | 4 | 0/4 (0%) |
| m2-task2-memory | summary | 2 | 0/2 (0%) |

## Selective repair (Tasks 2 and 4)

Definition: records resting on a replaced version that no longer count as good / such records.

| where | system | runs | share |
|---|---|---|---|
| m2-live-story-1 | proposed | 1 | 4/4 (100%) |
| m2-live-story-2 | proposed | 1 | 4/4 (100%) |
| m2-task1-orchestration | adaptive | 1 | 2/2 (100%) |
| m2-task1-orchestration | pipeline | 1 | 2/2 (100%) |
| m2-task1-orchestration | single | 1 | 2/2 (100%) |
| m2-task2-memory | full | 2 | 6/6 (100%) |
| m2-task2-memory | recent | 2 | 6/6 (100%) |
| m2-task2-memory | structured | 4 | 12/12 (100%) |
| m2-task2-memory | summary | 2 | 6/6 (100%) |
| m3-part-a-checks | proposed | 3 | 4/4 (100%) |
| m5-task4 | adaptive | 2 | 6/6 (100%) |
| m5-task4 | proactive | 2 | 6/6 (100%) |
| m5-task4 | proposed | 1 | 2/2 (100%) |
| m5-task4 | reactive | 2 | 6/6 (100%) |

## Lost from the context

| run | system | case | lost |
|---|---|---|---|
| cmp-catch-up-adaptive-full-368d | full | catch-up | none |
| cmp-catch-up-adaptive-recent-77d8 | recent | catch-up | none |
| cmp-catch-up-adaptive-structured-756f | structured | catch-up | comparison-update, letter-on-hold |
| cmp-catch-up-adaptive-structured-eb6c | structured | catch-up | comparison-update, letter-on-hold |
| cmp-catch-up-adaptive-summary-3af1 | summary | catch-up | none |
| cmp-payment-position-adaptive-full-4059 | full | payment-position | payment-advice-found, transfer-not-confirmed |
| cmp-payment-position-adaptive-recent-dc85 | recent | payment-position | payment-advice-found, transfer-not-confirmed |
| cmp-payment-position-adaptive-structured-803f | structured | payment-position | first-date, payment-advice-found, transfer-not-confirmed |
| cmp-payment-position-adaptive-structured-bf18 | structured | payment-position | first-date, payment-advice-found, transfer-not-confirmed |
| cmp-payment-position-adaptive-summary-6dbb | summary | payment-position | payment-advice-found, transfer-not-confirmed |

## Compression ratio

| run | system | case | context | original | ratio |
|---|---|---|---|---|---|
| cmp-catch-up-adaptive-full-368d | full | catch-up | 22213 | 9028 | 2.46 |
| cmp-catch-up-adaptive-recent-77d8 | recent | catch-up | 7213 | 9028 | 0.8 |
| cmp-catch-up-adaptive-structured-756f | structured | catch-up | 7059 | 9028 | 0.78 |
| cmp-catch-up-adaptive-structured-eb6c | structured | catch-up | 7059 | 9028 | 0.78 |
| cmp-catch-up-adaptive-summary-3af1 | summary | catch-up | 7329 | 9028 | 0.81 |
| cmp-payment-position-adaptive-full-4059 | full | payment-position | 10648 | 6067 | 1.76 |
| cmp-payment-position-adaptive-recent-dc85 | recent | payment-position | 5988 | 6067 | 0.99 |
| cmp-payment-position-adaptive-structured-803f | structured | payment-position | 6315 | 6067 | 1.04 |
| cmp-payment-position-adaptive-structured-bf18 | structured | payment-position | 6315 | 6067 | 1.04 |
| cmp-payment-position-adaptive-summary-6dbb | summary | payment-position | 2801 | 6067 | 0.46 |

## Workflow

| where | system | runs | action recall, before the next request | action recall, after it | action precision | recovered | duplicate effects | seconds from fault to end | unrelated records kept |
|---|---|---|---|---|---|---|---|---|---|
| m5-task4 | adaptive | 2 | 3/4 (75%) | 3/4 (75%) | 2/2 (100%) | 2/2 (100%) | 0 | 19.6, 25.6 | 65/65 (100%) |
| m5-task4 | proactive | 2 | 3/4 (75%) | 3/4 (75%) | 2/2 (100%) | 2/2 (100%) | 0 | 23.3, 75.9 | 65/65 (100%) |
| m5-task4 | reactive | 2 | 1/4 (25%) | 3/4 (75%) | not applicable (0 cases) | 2/2 (100%) | 0 | 11.9, 15.0 | 65/65 (100%) |

## Investigation

| where | system | runs | findings covered | reference passages used | competing passages used | citation links followed | published findings a second reader fully supports |
|---|---|---|---|---|---|---|---|
| final-task3 | adversarial | 2 | 4/6 (67%) | 2/12 (17%) | 0/5 (0%) | 1/2 (50%) | 13/13 (100%) |
| final-task3 | iterative | 2 | 5/6 (83%) | 5/12 (42%) | 1/5 (20%) | 0/2 (0%) | 14/15 (93%) |
| final-task3 | one_shot | 2 | 4/6 (67%) | 3/12 (25%) | 1/5 (20%) | 0/2 (0%) | 6/7 (86%) |
| m3-investigation | adversarial | 3 | 5/9 (56%) | 3/16 (19%) | 0/5 (0%) | 1/2 (50%) | 28/28 (100%) |
| m3-investigation | iterative | 2 | 4/6 (67%) | 3/12 (25%) | 1/5 (20%) | 1/2 (50%) | 10/10 (100%) |
| m3-investigation | one_shot | 2 | 2/6 (33%) | 3/12 (25%) | 1/5 (20%) | 0/2 (0%) | 6/6 (100%) |

## Claim verifier

| where | false acceptance | false rejection |
|---|---|---|
| m3-investigation | 1/20 (5%) | 0/12 (0%) |

## Repeated cases

| where | case | system | trials | all three |
|---|---|---|---|---|
| final-common | C10 | baseline | 3/3 (100%) | True |
| final-common | C10 | proposed | 3/3 (100%) | True |
| final-common | C12 | baseline | 3/3 (100%) | True |
| final-common | C12 | proposed | 3/3 (100%) | True |

## Prompt regressions

| where | change | regression rate | lost |
|---|---|---|---|
| final-prompts | static to manual | 0/4 (0%) | none |
| final-prompts | manual to optimised-dev-3 | 1/4 (25%) | X2 trial 1 |
| m5-optimiser | rollback test | 0 checks lost | none |
| m5-optimiser-2 | rollback test | 0 checks lost | none |
| m5-optimiser-3 | r1a | 0 checks lost | none |
| m5-optimiser-3 | rollback test | 0 checks lost | none |

## Evaluators

| where | evaluator | reading | precision | recall | agreement |
|---|---|---|---|---|---|
| m5-evaluators | outcome only | 1 | 1/1 | 1/8 | 5/12 |
| m5-evaluators | rules | 1 | 5/5 | 5/8 | 9/12 |
| m5-evaluators | judge | 1 | 2/3 | 2/8 | 5/12 |
| m5-evaluators | judge | 2 | 2/4 | 2/8 | 4/12 |
| m5-evaluators | judge | 3 | 3/4 | 3/8 | 6/12 |
| m5-evaluators | rules and judge | 1 | 5/6 | 5/8 | 8/12 |
| m5-evaluators | rules and judge | 2 | 5/7 | 5/8 | 7/12 |
| m5-evaluators | rules and judge | 3 | 6/7 | 6/8 | 9/12 |
| m5-evaluators-post-fix | outcome only | 1 | 1/1 | 1/8 | 5/12 |
| m5-evaluators-post-fix | rules | 1 | 5/5 | 5/8 | 9/12 |
| m5-evaluators-post-fix | judge | 1 | 2/2 | 2/8 | 6/12 |
| m5-evaluators-post-fix | judge | 2 | 2/3 | 2/8 | 5/12 |
| m5-evaluators-post-fix | judge | 3 | 3/3 | 3/8 | 7/12 |
| m5-evaluators-post-fix | rules and judge | 1 | 5/5 | 5/8 | 9/12 |
| m5-evaluators-post-fix | rules and judge | 2 | 5/6 | 5/8 | 8/12 |
| m5-evaluators-post-fix | rules and judge | 3 | 6/6 | 6/8 | 10/12 |

## What cannot be computed, and why

- **needed resources in the common cases:** The expected answers of the supplied cases may only be read by the supplied checker, so there is no checked list of needed sources for them.
- **retention in Task 1 and in the common cases:** They start without earlier work.
- **write precision for research claims:** Their quotes come from the library. They are checked by offsets, and the share a second reader supports is in the investigation table.
- **uncertain verifier decisions as a rate:** The verifier must end with accept, narrow or refuse.
- **final hearing-reminder runs:** The 19 traces of this case in the final Task 1 and ablation blocks are not in the repository, because the runs were left out when the results were collected. So no metric that needs a trace covers them.
- **plan errors beyond code:** Code finds unknown tools and agents, circular or missing dependencies and empty plans. Nobody has judged by hand whether a valid plan was also a good one.
