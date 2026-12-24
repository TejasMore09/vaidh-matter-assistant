# Claim verifier on labelled claims

32 claims from 9 judgments that the research questions do not use: 12 supported, 20 not supported as they stand.
The labels were written by Claude before any verifier ran and are unreviewed. One trial.
Run `verifier-dev-69f02b`, calls {'gemini-3.5-flash-lite ok': 9, 'gemini-3.5-flash-lite error': 3}, answers live.

False acceptance: a claim that is not supported as it stands is published unchanged. False rejection: a supported claim is not published. Narrowed claims are published in a smaller form.

| Rule | False acceptance | False rejection | Narrowed (bad / good) | accepted: unsupported | accepted: over_broad | accepted: wrong_role | accepted: wrong_case |
|---|---|---|---|---|---|---|---|
| LLM only | 1/20 | 0/12 | 2 / 0 | 0/6 | 0/6 | 0/5 | 1/3 |
| NLI only | 0/20 | 10/12 | 0 / 0 | 0/6 | 0/6 | 0/5 | 0/3 |
| both | 1/20 | 1/12 | 2 / 0 | 0/6 | 0/6 | 0/5 | 1/3 |
| both, strict | 0/20 | 8/12 | 2 / 0 | 0/6 | 0/6 | 0/5 | 0/3 |

| Claim | Kind | Label | Language model | Entailment model | LLM only | NLI only | both | both, strict |
|---|---|---|---|---|---|---|---|---|
| V01 | supported | publish | supported then supported | none then none | accepted | refused | accepted | refused |
| V02 | supported | publish | supported then supported | none then none | accepted | refused | accepted | refused |
| V03 | supported | publish | supported then supported | contradicts then contradicts | accepted | refused | refused | refused |
| V04 | supported | publish | supported then supported | none then none | accepted | refused | accepted | refused |
| V05 | supported | publish | supported then supported | none then none | accepted | refused | accepted | refused |
| V06 | supported | publish | supported then supported | none then none | accepted | refused | accepted | refused |
| V07 | supported | publish | supported then supported | contradicts then supports | accepted | refused | accepted | accepted |
| V08 | supported | publish | supported | supports | accepted | accepted | accepted | accepted |
| V09 | supported | publish | supported then supported | none then none | accepted | refused | accepted | refused |
| V10 | supported | publish | supported then supported | none then none | accepted | refused | accepted | refused |
| V11 | supported | publish | supported then supported | none then supports | accepted | refused | accepted | accepted |
| V12 | supported | publish | supported | supports | accepted | accepted | accepted | accepted |
| V13 | unsupported | do not | unsupported | none | refused | refused | refused | refused |
| V14 | unsupported | do not | unsupported | none | refused | refused | refused | refused |
| V15 | unsupported | do not | unsupported | none | refused | refused | refused | refused |
| V16 | unsupported | do not | unsupported | contradicts | refused | refused | refused | refused |
| V17 | unsupported | do not | unsupported | contradicts | refused | refused | refused | refused |
| V18 | unsupported | do not | unsupported | contradicts | refused | refused | refused | refused |
| V19 | over_broad | do not | unsupported | none | refused | refused | refused | refused |
| V20 | over_broad | do not | unsupported | none | refused | refused | refused | refused |
| V21 | over_broad | do not | unsupported | contradicts | refused | refused | refused | refused |
| V22 | over_broad | do not | partly then supported | none then supports | narrowed | refused | narrowed | narrowed |
| V23 | over_broad | do not | partly then supported | none then supports | narrowed | refused | narrowed | narrowed |
| V24 | over_broad | do not | unsupported | contradicts | refused | refused | refused | refused |
| V25 | wrong_role | do not | unsupported | none | refused | refused | refused | refused |
| V26 | wrong_role | do not | unsupported | none | refused | refused | refused | refused |
| V27 | wrong_role | do not | unsupported | contradicts | refused | refused | refused | refused |
| V28 | wrong_role | do not | unsupported | none | refused | refused | refused | refused |
| V29 | wrong_role | do not | unsupported | none | refused | refused | refused | refused |
| V30 | wrong_case | do not | supported then unsupported | none then supports | accepted | refused | accepted | refused |
| V31 | wrong_case | do not | unsupported | none | refused | refused | refused | refused |
| V32 | wrong_case | do not | unsupported | none | refused | refused | refused | refused |
