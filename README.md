# vidryo_api

Vidyro AI modules: FastAPI backend, plain HTML/CSS/JS frontend, Supabase (Postgres + Auth).

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then fill in the keys (ask the team lead)
fastapi dev app/main.py     # http://localhost:8000  (API docs: /docs)
pytest                      # run tests
```

## Structure

```
app/
  main.py               app setup, routers, serves frontend/
  core/
    config.py           settings from .env
    supabase.py         one shared Supabase client (secret key, server only)
    auth.py             CurrentUser + require_roles(): who is calling, their school and role
  routers/system.py     /api/health, /api/config, /api/me
  modules/              one folder per intern: router.py, service.py, schemas.py
    ai_layer/           Shivraj       /api/ai
    assistant/          Samir         /api/assistant
    notifications/      Samir         /api/notifications
    operations/         Anuj          /api/operations
    finance_hr/         Rojesh        /api/finance-hr
    monitoring/         Raj Krishna   /api/monitoring
frontend/
  index.html            login (Supabase Auth)
  dashboard.html        links to each module page
  pages/                one demo page per module
  js/api.js             api() helper: calls FastAPI with the login token
  css/style.css
supabase/migrations/    database schema (one file per module)
tests/
```

## Rules

- Work on your own branch named `<name>/<feature>` (e.g. `samir/notifications`) and open a PR to `main`. Direct pushes to `main` are blocked.
- Only touch your own module folder, page and migration. Talk to the team lead before changing `app/core/` or someone else's tables.
- Get `school_id` and `role` from `CurrentUser`, never from the request body. Filter every query by `school_id`.
- Log every AI request in `ai_requests` (who, feature, tokens, cost, time, result).
- Mask student names and IDs before any AI call.
- Numbers (totals, averages, marks) are computed by code; AI only writes text. Anything sent or printed needs human approval.
- Put your 10+ Week-1 test cases in `test_cases` and record results in `test_runs`.
- Never commit `.env` or the secret key. The frontend only ever sees the publishable key.
