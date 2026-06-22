from datetime import datetime, date
from typing import Optional
import gspread
from google.oauth2.service_account import Credentials
from config import (
    GOOGLE_CREDENTIALS_FILE,
    GOOGLE_SHEETS_ID,
    SHEETS_EXPENSES,
)

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

EXPENSE_HEADERS = [
    "expense_id", "date", "category", "description", "amount",
    "expense_type",   # 公司支出 / 報銷
    "payer",          # Wing / Kuen / 其他 / 公司 (for 公司支出)
    "reimbursed",     # TRUE/FALSE (only for 報銷)
    "linked_order",   # optional doc_number
    "receipt_url",    # Google Drive link
    "recorded_by",    # Telegram username or ID
    "notes",
    "created_date",
]


def _get_client() -> gspread.Client:
    creds = Credentials.from_service_account_file(GOOGLE_CREDENTIALS_FILE, scopes=SCOPES)
    return gspread.authorize(creds)


def _get_spreadsheet():
    gc = _get_client()
    return gc.open_by_key(GOOGLE_SHEETS_ID)


def ensure_expense_sheet():
    """Creates the 支出 tab with headers if it does not already exist."""
    ss = _get_spreadsheet()
    try:
        ws = ss.worksheet(SHEETS_EXPENSES)
    except gspread.WorksheetNotFound:
        ws = ss.add_worksheet(title=SHEETS_EXPENSES, rows=1000, cols=len(EXPENSE_HEADERS))
        ws.append_row(EXPENSE_HEADERS)
    return ws


def _generate_expense_id(ws) -> str:
    """Generate EXP-YYYYMMDD-NNN, where NNN is zero-padded count for today."""
    today_str = date.today().strftime("%Y%m%d")
    prefix = f"EXP-{today_str}-"

    records = ws.get_all_records(empty2zero=False)
    count = sum(1 for r in records if str(r.get("expense_id", "")).startswith(prefix))
    return f"{prefix}{(count + 1):03d}"


def add_expense(data: dict) -> str:
    """
    Add an expense row to the sheet.  Returns the generated expense_id.

    Expected keys in *data*:
        date, category, description, amount, expense_type, payer,
        reimbursed (optional, defaults FALSE), linked_order (optional),
        receipt_url (optional), recorded_by, notes (optional)
    """
    ss = _get_spreadsheet()
    ws = ensure_expense_sheet()

    expense_id = _generate_expense_id(ws)
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    row_data = {
        "expense_id": expense_id,
        "date": data.get("date", date.today().strftime("%Y-%m-%d")),
        "category": data.get("category", ""),
        "description": data.get("description", ""),
        "amount": data.get("amount", ""),
        "expense_type": data.get("expense_type", ""),
        "payer": data.get("payer", ""),
        "reimbursed": data.get("reimbursed", "FALSE"),
        "linked_order": data.get("linked_order", ""),
        "receipt_url": data.get("receipt_url", ""),
        "recorded_by": data.get("recorded_by", ""),
        "notes": data.get("notes", ""),
        "created_date": now,
    }

    row = [str(row_data.get(h, "")) for h in EXPENSE_HEADERS]
    ws.append_row(row)
    return expense_id


def update_expense_field(expense_id: str, field: str, value: str) -> bool:
    """Update a single field for a given expense_id."""
    if field not in EXPENSE_HEADERS:
        return False
    ws = ensure_expense_sheet()
    records = ws.get_all_records(empty2zero=False)
    for i, r in enumerate(records):
        if r.get("expense_id") == expense_id:
            row_idx = i + 2  # 1-indexed + header row
            col_idx = EXPENSE_HEADERS.index(field) + 1
            ws.update_cell(row_idx, col_idx, value)
            return True
    return False


def get_expenses(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    category: Optional[str] = None,
) -> list[dict]:
    """Return expenses, optionally filtered by date range and/or category."""
    ws = ensure_expense_sheet()
    records = ws.get_all_records(empty2zero=False)

    result = []
    for r in records:
        exp_date = r.get("date", "")
        if start_date and exp_date < start_date:
            continue
        if end_date and exp_date > end_date:
            continue
        if category and r.get("category") != category:
            continue
        result.append(r)
    return result


def get_pending_reimbursements(payer: Optional[str] = None) -> list[dict]:
    """Return 報銷 expenses that have not yet been reimbursed."""
    ws = ensure_expense_sheet()
    records = ws.get_all_records(empty2zero=False)

    result = []
    for r in records:
        if r.get("expense_type") != "報銷":
            continue
        if str(r.get("reimbursed", "FALSE")).upper() == "TRUE":
            continue
        if payer and r.get("payer") != payer:
            continue
        result.append(r)
    return result


def mark_reimbursed(expense_id: str) -> bool:
    """Set reimbursed=TRUE for the given expense_id."""
    return update_expense_field(expense_id, "reimbursed", "TRUE")


def get_expense_summary(start_date: str, end_date: str) -> dict:
    """
    Return totals by category for the given date range.

    Returns:
        {
            "total": float,
            "by_category": {"保險": 1200.0, ...},
            "count": int,
        }
    """
    expenses = get_expenses(start_date=start_date, end_date=end_date)

    by_category: dict[str, float] = {}
    total = 0.0
    for r in expenses:
        cat = r.get("category", "其他")
        try:
            amt = float(str(r.get("amount", 0)).replace(",", "").replace("$", "").replace("HK", ""))
        except (ValueError, TypeError):
            amt = 0.0
        by_category[cat] = by_category.get(cat, 0.0) + amt
        total += amt

    return {
        "total": total,
        "by_category": by_category,
        "count": len(expenses),
    }
