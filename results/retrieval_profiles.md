# Retrieval profiles: default search against the same search with metadata added

Two measures. The known-item queries were measured before and are only read again (results/search_dev.json).
New are the queries that the agent itself wrote in the recorded investigations of the published questions:
does the search show the reference passage, or at least its judgment? The reference is read here, for
scoring only. A question whose reference names no court passage is left out. The queries were written in
runs that used the default search, and later ones react to what it showed, which favours the default.

## Queries that the agent wrote

| Question | Setup | Queries | Reference passages found by any query: @4 / @10 / @20 | Their judgments: @4 / @10 / @20 | Median ms |
|---|---|---|---|---|---|
| R01 | default | 19 | 4 / 5 / 5 of 6 | 5 / 5 / 5 of 6 | 282 |
| R01 | with metadata | 19 | 3 / 5 / 5 of 6 | 5 / 5 / 5 of 6 | 280 |
| R02 | default | 19 | 3 / 4 / 4 of 4 | 4 / 4 / 4 of 4 | 362 |
| R02 | with metadata | 19 | 2 / 4 / 4 of 4 | 4 / 4 / 4 of 4 | 358 |

Over 38 queries, the first reference passage came earlier with metadata in 5, later in 21, and at the same place or not at all in 12. Of the 4 passages the agent sees, 2.2 are the same on average.

## Known items (measured before, results/search_dev.md)

| Setup | Case found in the first 5 | in the first 20 |
|---|---|---|
| default | 86/96 | 96/96 |
| with metadata | 75/96 | 93/96 |

**Decision:** the metadata profile stays out of the default search. It finds no reference passage that the default misses, and more often moves the first one down.
