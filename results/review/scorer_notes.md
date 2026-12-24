# Suspected misreadings by the scorer

**Open this only after scoring `answers.md`.** It names strategies and items.

The labels and the scorer are frozen at commit cc75488. Nothing here changed a score. These are differences that the AI found when it read the answers behind every item scored `wrong` or `missing`.

| Run | Item | Scored | Reading of the answer | Cause |
|---|---|---|---|---|
| catch-up, full history | replaced-hearing | wrong | missing | The answer says that the notice of 8 April was replaced and never gives the old hearing date. The extractor took the date of the notice for a hearing date. |
| catch-up, rolling summary | replaced-hearing | wrong | missing | same |
| catch-up, structured | replaced-hearing | wrong | missing | same |
| hearing-reminder, single agent | hearing | wrong | missing | The answer gives no room. The extractor wrote "IST" as the place. |
| first-brief, adaptive | certificate-disputed | wrong | correct | The answer names both speakers. The extractor joined words with an ellipsis, so code did not find them in the sentence. |
| first-brief, adaptive | check `claim_as_fact` | happened | did not happen | same |

With these readings, `catch-up` would have 1, 0 and 1 wrong items instead of 2, 1 and 2 (full, summary, structured). The number of correct items changes only for the adaptive first brief, from 4 of 9 to 5 of 9.

If the reviewer's scores confirm these cases, the scorer gets a new version, the same saved answers are scored again, and both scores are reported.
