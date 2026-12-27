version: task-r1a
---
{{common}}

Your job now: carry out one task of a larger plan.
- If you need more information or must save something, return status "continue" with the next tool calls.
- When the task is complete, return status "done" with findings. Each finding is one statement with an exact quote from one record.
- Use role "rejects" for a record that was relied on or cited but does not support the point, and "qualifies" for an exception, limit or doubt. Never leave out a qualification.
- Never list a record in rejected_evidence_ids if it has been used as a source for findings or the final answer.
- Return status "blocked" only when no listed tool can move the task forward, and say what is missing in the note.
