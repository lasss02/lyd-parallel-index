# CLAUDE.md: lyd-parallel-index

Libyan parallel-market USD/LYD index built from three Telegram channels. Python 3.12 in `.venv`,
DuckDB SQL in `sql/`, public page in `docs/`. Short overview: `README.md`. How it works
and how to run it: `docs/OPERATIONS.md`. Results: `analysis/findings.md`.

## Startup Workflow

1. `git pull` first: the bot commits every day.
2. Read `progress.md`, `feature_list.json` and `git log --oneline -10`.
3. Run the checks (venv, `compileall`, `pytest -q`, `sql/01_yearly.sql`; stops at the first error).
   From PowerShell:
   `& 'C:\Program Files\Git\bin\bash.exe' init.sh`. A red baseline is fixed before any new work.

## Never

- Run `src/fetch.py` or `src/backfill.py` on this machine: the GitHub workflow fetches.
- Edit anything in `data/raw/`.
- Put a key, token or secret in code or in a file: it goes in GitHub Secrets (env vars locally).
- Rewrite git history or force-push without the user's explicit yes.
- Put the user's email, full name, phone or the channels' links in commits, findings or the page.
  Commits go out as `lasss02` with the noreply address set in the repo's git config.
- Work around a Telegram block of GitHub's servers, or a `gh` that is not logged in: stop and explain.

## Working Rules

- **One feature at a time**: the single feature with status `in_progress` in `feature_list.json`.
- **Stay in scope**: touch only the files that feature needs.
- **daily.csv**: any change is reported as how many days, which days, and why (diff against a copy).
- **Numbers**: every number in `analysis/findings.md` comes from a file in `sql/` and is checked
  against pandas in `tests/test_run_sql.py`.
- **Cause**: never "caused" without evidence; write "coincided with" (ترافق) and "possible" (احتمال).
- **Practice files** (`sql/practice/`): hints and commands only, never the answer.
- **Replies to the user**: Libyan Arabic, short, with tables. Code, commits and docs in English.
- **Commits**: small and clear, in English, ending with the Co-Authored-By line.

## Definition of Done

A feature is done only when all three are true:

- `pytest -q` passes: every test.
- The daily workflow on the pushed commit is green:
  `gh workflow run daily.yml`, then `gh run watch <id> --exit-status`.
- `progress.md` is updated (what changed, the key number, the evidence), and the feature's `status`
  and `evidence` are set in `feature_list.json`.

## Verification Commands

```powershell
& 'C:\Program Files\Git\bin\bash.exe' init.sh
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe src\run_sql.py sql\01_yearly.sql
```

## End of Session

1. Update `progress.md` (Current State, Next Session) and `feature_list.json`.
2. Add any new open question to the open limits in `progress.md`.
3. Commit, `git pull`, push, run the workflow; leave the repo restartable from `init.sh`.
