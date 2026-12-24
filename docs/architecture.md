> v0.1 architecture notes; see routing-v02.md for current audited routing capabilities.

# Architecture

One cloud app receives read-only requests from the dashboard, invokes GET-only adapters, creates a normalized snapshot and exposes its results. The browser does not receive provider credentials. Demo mode has zero provider calls.

```mermaid
flowchart TD
  U[Authenticated dashboard] --> A[Read-only audit API]
  A --> G[GitHub repository and Actions metadata]
  A --> Z[Azure project and build metadata]
  A --> H[Heroku app and dyno metadata]
  A --> S[In-memory private snapshot]
  S --> P[Static analysis and quota planner]
```

## Data model

- Snapshot: schema version, mode, UTC timestamp, requested period, explicit limits.
- GitHub repository: visibility, workflows, sampled job minutes, run counts, repeated same-commit groups, failures, cancellations, warnings.
- Azure project: build counts, observed elapsed duration, warnings.
- Heroku app: region and current dyno type/size/state, warnings.
- Planner: eligible capacity and queued minutes, with explicit reserve; never dispatches.

## Guardrails

- No local runner, no additional infrastructure provider.
- GET-only clients; official fixed API hosts, redirect denied, credential-bearing error payloads not returned.
- Never publish live snapshots, tokens, private repository labels or names in issue reports. Workflow analysis does not store command bodies.
- Auth is minimal HTTP Basic for a private single-user MVP. Do not deploy with valuable data to an unrestricted public dashboard; HTTPS and a unique strong password are mandatory. Company approval and separated service identities required. Use SSO/role model before multi-tenant use.
- No untrusted code execution, automatic PR modification, credential collection, deployment or purchase.
- Do not remove required checks or security scanning on the basis of heuristics.
- Use Heroku credits exclusively within applicable educational program terms.

## Roadmap

v0.2: persistent snapshot history, billing export import, calibrated per-workload duration models, stronger authentication and PAT lifecycle handling.
v0.3: profile templates and affected-component rules for opt-in repositories.
Later: controlled dispatch, real build-result reporting, provider-qualified isolation and explicit spend approval; design separate from the audit service.

## Official API documentation

- https://docs.github.com/en/rest/repos/repos
- https://docs.github.com/en/rest/actions/workflow-runs
- https://docs.github.com/en/rest/actions/workflow-jobs
- https://learn.microsoft.com/en-us/rest/api/azure/devops/core/projects/list?view=azure-devops-rest-7.1
- https://learn.microsoft.com/en-us/rest/api/azure/devops/build/builds/list
- https://devcenter.heroku.com/articles/platform-api-reference
