# FAM Value Mappings

Label-to-code mappings used to decode human-readable inputs before calling the
`select_trans` MCP tool. The agreement is matched on `DM_AGREEMENT.AGREEMENT_NAME`;
the remaining filters map to `FM_DOCUMENT_TRANS` columns. Codes below were
confirmed from the live schema (dev). `select_trans` matches `trans_type` and
`document_type` case-insensitively, so labels like `Actual` / `INV` can be passed
as-is; `cash_flow` and `statement_direction` are single-character codes.

## agreement_name

Pass the agreement name verbatim (e.g. `RJILMP-RJILNL`). Matched against
`DM_AGREEMENT.AGREEMENT_NAME`. The tool derives `agreement_id` and `bp_name`
from the matched transactions.

## cash_flow

`FM_DOCUMENT_TRANS.CASH_FLOW` is a single character (`VARCHAR2(1)`).

| Label              | Code |
|--------------------|------|
| Revenue            | R    |
| Expense            | E    |

Note: descriptive prefixes seen in the UI (e.g. "Onnet Expense") map to the
cash-flow code by their Revenue/Expense suffix -> "Onnet Expense" = `E`. If a
label cannot be resolved to `R` or `E`, ask the user.

## statement_direction

`FM_DOCUMENT_TRANS.STATEMENT_DIRECTION` is a single character (`VARCHAR2(1)`).

| Label    | Code |
|----------|------|
| Send     | S    |
| Receive  | R    |

(`S` is confirmed present; `Receive` -> `R` is the expected counterpart - confirm
if a request uses it.)

## trans_type

`FM_DOCUMENT_TRANS.TRANS_TYPE` is `VARCHAR2(30)`, matched case-insensitively.

| Label   | Value passed |
|---------|--------------|
| Actual  | Actual       |

## document_type

`FM_DOCUMENT_TRANS.DOCUMENT_TYPE` is `VARCHAR2(3)`, matched case-insensitively.

| Label    | Value passed |
|----------|--------------|
| Invoice  | INV          |

## billing_period

Pass as `MonYY` (e.g. `Jun25`). There is no period column; `select_trans`
matches it against `FM_DOCUMENT_TRANS.DOCUMENT_DATE` via
`TO_CHAR(document_date, 'MonYY')` (case-insensitive).

## bp_name (download_invoice only)

`download_invoice` takes `bp_name` verbatim and matches it against
`FM_DOCUMENT_TRANS.BP_NAME` / `FM_DOCUMENT_FILE.BP_NAME` (e.g.
`2025/06/01 - 2025/06/30`). It is not decoded. The transaction is located using
the fixed criteria `trans_type = Actual`, `statement_direction = Send (S)`, and
`document_type = Invoice (INV)`, so only `agreement_name` and `bp_name` need to
be supplied.

## preview_invoice

`preview_invoice` reuses the standard criteria (`agreement_name` plus the
optional filters above) - there are no extra fields and no `bp_name`. It runs
`select_trans`, then regenerates a fresh `Preview` document for each selected
transaction and saves the PDF(s) to `./downloads/preview_invoices`.

## Required vs optional

- Required: `agreement_name`.
- Optional filters (narrow the selection): `cash_flow`, `statement_direction`,
  `trans_type`, `document_type`, `billing_period`. With no optional filters, all
  of the agreement's transactions are selected.
