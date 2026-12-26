# Tech debt

## Bugs

- Mobile viewport zoomed in after login: fixed (2026-10-08). Not a layout
  overflow (nothing is wider than 375px): iOS Safari zooms in when a form
  field under 16px is focused, and the zoom outlasts the page, so tapping
  the 14px login fields left the dashboard zoomed. `Input`, `Textarea` and
  `Select` are now 16px below the `md` breakpoint and 14px from it, so
  desktop is unchanged. A Playwright test at 375px fails if any field on
  login, signup, the dashboard, quick capture or project detail is under
  16px.
- Link label placeholder clipped ("Label (optic") on project detail: fixed
  (2026-10-08). Found while fixing the zoom bug; the 112px-wide field was
  already too narrow for the placeholder at 14px. Now `w-36`.

## Security

- Rate limiting: done (2026-10-02). Login 5 and sign-up 3 attempts per minute
  per IP, plus API Gateway stage throttling at 50 rps, burst 100. IPv6 is
  handled (bare, bracketed and IPv4-mapped addresses; counted per /64). The
  per-IP limits are per Lambda container, not shared: accepted, with the bound
  and the options in `security/RATE_LIMITING.md`.
- Rate limits keyed on the real client behind Cloudflare: done (2026-10-02).
  `TRUSTED_PROXY_IPS` (Cloudflare's ranges, set on the dev and prod GitHub
  environments) lets the limiter read the client from `X-Forwarded-For`.
  Verified from two networks (2026-10-04): the second network got 401, not
  429.
- Block direct calls to the public `execute-api` endpoint: done (2026-10-02).
  CloudFront sends a secret `X-Origin-Verify` header and the backend answers
  403 without it. Verified on dev and prod: direct calls get 403, the site
  works.
- Gitleaks in CI: done (2026-10-02). The `secrets-scan` job in `ci.yml` scans
  the full history on every PR and push and gates the dev deploy; reviewed
  false positives are in `.gitleaksignore`.
- Account and project caps per user: done (2026-10-02). 1000 accounts
  (deployed), 500 projects per user, 500 notes per project
  (`backend/app/core/quotas.py`).
- Cap password length on `/auth/login`: done (2026-10-02). 256 characters,
  checked before argon2.
- Text field length limits: done (2026-10-02). Project name 256, pitch 2000,
  description 5000, next action 1000, note body 10000 characters; API 422s
  and Postgres CHECK constraints (migration `0002`).
- Length limits on tags, links and display name: done (2026-10-03). 50 tags
  of up to 64 characters, 50 links (URL 2048, label 200), display name 100;
  API 422s, CHECK constraints for the counts and the display name (migration
  `0003`).
- Security headers: done (2026-10-03). CloudFront response headers policy
  with a strict CSP (no inline scripts), HSTS (one year, includeSubDomains,
  preload), `X-Frame-Options: DENY`, nosniff and Referrer-Policy.
- Container image scan: done (2026-10-03). trivy found 8 HIGH in the Lambda
  base image's OS packages and an old bundled pip; the Dockerfile now applies
  OS security updates and removes pip. Patched build: no CRITICAL, HIGH,
  MEDIUM or LOW findings (`security/IAC_SCANS.md`).
- IaC scans: done (2026-10-03). tfsec and checkov over `infra/hub`; S3
  encryption made explicit and ECR tags made immutable, the rest accepted
  with reasons (`security/IAC_SCANS.md`).
- GitHub Actions on Node.js 24: done (2026-10-03). Every action updated; no
  Node 20 deprecation warnings in CI.
- GitHub Actions pinned to commit SHAs: done (2026-10-03), in every workflow.
- Decide what to do about the writable demo account. Retiring it means
  removing that environment's entry from `demo_passwords` and re-applying.
- Observability: done. Metrics, traces, logs and alerting in dev and prod.
  Frontend error reporting: done (2026-10-02, `POST /client-errors`), and
  exported to Grafana Cloud (Loki) as OTLP logs since 2026-10-03.
- Neon point-in-time restore test: done (2026-10-04, pass;
  `ops/DEPLOYMENT.md`, "Backup Testing"). History window is 6 hours on the
  free plan.
- Dependency scans in CI: done (2026-10-04, `dependency-scan` job, gates
  the deploy on HIGH and CRITICAL).
- Scans between pushes: done (2026-12-26, `weekly-health.yml` and
  Dependabot). Two `react-router` advisories had gone unnoticed because
  scans only ran on a push (`ops/HEALTH_CHECKS.md`).
- Protect `main` against force-pushes and deletion: done (2026-10-04,
  ruleset `protect-main`; found in the PR audit).
- Alerting on user impact, as code, with an on-call agent that wakes on it
  and rolls dev back: done (2026-10-17, `infra/hub/grafana.tf`,
  `observability-alert-handler.yml`, `rollback-dev.yml`). The hand-made
  registration error rate rule it replaces is to be deleted in Grafana.
- Still open, not blockers: alerts beyond project creation (all-endpoint
  5xx, latency, client error reports); a real `tofu plan` on pull requests
  (needs a plan-only environment the AWS role trusts for PR branches);
  self-service account deletion and export (not in the product spec); a
  privacy notice and data-request contact (`security/DATA_POLICY.md`).

## Migrations

- Move to Alembic: done (2026-10-02). Baseline `0001` matches the old
  `create_all()` schema; existing databases are stamped automatically.
- Run migrations before the new API code goes live: done (2026-10-02). CI and
  promote update and run the bootstrap function, then apply everything else.

## Testing

- End-to-end tests with Playwright: done, run against Docker Compose and in
  CI (2026-10-02).
- Integration tests against Docker Compose and real Postgres: done
  (2026-10-02, `backend/tests/integration/`).
- Makefile for the common commands: done (2026-10-02).
- Integration and E2E jobs gate the dev deploy: done (2026-10-03).
- Backend formatter and linter: done (2026-10-04). Ruff (lint and format),
  configured in `backend/pyproject.toml`; `make lint-backend`, `make fmt`;
  CI fails on any finding.
- Form `maxLength` matching the API limits: done (2026-10-04, every text
  field, from `frontend/src/lib/limits.ts`; a backend test keeps the two in
  step).
- MCP server and guard hook tests in CI: done (2026-10-13). Unit tests and
  Ruff in the `test` job, the MCP live test against the Compose stack in
  `e2e`, pip-audit over `mcp-server/uv.lock` in `dependency-scan`.
- Playwright tests for the Compose frontend container: done (2026-10-13),
  in `integration.spec.ts` (security headers, SPA routing, the `/api`
  proxy, a browser journey with no CSP violations).
- Frontend lint, format check and build in CI: done (2026-10-08), in the
  `test` job, gating the dev deploy like the rest. `pnpm lint` now passes
  `--max-warnings 0`, since plain `eslint .` exits 0 on warnings and the
  "0 warnings" rule wasn't enforced by the command.
- One test command: done (2026-10-17, `make test-all`: unit, integration,
  the MCP live test and both Playwright projects, on a Compose stack it
  starts and stops).
- Deprecation warnings in the test run (httpx, anyio, Mangum): done
  (2026-10-02). `httpx2`, Starlette 1.7.0; Mangum's one warning filtered with
  the reason, since 0.22.0 is the latest release.

## Observability

- Prod SERVICE_VERSION SemVer versioning: done. `promote.yml` runs
  `service-version.sh` against the promoted image's commit.
- Key journey instrumented: done (2026-10-17). Project creation has a
  trace, metrics with `hub_environment` and a latency exemplar, and one
  structured `app.projects` log line, all sharing the `trace_id`.
- Alerting as code and the automatic on-call agent: done (2026-10-17).
  The end-to-end drill on dev passed on 2026-10-17
  (`security/OPERATIONAL_DIAGNOSIS.md`, "2026-10-17: drill closed,
  automatic rollback proven on dev").
- Prod alert email routing: open decision. Prod alerts route only to the
  dispatch contact point (the on-call agent diagnoses them and opens an
  issue); no email routing is configured for prod.

## Deferred features

- Attachments. Needs an upload-mechanism decision (direct-to-S3 presigned vs
  proxied) first.
- PWA installability. No manifest or service worker.

## Open questions

- Logout-on-any-failure: resolved (2026-10-02). Root cause: the on-load
  session check treated any failure as signed out. Now only a 401 does; other
  failures retry once, then show a "Can't reach the server" screen, and a
  database outage is a 503 (`ops/TROUBLESHOOTING.md`).

## Completed work, by session

**2026-10-02, security hardening (P3a to P3d) and follow-ups**

- Alembic migrations, and the bootstrap running them on every deploy.
- Login password cap; account, project and note caps; `POST /client-errors`
  with frontend error reporting; `security/RATE_LIMITING.md` and
  `security/AGENT_SECURITY.md`.
- Integration tests on Postgres, Playwright against Docker Compose and in
  CI, the Makefile, and the `ops/` and `security/` directories.
- The logout-on-any-failure fix.
- Text length limits (migration `0002`); migrations moved before the code
  switch in CI and promote; rate limits keyed on the real client behind
  Cloudflare (`TRUSTED_PROXY_IPS`).
- Test-run deprecation warnings cleared; GitHub Actions on Node.js 24.

**2026-10-03, remaining hardening**

- CloudFront security headers (CSP, HSTS and related).
- trivy scan of the prod image, and the Dockerfile fixes for its findings.
- tfsec and checkov over `infra/hub`, with S3 encryption and immutable ECR
  tags.
- GitHub Actions pinned to commit SHAs.
- Frontend error reports (and database-outage and origin-verification logs)
  exported to Grafana Cloud as OTLP logs.
- Length limits on tags, links and display name (migration `0003`).
- Integration and E2E jobs gating the dev deploy.
- This file.

**2026-10-08, review follow-ups**

- The mobile zoom-after-login bug, and the clipped link label placeholder.
- Frontend lint, format check and build in CI; ESLint fails on warnings.
- Root `.gitignore` tidied: the leftover v0/Vercel entries and duplicate
  lines removed, the rest grouped. The set of ignored files is unchanged.
- Root `README.md` documents every `make` target (a new "Make Targets"
  section); eight were missing, including `install` and `docker-down`.

**2026-10-13, agent extension pack and the full system in Compose**

- `mcp-server/`: the Hub MCP server (official `mcp` SDK 2.2.0), with unit,
  contract, stdio and live tests; `.mcp.json`.
- `agent-hooks/guard.py`: the Claude Code guard hook, with tests;
  `.claude/settings.json`. Confirmed live: it denied a `git commit`.
- `agent-capabilities/README.md`: the capability index.
- `frontend/Dockerfile`, `nginx.conf`: the web app in Docker Compose on
  :8080; `make docker-up` waits for it.
- README: the "AI-Native Development Workflow" section rewritten (tools
  and roles, the prompt log, context files, manual review and
  verification); the two diagram placeholders replaced by Mermaid
  diagrams; v0's role in the first frontend stated accurately.
- Issues found and fixed in the same session: the frontend image had a
  MEDIUM zlib CVE (OS packages now upgraded at build) and no healthcheck;
  nginx advertised its version (`server_tokens off`); nginx would have
  kept proxying to a recreated backend's old IP (now re-resolves through
  Docker's DNS); the root `.gitignore` had no Python entries, so the new
  folders' `__pycache__/` and `.venv/` showed as untracked;
  `security/DATA_POLICY.md` said user content never reaches an AI
  service, which the MCP server changes (now stated, with who and how);
  the README's frontend history credited Claude Code with the v0
  scaffold; the first version of the guard hook denied two harmless
  things (heredoc bodies mentioning a secrets file, and the documented
  `tfsec --exclude-path terraform.tfvars` scan), so it now skips heredoc
  bodies and exclusion-option values, with tests; `AGENTS.md` and the
  README said the `security-scanning` skill runs trivy and the IaC scans,
  but it didn't (its own limitations said so), so it now has that step,
  plus pip-audit and bandit for the MCP server and the hook.

**2026-10-17, rubric completion: alerting, on-call agent, tracker**

- The on-call agent wakes on a Grafana alert (`repository_dispatch`,
  `grafana-alert`), triages it, diagnoses it with OpenAI on a tracking
  issue, and on dev rolls back to the previous image (`rollback-dev.yml`)
  with a health check. Prod is diagnosis only.
- The alert is code (`infra/hub/grafana.tf`): project creation 5xx rate
  above 2% over 5 minutes, at least 10 requests, dev and prod; webhook
  contact point and notification policy. CI passes `GRAFANA_URL`,
  `GRAFANA_AUTH` and `GH_DISPATCH_TOKEN`.
- `lambda_image_tag`, `service_version` and `trusted_proxy_ips` are
  required with no default (an empty proxy list is refused), so a run
  without CI's values fails instead of planning a downgrade. OpenTofu
  runs in CI only (`infra/BOOTSTRAP.md`); PRs get `tofu fmt` and
  `tofu validate`.
- Project creation logs one structured line with its `trace_id`;
  `FAULT_INJECT_5XX` for the drill (dev only).
- `make test-all`; GitHub Issues as the tracker (six backfilled, #6 to
  #11, two built issue first, #12 and #13); `AGENT_TEAM.md`.
- Issue #12 closed the known mismatch in `product-spec.md`: the API now
  refuses blank project names and note bodies. Issue #13 added the
  dashboard's project count.

**2026-10-13, security sweep remediation**

- Every finding from the day's security sweep fixed or decided, with a
  test where practical and one entry each in
  `security/REMEDIATION_LOG.md`: H1 to H3, M1 to M4, L1 to L8, and four
  issues found while fixing them (N1 to N6). Nothing left open. Prod
  was verified after promotion by `promote.yml` run 38451508786.

## Project requirements

- Root `README.md`: done.
- `product-spec.md` at the repo root: done (2026-10-04, moved from `docs/specs.md`).
- Separate unit and integration tests with markers or subdirectories, and
  document the command for each: done (2026-10-02, the `integration` pytest
  marker; `backend/README.md`, `frontend/README.md`).
- `ops/` directory: done (2026-10-02).
- `security/` directory: done (2026-10-02), containing:
  - agent and extension security notes (`AGENT_SECURITY.md`): done
  - AI tool and data policy (`DATA_POLICY.md`): done
  - deterministic security scan output (checkov and tfsec over `infra/`,
    pip-audit over backend deps, trivy over the image): done (2026-10-03,
    `IAC_SCANS.md`, `DEPENDENCIES.md`)
  - PR audit output: done (2026-10-04, `PR_AUDIT.md`)
  - operational diagnosis output: done (2026-10-04, `OPERATIONAL_DIAGNOSIS.md`)
- `agent-capabilities/`, `agent-hooks/`, `mcp-server/`, and either `plugins/`
  or `custom-agent/`, plus `docs/agent-extension-pack.md` and
  `docs/permissions.md`: done (2026-10-13). Reusable workflows (the four
  skills), a subagent (QA engineer), an MCP server (`mcp-server/`, five
  tools, no deletes), a hook (`agent-hooks/guard.py`, plus the gitleaks
  pre-commit hook), `custom-agent/`, and the index in
  `agent-capabilities/README.md`.
- The full system in Docker Compose, frontend included: done (2026-10-13).
  A `frontend` service (nginx on :8080) serves the production build and
  proxies `/api/*` like CloudFront.
- Promote to prod so `hub.dnls.dev` is live: done.
- Make the repo public before peer review: done (https://github.com/rdanielsstat/hub-platform).
- Do not destroy the stack until peer review is finished.
