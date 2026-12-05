#!/usr/bin/env bash
# Deploys DefectLah to Cloud Run. Your Gemini API key stays in Secret Manager; it is never printed.
set -euo pipefail
PROJECT="$(gcloud config get-value project 2>/dev/null)"
REGION="${REGION:-asia-southeast1}"
SERVICE="${SERVICE:-defectlah}"
OPEN="${OPEN:-0}"   # OPEN=1 bash deploy.sh  -> no passcode (rate limits still apply)
echo "Project: $PROJECT  Region: $REGION  Service: $SERVICE  Open (no passcode): $OPEN"

gcloud services enable run.googleapis.com cloudbuild.googleapis.com secretmanager.googleapis.com artifactregistry.googleapis.com --quiet

if ! gcloud secrets describe gemini-key >/dev/null 2>&1; then
  read -r -s -p "Gemini API key (hidden): " KEY; echo
  printf %s "$KEY" | gcloud secrets create gemini-key --data-file=- --quiet
  unset KEY
fi

if [ "$OPEN" != "1" ] && ! gcloud secrets describe demo-passcode >/dev/null 2>&1; then
  read -r -p "Pick a passcode for the app (you will give it to the judges): " PC
  printf %s "$PC" | gcloud secrets create demo-passcode --data-file=- --quiet
  unset PC
fi

NUM="$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')"
SA="${NUM}-compute@developer.gserviceaccount.com"
SECRETS="gemini-key"
[ "$OPEN" != "1" ] && SECRETS="gemini-key demo-passcode"
for SECRET in $SECRETS; do
  gcloud secrets add-iam-policy-binding "$SECRET" --member="serviceAccount:$SA" --role=roles/secretmanager.secretAccessor --quiet >/dev/null
done

# --set-secrets replaces the service's whole secret list, so leaving APP_PASSCODE out removes the passcode.
if [ "$OPEN" = "1" ]; then
  SECRET_MAP="GEMINI_API_KEY=gemini-key:latest"
else
  SECRET_MAP="GEMINI_API_KEY=gemini-key:latest,APP_PASSCODE=demo-passcode:latest"
fi
gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$SA" --role=roles/run.builder --quiet >/dev/null 2>&1 || echo "(could not grant run.builder; continuing)"

gcloud run deploy "$SERVICE" --source . --region "$REGION" --allow-unauthenticated \
  --set-secrets "$SECRET_MAP" \
  --set-env-vars "AGENT_MODEL=${AGENT_MODEL:-}" \
  --min-instances 1 --max-instances 1 --timeout 3600 --memory 1Gi --cpu 1 --quiet

URL="$(gcloud run services describe "$SERVICE" --region "$REGION" --format='value(status.url)')"
echo
echo "Live at: $URL"
