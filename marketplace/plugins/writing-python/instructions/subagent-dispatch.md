## Subagent dispatch: `writing-python`

Dispatch requires authorization from the user or the host. Installing the plugin does not grant it.

The skill may dispatch `python-implementer` for a Python task it routes there, and the post-gate
`python-reviewer` pass. Stay inside `review-policy.json`: one reviewer by default, never more than
two unasked.

Nothing else is granted here. Not `Workflow`, not deep research, not fan-out no workflow requires.
If a required dispatch is still unavailable, mark that step incomplete and name it. Never claim a
review pass that did not run.
