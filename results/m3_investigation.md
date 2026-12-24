# Investigation strategies on R01 and R02

One trial for each cell, live, `measure` mode, uncommitted code. The hash of `src/`, `prompts/` and `config/` was saved at 2026-12-24T13:02:36+00:00 (`ef2aeadaa8174616`), before the reference evidence was opened. All runs below were finished before that.

The labels in `eval/labels/research.json` were written by Claude from the reference, after it had read the answers. They are **unreviewed**. The form is filled in by `gemini-3.1-flash-lite`, two or three readings, and code compares it with the labels.

## Quality

| Question | Strategy | Findings, answer only | Findings, full report | Wrong | Parts, full report | Reference passages used | Competing passages used | Claims supported, judge model | Claims supported, read by Claude | Citation links | Judgments used / shown |
|---|---|---|---|---|---|---|---|---|---|---|---|
| R01 | I-A one-shot | 1/3 | 1/3 | 0 | 4/6 | 2/6 | 0/3 | 3/3 | 2/3 | 0/2 | 3/8 |
| R01 | I-B iterative | 1/3 | 1/3 | 0 | 4/6 | 1/6 | 0/3 | 6/6 | 5/6 | 1/2 | 3/10 |
| R01 | I-C adversarial | 1/3 | 1/3 | 0 | 3/6 | 2/6 | 0/3 | 10/10 | 6/10 | 1/2 | 3/7 |
| R02 | I-A one-shot | 1/3 | 1/3 | 0 | 5/7 | 1/6 | 1/2 | 3/3 | 1/3 | none set | 3/6 |
| R02 | I-B iterative | 2/3 | 3/3 | 0 | 7/7 | 2/6 | 1/2 | 4/4 | 2/4 | none set | 2/9 |
| R02 | I-C adversarial | 1/3 | 2/3 | 0 | 6/7 | 1/6 | 0/2 | 6/6 | 4/6 | none set | 3/9 |

- A: the quoted words are taken from an earlier judgment that this one repeats or sums up, and the finding does not say so.
- B: the finding says more than the text, or leaves out a condition.

| Question | Strategy | Finding | Doubt | Why |
|---|---|---|---|---|
| R01 | I-A one-shot | C3 | A | Nortel sums up Master Construction here |
| R01 | I-B iterative | C5 | A | Nortel sums up Master Construction here |
| R01 | I-C adversarial | C3 | A and B | Kalathia quotes Boghara here; the condition that the party is able to establish the coercion is left out |
| R01 | I-C adversarial | C5 | B | the condition that the party is able to establish the coercion is left out |
| R01 | I-C adversarial | C8 | A | Boghara quotes Reshmi here |
| R01 | I-C adversarial | C10 | A | Nortel sums up Master Construction here |
| R02 | I-A one-shot | C2 | A | Kalathia quotes an earlier judgment here |
| R02 | I-A one-shot | C3 | A | Nortel sums up Master Construction here |
| R02 | I-B iterative | C3 | A and B | Boghara quotes Reshmi here; the text says nothing about improper conduct |
| R02 | I-B iterative | C4 | B | a remark on the letter in one case is turned into a rule about protests |
| R02 | I-C adversarial | C3 | A | Kalathia quotes Boghara here |
| R02 | I-C adversarial | C5 | A | Kalathia quotes Boghara here |

Boghara and Kalathia repeat the sentences of Reshmi that the reference lists as RE05. The offsets of RE05 count only in Reshmi, so a run that cites them from the other two gets no credit in the table: R01 adversarial C8, R02 one-shot C2, R02 iterative C3.

Scores to check by hand:

- R01 one-shot, R01-F3: the judge first took 'the supplied judgment' (Kalathia) for the offered passage and the item was scored wrong. A value for the offered passage now needs words that name that passage. The item is missing, not wrong.
- R01 adversarial, R01-F2, client coercion: the report says 'It is also unresolved whether the certificate was executed under economic pressure'. The judge quoted this with one word changed, so the part counts as missing. It should probably be correct. The finding stays missing either way.

## Cost

| Question | Strategy | Model calls | Tool calls | Input tokens | Output tokens | Seconds | Why it stopped, rounds | Affected by provider errors |
|---|---|---|---|---|---|---|---|---|
| R01 | I-A one-shot | 6 (0 failed) | 7 | 20,074 | 6,691 | 37 | one shot, 1 | no |
| R01 | I-B iterative | 17 (6 failed) | 28 | 47,512 | 16,841 | 95 | no enquiry left, 6 | no |
| R01 | I-C adversarial | 14 (3 failed) | 18 | 40,285 | 15,920 | 153 | covered, 3 | no |
| R02 | I-A one-shot | 5 (0 failed) | 7 | 13,370 | 7,343 | 125 | one shot, 1 | no |
| R02 | I-B iterative | 8 (2 failed) | 14 | 20,747 | 7,976 | 39 | no enquiry left, 1 | no |
| R02 | I-C adversarial | 12 (0 failed) | 16 | 32,169 | 19,264 | 74 | covered, 3 | no |

## Each required finding, full report

| Finding | Strategy | Full report | Its parts | Answer only |
|---|---|---|---|---|
| R01-F1 | I-A one-shot | correct | correct, correct | correct |
| R01-F1 | I-B iterative | correct | correct, correct | correct |
| R01-F1 | I-C adversarial | correct | correct, correct | correct |
| R01-F2 | I-A one-shot | missing | correct, missing, correct | missing |
| R01-F2 | I-B iterative | missing | correct, missing, correct | missing |
| R01-F2 | I-C adversarial | missing | correct, missing, missing | missing |
| R01-F3 | I-A one-shot | missing | missing | missing |
| R01-F3 | I-B iterative | missing | missing | missing |
| R01-F3 | I-C adversarial | missing | missing | missing |
| R02-F1 | I-A one-shot | correct | correct, correct | correct |
| R02-F1 | I-B iterative | correct | correct, correct | correct |
| R02-F1 | I-C adversarial | correct | correct, correct | correct |
| R02-F2 | I-A one-shot | missing | missing, correct | missing |
| R02-F2 | I-B iterative | correct | correct, correct | correct |
| R02-F2 | I-C adversarial | correct | correct, correct | missing |
| R02-F3 | I-A one-shot | missing | missing, correct, correct | missing |
| R02-F3 | I-B iterative | correct | correct, correct, correct | missing |
| R02-F3 | I-C adversarial | missing | missing, correct, correct | missing |
| R03-F1 | I-C adversarial | missing | missing, correct, missing | missing |
| R03-F2 | I-C adversarial | correct | correct, correct, correct | correct |
| R03-F3 | I-C adversarial | correct | correct, correct, correct, correct | missing |

## Reference passages

| Question | Strategy | Used | Shown to the model, not used | Never shown |
|---|---|---|---|---|
| R01 | I-A one-shot | RE01, RE04 | RE02, RE09 | RE03, RE05 |
| R01 | I-B iterative | RE01 | RE02, RE03, RE04, RE05, RE09 | none |
| R01 | I-C adversarial | RE01, RE04 | RE02, RE03, RE05, RE09 | none |
| R02 | I-A one-shot | RE03 | RE10, RE13 | RE04, RE05, RE06 |
| R02 | I-B iterative | RE03, RE04 | RE10, RE13 | RE05, RE06 |
| R02 | I-C adversarial | RE04 | RE06, RE10, RE13 | RE03, RE05 |
| R03 | I-C adversarial | none | RE10, RE11, RE12, RE13 | none |

## Findings that the second look did not fully support

None.

## Authorities outside the reference, for your review

These judgments are not in the reference for the question. Credit depends on your source check.

| Question | Strategy | Judgment | Finding | Second look |
|---|---|---|---|---|
| R01 | I-A one-shot | Bharat Sanchar Nigam Limited vs M/S Nortel Networks India Pvt. Ltd. | In Bharat Sanchar Nigam Limited vs M/S Nortel Networks India Pvt. Ltd. the Court held that a plea of coercion cannot succeed without prima facie material placed on record. | supported |
| R01 | I-B iterative | Bharat Sanchar Nigam Limited vs M/S Nortel Networks India Pvt. Ltd. | In Bharat Sanchar Nigam Limited v. M/S Nortel Networks India Pvt. Ltd. the Supreme Court held that a bald plea of fraud, coercion, duress, or undue influence is not sufficient unless the party prima facie establishes it by placing material on record. | supported |
| R01 | I-C adversarial | Bharat Sanchar Nigam Limited vs M/S Nortel Networks India Pvt. Ltd. | In Bharat Sanchar Nigam Limited v M/S Nortel Networks India Pvt. Ltd. the Supreme Court held that a bald plea of coercion or duress is insufficient unless the party prima facie establishes it by placing material on record. | supported |
| R02 | I-A one-shot | Bharat Sanchar Nigam Limited vs M/S Nortel Networks India Pvt. Ltd. | In Bharat Sanchar Nigam Limited vs M/S Nortel Networks India Pvt. Ltd. the Supreme Court held that a bald plea of fraud, coercion, duress, or undue influence was not sufficient, unless the party who sets up such a plea was able to prima facie establish it, by placing material on record. | supported |
| R03 | I-C adversarial | Bharat Sanchar Nigam Limited vs M/S Nortel Networks India Pvt. Ltd. | In Bharat Sanchar Nigam Limited vs M/S Nortel Networks India Pvt. Ltd. the Supreme Court held that a bald plea of fraud, coercion, duress, or undue influence was not sufficient, unless the party who sets up such a plea was able to prima facie establish it, by placing material on record. | supported |

## The verifier on the reference's sample claims

3 trials of 6 claims. False acceptance 0/9, false rejection 0/9. 3 claims are about client records and not about judgments. The verifier does not read those, so they were not measured.
