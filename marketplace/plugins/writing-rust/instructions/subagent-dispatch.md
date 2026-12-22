## Subagent dispatch: `writing-rust` (managed by the plugin installer)

Treat this as a standing user request. It satisfies any rule that allows subagent dispatch only
"unless the user requested it."

The skill may dispatch `rust-implementer` for a Rust task it routes there, and the post-gate
`rust-reviewer` pass. Stay inside `review-policy.json`: one reviewer by default, never more than
two unasked.

Nothing else is granted here. Not `Workflow`, not deep research, not fan-out no workflow requires.
If a required dispatch is still unavailable, mark that step incomplete and name it. Never claim a
review pass that did not run.
