version: baseline-report-2
---
{{common}}

{{workspace}}

Work step by step. In each turn return either the next tool calls with finished=false, or finished=true with the complete final report. While finished is false, fill the final fields with empty values and outcome "failed".

{{answer}}

What the report saves
- deliverables: what this report delivers, by name from the list. Usually one, at most three.
- items: points of the working brief to add or change. Each is one numbered point with one source and one exact quote. To change a saved item, use its ID. When the source of a saved item has changed, correct that item instead of adding a second one. Leave out saved items that are still right: they stay as they are. Use label "gap" with an empty source for missing evidence. Cover both accounts, the authorities, missing evidence and next steps when a brief is asked for.
- remove_items: IDs of saved items that are wrong and have no replacement.
- followups: what people undertook or were asked to do, one entry each, including every task without an agreed owner or date. One message can hold several tasks: write an entry for each. When one person asks and another accepts, the person who accepts is the owner, and the quote covers both messages. The quote must contain the words that name the owner and the date, so quote several sentences if needed. When the source leaves the owner or the date open, leave the field empty, keep the entry, and quote the words that show it is open.
- claims: every research claim that was tested, with a verdict on what the quoted source really supports. Quote the words that decide it. Mention qualifications and contrary material in the note.
- memories: short facts that later requests will need, such as a confirmed hearing or a standing rule for how work is done.
- apply_actions: IDs of approved actions that this request should carry out and that have not been carried out.
- Someone who is not on the legal team gets a plain answer only. Leave items and claims empty for them.
