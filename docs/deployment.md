# Deployment

## One-command deploy (Cloud Run, your own project)

Prerequisites: a Google Cloud project with **billing linked**, and `gcloud` signed in.

```bash
PROJECT=<your-project-id> scripts/deploy-gcp.sh            # API stays private
PROJECT=<your-project-id> scripts/deploy-gcp.sh --public   # also opens the API (see below)
```

It enables the services, creates the `anthropic-api-key` secret (you paste the key at a hidden
prompt the first time), builds and deploys the API (one instance), builds and deploys the web app
pointed at the API, sets the API's CORS origin to the web app, and health-checks. It refuses to
run against `interstate-dev`. Re-running is safe.

Before `--public`: set a monthly spend limit in the Anthropic console (Billing > Limits). A public
API spends your credits.

Test a private API without opening it:
`gcloud run services proxy travel-planner-api --region us-central1 --project <id>`.

### If a step fails
- `UREQ_PROJECT_BILLING_NOT_FOUND`: billing isn't linked to the project.
- Cloud Build permission errors on deploy: grant the build service account
  `roles/run.admin` and `roles/iam.serviceAccountUser` (new projects sometimes need this).
- Browser says CORS error: `CORS_ORIGINS` on the API must equal the web app's URL exactly.
- The web app shows "Failed to fetch": the API is still private; re-run with `--public`.
- Frontend changes `NEXT_PUBLIC_API_URL` only at **build** time; re-run to rebuild it.

Manual equivalents: `deployment/cloudbuild.yaml` (API), `deployment/cloudbuild-frontend.yaml`
(web), `deployment/terraform/main.tf` (API only; not exercised in CI).

## Caveats

- **Sessions** are a JSON file under `LOGS_DIR`. On Cloud Run that is ephemeral and per-instance:
  saved trips vanish on restart. Fine for a demo; for real use, replace `app/store.py` with
  Firestore or Postgres (the interface is `get/create/save/list/delete`).
- Run with `--max-instances=1` until then, or users will bounce between instances and lose
  their conversation.
- Requests take ~20–60 s (several parallel LLM calls). Raise the Cloud Run request timeout if
  you change the number of options.
- **The deploy is private by default** (`--no-allow-unauthenticated`; Terraform grants no
  `allUsers` invoker). A browser frontend can't call a private service directly. To open it up you
  must choose one of: put the frontend's server in front as an authenticated proxy (recommended),
  add real user auth, or make it public with
  `gcloud run services add-iam-policy-binding travel-planner-api --member=allUsers --role=roles/run.invoker`.
  A public API spends your Anthropic credits.
- **Built-in guards** (all in `core/config.py`): sessions are scoped to an anonymous
  `X-Client-Id` (the web app creates one per browser), chat requests are rate-limited per IP
  (`RATE_LIMIT_PER_MINUTE`, default 8), at most `MAX_CONCURRENT_TURNS` run at once, one request
  makes at most `MAX_LLM_CALLS_PER_REQUEST` model calls, and at most 6 named places are compared.
  These limit abuse; they are not authentication. Also set a monthly spend limit in the Anthropic
  console.
- CI builds the image into GHCR only to prove it builds; `cloudbuild.yaml` and Terraform use
  `gcr.io/<project>/travel-planner-api`. Deploy from Cloud Build.
