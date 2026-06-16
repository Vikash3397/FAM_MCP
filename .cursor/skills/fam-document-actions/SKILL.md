---
name: fam-document-actions
description: Decode, confirm, and execute FAM "Manage Document" actions. Use when the user asks to select transactions, load data, approve documents, preview a document, or download an invoice in FAM, or mentions an agreement, billing period, cash flow, statement direction, or transaction type for FAM. Maps human-readable values to codes, confirms them, then calls the select_trans, load_data, approve_document, preview_invoice, or download_invoice MCP tools.
---

# FAM Document Actions

Enforce a decode -> confirm -> populate -> call workflow for FAM "Manage Document"
requests. Never call an MCP tool before the user confirms (Step E).

## When to use

Any request to select transactions, load data, approve documents, preview a
document, or download an invoice in FAM, or that names an agreement, billing
period, cash flow, statement direction, or transaction type for a FAM document
action.

## Workflow

**Step A - Parse the request** for:
- `action`: `select` | `load` | `approve` | `preview` | `download`
- `agreement_name` (e.g. `RJILMP-RJILNL`)
- `cash_flow` (e.g. `Expense`)
- `statement_direction` (e.g. `Send`)
- `trans_type` (e.g. `Actual`)
- `billing_period` (e.g. `Jun25`)
- `bp_name` (for `download`: the billing-period name passed verbatim)
- `app_user` (optional)

**Step B - Decode** each provided value to its code using [mappings.md](mappings.md)
(e.g. cash flow label -> code, `Send` -> `S`, `Jun25` -> period format). The
`agreement_name` is resolved by the `select_trans` tool, which derives
`agreement_id` from `dm_agreement`.

**Step C - Show a confirmation block** listing each field as provided value ->
decoded code. Mark any value that cannot be decoded as `UNKNOWN`. Use this
format:

```
Please confirm the FAM selection:
- Agreement:            RJILMP-RJILNL  -> resolved by select_trans
- Cash flow:            Onnet Expense  -> <code>
- Statement direction:  Send           -> S
- Transaction type:     Actual         -> <code>
- Billing period:       Jun25          -> <decoded>
- Action:               load
```

For `action = download`, confirm the download instead:

```
Please confirm the FAM invoice download:
- Agreement:     RJILMP-RJILNL                -> resolved by download_invoice
- Billing period (bp_name): 2025/06/01 - 2025/06/30  (used verbatim)
- Locate invoice via: trans_type Actual, statement_direction Send (S),
                      document_type Invoice (INV)
- Action:        download
```

**Step D - Ask for missing/undecodable values** via the AskQuestion tool.
Required: `agreement_name`, plus any field marked required in
[mappings.md](mappings.md). For `download`, require `agreement_name` and
`bp_name`. Do not guess values that cannot be decoded.

**Step E - On explicit user confirmation only:** call the requested action tool
with the decoded criteria. Each of `load_data`, `approve_document`,
`preview_invoice`, and `download_invoice` runs `select_trans` internally before
its own work, so do not call `select_trans` separately unless the user asked for
selection only.
- For `select`: call `select_trans` and report `rows_selected`. If zero rows
  are selected, stop and tell the user.
- For `load` / `approve` / `preview` / `download`: pass `agreement_name` and the
  decoded optional filters to the action tool. If selection fails or selects
  zero rows, the tool stops before load/approve/preview/download and reports the
  selection result.

**Step F - Run the requested action**: call `load_data`, `approve_document`,
`preview_invoice`, or `download_invoice` with the full criteria
(`agreement_name`, decoded `cash_flow`, `statement_direction`, `trans_type`,
`billing_period`, and for download also `bp_name`). Each tool re-selects
transactions first, then runs its action. For `preview` and `download`, report
the saved file paths from `files`. For `action = select`, stop after Step E.

## Guardrail

- Never call `load_data`, `approve_document`, `preview_invoice`, or
  `download_invoice` before the user confirms in Step E.
- `select_trans` (standalone or inside an action tool) replaces the user's
  current selection: it deletes existing `FM_DOCUMENT_TRANS_SELECTED_TMP` rows
  for the user before inserting. Make this clear in the confirmation when a
  selection already exists.
- `load_data`, `approve_document`, `preview_invoice`, and `download_invoice`
  each run `select_trans` first using the same criteria you pass to the tool.
- `preview_invoice` reuses the standard selection criteria (no `bp_name`), and
  always regenerates a fresh `Preview` document for each selected transaction,
  saving the PDF(s) to the local `./downloads/preview_invoices` folder and
  returning the saved file paths.
- `download_invoice` still takes `bp_name` verbatim for locating the invoice
  BLOB; pass the decoded selection filters as well so select runs before
  download. It saves the invoice BLOB(s) to the local `./downloads` folder and
  returns the saved file paths.
