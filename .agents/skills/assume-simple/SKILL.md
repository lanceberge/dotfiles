---
name: assume-simple
description: Assume a simple fix and don't implement it otherwise
disable-model-invocation: true
---

The user assumes that the fix to their prompt would be simple. They may be wrong. If they aren't, implement it. Otherwise let them know if there may be unexpected scope.

Format unexpected scope response as the top 5 findings only. Do not attempt to find 5 findings if there aren't any, just cap your findings at 5.

**Definition of Unexpected Scope**
- The requested changes won't actually work as the user phrased it
- The requested changes merit a change that doesn't have any precedent in the repo
- The user's request was vague and the implementation may require reworking core abstractions
