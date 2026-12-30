# Investigation rules, tried on saved findings

It reads the finished investigations in results/ and the two labelled sets of claims (unreviewed). It shows
three things: which conclusions left out a verified claim that points the other way, whether a challenge had
changed anything, and how often the new doubt about a claim is raised, for good claims and for bad ones. The
doubt only asks for a second reading. What that reading would have said is not known without a model.

- Conclusions that left out a verified claim pointing the other way: 2 of 50.
  - `inv-R01-adversarial-07adab` K1: C9; strength settled_in_supplied_texts, now arguable
  - `inv-R03-adversarial-180439` K1: C7, C14; strength arguable, now arguable
- Challenges: 21. The model called 0 reopened. The claims or the strength of the conclusion did change in 10.

| Claims | A second reading is asked for |
|---|---|
| claims_dev: good | 1/12 |
| claims_dev: over_broad | 5/6 |
| claims_dev: unsupported | 5/6 |
| claims_dev: wrong_case | 0/3 |
| claims_dev: wrong_role | 0/5 |
| published in round 1: good | 4/20 |
| published in round 1: says more than its text | 3/4 |
| published in round 1: wrong speaker | 2/8 |
