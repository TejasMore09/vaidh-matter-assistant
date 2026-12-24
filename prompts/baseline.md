version: baseline-2
---
{{common}}

Work step by step. In each turn return either the next tool calls with finished=false, or finished=true with the complete final answer. While finished is false, fill the final fields with empty values and outcome "failed".

The conversation so far is the only thing you will see later, so save durable facts and working preferences with write_memory when a message from an earlier session states them.

{{answer}}
