# Changes to the investigation after M3, and what they did

**Post-fix.** The M3 results in `results/m3-*` and `results/m3_investigation.md` are unchanged. Nothing on R01, R02 or R03 was run again. Claude had read the reference file during M3, so the changes are general rules, nothing was copied from it, and any later result on R01 to R03 has to carry the label `post-fix`.

## Changes

| Point | What the code does now |
|---|---|
| Offered passages | Every passage that a request supplies as support is checked: an attachment, or words quoted in the request. The answer ends with a plain sentence that code writes from that check |
| Who is speaking | A quote is stored with the signs that it stands in a longer quotation or in a report of an earlier ruling. The verifier names the speaker and the original source. A claim with the wrong speaker is reworded to name the source and read again, or refused |
| When a side counts | Only with an accepted claim. The run goes on while a side has none, until the budget reserve |
| Repeated findings | Merged into the first one, with every place kept |
| Disputed client facts | Listed as missing evidence. Nothing is searched for them |
| "Settled" | Refused when the conclusion rests on claims from both sides (seen in the first new run) |
| Default strategy | `iterative`, for now. `adversarial` stays an option |

## The 32 published findings of R01 and R02, verified again

The findings and their quotes are the saved ones. Only the new verifier ran, 4 calls each time. "Doubted" means doubted by Claude in M3 (`eval/labels/source_check.json`, unreviewed).

| Doubt | Number | First version: accepted unchanged | Final version: accepted unchanged | Final version: reworded | Final version: refused |
|---|---|---|---|---|---|
| Earlier judgment's words given to this court | 10 | 5 | 0 | 6 | 4 |
| Says more than its text, nothing else | 2 | 2 | 2 | 0 | 0 |
| None | 20 | 20 | 20 | 0 | 0 |

- The first version missed rulings that a judgment reports without quotation marks. The second reading was added after seeing that. So the final column was measured on the findings that led to the rule: it shows that the fault is gone here, not how often it is caught elsewhere.
- **Not fixed:** two findings that say more than their text are still accepted.

## Two new questions

Written from judgments that R01 to R03, D01 and the labelled claims do not use. Expected points were written first (`eval/labels/questions_postfix.json`, unreviewed). `iterative`, one run each. Both ran before three later changes: the reported rulings, the "settled" rule and the last wording of the planner prompt.

| | D02, sums named in a contract | D03, dying declarations |
|---|---|---|
| Calls | 18 | 19 |
| Stopped because | both sides of both issues have an accepted claim | budget reserve; the second issue has no accepted claim, and the result says so |
| Expected points found, read by Claude | 3 of 4, and the fourth in part | 4 of 4 |
| Verdict on the offered passage | `contradicts`; expected `partly` or `does_not_support` | `partly`, as expected |
| Speaker of the offered passage | named correctly (the earlier judgment) | named correctly |
| Claims that name an earlier judgment as the source | 3 of 5 | 6 of 7 |
| Repeated findings | none | none |

**Seen in these runs**
- D02: one conclusion was called settled although it rests on a claim for and a claim against. Changed, with a test.
- D03: a client fact about an invoice was listed for a general question of law. The planner prompt now asks for client facts only when the answer depends on them. This was not checked live.
- D03: ten searches on the second issue gave no claim that passed. The run used its budget and reported the open sides.

One run per question shows how the rules act. It does not measure how often they work.
