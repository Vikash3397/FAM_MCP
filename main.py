"""FAM MCP server.

Exposes the FAM "Load Data" action (originally an APEX anonymous PL/SQL block)
as an MCP tool.
"""

import re
from pathlib import Path

import oracledb
from fastmcp import FastMCP

import db

mcp = FastMCP(name="FAM MCP")

_DOWNLOADS_DIR = Path(__file__).resolve().parent / "downloads"
_PREVIEW_DIR = _DOWNLOADS_DIR / "preview_invoices"


def _safe_filename(name: str | None, fallback: str) -> str:
    """Reduce a DB-provided file name to a safe, path-separator-free basename."""
    candidate = (name or "").strip()
    candidate = candidate.replace("\\", "/").split("/")[-1]
    candidate = re.sub(r'[<>:"|?*\x00-\x1f]', "_", candidate).strip(". ")
    return candidate or fallback


def _unique_path(directory: Path, filename: str) -> Path:
    """Return a path in directory that does not collide with an existing file."""
    path = directory / filename
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    counter = 1
    while True:
        candidate = directory / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def _selection_status(error_code: int | None, rows_selected: int) -> str:
    if error_code != 0:
        return "error"
    if rows_selected > 0:
        return "success"
    return "empty"


def _run_select_trans(
    effective_user: str,
    agreement_name: str,
    cash_flow: str | None = None,
    statement_direction: str | None = None,
    trans_type: str | None = None,
    document_type: str | None = None,
    billing_period: str | None = None,
) -> dict:
    """Populate FM_DOCUMENT_TRANS_SELECTED_TMP for the given criteria."""
    sql = db.load_sql("select_trans.sql")

    with db.connect() as con:
        with con.cursor() as cur:
            out_error_code = cur.var(oracledb.NUMBER)
            out_error_msg = cur.var(oracledb.STRING, 500)
            out_row_count = cur.var(oracledb.NUMBER)
            cur.execute(
                sql,
                app_user=effective_user,
                agreement_name=agreement_name,
                cash_flow=cash_flow,
                statement_direction=statement_direction,
                trans_type=trans_type,
                document_type=document_type,
                billing_period=billing_period,
                out_error_code=out_error_code,
                out_error_msg=out_error_msg,
                out_row_count=out_row_count,
            )
            con.commit()
            error_code = out_error_code.getvalue()
            error_msg = out_error_msg.getvalue()
            row_count = out_row_count.getvalue()

    error_code = int(error_code) if error_code is not None else None
    rows_selected = int(row_count) if row_count is not None else 0

    return {
        "status": _selection_status(error_code, rows_selected),
        "app_user": effective_user,
        "rows_selected": rows_selected,
        "error_code": error_code,
        "error_msg": error_msg,
    }


def _selection_failed(selection: dict, action: str) -> dict | None:
    if selection["status"] == "error" or selection["rows_selected"] == 0:
        return {
            "status": selection["status"],
            "action": action,
            "app_user": selection["app_user"],
            "selection": selection,
            "error_code": selection["error_code"],
            "error_msg": selection["error_msg"],
        }
    return None


@mcp.tool
def load_data(
    agreement_name: str,
    cash_flow: str | None = None,
    statement_direction: str | None = None,
    trans_type: str | None = None,
    document_type: str | None = None,
    billing_period: str | None = None,
    app_user: str | None = None,
) -> dict:
    """Queue the FAM "Load Data" job for an application user.

    Runs select_trans first to populate FM_DOCUMENT_TRANS_SELECTED_TMP, then
    processes pending rows for the user (finalized statuses are deleted, others
    marked 'R') and schedules the background job FM_GUI_PROCESS.LOAD_DATA via
    dm_scheduler.

    Args:
        agreement_name: DM_AGREEMENT.AGREEMENT_NAME to select (required).
        cash_flow: Optional FM_DOCUMENT_TRANS.CASH_FLOW code (e.g. 'R', 'E').
        statement_direction: STATEMENT_DIRECTION code (e.g. 'S').
        trans_type: TRANS_TYPE (e.g. 'Actual'); matched case-insensitively.
        document_type: Optional DOCUMENT_TYPE (e.g. 'INV'); matched case-insensitively.
        billing_period: Billing period as 'MonYY' (e.g. 'Jun25').
        app_user: The FAM application user to run the load for. When omitted,
            falls back to FAM_DEFAULT_APP_USER, then the OS user.

    Returns:
        dict with status, the resolved app_user, selection details, and the
        created job_id when load succeeds.
    """
    effective_user = db.resolve_app_user(app_user)
    selection = _run_select_trans(
        effective_user,
        agreement_name,
        cash_flow=cash_flow,
        statement_direction=statement_direction,
        trans_type=trans_type,
        document_type=document_type,
        billing_period=billing_period,
    )
    if failed := _selection_failed(selection, "load_data"):
        return failed

    sql = db.load_sql("load_data.sql")

    with db.connect() as con:
        with con.cursor() as cur:
            out_job_id = cur.var(oracledb.NUMBER)
            cur.execute(sql, app_user=effective_user, out_job_id=out_job_id)
            con.commit()
            job_id = out_job_id.getvalue()

    return {
        "status": "success",
        "action": "load_data",
        "app_user": effective_user,
        "selection": selection,
        "job_id": int(job_id) if job_id is not None else None,
    }


@mcp.tool
def approve_document(
    agreement_name: str,
    cash_flow: str | None = None,
    statement_direction: str | None = None,
    trans_type: str | None = None,
    document_type: str | None = None,
    billing_period: str | None = None,
    app_user: str | None = None,
) -> dict:
    """Queue the FAM "Approve Document" job for an application user.

    Runs select_trans first to populate FM_DOCUMENT_TRANS_SELECTED_TMP, then
    validates each pending row for the user via
    FM_GUI_PROCESS.APPROVE_DOCUMENT_ALLOWED, marks valid rows 'R', and
    schedules the background job FM_GUI_PROCESS.APPROVE_DOCUMENT via
    dm_scheduler. If validation fails, the block reports the error instead of
    scheduling the job.

    Args:
        agreement_name: DM_AGREEMENT.AGREEMENT_NAME to select (required).
        cash_flow: Optional FM_DOCUMENT_TRANS.CASH_FLOW code (e.g. 'R', 'E').
        statement_direction: STATEMENT_DIRECTION code (e.g. 'S').
        trans_type: TRANS_TYPE (e.g. 'Actual'); matched case-insensitively.
        document_type: Optional DOCUMENT_TYPE (e.g. 'INV'); matched case-insensitively.
        billing_period: Billing period as 'MonYY' (e.g. 'Jun25').
        app_user: The FAM application user to run the approval for. When
            omitted, falls back to FAM_DEFAULT_APP_USER, then the OS user.

    Returns:
        dict with status ('success' when error_code is 0, otherwise 'error'),
        the resolved app_user, selection details, the created job_id, and
        error_code/error_msg.
    """
    effective_user = db.resolve_app_user(app_user)
    selection = _run_select_trans(
        effective_user,
        agreement_name,
        cash_flow=cash_flow,
        statement_direction=statement_direction,
        trans_type=trans_type,
        document_type=document_type,
        billing_period=billing_period,
    )
    if failed := _selection_failed(selection, "approve_document"):
        return failed

    sql = db.load_sql("approve_document.sql")

    with db.connect() as con:
        with con.cursor() as cur:
            out_job_id = cur.var(oracledb.NUMBER)
            out_error_code = cur.var(oracledb.NUMBER)
            out_error_msg = cur.var(oracledb.STRING, 500)
            cur.execute(
                sql,
                app_user=effective_user,
                out_job_id=out_job_id,
                out_error_code=out_error_code,
                out_error_msg=out_error_msg,
            )
            con.commit()
            job_id = out_job_id.getvalue()
            error_code = out_error_code.getvalue()
            error_msg = out_error_msg.getvalue()

    error_code = int(error_code) if error_code is not None else None

    return {
        "status": "success" if error_code == 0 else "error",
        "action": "approve_document",
        "app_user": effective_user,
        "selection": selection,
        "job_id": int(job_id) if job_id is not None else None,
        "error_code": error_code,
        "error_msg": error_msg,
    }


@mcp.tool
def select_trans(
    agreement_name: str,
    cash_flow: str | None = None,
    statement_direction: str | None = None,
    trans_type: str | None = None,
    document_type: str | None = None,
    billing_period: str | None = None,
    app_user: str | None = None,
) -> dict:
    """Select FAM document transactions into FM_DOCUMENT_TRANS_SELECTED_TMP.

    Replaces the user's current selection: deletes their existing temp rows,
    then inserts the FM_DOCUMENT_TRANS rows matching the given criteria (the
    agreement is matched on DM_AGREEMENT.AGREEMENT_NAME). Also invoked
    internally by load_data, approve_document, and download_invoice.

    Args:
        agreement_name: DM_AGREEMENT.AGREEMENT_NAME to select (required).
        cash_flow: Optional FM_DOCUMENT_TRANS.CASH_FLOW code (e.g. 'R', 'E').
        statement_direction: STATEMENT_DIRECTION code (e.g. 'S').
        trans_type: TRANS_TYPE (e.g. 'ACTUAL'); matched case-insensitively.
        document_type: Optional DOCUMENT_TYPE (e.g. 'INV'); matched case-insensitively.
        billing_period: Billing period as 'MonYY' (e.g. 'Jun25'), matched against
            BP_NAME.
        app_user: The FAM application user the selection belongs to. When omitted,
            falls back to FAM_DEFAULT_APP_USER, then the OS user.

    Returns:
        dict with status ('success' when rows were selected, 'empty' when the
        criteria matched nothing, 'error' on failure), the resolved app_user,
        rows_selected, and error_code/error_msg.
    """
    effective_user = db.resolve_app_user(app_user)
    return _run_select_trans(
        effective_user,
        agreement_name,
        cash_flow=cash_flow,
        statement_direction=statement_direction,
        trans_type=trans_type,
        document_type=document_type,
        billing_period=billing_period,
    )


@mcp.tool
def download_invoice(
    agreement_name: str,
    bp_name: str,
    cash_flow: str | None = None,
    statement_direction: str | None = None,
    trans_type: str | None = None,
    document_type: str | None = None,
    billing_period: str | None = None,
    app_user: str | None = None,
) -> dict:
    """Download invoice file(s) (BLOB) from FM_DOCUMENT_FILE to ./downloads.

    Runs select_trans first to populate FM_DOCUMENT_TRANS_SELECTED_TMP, then
    derives the agreement from DM_AGREEMENT.AGREEMENT_NAME and the transaction
    from FM_DOCUMENT_TRANS (the Actual / Send / Invoice transaction in the given
    billing period), reads each matching invoice BLOB in FM_DOCUMENT_FILE
    (type 'INV'), and writes the bytes to the local ./downloads folder using the
    file_name stored in the database. Returns metadata about the saved files
    rather than the binary content.

    Args:
        agreement_name: DM_AGREEMENT.AGREEMENT_NAME the invoice belongs to.
        bp_name: FM_DOCUMENT_TRANS/FM_DOCUMENT_FILE.BP_NAME (billing period) to
            match, taken as provided.
        cash_flow: Optional FM_DOCUMENT_TRANS.CASH_FLOW code (e.g. 'R', 'E').
        statement_direction: STATEMENT_DIRECTION code (e.g. 'S').
        trans_type: TRANS_TYPE (e.g. 'Actual'); matched case-insensitively.
        document_type: Optional DOCUMENT_TYPE (e.g. 'INV'); matched case-insensitively.
        billing_period: Billing period as 'MonYY' (e.g. 'Jun25') for select_trans.
        app_user: The FAM application user for select_trans. When omitted,
            falls back to FAM_DEFAULT_APP_USER, then the OS user.

    Returns:
        dict with status ('success' when >=1 file written, 'empty' when no rows
        matched, 'error' on failure), selection details, the number of files
        written (count), a list of saved files (file_name, mime_type,
        bytes_written, path), and error_code/error_msg.
    """
    effective_user = db.resolve_app_user(app_user)
    selection = _run_select_trans(
        effective_user,
        agreement_name,
        cash_flow=cash_flow,
        statement_direction=statement_direction,
        trans_type=trans_type,
        document_type=document_type,
        billing_period=billing_period,
    )
    if failed := _selection_failed(selection, "download_invoice"):
        return failed

    sql = db.load_sql("download_invoice.sql")

    files: list[dict] = []
    try:
        with db.connect() as con:
            with con.cursor() as cur:
                cur.execute(
                    sql,
                    agreement_name=agreement_name,
                    bp_name=bp_name,
                )
                rows = cur.fetchall()

                if rows:
                    _DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)

                for index, (blob, mime_type, file_name) in enumerate(rows):
                    data = blob.read() if blob is not None else b""
                    safe_name = _safe_filename(
                        file_name, f"invoice_{index}.bin"
                    )
                    path = _unique_path(_DOWNLOADS_DIR, safe_name)
                    path.write_bytes(data)
                    files.append(
                        {
                            "file_name": safe_name,
                            "mime_type": mime_type,
                            "bytes_written": len(data),
                            "path": str(path),
                        }
                    )
    except Exception as exc:  # noqa: BLE001 - surface DB/IO errors to the caller
        return {
            "status": "error",
            "action": "download_invoice",
            "app_user": effective_user,
            "selection": selection,
            "count": len(files),
            "files": files,
            "error_code": 1,
            "error_msg": str(exc),
        }

    return {
        "status": "success" if files else "empty",
        "action": "download_invoice",
        "app_user": effective_user,
        "selection": selection,
        "count": len(files),
        "files": files,
        "error_code": 0,
        "error_msg": None,
    }


@mcp.tool
def preview_invoice(
    agreement_name: str,
    cash_flow: str | None = None,
    statement_direction: str | None = None,
    trans_type: str | None = None,
    document_type: str | None = None,
    billing_period: str | None = None,
    app_user: str | None = None,
) -> dict:
    """Generate and download a preview document for a single agreement.

    Runs select_trans first to populate FM_DOCUMENT_TRANS_SELECTED_TMP, then runs
    a single PL/SQL block (preview_invoice.sql) that picks one transaction for
    the agreement (preferring open rows when multiple are selected), regenerates
    a fresh 'Preview' document via FM_DOCUMENT_PKG.PROC_GENERATE_DOCUMENT, and
    returns only the newly created FM_DOCUMENT_FILE BLOB through a REF CURSOR.
    The preview is written to the local ./downloads/preview_invoices folder
    using the file_name stored in the database. Returns metadata about the saved
    file rather than the binary content.

    Args:
        agreement_name: DM_AGREEMENT.AGREEMENT_NAME to select (required).
        cash_flow: Optional FM_DOCUMENT_TRANS.CASH_FLOW code (e.g. 'R', 'E').
        statement_direction: STATEMENT_DIRECTION code (e.g. 'S').
        trans_type: TRANS_TYPE (e.g. 'Actual'); matched case-insensitively.
        document_type: Optional DOCUMENT_TYPE (e.g. 'INV'); matched case-insensitively.
        billing_period: Billing period as 'MonYY' (e.g. 'Jun25').
        app_user: The FAM application user the selection belongs to. When omitted,
            falls back to FAM_DEFAULT_APP_USER, then the OS user.

    Returns:
        dict with status ('success' when >=1 file written, 'empty' when no rows
        matched, 'error' on failure), selection details, the number of files
        written (count), a list of saved files (file_name, mime_type,
        bytes_written, path, trans_id), and error_code/error_msg.
    """
    effective_user = db.resolve_app_user(app_user)
    selection = _run_select_trans(
        effective_user,
        agreement_name,
        cash_flow=cash_flow,
        statement_direction=statement_direction,
        trans_type=trans_type,
        document_type=document_type,
        billing_period=billing_period,
    )
    if failed := _selection_failed(selection, "preview_invoice"):
        return failed

    preview_sql = db.load_sql("preview_invoice.sql")

    files: list[dict] = []
    try:
        with db.connect() as con:
            with con.cursor() as cur:
                out_cursor = cur.var(oracledb.DB_TYPE_CURSOR)
                out_error_code = cur.var(oracledb.NUMBER)
                out_error_msg = cur.var(oracledb.STRING, 4000)
                cur.execute(
                    preview_sql,
                    app_user=effective_user,
                    agreement_name=agreement_name,
                    out_cursor=out_cursor,
                    out_error_code=out_error_code,
                    out_error_msg=out_error_msg,
                )

                error_code = out_error_code.getvalue()
                error_code = int(error_code) if error_code is not None else None
                if error_code != 0:
                    con.commit()
                    return {
                        "status": "error",
                        "action": "preview_invoice",
                        "app_user": effective_user,
                        "selection": selection,
                        "count": 0,
                        "files": files,
                        "error_code": error_code,
                        "error_msg": out_error_msg.getvalue(),
                    }

                rows = out_cursor.getvalue().fetchall()
                con.commit()

                if rows:
                    _PREVIEW_DIR.mkdir(parents=True, exist_ok=True)

                for index, (blob, mime_type, file_name, trans_id) in enumerate(rows):
                    data = blob.read() if blob is not None else b""
                    safe_name = _safe_filename(
                        file_name, f"preview_{trans_id or index}.pdf"
                    )
                    path = _unique_path(_PREVIEW_DIR, safe_name)
                    path.write_bytes(data)
                    files.append(
                        {
                            "file_name": safe_name,
                            "mime_type": mime_type,
                            "bytes_written": len(data),
                            "path": str(path),
                            "trans_id": int(trans_id) if trans_id is not None else None,
                        }
                    )
    except Exception as exc:  # noqa: BLE001 - surface DB/IO errors to the caller
        return {
            "status": "error",
            "action": "preview_invoice",
            "app_user": effective_user,
            "selection": selection,
            "count": len(files),
            "files": files,
            "error_code": 1,
            "error_msg": str(exc),
        }

    return {
        "status": "success" if files else "empty",
        "action": "preview_invoice",
        "app_user": effective_user,
        "selection": selection,
        "count": len(files),
        "files": files,
        "error_code": 0,
        "error_msg": None,
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
