import os
import tempfile
from datetime import date, datetime
from jinja2 import Environment, FileSystemLoader
import pdfkit
from config import (
    WKHTMLTOPDF_PATH,
    LOGO_PATH,
    COMPANY_ZH,
    COMPANY_EN,
    COMPANY_PHONE,
    COMPANY_DIRECTOR,
    COMPANY_ADDRESS,
    COMPANY_EMAIL,
    COMPANY_BANK_NAME,
    COMPANY_BANK_ACCOUNT,
    COMPANY_FPS,
    COMPANY_BANK_HOLDER,
    INSTRUCTOR_1,
    INSTRUCTOR_2,
    TEAM_INTRO,
    WEATHER_TERMS,
    WEATHER_FOOTNOTES,
    INSURANCE_ITEMS,
    DOC_PREFIX_WING_QT,
    DOC_PREFIX_WING_INV,
    DOC_PREFIX_WING_RC,
    DOC_PREFIX_KUEN_QT,
    DOC_PREFIX_KUEN_INV,
    DOC_PREFIX_KUEN_RC,
)

TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "templates")

# ──────────────────────────────────────────────────────────────
# Service-type constants
# ──────────────────────────────────────────────────────────────

_SCHOOL_KEYWORDS = ("到校", "盪槳池", "盪槳")

INCLUSIONS_DRAGON_BOAT = (
    "• 價錢包含裝備如兒童小木槳、助浮衣、舵、船租、龍頭、龍尾、鼓及文化導覽活動及保險\n\n"
    "• 每艘龍舟均由3位教練（主教練、副教練、舵手）隨船教授\n\n"
    "• 每艘龍舟最多坐20位參加者"
)

PROGRAM_SCHOOL = (
    "每節流程如下：\n"
    "一、簡介端午節起源\n"
    "二、簡介龍舟運動文化習俗\n"
    "三、介紹盪槳池、龍舟划船動作\n"
    "四、教練示範\n"
    "五、小朋友試玩，教練指導\n"
    "六、幼兒比賽／小挑戰、拍照打卡"
)

WEATHER_SCHOOL = "按教育局當天公佈是否停課而改期或取消活動"

_jinja_env = Environment(
    loader=FileSystemLoader(TEMPLATES_DIR),
    autoescape=True,
)

_pdfkit_options = {
    "page-size": "A4",
    "margin-top": "15mm",
    "margin-right": "12mm",
    "margin-bottom": "15mm",
    "margin-left": "12mm",
    "encoding": "UTF-8",
    "enable-local-file-access": "",
    "print-media-type": "",
    "quiet": "",
}

_pdfkit_config = pdfkit.configuration(wkhtmltopdf=WKHTMLTOPDF_PATH)


# ──────────────────────────────────────────────────────────────
# Internal utilities
# ──────────────────────────────────────────────────────────────

def _image_data_uri(path: str) -> str:
    """Return a base64 data URI for an image file, or '' if not found."""
    if path and os.path.exists(path):
        import base64
        with open(path, "rb") as f:
            data = base64.b64encode(f.read()).decode()
        ext = os.path.splitext(path)[1].lower().lstrip(".")
        mime = {
            "png":  "image/png",
            "jpg":  "image/jpeg",
            "jpeg": "image/jpeg",
            "gif":  "image/gif",
            "svg":  "image/svg+xml",
        }.get(ext, "image/png")
        return f"data:{mime};base64,{data}"
    return ""


def _logo_data_uri() -> str:
    return _image_data_uri(LOGO_PATH)


_STAMP_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "stamp.png")


def _stamp_data_uri() -> str:
    return _image_data_uri(_STAMP_PATH)


def _format_activity_date(raw: str) -> str:
    """
    Parse and reformat a date string into a friendly Chinese format.
    Accepts: YYYY-MM-DD, YYYY/MM/DD, DD/MM/YYYY, DD-MM-YYYY.
    Falls through and returns the raw string unchanged if no format matches.

    Example: "2026-06-15" → "2026年06月15日"
    """
    if not raw:
        return ""
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            dt = datetime.strptime(raw.strip(), fmt)
            return dt.strftime("%Y年%m月%d日")
        except ValueError:
            continue
    return raw.strip()


def _build_service_details(order: dict) -> str:
    """
    Auto-build the 詳情 (service details) text for the service table 詳情 column.

    The column always begins with key structured facts:
        活動日期：2026年06月15日
        時間：09:00–17:00
        龍舟數目：2

    If order['service_details'] already contains a narrative body it is
    appended after a blank line.  If it is empty the function uses
    order['inclusions'] as a secondary fallback body.

    The original order dict is NOT mutated — callers should use _enrich_order()
    which returns a modified copy.
    """
    header_lines = []

    activity_date = _format_activity_date(order.get("activity_date", ""))
    time_start    = (order.get("time_start") or "").strip()
    time_end      = (order.get("time_end")   or "").strip()
    boat_count    = order.get("boat_count")

    if activity_date:
        header_lines.append(f"活動日期：{activity_date}")

    if time_start and time_end:
        header_lines.append(f"時間：{time_start}–{time_end}")
    elif time_start:
        header_lines.append(f"時間：{time_start}")

    if boat_count is not None and str(boat_count).strip() not in ("", "0"):
        header_lines.append(f"龍舟數目：{boat_count}")

    # Prefer existing service_details narrative; fall back to inclusions
    existing = (order.get("service_details") or "").strip()
    if not existing:
        existing = (order.get("inclusions") or "").strip()

    if header_lines and existing:
        return "\n".join(header_lines) + "\n\n" + existing
    elif header_lines:
        return "\n".join(header_lines)
    else:
        return existing


def _compute_per_boat_price(order: dict) -> str:
    """
    Compute and return a formatted per-boat price string for the 收費 column.

    If fee_description is already set, use it directly (supports per-person
    pricing or any custom description the user entered).
    Otherwise auto-compute per-boat from total_amount / boat_count.
    Returns an empty string if neither is possible.
    """
    fee_desc = (order.get("fee_description") or "").strip()

    # If fee_description is already set, use it directly
    if fee_desc:
        return fee_desc

    # Auto-compute per-boat
    try:
        boat_count = int(order.get("boat_count") or 0)
        total      = float(order.get("total_amount") or 0)
        if boat_count > 0 and total > 0:
            per_boat = total / boat_count
            return f"每艘龍舟：\nHKD {per_boat:,.0f}"
    except (TypeError, ValueError, ZeroDivisionError):
        pass
    return ""


# ──────────────────────────────────────────────────────────────
# Context builders
# ──────────────────────────────────────────────────────────────

def _service_type_extras(order: dict) -> dict:
    """Return context overrides based on service_type or explicit _weather_type/_show_insurance."""
    st = (order.get("service_type") or "").strip()

    # Explicit overrides set during guided order creation take priority
    weather_type   = order.get("_weather_type")
    show_insurance = order.get("_show_insurance")

    if weather_type is None:
        is_school = any(k in st for k in _SCHOOL_KEYWORDS)
        weather_type = "school" if is_school else "standard"
    if show_insurance is None:
        show_insurance = weather_type != "school"

    inclusions = (order.get("inclusions") or "").strip()
    if not inclusions:
        inclusions = PROGRAM_SCHOOL if weather_type == "school" else INCLUSIONS_DRAGON_BOAT

    if weather_type == "school":
        return {
            "effective_inclusions":       inclusions,
            "effective_weather_terms":    None,
            "effective_weather_single":   WEATHER_SCHOOL,
            "effective_weather_footnotes": "",
            "show_insurance":             False,
        }
    else:
        return {
            "effective_inclusions":       inclusions,
            "effective_weather_terms":    None,
            "effective_weather_single":   None,
            "effective_weather_footnotes": None,
            "show_insurance":             bool(show_insurance),
        }


def _base_context(order: dict) -> dict:
    """Build the standard Jinja2 template context from config + order dict."""
    ctx = {
        # Company info
        "company_zh":           COMPANY_ZH,
        "company_en":           COMPANY_EN,
        "company_phone":        COMPANY_PHONE,
        "company_director":     COMPANY_DIRECTOR,
        "company_address":      COMPANY_ADDRESS,
        "company_email":        COMPANY_EMAIL,
        # Banking
        "company_bank_name":    COMPANY_BANK_NAME,
        "company_bank_account": COMPANY_BANK_ACCOUNT,
        "company_fps":          COMPANY_FPS,
        "company_bank_holder":  COMPANY_BANK_HOLDER,
        # Instructors / boilerplate
        "instructor1":          INSTRUCTOR_1,
        "instructor2":          INSTRUCTOR_2,
        "team_intro":           TEAM_INTRO,
        "weather_terms":        WEATHER_TERMS,
        "weather_footnotes":    WEATHER_FOOTNOTES,
        "insurance_items":      INSURANCE_ITEMS,
        # Assets / meta
        "logo_uri":             _logo_data_uri(),
        "stamp_uri":            _stamp_data_uri(),
        "today":                date.today().strftime("%Y年%m月%d日"),
        # The order itself (may already be enriched)
        "order":                order,
        # display_doc_number default (overridden per document type)
        "display_doc_number":   order.get("doc_number", ""),
    }
    ctx.update(_service_type_extras(order))
    return ctx


def _enrich_order(order: dict) -> dict:
    """
    Return a copy of *order* enriched with computed helper fields:

    - service_details           : structured date/time/boat-count header + narrative body
    - _service_details_display  : alias of service_details (used by quotation.html)
    - _per_boat_price           : formatted per-boat cost string for the 收費 column
    - _per_boat_price_str       : legacy alias kept for backward compatibility

    The original dict is NOT mutated.
    """
    enriched = dict(order)
    service_details = _build_service_details(order)
    per_boat_price  = _compute_per_boat_price(order)

    enriched["service_details"]          = service_details
    enriched["_service_details_display"] = service_details
    enriched["_per_boat_price"]          = per_boat_price
    enriched["_per_boat_price_str"]      = per_boat_price  # legacy alias
    return enriched


# ──────────────────────────────────────────────────────────────
# Rendering
# ──────────────────────────────────────────────────────────────

def _render_to_pdf(template_name: str, context: dict, output_path: str, use_header: bool = False) -> None:
    """Render a Jinja2 template to HTML, then convert to PDF via wkhtmltopdf.

    When use_header=True, a separate page_header.html template is rendered and
    passed to wkhtmltopdf as --header-html so it appears on every page.
    """
    template     = _jinja_env.get_template(template_name)
    html_content = template.render(**context)

    with tempfile.NamedTemporaryFile(
        suffix=".html", delete=False, mode="w", encoding="utf-8"
    ) as f:
        f.write(html_content)
        html_path = f.name

    options = dict(_pdfkit_options)
    header_path = None

    if use_header:
        header_tmpl = _jinja_env.get_template("page_header.html")
        header_html = header_tmpl.render(**context)
        with tempfile.NamedTemporaryFile(
            suffix=".html", delete=False, mode="w", encoding="utf-8"
        ) as hf:
            hf.write(header_html)
            header_path = hf.name
        options["header-html"] = header_path
        options["header-spacing"] = "3"
        options["margin-top"] = "18mm"  # extra space to accommodate the running header

    try:
        pdfkit.from_file(
            html_path,
            output_path,
            options=options,
            configuration=_pdfkit_config,
        )
    finally:
        os.unlink(html_path)
        if header_path:
            try:
                os.unlink(header_path)
            except Exception:
                pass


# ──────────────────────────────────────────────────────────────
# Public API
# ──────────────────────────────────────────────────────────────

def generate_quotation(order: dict) -> str:
    """
    Render a quotation PDF and return the output file path.

    The order dict is enriched with auto-computed service_details and
    per-boat price before rendering, so callers need not pre-build these.
    """
    enriched    = _enrich_order(order)
    doc_number  = enriched.get("doc_number", "")
    output_path = os.path.join(
        tempfile.gettempdir(),
        f"{doc_number.lstrip('#')}_quotation.pdf",
    )
    context = _base_context(enriched)
    context["document_type"]      = "quotation"
    context["doc_title_zh"]       = "報價細明"
    context["doc_title_en"]       = "QUOTATION"
    context["doc_number_display"] = doc_number
    context["display_doc_number"] = doc_number
    _render_to_pdf("quotation.html", context, output_path, use_header=True)
    return output_path


def generate_invoice(order: dict, invoice_type: str = "deposit") -> str:
    """
    Render an invoice PDF (deposit / balance / full) and return the file path.
    """
    order      = _enrich_order(order)
    doc_number = order.get("doc_number", "")
    base       = doc_number.lstrip("#")

    if invoice_type == "deposit":
        inv_doc      = _make_invoice_number(doc_number, order.get("handler", "WING"), suffix="-1")
        filename     = f"{base}_invoice_deposit.pdf"
        amount       = float(order.get("deposit_amount", 0))
        inv_label    = "訂金發票"
        inv_label_en = "DEPOSIT INVOICE"
    elif invoice_type == "balance":
        inv_doc      = _make_invoice_number(doc_number, order.get("handler", "WING"), suffix="")
        filename     = f"{base}_invoice_balance.pdf"
        amount       = float(order.get("balance_amount", 0))
        inv_label    = "尾款發票"
        inv_label_en = "BALANCE INVOICE"
    else:
        inv_doc      = _make_invoice_number(doc_number, order.get("handler", "WING"), suffix="")
        filename     = f"{base}_invoice_full.pdf"
        amount       = float(order.get("total_amount", 0))
        inv_label    = "發票"
        inv_label_en = "INVOICE"

    output_path = os.path.join(tempfile.gettempdir(), filename)
    context = _base_context(order)
    context["document_type"]       = "invoice"
    context["doc_title_zh"]        = inv_label
    context["doc_title_en"]        = inv_label_en
    context["invoice_doc_number"]  = inv_doc
    context["display_doc_number"]  = inv_doc
    context["doc_number_display"]  = inv_doc
    context["invoice_amount"]      = amount
    context["invoice_type"]        = invoice_type
    _render_to_pdf("invoice.html", context, output_path, use_header=True)
    return output_path


def _make_invoice_number(qt_doc: str, handler: str, suffix: str) -> str:
    """Derive an invoice document number from a quotation document number."""
    qt_prefix  = DOC_PREFIX_WING_QT  if handler == "WING" else DOC_PREFIX_KUEN_QT
    inv_prefix = DOC_PREFIX_WING_INV if handler == "WING" else DOC_PREFIX_KUEN_INV
    return qt_doc.replace(qt_prefix, inv_prefix) + suffix


def generate_receipt(order: dict, payment_info: dict = None) -> str:
    """
    Render a receipt PDF and return the output file path.

    payment_info is an optional dict with extra payment details to show
    on the receipt (e.g. payment_date, amount_received, payment_method).
    """
    order       = _enrich_order(order)
    doc_number  = order.get("doc_number", "")
    base        = doc_number.lstrip("#")
    filename    = f"{base}_receipt.pdf"
    output_path = os.path.join(tempfile.gettempdir(), filename)

    qt_prefix = DOC_PREFIX_WING_QT if order.get("handler") == "WING" else DOC_PREFIX_KUEN_QT
    rc_prefix = DOC_PREFIX_WING_RC if order.get("handler") == "WING" else DOC_PREFIX_KUEN_RC
    rc_doc    = doc_number.replace(qt_prefix, rc_prefix)

    context = _base_context(order)
    context["document_type"]      = "receipt"
    context["doc_title_zh"]       = "收據"
    context["doc_title_en"]       = "RECEIPT"
    context["receipt_doc_number"] = rc_doc
    context["display_doc_number"] = rc_doc
    context["doc_number_display"] = rc_doc
    context["payment_info"]       = payment_info or {}
    _render_to_pdf("receipt.html", context, output_path, use_header=True)
    return output_path
