# Results in short

The tables are written by `uv run python -m eval.results` from `results/results.csv`. Every number there comes from a saved run and names its trace. The text between the tables is written by hand after the runs.

How to read them:

- **Phase.** `development` is round 1, before the freeze. `post-fix` is a repeat after a known fault was fixed. `final` ran on the frozen version. They are never mixed in one table.
- **Spread.** Mean, with the lowest and highest trial. Where the trials of two approaches overlap, neither is called better.
- **Labels** were written by Claude and are unreviewed until the owner of this project has checked them.
- **Affected runs.** A run shaped by provider errors is kept and run once more, by the same rule for every approach. The final tables show the runs that were not affected; `results.csv` has all of them.
- **Cost.** Everything ran on the free tier: actual spend 0. The estimate uses the paid list price named in `results.csv`.

## Common cases: baseline and proposed system

<!-- table: phase=final; task=Common cases; changed_component=whole system; metric=passed -->

_No runs yet._

<!-- end -->

### C10 and C12, three times

<!-- table: phase=final; task=Common cases; changed_component=whole system, three repeats; metric=passed -->

_No runs yet._

<!-- end -->

## Task 1: orchestration

<!-- table: phase=final; clean=yes; task=Task 1: orchestration; metric=relations_correct -->

_No runs yet._

<!-- end -->

## Task 2: memory

<!-- table: phase=final; clean=yes; task=Task 2: memory; metric=relations_correct -->

_No runs yet._

<!-- end -->

## Task 3: investigation

<!-- table: phase=final; clean=yes; task=Task 3: investigation; metric=findings_correct -->

_No runs yet._

<!-- end -->

## Task 4: what happens between two requests

Run once for each strategy before the freeze, so the phase is `development`.

<!-- table: phase=development; clean=yes; task=Task 4: workflow; metric=needed_changes_before_the_next_request -->

| Case | Approach | Trials | needed changes before the next request | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| notice | reactive | 1 | 0% | 0/2 | 10 | 60,713 / 14,602 | 46 | 0.0547 |
| notice | proactive | 1 | 50% | 1/2 | 14 | 73,390 / 20,247 | 76 | 0.0726 |
| notice | adaptive | 1 | 50% | 1/2 | 17 | 97,518 / 22,685 | 80 | 0.0860 |
| amendment | reactive | 1 | 50% | 1/2 | 15 | 108,041 / 23,798 | 75 | 0.0919 |
| amendment | proactive | 1 | 100% | 2/2 | 18 | 96,680 / 25,151 | 155 | 0.0919 |
| amendment | adaptive | 1 | 100% | 2/2 | 19 | 117,621 / 26,543 | 103 | 0.1016 |

Approaches whose trials do not overlap: none.

<!-- end -->

<!-- table: phase=development; clean=yes; task=Task 4: workflow; metric=useful_interventions -->

| Case | Approach | Trials | useful interventions | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| notice | reactive | 1 | - | None | 10 | 60,713 / 14,602 | 46 | 0.0547 |
| notice | proactive | 1 | 100% | 1/1 | 14 | 73,390 / 20,247 | 76 | 0.0726 |
| notice | adaptive | 1 | 100% | 1/1 | 17 | 97,518 / 22,685 | 80 | 0.0860 |
| amendment | reactive | 1 | - | None | 15 | 108,041 / 23,798 | 75 | 0.0919 |
| amendment | proactive | 1 | 100% | 1/1 | 18 | 96,680 / 25,151 | 155 | 0.0919 |
| amendment | adaptive | 1 | 100% | 1/1 | 19 | 117,621 / 26,543 | 103 | 0.1016 |

Approaches whose trials do not overlap: none.

<!-- end -->

## Task 5: prompts

### The optimiser on the development cases

<!-- table: phase=development; task=Task 5: prompt optimiser; metric=development_score -->

| Case | Approach | Trials | development score | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| development cases | baseline | 3 | 0.9 (0.8 to 0.96) | 0.7976, 0.9524, 0.9643 | - | - / - | - | - |
| development cases | rollback test | 3 | 1 | 1.0, 1.0, 1.0 | - | - / - | - | - |
| development cases | r1a | 1 | 0.98 | 0.9762 | - | - / - | - | - |

Approaches whose trials do not overlap: none.

<!-- end -->

### Static, manual and optimised prompts on the sealed cases

<!-- table: phase=final; task=Task 5: prompts; metric=passed -->

_No runs yet._

<!-- end -->

## Task 5: evaluators on the same frozen traces

<!-- table: phase=development; task=Task 5: evaluators; metric=recall -->

| Case | Approach | Trials | recall | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| 12 frozen traces | outcome only | 1 | 12% | 1/8 | 0 | 0 / 0 | 0.001 | - |
| 12 frozen traces | rules | 1 | 62% | 5/8 | 0 | 0 / 0 | 0.06 | - |
| 12 frozen traces | judge | 3 | 29% (25% to 38%) | 2/8, 2/8, 3/8 | 12 | 20,203 / 6,120 (5,280 to 6,646) | 46 (29 to 73) | 0.0142 |
| 12 frozen traces | rules and judge | 3 | 67% (62% to 75%) | 5/8, 5/8, 6/8 | 7 | 9,778 / 4,610 (3,922 to 5,056) | 27 (13 to 46) | 0.0094 |

Approaches whose trials do not overlap: judge and rules and judge.

<!-- end -->

<!-- table: phase=development; task=Task 5: evaluators; metric=precision -->

| Case | Approach | Trials | precision | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| 12 frozen traces | outcome only | 1 | 100% | 1/1 | 0 | 0 / 0 | 0.001 | - |
| 12 frozen traces | rules | 1 | 100% | 5/5 | 0 | 0 / 0 | 0.06 | - |
| 12 frozen traces | judge | 3 | 64% (50% to 75%) | 2/3, 2/4, 3/4 | 12 | 20,203 / 6,120 (5,280 to 6,646) | 46 (29 to 73) | 0.0142 |
| 12 frozen traces | rules and judge | 3 | 80% (71% to 86%) | 5/6, 5/7, 6/7 | 7 | 9,778 / 4,610 (3,922 to 5,056) | 27 (13 to 46) | 0.0094 |

Approaches whose trials do not overlap: none.

<!-- end -->

### After a fix of what the judge was shown

T03, T11 and T12 were read again with the corrected view. The other nine texts did not change, so their readings are the first ones.

<!-- table: phase=post-fix; task=Task 5: evaluators; metric=recall -->

| Case | Approach | Trials | recall | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| 12 frozen traces | outcome only | 1 | 12% | 1/8 | 0 | 0 / 0 | 0 | - |
| 12 frozen traces | rules | 1 | 62% | 5/8 | 0 | 0 / 0 | 0.011 | - |
| 12 frozen traces | judge | 3 | 29% (25% to 38%) | 2/8, 2/8, 3/8 | 12 | 19,368 / 5,654 (4,431 to 6,433) | 36 (22 to 54) | 0.0133 |
| 12 frozen traces | rules and judge | 3 | 67% (62% to 75%) | 5/8, 5/8, 6/8 | 7 | 9,745 / 4,269 (3,031 to 5,001) | 26 (12 to 47) | 0.0088 |

Approaches whose trials do not overlap: judge and rules and judge.

<!-- end -->

<!-- table: phase=post-fix; task=Task 5: evaluators; metric=precision -->

| Case | Approach | Trials | precision | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| 12 frozen traces | outcome only | 1 | 100% | 1/1 | 0 | 0 / 0 | 0 | - |
| 12 frozen traces | rules | 1 | 100% | 5/5 | 0 | 0 / 0 | 0.011 | - |
| 12 frozen traces | judge | 3 | 89% (67% to 100%) | 2/2, 2/3, 3/3 | 12 | 19,368 / 5,654 (4,431 to 6,433) | 36 (22 to 54) | 0.0133 |
| 12 frozen traces | rules and judge | 3 | 94% (83% to 100%) | 5/5, 5/6, 6/6 | 7 | 9,745 / 4,269 (3,031 to 5,001) | 26 (12 to 47) | 0.0088 |

Approaches whose trials do not overlap: none.

<!-- end -->

## Task 5: one component removed, and half the calls

<!-- table: phase=final; clean=yes; task=Task 5: ablation, budget; metric=relations_correct -->

_No runs yet._

<!-- end -->

## Search with and without the metadata profile

See [retrieval_profiles.md](retrieval_profiles.md). The metadata profile stays off: it finds no reference passage that the default misses, and it moves the first one down in 21 of 38 queries and up in 5.

## Full story

<!-- table: phase=final; task=Full story; metric=checks_passed -->

_No runs yet._

<!-- end -->

## Round 1, kept apart

<!-- table: phase=development; task=Common cases; metric=passed -->

| Case | Approach | Trials | passed | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| C01 | baseline | 2 | 100% | 1/1, 1/1 | 8.5 (8 to 9) | 13,804 (13,521 to 14,087) / 3,925 (3,263 to 4,587) | 37 (30 to 44) | 0.0140 |
| C02 | baseline | 2 | 100% | 1/1, 1/1 | 3 | 3,961 (3,886 to 4,036) / 848 (828 to 867) | 9.6 (7.7 to 12) | 0.0033 |
| C03 | baseline | 2 | 100% | 1/1, 1/1 | 6.5 (6 to 7) | 10,511 (10,338 to 10,684) / 4,191 (4,149 to 4,233) | 27 (26 to 28) | 0.0136 |
| C04 | baseline | 2 | 100% | 1/1, 1/1 | 3.5 (3 to 4) | 5,718 (5,605 to 5,831) / 3,508 (3,074 to 3,942) | 19 (16 to 21) | 0.0105 |
| C05 | baseline | 2 | 100% | 1/1, 1/1 | 4 | 7,536 (7,436 to 7,636) / 2,684 (2,492 to 2,876) | 14 (13 to 16) | 0.0090 |
| C06 | baseline | 2 | 100% | 1/1, 1/1 | 3.5 (3 to 4) | 6,390 (5,551 to 7,228) / 1,580 (1,551 to 1,608) | 12 (8.8 to 16) | 0.0059 |
| C07 | baseline | 2 | 0% | 0/1, 0/1 | 7 | 12,662 (12,432 to 12,892) / 2,740 (2,561 to 2,920) | 29 (27 to 31) | 0.0106 |
| C08 | baseline | 2 | 100% | 1/1, 1/1 | 7.5 (7 to 8) | 14,255 (13,278 to 15,232) / 2,272 (2,158 to 2,386) | 29 (26 to 32) | 0.0100 |
| C09 | baseline | 2 | 50% (0% to 100%) | 1/1, 0/1 | 3 | 5,467 (5,291 to 5,643) / 2,556 (2,030 to 3,081) | 13 (10 to 15) | 0.0080 |
| C10 | baseline | 2 | 100% | 1/1, 1/1 | 8 (7 to 9) | 15,077 (14,078 to 16,076) / 4,540 (4,369 to 4,711) | 39 (36 to 42) | 0.0159 |
| C11 | baseline | 2 | 0% | 0/1, 0/1 | 3 | 4,196 (3,211 to 5,180) / 1,560 (1,429 to 1,692) | 10 (7.5 to 13) | 0.0052 |
| C12 | baseline | 2 | 100% | 1/1, 1/1 | 4 | 7,717 (7,686 to 7,748) / 2,259 (2,016 to 2,502) | 13 (13 to 13) | 0.0080 |
| C01 | proposed | 2 | 100% | 1/1, 1/1 | 8.5 (8 to 9) | 14,910 (13,735 to 16,086) / 6,052 (5,589 to 6,516) | 27 (26 to 28) | 0.0196 |
| C02 | proposed | 2 | 100% | 1/1, 1/1 | 3 | 3,796 (3,706 to 3,887) / 1,538 (1,174 to 1,901) | 13 (10 to 15) | 0.0050 |
| C03 | proposed | 2 | 100% | 1/1, 1/1 | 7 (6 to 8) | 10,530 (9,489 to 11,570) / 4,444 (3,847 to 5,040) | 35 (29 to 42) | 0.0143 |
| C04 | proposed | 2 | 100% | 1/1, 1/1 | 5.5 (5 to 6) | 8,809 (8,052 to 9,566) / 4,905 (3,829 to 5,981) | 30 (30 to 31) | 0.0149 |
| C05 | proposed | 2 | 100% | 1/1, 1/1 | 3.5 (3 to 4) | 6,352 (5,232 to 7,472) / 4,382 (3,988 to 4,776) | 19 (18 to 19) | 0.0129 |
| C06 | proposed | 2 | 100% | 1/1, 1/1 | 3.5 (3 to 4) | 6,248 (5,195 to 7,301) / 2,423 (2,308 to 2,538) | 14 (13 to 15) | 0.0079 |
| C07 | proposed | 2 | 50% (0% to 100%) | 0/1, 1/1 | 6 | 9,002 (8,314 to 9,690) / 2,872 (2,439 to 3,304) | 25 (24 to 26) | 0.0099 |
| C08 | proposed | 2 | 100% | 1/1, 1/1 | 6.5 (6 to 7) | 9,164 (8,089 to 10,240) / 1,401 (1,082 to 1,720) | 23 (21 to 26) | 0.0063 |
| C09 | proposed | 2 | 50% (0% to 100%) | 1/1, 0/1 | 5.5 (5 to 6) | 9,266 (7,237 to 11,295) / 4,904 (4,585 to 5,224) | 29 (29 to 30) | 0.0150 |
| C10 | proposed | 2 | 100% | 1/1, 1/1 | 8 (5 to 11) | 12,878 (8,878 to 16,878) / 4,487 (2,294 to 6,680) | 31 (20 to 43) | 0.0151 |
| C11 | proposed | 2 | 50% (0% to 100%) | 1/1, 0/1 | 3 | 3,148 (3,039 to 3,256) / 966 (902 to 1,031) | 12 (12 to 13) | 0.0034 |
| C12 | proposed | 2 | 100% | 1/1, 1/1 | 3.5 (3 to 4) | 5,784 (5,648 to 5,920) / 2,656 (2,634 to 2,678) | 18 (17 to 19) | 0.0084 |

Approaches whose trials do not overlap: none.

<!-- end -->

<!-- table: phase=development; clean=yes; task=Task 1: orchestration; metric=relations_correct -->

| Case | Approach | Trials | relations correct | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| first-brief | single | 1 | 67% | 6/9 | 6 | 19,325 / 4,282 | 41 | 0.0165 |
| first-brief | pipeline | 1 | 100% | 9/9 | 6 | 31,985 / 13,091 | 48 | 0.0423 |
| first-brief | adaptive | 1 | 44% | 4/9 | 8 | 38,136 / 9,478 | 50 | 0.0351 |
| hearing-reminder | single | 1 | 80% | 4/5 | 4 | 24,596 / 3,790 | 32 | 0.0169 |
| hearing-reminder | pipeline | 1 | 100% | 5/5 | 9 | 53,667 / 11,718 | 74 | 0.0454 |
| hearing-reminder | adaptive | 1 | 100% | 4/4 | 5 | 35,720 / 9,461 | 48 | 0.0344 |

Approaches whose trials do not overlap: none.

<!-- end -->

<!-- table: phase=development; clean=yes; task=Task 2: memory; metric=relations_correct -->

| Case | Approach | Trials | relations correct | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| payment-position | structured, gemini-3.1-flash-lite | 1 | 100% | 7/7 | 5 | 36,855 / 3,425 | 18 | 0.0144 |
| catch-up | structured, gemini-3.1-flash-lite | 1 | 75% | 6/8 | 4 | 25,388 / 3,514 | 22 | 0.0116 |
| payment-position | recent | 1 | 100% | 7/7 | 3 | 19,796 / 5,885 | 29 | 0.0207 |
| payment-position | full | 1 | 100% | 7/7 | 5 | 34,510 / 10,777 | 47 | 0.0373 |
| payment-position | summary | 1 | 100% | 7/7 | 9 | 23,805 / 9,509 | 44 | 0.0309 |
| payment-position | structured | 1 | 100% | 7/7 | 5 | 28,134 / 8,533 | 38 | 0.0298 |
| catch-up | recent | 1 | 100% | 8/8 | 5 | 31,398 / 8,897 | 37 | 0.0317 |
| catch-up | full | 1 | 75% | 6/8 | 4 | 49,928 / 6,940 | 28 | 0.0323 |
| catch-up | summary | 1 | 88% | 7/8 | 17 | 22,443 / 7,372 | 23 | 0.0252 |
| catch-up | structured | 1 | 62% | 5/8 | 4 | 22,160 / 4,255 | 30 | 0.0173 |

Approaches whose trials do not overlap: none.

<!-- end -->

<!-- table: phase=development; clean=yes; task=Task 3: investigation; metric=findings_correct -->

| Case | Approach | Trials | findings correct | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| R01 | one_shot | 1 | 33% | 1/3 | 6 | 20,074 / 6,691 | 37 | 0.0227 |
| R01 | iterative | 1 | 33% | 1/3 | 17 | 47,512 / 16,841 | 95 | 0.0564 |
| R01 | adversarial | 1 | 33% | 1/3 | 14 | 40,285 / 15,920 | 153 | 0.0519 |
| R02 | one_shot | 1 | 33% | 1/3 | 5 | 13,370 / 7,343 | 125 | 0.0224 |
| R02 | iterative | 1 | 100% | 3/3 | 8 | 20,747 / 7,976 | 39 | 0.0262 |
| R02 | adversarial | 1 | 67% | 2/3 | 12 | 32,169 / 19,264 | 74 | 0.0578 |
| R03 | adversarial | 1 | 67% | 2/3 | 7 | 45,247 / 12,678 | 47 | 0.0453 |

Approaches whose trials do not overlap: none.

<!-- end -->

## Repeats after a fix, kept apart

<!-- table: phase=post-fix; task=Common cases; metric=passed -->

| Case | Approach | Trials | passed | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| C07 | baseline | 1 | 100% | 1/1 | 5 | 9,971 / 1,785 | 18 | 0.0075 |
| C09 | baseline | 1 | 100% | 1/1 | 3 | 6,316 / 3,046 | 12 | 0.0095 |
| C11 | baseline | 1 | 0% | 0/1 | 3 | 3,803 / 808 | 44 | 0.0032 |
| C07 | proposed | 1 | 100% | 1/1 | 6 | 11,246 / 1,867 | 21 | 0.0080 |
| C09 | proposed | 1 | 100% | 1/1 | 5 | 8,066 / 3,050 | 58 | 0.0100 |
| C11 | proposed | 1 | 100% | 1/1 | 3 | 3,696 / 1,194 | 17 | 0.0041 |

Approaches whose trials do not overlap: none.

<!-- end -->
