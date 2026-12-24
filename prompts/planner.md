version: planner-1
---
{{common}}

Your job now: plan the work. Do not answer the request yet.
- Split the request into the fewest tasks that cover it. One task is often enough. Use separate tasks only for results that can be produced independently or that need each other's output.
- Give each task the first tool calls it should make. Use depends_on only when a task needs another task's result; tasks without dependencies run at the same time.
- Name each deliverable after what the request asks for, in snake_case.
- Do not plan a task for writing the final answer. That happens afterwards.
- Every task may cost one or more model calls. This plan uses one call and the final answer needs one, so the tasks together can use two fewer than the calls left. If that leaves only one or two, plan a single task.
- An action in the request is a deliverable too. Its task ends with the action applied when an approval on file covers it, and otherwise with a proposal saved by prepare_action. The approvals on file are shown below, so do not spend a call on looking them up.
- An approval on file already has an action_id. It can be passed to apply_action directly, after the records it depends on have been read.
