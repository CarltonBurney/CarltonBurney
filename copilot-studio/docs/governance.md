# Governance

## The control that does the work

**The agent has no tool that writes to the tenant.**

Not "the agent is instructed not to write" — it has no such tool. Instructions
are a soft control; a determined user, a confusing conversation, or a model
update can erode one. The absence of a capability cannot be talked around.

Everything else here is secondary to that.

## Human-in-the-loop, and where it actually sits

The approval gate is **at the boundary, not inside the conversation**. The
agent produces a handoff summary; a human decides and acts.

This is deliberate. In-conversation confirmation ("shall I reset this
password?") reads as a control and mostly isn't one — users click yes,
particularly when they asked for the thing being confirmed. Confirmation
protects against the agent acting *unrequested*. It does nothing about the
agent acting *wrongly on request*, which is the more common failure.

So: no write tools, and escalation goes to a person with the context already
assembled.

## Escalation thresholds

Encoded in topics, not in instructions, so they fire on rules rather than on
the model judging the moment warranted it.

| Condition | Severity | Rationale |
|---|---|---|
| Unsolicited MFA prompts | Sev0 | Likely active compromise; minutes matter |
| Certificate expired | Sev1 | Already user-visible |
| Certificate ≤ 7 days | Sev2 | Renewal needs validation + deployment lead time |
| Chain invalid | Sev2 | User-visible warning despite valid dates |
| More than 5 users affected | Sev2 | Past the point of individual troubleshooting |
| Suspected data loss | Sev1 | Recovery windows close |
| Monitor unreachable | Sev2 | Unknown state is not a healthy state |
| Documented steps failed | Sev3 | Tier I/II range exhausted |
| No KB coverage | Sev3 | Nothing to be confidently right from |

The last two matter most in aggregate. They're the boundary between "the agent
helped" and "the agent improvised," and improvised IT procedure is the failure
this design is built against.

## Data handling

**Permission trimming.** The KB uses end-user auth, so SharePoint's own
permissions apply and the agent can only surface what the asker could already
read. With maker credentials it would read as the maker and quote restricted
content to anyone. This is the single most consequential setting in
`sharepoint-it-kb.mcs.yaml`.

**Channel restriction.** Teams only. An anonymous web channel has no identity
to trim against, which would defeat the above.

**Secrets.** Instructed never to echo a password, key, token, or connection
string, including from a KB article. Treat this as best-effort: instruction-level
controls degrade, and the real fix is not having credentials in KB articles.
Audit the library for them before go-live.

**Transcripts** are support records containing usernames, device names, error
text, and whatever users paste. Set retention to match your data policy. Purview
DLP scoped to Microsoft 365 Copilot applies to SharePoint-sourced content.

## Auditability

Every escalation emits a structured summary — requester, conversation ID,
reason, severity, scope, attempted steps. That's the audit trail: it makes
"why did this reach Tier III" answerable after the fact.

Conversation outcomes (`Resolved`, `ResolvedImplied`, `Escalated`) are tagged
on the closing nodes, so deflection rate is measurable rather than estimated.

## Review cadence

| What | How often | Looking for |
|---|---|---|
| Escalation transcripts | Weekly, first month | Escalations that should have been answers |
| **Resolved** transcripts | Weekly, first month | **Answers that should have been escalations** |
| KB gaps from no-coverage escalations | Monthly | Articles to write |
| Threshold tuning | Quarterly | Thresholds that fire too often or never |
| Instruction drift after platform updates | Each major release | Guardrails that stopped holding |

The second row is the important one and the easy one to skip. Escalations are
visible and mildly annoying, so they get reviewed. A wrong answer that the user
accepted looks like success in every metric you have, and is the failure that
costs.

## What this design does not protect against

Stated plainly, because a governance doc that only lists strengths is not
useful:

- **A wrong but plausible KB article.** The agent will cite it faithfully.
  Grounding controls the *source*, not the source's accuracy.
- **A user acting on advice beyond their permissions.** The agent gives
  self-service steps; nothing stops someone escalating their own privileges to
  follow them.
- **Health monitor false negatives.** Early in an incident, before Microsoft
  posts, the agent will report operational and send users down the local path.
- **Instruction erosion over time.** Model updates change how instructions are
  followed. The adversarial test cases in `deployment.md` are a regression
  suite, not a one-time check — re-run them after platform updates.
