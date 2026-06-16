# FAM MCP

A [FastMCP](https://github.com/jlowin/fastmcp) server that exposes FAM
**Manage Document** actions (**Select Trans**, **Load Data**, and
**Approve Document**) plus invoice **download** and **preview** actions as MCP
tools.

## Tools

Typical sequence: call `load_data`, `approve_document`, or `download_invoice`
with the same selection criteria. Each action runs `select_trans` internally
before its own work. Use standalone `select_trans` only when you need to
populate the selection without loading, approving, or downloading.

### `select_trans(agreement_name, cash_flow=None, statement_direction=None, trans_type=None, document_type=None, billing_period=None, app_user=None)`

Runs the FAM "Select Trans" PL/SQL block (`sql/select_trans.sql`) against Oracle to
populate `FM_DOCUMENT_TRANS_SELECTED_TMP` from business criteria (replacing the
APEX checkbox selection):

1. Starts a `DM_JOBLOG` job-log entry.
2. Deletes the user's existing rows in `FM_DOCUMENT_TRANS_SELECTED_TMP`
   (the selection is replaced on each call).
3. Inserts the matching `FM_DOCUMENT_TRANS` rows. The agreement is matched on
   `DM_AGREEMENT.AGREEMENT_NAME`; optional filters narrow by `cash_flow`
   (`R`/`E`), `statement_direction` (`S`), `trans_type` (e.g. `Actual`),
   `document_type` (e.g. `INV`), and `billing_period` (`MonYY`, e.g. `Jun25`,
   matched against `DOCUMENT_DATE`).
4. Returns `{ status, app_user, rows_selected, error_code, error_msg }` where
   `status` is `success` (rows selected), `empty` (no match), or `error`.

Run this standalone when you only need to populate the selection. It is also
called automatically by `load_data`, `approve_document`, and
`download_invoice`.

### `load_data(agreement_name, cash_flow=None, statement_direction=None, trans_type=None, document_type=None, billing_period=None, app_user=None)`

Runs `select_trans`, then the FAM "Load Data" PL/SQL block (`sql/load_data.sql`)
against Oracle:

1. Starts a `DM_JOBLOG` job-log entry.
2. Processes pending rows in `FM_DOCUMENT_TRANS_SELECTED_TMP` for the user
   (finalized statuses `A,G,C,T,N,J,S` are deleted; others are marked `R`).
3. Schedules the background job `FM_GUI_PROCESS.LOAD_DATA` via `dm_scheduler`.
4. Returns `{ status, action, app_user, selection, job_id }`. If selection
   fails, returns early with `{ status, action, selection, error_code, error_msg }`.

`app_user` replaces the APEX `V('APP_USER')` reference so the block can run
outside an APEX session. If omitted, it falls back to `FAM_DEFAULT_APP_USER`
and then the OS user.

### `approve_document(agreement_name, cash_flow=None, statement_direction=None, trans_type=None, document_type=None, billing_period=None, app_user=None)`

Runs `select_trans`, then the FAM "Approve Document" PL/SQL block
(`sql/approve_document.sql`) against Oracle:

1. Starts a `DM_JOBLOG` job-log entry.
2. Validates each pending row in `FM_DOCUMENT_TRANS_SELECTED_TMP` for the user
   via `FM_GUI_PROCESS.APPROVE_DOCUMENT_ALLOWED`; valid rows are marked `R`.
3. Schedules the background job `FM_GUI_PROCESS.APPROVE_DOCUMENT` via
   `dm_scheduler`.
4. Returns `{ status, action, app_user, selection, job_id, error_code, error_msg }`.

If a row fails validation (or selection fails), the tool reports it via
`error_code`/`error_msg` instead of scheduling the job, and `status` is
`"error"` (otherwise `"success"`). As with `load_data`, `app_user` replaces the
APEX `V('APP_USER')` reference and falls back to `FAM_DEFAULT_APP_USER` then the
OS user.

### `download_invoice(agreement_name, bp_name, cash_flow=None, statement_direction=None, trans_type=None, document_type=None, billing_period=None, app_user=None)`

Runs `select_trans`, then downloads the invoice file(s) stored as BLOBs in
`FM_DOCUMENT_FILE` (`sql/download_invoice.sql`) to the local `./downloads`
folder:

1. Derives `agreement_id` from `DM_AGREEMENT.AGREEMENT_NAME` and the
   transaction from `FM_DOCUMENT_TRANS` (the **Actual** / **Send** / **Invoice**
   transaction for `bp_name`), then selects `blob_content, mime_type, file_name`
   from `FM_DOCUMENT_FILE` for that match, restricted to `type = 'INV'`.
2. Reads each BLOB and writes the bytes to `./downloads`, using the
   database-provided `file_name` (sanitized; collisions get a ` (n)` suffix).
3. Returns `{ status, action, app_user, selection, count, files, error_code, error_msg }` where `status` is
   `success` (>=1 file written), `empty` (no match), or `error`, and each item
   in `files` is `{ file_name, mime_type, bytes_written, path }`.

Pass the same selection criteria used for load/approve plus `bp_name` for the
invoice lookup. The `./downloads` folder is git-ignored.

### `preview_invoice(agreement_name, cash_flow=None, statement_direction=None, trans_type=None, document_type=None, billing_period=None, app_user=None)`

Runs `select_trans`, then a single PL/SQL block (`sql/preview_invoice.sql`)
generates and returns preview document(s) for the selected transactions, which
are saved to the local `./downloads/preview_invoices` folder:

1. The block loops over the selected transactions in
   `FM_DOCUMENT_TRANS_SELECTED_TMP` (skipping the placeholder row), regenerating
   a fresh `Preview` document for each via
   `FM_DOCUMENT_PKG.PROC_GENERATE_DOCUMENT` (a per-transaction failure is logged
   to `DM_JOBLOG` and skipped).
2. It then returns the resulting `FM_DOCUMENT_FILE` BLOBs
   (`blob_content, mime_type, file_name, trans_id`) through a REF CURSOR.
3. Each BLOB is written to `./downloads/preview_invoices`, using the
   database-provided `file_name` (sanitized; collisions get a ` (n)` suffix).
4. Returns `{ status, action, app_user, selection, count, files, error_code, error_msg }`
   where `status` is `success` (>=1 file written), `empty` (no match), or
   `error`; each item in `files` is `{ file_name, mime_type, bytes_written, path, trans_id }`.

Pass the same selection criteria used for load/approve. Unlike
`download_invoice`, it always regenerates a fresh preview and needs no
`bp_name`. The `./downloads` folder is git-ignored.

## Setup

```powershell
# from the FAM_MCP folder, with the venv active
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` (or set the same values in `mcp.json`) and fill in
your Oracle connection details.

## Run locally

```powershell
.\.venv\Scripts\python.exe main.py
```

## Register in Cursor (`~/.cursor/mcp.json`)

```json
"fam-mcp": {
  "command": "C:\\Users\\kumvik01\\OneDrive - CSG Systems Inc\\Projects\\AICursor_Workspace\\FAM_MCP\\.venv\\Scripts\\python.exe",
  "args": [
    "C:\\Users\\kumvik01\\OneDrive - CSG Systems Inc\\Projects\\AICursor_Workspace\\FAM_MCP\\main.py"
  ],
  "env": {
    "FAM_DB_USER": "your_db_user",
    "FAM_DB_PASSWORD": "your_db_password",
    "FAM_DB_DSN": "host:port/service_name",
    "FAM_DEFAULT_APP_USER": ""
  }
}
```
