import json
from datetime import datetime, date
from typing import Optional
import gspread
from google.oauth2.service_account import Credentials
from config import (
    GOOGLE_CREDENTIALS_FILE,
    GOOGLE_SHEETS_ID,
    SHEETS_ORDERS,
    SHEETS_PAYMENTS,
    SHEETS_CLIENTS,
    SHEETS_SETTINGS,
    SHEETS_SCHEDULE,
    DOC_PREFIX_WING_QT,
    DOC_PREFIX_WING_INV,
    DOC_PREFIX_WING_RC,
    DOC_PREFIX_KUEN_QT,
    DOC_PREFIX_KUEN_INV,
    DOC_PREFIX_KUEN_RC,
    STATUS_PENCIL,
    STATUS_CONFIRMED,
    STATUS_DEPOSIT_PAID,
    STATUS_FULLY_PAID,
    STATUS_CANCELLED,
    STATUS_LABELS,
    STATUS_COLORS,
)

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

ORDER_HEADERS = [
    "doc_number", "status", "handler", "client_org", "client_contact",
    "client_phone", "client_address", "client_email", "service_type",
    "service_details", "fee_description", "total_amount", "deposit_amount",
    "balance_amount", "payment_terms", "location", "inclusions", "cost_budget",
    "activity_date", "time_start", "time_end", "boat_count", "created_date", "notes",
]

PAYMENT_HEADERS = [
    "doc_number", "payment_type", "amount", "date", "reconciled", "receipt_sent",
]

CLIENT_HEADERS = [
    "org_name", "contact", "phone", "email", "address", "order_count",
]

SETTINGS_HEADERS = ["key", "value"]


def _get_client() -> gspread.Client:
    creds = Credentials.from_service_account_file(GOOGLE_CREDENTIALS_FILE, scopes=SCOPES)
    return gspread.authorize(creds)


def _get_spreadsheet():
    gc = _get_client()
    return gc.open_by_key(GOOGLE_SHEETS_ID)


def _ensure_sheet(spreadsheet, title: str, headers: list[str]):
    try:
        ws = spreadsheet.worksheet(title)
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title=title, rows=1000, cols=len(headers))
        ws.append_row(headers)
    return ws


def _sheet_to_dicts(ws) -> list[dict]:
    rows = ws.get_all_records(empty2zero=False)
    return rows


def _generate_doc_number(handler: str, doc_type: str, existing_numbers: list[str]) -> str:
    today = date.today().strftime("%Y%m%d")
    if handler == "WING":
        prefix_map = {"QT": DOC_PREFIX_WING_QT, "INV": DOC_PREFIX_WING_INV, "RC": DOC_PREFIX_WING_RC}
    else:
        prefix_map = {"QT": DOC_PREFIX_KUEN_QT, "INV": DOC_PREFIX_KUEN_INV, "RC": DOC_PREFIX_KUEN_RC}

    prefix = prefix_map[doc_type]
    base = f"#{prefix}{today}"

    used_suffixes = []
    for num in existing_numbers:
        if num.startswith(base):
            suffix_part = num[len(base):]
            suffix_part = suffix_part.split("-")[0]
            if suffix_part and suffix_part.isalpha():
                used_suffixes.append(suffix_part)

    for char in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        if char not in used_suffixes:
            return f"{base}{char}"
    return f"{base}A"


def ensure_all_sheets():
    ss = _get_spreadsheet()
    _ensure_sheet(ss, SHEETS_ORDERS, ORDER_HEADERS)
    _ensure_sheet(ss, SHEETS_PAYMENTS, PAYMENT_HEADERS)
    _ensure_sheet(ss, SHEETS_CLIENTS, CLIENT_HEADERS)
    _ensure_sheet(ss, SHEETS_SETTINGS, SETTINGS_HEADERS)
    from services.expense_service import ensure_expense_sheet
    ensure_expense_sheet()


def create_order(order_data: dict) -> dict:
    ss = _get_spreadsheet()
    orders_ws = _ensure_sheet(ss, SHEETS_ORDERS, ORDER_HEADERS)

    existing = _sheet_to_dicts(orders_ws)
    existing_numbers = [r.get("doc_number", "") for r in existing]

    handler = order_data.get("handler", "WING")
    doc_number = _generate_doc_number(handler, "QT", existing_numbers)

    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    order_data["doc_number"] = doc_number
    order_data["status"] = STATUS_PENCIL
    order_data["created_date"] = now

    row = [str(order_data.get(h, "")) for h in ORDER_HEADERS]
    orders_ws.append_row(row)

    _upsert_client(ss, order_data)
    try:
        sync_schedule_sheet(ss)
    except Exception:
        pass
    return order_data


def _upsert_client(ss, order_data: dict):
    clients_ws = _ensure_sheet(ss, SHEETS_CLIENTS, CLIENT_HEADERS)
    records = _sheet_to_dicts(clients_ws)
    org = order_data.get("client_org", "")
    if not org:
        return

    for i, r in enumerate(records):
        if r.get("org_name") == org:
            count = int(r.get("order_count", 0)) + 1
            row_idx = i + 2
            clients_ws.update_cell(row_idx, CLIENT_HEADERS.index("order_count") + 1, count)
            return

    clients_ws.append_row([
        org,
        order_data.get("client_contact", ""),
        order_data.get("client_phone", ""),
        order_data.get("client_email", ""),
        order_data.get("client_address", ""),
        1,
    ])


def get_order(doc_number: str) -> Optional[dict]:
    ss = _get_spreadsheet()
    orders_ws = _ensure_sheet(ss, SHEETS_ORDERS, ORDER_HEADERS)
    records = _sheet_to_dicts(orders_ws)
    for r in records:
        if r.get("doc_number") == doc_number:
            return r
    return None


def get_order_by_client(client_name: str) -> Optional[dict]:
    ss = _get_spreadsheet()
    orders_ws = _ensure_sheet(ss, SHEETS_ORDERS, ORDER_HEADERS)
    records = _sheet_to_dicts(orders_ws)
    client_lower = client_name.lower()
    matches = [
        r for r in records
        if client_lower in r.get("client_org", "").lower()
        or client_lower in r.get("client_contact", "").lower()
    ]
    if not matches:
        return None
    active = [r for r in matches if r.get("status") != STATUS_CANCELLED]
    return active[0] if active else matches[0]


def get_all_active_orders() -> list[dict]:
    ss = _get_spreadsheet()
    orders_ws = _ensure_sheet(ss, SHEETS_ORDERS, ORDER_HEADERS)
    records = _sheet_to_dicts(orders_ws)
    return [r for r in records if r.get("status") != STATUS_CANCELLED]


def get_orders_by_month(year: int, month: int) -> list[dict]:
    ss = _get_spreadsheet()
    orders_ws = _ensure_sheet(ss, SHEETS_ORDERS, ORDER_HEADERS)
    records = _sheet_to_dicts(orders_ws)
    prefix = f"{year:04d}-{month:02d}"
    return [r for r in records if r.get("activity_date", "").startswith(prefix)]


def get_orders_by_date(target_date: str) -> list[dict]:
    ss = _get_spreadsheet()
    orders_ws = _ensure_sheet(ss, SHEETS_ORDERS, ORDER_HEADERS)
    records = _sheet_to_dicts(orders_ws)
    return [r for r in records if r.get("activity_date") == target_date]


def update_order_status(doc_number: str, new_status: str) -> bool:
    ss = _get_spreadsheet()
    orders_ws = _ensure_sheet(ss, SHEETS_ORDERS, ORDER_HEADERS)
    records = _sheet_to_dicts(orders_ws)
    for i, r in enumerate(records):
        if r.get("doc_number") == doc_number:
            row_idx = i + 2
            col_idx = ORDER_HEADERS.index("status") + 1
            orders_ws.update_cell(row_idx, col_idx, new_status)
            try:
                sync_schedule_sheet()
            except Exception:
                pass
            return True
    return False


def update_order_field(doc_number: str, field: str, value) -> bool:
    if field not in ORDER_HEADERS:
        return False
    ss = _get_spreadsheet()
    orders_ws = _ensure_sheet(ss, SHEETS_ORDERS, ORDER_HEADERS)
    records = _sheet_to_dicts(orders_ws)
    for i, r in enumerate(records):
        if r.get("doc_number") == doc_number:
            row_idx = i + 2
            col_idx = ORDER_HEADERS.index(field) + 1
            orders_ws.update_cell(row_idx, col_idx, str(value))
            return True
    return False


def update_order_fields(doc_number: str, fields: dict) -> bool:
    ss = _get_spreadsheet()
    orders_ws = _ensure_sheet(ss, SHEETS_ORDERS, ORDER_HEADERS)
    records = _sheet_to_dicts(orders_ws)
    for i, r in enumerate(records):
        if r.get("doc_number") == doc_number:
            row_idx = i + 2
            updated = dict(r)
            for field, value in fields.items():
                if field in ORDER_HEADERS:
                    updated[field] = value
            row_values = [str(updated.get(h, "")) for h in ORDER_HEADERS]
            orders_ws.update(f"A{row_idx}", [row_values])
            try:
                sync_schedule_sheet(ss)
            except Exception:
                pass
            return True
    return False


SCHEDULE_HEADERS = [
    "日期", "星期", "時間", "客戶機構", "聯絡人", "課程類型",
    "龍舟數", "地點", "狀態", "負責人", "文件編號", "費用", "備注",
]

_WEEKDAY_ZH = ["一", "二", "三", "四", "五", "六", "日"]


def sync_schedule_sheet(ss=None) -> None:
    """Rebuild the 時間表 worksheet from all non-cancelled orders, sorted by date."""
    if ss is None:
        ss = _get_spreadsheet()
    orders_ws = _ensure_sheet(ss, SHEETS_ORDERS, ORDER_HEADERS)
    records = _sheet_to_dicts(orders_ws)

    # Filter and sort: exclude cancelled, sort by activity_date then time_start
    active = [r for r in records if r.get("status") != STATUS_CANCELLED]

    def _sort_key(r):
        d = r.get("activity_date", "") or "9999-99-99"
        t = r.get("time_start", "") or "00:00"
        return (d, t)

    active.sort(key=_sort_key)

    # Build rows
    rows = []
    for r in active:
        date_str = r.get("activity_date", "")
        weekday = ""
        if date_str:
            try:
                dt = datetime.strptime(date_str, "%Y-%m-%d")
                weekday = f"({_WEEKDAY_ZH[dt.weekday()]})"
            except ValueError:
                pass
        time_str = r.get("time_start", "")
        if r.get("time_end"):
            time_str = f"{time_str} - {r.get('time_end')}"
        status_label = STATUS_LABELS.get(r.get("status", ""), r.get("status", ""))
        rows.append([
            date_str,
            weekday,
            time_str,
            r.get("client_org", ""),
            r.get("client_contact", ""),
            r.get("service_type", ""),
            r.get("boat_count", ""),
            r.get("location", ""),
            status_label,
            r.get("handler", ""),
            r.get("doc_number", ""),
            r.get("total_amount", ""),
            r.get("notes", ""),
        ])

    # Recreate the worksheet (delete + recreate to reset formatting)
    try:
        ws = ss.worksheet(SHEETS_SCHEDULE)
        ss.del_worksheet(ws)
    except gspread.WorksheetNotFound:
        pass
    ws = ss.add_worksheet(title=SHEETS_SCHEDULE, rows=max(len(rows) + 10, 100), cols=len(SCHEDULE_HEADERS))

    # Write header + data in one batch
    all_rows = [SCHEDULE_HEADERS] + rows
    ws.update("A1", all_rows)

    # Format header row: bold, background color #0d5e8a, white text
    header_fmt = {
        "backgroundColor": {"red": 0.051, "green": 0.369, "blue": 0.541},
        "textFormat": {"bold": True, "foregroundColor": {"red": 1, "green": 1, "blue": 1}},
        "horizontalAlignment": "CENTER",
    }
    ws.format("A1:M1", header_fmt)

    # Color rows by status
    status_row_map = {}  # status -> list of 1-based row indices
    for i, r in enumerate(active):
        st = r.get("status", "")
        status_row_map.setdefault(st, []).append(i + 2)

    color_map = {
        "PENCIL":       {"red": 1.0,   "green": 0.976, "blue": 0.769},
        "CONFIRMED":    {"red": 0.784, "green": 0.902, "blue": 0.784},
        "DEPOSIT_PAID": {"red": 1.0,   "green": 0.718, "blue": 0.302},
        "FULLY_PAID":   {"red": 0.22,  "green": 0.557, "blue": 0.235},
        "CANCELLED":    {"red": 0.62,  "green": 0.62,  "blue": 0.62},
    }
    for status, row_indices in status_row_map.items():
        bg = color_map.get(status)
        if not bg:
            continue
        for row_i in row_indices:
            ws.format(f"A{row_i}:M{row_i}", {"backgroundColor": bg})


def record_payment(doc_number: str, payment_type: str, amount: float) -> dict:
    ss = _get_spreadsheet()
    payments_ws = _ensure_sheet(ss, SHEETS_PAYMENTS, PAYMENT_HEADERS)
    today = date.today().strftime("%Y-%m-%d")
    row = [doc_number, payment_type, str(amount), today, "FALSE", "FALSE"]
    payments_ws.append_row(row)

    order = get_order(doc_number)
    if order:
        payments = get_payments_for_order(doc_number)
        total_paid = sum(float(p.get("amount", 0)) for p in payments)
        total_amount = float(order.get("total_amount", 0))
        deposit_amount = float(order.get("deposit_amount", 0))

        if total_paid >= total_amount:
            update_order_status(doc_number, STATUS_FULLY_PAID)
        elif total_paid >= deposit_amount:
            update_order_status(doc_number, STATUS_DEPOSIT_PAID)
        else:
            try:
                sync_schedule_sheet()
            except Exception:
                pass

    return {"doc_number": doc_number, "payment_type": payment_type, "amount": amount, "date": today}


def get_payments_for_order(doc_number: str) -> list[dict]:
    ss = _get_spreadsheet()
    payments_ws = _ensure_sheet(ss, SHEETS_PAYMENTS, PAYMENT_HEADERS)
    records = _sheet_to_dicts(payments_ws)
    return [r for r in records if r.get("doc_number") == doc_number]


def mark_receipt_sent(doc_number: str):
    ss = _get_spreadsheet()
    payments_ws = _ensure_sheet(ss, SHEETS_PAYMENTS, PAYMENT_HEADERS)
    records = _sheet_to_dicts(payments_ws)
    for i, r in enumerate(records):
        if r.get("doc_number") == doc_number and r.get("receipt_sent", "FALSE") == "FALSE":
            row_idx = i + 2
            col_idx = PAYMENT_HEADERS.index("receipt_sent") + 1
            payments_ws.update_cell(row_idx, col_idx, "TRUE")
            break


def check_conflicts(activity_date: str, time_start: str, time_end: str, boat_count: int, exclude_doc: str = None) -> dict:
    ss = _get_spreadsheet()
    orders_ws = _ensure_sheet(ss, SHEETS_ORDERS, ORDER_HEADERS)
    settings_ws = _ensure_sheet(ss, SHEETS_SETTINGS, SETTINGS_HEADERS)
    records = _sheet_to_dicts(orders_ws)

    max_boats = 10
    settings = _sheet_to_dicts(settings_ws)
    for s in settings:
        if s.get("key") == "max_boats_per_slot":
            try:
                max_boats = int(s.get("value", 10))
            except ValueError:
                pass

    same_day = [
        r for r in records
        if r.get("activity_date") == activity_date
        and r.get("status") != STATUS_CANCELLED
        and r.get("doc_number") != exclude_doc
    ]

    conflicting = []
    for r in same_day:
        r_start = r.get("time_start", "")
        r_end = r.get("time_end", "")
        if _times_overlap(time_start, time_end, r_start, r_end):
            conflicting.append(r)

    total_boats = boat_count + sum(int(r.get("boat_count", 0) or 0) for r in conflicting)

    return {
        "has_conflict": total_boats > max_boats,
        "conflicting_orders": conflicting,
        "total_boats": total_boats,
        "max_boats": max_boats,
    }


def _times_overlap(s1: str, e1: str, s2: str, e2: str) -> bool:
    if not s1 or not e1 or not s2 or not e2:
        return False
    try:
        def to_min(t):
            h, m = t.split(":")
            return int(h) * 60 + int(m)
        return to_min(s1) < to_min(e2) and to_min(s2) < to_min(e1)
    except Exception:
        return False


def _deduplicate_revenue(payments: list) -> float:
    """
    Sum payments without double-counting.

    Per order: if a 全數 payment exists, use only that amount (ignores
    any earlier 訂金). Otherwise sum all payments (訂金 + 尾款).
    """
    from collections import defaultdict
    by_order: dict[str, list] = defaultdict(list)
    for p in payments:
        by_order[p.get("doc_number", "")].append(p)

    total = 0.0
    for dn, pays in by_order.items():
        full_pays = [p for p in pays if p.get("payment_type") == "全數"]
        if full_pays:
            total += float(full_pays[-1].get("amount", 0))
        else:
            total += sum(float(p.get("amount", 0)) for p in pays)
    return total


def _report_for_date_range(start_date: str, end_date: str) -> dict:
    """Core report for an arbitrary YYYY-MM-DD date range (inclusive)."""
    from services.expense_service import get_expense_summary

    ss = _get_spreadsheet()
    orders_ws = _ensure_sheet(ss, SHEETS_ORDERS, ORDER_HEADERS)
    payments_ws = _ensure_sheet(ss, SHEETS_PAYMENTS, PAYMENT_HEADERS)

    all_orders = _sheet_to_dicts(orders_ws)
    all_payments = _sheet_to_dicts(payments_ws)

    period_orders = [
        r for r in all_orders
        if r.get("status") != STATUS_CANCELLED
        and start_date <= (r.get("activity_date") or "") <= end_date
    ]

    doc_numbers = {r["doc_number"] for r in period_orders}
    period_payments = [p for p in all_payments if p.get("doc_number") in doc_numbers]

    total_revenue = _deduplicate_revenue(period_payments)
    projected_revenue = sum(
        float(r.get("total_amount", 0) or 0)
        for r in period_orders
        if r.get("status") != STATUS_CANCELLED
    )
    total_cost = sum(float(r.get("cost_budget", 0) or 0) for r in period_orders)
    order_count = len(period_orders)
    paid_count = sum(
        1 for r in period_orders
        if r.get("status") in (STATUS_DEPOSIT_PAID, STATUS_FULLY_PAID)
    )

    today = date.today().strftime("%Y-%m-%d")
    overhead_summary = get_expense_summary(
        start_date=start_date,
        end_date=min(end_date, today),
    )
    gross_profit = total_revenue - total_cost
    net_profit = gross_profit - overhead_summary["total"]

    return {
        "start_date": start_date,
        "end_date": end_date,
        "order_count": order_count,
        "paid_count": paid_count,
        "total_revenue": total_revenue,
        "projected_revenue": projected_revenue,
        "total_cost": total_cost,
        "gross_profit": gross_profit,
        "overhead": overhead_summary["total"],
        "overhead_by_category": overhead_summary["by_category"],
        "net_profit": net_profit,
        "orders": period_orders,
        "payments": period_payments,
    }


def get_quarterly_report(year: int, quarter: int) -> dict:
    import calendar
    month_map = {1: (1, 3), 2: (4, 6), 3: (7, 9), 4: (10, 12)}
    start_m, end_m = month_map[quarter]
    start_date = f"{year}-{start_m:02d}-01"
    last_day = calendar.monthrange(year, end_m)[1]
    end_date = f"{year}-{end_m:02d}-{last_day:02d}"
    result = _report_for_date_range(start_date, end_date)
    result["year"] = year
    result["quarter"] = quarter
    return result


def get_all_orders_sorted() -> list:
    """Return all non-cancelled orders sorted by activity_date then time_start."""
    ss = _get_spreadsheet()
    orders_ws = _ensure_sheet(ss, SHEETS_ORDERS, ORDER_HEADERS)
    records = _sheet_to_dicts(orders_ws)
    active = [r for r in records if r.get("status") != STATUS_CANCELLED]

    def _sort_key(r):
        d = r.get("activity_date", "") or "9999-99-99"
        t = r.get("time_start", "") or "00:00"
        return (d, t)

    active.sort(key=_sort_key)
    return active


_WEEKDAY_ZH = ["一", "二", "三", "四", "五", "六", "日"]

_STATUS_HEX = {
    "PENCIL":       ("#fffde7", "#f9a825"),
    "CONFIRMED":    ("#e8f5e9", "#2e7d32"),
    "DEPOSIT_PAID": ("#fff3e0", "#e65100"),
    "FULLY_PAID":   ("#c8e6c9", "#1b5e20"),
    "CANCELLED":    ("#f5f5f5", "#9e9e9e"),
}


def _mins(t: str) -> int:
    try:
        h, m = t.strip().split(":")
        return int(h) * 60 + int(m)
    except Exception:
        return -1


def generate_schedule_html(orders: list) -> str:
    """Return a self-contained HTML schedule: time column fixed on the left, dates expand
    rightward grouped by month. Both the time column and header rows are sticky-frozen.
    Each month header is clickable to collapse/expand its date columns."""
    from collections import defaultdict
    from itertools import groupby

    gen_date = datetime.now().strftime("%Y年%m月%d日 %H:%M")

    # Group by date, skip blank/zero dates
    by_date: dict = defaultdict(list)
    for r in orders:
        key = (r.get("activity_date", "") or "").strip()
        if key and key != "0":
            by_date[key].append(r)

    if not by_date:
        return (
            "<!DOCTYPE html><html><body style='font-family:sans-serif;padding:30px'>"
            "<h2>暫無已排期活動</h2></body></html>"
        )

    sorted_dates = sorted(by_date.keys())

    # Global 30-min slot range derived from all orders
    slot_min, slot_max = 480, 1320  # 08:00 – 22:00 default
    for r in orders:
        ts = _mins(r.get("time_start", "") or "")
        te = _mins(r.get("time_end", "") or "")
        if ts > 0:
            slot_min = min(slot_min, (ts // 30) * 30)
        if te > 0:
            slot_max = max(slot_max, ((te + 29) // 30) * 30)
    slots = list(range(slot_min, slot_max, 30))

    # Per-date: greedy parallel sub-column assignment
    date_entries: dict = {}   # date -> [(ts, te, order, col_idx)]
    date_ncols: dict = {}     # date -> number of parallel sub-cols needed

    for d in sorted_dates:
        day_orders = sorted(by_date[d], key=lambda r: _mins(r.get("time_start", "") or "0:0"))
        columns: list = []
        entries: list = []
        for r in day_orders:
            ts = _mins(r.get("time_start", "") or "")
            te = _mins(r.get("time_end", "") or "")
            if ts < 0:
                ts = slot_min
            if te <= ts:
                te = ts + 60
            placed = False
            for ci, col in enumerate(columns):
                if all(not (ts < oe and te > os) for os, oe, _ in col):
                    col.append((ts, te, r))
                    entries.append((ts, te, r, ci))
                    placed = True
                    break
            if not placed:
                columns.append([(ts, te, r)])
                entries.append((ts, te, r, len(columns) - 1))
        date_entries[d] = entries
        date_ncols[d] = max(len(columns), 1)

    # Group dates by (year, month)
    month_groups: list = []
    for (yr, mo), grp in groupby(sorted_dates, key=lambda d: (d[:4], d[5:7])):
        month_groups.append((int(yr), int(mo), list(grp)))

    # slot_map: slot -> {(date, ci): (rowspan, order)}
    slot_map: dict = defaultdict(dict)
    occupied: set = set()
    for d in sorted_dates:
        for (ts, te, r, ci) in date_entries[d]:
            ss = (ts // 30) * 30
            es = ((te + 29) // 30) * 30
            rs = max(1, (es - ss) // 30)
            slot_map[ss][(d, ci)] = (rs, r)
            for s in range(ss, es, 30):
                occupied.add((d, ci, s))

    # Flat column order for iteration: (date, col_idx, month_id)
    flat_cols: list = []
    for (yr, mo, dates) in month_groups:
        mid = f"m{yr}{mo:02d}"
        for d in dates:
            for ci in range(date_ncols[d]):
                flat_cols.append((d, ci, mid))

    # ── Header row 1: month labels (sticky top=0) ──
    month_row = '<th class="th-corner th-top1">時間</th>'
    for (yr, mo, dates) in month_groups:
        mid = f"m{yr}{mo:02d}"
        total_cols = sum(date_ncols[d] for d in dates)
        n_acts = sum(len(by_date[d]) for d in dates)
        month_row += (
            f'<th class="th-month th-top1" colspan="{total_cols}" '
            f'data-month="{mid}" data-cols="{total_cols}" '
            f'onclick="toggleMonth(\'{mid}\')">'
            f'<span id="tog_{mid}">▼</span> {yr}年{mo}月'
            f'<small>（{n_acts}個）</small></th>'
        )

    # ── Header row 2: date labels (sticky top set by JS after render) ──
    date_row = '<th class="th-corner th-top2"></th>'
    for (yr, mo, dates) in month_groups:
        mid = f"m{yr}{mo:02d}"
        for d in dates:
            nc = date_ncols[d]
            try:
                dt = datetime.strptime(d, "%Y-%m-%d")
                wd = _WEEKDAY_ZH[dt.weekday()]
                dlabel = f"{mo}月{dt.day}日（{wd}）"
            except Exception:
                dlabel = d
            ca = f' colspan="{nc}"' if nc > 1 else ''
            date_row += (
                f'<th class="th-date th-top2" data-month="{mid}"{ca}>{dlabel}</th>'
            )

    # ── Body rows ──
    body_rows = ""
    for slot in slots:
        hh, mm = divmod(slot, 60)
        time_label = f"{hh:02d}:{mm:02d}"
        tr_cls = "tr-h" if mm == 0 else "tr-hh"
        body_rows += f'<tr class="{tr_cls}"><td class="td-time">{time_label}</td>'

        for (d, ci, mid) in flat_cols:
            if (d, ci) in slot_map.get(slot, {}):
                rs, r = slot_map[slot][(d, ci)]
                status = r.get("status", "")
                bg, bc = _STATUS_HEX.get(status, ("#fff", "#ccc"))
                slabel = STATUS_LABELS.get(status, status)
                ts_str = r.get("time_start", "")
                te_str = r.get("time_end", "")
                time_range = f"{ts_str}–{te_str}" if te_str else ts_str
                boats = r.get("boat_count", "")
                total = r.get("total_amount", "")
                try:
                    total_fmt = f"HKD {float(total):,.0f}" if total else ""
                except Exception:
                    total_fmt = str(total) if total else ""
                inner = (
                    f'<div class="a-time">{time_range}</div>'
                    f'<div class="a-org">{r.get("client_org", "—")}</div>'
                    f'<div class="a-type">{r.get("service_type", "")}</div>'
                )
                if boats:
                    inner += f'<div class="a-info">⛵ {boats}條龍舟</div>'
                if total_fmt:
                    inner += f'<div class="a-info">{total_fmt}</div>'
                inner += f'<span class="a-badge" style="background:{bc}">{slabel}</span>'
                body_rows += (
                    f'<td rowspan="{rs}" class="td-act" data-month="{mid}" '
                    f'style="background:{bg};border-left:3px solid {bc};border-bottom:2px solid {bc}">'
                    f'{inner}</td>'
                )
            elif (d, ci, slot) not in occupied:
                body_rows += f'<td class="td-mt" data-month="{mid}"></td>'
            # else: covered by rowspan — skip

        body_rows += '</tr>\n'

    legend_html = "".join(
        f'<span style="background:{bg};border-left:4px solid {bc};padding:3px 10px;'
        f'margin:2px 4px;display:inline-block;font-size:11px">{STATUS_LABELS.get(sk, sk)}</span>'
        for sk, (bg, bc) in _STATUS_HEX.items()
    )

    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>海泓龍舟 活動時間表</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0;}}
body{{font-family:"Microsoft JhengHei","PingFang TC",Arial,sans-serif;font-size:12px;color:#222;background:#f0f4f8;}}
.hdr{{background:#0d5e8a;color:#fff;padding:12px 20px;}}
.hdr h1{{font-size:18px;font-weight:700;}}
.hdr .meta{{font-size:11px;color:#b8d4e8;margin-top:3px;}}
.wrap{{overflow:auto;height:calc(100vh - 58px);}}
table{{border-collapse:collapse;table-layout:auto;}}
th,td{{border:1px solid #d0d9e4;padding:3px 5px;}}
.th-corner{{position:sticky;left:0;z-index:15;background:#e3ecf5;min-width:72px;width:72px;
  text-align:center;font-size:11px;font-weight:700;white-space:nowrap;}}
.td-time{{position:sticky;left:0;z-index:3;background:#f0f4f8;min-width:72px;width:72px;
  text-align:right;padding-right:8px;white-space:nowrap;font-size:11px;border-right:2px solid #b8ccd8;}}
.th-top1{{position:sticky;top:0;z-index:12;}}
.th-top2{{position:sticky;top:36px;z-index:12;}}
.th-month{{background:#1a7ab5;color:#fff;font-size:13px;font-weight:700;text-align:center;
  cursor:pointer;padding:7px 10px;user-select:none;white-space:nowrap;min-width:120px;}}
.th-month:hover{{background:#155f9a;}}
.th-month small{{font-size:10px;opacity:.8;font-weight:400;margin-left:4px;}}
.th-date{{background:#dbeafe;color:#1e40af;font-size:11px;font-weight:700;text-align:center;
  padding:5px 4px;min-width:120px;white-space:nowrap;}}
.tr-h .td-time{{font-weight:700;color:#333;}}
.tr-h td{{border-top:1px solid #b0bec5;}}
.tr-hh .td-time{{color:#aaa;font-size:10px;}}
.td-act{{vertical-align:top;padding:5px 7px;min-width:120px;max-width:190px;
  white-space:normal;word-break:break-word;}}
.a-time{{font-size:9px;color:#888;font-weight:600;margin-bottom:2px;}}
.a-org{{font-size:12px;font-weight:700;color:#111;line-height:1.3;margin-bottom:2px;}}
.a-type{{font-size:10px;color:#555;margin-bottom:2px;}}
.a-info{{font-size:10px;color:#444;margin-bottom:1px;}}
.a-badge{{display:inline-block;color:#fff;padding:1px 6px;font-size:9px;margin-top:3px;border-radius:2px;}}
.td-mt{{min-width:120px;background:#fafbfc;}}
.legend{{padding:10px 16px;background:#fff;border-top:1px solid #d0d9e4;position:sticky;bottom:0;}}
</style>
</head>
<body>
<div class="hdr">
  <h1>🐉 海泓龍舟 活動時間表</h1>
  <div class="meta">生成日期：{gen_date}　·　共 {len(orders)} 個活動　·　點擊月份標題可收起／展開</div>
</div>
<div class="wrap">
<table>
<thead>
<tr>{month_row}</tr>
<tr>{date_row}</tr>
</thead>
<tbody>
{body_rows}
</tbody>
</table>
<div class="legend">{legend_html}</div>
</div>
<script>
var _st={{}};
function toggleMonth(id){{
  var tog=document.getElementById('tog_'+id);
  var col=_st[id];
  document.querySelectorAll('[data-month="'+id+'"]:not(.th-month)').forEach(function(el){{
    el.style.display=col?'':'none';
  }});
  var hdr=document.querySelector('.th-month[data-month="'+id+'"]');
  if(hdr)hdr.setAttribute('colspan',col?hdr.getAttribute('data-cols'):'1');
  _st[id]=!col;
  tog.textContent=col?'▼':'▶';
}}
window.addEventListener('load',function(){{
  var r1=document.querySelector('thead tr:first-child');
  if(r1){{
    var h=r1.offsetHeight+'px';
    document.querySelectorAll('.th-top2').forEach(function(el){{el.style.top=h;}});
  }}
}});
</script>
</body>
</html>"""


def get_ytd_report() -> dict:
    """Full fiscal year report using HK fiscal year (April 1 – March 31).
    Includes all orders in the fiscal year, past and future.
    """
    today = date.today()
    fy_year = today.year if today.month >= 4 else today.year - 1
    start_date = f"{fy_year}-04-01"
    end_date = f"{fy_year + 1}-03-31"
    result = _report_for_date_range(start_date, end_date)
    result["ytd"] = True
    result["fy_start"] = fy_year
    return result
