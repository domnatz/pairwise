# Pairwise

Pairwise reconciles bank transactions against internal invoices or payments. Upload two CSV or XLSX files, review the proposed matches, and export the results with their decision history. Each run uses one currency, PHP or USD.

[Run locally](#run-locally) · [Try the sample files](#try-the-sample-files) · [Walkthrough](#walk-through-a-reconciliation) · [How it works](#how-it-works) · [Checks](#checks)

[![Pairwise overview with bank and internal inflows, match coverage, and exception counts](assets/screenshots/overview.png)](assets/screenshots/overview.png)

## run locally

Start Docker with the Compose plugin available, then clone and run Pairwise.

```sh
git clone https://github.com/domnatz/pairwise.git
cd pairwise
docker compose --env-file .env.example up --build -d --wait
```

Open the [local dashboard](http://localhost:3000). Each browser session gets its own copy of the synthetic Northstar Finance workspace with **November reconciliation** ready for review. The setup command applies migrations and starts the matching worker.

## try the sample files

Download both synthetic CSVs. Save each link as a `.csv` file if your browser opens it as text.

| download | upload to |
| --- | --- |
| [bank.csv](https://raw.githubusercontent.com/domnatz/pairwise/main/samples/bank.csv) | **Bank transactions** |
| [internal.csv](https://raw.githubusercontent.com/domnatz/pairwise/main/samples/internal.csv) | **Internal records** |

1. Choose **New reconciliation**, enter a run name, and select **PHP**. Upload the files to their corresponding sources.
2. Choose **Continue to mapping**. Keep the detected headers and the default signed amount settings. Select **Validate and preview** and confirm each source. Each preview should show five valid rows.
3. Acknowledge the import previews, choose **Run reconciliation**, then open the workspace.

| expected result | records to inspect |
| --- | --- |
| Two exact matches | `DEP-1001` and `FEE-1002` match across both files. `FEE-1002` is an outflow. |
| One suggested match | `ACH-2001` and `INV-2001` share the same amount and description, with a one-day posting delay. |
| One amount mismatch | Both sources have `DEP-3001`, with amounts of 210.00 and 250.00. |
| Missing counterparts | `DEP-4001` appears only in the bank file. `INV-4002` appears only in the internal file. |

Approve the `ACH-2001` suggestion and open **Reports** to download the results and review your decision in **Audit history**.

## walk through a reconciliation

1. **Read the overview.** Open **November reconciliation**. The overview shows 28 exact matches across 36 eligible bank records. Excluded rows stay visible and are outside the coverage denominator. Bank and internal totals are shown separately by cash-flow direction.
2. **Compare a delayed posting.** Open the workspace, select **Needs review**, then open **ACH-41**. Select **INV-41** to compare both sources and see why the amount, posting dates, and descriptions produced a suggestion. Approve it with a note, or leave it open to keep the demo in its original state.
3. **Investigate an exception.** Select **ACH-42** to see two plausible candidates. Select **M-91** to inspect a reference with unequal amounts. For source provenance, expand **Raw source row**.
4. **Export and inspect the history.** Open **Reports** to compare record counts for both sources, then choose **Audit history**. Filter by action or actor and expand a change. **Export XLSX** includes a results sheet and an audit sheet. The CSV downloads are available separately. Unresolved records remain visible in the report.

| reconciliation workspace | audit history |
| --- | --- |
| [![Comparison of a bank transaction with a ranked candidate in the reconciliation workspace](assets/screenshots/review.png)](assets/screenshots/review.png) | [![Audit history showing event time, actor, action, record, and reason](assets/screenshots/audit.png)](assets/screenshots/audit.png) |

## how it works

Next.js serves the workspace. FastAPI handles import, review, and reporting. PostgreSQL stores transaction amounts as exact decimals alongside source rows and decision history. Redis delivers jobs to Celery, which runs the matching engine against the confirmed records.

| area | implementation |
| --- | --- |
| Import | [File bounds and mapping](apps/api/src/pairwise/features/imports.py) preserve the source row and require explicit exclusion of invalid rows. [Normalization](apps/api/src/pairwise/reconciliation/normalization.py) reads money into `Decimal`. |
| Matching | The [engine](apps/api/src/pairwise/reconciliation/engine.py) reserves unique exact pairs first, then ranks compatible candidates by amount, date, and text similarity. Fuzzy suggestions require a reviewer. |
| Review | [Workspace membership](apps/api/src/pairwise/features/common.py) scopes every run route. The [decision transaction](apps/api/src/pairwise/features/review.py) rechecks eligibility and writes the audit event with the decision. [Database constraints](apps/api/migrations/versions/0001_initial_schema.py) enforce one active match per record. |
| Worker | [Run recovery](apps/api/src/pairwise/jobs/tasks.py) republishes queued runs and recovers interrupted attempts using the state in PostgreSQL. |
| Reports | [Exports](apps/api/src/pairwise/features/reports.py) include source provenance and neutralize formula-like text. Monetary values are represented as decimal text in workbooks to preserve precision. |

## checks

With the stack running, use the following local checks. Browser tests expect demo mode, which is enabled by `.env.example`.

```sh
docker compose exec -T api ruff check src tests migrations
docker compose exec -T api ruff format --check src tests migrations
docker compose exec -T api mypy src
docker compose exec -T api alembic check
docker compose exec -T api pytest -q

pnpm --dir apps/web install --frozen-lockfile
pnpm --dir apps/web lint
pnpm --dir apps/web format
pnpm --dir apps/web types
pnpm --dir apps/web test:unit
pnpm --dir apps/web exec playwright install chromium
pnpm --dir apps/web test:e2e --workers=1
```

The [CI workflow](.github/workflows/ci.yml) builds the stack and runs checks from a clean database.
