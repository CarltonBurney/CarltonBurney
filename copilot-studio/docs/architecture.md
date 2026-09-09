# Architecture

## Shape

```
                        ┌──────────────────────────┐
     Microsoft Teams ───►  Service Desk Assist     │
       (Entra SSO)      │  (Tier I/II)             │
                        └────────────┬─────────────┘
                                     │
              ┌──────────────────────┼──────────────────────┐
              │                      │                      │
     ┌────────▼────────┐   ┌─────────▼────────┐   ┌─────────▼────────┐
     │ SharePoint KB   │   │ SSL Certificate  │   │ Tenant Health    │
     │ (knowledge)     │   │ Monitor (tool)   │   │ Monitor (tool)   │
     │                 │   │                  │   │                  │
     │ end-user auth   │   │ read-only key    │   │ read-only OAuth  │
     │ perm-trimmed    │   │                  │   │ ServiceHealth.   │
     │                 │   │                  │   │ Read.All         │
     └─────────────────┘   └──────────────────┘   └──────────────────┘
                                     │
                        ┌────────────▼─────────────┐
                        │  Escalation to Tier III  │
                        │  (handoff summary only,  │
                        │   no ticket written)     │
                        └──────────────────────────┘
```

## Why three sources rather than one

Each answers a different kind of question, and they fail differently:

| Source | Answers | Freshness | Fails by |
|---|---|---|---|
| SharePoint KB | "What is the procedure for…" | As stale as the library | Citing a superseded SOP |
| SSL Monitor | "When does this certificate expire" | Live | Collapsing every failure into `ERROR` |
| Tenant Health | "Is the service broken right now" | Live | Lagging Microsoft's own posting |

The instruction that resolves conflicts between them is in `agent.mcs.yaml`:
**tools win for live state, the KB wins for procedure.** Without that rule the
model arbitrates, and it tends to prefer whichever source it retrieved last.

## Routing

Generative orchestration picks between knowledge and the two tools per turn.
Escalation does not go through it — that path is classic topic-triggered, with
explicit thresholds.

The reason is failure mode, not capability. Generative routing is good at
"which of these three sources answers this question" and unreliable at "has
this conversation crossed a line where I should stop." The first is a
retrieval problem; the second is a judgment call, made under exactly the
conditions where the model is least likely to make it — a user pushing for
help, several turns deep, with a plausible next step available.

So the thresholds are hard-coded:

| Trigger | Severity | Where |
|---|---|---|
| Unsolicited MFA prompts | Sev0 (security) | `signin-troubleshooting` |
| Certificate expired | Sev1 | `ssl-certificate-check` |
| Certificate ≤ 7 days | Sev2 | `ssl-certificate-check` |
| Certificate lookup returns `ERROR` | Sev2 | `ssl-certificate-check` |
| Health monitor unreachable | Sev2 | `tenant-health-check` |
| KB has no coverage | Sev3 | `conversational-boosting` |
| Documented steps didn't work | Sev3 | `conversational-boosting`, `signin-troubleshooting` |

## Tier boundary

The line is **read versus write**, not difficulty.

In scope: diagnosis, lookup, explanation, and steps the user can perform with
their own permissions.

Out of scope, always: anything changing tenant state, anything affecting more
than five users, anything security-adjacent, anything involving suspected data
loss.

The certificate topic shows the boundary clearly. The agent will tell you a
certificate expires in three days, who issued it, and that the chain is
broken. It will not renew it. Diagnosis is cheap and reversible; a bad
rotation on a public endpoint is a visible outage.

## Known gaps

- **No ticket integration.** Escalation produces a summary a human pastes. Add
  a ServiceNow or Dataverse tool if you want it filed automatically — but
  gate creation behind confirmation, or an incident queue fills with
  duplicates during the exact event when that hurts most.
- **No device context.** The agent can't see Intune compliance, sign-in logs,
  or Conditional Access state, so it can't distinguish "wrong password" from
  "blocked by policy." Both surface to the user as a failed sign-in. This is
  the single largest cause of unnecessary escalation in this design.
- **Health monitor lag.** Microsoft's own posting lags real incidents. An
  operational reading early in an outage is a false negative, and the agent
  will send the user down the local-troubleshooting path.
- **KB staleness is unmonitored.** Nothing here detects an article that has
  gone out of date. The `/_Archive` convention is a manual discipline.
