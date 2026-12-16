# Database integration - status and proposal

**Status: NOT implemented. The runner stores results locally (JSON files). Nothing in this
folder reads or writes Supabase, and no existing migration or `app/` file was changed.**

This page explains why, and what the team lead needs to approve to finish it.

## What the existing schema allows (read from `supabase/migrations`)

| Finding | Source | Consequence |
|---|---|---|
| Every table has RLS enabled with **no policies**, and `anon`/`authenticated` have no grants. | `..000007_security_rls.sql` | Only the FastAPI server (secret key) can reach the database. A CLI using a normal user token cannot write to any table directly. |
| The secret key bypasses RLS and must stay server-side. | `app/core/supabase.py`, README | The CLI must **not** hold it (task rule), so the CLI cannot talk to Supabase itself. |
| `test_runs.passed` is `boolean not null`. | `..000006_testing_monitoring.sql` | A BLOCKED result cannot be stored without being forced into PASS or FAIL. |
| `test_runs` has no `run_id` column, only `run_label`. | same | A unique run id has no home; `run_label` is a free-text label shared by many rows. |
| `test_cases` / `test_runs` have **no `school_id`**. | same | School-level isolation cannot be enforced on these tables. |
| `test_cases.input` / `expected` are free text and `unique (module, name, language)`. | same | They describe AI question/answer tests, not HTTP request definitions. |
| `test_results_summary` counts `passed` vs `not passed`. | same | Any BLOCKED row mapped to `passed = false` would be counted as FAILED. |

## Proposal (needs team-lead approval)

1. **New migration** owned by the monitoring module - draft in
   [`proposed_0008_test_runner_results.sql`](proposed_0008_test_runner_results.sql):
   * `test_runner_runs` - one row per run: unique `run_id`, `school_id`, module, environment
     (`local`/`staging` only), totals, staging approval reference.
   * `test_runner_results` - one row per test with `status in ('PASS','FAIL','BLOCKED')`,
     expected/actual result, error details, timings. A composite foreign key
     `(run_uuid, school_id)` guarantees a result can never belong to a different school than its run.
   * RLS enabled, no policies, no grants for `anon`/`authenticated` (same model as 0007).
   * `test_runner_run_summary` view with totals computed in SQL.
   * `test_cases`, `test_runs`, `test_results_summary` are **not touched**, so existing data and
     other interns' work are unaffected.
2. **FastAPI endpoints in `app/modules/monitoring/`** (the monitoring module is Raj Krishna's, but
   `app/main.py` and `app/core/` are not changed):
   * `POST /api/monitoring/test-runs` - accepts the run JSON that the runner already exports.
     `school_id` and `uploaded_by` come from `CurrentUser`, never from the body. Validates the
     payload with Pydantic, rejects `environment = production`, recomputes totals from the results.
   * `GET /api/monitoring/test-runs` and `GET /api/monitoring/test-runs/{run_id}` - always filtered
     by `user.school_id`.
   * Suggested role gate: `require_roles("school_admin")` (super_admin has `school_id = NULL`, so it
     cannot own rows; that case must be decided).
3. **Runner side (small, after 1 and 2 exist):** an `upload` command that POSTs a saved run to
   `/api/monitoring/test-runs` with the same `VIDYRO_TEST_TOKEN` bearer token the tests already use.
   No new secret and no service-role key is needed. The local JSON file stays the source of truth
   if the upload fails.

## Decisions needed from the team lead

* Approve the two new tables (or choose another design, e.g. adding a status column to `test_runs`).
* Confirm which role may upload/view runs, and what a `super_admin` should see.
* Confirm that the test accounts used by interns belong to a **test school**, not a real one.
* Confirm whether response-body snippets may be stored in the shared database (they can contain
  student data; the runner already lets you turn them off with `VIDYRO_TEST_BODY_SNIPPET_CHARS=0`).

## Verification status of the draft SQL

* Parsed successfully with the PostgreSQL grammar (`pglast`), so the syntax is valid.
* **Not executed** against a database: there was no Postgres/Supabase instance available. It must be
  applied to a disposable Supabase branch/local instance and checked before it goes anywhere near the
  shared project.
