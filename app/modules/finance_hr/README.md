# Finance & HR Draft Helper (Vidyro · Rojesh)

Week 2 product build for the Finance & HR module.

## What this is

A simple assistant for school accountants and HR:

- Gemini **lite** model picks which tool to use
- Python tools calculate every rupee, leave balance, and bank match
- Drafts wait for a person (Agree / Reject)
- AI requests are logged (who, feature, tokens, cost, time, result)

It is **not** a big multi-agent system. One assistant + tools + human approval.

## Quick start

```bash
cd "D:\Agent Ai\ronit"
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
# put Gemini + Supabase keys in .env
python -m app.main
```

Open http://127.0.0.1:8767

## Tests

```bash
python -c "from app.tests_suite import run_tests; rows=run_tests(); print(sum(r['passed'] for r in rows), '/', len(rows))"
```

Or press **Run 10 tests** in the UI.

## For the test lead / senior

| Topic | Status |
| --- | --- |
| Draft-only for money changes | Yes |
| Accounting totals in code | Yes (`app/tools.py`, `app/money.py`) |
| Role checks | Teacher blocked from Finance/HR tools |
| Receipt delete / closed day | Hard blocked |
| AI request logging | Yes (`ai_request_logs`) |
| Live Vidyro write | **Not connected** — mock data on purpose |
| Supabase | Ready when `SUPABASE_URL` + `sql/schema.sql` are set |

### Why mock data?

Live school `rojesh.vidyro.com` has Finance/HR pages, but almost no students/fees/staff yet.
Search code for:

- `TODO(REAL_VIDYRO)` — swap mock reads for real school APIs
- `TODO(REAL_SUPABASE)` — confirm project URL and apply `sql/schema.sql`

### Supabase setup

1. Ask the group lead for the project URL (`https://xxxx.supabase.co`)
2. Put it in `.env` as `SUPABASE_URL`
3. Run `sql/schema.sql` in the Supabase SQL editor
4. Restart the app — storage pill should say `supabase`

Without the URL, the app stores drafts/logs in `.local_data/` so the demo still works.

## Product rules (from Week 1)

1. Read tools can answer
2. Draft tools never post/send/lock by themselves
3. Principal approval required before payroll is treated as final
4. Model never does ledger arithmetic

## Folder map

```
app/
  main.py          API + static hosting
  agent.py         Gemini lite + tool loop (+ local fallback)
  tools.py         Deterministic Finance/HR tools
  money.py         BS dates + rupee math
  mock_vidyro.py   Sample school data (replace later)
  db.py            Supabase or local JSON
  tests_suite.py   10 Week 1 cases
static/            Assistant UI
sql/schema.sql     Supabase tables
```
