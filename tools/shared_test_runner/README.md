# Vidyro Shared Test Runner

One Python tool that every intern uses to run their module's API test cases and keep a
history of **PASS / FAIL / BLOCKED** results. Test cases are plain JSON files, so you add tests
without touching the runner's code.

* Standard library only - **no new dependencies**.
* Runs against **localhost** by default. Production is never allowed.
* Independent from the FastAPI app (`app/` does not import it).
* Results are stored **locally** for now. Shared database storage is pending team-lead approval,
  see [docs/DATABASE_INTEGRATION.md](docs/DATABASE_INTEGRATION.md).

---

## 1. Installation

Needs the same Python (3.10+) and virtual environment you already use for `vidryo_api`.
Nothing extra to install. From the repository root (PowerShell):

```powershell
cd <path-to>\vidryo_api
.\.venv\Scripts\Activate.ps1
python -m tools.shared_test_runner --version
python -m tools.shared_test_runner list-modules
```

If PowerShell blocks the activate script, run once:
`Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`.

## 2. Configuration

Everything is configured with environment variables. **Never put tokens in a JSON file, in git,
or in a screenshot.**

| Variable | Default | Meaning |
|---|---|---|
| `VIDYRO_TEST_ENV` | `local` | `local` or `staging`. Anything else (including `production`) is refused. |
| `VIDYRO_TEST_BASE_URL` | `http://localhost:8000` | Server to test. Only `scheme://host[:port]`. |
| `VIDYRO_TEST_TOKEN` | - | Login (access) token of a **test** user. Used by tests with `"auth_env": "VIDYRO_TEST_TOKEN"`. |
| `VIDYRO_TEST_RUN_BY` | your OS user | Name recorded as the person who ran the tests. |
| `VIDYRO_TEST_RESULTS_DIR` | `tools/shared_test_runner/results` | Where run history is stored. |
| `VIDYRO_TEST_BODY_SNIPPET_CHARS` | `300` | How much of each response body is stored (`0` = none, max `2000`). |
| `VIDYRO_TEST_STAGING_*`, `VIDYRO_TEST_PRODUCTION_HOSTS` | - | Staging only, see section 10. |

Your own variables for tests (extra tokens per role, API keys, ids) must also start with
`VIDYRO_TEST_`, for example `VIDYRO_TEST_TOKEN_TEACHER`. A test file cannot read any other
variable - this is what stops a test from ever touching `SUPABASE_SECRET_KEY`.

**Start the API locally, then set your token without leaving it in the shell history:**

```powershell
# terminal 1 - the API (needs your .env, see the main README)
fastapi dev app/main.py

# terminal 2 - the runner
$secure = Read-Host "Paste the test user's access token" -AsSecureString
$env:VIDYRO_TEST_TOKEN = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
    [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
python -m tools.shared_test_runner check-config
```

`check-config` shows which variables are set, never their values.

> **Getting a token:** log in to the local site with a *test* account, open the browser console on a page
> that loads `js/api.js` and run `await getAccessToken()`. Treat the token like a password; it expires,
> so repeat when tests start returning 401. Use accounts from a test school only.

Without a token the tests that need one are reported **BLOCKED** (not failed).

## 3. How to select a module

Five suites, one file each in `test_suites/`:

| Module id | Name | File |
|---|---|---|
| `ai_layer` | AI Layer | `test_suites/ai_layer.json` |
| `assistant` | Assistant | `test_suites/assistant.json` |
| `operations` | Operations | `test_suites/operations.json` |
| `finance_hr` | Finance & HR | `test_suites/finance_hr.json` |
| `monitoring` | Monitoring | `test_suites/monitoring.json` |

```powershell
python -m tools.shared_test_runner list-modules
python -m tools.shared_test_runner list-tests --module operations
python -m tools.shared_test_runner run --module "Finance & HR"     # names are forgiving
python -m tools.shared_test_runner run                              # no --module: shows a numbered menu
```

## 4. How to add test cases

1. Open **your** module's file, e.g. `test_suites/operations.json`. (Only edit your own.)
2. Copy a case from [`test_suites/templates/test_suite_template.json`](test_suites/templates/test_suite_template.json).
3. Replace the **sample** endpoint with your real module endpoint (look in your `router.py`) and write the
   expected status/values from your module's actual behaviour. Do not guess expected results.
4. Delete the `SAMPLE` case (or its `blocked_reason` line).
5. Check it without sending anything:

```powershell
python -m tools.shared_test_runner validate --module operations
```

The shipped `ai_layer`, `assistant`, `operations` and `finance_hr` suites contain only a clearly labelled
`SAMPLE` case (reported **BLOCKED**). `monitoring.json` has real cases based on `/api/health`, `/api/config`,
`/api/me` and the module placeholder routes already present in the repo.

### Test case fields

| Field | Required | Notes |
|---|---|---|
| `id` | yes | Unique in the file. Letters, digits, `. _ -`. e.g. `OPS-003` |
| `module` | yes | Must match the suite's module. |
| `owner` | yes | Intern name. Recorded in every result. |
| `name` | yes | Short title. |
| `description` | no | Free text. |
| `method` | yes | `GET`, `POST`, `PUT` or `DELETE`. |
| `endpoint` | yes | Path only, starting with `/`, e.g. `/api/operations/routes`. No full URLs, no `?` (use `query`). |
| `headers` | no | `{"Name": "value"}`. `Authorization`/`Cookie`/`X-Api-Key` **must** use a `${VIDYRO_TEST_...}` placeholder. |
| `query` | no | `{"limit": 5, "active": true}` becomes `?limit=5&active=true`. |
| `body` | no | JSON for `POST`/`PUT`/`DELETE`. Strings may contain `${VIDYRO_TEST_...}`. |
| `auth_env` | no | Name of the variable holding a token; sent as `Authorization: Bearer ...`. |
| `requires_env` | no | Extra variables that must exist, otherwise **BLOCKED**. |
| `expected_status` | yes | One code `200` or a list `[200, 201]`. |
| `assertions` | no | Response checks, see below. All are evaluated and all failures reported. |
| `timeout` | no | Seconds, default `10`, maximum `60`. |
| `tags` | no | e.g. `["smoke", "auth"]`; used with `--tag`. |
| `blocked_reason` | no | If present the test is not run and is reported **BLOCKED** with this reason. |
| `role`, `language` | no | Informational (mirrors the `test_cases` table). |

Unknown fields are rejected, so a typo cannot silently disable a check - and a test file can never
contain code. Hardcoded tokens (anything shaped like a JWT, `Bearer xxxxxxxx...` or a Supabase key) are rejected too.

### Assertions

`path` uses `a.b[0].c` (a leading `$` is optional).

| `type` | Extra keys | Passes when |
|---|---|---|
| `body_contains` / `body_not_contains` | `value` | the raw body does / does not contain the text |
| `body_regex` | `pattern` | the body matches the regular expression |
| `json_equals` / `json_not_equals` | `path`, `value` | value equals / differs (`true` is not `1`) |
| `json_exists` / `json_absent` | `path` | the field is present / missing |
| `json_type` | `path`, `value` | `string`, `number`, `integer`, `boolean`, `array`, `object`, `null` |
| `json_contains` | `path`, `value` | string contains text, list contains item, object has key |
| `json_regex` | `path`, `pattern` | the string field matches |
| `json_gt` / `json_lt` | `path`, `value` | number is greater / less than |
| `json_length` | `path`, `value` | list/object/string has exactly this length |
| `header_equals` / `header_exists` | `name` (+`value`) | response header check (name not case-sensitive) |
| `response_time_lt` | `value` | the response took fewer than this many ms |

## 5. How to execute tests

```powershell
python -m tools.shared_test_runner run --module operations
python -m tools.shared_test_runner run -m operations --test-id OPS-001 --test-id OPS-003
python -m tools.shared_test_runner run -m monitoring --tag smoke
python -m tools.shared_test_runner run -m operations --owner "Anuj" --run-by "Anuj"
python -m tools.shared_test_runner run -m operations --no-save            # try without recording
python -m tools.shared_test_runner run --suite-file C:\drafts\my_tests.json   # a draft file elsewhere
```

Tests run one after another. A failing or blocked test never stops the others.

### Result statuses

| Status | Meaning |
|---|---|
| **PASS** | The request ran and the status code and every assertion matched. |
| **FAIL** | The request ran but something did not match, **or it timed out**. The reason lists every mismatch. |
| **BLOCKED** | The test could not run: `blocked_reason` set, a required environment variable (e.g. the token) is missing, the request definition is unsafe, or **the server could not be reached** (connection refused, DNS failure). |

Exit codes (useful in scripts): `0` all passed, `1` at least one FAIL, `2` no FAIL but some BLOCKED, `3` the runner
could not start (bad suite, unsafe URL, bad arguments).

## 6. How to review results

Every run prints a table and a summary: total / passed / failed / blocked tests, pass percentage (of all tests and
of executed tests), total execution time, and each test's response time. Example from a real run against the repo
app on localhost:

```
ID       Name                              Status   HTTP  Time ms  Detail
-------  --------------------------------  -------  ----  -------  ------
MON-001  Health endpoint returns ok        PASS     200   15.4
MON-002  Protected route rejects missi...  PASS     401   7.4
MON-005  Authenticated user can read o...  BLOCKED  -     -        Missing environment variable(s): VIDYRO_TEST_TOKEN

Summary
  Total tests         : 7
  Passed              : 5
  Failed              : 0
  Blocked             : 2
  Pass percentage     : 71.4% of all tests (100.0% of executed tests)
  Total execution time: 119.5 ms
  Response time       : avg 23.7 ms, max 73.4 ms
```

Previous runs (each has a unique **Run ID**, e.g. `RUN-20261215-030351-cffa9632`):

```powershell
python -m tools.shared_test_runner history
python -m tools.shared_test_runner history --module operations --limit 10
python -m tools.shared_test_runner show RUN-20261215-030351-cffa9632             # summary + table
python -m tools.shared_test_runner show RUN-20261215-0303 --status FAIL --details   # unique prefix is enough
```

`--details` prints, per test: expected result, actual result, failure/blocked reason, start time and durations.
Each run is one JSON file in `tools/shared_test_runner/results/runs/` (ignored by git).

## 7. How to export reports

```powershell
python -m tools.shared_test_runner export RUN-20261215-030351-cffa9632 --format json --output .\reports\run.json
python -m tools.shared_test_runner export RUN-20261215-030351-cffa9632 --format csv  --output .\reports\run.csv
# or while running:
python -m tools.shared_test_runner run -m monitoring --export-json .\reports\run.json --export-csv .\reports\run.csv
```

Both formats contain: Run ID, module, test case id and name, owner, run-by, environment, start and completion
timestamps (UTC), duration (ms), response time (ms), HTTP status, status, expected result, actual result and error
details. The CSV opens correctly in Excel (UTF-8 with BOM) and cells that start with `= + - @` are prefixed with `'`
so response text can never run as a spreadsheet formula. Reports never contain tokens: known token values and anything
shaped like a JWT/bearer token/Supabase key are masked as `***REDACTED***`.

> **Student data:** the "actual result" includes the first 300 characters of the response body. If a response can
> contain student names or ids, run against test data only, or set `VIDYRO_TEST_BODY_SNIPPET_CHARS=0`.

## 8. How other interns can contribute

* Work on your own branch (`<name>/<feature>`) and open a PR, as in the main README.
* Edit **only your module's** suite file (`test_suites/<your_module>.json`).
* Run `validate` before pushing, and `run` against your local server so the file is known to work.
* Do not commit results, tokens or `.env` files (`results/` is git-ignored).
* Changes to the runner code itself (`tools/shared_test_runner/*.py`) go through Raj Krishna, and must keep
  `python -m pytest` green.

## 9. Safety rules built into the runner

* Default target is `localhost`. A non-local URL is refused unless staging is configured as in section 10.
* Test files can only supply a **path**; the host always comes from `VIDYRO_TEST_BASE_URL`. Redirects are never followed.
* Test files are data only: unknown fields, code and unknown assertion types are rejected.
* Test files can only read variables named `VIDYRO_TEST_*`; credentials cannot be hardcoded.
* Requests run one at a time. There are no repeat/concurrency options: **this is not a load-testing tool.**
* Tokens are never printed, stored or exported.

## 10. How to configure staging safely

Staging is off unless **all** of the following are true. Do this only with written approval from the team lead.

1. `VIDYRO_TEST_ENV=staging`
2. `VIDYRO_TEST_BASE_URL` is an `https://` host name (not an IP, not `localhost`, not the Supabase host).
3. `VIDYRO_TEST_STAGING_HOST` equals that host name exactly (a deliberate second confirmation).
4. `VIDYRO_TEST_STAGING_APPROVAL` holds the reference of the written approval (message link, ticket id). It is stored in the run record.
5. The host name contains a non-production label: `staging`, `stage`, `test`, `testing`, `qa`, `uat`, `dev`, `sandbox` or `preview`.
6. The host is not listed in `VIDYRO_TEST_PRODUCTION_HOSTS` (comma separated; the team lead should set this to the real production domain(s)).

```powershell
$env:VIDYRO_TEST_ENV              = "staging"
$env:VIDYRO_TEST_BASE_URL         = "https://<staging-host>"
$env:VIDYRO_TEST_STAGING_HOST     = "<staging-host>"
$env:VIDYRO_TEST_STAGING_APPROVAL = "<approval reference>"
$env:VIDYRO_TEST_PRODUCTION_HOSTS = "<production-domain>"
python -m tools.shared_test_runner check-config     # confirms the settings are accepted
```

If `APP_ENV=production` is set in your shell the runner refuses to start at all. To go back to local:
`Remove-Item Env:VIDYRO_TEST_ENV, Env:VIDYRO_TEST_BASE_URL, Env:VIDYRO_TEST_STAGING_HOST, Env:VIDYRO_TEST_STAGING_APPROVAL`.

## 11. Known limitations

* **No shared database yet.** History lives in each person's own `results/` folder and is not visible to others.
  Proposal and pending decisions: [docs/DATABASE_INTEGRATION.md](docs/DATABASE_INTEGRATION.md).
* **The staging approval is only a text reference.** The tool cannot verify that approval exists, and the
  "non-production host" check is a name heuristic. The team lead should set `VIDYRO_TEST_PRODUCTION_HOSTS`.
* A **connection failure is reported BLOCKED** (the dependency is unavailable), a **timeout is reported FAIL**.
  If the team prefers connection errors to be FAIL, it is a one-line change in `executor.py`.
* Tokens must be obtained and refreshed by hand; there is no automatic login. Tests for several roles need one
  variable per role.
* One request per test: no chaining (using an id returned by one test in the next), no file uploads, JSON bodies only.
* `PATCH`, `HEAD` and `OPTIONS` are not supported.
* Timeouts are enforced per request (total deadline, 60 s maximum). Regular-expression assertions are limited to
  200 characters but a pathological pattern could still be slow. Responses are cut at 1 MB.
* Only the first part of a response body is stored (default 300 characters).
* Written and tested on Linux with Python 3.13. The Windows commands above are standard PowerShell but were
  **not executed on Windows** by the author of this tool; please report any problem.

## 12. Developing the runner

```powershell
python -m pytest tools -q        # runner tests only
python -m pytest -q              # whole repository
```

Layout:

| File | Purpose |
|---|---|
| `cli.py` | commands: `run`, `list-modules`, `list-tests`, `validate`, `history`, `show`, `export`, `check-config` |
| `config.py`, `safety.py` | environment settings, URL / endpoint / header / variable rules |
| `suite_loader.py`, `assertions.py` | strict JSON validation, response assertions |
| `executor.py`, `transport.py` | runs cases (PASS/FAIL/BLOCKED), urllib HTTP with timeouts, no redirects |
| `storage.py`, `reports.py`, `redaction.py` | run history, console/JSON/CSV output, secret masking |
| `tests/` | pytest suite for the runner (mocked HTTP; loopback-only sockets) |
