#!/usr/bin/env bash
# Deploys the API and the web app to Cloud Run in YOUR Google Cloud project.
#
#   PROJECT=my-project scripts/deploy-gcp.sh            # private API, nothing public
#   PROJECT=my-project scripts/deploy-gcp.sh --public   # also opens the API to the internet
#
# Prerequisites (see docs/deployment.md): billing linked to the project, `gcloud` signed in.
# Safe to re-run; every step is idempotent. The API key is typed by you at a hidden prompt the
# first time (it is sent straight to Secret Manager and never stored in this repo or shell history).
set -euo pipefail

PROJECT="${PROJECT:?set PROJECT=<gcp project id>}"
REGION="${REGION:-us-central1}"
API=travel-planner-api
WEB=travel-planner-web
PUBLIC=false
[ "${1:-}" = "--public" ] && PUBLIC=true

cd "$(dirname "$0")/.."
g() { gcloud --project "$PROJECT" "$@"; }

echo "==> Project: $PROJECT  Region: $REGION  Public API: $PUBLIC"
if [ "$PROJECT" = "interstate-dev" ]; then echo "Refusing to deploy into interstate-dev."; exit 1; fi

echo "==> 1/7 Enable services"
g services enable run.googleapis.com cloudbuild.googleapis.com \
  secretmanager.googleapis.com artifactregistry.googleapis.com

echo "==> 2/7 Secret for the Anthropic key"
g secrets describe anthropic-api-key >/dev/null 2>&1 ||
  g secrets create anthropic-api-key --replication-policy=automatic
if [ -z "$(g secrets versions list anthropic-api-key --limit=1 --format='value(name)')" ]; then
  read -rsp "Paste your Anthropic API key (hidden): " KEY; echo
  printf '%s' "$KEY" | g secrets versions add anthropic-api-key --data-file=-
  unset KEY
fi
NUM="$(g projects describe "$PROJECT" --format='value(projectNumber)')"
g secrets add-iam-policy-binding anthropic-api-key \
  --member="serviceAccount:${NUM}-compute@developer.gserviceaccount.com" \
  --role=roles/secretmanager.secretAccessor >/dev/null

echo "==> 3/7 Build and deploy the API (private, 1 instance)"
g builds submit --config deployment/cloudbuild.yaml \
  --substitutions="_IMAGE=gcr.io/$PROJECT/$API,_SERVICE_NAME=$API,_REGION=$REGION,_FRONTEND_ORIGIN=http://localhost:3000" .
API_URL="$(g run services describe "$API" --region "$REGION" --format='value(status.url)')"
echo "API: $API_URL"

echo "==> 4/7 Build and deploy the web app (points at the API)"
g builds submit --config deployment/cloudbuild-frontend.yaml \
  --substitutions="_IMAGE=gcr.io/$PROJECT/$WEB,_SERVICE_NAME=$WEB,_REGION=$REGION,_API_URL=$API_URL" .
WEB_URL="$(g run services describe "$WEB" --region "$REGION" --format='value(status.url)')"
echo "Web: $WEB_URL"

echo "==> 5/7 Allow the web app's origin on the API (CORS)"
g run services update "$API" --region "$REGION" --update-env-vars "CORS_ORIGINS=$WEB_URL" >/dev/null

if $PUBLIC; then
  echo "==> 6/7 Open the API to the internet (it spends your Anthropic credits: set a spend limit!)"
  g run services add-iam-policy-binding "$API" --region "$REGION" \
    --member=allUsers --role=roles/run.invoker >/dev/null
else
  echo "==> 6/7 Skipped (API stays private). Re-run with --public to open it."
fi

echo "==> 7/7 Health check"
if $PUBLIC; then
  curl -fsS "$API_URL/health" && echo
else
  echo "API is private: test with  gcloud run services proxy $API --region $REGION --project $PROJECT"
fi
echo "Done. Open: $WEB_URL"
