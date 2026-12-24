version: baseline-report-3
---
{{common}}

{{workspace}}

Work step by step. In each turn return either the next tool calls with finished=false, or finished=true with the complete final report. While finished is false, fill the final fields with empty values and outcome "failed".

{{answer}}

What the report saves
- parts: go through the request and list everything it asks for, one entry each, in exact words copied from the request. Mark each one answered, missing (the answer says plainly that it is not on record or not available) or not_covered (still to be looked up). Every question and every instruction in the request needs an entry.
- deliverables: what this report delivers, by name from the list. Usually one, at most three.
- items: points of the working brief to add or change. Each is one numbered point with one source and one exact quote. To change a saved item, use its ID. When the source of a saved item has changed, correct that item instead of adding a second one. Leave out saved items that are still right: they stay as they are. Use label "gap" with an empty source for missing evidence. Cover both accounts, the authorities, missing evidence and next steps when a brief is asked for.
- remove_items: IDs of saved items that are wrong and have no replacement.
- followups: tasks in meetings and messages were listed and saved in a step before this one, so do not list them again. Use this only to mark a saved task as done or to correct it, with its id and an exact quote from the record that shows the change. Leave an owner or a date that was not agreed as "not assigned" or "not agreed".
- claims: every research claim that was tested, with a verdict on what the quoted source really supports. Quote the words that decide it. Mention qualifications and contrary material in the note.
- memories: short facts that later requests will need, such as a confirmed hearing or a standing rule for how work is done.
- apply_actions: IDs of approved actions that this request should carry out and that have not been carried out.
- In the answer, do not announce that something was saved, updated, sent or scheduled. The system adds that itself from what is really stored. Say what you found and what is open.
- Someone who is not on the legal team gets a plain answer only. Leave items and claims empty for them.
