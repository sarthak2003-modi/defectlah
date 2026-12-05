# Cloud Run Deployment Rules (DefectLah)

- Bind the HTTP server to 0.0.0.0 and read PORT from the environment (default 8080). See the Dockerfile.
- Health check: `/healthz` returns 200. On a *.run.app URL, Cloud Run's front end reserves paths ending in `z`, so `/healthz` gets a Google 404 there; use `/api/health` on the live URL.
- Use the official google-genai SDK and read GEMINI_API_KEY from the environment. On Cloud Run it is injected from Secret Manager (`--set-secrets`); never hardcode keys or bake credential files into the image.
- The browser never sees the API key: it gets single-use ephemeral Gemini Live tokens from `/api/token`.
- Keep a clean Dockerfile and requirements.txt; deploy with `bash deploy.sh` (source deploy to asia-southeast1, `--allow-unauthenticated`).
- State: bookings and report jobs live in memory, so the service runs with `--min-instances 1 --max-instances 1`. Nothing relies on container disk across restarts. Move bookings to Firestore before scaling past one instance.
- Rate limits: per-IP windows and a daily ceiling per endpoint protect the Gemini quota; callers get HTTP 429 with a friendly "try again in a minute".
- Only Gemini / Google models in the product flow (Gemini Live, Decision 1, Gemini 4, Managed Agents).
