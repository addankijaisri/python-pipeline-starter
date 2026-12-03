"""
Tarang Broadband rejects pipeline.
Reason codes below are PROPOSED because docs/design.md was not supplied.
Raw CSV files are read without editing. Customer names and phone numbers are
intentionally excluded from DuckDB tables per BRD privacy requirements.
"""
from pathlib import Path

raw_dir = Path("data/raw")
files = sorted(raw_dir.glob("TB_tickets_*.csv"))
import argparse
import json
import pandas as pd

DATE_FORMATS = [
    "%d-%m-%Y %H:%M",
    "%d/%m/%y %I:%M %p",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
]

# Proposed codes; confirm/replace with the approved docs/design.md list.
REASON_CODES = {
    "CREATED_MISSING": "CREATED is empty.",
    "CREATED_INVALID": "CREATED is not in a supported date format.",
    "CLOSED_INVALID": "CLOSED is populated but is not in a supported date format.",
    "CLOSED_BEFORE_CREATED": "CLOSED is earlier than CREATED.",
    "TEST_ROW": "ISSUE is TEST; the BRD says TEST rows are not tickets.",
}

PII_COLUMNS = {"CUST_NAME", "PHONE"}

def parse_date(value):
    if pd.isna(value) or str(value).strip() == "":
        return None
    for fmt in DATE_FORMATS:
        try:
            return pd.to_datetime(str(value).strip(), format=fmt, errors="raise")
        except (ValueError, TypeError):
            pass
    return None

def validate(row):
    created_text = row.get("CREATED")
    closed_text = row.get("CLOSED")
    created = parse_date(created_text)
    closed_present = not pd.isna(closed_text) and str(closed_text).strip() != ""
    closed = parse_date(closed_text) if closed_present else None

    if pd.isna(created_text) or str(created_text).strip() == "":
        return "CREATED_MISSING", REASON_CODES["CREATED_MISSING"], created, closed
    if created is None:
        return "CREATED_INVALID", REASON_CODES["CREATED_INVALID"], created, closed
    if closed_present and closed is None:
        return "CLOSED_INVALID", REASON_CODES["CLOSED_INVALID"], created, closed
    if closed is not None and closed < created:
        return "CLOSED_BEFORE_CREATED", REASON_CODES["CLOSED_BEFORE_CREATED"], created, closed
    if str(row.get("ISSUE", "")).strip().upper() == "TEST":
        return "TEST_ROW", REASON_CODES["TEST_ROW"], created, closed
    return None, None, created, closed

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="Folder containing monthly ticket CSV files")
    ap.add_argument("--db", default="tarang.duckdb")
    args = ap.parse_args()

    input_dir = Path(args.input)
    files = sorted(input_dir.glob("TB_tickets_*.csv"))
    files = [p for p in files if p.name != "TB_tickets_targets.csv"]
    if not files:
        raise SystemExit("No monthly TB_tickets_*.csv files found")

    import duckdb
    con = duckdb.connect(args.db)
    con.execute("""
        CREATE TABLE IF NOT EXISTS loaded_tickets (
            source_file VARCHAR, source_row_number BIGINT,
            ticket_id VARCHAR, created TIMESTAMP, closed TIMESTAMP,
            issue VARCHAR, area VARCHAR, state VARCHAR, via VARCHAR,
            cust_id VARCHAR, plan VARCHAR
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS rejects (
            source_file VARCHAR NOT NULL,
            source_row_number BIGINT NOT NULL,
            ticket_id VARCHAR,
            reason_code VARCHAR NOT NULL,
            reason_detail VARCHAR NOT NULL,
            raw_row_json VARCHAR NOT NULL
        )
    """)
    # Rebuild these output tables on each run to avoid accidental duplicates.
    con.execute("DELETE FROM loaded_tickets")
    con.execute("DELETE FROM rejects")

    for path in files:
        df = pd.read_csv(path, dtype=str, keep_default_na=False)
        for row_number, (_, row) in enumerate(df.iterrows(), start=2):
            code, detail, created, closed = validate(row)
            safe_row = {k: (None if str(v).strip() == "" else str(v))
                        for k, v in row.to_dict().items() if k not in PII_COLUMNS}
            if code:
                con.execute(
                    "INSERT INTO rejects VALUES (?, ?, ?, ?, ?, ?)",
                    [path.name, row_number, row.get("TICKET_ID"), code, detail,
                     json.dumps(safe_row, ensure_ascii=False)]
                )
            else:
                con.execute(
                    "INSERT INTO loaded_tickets VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        path.name,
                        row_number,
                        row.get("TICKET_ID"),
                        created,
                        closed,
                        row.get("ISSUE"),
                        row.get("AREA"),
                        row.get("STATE"),
                        row.get("VIA"),
                        row.get("CUST_ID"),
                        row.get("PLAN"),
                    ],
                )

        raw_count = len(df)
        loaded_result = con.execute(
            "SELECT COUNT(*) FROM loaded_tickets WHERE source_file = ?", [path.name]
        ).fetchone()
        loaded_count = loaded_result[0] if loaded_result is not None else 0
        reject_result = con.execute(
            "SELECT COUNT(*) FROM rejects WHERE source_file = ?", [path.name]
        ).fetchone()
        reject_count = reject_result[0] if reject_result is not None else 0
        print(f"{path.name}: raw={raw_count}, loaded={loaded_count}, rejects={reject_count}")
        assert raw_count == loaded_count + reject_count, (
            f"Row reconciliation failed: {path.name}"
        )
        print("\nDEBUG - Loaded records:")
        print(con.execute("""
            SELECT source_file, source_row_number, ticket_id
            FROM loaded_tickets
            WHERE source_file = ?
        """, [path.name]).df().to_string(index=False))

    print("\nReject counts:")
    print(con.execute("""
        SELECT reason_code, count(*) AS rows
        FROM rejects GROUP BY reason_code ORDER BY reason_code
    """).df().to_string(index=False))
        # 1. Print the header with a proper newline
    print("\nUnknown bad row example (synthetic empty):")
    
    # 2. Define the query in a multi-line string (Add a LIMIT to prevent crashing if there are thousands of rejects)
    query = """
        SELECT source_file, source_row_number, ticket_id 
        FROM rejects 
        WHERE reason_code = 'CREATED_MI'
        ORDER BY source_file, source_row_number 
        LIMIT 10
    """
    
    # 3. Execute and fetch into a pandas DataFrame
    # .df() is a DuckDB-specific method that converts the result directly to a DataFrame
    df_rejects = con.execute(query).df()
    
    # 4. Print the DataFrame as a string without the index
    # If the DataFrame is empty, print a friendly message
    if df_rejects.empty:
        print("No rows found with reason_code 'CREATED_MI'.")
    else:
        print(df_rejects.to_string(index=False))
    con.close()

if __name__ == "__main__":
    main()
