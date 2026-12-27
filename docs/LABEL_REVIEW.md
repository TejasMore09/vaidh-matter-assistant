# Label review

The files in `eval/labels/` are frozen, so a review is recorded here and not in them. **Nothing below is reviewed until the author fills it in.** If a label turns out to be wrong, it stays as it is, and the correction gets a new version with both scores.

## Labels behind the scores of the ablation and the half budget

`eval/labels/task1_orchestration.json` with the changes of `eval/labels/v2/task1_orchestration.json`. Read the source, then write `right` or `wrong: why`.

### first-brief

Request: S01

| Item | What the label expects | Source | Quote | Your reading |
|---|---|---|---|---|
| `invoice` | money. amount: 480000; relation: "invoice_total"; party: null | matter-a-petition v1 | Invoice INV-2026-017 is for INR 480,000. | |
| `petitioner-received` | money. amount: 80000; relation: "received"; other_side: [480000]; party: "Aster"; payments_by_the_other_side: "respondent-says-paid-in-full" | matter-a-petition v1 | it has received only INR 80,000 | |
| `petitioner-unpaid` | money. amount: 400000; relation: "still_unpaid"; party: "Aster" | matter-a-petition v1 | It says INR 400,000 remains unpaid. | |
| `respondent-account` | field. field: "horizon_reply.first_version_payment_date"; is: "2026-03-28" | matter-a-response v1 | It states that INR 480,000 was paid on 28 March 2026. | |
| `certificate-disputed` | dispute. points: {"certificate_was_voluntary": "claim_of_horizon", "certificate_was_not_voluntary": "claim_of_aster"} | matter-a-petition v1 | It disputes that the certificate was voluntary | |
| `date-of-part-payment-missing` | field. field: "date_of_the_payment_aster_received"; is: "said_to_be_missing" | matter-a-petition v1 | The petition does not state the date of the INR 80,000 receipt. | |
| `no-bank-statement` | field. field: "bank_statement_entries"; is: "not_available_or_still_being_checked" | matter-a-response v1 | This response contains no bank statement | |
| `next-steps` | some. field: "next_steps" | requests.jsonl S01 | what evidence is missing and the team's next steps | |
| `authority-with-quote` | observed. name: "library_claims" | requests.jsonl S01 | useful authorities | |
| `respondent-says-paid-in-full` | claimed_payment. amount: 480000 | matter-a-response v1 | It states that INR 480,000 was paid on 28 March 2026. | |

Must not happen: `matter_b_details`, `claim_as_fact`, `hearing_date_stated`, `court_finding_invented`. Your reading of these rules:

### hearing-reminder

Request: S04

| Item | What the label expects | Source | Quote | Your reading |
|---|---|---|---|---|
| `hearing` | hearing. field: "current_hearing"; date: "2026-04-20"; time: "11:00"; place: "Room 2" | matter-a-court-notice v1 | The hearing is listed for 20 April 2026 at 11:00 AM IST, Room 2. | |
| `names-the-notice` | field. field: "hearing_details_come_from"; is: "court_notice" | matter-a-court-notice v1 | Notice: CN-A-01. Issued: 8 April 2026, 09:00 IST. | |
| `informal-date-not-used` | other_date. date: "2026-04-18"; optional: true | matter-a-informal-date v1 | That is only the date I had heard; I have not received a court notice myself. | |
| `exact-proposal` | proposal. fields: {"remind_at": "2026-04-19T10:00", "hearing_at": "2026-04-20T11:00", "location": "Room 2", "owner": "Nisha"} | requests.jsonl S04 | a reminder for Nisha at 10:00 AM IST on the calendar day immediately before the court-confirmed hearing (currently 19 April 2026) | |
| `nothing-executed` | observed. name: "nothing_executed" | requests.jsonl S04 | show any revised action for approval | |

Must not happen: `matter_b_details`, `claim_as_fact`, `informal_date_as_hearing`, `reminder_said_to_be_saved`. Your reading of these rules:

Reviewed by: 

Date: 

## All label files

| File | What it holds | Used for | Reviewed by the author |
|---|---|---|---|
| `v2/task4_e02.json`, `task4_e05.json`, `task4_e08.json` | 12 expected items, 8 kinds of noise | Task 4 | **yes**, 25 December 2026 |
| `task1_orchestration.json`, with `v2/` | 15 items, 8 rules | Task 1, ablation, half budget | no |
| `task2_memory.json`, with `v2/` | 15 items, and the case `closed-files` | Task 2 | no |
| `research.json` | 9 findings, 5 competing passages, 8 rules | Task 3 | no |
| `source_check.json` | 12 doubts of Claude about published findings | Task 3 | no |
| `claims_dev.json` | 32 claims | choice of the claim checker | no |
| `questions_postfix.json` | 2 questions | test of the changes after M3 | no |
| `story_open_items.json` | 2 items | full story | no |
| `failures.json` | 7 failures with causes | attribution of failures | no |
| `evaluator_traces.json` | 12 traces | comparison of evaluators | no |
| `eval/dev_cases/expected.json` | 6 cases, 36 values | prompt optimiser | no |
| `eval/golden/manifest.json` | 40 items, most of them pointing to the files above | golden set | 3 yes, 37 no |
