# Family Assistant, Notices and Notifications

**Module owner — Samir Pandey.** Family users check verified school records in the existing Vidyro dashboard. Staff prepare notices for human review. The notification rules deliver in-app alerts through the shared inbox.

## Run the existing application

In PowerShell, open two terminals. Use the existing environment file and authorized school accounts.

```powershell
cd D:\Vidyro_Integration\vidryo_api
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

```powershell
cd D:\Vidyro_Integration\vidryo_api\web
npm.cmd run dev
```

Open `http://localhost:5173/login`. The role buttons fill an email. Enter its existing Supabase Auth password. Family access also requires the corresponding school profile and an active student or parent link. The local frontend obtains its Supabase project and publishable key from FastAPI. The backend reads its server key separately.

## Request workflow

1. The family page loads the authenticated user's student list. A student sees their own record. A parent with several active links chooses a child. A new child or identity remounts the workspace and aborts obsolete reads.
2. The chat acknowledges submissions immediately, retains up to twelve turns in component memory and sends one previous question and topic for supported follow-ups. New conversation clears the history. Enter sends, Shift+Enter inserts a line.
3. FastAPI resolves the caller through the existing bearer-token dependency. It rechecks the requested child before reading records. Queries use the authenticated school, student, verified class, audience or inbox recipient.
4. Unicode normalization and precompiled topic patterns recognize English, Devanagari, Roman Nepali and common mixed phrases. The optional language selector controls the answer summary. Supported follow-ups carry forward topics or simple attendance periods. This is a bounded conversational grammar.
5. The official AI gateway enforces tool permissions, spending limits, masking and accounting. Known topics take its local handler. Ambiguous school-domain vocabulary can reach the configured Gemini model. Only allowlisted topic labels can select record retrieval. A provider or quota failure returns local results or supported question suggestions. The family classifier receives controlled vocabulary. The notice introduction generator receives only topic, audience and language.
6. Independent topics execute concurrently through the shared async Supabase client. Invoice payments are fetched in batches. Decimal arithmetic and recorded statuses determine balances. The gateway reuses its existing short-lived metadata caches. Private answer cards live in the active conversation only.
7. React renders text, metrics, accessible progress and record details. The measured time beside each response includes the browser request. The notice center can be opened directly without involving the AI gateway.

## Schema and permissions

| Feature | Source and interpretation |
| --- | --- |
| Family scope | `profiles`, `students`, `parent_students`, `classes`. Active student or officially linked child in the caller's school. |
| Attendance | `attendance_records`, optional `school_attendance_days` and `family_attendance_days`. The percentage uses explicitly present days over marked days. Late and excused retain their source status. Eligible and unmarked totals require complete calendar and enrollment coverage. Kathmandu dates are used. |
| Fees | `fee_invoices`, `fee_payments`. Paid and waived statuses close a balance. Recorded receipts, gross invoiced amounts and overdue balances are presented separately. The core schema has no separate cancellation or discount fields. |
| Homework | `assignments`, `subjects`, `assignment_submissions`. Class IDs include section. The family projection looks up only the selected student's submissions. An absent submission record is displayed as unavailable. |
| Exams | `exams` by school and the verified class's academic year. The source describes exam windows. It lacks a subject-level exam session, time and venue. |
| Notices | School and class targeting, audience and publication time from `notices`. The additive workflow supplies `notice_drafts`, optional expiry and the `family_published_notices` view. Notice search operates on the latest 50 applicable records. Category and priority are unavailable. |
| Inbox | `notifications` by recipient and school, in-app channel, excluding cancelled rows. Filters and unread count cover loaded pages of 100. Mark all applies to the recipient's entire visible inbox. |

### Optional workflow migration

`supabase/migrations/20261221000011_family_workflows.sql` is a proposed local migration. The school team must review its compatibility and deployment history before applying it. Calendar and enrollment inputs need an authoritative school source. A date without sufficient coverage has unknown eligibility. The legacy core notices table remains readable when the optional view is absent.

School admins can invoke the rule RPC through the authenticated generation endpoint. The SQL emits an absence alert for an explicit recent absence, a fee alert for an unpaid or partial outstanding invoice due within seven days or already overdue, and a missing-register alert for the active assigned class teacher only on an approved enrolled school day after its supplied cutoff. The unique school/deduplication key handles retries in PostgreSQL. External SMS, email and push delivery are outside this workflow. Scheduling remains an integration point for an approved school job.

Teachers can submit drafts. A school admin reviews, approves and explicitly publishes. A transaction trigger inserts the published notice. AI wording stays editable before the draft is saved. Keep the server role key in FastAPI and the AI key in the gateway configuration. The migration restricts new tables, views and RPC access to the service role and enables RLS on the new tables.

## Gemini configuration

Set `AI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/`, `AI_DEFAULT_MODEL` to a Gemini model enabled for your account, and `AI_DISABLE_THINKING=false` to omit the NVIDIA-specific request option. Supply `AI_API_KEY` only to FastAPI. Recognized topics use local school records. Live Gemini completion remains unverified; an earlier provider check returned HTTP 429.

## Verification and limitations

On 2026-12-27 the integrated branch passed all 99 backend tests, TypeScript checking and the Vite production build. All 30 synthetic questions matched their expected topic sets and language labels. The in-memory PostgreSQL check passed the migration, publication, alert targeting and retry deduplication checks. These runs used isolated fixtures.

The isolated suite covers family access, record calculations, notice publication and inbox visibility. The PGlite smoke test exercises the migration and repeated notification generation. The synthetic evaluation covers 30 authored questions in English, Nepali and Roman Nepali. Original school records retain their source language.

Shared Student and Parent password sign-in remains unresolved. Earlier read-only checks confirmed both accounts and the configured Supabase project. They did not establish why the password was rejected. The role selector fills only the email. Use an authorized account. Run the seed script only against a disposable project.

### Repeat checks

```powershell
cd D:\Vidyro_Integration\vidryo_api
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m scripts.evaluate_family
node scripts/check_family_sql.cjs "$env:TEMP/vidyro-sql-test/node_modules/@electric-sql/pglite"
cd web
npm.cmd run typecheck
npm.cmd run build
```

The SQL check expects an installed PGlite package at the supplied path and creates its own in-memory database. For signed-in timing, use an authorized test account and read the elapsed time on an answer. The official gateway may write its normal request audit record.
