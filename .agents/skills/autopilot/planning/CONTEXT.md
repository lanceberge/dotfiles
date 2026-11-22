# Agent Automation

Terms used by the proposed agent workflow and its lint feedback.

## Language

**Current diff**:
The changes in the current Jujutsu working-copy commit compared with the repository's mainline bookmark (`main` or `master`).

**Lint baseline**:
The mainline measurements used to identify quality changes during one autopilot run.

**Lint regression**:
A static quality result in modified code that worsens compared with mainline and exceeds its stated threshold, a decline in a dynamic test result such as coverage, or a newly introduced diagnostic. For a newly added function with no baseline, a result beyond its stated threshold counts. Newly added comments are also lint regressions.

**Lint warning**:
Non-blocking feedback about a lint regression, with enough location and context for an implementer to address it.

**Lint iteration**:
One lint run followed by an implementer's response to its feedback. Measuring the lint baseline is separate from an iteration.
