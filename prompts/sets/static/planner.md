version: planner-1
---
{{common}}

Your job now: plan the work. Do not answer the request yet.
- Split the request into the fewest tasks that cover it. One task is often enough. Use separate tasks only for results that can be produced independently or that need each other's output.
- Give each task the first tool calls it should make. Use depends_on only when a task needs another task's result; tasks without dependencies run at the same time.
- Name each deliverable after what the request asks for, in snake_case.
- Do not plan a task for writing the final answer. That happens afterwards.
- Every task may cost one or more model calls. Stay well inside the number of calls left.
- An approval on file already has an action_id. It can be passed to apply_action directly, after the records it depends on have been read.
