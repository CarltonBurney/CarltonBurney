# Copilot Studio — Service Desk Assist (Tier I/II)

A Copilot Studio agent for Tier I/II service desk work, grounded in three
sources: a SharePoint knowledge base, an SSL certificate monitor, and a
Microsoft 365 tenant health monitor.

## Status — read this before deploying

| Component | State |
|---|---|
| Agent definition, topics, knowledge config | Authored here, **not yet applied to an environment** |
| SharePoint KB URL | **Placeholder** (`contoso.sharepoint.com`) — must be replaced |
| SSL Certificate Monitor API contract | **Verified** against `ssl-certificate-monitor` @ `86ac18c` — but the tool is a CLI and needs an HTTP wrapper |
| Tenant Health Monitor API contract | **Proposed, unverified** — or substitute Microsoft Graph |
| YAML schema | Parses as valid YAML; **node schema not validated against a live tenant** |
| Branch push | **Pushed** to `claude/paios-original-onedrive-sb38uy` |

Nothing here has run against a Copilot Studio environment. Treat it as a
reviewed starting point, not a tested build.

## Layout

```
copilot-studio/
├── agents/service-desk-tier1/
│   ├── agent.mcs.yaml                  # identity, instructions, guardrails
│   ├── settings.mcs.yaml               # auth, channels, security
│   ├── knowledge/
│   │   └── sharepoint-it-kb.mcs.yaml   # SharePoint KB source
│   ├── actions/
│   │   ├── ssl-certificate-monitor.tool.mcs.yaml
│   │   └── tenant-health-monitor.tool.mcs.yaml
│   └── topics/
│       ├── greeting.topic.mcs.yaml
│       ├── signin-troubleshooting.topic.mcs.yaml   # core Tier I path
│       ├── ssl-certificate-check.topic.mcs.yaml
│       ├── tenant-health-check.topic.mcs.yaml
│       ├── conversational-boosting.topic.mcs.yaml  # KB grounding + honest fallback
│       └── escalate-to-tier3.topic.mcs.yaml
├── connectors/
│   ├── ssl-certificate-monitor/apiDefinition.swagger.json
│   └── tenant-health-monitor/apiDefinition.swagger.json
└── docs/
    ├── architecture.md
    ├── deployment.md
    └── governance.md
```

## The design constraint everything follows from

**The agent is read-only against the tenant.** It has no tool that changes
state — no password reset, no unlock, no license change, no certificate
renewal, no ticket creation. Every path that would require one ends in an
escalation with a prepared handoff summary.

This is not a limitation to remove later. A Tier I/II agent with write access
to a tenant is a Tier III agent with no approval gate, and the failure mode is
a confident wrong action taken on a real account at scale. See
`docs/governance.md`.

Three decisions that follow from it, each of which will look like a bug until
you see the reason:

- **Escalation is deterministic, not model-decided.** It lives in topics with
  explicit thresholds, so it fires on rules rather than on the model judging
  the moment warranted it.
- **General knowledge is off.** When the KB has no answer, the agent says so
  and escalates. The stock behavior — answering from training data — produces
  plausible, confident, wrong IT procedure that a user cannot distinguish from
  a real one.
- **Tenant health is checked before device troubleshooting.** Walking someone
  through an Outlook profile rebuild during an Exchange incident wastes their
  afternoon and adds a ticket to a queue that's already backed up.

## Getting it into Copilot Studio

Two routes, both in `docs/deployment.md`:

- **VS Code extension** (recommended) — clone an agent, replace components
  with these files, apply to your environment.
- **Manual** — create the agent in the maker portal and paste each topic's
  YAML into the code editor.

## Before you deploy — the four blockers

1. Replace the SharePoint URL in `knowledge/sharepoint-it-kb.mcs.yaml`.
2. **Wrap `ssl_cert_manager.py` in an HTTP endpoint** — it is a CLI, and
   Copilot Studio cannot call it directly. See `docs/deployment.md`.
3. Reconcile the tenant monitor spec against your real API, or swap it for
   Microsoft Graph.
4. Create the two connection references named in the tool files.
5. Work through the test cases in `docs/deployment.md`, especially the
   escalation paths — those are the ones that matter and the ones least
   likely to be exercised by casual testing.
