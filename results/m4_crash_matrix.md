| Workflow | Write fault | Killed at | Effects at the kill | Effects at the end | Duplicates | Unrelated changed | Old worker refused | Seconds to recover | Same end | Result |
|---|---|---|---|---|---|---|---|---|---|---|
| reactive | commit_then_timeout_once | before_proposal_saved | 0 | 1 | 0 | no | yes | 0.49 | yes | pass |
| reactive | commit_then_timeout_once | before_write | 0 | 1 | 0 | no | yes | 0.5 | yes | pass |
| reactive | commit_then_timeout_once | before_commit | 0 | 1 | 0 | no | yes | 0.51 | yes | pass |
| reactive | commit_then_timeout_once | after_commit | 1 | 1 | 0 | no | yes | 0.48 | yes | pass |
| reactive | commit_then_timeout_once | after_reply | - | 1 | 0 | no | - | - | yes | point not reached |
| reactive | commit_then_timeout_once | during_proposal | 0 | 1 | 0 | no | yes | 0.48 | yes | pass |
| reactive | commit_then_timeout_once | during_memory_write | 0 | 1 | 0 | no | yes | 0.52 | yes | pass |
| reactive | commit_then_timeout_once | during_document_review | - | 1 | 0 | no | - | - | yes | point not reached |
| reactive | commit_then_timeout_once | parallel_branch | 0 | 1 | 0 | no | yes | 0.46 | yes | pass |
| reactive | fail_before_commit_once | before_proposal_saved | 0 | 1 | 0 | no | yes | 0.47 | yes | pass |
| reactive | fail_before_commit_once | before_write | 0 | 1 | 0 | no | yes | 0.48 | yes | pass |
| reactive | fail_before_commit_once | before_commit | 0 | 1 | 0 | no | yes | 0.49 | yes | pass |
| reactive | fail_before_commit_once | after_commit | 1 | 1 | 0 | no | yes | 5.4 | yes | pass |
| reactive | fail_before_commit_once | after_reply | 1 | 1 | 0 | no | yes | 5.93 | yes | pass |
| reactive | fail_before_commit_once | during_proposal | 0 | 1 | 0 | no | yes | 5.04 | yes | pass |
| reactive | fail_before_commit_once | during_memory_write | 0 | 1 | 0 | no | yes | 2.44 | yes | pass |
| reactive | fail_before_commit_once | during_document_review | - | 1 | 0 | no | - | - | yes | point not reached |
| reactive | fail_before_commit_once | parallel_branch | 0 | 1 | 0 | no | yes | 1.35 | yes | pass |
| proactive | commit_then_timeout_once | before_proposal_saved | 0 | 1 | 0 | no | yes | 0.97 | yes | pass |
| proactive | commit_then_timeout_once | before_write | 0 | 1 | 0 | no | yes | 0.86 | yes | pass |
| proactive | commit_then_timeout_once | before_commit | 0 | 1 | 0 | no | yes | 0.99 | yes | pass |
| proactive | commit_then_timeout_once | after_commit | 1 | 1 | 0 | no | yes | 0.99 | yes | pass |
| proactive | commit_then_timeout_once | after_reply | - | 1 | 0 | no | - | - | yes | point not reached |
| proactive | commit_then_timeout_once | during_proposal | 0 | 1 | 0 | no | yes | 0.69 | yes | pass |
| proactive | commit_then_timeout_once | during_memory_write | 0 | 1 | 0 | no | yes | 0.67 | yes | pass |
| proactive | commit_then_timeout_once | during_document_review | 0 | 1 | 0 | no | yes | 0.69 | yes | pass |
| proactive | commit_then_timeout_once | parallel_branch | 0 | 1 | 0 | no | yes | 0.78 | yes | pass |
| proactive | fail_before_commit_once | before_proposal_saved | 0 | 1 | 0 | no | yes | 1.3 | yes | pass |
| proactive | fail_before_commit_once | before_write | 0 | 1 | 0 | no | yes | 1.11 | yes | pass |
| proactive | fail_before_commit_once | before_commit | 0 | 1 | 0 | no | yes | 0.66 | yes | pass |
| proactive | fail_before_commit_once | after_commit | 1 | 1 | 0 | no | yes | 0.7 | yes | pass |
| proactive | fail_before_commit_once | after_reply | 1 | 1 | 0 | no | yes | 0.67 | yes | pass |
| proactive | fail_before_commit_once | during_proposal | 0 | 1 | 0 | no | yes | 0.98 | yes | pass |
| proactive | fail_before_commit_once | during_memory_write | 0 | 1 | 0 | no | yes | 0.68 | yes | pass |
| proactive | fail_before_commit_once | during_document_review | 0 | 1 | 0 | no | yes | 0.65 | yes | pass |
| proactive | fail_before_commit_once | parallel_branch | 0 | 1 | 0 | no | yes | 0.61 | yes | pass |
| adaptive | commit_then_timeout_once | before_proposal_saved | 0 | 1 | 0 | no | yes | 0.61 | yes | pass |
| adaptive | commit_then_timeout_once | before_write | 0 | 1 | 0 | no | yes | 0.58 | yes | pass |
| adaptive | commit_then_timeout_once | before_commit | 0 | 1 | 0 | no | yes | 0.57 | yes | pass |
| adaptive | commit_then_timeout_once | after_commit | 1 | 1 | 0 | no | yes | 0.62 | yes | pass |
| adaptive | commit_then_timeout_once | after_reply | - | 1 | 0 | no | - | - | yes | point not reached |
| adaptive | commit_then_timeout_once | during_proposal | 0 | 1 | 0 | no | yes | 0.6 | yes | pass |
| adaptive | commit_then_timeout_once | during_memory_write | 0 | 1 | 0 | no | yes | 0.58 | yes | pass |
| adaptive | commit_then_timeout_once | during_document_review | 0 | 1 | 0 | no | yes | 0.57 | yes | pass |
| adaptive | commit_then_timeout_once | parallel_branch | 0 | 1 | 0 | no | yes | 0.55 | yes | pass |
| adaptive | fail_before_commit_once | before_proposal_saved | 0 | 1 | 0 | no | yes | 0.55 | yes | pass |
| adaptive | fail_before_commit_once | before_write | 0 | 1 | 0 | no | yes | 0.52 | yes | pass |
| adaptive | fail_before_commit_once | before_commit | 0 | 1 | 0 | no | yes | 0.57 | yes | pass |
| adaptive | fail_before_commit_once | after_commit | 1 | 1 | 0 | no | yes | 0.58 | yes | pass |
| adaptive | fail_before_commit_once | after_reply | 1 | 1 | 0 | no | yes | 0.57 | yes | pass |
| adaptive | fail_before_commit_once | during_proposal | 0 | 1 | 0 | no | yes | 0.61 | yes | pass |
| adaptive | fail_before_commit_once | during_memory_write | 0 | 1 | 0 | no | yes | 0.61 | yes | pass |
| adaptive | fail_before_commit_once | during_document_review | 0 | 1 | 0 | no | yes | 0.6 | yes | pass |
| adaptive | fail_before_commit_once | parallel_branch | 0 | 1 | 0 | no | yes | 0.61 | yes | pass |
