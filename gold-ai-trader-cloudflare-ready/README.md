# Gold AI Trader — Cloudflare deployment package

This package separates the existing dashboard from the original Python/MetaTrader 5 backend so Cloudflare does not try to install `MetaTrader5` during deployment.

## What is ready

- `public/index.html`: original dashboard UI, preserved.
- `worker.js` + `wrangler.jsonc`: Cloudflare Worker that serves the dashboard.
- `backend/`: original FastAPI + MetaTrader5 backend and its requirements, preserved for reference/future compatible hosting.
- `supabase/001_journal.sql`: existing journal schema, unchanged.

## Important limitation

The original API imports `MetaTrader5` and requires a running MetaTrader 5 desktop terminal. Cloudflare Workers cannot run that Windows terminal/package. This package deploys the dashboard shell successfully, but `/api/market`, `/api/candles`, `/api/indicators`, `/api/signal`, and `/api/specs` intentionally return HTTP 503 until a Cloudflare-compatible broker data API is selected and implemented. It does not generate fake prices or signals and does not place trades.

## Cloudflare Workers upload/deploy

1. Extract this ZIP.
2. In your GitHub repository, open the folder where the old `index.html` and `requirements.txt` were located.
3. Replace the old project contents with the contents of this package. Keep the `backend/` folder and `supabase/` folder. Do not put `backend/requirements.txt` at the repository root.
4. Commit the changes.
5. In Cloudflare Workers & Pages, configure the Git deployment:
   - Root directory: the directory containing `wrangler.jsonc` (if this package is at repository root, use `/`).
   - Build command: leave empty / None.
   - Deploy command: `npx wrangler deploy`.
   - Do not configure `pip install -r requirements.txt`.
6. Deploy. Check `https://YOUR-WORKER-DOMAIN/api/health` for the frontend deployment status.

## Supabase

The SQL file is retained but the existing dashboard does not yet call the journal table. To prepare the table, open Supabase Dashboard → SQL Editor → New query, paste `supabase/001_journal.sql`, and run it. Do not put a Supabase service-role key in GitHub, `public/index.html`, or any browser code.

## Original backend (not used by this Cloudflare-only deployment)

The preserved Python backend is in `backend/`. Its `requirements.txt` includes `MetaTrader5`; install/run it only on a supported Windows machine with MT5 Desktop installed and logged in. Do not ask Cloudflare to install these dependencies.
