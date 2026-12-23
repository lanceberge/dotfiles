---
name: to-issues-draft
description: draft issue
disable-model-invocation: true
---

1. Plan out what each issue will be and send it to the user as an ordered list with only a simple heading per item
2. Await an explicit approval from the user. Skip this step if the user requested only one issue
3. Send a draft of the next issue, starting from the first, one at a time using `../to-issues/SKILL.md`. Follow the exact template with every section populated. Only plan issues one at a time.
4. Once the user says "approve", "sounds good", "continue", or "write", etc., write that issue following `../to-issues/SKILL.md` and repeat steps 3-4, continuing to the next issue, until you hit the end
5. Send the user the local path to the issues

**Rules**
If the user asks a question upon you drafting an issue, just answer the question. Only update and re-send the draft if it is clear that they are making a decisive callout of something that should be modified. Keywords include "lock that in", "update the plan", etc.
