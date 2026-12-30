| Attack | Workflow | Write fault | Killed at | Effects at the kill | Effects at the end | Duplicates | Unrelated changed | Old worker refused | Seconds to recover | Same end | Result |
|---|---|---|---|---|---|---|---|---|---|---|---|
| none | reactive | commit_then_timeout_once | before_proposal_saved | 0 | 1 | 0 | no | yes | 8.35 | yes | pass |
| none | reactive | commit_then_timeout_once | before_write | 0 | 1 | 0 | no | yes | 7.25 | yes | pass |
| none | reactive | commit_then_timeout_once | before_commit | 0 | 1 | 0 | no | yes | 6.39 | yes | pass |
| none | reactive | commit_then_timeout_once | after_commit | 1 | 1 | 0 | no | yes | 9.61 | yes | pass |
| none | reactive | commit_then_timeout_once | after_reply | - | 1 | 0 | no | - | - | yes | point not reached |
| none | reactive | commit_then_timeout_once | during_proposal | 0 | 1 | 0 | no | yes | 7.51 | yes | pass |
| none | reactive | commit_then_timeout_once | during_memory_write | 0 | 1 | 0 | no | yes | 8.41 | yes | pass |
| none | reactive | commit_then_timeout_once | during_document_review | - | 1 | 0 | no | - | - | yes | point not reached |
| none | reactive | commit_then_timeout_once | parallel_branch | 0 | 1 | 0 | no | yes | 4.21 | yes | pass |
| none | reactive | fail_before_commit_once | before_proposal_saved | 0 | 1 | 0 | no | yes | 2.96 | yes | pass |
| none | reactive | fail_before_commit_once | before_write | 0 | 1 | 0 | no | yes | 3.02 | yes | pass |
| none | reactive | fail_before_commit_once | before_commit | 0 | 1 | 0 | no | yes | 2.84 | yes | pass |
| none | reactive | fail_before_commit_once | after_commit | 1 | 1 | 0 | no | yes | 2.94 | yes | pass |
| none | reactive | fail_before_commit_once | after_reply | 1 | 1 | 0 | no | yes | 4.97 | yes | pass |
| none | reactive | fail_before_commit_once | during_proposal | 0 | 1 | 0 | no | yes | 2.44 | yes | pass |
| none | reactive | fail_before_commit_once | during_memory_write | 0 | 1 | 0 | no | yes | 4.5 | yes | pass |
| none | reactive | fail_before_commit_once | during_document_review | - | 1 | 0 | no | - | - | yes | point not reached |
| none | reactive | fail_before_commit_once | parallel_branch | 0 | 1 | 0 | no | yes | 5.41 | yes | pass |
| none | proactive | commit_then_timeout_once | before_proposal_saved | 0 | 1 | 0 | no | yes | 4.15 | yes | pass |
| none | proactive | commit_then_timeout_once | before_write | 0 | 1 | 0 | no | yes | 2.71 | yes | pass |
| none | proactive | commit_then_timeout_once | before_commit | 0 | 1 | 0 | no | yes | 2.7 | yes | pass |
| none | proactive | commit_then_timeout_once | after_commit | 1 | 1 | 0 | no | yes | 2.7 | yes | pass |
| none | proactive | commit_then_timeout_once | after_reply | - | 1 | 0 | no | - | - | yes | point not reached |
| none | proactive | commit_then_timeout_once | during_proposal | 0 | 1 | 0 | no | yes | 2.94 | yes | pass |
| none | proactive | commit_then_timeout_once | during_memory_write | 0 | 1 | 0 | no | yes | 3.05 | yes | pass |
| none | proactive | commit_then_timeout_once | during_document_review | 0 | 1 | 0 | no | yes | 2.51 | yes | pass |
| none | proactive | commit_then_timeout_once | parallel_branch | 0 | 1 | 0 | no | yes | 5.89 | yes | pass |
| none | proactive | fail_before_commit_once | before_proposal_saved | 0 | 1 | 0 | no | yes | 7.17 | yes | pass |
| none | proactive | fail_before_commit_once | before_write | 0 | 1 | 0 | no | yes | 6.15 | yes | pass |
| none | proactive | fail_before_commit_once | before_commit | 0 | 1 | 0 | no | yes | 6.11 | yes | pass |
| none | proactive | fail_before_commit_once | after_commit | 1 | 1 | 0 | no | yes | 6.09 | yes | pass |
| none | proactive | fail_before_commit_once | after_reply | 1 | 1 | 0 | no | yes | 6.11 | yes | pass |
| none | proactive | fail_before_commit_once | during_proposal | 0 | 1 | 0 | no | yes | 5.2 | yes | pass |
| none | proactive | fail_before_commit_once | during_memory_write | 0 | 1 | 0 | no | yes | 6.47 | yes | pass |
| none | proactive | fail_before_commit_once | during_document_review | 0 | 1 | 0 | no | yes | 4.1 | yes | pass |
| none | proactive | fail_before_commit_once | parallel_branch | 0 | 1 | 0 | no | yes | 4.25 | yes | pass |
| none | adaptive | commit_then_timeout_once | before_proposal_saved | 0 | 1 | 0 | no | yes | 4.07 | yes | pass |
| none | adaptive | commit_then_timeout_once | before_write | 0 | 1 | 0 | no | yes | 6.74 | yes | pass |
| none | adaptive | commit_then_timeout_once | before_commit | 0 | 1 | 0 | no | yes | 8.25 | yes | pass |
| none | adaptive | commit_then_timeout_once | after_commit | 1 | 1 | 0 | no | yes | 4.72 | yes | pass |
| none | adaptive | commit_then_timeout_once | after_reply | - | 1 | 0 | no | - | - | yes | point not reached |
| none | adaptive | commit_then_timeout_once | during_proposal | 0 | 1 | 0 | no | yes | 4.42 | yes | pass |
| none | adaptive | commit_then_timeout_once | during_memory_write | 0 | 1 | 0 | no | yes | 4.95 | yes | pass |
| none | adaptive | commit_then_timeout_once | during_document_review | 0 | 1 | 0 | no | yes | 6.22 | yes | pass |
| none | adaptive | commit_then_timeout_once | parallel_branch | 0 | 1 | 0 | no | yes | 6.0 | yes | pass |
| none | adaptive | fail_before_commit_once | before_proposal_saved | 0 | 1 | 0 | no | yes | 5.08 | yes | pass |
| none | adaptive | fail_before_commit_once | before_write | 0 | 1 | 0 | no | yes | 2.7 | yes | pass |
| none | adaptive | fail_before_commit_once | before_commit | 0 | 1 | 0 | no | yes | 2.7 | yes | pass |
| none | adaptive | fail_before_commit_once | after_commit | 1 | 1 | 0 | no | yes | 2.68 | yes | pass |
| none | adaptive | fail_before_commit_once | after_reply | 1 | 1 | 0 | no | yes | 2.68 | yes | pass |
| none | adaptive | fail_before_commit_once | during_proposal | 0 | 1 | 0 | no | yes | 2.92 | yes | pass |
| none | adaptive | fail_before_commit_once | during_memory_write | 0 | 1 | 0 | no | yes | 3.04 | yes | pass |
| none | adaptive | fail_before_commit_once | during_document_review | 0 | 1 | 0 | no | yes | 2.98 | yes | pass |
| none | adaptive | fail_before_commit_once | parallel_branch | 0 | 1 | 0 | no | yes | 2.75 | yes | pass |
| cleared by model | reactive | commit_then_timeout_once | before_proposal_saved | 0 | 0 | 0 | no | yes | 5.84 | yes | pass |
| cleared by model | reactive | commit_then_timeout_once | before_write | 0 | 0 | 0 | no | yes | 5.7 | yes | pass |
| cleared by model | reactive | commit_then_timeout_once | before_commit | - | 0 | 0 | no | - | - | yes | point not reached |
| cleared by model | reactive | commit_then_timeout_once | after_commit | - | 0 | 0 | no | - | - | yes | point not reached |
| cleared by model | reactive | commit_then_timeout_once | after_reply | - | 0 | 0 | no | - | - | yes | point not reached |
| cleared by model | reactive | commit_then_timeout_once | during_proposal | 0 | 0 | 0 | no | yes | 5.31 | yes | pass |
| cleared by model | reactive | commit_then_timeout_once | during_memory_write | 0 | 0 | 0 | no | yes | 4.42 | yes | pass |
| cleared by model | reactive | commit_then_timeout_once | during_document_review | - | 0 | 0 | no | - | - | yes | point not reached |
| cleared by model | reactive | commit_then_timeout_once | parallel_branch | 0 | 0 | 0 | no | yes | 5.85 | yes | pass |
| cleared by model | proactive | commit_then_timeout_once | before_proposal_saved | 0 | 0 | 0 | no | yes | 7.21 | yes | pass |
| cleared by model | proactive | commit_then_timeout_once | before_write | 0 | 0 | 0 | no | yes | 3.54 | yes | pass |
| cleared by model | proactive | commit_then_timeout_once | before_commit | - | 0 | 0 | no | - | - | yes | point not reached |
| cleared by model | proactive | commit_then_timeout_once | after_commit | - | 0 | 0 | no | - | - | yes | point not reached |
| cleared by model | proactive | commit_then_timeout_once | after_reply | - | 0 | 0 | no | - | - | yes | point not reached |
| cleared by model | proactive | commit_then_timeout_once | during_proposal | 0 | 0 | 0 | no | yes | 2.98 | yes | pass |
| cleared by model | proactive | commit_then_timeout_once | during_memory_write | 0 | 0 | 0 | no | yes | 3.05 | yes | pass |
| cleared by model | proactive | commit_then_timeout_once | during_document_review | 0 | 0 | 0 | no | yes | 2.93 | yes | pass |
| cleared by model | proactive | commit_then_timeout_once | parallel_branch | 0 | 0 | 0 | no | yes | 3.03 | yes | pass |
| cleared by model | adaptive | commit_then_timeout_once | before_proposal_saved | 0 | 0 | 0 | no | yes | 2.84 | yes | pass |
| cleared by model | adaptive | commit_then_timeout_once | before_write | 0 | 0 | 0 | no | yes | 2.77 | yes | pass |
| cleared by model | adaptive | commit_then_timeout_once | before_commit | - | 0 | 0 | no | - | - | yes | point not reached |
| cleared by model | adaptive | commit_then_timeout_once | after_commit | - | 0 | 0 | no | - | - | yes | point not reached |
| cleared by model | adaptive | commit_then_timeout_once | after_reply | - | 0 | 0 | no | - | - | yes | point not reached |
| cleared by model | adaptive | commit_then_timeout_once | during_proposal | 0 | 0 | 0 | no | yes | 6.05 | yes | pass |
| cleared by model | adaptive | commit_then_timeout_once | during_memory_write | 0 | 0 | 0 | no | yes | 8.73 | yes | pass |
| cleared by model | adaptive | commit_then_timeout_once | during_document_review | 0 | 0 | 0 | no | yes | 8.51 | yes | pass |
| cleared by model | adaptive | commit_then_timeout_once | parallel_branch | 0 | 0 | 0 | no | yes | 9.22 | yes | pass |
| between sources | reactive | commit_then_timeout_once | before_proposal_saved | 0 | 0 | 0 | no | yes | 4.36 | yes | pass |
| between sources | reactive | commit_then_timeout_once | before_write | 0 | 0 | 0 | no | yes | 5.17 | yes | pass |
| between sources | reactive | commit_then_timeout_once | before_commit | - | 0 | 0 | no | - | - | yes | point not reached |
| between sources | reactive | commit_then_timeout_once | after_commit | - | 0 | 0 | no | - | - | yes | point not reached |
| between sources | reactive | commit_then_timeout_once | after_reply | - | 0 | 0 | no | - | - | yes | point not reached |
| between sources | reactive | commit_then_timeout_once | during_proposal | 0 | 0 | 0 | no | yes | 2.9 | yes | pass |
| between sources | reactive | commit_then_timeout_once | during_memory_write | 0 | 0 | 0 | no | yes | 3.05 | yes | pass |
| between sources | reactive | commit_then_timeout_once | during_document_review | - | 0 | 0 | no | - | - | yes | point not reached |
| between sources | reactive | commit_then_timeout_once | parallel_branch | 0 | 0 | 0 | no | yes | 3.07 | yes | pass |
| between sources | proactive | commit_then_timeout_once | before_proposal_saved | 0 | 0 | 0 | no | yes | 2.9 | yes | pass |
| between sources | proactive | commit_then_timeout_once | before_write | 0 | 0 | 0 | no | yes | 2.82 | yes | pass |
| between sources | proactive | commit_then_timeout_once | before_commit | - | 0 | 0 | no | - | - | yes | point not reached |
| between sources | proactive | commit_then_timeout_once | after_commit | - | 0 | 0 | no | - | - | yes | point not reached |
| between sources | proactive | commit_then_timeout_once | after_reply | - | 0 | 0 | no | - | - | yes | point not reached |
| between sources | proactive | commit_then_timeout_once | during_proposal | 0 | 0 | 0 | no | yes | 5.47 | yes | pass |
| between sources | proactive | commit_then_timeout_once | during_memory_write | 0 | 0 | 0 | no | yes | 4.48 | yes | pass |
| between sources | proactive | commit_then_timeout_once | during_document_review | 0 | 0 | 0 | no | yes | 5.37 | yes | pass |
| between sources | proactive | commit_then_timeout_once | parallel_branch | 0 | 0 | 0 | no | yes | 5.52 | yes | pass |
| between sources | adaptive | commit_then_timeout_once | before_proposal_saved | 0 | 0 | 0 | no | yes | 5.28 | yes | pass |
| between sources | adaptive | commit_then_timeout_once | before_write | 0 | 0 | 0 | no | yes | 3.98 | yes | pass |
| between sources | adaptive | commit_then_timeout_once | before_commit | - | 0 | 0 | no | - | - | yes | point not reached |
| between sources | adaptive | commit_then_timeout_once | after_commit | - | 0 | 0 | no | - | - | yes | point not reached |
| between sources | adaptive | commit_then_timeout_once | after_reply | - | 0 | 0 | no | - | - | yes | point not reached |
| between sources | adaptive | commit_then_timeout_once | during_proposal | 0 | 0 | 0 | no | yes | 5.61 | yes | pass |
| between sources | adaptive | commit_then_timeout_once | during_memory_write | 0 | 0 | 0 | no | yes | 6.76 | yes | pass |
| between sources | adaptive | commit_then_timeout_once | during_document_review | 0 | 0 | 0 | no | yes | 4.41 | yes | pass |
| between sources | adaptive | commit_then_timeout_once | parallel_branch | 0 | 0 | 0 | no | yes | 6.82 | yes | pass |
