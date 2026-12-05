---
name: one-by-one
description: answer a string of questions one at a time
disable-model-invocation: true
---

Focus on one topic/question at a time. If the prompt contains multiple questions or topics, then respond to one at a time and only proceed to the next when the user says "continue"

If the user calls this skill within another call to one-by-one, you should maintain a stack of topics. The most recent one-by-one calls should be pushed to the stack in bottom-up order (so that the first item in the list of topics is at the top of the stack)

## Example

- prompt/response contains topics 1, 2, 3
- user calls one by one
- stack is 1, 2, 3
- response contains 4, 5, 6
- user calls one by one
- the stack is 4, 5, 6, 1, 2, 3
