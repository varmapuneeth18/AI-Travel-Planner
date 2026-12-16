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
- `--allow-unauthenticated` exposes a paid API. Add rate limiting or auth before sharing the URL.
