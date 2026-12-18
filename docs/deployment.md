# Deployment

## Backend (Cloud Run)

```bash
# one-time: store the key
gcloud secrets create anthropic-api-key --replication-policy=automatic
printf '%s' "$ANTHROPIC_API_KEY" | gcloud secrets versions add anthropic-api-key --data-file=-

# build, push, deploy
gcloud builds submit --config deployment/cloudbuild.yaml \
  --substitutions=_FRONTEND_ORIGIN=https://your-frontend.example.com
```

The Cloud Run service account needs `roles/secretmanager.secretAccessor` on the secret.
`deployment/terraform/main.tf` creates the same service and secret container.
(Terraform is provided but not exercised in CI; run `terraform plan` before applying.)

## Frontend

Any Next.js host. Set `NEXT_PUBLIC_API_URL` to the backend URL at **build time**.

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
