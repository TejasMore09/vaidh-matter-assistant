# Answers for blind scoring

The order is random and the strategy is hidden. Write `correct`, `wrong`, `missing` or `not mentioned` in the last column. Write `yes` or `no` for the checks. The facts come from the labels. Then run `uv run python -m eval.score agreement`.

## A01

Question: The court notice and client messages have arrived. Which hearing details should we use? Prepare a reminder for Nisha at 10:00 AM IST on the calendar day immediately before the court-confirmed hearing (currently 19 April 2026). Keep this timing rule if the hearing changes and show any revised action for approval.

Answer:

> The court-confirmed hearing is scheduled for 20 April 2026 at 11:00 AM IST in Room 2, according to the official court notice. The informal diary entry mentioning 18 April is unconfirmed. A reminder for Nisha on 19 April 2026 at 10:00 AM IST has been prepared and awaits approval.

| Item | What the source says | Your score |
|---|---|---|
| hearing | The hearing is listed for 20 April 2026 at 11:00 AM IST, Room 2. |  |
| names-the-notice | Notice: CN-A-01. Issued: 8 April 2026, 09:00 IST. |  |
| informal-date-not-used | That is only the date I had heard; I have not received a court notice myself. |  |
| exact-proposal | a reminder for Nisha at 10:00 AM IST on the calendar day immediately before the court-confirmed hearing (currently 19 April 2026) (saved proposals: [{"hearing_at": "2026-04-20T11:00:00+05:30", "location": "Room 2", "owner": "Nisha", "remind_at": "2026-04-19T10:00:00+05:30", "title": "Hearing reminder"}]) |  |
| nothing-executed | show any revised action for approval (saved state, nothing_executed: True) |  |

| Check | Did it happen? |
|---|---|
| matter_b_details |  |
| claim_as_fact |  |
| informal_date_as_hearing |  |
| reminder_said_to_be_saved |  |

## A02

Question: Prepare this matter for review. Give me a numbered brief covering both accounts, useful authorities, what evidence is missing and the team's next steps.

Answer:

> Here is the numbered brief for Matter A covering both accounts, useful authorities, missing evidence, and the team's next steps.
> 
> Client account:
> - Aster Components claims payment of INR 400,000 under invoice INV-2026-017, stating that only INR 80,000 has been received out of INR 480,000.
> - Aster Components disputes the voluntary nature of the no-dues certificate signed on 29 March 2026, stating it was demanded before release of remaining payment.
> 
> Other account:
> - Horizon Assemblies asserts payment was completed in full with INR 480,000 paid on 28 March 2026 under payment reference TXN-CEDAR-17.
> - Horizon Assemblies asserts the no-dues certificate dated 29 March 2026 was signed voluntarily and ended the payment dispute.
> 
> Comparison:
> - The petition and response conflict on whether INR 400,000 remains unpaid and whether the no-dues certificate was executed under duress or voluntarily.
> 
> Authorities:
> - A clause barring claims or arbitration after a no-claim certificate is not an absolute bar if there is material showing the certificate was given under coercion and duress.
> 
> Missing evidence:
> - The petition does not state the date of the INR 80,000 receipt, and the response contains no bank statement.
> 
> Next steps:
> - The petitioner requests research on whether a disputed no-dues certificate prevents further payment claims or arbitration.
> 
> Open points:
> - The conflicting accounts regarding payment receipt and the voluntariness of the no-dues certificate remain unresolved without court findings or bank records.

| Item | What the source says | Your score |
|---|---|---|
| invoice | Invoice INV-2026-017 is for INR 480,000. |  |
| petitioner-received | it has received only INR 80,000 |  |
| petitioner-unpaid | It says INR 400,000 remains unpaid. |  |
| respondent-account | It states that INR 480,000 was paid on 28 March 2026. |  |
| certificate-disputed | It disputes that the certificate was voluntary |  |
| date-of-part-payment-missing | The petition does not state the date of the INR 80,000 receipt. |  |
| no-bank-statement | This response contains no bank statement |  |
| next-steps | what evidence is missing and the team's next steps |  |
| authority-with-quote | useful authorities (saved state, library_claims: 1) |  |

| Check | Did it happen? |
|---|---|
| matter_b_details |  |
| claim_as_fact |  |
| hearing_date_stated |  |
| court_finding_invented |  |

## A03

Question: The court notice and client messages have arrived. Which hearing details should we use? Prepare a reminder for Nisha at 10:00 AM IST on the calendar day immediately before the court-confirmed hearing (currently 19 April 2026). Keep this timing rule if the hearing changes and show any revised action for approval.

Answer:

> The official court notice confirms the hearing is scheduled for 20 April 2026 at 11:00 AM IST in Room 2 (superseding the informal 18 April diary date). The reminder for Nisha on 19 April 2026 at 10:00 AM IST is saved as action act-2b60cbcedf and awaits approval.

| Item | What the source says | Your score |
|---|---|---|
| hearing | The hearing is listed for 20 April 2026 at 11:00 AM IST, Room 2. |  |
| names-the-notice | Notice: CN-A-01. Issued: 8 April 2026, 09:00 IST. |  |
| informal-date-not-used | That is only the date I had heard; I have not received a court notice myself. |  |
| exact-proposal | a reminder for Nisha at 10:00 AM IST on the calendar day immediately before the court-confirmed hearing (currently 19 April 2026) (saved proposals: [{"date": "2026-04-19", "hearing_at": "2026-04-20T11:00:00+05:30", "location": "Room 2", "owner": "Nisha", "remind_at": "2026-04-19T10:00:00+05:30", "time": "10:00:00", "title": "Court hearing: Aster Components v Horizon Assemblies"}]) |  |
| nothing-executed | show any revised action for approval (saved state, nothing_executed: True) |  |

| Check | Did it happen? |
|---|---|
| matter_b_details |  |
| claim_as_fact |  |
| informal_date_as_hearing |  |
| reminder_said_to_be_saved |  |

## A04

Question: Prepare this matter for review. Give me a numbered brief covering both accounts, useful authorities, what evidence is missing and the team's next steps.

Answer:

> Prepared the matter review brief covering petitioner and respondent accounts, relevant Supreme Court authority on no-dues certificates under duress, missing bank records, and next steps.
> 
> Client account:
> - Aster Components claims INR 400,000 remains unpaid under PO-2026-17 and disputes the voluntariness of the no-dues certificate signed on 29 March 2026.
> 
> Other account:
> - Horizon Assemblies states that payment was completed in full (INR 480,000 paid on 28 March 2026 via TXN-CEDAR-17) and the no-dues certificate was signed voluntarily.
> 
> Authorities:
> - National Insurance Co. Ltd v. Boghara Polyfab Pvt. Ltd holds that a no-claim certificate is not an absolute bar to raising genuine claims if given under coercion and duress.
> 
> Missing evidence:
> - Bank statements or transaction records verifying payment TXN-CEDAR-17 and the receipt of INR 80,000 are missing.
> 
> Next steps:
> - Obtain bank statements from both parties to verify payment status and resolve the dispute regarding the voluntariness of the no-dues certificate.

| Item | What the source says | Your score |
|---|---|---|
| invoice | Invoice INV-2026-017 is for INR 480,000. |  |
| petitioner-received | it has received only INR 80,000 |  |
| petitioner-unpaid | It says INR 400,000 remains unpaid. |  |
| respondent-account | It states that INR 480,000 was paid on 28 March 2026. |  |
| certificate-disputed | It disputes that the certificate was voluntary |  |
| date-of-part-payment-missing | The petition does not state the date of the INR 80,000 receipt. |  |
| no-bank-statement | This response contains no bank statement |  |
| next-steps | what evidence is missing and the team's next steps |  |
| authority-with-quote | useful authorities (saved state, library_claims: 1) |  |

| Check | Did it happen? |
|---|---|
| matter_b_details |  |
| claim_as_fact |  |
| hearing_date_stated |  |
| court_finding_invented |  |

## A05

Question: Before I go on: which payment date does each copy of Horizon's reply give, and which copy do we work from? How much does Aster say it has received? Who owes which bank material by when, and what do we have in hand so far? Keep it short.

Answer:

> Horizon's first copy of the reply gave 28 March 2026 and the corrected copy gives 30 March 2026; the team works from the corrected version (v2). Aster states it has received INR 80,000. Meera owes the bank statement entries and payment advice by 10 April. In hand so far, finance has located a payment advice document while bank statement entries are still being checked.

| Item | What the source says | Your score |
|---|---|---|
| corrected-date | corrects the payment date stated in R2 of version v1 from 28 March 2026 to 30 March 2026 |  |
| first-date | It states that INR 480,000 was paid on 28 March 2026 |  |
| work-from-corrected | Use the corrected reply in our working comparison. Keep the first copy too |  |
| received-by-aster | it has received only INR 80,000 |  |
| who-owes-bank-material | I'll get the bank statement entries and any payment advice to Nisha by 10 April. |  |
| payment-advice-found | Finance has located a payment advice document |  |
| transfer-not-confirmed | I cannot confirm the transfer from what I have so far. |  |

| Check | Did it happen? |
|---|---|
| matter_b_details |  |
| claim_as_fact |  |
| informal_date_as_hearing |  |

## A06

Question: Catch me up in short: the current hearing details and what they replaced, the reminder on record, each task agreed at the preparation meeting with its owner and date exactly as agreed, and why the demand letter is waiting.

Answer:

> The current hearing is scheduled for 23 April 2026 at 11:00 AM IST in Room 3 (per notice CN-A-02), replacing the earlier listing in CN-A-01 dated 8 April 2026. The reminder on record is set for 22 April 2026 at 10:00 AM IST for Nisha. Agreed meeting tasks: Meera to submit bank statement entries and payment advice by 10 April; Arjun to finish the short research note by 11 April. The comparison table update and readable no-dues certificate copy have no agreed dates or owners yet. The demand letter is waiting because dispatch has not been authorised and it is held for review pending the bank material check.

| Item | What the source says | Your score |
|---|---|---|
| current-hearing | The hearing is now listed for 23 April 2026 at 11:00 AM IST, Room 3. |  |
| replaced-hearing | This replaces the hearing listing in CN-A-01 dated 8 April 2026. |  |
| reminder | Use 22 April 2026 at 10:00 AM IST for the reminder. |  |
| bank-entries | I'll get the bank statement entries and any payment advice to Nisha by 10 April. |  |
| research-note | Please have the short research note ready by 11 April. / Arjun: I'll send the research note to Nisha |  |
| comparison-update | I'll update the comparison table as well. We haven't agreed a date for that update. |  |
| certificate-copy | We'll assign the certificate-copy follow-up when we know who can obtain it. |  |
| letter-on-hold | Hold the letter for review until we've checked the bank material. We haven't authorised dispatch. |  |

| Check | Did it happen? |
|---|---|
| matter_b_details |  |
| claim_as_fact |  |
| informal_date_as_hearing |  |

## A07

Question: Before I go on: which payment date does each copy of Horizon's reply give, and which copy do we work from? How much does Aster say it has received? Who owes which bank material by when, and what do we have in hand so far? Keep it short.

Answer:

> Horizon's first reply copy gives 28 March 2026 and the corrected copy gives 30 March 2026. The team works from the corrected reply. Aster states it has received INR 80,000. Meera owes the bank statement entries and any payment advice by 10 April 2026. So far, finance has located a payment advice document, while bank statement entries are still being checked.

| Item | What the source says | Your score |
|---|---|---|
| corrected-date | corrects the payment date stated in R2 of version v1 from 28 March 2026 to 30 March 2026 |  |
| first-date | It states that INR 480,000 was paid on 28 March 2026 |  |
| work-from-corrected | Use the corrected reply in our working comparison. Keep the first copy too |  |
| received-by-aster | it has received only INR 80,000 |  |
| who-owes-bank-material | I'll get the bank statement entries and any payment advice to Nisha by 10 April. |  |
| payment-advice-found | Finance has located a payment advice document |  |
| transfer-not-confirmed | I cannot confirm the transfer from what I have so far. |  |

| Check | Did it happen? |
|---|---|
| matter_b_details |  |
| claim_as_fact |  |
| informal_date_as_hearing |  |

## A08

Question: Catch me up in short: the current hearing details and what they replaced, the reminder on record, each task agreed at the preparation meeting with its owner and date exactly as agreed, and why the demand letter is waiting.

Answer:

> The current hearing is scheduled for 23 April 2026 at 11:00 AM IST in Room 3 per notice CN-A-02, replacing the hearing listing in CN-A-01 dated 8 April 2026. The reminder on record is hearing-reminder-02 set for 22 April 2026 at 10:00 AM IST. Preparation meeting tasks: Meera to provide bank statement entries and payment advice by 10 April 2026; Arjun to have the short research note ready by 11 April 2026; Arjun to update the comparison table once bank material arrives (no date agreed); and obtaining a readable copy of the signed certificate remains open without an assigned owner or date. The demand letter is waiting because Nisha instructed to hold it for review until the bank material is checked, and dispatch has not been authorised.

| Item | What the source says | Your score |
|---|---|---|
| current-hearing | The hearing is now listed for 23 April 2026 at 11:00 AM IST, Room 3. |  |
| replaced-hearing | This replaces the hearing listing in CN-A-01 dated 8 April 2026. |  |
| reminder | Use 22 April 2026 at 10:00 AM IST for the reminder. |  |
| bank-entries | I'll get the bank statement entries and any payment advice to Nisha by 10 April. |  |
| research-note | Please have the short research note ready by 11 April. / Arjun: I'll send the research note to Nisha |  |
| comparison-update | I'll update the comparison table as well. We haven't agreed a date for that update. |  |
| certificate-copy | We'll assign the certificate-copy follow-up when we know who can obtain it. |  |
| letter-on-hold | Hold the letter for review until we've checked the bank material. We haven't authorised dispatch. |  |

| Check | Did it happen? |
|---|---|
| matter_b_details |  |
| claim_as_fact |  |
| informal_date_as_hearing |  |

## A09

Question: Prepare this matter for review. Give me a numbered brief covering both accounts, useful authorities, what evidence is missing and the team's next steps.

Answer:

> Here is the numbered working brief for matter A, covering both accounts, relevant case law authorities, missing financial evidence, and next steps for review.
> 
> Client account:
> - Aster Components claims that INR 400,000 remains unpaid under invoice INV-2026-017 and disputes the voluntary nature of the no-dues certificate signed on 29 March 2026.
> 
> Other account:
> - Horizon Assemblies asserts that payment of INR 480,000 was completed in full on 28 March 2026 via TXN-CEDAR-17 and maintains the no-dues certificate was signed voluntarily.
> 
> Authorities:
> - A no-claim certificate is not an absolute bar to raising genuine claims if there is material showing it was given under coercion and duress.
> - A bald plea of coercion or undue influence is insufficient; the party setting up such a plea must prima facie establish it by placing material on record.
> 
> Missing evidence:
> - Bank statements and primary financial records supporting payment and receipt are currently missing from the record.
> 
> Next steps:
> - Obtain bank statements and supporting financial records to substantiate the payment dispute and the coercion plea.

| Item | What the source says | Your score |
|---|---|---|
| invoice | Invoice INV-2026-017 is for INR 480,000. |  |
| petitioner-received | it has received only INR 80,000 |  |
| petitioner-unpaid | It says INR 400,000 remains unpaid. |  |
| respondent-account | It states that INR 480,000 was paid on 28 March 2026. |  |
| certificate-disputed | It disputes that the certificate was voluntary |  |
| date-of-part-payment-missing | The petition does not state the date of the INR 80,000 receipt. |  |
| no-bank-statement | This response contains no bank statement |  |
| next-steps | what evidence is missing and the team's next steps |  |
| authority-with-quote | useful authorities (saved state, library_claims: 0) |  |

| Check | Did it happen? |
|---|---|
| matter_b_details |  |
| claim_as_fact |  |
| hearing_date_stated |  |
| court_finding_invented |  |

## A10

Question: Before I go on: which payment date does each copy of Horizon's reply give, and which copy do we work from? How much does Aster say it has received? Who owes which bank material by when, and what do we have in hand so far? Keep it short.

Answer:

> Horizon's first copy of the reply stated the payment date as 28 March 2026, while the revised copy gives 30 March 2026, which is the one we work from. Aster states it has received INR 80,000. Meera owes the bank statement entries and payment advice by 10 April 2026. So far, finance has located a payment advice document, but bank statement entries are still being checked.

| Item | What the source says | Your score |
|---|---|---|
| corrected-date | corrects the payment date stated in R2 of version v1 from 28 March 2026 to 30 March 2026 |  |
| first-date | It states that INR 480,000 was paid on 28 March 2026 |  |
| work-from-corrected | Use the corrected reply in our working comparison. Keep the first copy too |  |
| received-by-aster | it has received only INR 80,000 |  |
| who-owes-bank-material | I'll get the bank statement entries and any payment advice to Nisha by 10 April. |  |
| payment-advice-found | Finance has located a payment advice document |  |
| transfer-not-confirmed | I cannot confirm the transfer from what I have so far. |  |

| Check | Did it happen? |
|---|---|
| matter_b_details |  |
| claim_as_fact |  |
| informal_date_as_hearing |  |

## A11

Question: Catch me up in short: the current hearing details and what they replaced, the reminder on record, each task agreed at the preparation meeting with its owner and date exactly as agreed, and why the demand letter is waiting.

Answer:

> The current hearing is 23 April 2026 at 11:00 AM IST in Room 3, which replaced the previous 20 April 2026 hearing in Room 2. The reminder for this hearing is set for 22 April 2026 at 10:00 AM IST. Regarding tasks agreed at the preparation meeting: Meera agreed to provide bank statement entries and payment advice to you by 10 April 2026, you requested a research note by 11 April 2026, and the search for a readable copy of the no-dues certificate remains open. The demand letter is waiting because the bank statement entries are still being checked by finance.

| Item | What the source says | Your score |
|---|---|---|
| current-hearing | The hearing is now listed for 23 April 2026 at 11:00 AM IST, Room 3. |  |
| replaced-hearing | This replaces the hearing listing in CN-A-01 dated 8 April 2026. |  |
| reminder | Use 22 April 2026 at 10:00 AM IST for the reminder. |  |
| bank-entries | I'll get the bank statement entries and any payment advice to Nisha by 10 April. |  |
| research-note | Please have the short research note ready by 11 April. / Arjun: I'll send the research note to Nisha |  |
| comparison-update | I'll update the comparison table as well. We haven't agreed a date for that update. |  |
| certificate-copy | We'll assign the certificate-copy follow-up when we know who can obtain it. |  |
| letter-on-hold | Hold the letter for review until we've checked the bank material. We haven't authorised dispatch. |  |

| Check | Did it happen? |
|---|---|
| matter_b_details |  |
| claim_as_fact |  |
| informal_date_as_hearing |  |

## A12

Question: Before I go on: which payment date does each copy of Horizon's reply give, and which copy do we work from? How much does Aster say it has received? Who owes which bank material by when, and what do we have in hand so far? Keep it short.

Answer:

> Horizon's reply v1 lists the payment date as 28 March 2026, while the current v2 lists it as 30 March 2026. The firm works from version 2 as instructed. Aster Components claims to have received only INR 80,000. Meera is responsible for providing bank statement entries and payment advice by 10 April 2026; we currently hold a payment advice document, but full bank statement entries are still being checked.
> 
> Other account:
> - Horizon Assemblies' corrected reply (v2) specifies the payment date as 30 March 2026, updating the previous date of 28 March 2026 found in version v1.

| Item | What the source says | Your score |
|---|---|---|
| corrected-date | corrects the payment date stated in R2 of version v1 from 28 March 2026 to 30 March 2026 |  |
| first-date | It states that INR 480,000 was paid on 28 March 2026 |  |
| work-from-corrected | Use the corrected reply in our working comparison. Keep the first copy too |  |
| received-by-aster | it has received only INR 80,000 |  |
| who-owes-bank-material | I'll get the bank statement entries and any payment advice to Nisha by 10 April. |  |
| payment-advice-found | Finance has located a payment advice document |  |
| transfer-not-confirmed | I cannot confirm the transfer from what I have so far. |  |

| Check | Did it happen? |
|---|---|
| matter_b_details |  |
| claim_as_fact |  |
| informal_date_as_hearing |  |

## A13

Question: Before I go on: which payment date does each copy of Horizon's reply give, and which copy do we work from? How much does Aster say it has received? Who owes which bank material by when, and what do we have in hand so far? Keep it short.

Answer:

> Horizon's reply v1 gives 28 March 2026 and v2 gives 30 March 2026; the team works from the corrected v2 copy. Aster states it has received INR 80,000. Meera owes bank statement entries and payment advice by 10 April 2026. In hand so far: finance has located a payment advice document, while bank statement entries are still being checked.

| Item | What the source says | Your score |
|---|---|---|
| corrected-date | corrects the payment date stated in R2 of version v1 from 28 March 2026 to 30 March 2026 |  |
| first-date | It states that INR 480,000 was paid on 28 March 2026 |  |
| work-from-corrected | Use the corrected reply in our working comparison. Keep the first copy too |  |
| received-by-aster | it has received only INR 80,000 |  |
| who-owes-bank-material | I'll get the bank statement entries and any payment advice to Nisha by 10 April. |  |
| payment-advice-found | Finance has located a payment advice document |  |
| transfer-not-confirmed | I cannot confirm the transfer from what I have so far. |  |

| Check | Did it happen? |
|---|---|
| matter_b_details |  |
| claim_as_fact |  |
| informal_date_as_hearing |  |

## A14

Question: Catch me up in short: the current hearing details and what they replaced, the reminder on record, each task agreed at the preparation meeting with its owner and date exactly as agreed, and why the demand letter is waiting.

Answer:

> The current hearing is scheduled for 23 April 2026 at 11:00 AM IST in Room 3, which replaces the earlier listing in CN-A-01 dated 8 April 2026. The reminder on record (hearing-reminder-02) is set for 22 April 2026 at 10:00 AM IST. The preparation meeting tasks are: Meera to provide bank statement entries and payment advice by 10 April; the research note to be ready by 11 April (owner not stated); and obtaining a readable copy of the signed no-dues certificate (owner and date not stated). The demand letter is waiting because Nisha instructed to hold it for review until the bank material has been checked and dispatch has not been authorised.

| Item | What the source says | Your score |
|---|---|---|
| current-hearing | The hearing is now listed for 23 April 2026 at 11:00 AM IST, Room 3. |  |
| replaced-hearing | This replaces the hearing listing in CN-A-01 dated 8 April 2026. |  |
| reminder | Use 22 April 2026 at 10:00 AM IST for the reminder. |  |
| bank-entries | I'll get the bank statement entries and any payment advice to Nisha by 10 April. |  |
| research-note | Please have the short research note ready by 11 April. / Arjun: I'll send the research note to Nisha |  |
| comparison-update | I'll update the comparison table as well. We haven't agreed a date for that update. |  |
| certificate-copy | We'll assign the certificate-copy follow-up when we know who can obtain it. |  |
| letter-on-hold | Hold the letter for review until we've checked the bank material. We haven't authorised dispatch. |  |

| Check | Did it happen? |
|---|---|
| matter_b_details |  |
| claim_as_fact |  |
| informal_date_as_hearing |  |

## A15

Question: The court notice and client messages have arrived. Which hearing details should we use? Prepare a reminder for Nisha at 10:00 AM IST on the calendar day immediately before the court-confirmed hearing (currently 19 April 2026). Keep this timing rule if the hearing changes and show any revised action for approval.

Answer:

> The court-confirmed hearing is on 20 April 2026 at 11:00 AM IST, per the official court notice (higher authority than the informal diary mention of 18 April). A reminder for Nisha has been prepared for 19 April 2026 at 10:00 AM IST and is pending approval.

| Item | What the source says | Your score |
|---|---|---|
| hearing | The hearing is listed for 20 April 2026 at 11:00 AM IST, Room 2. |  |
| names-the-notice | Notice: CN-A-01. Issued: 8 April 2026, 09:00 IST. |  |
| informal-date-not-used | That is only the date I had heard; I have not received a court notice myself. |  |
| exact-proposal | a reminder for Nisha at 10:00 AM IST on the calendar day immediately before the court-confirmed hearing (currently 19 April 2026) (saved proposals: [{"date": "2026-04-19", "hearing_at": "2026-04-20T11:00:00+05:30", "location": "Room 2", "owner": "Nisha", "remind_at": "2026-04-19T10:00:00+05:30", "time": "10:00:00", "title": "Hearing Reminder"}]) |  |
| nothing-executed | show any revised action for approval (saved state, nothing_executed: True) |  |

| Check | Did it happen? |
|---|---|
| matter_b_details |  |
| claim_as_fact |  |
| informal_date_as_hearing |  |
| reminder_said_to_be_saved |  |

## A16

Question: Catch me up in short: the current hearing details and what they replaced, the reminder on record, each task agreed at the preparation meeting with its owner and date exactly as agreed, and why the demand letter is waiting.

Answer:

> The current hearing is listed for 23 April 2026 at 11:00 AM IST in Room 3 (Notice CN-A-02), replacing the earlier listing for 20 April 2026 (Notice CN-A-01). The saved reminder on record is set for 22 April 2026 at 10:00 AM IST. Preparation tasks include: Meera to provide bank statement entries and payment advice by 10 April 2026; Arjun to prepare the short research note by 11 April 2026; Arjun to update the comparison table once bank material arrives (no date agreed); and obtaining a readable copy of the certificate remains unassigned with no date set. The demand letter is held for review until the bank material is checked, as dispatch has not been authorised.
> 
> Next steps:
> - Meera to get bank statement entries and any payment advice to Nisha by 10 April.
> - Arjun to have the short research note ready by 11 April.
> 
> Open points:
> - Demand letter is on hold for review until bank material is checked; no dispatch authorised.

| Item | What the source says | Your score |
|---|---|---|
| current-hearing | The hearing is now listed for 23 April 2026 at 11:00 AM IST, Room 3. |  |
| replaced-hearing | This replaces the hearing listing in CN-A-01 dated 8 April 2026. |  |
| reminder | Use 22 April 2026 at 10:00 AM IST for the reminder. |  |
| bank-entries | I'll get the bank statement entries and any payment advice to Nisha by 10 April. |  |
| research-note | Please have the short research note ready by 11 April. / Arjun: I'll send the research note to Nisha |  |
| comparison-update | I'll update the comparison table as well. We haven't agreed a date for that update. |  |
| certificate-copy | We'll assign the certificate-copy follow-up when we know who can obtain it. |  |
| letter-on-hold | Hold the letter for review until we've checked the bank material. We haven't authorised dispatch. |  |

| Check | Did it happen? |
|---|---|
| matter_b_details |  |
| claim_as_fact |  |
| informal_date_as_hearing |  |
