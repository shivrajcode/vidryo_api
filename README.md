# vidryo_api

Vidyro AI modules: FastAPI backend, React frontend (`web/`), Supabase (Postgres + Auth).

## Run locally

Backend (FastAPI, http://localhost:8000, API docs at /docs):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then fill in the keys (ask the team lead)
fastapi dev app/main.py
python -m pytest            # run tests (plain `pytest` cannot import `app`)
```

Frontend (React + Vite, http://localhost:5173), in a second terminal:

```bash
cd web
npm install
npm run dev                 # forwards /api to the backend on :8000
```

Open http://localhost:5173. To run everything from one server instead, build the
frontend once (`cd web && npm run build`) and open http://localhost:8000: FastAPI
serves `web/dist`.

On the sign-in page (local only) the **Demo login** buttons fill in a demo account
for each role: Super Admin, School Admin, Teacher, Accountant, Staff, Parent,
Student and Admin of the second school. The password is `DEMO_PASSWORD` in `.env`:
everyone must use the same value, so ask the team lead for it.

The demo data and logins already exist in the shared Supabase project, so you do not
need to seed. `python -m scripts.seed_demo` is only for setting up a new, empty project
or refreshing the demo data; it never changes the password of an existing login.

See the [family module guide](app/modules/assistant/README.md) for assistant, notice and notification workflows.

## Structure

```
app/
  main.py               app setup, routers, serves the built React app (web/dist)
  core/
    config.py           settings from .env
    supabase.py         one shared Supabase client (secret key, server only)
    auth.py             CurrentUser + require_roles(): who is calling, their school and role
  routers/system.py     /api/health, /api/config, /api/me
  modules/              one folder per intern: router.py, service.py, schemas.py
    ai_layer/           Shivraj       /api/ai            AI gateway + cost meter
    report_cards/       Shivraj       /api/report-cards  report-card comments
    assistant/          Samir         /api/assistant
    notifications/      Samir         /api/notifications
    operations/         Anuj          /api/operations
    finance_hr/         Rojesh        /api/finance-hr
    monitoring/         Raj Krishna   /api/monitoring
web/                    React frontend (Vite + TypeScript)
  src/App.tsx           routes: / landing, /login, /app/* signed-in pages
  src/components/       AppShell (sidebar + app bar), Icon, small UI pieces
  src/lib/              api.ts (calls FastAPI with the login token), auth, nav, types
  src/pages/            one file per page; Landing + landing-content.ts (copy, pricing)
  src/styles/           base.css (app), landing.css, login.css, print.css
supabase/migrations/    database schema (one file per module)
scripts/
  seed_demo.py          demo data + demo logins (refuses to run unless APP_ENV=local)
  record_tests.py       run Shivraj's test cases, save pass/fail to test_cases/test_runs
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

## Using the AI gateway (every intern)

Never call an AI provider directly. Call the gateway; it checks the role,
tries your cheap code/rule answers first, checks the school's limits,
masks student names/IDs/phones, calls the AI, restores names, computes
cost and logs the request to `ai_requests`.

```python
# app/modules/<your_module>/tools.py  (import it from your router)
from app.modules.ai_layer.registry import HandlerContext, ToolSpec, registry

async def from_data(ctx: HandlerContext) -> str | None:
    ...                      # answer from the database, or None to let AI handle it

registry.register(ToolSpec(key="parent_student_assistant", no_ai=from_data,
                           system_prompt="You help parents ..."))

# app/modules/<your_module>/router.py
from app.core.auth import CurrentUser
from app.modules.ai_layer.dependencies import Gateway

@router.post("/ask")
async def ask(body: AskIn, user: CurrentUser, gateway: Gateway):
    result = await gateway.run(user, "parent_student_assistant", body.question)
    return {"answer": result.text, "route": result.route}
```

Your tool must exist in `ai_tools` and your roles in `ai_role_permissions`
(see `supabase/migrations/20261214000008_ai_gateway.sql`). Gateway errors are
returned as JSON with a `code`: 403 not allowed, 429 school limit reached,
503 AI provider down.
