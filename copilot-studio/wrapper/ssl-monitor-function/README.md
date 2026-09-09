# SSL Certificate Monitor — HTTP wrapper

Exposes `ssl_cert_manager.py` over HTTP so Microsoft Copilot Studio can call
it. Copilot Studio invokes REST endpoints; the upstream tool is a CLI. This
closes that gap and nothing else.

**Intended home: the `CarltonBurney/ssl-certificate-monitor` repository**, at
`wrapper/ssl-monitor-function/`. It is staged here because this session was
denied push access to that repo. The `sys.path` logic in `ssl_api.py` resolves
`ssl_cert_manager.py` two directories up, so it works unchanged once moved.

## Layout

| File | Purpose |
|---|---|
| `ssl_api.py` | Validation, normalization, batching. No Azure dependency — this is the part worth testing |
| `function_app.py` | Azure Functions binding layer. Parse, delegate, serialize |
| `tests/test_ssl_api.py` | 36 unit tests, `check_domain()` patched throughout |
| `host.json` | 4-minute timeout, `api` route prefix |
| `local.settings.json.example` | Copy to `local.settings.json` (gitignored) |

## Endpoints

| Method | Route | Auth |
|---|---|---|
| GET | `/api/v1/certificates?domain=&port=` | function key |
| POST | `/api/v1/certificates/batch` | function key |
| GET | `/api/v1/health` | anonymous |

```bash
curl -H "x-functions-key: $KEY" \
  "https://<app>.azurewebsites.net/api/v1/certificates?domain=example.com"
```

```json
{"domain":"example.com","status":"OK","days_left":90,"expiry":"2026-12-01","message":"OK       — certificate valid | example.com | 90d left | expires 2026-12-01"}
```

## Run locally

```bash
cp local.settings.json.example local.settings.json
pip install -r requirements.txt
func start                      # needs Azure Functions Core Tools v4
```

Tests need neither Azure nor a network:

```bash
pip install pytest
PYTHONPATH=<repo-root> python -m pytest tests/ -q
```

## Deploy

```bash
az functionapp create \
  --resource-group <rg> --consumption-plan-location <region> \
  --runtime python --runtime-version 3.11 --functions-version 4 \
  --name <app-name> --storage-account <storage> --os-type Linux

func azure functionapp publish <app-name>
az functionapp function keys list --name <app-name> \
  --resource-group <rg> --function-name get_certificate
```

Put that key in the Copilot Studio connection as `x-functions-key`.

## Four decisions, with reasons

**It calls `check_domain()`, never `run()`.** `run()` calls `save_report()`,
writing a timestamped file on every invocation. Correct for a cron job, wrong
for a web service: the Consumption filesystem is ephemeral and shared across
concurrent invocations, so reports would accumulate and interleave.

**Batch size and worker count are bounded.** `check_domain()` uses a 10s socket
timeout. Worst case is `ceil(N / MAX_WORKERS) * 10s`; at the defaults (50, 8)
that is 70s, inside the 230s Consumption HTTP limit with margin. Raise
`SSL_MAX_BATCH` and you will find the gateway timeout instead of an error.

**Validation happens before any socket opens, for the whole batch.** One bad
entry fails the request rather than half-completing it — a partial batch is
worse than a rejected one, because the caller cannot tell which domains were
actually checked.

**Validation errors are 400, not 500.** The agent treats 500 as "the monitor is
broken" and escalates. A typo'd domain is not an infrastructure fault and must
not page anyone.

## Security

`SSL_DOMAIN_ALLOWLIST` is empty by default, which permits any domain. That
makes this endpoint a general-purpose TLS port prober for anyone holding the
function key — it will reveal which internal hosts speak TLS. Set it to your
own domain suffixes unless the app is network-isolated to the agent.

The upstream tool has no auth of its own — it opens a socket and reads a
certificate. Every access control is in this wrapper.

## Note on the upstream threshold table

Verified by running the code: the tier boundaries in the repo README are off by
one against `THRESHOLDS` in `ssl_cert_manager.py`.

| Tier | README says | Code does |
|---|---|---|
| CRITICAL | 0–7 days | 0–6 (`days_left < 7`) |
| WARNING | 8–30 days | 7–29 (`days_left < 30`) |
| INFO | 31–60 days | 30–59 (`days_left < 60`) |

Observed live: `python.org` at exactly 30 days returns `INFO`, which the README
table places in `WARNING`.

This wrapper and the Copilot Studio topics follow the **code**, since that is
what actually runs. Worth fixing in one direction or the other upstream — the
boundary matters most at CRITICAL, where a certificate with exactly 7 days left
is reported as WARNING and may not get the urgency the README promises.
