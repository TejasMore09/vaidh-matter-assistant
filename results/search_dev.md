# Search: known-item measure

A query is a case name, a reporter citation or an issue sentence taken from one judgment. It is answered
when that case comes back. Versions of one case (a family) count as one, and all queries of a family are on
the same side of the split: the defaults are chosen on side A, and side B shows whether the choice holds.
The first three kinds are copied from the judgment, which favours keyword search. The fourth kind keeps only
those words of an issue sentence that many judgments use, so it is nearer to a question in one's own words.
Issue sentences come from generated annotations, which nobody has checked. The measure therefore says
which ranking finds a known case again. It does not say which passages are legally relevant.

96 queries: 24 of each kind, seed 20301. No provider calls.
Time is one query on this machine, processor only, with the models loaded.

## Default stages: plain vectors + BM25 + merging

- **Reranking is off.** It takes almost 7 seconds for each query. In the top 5 it finds 4 cases more than
  plain + BM25, because it is better on citations, and in the top 20 it finds 3 fewer.
- **Metadata vectors are off.** They rank worst, and adding them to the fusion lowers it.
- **Plain vectors stay on**, although BM25 alone is best in this table. Every query here is made of words from
  the judgment itself, so the measure cannot credit a passage that is found by its meaning. The vectors cost
  about 60 ms. The places that the fusion loses are mostly citations, and `follow_citation` looks those up.

Side A was used for the choice and side B gives the same order.

## Side A (choose)

| Setup | case name: @5 / @20 | citation: @5 / @20 | issue sentence: @5 / @20 | issue, common words: @5 / @20 | All @5 | All @20 | Median ms |
|---|---|---|---|---|---|---|---|
| plain | 12 / 12 of 12 | 2 / 4 of 12 | 13 / 13 of 13 | 9 / 11 of 13 | 36/50 (72%) | 40/50 (80%) | 60 |
| metadata | 12 / 12 of 12 | 0 / 2 of 12 | 13 / 13 of 13 | 10 / 11 of 13 | 35/50 (70%) | 38/50 (76%) | 59 |
| BM25 on plain | 12 / 12 of 12 | 12 / 12 of 12 | 13 / 13 of 13 | 13 / 13 of 13 | 50/50 (100%) | 50/50 (100%) | 29 |
| BM25 on metadata | 12 / 12 of 12 | 12 / 12 of 12 | 13 / 13 of 13 | 13 / 13 of 13 | 50/50 (100%) | 50/50 (100%) | 27 |
| fused | 12 / 12 of 12 | 6 / 11 of 12 | 13 / 13 of 13 | 11 / 13 of 13 | 42/50 (84%) | 49/50 (98%) | 85 |
| fused + rerank | 12 / 12 of 12 | 10 / 11 of 12 | 13 / 13 of 13 | 12 / 13 of 13 | 47/50 (94%) | 49/50 (98%) | 6,767 |
| plain + BM25 | 12 / 12 of 12 | 7 / 12 of 12 | 13 / 13 of 13 | 12 / 13 of 13 | 44/50 (88%) | 50/50 (100%) | 94 |

## Side B (check)

| Setup | case name: @5 / @20 | citation: @5 / @20 | issue sentence: @5 / @20 | issue, common words: @5 / @20 | All @5 | All @20 | Median ms |
|---|---|---|---|---|---|---|---|
| plain | 12 / 12 of 12 | 4 / 7 of 12 | 10 / 11 of 11 | 8 / 8 of 11 | 34/46 (74%) | 38/46 (83%) | 59 |
| metadata | 11 / 12 of 12 | 0 / 1 of 12 | 8 / 9 of 11 | 4 / 6 of 11 | 23/46 (50%) | 28/46 (61%) | 58 |
| BM25 on plain | 12 / 12 of 12 | 12 / 12 of 12 | 11 / 11 of 11 | 11 / 11 of 11 | 46/46 (100%) | 46/46 (100%) | 26 |
| BM25 on metadata | 12 / 12 of 12 | 12 / 12 of 12 | 11 / 11 of 11 | 11 / 11 of 11 | 46/46 (100%) | 46/46 (100%) | 24 |
| fused | 12 / 12 of 12 | 4 / 11 of 12 | 10 / 11 of 11 | 7 / 10 of 11 | 33/46 (72%) | 44/46 (96%) | 84 |
| fused + rerank | 12 / 12 of 12 | 11 / 11 of 12 | 10 / 11 of 11 | 10 / 10 of 11 | 43/46 (93%) | 44/46 (96%) | 6,794 |
| plain + BM25 | 12 / 12 of 12 | 9 / 12 of 12 | 11 / 11 of 11 | 10 / 11 of 11 | 42/46 (91%) | 46/46 (100%) | 82 |

## Both sides

| Setup | case name: @5 / @20 | citation: @5 / @20 | issue sentence: @5 / @20 | issue, common words: @5 / @20 | All @5 | All @20 | Median ms |
|---|---|---|---|---|---|---|---|
| plain | 24 / 24 of 24 | 6 / 11 of 24 | 23 / 24 of 24 | 17 / 19 of 24 | 70/96 (73%) | 78/96 (81%) | 59 |
| metadata | 23 / 24 of 24 | 0 / 3 of 24 | 21 / 22 of 24 | 14 / 17 of 24 | 58/96 (60%) | 66/96 (69%) | 59 |
| BM25 on plain | 24 / 24 of 24 | 24 / 24 of 24 | 24 / 24 of 24 | 24 / 24 of 24 | 96/96 (100%) | 96/96 (100%) | 27 |
| BM25 on metadata | 24 / 24 of 24 | 24 / 24 of 24 | 24 / 24 of 24 | 24 / 24 of 24 | 96/96 (100%) | 96/96 (100%) | 25 |
| fused | 24 / 24 of 24 | 10 / 22 of 24 | 23 / 24 of 24 | 18 / 23 of 24 | 75/96 (78%) | 93/96 (97%) | 84 |
| fused + rerank | 24 / 24 of 24 | 21 / 22 of 24 | 23 / 24 of 24 | 22 / 23 of 24 | 90/96 (94%) | 93/96 (97%) | 6,794 |
| plain + BM25 | 24 / 24 of 24 | 16 / 24 of 24 | 24 / 24 of 24 | 22 / 24 of 24 | 86/96 (90%) | 96/96 (100%) | 87 |
