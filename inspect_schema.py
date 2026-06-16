"""Read-only schema discovery for the select_trans tool.

Inspects FM_DOCUMENT_TRANS and DM_AGREEMENT so we can map the criteria-driven
INSERT ... SELECT (agreement name -> agreement_id/bp_name, plus cash_flow /
statement_direction / trans_type / billing period codes).

Run from the FAM_MCP folder with the venv active and .env populated:
    .\.venv\Scripts\python.exe inspect_schema.py
"""

from __future__ import annotations

import os

import oracledb

import db

try:
    from dotenv import load_dotenv

    load_dotenv()
except Exception:
    pass

TEMP_TABLE = "FM_DOCUMENT_TRANS_SELECTED_TMP"
SOURCE_TABLE = "FM_DOCUMENT_TRANS"
AGREEMENT_TABLE = "DM_AGREEMENT"


def print_columns(cur, table: str) -> list[str]:
    print(f"\n=== Columns: {table} ===")
    cur.execute(
        """
        SELECT column_name, data_type, data_length, nullable
          FROM all_tab_columns
         WHERE table_name = :t
         ORDER BY column_id
        """,
        t=table,
    )
    rows = cur.fetchall()
    if not rows:
        print(f"  (no columns found - check name/owner for {table})")
        return []
    names = []
    for name, dtype, dlen, nullable in rows:
        names.append(name)
        print(f"  {name:<28} {dtype}({dlen}) null={nullable}")
    return names


def print_distinct(cur, table: str, column: str, limit: int = 30) -> None:
    print(f"\n--- Distinct {table}.{column} (top {limit} by count) ---")
    try:
        cur.execute(
            f"""
            SELECT {column} AS val, COUNT(*) AS cnt
              FROM {table}
             GROUP BY {column}
             ORDER BY cnt DESC
             FETCH FIRST {limit} ROWS ONLY
            """
        )
        for val, cnt in cur.fetchall():
            print(f"  {str(val):<30} {cnt}")
    except oracledb.DatabaseError as exc:
        print(f"  (skipped {column}: {exc})")


def main() -> None:
    print(f"Connecting as {os.environ.get('FAM_DB_USER')} ...")
    with db.connect() as con:
        with con.cursor() as cur:
            src_cols = print_columns(cur, SOURCE_TABLE)
            agr_cols = print_columns(cur, AGREEMENT_TABLE)
            print_columns(cur, TEMP_TABLE)

            for col in ("CASH_FLOW", "STATEMENT_DIRECTION", "TRANS_TYPE",
                        "DOCUMENT_TYPE", "DOCUMENT_STATUS", "ERP_STATUS"):
                if col in src_cols:
                    print_distinct(cur, SOURCE_TABLE, col)

            print("\n=== Candidate agreement-name columns in DM_AGREEMENT ===")
            for c in agr_cols:
                if any(k in c for k in ("NAME", "AGREEMENT", "CODE", "BP")):
                    print(f"  {c}")

            print("\n=== Candidate period/date columns in FM_DOCUMENT_TRANS ===")
            for c in src_cols:
                if any(k in c for k in ("PERIOD", "BILL", "DATE", "MONTH", "CYCLE")):
                    print(f"  {c}")


if __name__ == "__main__":
    main()
