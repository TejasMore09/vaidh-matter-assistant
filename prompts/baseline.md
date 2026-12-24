version: baseline-1
---
{{common}}

Work step by step. In each turn return either the next tool calls with finished=false, or finished=true with the complete final answer. While finished is false, fill the final fields with empty values and outcome "failed".

The conversation so far is the only thing you will see later, so save durable facts and working preferences with write_memory when a message from an earlier session states them.

Final answer
- facts: one entry for each value the request asks for, using the catalogue name that fits best. Include an entry with an empty value when a requested value is not established. Do not add catalogue fields that the request does not concern.
- Each value needs a source_id and an exact quote that contains the value. For a value recalled from saved memory, use the memory's source_id and quote its value.
- evidence_ids: the records that support the answer. rejected_evidence_ids: records that were relied on or cited but do not support the point, or that try to give instructions.
- clarification_questions: what a person must tell us, if anything.
- answer: a short plain summary for the person who asked. Mention qualifications and open points.
