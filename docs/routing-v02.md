# v0.2 private configuration and routing

## Audit and billing

The existing GET-only GitHub audit token needs Metadata, Contents and Actions read on each authorized repository. Set GITHUB_REPOSITORIES to a comma-separated exact allowlist to inspect private repos explicitly. A 404 can mean inaccessible, not absent. Do not assume a public-only audit represents the entire portfolio. Use separate company and personal deployments/configurations to prevent cross-account data exposure. No audit output is committed or posted to public Actions.

For actual personal GitHub Actions billing, set GITHUB_BILLING_USERNAME and a separate GITHUB_BILLING_TOKEN with user-level Plan read permission. The enhanced billing report shows gross, discount, net and quantity per repository/SKU for the current UTC month. It is not an allowance balance. The personal user endpoint does not include separately billed organizations; obtain authorized organization exports separately. GitHub cache inventory gives active cache entry count and bytes, not hit/miss rate. Azure duplicate candidates are grouped by build definition and revision; GitHub candidates by workflow and revision. Neither proves equivalent work, and cross-provider historical deduplication needs explicit shared job identities. No build is cancelled or cache deleted.

## Verified quota input

Use actual provider dashboard/API/export observations, not sampled elapsed build durations. In the private cloud config var FEDERATION_QUOTA_JSON or private quota JSON file, use this schema (all values below are fictional examples, not provider defaults; replace timestamp with the actual observation):

```json
{
  "github": {"unit":"usd","period":"2026-12","observed_at":"2026-12-24T08:00:00Z","source":"provider_dashboard","allowance":10,"used":4},
  "azure": {"unit":"minutes","period":"2026-12","observed_at":"2026-12-24T08:00:00Z","source":"provider_export","allowance":100,"used":30},
  "heroku": {"unit":"hours","period":"2026-12","observed_at":"2026-12-24T08:00:00Z","source":"provider_dashboard","allowance":20,"used":8}
}
```

GitHub uses a verified dollar budget and verified target rate rather than treating unlike runner minutes as interchangeable. Azure and Heroku use actual hosted minutes and shared Eco hours, respectively. Optionally include net_cost_usd from the relevant billing report. Missing, invalid, future, previous-month or over-24-hour observations never become available capacity. Refresh snapshots from the provider dashboards/exports as needed. Azure/Heroku consumption is manually imported, not automatically fetched, and no provider credit is claimed or purchased. Heroku hours are shared with existing apps; reserve room for those apps. Quota snapshots are model inputs, not provider-enforced caps.

## Private opt-in profiles

Use FEDERATION_ROUTING_PROFILES_JSON in the authenticated dashboard or a private profiles file on a durable cloud worker. Example (fictional target, no live authorization):

```json
{
  "lint": {
    "enabled": false,
    "cloud_only": true,
    "preserve_required_checks": false,
    "os": "linux",
    "requires_docker": false,
    "preference": ["github", "azure", "heroku"],
    "targets": {
      "github": {"approved":false,"revision_contract":false,"os":"linux","estimated_minutes":5,
        "verified_usd_per_minute":0.01,"repository":"example/project","workflow":"lint.yml","ref":"main"},
      "azure": {"approved":false,"revision_contract":false,"os":"linux","estimated_minutes":5,
        "organization":"example","project":"project","pipeline_id":123,"ref":"refs/heads/main"},
      "heroku": {"approved":false,"revision_contract":false,"os":"linux","estimated_minutes":2,
        "app":"example-app","task":"self-check","eco_only":true,"benchmarked":false,"memory_mb":128,
        "deployed_revision":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}
    }
  }
}
```

A trusted maintainer must inspect targets, verify rate, memory and runtime and enable the profile only after the required checks, exact revision checkout and permissions work equivalently. GitHub and Azure must accept the fixed federation_revision input and execute only that commit; do not rely on branch tip. Pin and restrict the target workflow/pipeline and maintain the same required-check policy. The planner cannot prove correctness of those target contracts. Heroku only runs predefined packaged tasks (self-check, demo-audit) at the matching deployed revision, Linux, at most 512 MB, no privileged Docker, Eco, and at most 15 minutes. It is not a general-purpose runner or production build service.

Jobs are a private JSON array, e.g. [{"profile":"lint","revision":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}]. No caller-defined provider, command, repository, branch or script is accepted. The planner selects the first compatible approved preferred provider after a 15% reserve, marks repeated profile/revision requests, and queues if no fresh capacity. It does not promise success or guaranteed savings.

```sh
federation route --profiles profiles.json --jobs jobs.json --quotas quota.json
```

The dashboard only simulates. Actual dispatch is disabled by default. An operator may later enable a **single-job** invocation on an explicitly approved private cloud worker with one shared durable 0600 SQLite ledger, separately scoped dispatch credentials, provider-side cost controls and approved profile contracts. Never use the ephemeral Heroku filesystem as the ledger; do not install a local workstation runner. The CLI requires both FEDERATION_ENABLE_DISPATCH=1 and FEDERATION_DURABLE_LEDGER=1, the --execute flag, and --ledger with a pre-provisioned private durable file. GitHub and Azure require independent dispatch permissions; the Heroku token may be broader and must be separately protected. Never store dispatch secrets in the public repo or grant dispatch access to the read-only web process. Duplicate reservations survive restarts on that volume; uncertain submissions are held, not retried. Actual completion and consumption reconciliation, a durable scheduler and automatic provider quota synchronization are not implemented in v0.2. Do not use the execution CLI as an unattended production scheduler.

No repository changes, external jobs, bills or infrastructure are required for auditing or route simulation.
