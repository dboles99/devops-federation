# DevOps Federation v0.2

Cloud-only CI portfolio intelligence. Audit GitHub Actions, Azure DevOps and Heroku from one read-only dashboard, identify workflow-cost patterns, and plan quota allocation. The dashboard and audit are read-only; the optional cloud-only dispatcher is disabled by default and requires separate authorization, approved equivalent targets and a durable ledger. No infrastructure is provisioned.

## Quick start

Deploy this repository as a **separate personal Heroku app** using the included Python requirements and Procfile. The local/demo mode is available only when no hosting or provider configuration is present. Hosted dashboards fail closed until account authentication is configured.

For an authenticated private dashboard configure these Heroku config vars using the dashboard:

| Variable | Purpose |
|---|---|
| FEDERATION_AUTH_MODE | github |
| FEDERATION_OAUTH_CLIENT_ID | Dedicated GitHub OAuth App client ID |
| FEDERATION_OAUTH_CLIENT_SECRET | OAuth client secret (keep in Heroku Config Vars) |
| FEDERATION_OAUTH_CALLBACK | Exact HTTPS app URL followed by /auth/callback |
| FEDERATION_GITHUB_USER_IDS | Comma-separated numeric GitHub account IDs explicitly allowed to sign in |
| GITHUB_TOKEN | Read-only repository contents, metadata and Actions access; choose only authorized repos |
| GITHUB_REPOSITORIES | Optional exact owner/repo allowlist, including authorized private repositories |
| GITHUB_BILLING_USERNAME | Account for the enhanced billing report |
| GITHUB_BILLING_TOKEN | Separate fine-grained token with Plan read permission |
| FEDERATION_QUOTA_JSON | Verified private quota snapshots (see routing guide) |
| FEDERATION_ROUTING_PROFILES_JSON | Private approved equivalent job profiles |
| AZURE_DEVOPS_ORG | The organization name, not URL |
| AZURE_DEVOPS_PAT | Project read and Build read only |
| HEROKU_API_KEY | A protected account token; Heroku tokens may grant broader access than this GET-only client needs |

Create a dedicated GitHub OAuth App with the same HTTPS callback URL. The sign-in flow requests no repository or other scopes and refuses unexpected scopes. The OAuth identity token is discarded after verifying the account ID and is separate from the read-only audit token. Use HTTPS. Do not commit credentials or real audit exports. Keep company and personal instances/credentials separate. Check student-credit eligibility, plan capacity and costs before deploying; this repo never provisions Heroku resources itself. The application supports a single web process and one in-memory audit at a time; the snapshot is lost on restart. Sessions are server-side, expire after eight hours or a dyno restart, and use secure cookies. A protected persistent database is future work.

Once deployed, open the app, sign in using the allowed GitHub account, select **Refresh live audit**, wait for completion, and review repository findings and provider status. Refresh does not run code from any repository. The API calls can take several minutes for a large portfolio. Heroku may restart a dyno and interrupt a refresh.

### CLI on a cloud shell

Install with `pip install .` in a cloud environment, then:

```sh
federation audit --demo --output demo.json
federation audit --days 30 --max-repos 100 --max-runs 1000 --sample 10 --output audit.json
federation plan --linux 3622 --windows 1722 --github-credit 18 --azure-minutes 1800 --portable-small 500
```

Snapshot JSON is private. The audit command requires only the credentials for the providers you intend to scan. A configured `FEDERATION_SNAPSHOT` path loads a private snapshot when dashboard authentication is enabled; it must exist in the cloud environment, not be bundled in the public repository. CLI and development tests run in a cloud shell, never as CI on a personal workstation.

## What is implemented

- Repository discovery with explicit bounds, workflow file inventory, YAML parsing, runner and matrix detection.
- Heuristics for redundant triggers, missing concurrency/path filters, cache and browser installation opportunities.
- GitHub run history and job-level sampling; distinguish self-hosted, standard known hosted and unknown runner types; no runner assignment means no observed execution minutes.
- Azure project/build inventory, elapsed build durations (not billing).
- Heroku app/dyno inventory; manual credit and Eco-hour planning.
- Dashboard, JSON API, CLI, quota planner and synthetic demo.
- Exact private-repository allowlists, denied-access reporting, and GitHub active cache usage when permitted.
- Actual GitHub Actions gross/net/discount usage report and quantities by repository/SKU; separately verified quota balances for each provider.
- Repeat-run candidates for GitHub and Azure, including same-commit and push/PR overlap. Cache key/setup, matrix, dependency and Docker recommendations; no automatic YAML rewrites.
- Automatic route selection and dashboard simulation. Optional single-job dispatch CLI with separate credentials and durable deduplication; off by default.

## Accuracy and limits

GitHub reports **observed sampled minutes only**, not extrapolated totals. Job times are rounded per job. Standard public jobs and self-hosted jobs are not charged in the sample estimate; larger/custom/unknown labels are excluded. API limits, permissions, pagination and deleted workflows may affect coverage. Current workflow files may not match historical runs. A missing workflow directory can mean absent or inaccessible.

Azure elapsed build time may include parallel work and cannot be treated as the remaining hosted allowance. The Heroku API adapter reports current dyno inventory, not historical consumption or student credit balance. Enter manually verified quotas and reserve capacity, and benchmark each eligible small job. Heroku dynos are small and ephemeral, not a replacement for privileged Docker runners.

GitHub and Azure minutes are not interchangeable; the planner models the allowance as a dollar budget for GitHub and nominal minutes for Azure. Prices are illustrative reference defaults, configurable as allowance inputs; this is not a billing system and does not enforce provider budget settings.

## Across repositories

No per-repository files are needed for auditing. Use separate scoped credentials and one central service per trust boundary. Routing requires a registered private profile, equivalent target workflows/pipelines and independently authorized dispatch. See the [v0.2 routing guide](docs/routing-v02.md). The older YAML example is conceptual only, not a supported configuration format.

## Test (remote development workspace or hosted CI)

```sh
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

Test fixtures are synthetic and network-free. No integration smoke test is sent to actual provider accounts. Dispatch is a one-job opt-in CLI, not a continuously running scheduler; no web endpoint can trigger it.

## License

Apache License 2.0. See LICENSE.
