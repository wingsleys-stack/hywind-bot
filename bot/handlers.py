import os
import logging
import tempfile
from datetime import datetime, date
from telegram import Update, InputFile
from telegram.ext import (
    ContextTypes,
    ConversationHandler,
    CallbackQueryHandler,
)
from config import (
    ALLOWED_TELEGRAM_USER_IDS,
    OWNER_IDS,
    FIXED_PARTNERS,
    COURSE_TYPES,
    STATUS_PENCIL,
    STATUS_CONFIRMED,
    STATUS_CANCELLED,
    STATUS_LABELS,
    GOOGLE_SHEETS_ID,
)
from bot.keyboards import (
    edit_order_keyboard,
    order_action_keyboard,
    cancel_confirm_keyboard,
    payment_type_keyboard,
    payment_confirm_keyboard,
    invoice_type_keyboard,
    order_picker_keyboard,
    new_order_type_keyboard,
    partner_picker_keyboard,
    course_type_keyboard,
)
from services.ai_service import (
    extract_order_from_text,
    answer_order_question,
    format_order_summary,
)
from services.sheets_service import (
    create_order,
    get_order,
    get_order_by_client,
    get_all_active_orders,
    get_orders_by_month,
    get_orders_by_date,
    update_order_status,
    update_order_fields,
    record_payment,
    get_payments_for_order,
    mark_receipt_sent,
    check_conflicts,
    get_quarterly_report,
    get_ytd_report,
    ensure_all_sheets,
    sync_schedule_sheet,
    get_all_orders_sorted,
    generate_schedule_html,
)
from services.drive_service import upload_pdf, upload_schedule_html
from documents.pdf_generator import generate_quotation, generate_invoice, generate_receipt
from config import GOOGLE_DRIVE_SCHEDULE_FILE_ID

logger = logging.getLogger(__name__)

NEW_ORDER_COLLECTING = 1
NEW_ORDER_CONFIRMING = 2


async def _extract_amount_from_payment_slip(image_bytes: bytes) -> dict:
    import base64
    import json
    import re
    from openai import AsyncOpenAI
    from config import GEMINI_API_KEY, GEMINI_VISION_MODEL
    _client = AsyncOpenAI(
        api_key=GEMINI_API_KEY,
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
    )
    image_b64 = base64.standard_b64encode(image_bytes).decode("utf-8")
    response = await _client.chat.completions.create(
        model=GEMINI_VISION_MODEL,
        max_tokens=256,
        messages=[{
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
                {"type": "text", "text": (
                    "這是一張銀行入數紙或支票圖像。請提取付款金額（港幣HKD）。"
                    "只輸出JSON，格式：{\"amount\": 數字}"
                    "金額只返回數字，不含符號。如看不清楚金額，amount填0。"
                )},
            ],
        }],
    )
    raw = response.choices[0].message.content.strip()
    match = re.search(r"\{.*?\}", raw, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except Exception:
            pass
    return {"amount": 0}


async def payment_photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    pending = context.user_data.get("pending_payment")
    if not pending or pending.get("state") != "waiting_input":
        return
    if not _is_allowed(update.effective_user.id):
        return

    dn = pending["dn"]
    photo = update.message.photo[-1]
    file = await photo.get_file()
    image_bytes = bytes(await file.download_as_bytearray())

    msg = await update.message.reply_text("⏳ 正在識別金額...")
    try:
        result = await _extract_amount_from_payment_slip(image_bytes)
        amount = float(result.get("amount", 0))
    except Exception as e:
        await msg.edit_text(f"❌ 識別失敗：{e}\n請直接輸入金額（數字）：")
        return

    if amount <= 0:
        await msg.edit_text("⚠️ 未能識別金額，請直接輸入金額（數字）：")
        return

    order = get_order(dn)
    if not order:
        await msg.edit_text(f"❌ 找不到訂單：{dn}")
        context.user_data.pop("pending_payment", None)
        return

    deposit = float(order.get("deposit_amount", 0) or 0)
    balance = float(order.get("balance_amount", 0) or 0)
    total = float(order.get("total_amount", 0) or 0)

    hints = []
    if amount == deposit:
        hints.append("✅ 符合訂金金額")
    elif amount == balance:
        hints.append("✅ 符合尾款金額")
    elif amount == total:
        hints.append("✅ 符合全數金額")
    elif deposit > 0 and abs(amount - deposit) / deposit < 0.01:
        hints.append("≈ 接近訂金金額")
    hint_str = f"  {hints[0]}" if hints else ""

    context.user_data["pending_payment"]["state"] = "waiting_type"
    context.user_data["pending_payment"]["detected_amount"] = amount

    await msg.edit_text(
        f"💰 識別金額：*HK${amount:,.0f}*{hint_str}\n\n"
        f"*訂單：* `{dn}` — {order.get('client_org', '')}\n"
        f"訂金 HK${deposit:,.0f} ｜ 尾款 HK${balance:,.0f} ｜ 全數 HK${total:,.0f}\n\n"
        "請選擇此筆付款類型：",
        parse_mode="Markdown",
        reply_markup=payment_confirm_keyboard(dn, amount),
    )

_pending_orders: dict[int, dict] = {}


def _is_allowed(user_id: int) -> bool:
    if not ALLOWED_TELEGRAM_USER_IDS:
        return True
    return user_id in ALLOWED_TELEGRAM_USER_IDS


def _is_owner(user_id: int) -> bool:
    if not OWNER_IDS:
        return _is_allowed(user_id)
    return user_id in OWNER_IDS


def _access_denied_msg() -> str:
    return "⛔ 你沒有使用此機器人的權限。"


async def start_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_allowed(update.effective_user.id):
        await update.message.reply_text(_access_denied_msg())
        return
    try:
        ensure_all_sheets()
    except Exception:
        pass
    await update.message.reply_text(
        "🐉 *海泓龍舟用品有限公司 管理Bot*\n\n"
        "可用指令：\n"
        "/new — 建立新訂單\n"
        "/status — 查看所有進行中訂單\n"
        "/schedule — 同步並查看 Google Sheets 時間表（無參數）\n"
        "/schedule 2026-06 — 生成月份 HTML 時間表\n"
        "/schedule 2026-06-15 — 生成單日 HTML 時間表\n"
        "/quote 訂單號 — 生成報價單 PDF\n"
        "/invoice 訂單號 deposit|balance|full — 生成發票 PDF\n"
        "/receipt 訂單號 — 生成收據 PDF\n"
        "/payment 訂單號 金額 訂金|尾款|全數 — 記錄付款\n"
        "/reschedule 訂單號 新日期 新時間 — 改期\n"
        "/cancel 訂單號 — 取消訂單\n"
        "/report Q1|Q2|Q3|Q4 年份 — 季度財務報告\n"
        "/expense — 記錄支出（可上傳單據圖片）\n"
        "/reimbursements — 查看待報銷清單\n\n"
        "或直接輸入客戶資料建立訂單。",
        parse_mode="Markdown",
    )


async def new_order_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_allowed(update.effective_user.id):
        await update.message.reply_text(_access_denied_msg())
        return ConversationHandler.END

    args = context.args
    if args:
        text = " ".join(args)
        return await _process_order_text(update, context, text)

    await update.message.reply_text(
        "📝 新訂單 — 請選擇客戶類型：",
        reply_markup=new_order_type_keyboard(),
    )
    return NEW_ORDER_COLLECTING


async def receive_order_info_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_allowed(update.effective_user.id):
        await update.message.reply_text(_access_denied_msg())
        return ConversationHandler.END

    text = update.message.text.strip()
    return await _process_order_text(update, context, text)


async def _process_order_text(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str):
    user_id = update.effective_user.id
    msg = await update.message.reply_text("⏳ 正在分析訂單資料...")

    try:
        extracted = await extract_order_from_text(text)
    except Exception as e:
        logger.error(f"AI extraction error: {e}")
        await msg.edit_text("❌ 分析資料時出錯，請重試或重新輸入。")
        return NEW_ORDER_COLLECTING

    # Merge fixed partner prefill (client data)
    prefill = context.user_data.pop("partner_prefill", None)
    if prefill:
        extracted["client_org"]     = prefill.get("org", extracted.get("client_org", ""))
        extracted["client_contact"] = prefill.get("contact", extracted.get("client_contact", ""))
        extracted["client_phone"]   = prefill.get("phone", extracted.get("client_phone", ""))
        extracted["client_address"] = prefill.get("address", extracted.get("client_address", ""))
        extracted["client_email"]   = prefill.get("email", extracted.get("client_email", ""))

    # Merge course prefill (service type, inclusions, location, weather, insurance)
    course = context.user_data.pop("course_prefill", None)
    if course:
        extracted["service_type"] = course["service_type"]
        extracted["inclusions"]   = course["inclusions"]
        if course.get("service_details") and not extracted.get("service_details"):
            extracted["service_details"] = course["service_details"]
        if not extracted.get("location"):
            extracted["location"] = course["location"]
        extracted["_weather_type"]   = course["weather_type"]
        extracted["_show_insurance"] = course["show_insurance"]

    if not extracted.get("client_org"):
        await msg.edit_text(
            "⚠️ 未能識別客戶資料，請確保包含機構/客戶名稱後重新輸入。"
        )
        return NEW_ORDER_COLLECTING

    import uuid
    temp_id = str(uuid.uuid4())[:8]
    _pending_orders[user_id] = {"temp_id": temp_id, "data": extracted}

    summary = format_order_summary(extracted)
    await msg.edit_text(
        f"{summary}\n\n請確認以上資料是否正確？",
        parse_mode="Markdown",
        reply_markup=edit_order_keyboard(temp_id),
    )
    return NEW_ORDER_CONFIRMING


async def confirm_order_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_allowed(update.effective_user.id):
        await update.message.reply_text(_access_denied_msg())
        return ConversationHandler.END

    text = update.message.text.strip()
    user_id = update.effective_user.id

    if text.lower() in ("確認", "yes", "ok", "y", "是"):
        pending = _pending_orders.get(user_id, {})
        if not pending:
            await update.message.reply_text("⚠️ 找不到待確認訂單，請重新輸入 /new。")
            return ConversationHandler.END
        return await _save_pending_order(update, context, user_id, pending["data"])

    # User typed a correction — re-extract and merge with existing data
    pending = _pending_orders.get(user_id, {})
    existing = pending.get("data", {}) if pending else {}
    temp_id = pending.get("temp_id", "") if pending else ""

    msg = await update.message.reply_text("⏳ 正在更新訂單資料...")
    try:
        correction = await extract_order_from_text(text)
    except Exception as e:
        logger.error(f"AI correction error: {e}")
        await msg.edit_text("❌ 分析資料時出錯，請重試。")
        return NEW_ORDER_CONFIRMING

    # Merge: non-empty correction fields override existing ones
    merged = dict(existing)
    for k, v in correction.items():
        if v not in (None, "", 0):
            merged[k] = v

    import uuid
    if not temp_id:
        temp_id = str(uuid.uuid4())[:8]
    _pending_orders[user_id] = {"temp_id": temp_id, "data": merged}

    summary = format_order_summary(merged)
    await msg.edit_text(
        f"{summary}\n\n資料已更新，請確認：",
        parse_mode="Markdown",
        reply_markup=edit_order_keyboard(temp_id),
    )
    return NEW_ORDER_CONFIRMING


async def _save_pending_order(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int, order_data: dict):
    msg = await update.message.reply_text("💾 正在儲存訂單...")

    if order_data.get("activity_date") and order_data.get("time_start") and order_data.get("time_end"):
        try:
            conflict = check_conflicts(
                order_data["activity_date"],
                order_data["time_start"],
                order_data["time_end"],
                int(order_data.get("boat_count", 0) or 0),
            )
            if conflict["has_conflict"]:
                await msg.edit_text(
                    f"⚠️ 時間衝突警告！\n"
                    f"該時段總龍舟數：{conflict['total_boats']}艘（上限 {conflict['max_boats']}艘）\n"
                    f"衝突訂單：{', '.join(o.get('doc_number','') for o in conflict['conflicting_orders'])}\n\n"
                    f"仍繼續儲存訂單嗎？（已儲存，請留意）"
                )
        except Exception as e:
            logger.warning(f"Conflict check error: {e}")

    try:
        saved = create_order(order_data)
    except Exception as e:
        logger.error(f"Save order error: {e}")
        await msg.edit_text(f"❌ 儲存失敗：{str(e)}")
        return ConversationHandler.END

    _pending_orders.pop(user_id, None)

    doc_number = saved.get("doc_number", "")
    await msg.edit_text(
        f"✅ 訂單已建立！\n\n"
        f"*訂單編號：* `{doc_number}`\n"
        f"*客戶：* {saved.get('client_org', '—')}\n"
        f"*狀態：* {STATUS_LABELS[STATUS_PENCIL]}\n\n"
        f"可使用以下操作：",
        parse_mode="Markdown",
        reply_markup=order_action_keyboard(doc_number),
    )
    return ConversationHandler.END


async def cancel_order_input_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    _pending_orders.pop(user_id, None)
    await update.message.reply_text("❌ 已取消新訂單輸入。")
    return ConversationHandler.END


async def status_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_allowed(update.effective_user.id):
        await update.message.reply_text(_access_denied_msg())
        return

    try:
        orders = get_all_active_orders()
    except Exception as e:
        await update.message.reply_text(f"❌ 讀取訂單失敗：{e}")
        return

    if not orders:
        await update.message.reply_text("📭 目前沒有進行中的訂單。")
        return

    lines = ["📋 *所有進行中訂單*\n"]
    for o in sorted(orders, key=lambda x: x.get("activity_date", "9999")):
        status_label = STATUS_LABELS.get(o.get("status", ""), o.get("status", ""))
        lines.append(
            f"• `{o.get('doc_number','')}` — {o.get('client_org','—')}\n"
            f"  📅 {o.get('activity_date','—')} {o.get('time_start','')}-{o.get('time_end','')}"
            f" ⛵{o.get('boat_count','—')} | {status_label} | @{o.get('handler','')}"
            f" | HK${float(o.get('total_amount',0)):,.0f}\n"
        )

    text = "\n".join(lines)
    if len(text) > 4096:
        text = text[:4050] + "\n...（更多訂單省略）"
    await update.message.reply_text(text, parse_mode="Markdown")


def _schedule_order_line(o: dict) -> str:
    status_label = STATUS_LABELS.get(o.get("status", ""), o.get("status", ""))
    time_str = o.get("time_start", "")
    if o.get("time_end"):
        time_str += f"–{o.get('time_end')}"
    boats = o.get("boat_count", "")
    boat_str = f" ⛵{boats}條" if boats else ""
    return (
        f"• {time_str} *{o.get('client_org', '—')}*"
        f"\n  {o.get('service_type', '')}{boat_str} ｜ {status_label}"
    )


async def schedule_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_allowed(update.effective_user.id):
        await update.message.reply_text(_access_denied_msg())
        return

    args = context.args
    today = date.today()

    # ── Step 1: No args → generate full HTML and send as Telegram document ──
    if not args:
        msg = await update.message.reply_text("⏳ 正在生成總時間表...")
        try:
            all_orders = get_all_orders_sorted()
            html = generate_schedule_html(all_orders)
        except Exception as e:
            await msg.edit_text(f"❌ 生成失敗：{e}")
            return

        import tempfile, os as _os
        tmp = tempfile.NamedTemporaryFile(suffix=".html", delete=False, mode="w", encoding="utf-8")
        tmp.write(html)
        tmp.close()
        try:
            with open(tmp.name, "rb") as f:
                await update.message.reply_document(
                    document=InputFile(f, filename="海泓龍舟_活動時間表.html"),
                    caption=f"📅 總時間表　共 {len(all_orders)} 個活動\n/schedule upload — 上傳至 Google Drive",
                )
            await msg.delete()
        finally:
            try:
                _os.unlink(tmp.name)
            except Exception:
                pass
        return

    # ── Step 2: "upload" → push HTML to Google Drive ──
    if args[0].lower() in ("upload", "上傳"):
        msg = await update.message.reply_text("⏳ 正在上傳時間表到 Google Drive...")
        try:
            all_orders = get_all_orders_sorted()
            html = generate_schedule_html(all_orders)
            link = upload_schedule_html(html, file_id=GOOGLE_DRIVE_SCHEDULE_FILE_ID)
        except Exception as e:
            await msg.edit_text(
                f"❌ 上傳失敗：`{e}`\n\n"
                "📌 *Drive 上傳設定步驟：*\n"
                "1. 在你的 Google Drive 新建一個 HTML 檔案（任意內容）\n"
                "2. 右鍵 → 共用 → 加入 `hywind-bot-service@hywind-bot.iam.gserviceaccount.com`（編輯者）\n"
                "3. 複製該檔案網址中的 File ID（/d/ 後面的長串）\n"
                "4. 在 .env 加入：`GOOGLE_DRIVE_SCHEDULE_FILE_ID=<file_id>`\n"
                "5. 重啟 Bot",
                parse_mode="Markdown",
            )
            return
        await msg.edit_text(
            f"☁️ 時間表已上傳 Google Drive！共 {len(all_orders)} 個活動。\n\n"
            f"[點擊查看時間表]({link})",
            parse_mode="Markdown",
            disable_web_page_preview=False,
        )
        return

    arg = args[0]

    # 2-digit month shorthand e.g. "06"
    if len(arg) == 2 and arg.isdigit():
        arg = f"{today.year}-{int(arg):02d}"

    # ── Daily view ──
    if len(arg) == 10 and arg.count("-") == 2:
        try:
            datetime.strptime(arg, "%Y-%m-%d")
        except ValueError:
            await update.message.reply_text("❌ 日期格式錯誤，請用 YYYY-MM-DD。")
            return
        msg = await update.message.reply_text(f"⏳ 正在查詢 {arg}...")
        orders = get_orders_by_date(arg)
        if not orders:
            await msg.edit_text(f"📭 {arg} 沒有活動。")
            return
        lines = [f"📅 *{arg} 活動清單*\n"]
        for o in orders:
            lines.append(_schedule_order_line(o))
        await msg.edit_text("\n".join(lines), parse_mode="Markdown")
        return

    # ── Monthly view ──
    if len(arg) == 7 and arg.count("-") == 1:
        try:
            year, month = int(arg.split("-")[0]), int(arg.split("-")[1])
        except ValueError:
            await update.message.reply_text("❌ 月份格式錯誤，請用 YYYY-MM。")
            return
        msg = await update.message.reply_text(f"⏳ 正在查詢 {arg}...")
        orders = get_orders_by_month(year, month)
        if not orders:
            await msg.edit_text(f"📭 {arg} 沒有活動。")
            return
        orders_sorted = sorted(orders, key=lambda x: (x.get("activity_date", ""), x.get("time_start", "")))
        lines = [f"📅 *{year}年{month:02d}月 活動清單*（共 {len(orders)} 個）\n"]
        cur_date = ""
        for o in orders_sorted:
            d = o.get("activity_date", "")
            if d != cur_date:
                cur_date = d
                lines.append(f"\n📆 {d}")
            lines.append(_schedule_order_line(o))
        text = "\n".join(lines)
        if len(text) > 4096:
            text = text[:4050] + "\n...（更多省略）"
        await msg.edit_text(text, parse_mode="Markdown")
        return

    await update.message.reply_text(
        "用法：\n"
        "/schedule — 生成總時間表 HTML（發送至此對話）\n"
        "/schedule upload — 上傳總時間表至 Google Drive\n"
        "/schedule 2026-06 — 查看指定月份活動\n"
        "/schedule 06 — 查看本年度指定月份\n"
        "/schedule 2026-06-15 — 查看指定日期活動"
    )


async def quote_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_allowed(update.effective_user.id):
        await update.message.reply_text(_access_denied_msg())
        return

    args = context.args
    if not args:
        orders = get_all_active_orders()
        if not orders:
            await update.message.reply_text("📭 目前沒有進行中的訂單。")
            return
        await update.message.reply_text(
            "📄 請選擇要生成報價單的訂單：",
            reply_markup=order_picker_keyboard(orders, "quote"),
        )
        return

    identifier = " ".join(args)
    await _send_document_pdf(update, context, identifier, "quotation", None)


async def invoice_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_allowed(update.effective_user.id):
        await update.message.reply_text(_access_denied_msg())
        return

    args = context.args
    if not args:
        orders = get_all_active_orders()
        if not orders:
            await update.message.reply_text("📭 目前沒有進行中的訂單。")
            return
        await update.message.reply_text(
            "🧾 請選擇要生成發票的訂單：",
            reply_markup=order_picker_keyboard(orders, "invoice"),
        )
        return

    doc_number = args[0] if args[0].startswith("#") else "#" + args[0]
    invoice_type = args[1].lower() if len(args) > 1 else "deposit"
    if invoice_type not in ("deposit", "balance", "full"):
        await update.message.reply_text("❌ 發票類型必須是 deposit、balance 或 full。")
        return

    await _send_document_pdf(update, context, doc_number, "invoice", invoice_type)


async def receipt_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_allowed(update.effective_user.id):
        await update.message.reply_text(_access_denied_msg())
        return

    args = context.args
    if not args:
        orders = get_all_active_orders()
        if not orders:
            await update.message.reply_text("📭 目前沒有進行中的訂單。")
            return
        await update.message.reply_text(
            "✉️ 請選擇要生成收據的訂單：",
            reply_markup=order_picker_keyboard(orders, "receipt"),
        )
        return

    doc_number = args[0] if args[0].startswith("#") else "#" + args[0]
    await _send_document_pdf(update, context, doc_number, "receipt", None)


async def _send_document_pdf(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    identifier: str,
    doc_type: str,
    invoice_type: str,
):
    msg = await update.message.reply_text("⏳ 正在生成 PDF...")

    try:
        if identifier.startswith("#"):
            order = get_order(identifier)
        else:
            order = get_order_by_client(identifier)
            if not order:
                order = get_order(identifier)

        if not order:
            await msg.edit_text(f"❌ 找不到訂單：{identifier}")
            return

        doc_number = order.get("doc_number", "")

        if doc_type == "quotation":
            pdf_path = generate_quotation(order)
            drive_type = "QT"
            caption = f"📄 報價單 {doc_number}"
        elif doc_type == "invoice":
            pdf_path = generate_invoice(order, invoice_type)
            drive_type = "INV"
            type_label = {"deposit": "訂金", "balance": "尾款", "full": "全數"}.get(invoice_type, "")
            caption = f"🧾 {type_label}發票 {doc_number}"
            update_order_status(doc_number, STATUS_CONFIRMED)
        else:
            payments = get_payments_for_order(doc_number)
            payment_info = payments[-1] if payments else {}
            pdf_path = generate_receipt(order, payment_info)
            drive_type = "RC"
            caption = f"✉️ 收據 {doc_number}"
            mark_receipt_sent(doc_number)

    except Exception as e:
        logger.error(f"PDF generation error: {e}", exc_info=True)
        await msg.edit_text(f"❌ 生成 PDF 失敗：{e}")
        return

    try:
        filename = os.path.basename(pdf_path)
        with open(pdf_path, "rb") as f:
            await update.message.reply_document(
                document=InputFile(f, filename=filename),
                caption=caption,
            )
        await msg.delete()

        try:
            link = upload_pdf(pdf_path, filename, drive_type)
            if link:
                await update.message.reply_text(
                    f"☁️ 已上傳 Google Drive：[查看文件]({link})",
                    parse_mode="Markdown",
                    disable_web_page_preview=True,
                )
        except Exception as e:
            logger.warning(f"Drive upload error: {e}")

    except Exception as e:
        await msg.edit_text(f"❌ 傳送 PDF 失敗：{e}")
    finally:
        try:
            os.unlink(pdf_path)
        except Exception:
            pass


async def payment_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_allowed(update.effective_user.id):
        await update.message.reply_text(_access_denied_msg())
        return

    args = context.args
    if not args:
        orders = get_all_active_orders()
        if not orders:
            await update.message.reply_text("📭 目前沒有進行中的訂單。")
            return
        await update.message.reply_text(
            "💰 請選擇要記錄付款的訂單：",
            reply_markup=order_picker_keyboard(orders, "payment"),
        )
        return

    if len(args) < 2:
        await update.message.reply_text("用法：/payment 訂單號 金額 [訂金|尾款|全數]")
        return

    doc_number = args[0]
    if not doc_number.startswith("#"):
        doc_number = "#" + doc_number

    try:
        amount = float(args[1].replace(",", "").replace("$", "").replace("HK", ""))
    except ValueError:
        await update.message.reply_text("❌ 金額格式錯誤，請輸入數字。")
        return

    payment_type = args[2] if len(args) > 2 else "全數"
    if payment_type not in ("訂金", "尾款", "全數"):
        await update.message.reply_text("❌ 付款類型必須是「訂金」「尾款」或「全數」。")
        return

    try:
        result = record_payment(doc_number, payment_type, amount)
        order = get_order(doc_number)
        new_status = order.get("status", "") if order else ""
        status_label = STATUS_LABELS.get(new_status, new_status)

        await update.message.reply_text(
            f"✅ 付款已記錄！\n\n"
            f"*訂單：* `{doc_number}`\n"
            f"*付款類型：* {payment_type}\n"
            f"*金額：* HK${amount:,.0f}\n"
            f"*日期：* {result['date']}\n"
            f"*訂單狀態：* {status_label}",
            parse_mode="Markdown",
        )
    except Exception as e:
        await update.message.reply_text(f"❌ 記錄付款失敗：{e}")


async def reschedule_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_allowed(update.effective_user.id):
        await update.message.reply_text(_access_denied_msg())
        return

    args = context.args
    if len(args) < 2:
        await update.message.reply_text("用法：/reschedule 訂單號 新日期(YYYY-MM-DD) [新開始時間 新結束時間]")
        return

    doc_number = args[0]
    if not doc_number.startswith("#"):
        doc_number = "#" + doc_number

    new_date = args[1]
    try:
        datetime.strptime(new_date, "%Y-%m-%d")
    except ValueError:
        await update.message.reply_text("❌ 日期格式錯誤，請用 YYYY-MM-DD。")
        return

    fields = {"activity_date": new_date}
    if len(args) >= 4:
        fields["time_start"] = args[2]
        fields["time_end"] = args[3]

    try:
        order = get_order(doc_number)
        if not order:
            await update.message.reply_text(f"❌ 找不到訂單：{doc_number}")
            return

        ok = update_order_fields(doc_number, fields)
        if not ok:
            await update.message.reply_text(f"❌ 更新失敗，找不到訂單 {doc_number}。")
            return

        time_note = f"，時間：{args[2]}–{args[3]}" if len(args) >= 4 else ""
        await update.message.reply_text(
            f"✅ 訂單 `{doc_number}` 已改期至 {new_date}{time_note}。",
            parse_mode="Markdown",
        )
    except Exception as e:
        await update.message.reply_text(f"❌ 改期失敗：{e}")


async def cancel_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_allowed(update.effective_user.id):
        await update.message.reply_text(_access_denied_msg())
        return

    args = context.args
    if not args:
        orders = get_all_active_orders()
        if not orders:
            await update.message.reply_text("📭 目前沒有進行中的訂單。")
            return
        await update.message.reply_text(
            "🚫 請選擇要取消的訂單：",
            reply_markup=order_picker_keyboard(orders, "cancel"),
        )
        return

    doc_number = args[0]
    if not doc_number.startswith("#"):
        doc_number = "#" + doc_number

    try:
        order = get_order(doc_number)
        if not order:
            await update.message.reply_text(f"❌ 找不到訂單：{doc_number}")
            return
        await update.message.reply_text(
            f"⚠️ 確認取消訂單 `{doc_number}` — {order.get('client_org', '')}？",
            parse_mode="Markdown",
            reply_markup=cancel_confirm_keyboard(doc_number),
        )
    except Exception as e:
        await update.message.reply_text(f"❌ 操作失敗：{e}")


async def report_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_owner(update.effective_user.id):
        await update.message.reply_text("⛔ 此功能僅限管理人員使用。")
        return

    args = context.args
    use_ytd = not args

    if use_ytd:
        msg = await update.message.reply_text("⏳ 正在生成本財政年度 (YTD) 報告...")
        try:
            report = get_ytd_report()
        except Exception as e:
            await msg.edit_text(f"❌ 生成報告失敗：{e}")
            return
        fy = report["fy_start"]
        period_label = f"{fy}年4月1日 – {report['end_date']}"
        title = f"📊 *{fy}/{fy+1} 財政年度 YTD 報告*"
    else:
        year = date.today().year
        quarter = None
        q_str = args[0].upper().replace("Q", "")
        try:
            quarter = int(q_str)
        except ValueError:
            pass
        if len(args) >= 2:
            try:
                year = int(args[1])
            except ValueError:
                pass
        if quarter not in (1, 2, 3, 4):
            await update.message.reply_text("❌ 季度必須是 Q1、Q2、Q3 或 Q4。")
            return
        msg = await update.message.reply_text(f"⏳ 正在生成 {year} Q{quarter} 報告...")
        try:
            report = get_quarterly_report(year, quarter)
        except Exception as e:
            await msg.edit_text(f"❌ 生成報告失敗：{e}")
            return
        month_names = {1: "1-3月", 2: "4-6月", 3: "7-9月", 4: "10-12月"}
        period_label = f"{year}年 {month_names[quarter]}"
        title = f"📊 *{year} 第{quarter}季度財務報告*"

    overhead_lines = ""
    if report.get("overhead_by_category"):
        for cat, amt in sorted(report["overhead_by_category"].items()):
            if amt:
                overhead_lines += f"  • {cat}：HK${amt:,.0f}\n"

    text = (
        f"{title}\n"
        f"*期間：* {period_label}\n\n"
        f"*訂單數量：* {report['order_count']}\n"
        f"*已付款訂單：* {report['paid_count']}\n\n"
        f"*預計總收入：* HK${report['projected_revenue']:,.0f}\n"
        f"*實際已收款：* HK${report['total_revenue']:,.0f}\n"
        f"*活動成本（預算）：* HK${report['total_cost']:,.0f}\n"
        f"*毛利（以實收計）：* HK${report['gross_profit']:,.0f}\n\n"
        f"*攤分成本：* HK${report['overhead']:,.0f}\n"
    )
    if overhead_lines:
        text += overhead_lines
    text += f"*淨利潤：* HK${report['net_profit']:,.0f}\n"

    if report["orders"]:
        text += "\n*訂單列表：*\n"
        for o in report["orders"][:15]:
            sl = STATUS_LABELS.get(o.get("status", ""), "")
            text += (
                f"• `{o.get('doc_number','')}` {o.get('client_org','—')} "
                f"HK${float(o.get('total_amount',0)):,.0f} [{sl}]\n"
            )
        if len(report["orders"]) > 15:
            text += f"...及另 {len(report['orders'])-15} 個訂單\n"

    await msg.edit_text(text, parse_mode="Markdown")


async def natural_language_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_allowed(update.effective_user.id):
        return

    text = update.message.text.strip()

    # Handle manual amount input during payment flow
    pending = context.user_data.get("pending_payment")
    if pending and pending.get("state") == "waiting_input":
        try:
            cleaned = text.replace(",", "").replace("$", "").replace("HK", "").replace("hk", "").strip()
            amount = float(cleaned)
            if amount > 0:
                dn = pending["dn"]
                order = get_order(dn)
                if not order:
                    await update.message.reply_text(f"❌ 找不到訂單：{dn}")
                    context.user_data.pop("pending_payment", None)
                    return
                deposit = float(order.get("deposit_amount", 0) or 0)
                balance = float(order.get("balance_amount", 0) or 0)
                total = float(order.get("total_amount", 0) or 0)
                context.user_data["pending_payment"]["state"] = "waiting_type"
                context.user_data["pending_payment"]["detected_amount"] = amount
                await update.message.reply_text(
                    f"💰 金額：*HK${amount:,.0f}*\n\n"
                    f"*訂單：* `{dn}` — {order.get('client_org', '')}\n"
                    f"訂金 HK${deposit:,.0f} ｜ 尾款 HK${balance:,.0f} ｜ 全數 HK${total:,.0f}\n\n"
                    "請選擇此筆付款類型：",
                    parse_mode="Markdown",
                    reply_markup=payment_confirm_keyboard(dn, amount),
                )
                return
        except ValueError:
            pass

    lower = text.lower()

    new_order_triggers = ["新單", "new order", "新訂單", "開單", "new client"]
    if any(t in lower for t in new_order_triggers):
        return await _process_order_text(update, context, text)

    payment_triggers = ["收到款", "付咗", "付了款", "已付款", "收款", "payment received"]
    if any(t in lower for t in payment_triggers):
        await update.message.reply_text(
            "💰 請使用指令記錄付款：\n`/payment 訂單號 金額 訂金|尾款|全數`",
            parse_mode="Markdown",
        )
        return

    try:
        orders = get_all_active_orders()
        context_str = "\n".join(
            f"{o.get('doc_number','')} | {o.get('client_org','')} | "
            f"{o.get('activity_date','')} | {o.get('status','')} | HK${o.get('total_amount','')}"
            for o in orders[:20]
        )
        answer = await answer_order_question(text, context_str)
        await update.message.reply_text(answer)
    except Exception as e:
        logger.error(f"NL handler error: {e}")
        await update.message.reply_text("⚠️ 請輸入指令，或說「新單」開始建立新訂單。")


async def callback_handler_func(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if not _is_allowed(query.from_user.id):
        await query.edit_message_text(_access_denied_msg())
        return

    data = query.data

    if data == "noop":
        return

    # ── Fixed partner selection flow ────────────────────────────
    if data == "new_partner_list":
        await query.edit_message_text(
            "👥 請選擇固定合作夥伴：",
            reply_markup=partner_picker_keyboard(),
        )
        return

    if data == "new_custom":
        await query.edit_message_text(
            "✍️ 新客戶 — 請選擇課程類別：",
            reply_markup=course_type_keyboard(),
        )
        return

    if data == "new_order_back":
        await query.edit_message_text(
            "📝 新訂單 — 請選擇客戶類型：",
            reply_markup=new_order_type_keyboard(),
        )
        return

    if data.startswith("pick_partner:"):
        idx = int(data.split(":")[1])
        if idx >= len(FIXED_PARTNERS):
            await query.edit_message_text("❌ 找不到此合作夥伴。")
            return
        p = FIXED_PARTNERS[idx]
        context.user_data["partner_prefill"] = p
        await query.edit_message_text(
            f"✅ 已選：*{p['org']}*（{p['contact']}）\n\n"
            "請選擇課程類別：",
            parse_mode="Markdown",
            reply_markup=course_type_keyboard(),
        )
        return

    if data.startswith("pick_course:"):
        course_key = data.split(":", 1)[1]
        ct = COURSE_TYPES.get(course_key)
        if not ct:
            await query.edit_message_text("❌ 找不到此課程類別。")
            return
        context.user_data["course_prefill"] = {
            "service_type":    course_key,
            "inclusions":      ct["inclusions"],
            "service_details": ct["service_details"],
            "location":        ct["default_location"],
            "weather_type":    ct["weather_type"],
            "show_insurance":  ct["show_insurance"],
        }
        partner = context.user_data.get("partner_prefill")
        if partner:
            prompt = (
                f"✅ *{partner['org']}* × *{course_key}*\n\n"
                "請輸入活動詳情：\n"
                "• 活動日期（例：2026年7月6日 或 6/7/2026）\n"
                "• 時間（例：09:00-11:00）\n"
                "• 龍舟數目\n"
                "• 費用／總計（HKD）\n"
                "• 地點（留空用預設場地）\n\n"
                "_可一行輸入，例如：7/7/2026 09:00-11:00 2條 $6800_"
            )
        else:
            prompt = (
                f"✅ 課程：*{course_key}*\n\n"
                "請輸入訂單資料：\n"
                "• 客戶機構名稱、聯絡人、電話\n"
                "• 活動日期、時間、龍舟數目\n"
                "• 費用／總計\n"
                "• 地點（留空用預設場地）\n\n"
                "_可一次過輸入所有資料_"
            )
        await query.edit_message_text(prompt, parse_mode="Markdown")
        return
    # ────────────────────────────────────────────────────────────

    if data == "cancel_order":
        user_id = query.from_user.id
        _pending_orders.pop(user_id, None)
        await query.edit_message_text("❌ 已取消建立訂單。")
        return

    if data.startswith("confirm_order:"):
        temp_id = data.split(":", 1)[1]
        user_id = query.from_user.id
        pending = _pending_orders.get(user_id)

        if not pending or pending.get("temp_id") != temp_id:
            await query.edit_message_text("⚠️ 訂單已過期，請重新輸入 /new。")
            return

        order_data = pending["data"]
        await query.edit_message_text("💾 正在儲存訂單...")

        conflict_warning = ""
        if order_data.get("activity_date") and order_data.get("time_start") and order_data.get("time_end"):
            try:
                conflict = check_conflicts(
                    order_data["activity_date"],
                    order_data["time_start"],
                    order_data["time_end"],
                    int(order_data.get("boat_count", 0) or 0),
                )
                if conflict["has_conflict"]:
                    conflict_warning = (
                        f"\n\n⚠️ 時間衝突警告！總龍舟數：{conflict['total_boats']}艘"
                        f"（上限 {conflict['max_boats']}艘）"
                    )
            except Exception as e:
                logger.warning(f"Conflict check error: {e}")

        try:
            saved = create_order(order_data)
        except Exception as e:
            logger.error(f"Save order error: {e}")
            await query.edit_message_text(f"❌ 儲存失敗：{str(e)}")
            return

        _pending_orders.pop(user_id, None)
        doc_number = saved.get("doc_number", "")
        await query.edit_message_text(
            f"✅ 訂單已建立！{conflict_warning}\n\n"
            f"*訂單編號：* `{doc_number}`\n"
            f"*客戶：* {saved.get('client_org', '—')}\n"
            f"*狀態：* {STATUS_LABELS[STATUS_PENCIL]}\n\n"
            f"可使用以下操作：",
            parse_mode="Markdown",
            reply_markup=order_action_keyboard(doc_number),
        )
        return

    if data.startswith("edit_order:"):
        await query.edit_message_text(
            query.message.text + "\n\n✏️ 請直接輸入補充或修改的資料：",
            reply_markup=None,
        )
        return

    if data.startswith("gen_quote:"):
        dn = "#" + data.split(":", 1)[1]
        await _send_pdf_from_callback(query, context, dn, "quotation", None)
        return

    if data.startswith("gen_inv_dep:"):
        dn = "#" + data.split(":", 1)[1]
        await _send_pdf_from_callback(query, context, dn, "invoice", "deposit")
        return

    if data.startswith("gen_inv_bal:"):
        dn = "#" + data.split(":", 1)[1]
        await _send_pdf_from_callback(query, context, dn, "invoice", "balance")
        return

    if data.startswith("gen_inv_full:"):
        dn = "#" + data.split(":", 1)[1]
        await _send_pdf_from_callback(query, context, dn, "invoice", "full")
        return

    if data.startswith("gen_receipt:"):
        dn = "#" + data.split(":", 1)[1]
        await _send_pdf_from_callback(query, context, dn, "receipt", None)
        return

    if data.startswith("record_pay:"):
        dn = "#" + data.split(":", 1)[1]
        await query.edit_message_text(
            f"💰 記錄付款，請使用：\n`/payment {dn} 金額 訂金|尾款|全數`",
            parse_mode="Markdown",
        )
        return

    if data.startswith("cancel_doc:"):
        dn = "#" + data.split(":", 1)[1]
        try:
            order = get_order(dn)
            if not order:
                await query.edit_message_text(f"❌ 找不到訂單：{dn}")
                return
            await query.edit_message_text(
                f"⚠️ 確認取消訂單 `{dn}` — {order.get('client_org', '')}？",
                parse_mode="Markdown",
                reply_markup=cancel_confirm_keyboard(dn),
            )
        except Exception as e:
            await query.edit_message_text(f"❌ 操作失敗：{e}")
        return

    if data.startswith("confirm_cancel:"):
        dn = "#" + data.split(":", 1)[1]
        try:
            update_order_status(dn, STATUS_CANCELLED)
            await query.edit_message_text(
                f"🚫 訂單 `{dn}` 已取消。",
                parse_mode="Markdown",
            )
        except Exception as e:
            await query.edit_message_text(f"❌ 取消失敗：{e}")
        return

    if data.startswith("pay_type:"):
        parts = data.split(":")
        dn = "#" + parts[1]
        pay_type = parts[2] if len(parts) > 2 else "全數"
        await query.edit_message_text(
            f"請輸入付款金額：\n`/payment {dn} [金額] {pay_type}`",
            parse_mode="Markdown",
        )
        return

    if data.startswith("inv_type:"):
        parts = data.split(":")
        dn = "#" + parts[1]
        inv_type = parts[2] if len(parts) > 2 else "deposit"
        await _send_pdf_from_callback(query, context, dn, "invoice", inv_type)
        return

    if data == "pay_cancel":
        context.user_data.pop("pending_payment", None)
        await query.edit_message_text("❌ 已取消付款記錄。")
        return

    if data.startswith("pay_manual:"):
        dn = "#" + data.split(":", 1)[1]
        context.user_data["pending_payment"] = {"dn": dn, "state": "waiting_input"}
        await query.edit_message_text(
            f"💰 訂單 `{dn}`\n\n請輸入金額（數字）：",
            parse_mode="Markdown",
        )
        return

    if data.startswith("pay_confirm:"):
        parts = data.split(":")
        dn = "#" + parts[1]
        amount = float(parts[2])
        pay_type = parts[3]
        try:
            result = record_payment(dn, pay_type, amount)
            order = get_order(dn)
            status_label = STATUS_LABELS.get(order.get("status", ""), "") if order else ""
            context.user_data.pop("pending_payment", None)
            await query.edit_message_text(
                f"✅ 付款已記錄！\n\n"
                f"*訂單：* `{dn}`\n"
                f"*付款類型：* {pay_type}\n"
                f"*金額：* HK${amount:,.0f}\n"
                f"*日期：* {result['date']}\n"
                f"*訂單狀態：* {status_label}",
                parse_mode="Markdown",
            )
        except Exception as e:
            await query.edit_message_text(f"❌ 記錄失敗：{e}")
        return

    if data.startswith("sel:"):
        parts = data.split(":", 2)
        action = parts[1]
        dn = "#" + parts[2]

        if action == "quote":
            await _send_pdf_from_callback(query, context, dn, "quotation", None)
        elif action == "invoice":
            await query.edit_message_text(
                f"🧾 {dn} — 請選擇發票類型：",
                reply_markup=invoice_type_keyboard(dn),
            )
        elif action == "receipt":
            await _send_pdf_from_callback(query, context, dn, "receipt", None)
        elif action == "payment":
            context.user_data["pending_payment"] = {"dn": dn, "state": "waiting_input"}
            await query.edit_message_text(
                f"💰 訂單 `{dn}`\n\n"
                "請上傳入數紙或支票圖像，\n或直接輸入金額（數字）：",
                parse_mode="Markdown",
            )
        elif action == "cancel":
            try:
                order = get_order(dn)
                if not order:
                    await query.edit_message_text(f"❌ 找不到訂單：{dn}")
                    return
                await query.edit_message_text(
                    f"⚠️ 確認取消訂單 `{dn}` — {order.get('client_org', '')}？",
                    parse_mode="Markdown",
                    reply_markup=cancel_confirm_keyboard(dn),
                )
            except Exception as e:
                await query.edit_message_text(f"❌ 操作失敗：{e}")
        return


async def _send_pdf_from_callback(query, context, doc_number: str, doc_type: str, invoice_type: str):
    await query.edit_message_text(f"⏳ 正在生成 PDF...")

    try:
        order = get_order(doc_number)
        if not order:
            await query.edit_message_text(f"❌ 找不到訂單：{doc_number}")
            return

        if doc_type == "quotation":
            pdf_path = generate_quotation(order)
            drive_type = "QT"
            caption = f"📄 報價單 {doc_number}"
        elif doc_type == "invoice":
            pdf_path = generate_invoice(order, invoice_type)
            drive_type = "INV"
            type_label = {"deposit": "訂金", "balance": "尾款", "full": "全數"}.get(invoice_type, "")
            caption = f"🧾 {type_label}發票 {doc_number}"
            update_order_status(doc_number, STATUS_CONFIRMED)
        else:
            payments = get_payments_for_order(doc_number)
            payment_info = payments[-1] if payments else {}
            pdf_path = generate_receipt(order, payment_info)
            drive_type = "RC"
            caption = f"✉️ 收據 {doc_number}"
            mark_receipt_sent(doc_number)

    except Exception as e:
        logger.error(f"PDF callback error: {e}", exc_info=True)
        await query.edit_message_text(f"❌ 生成 PDF 失敗：{e}")
        return

    try:
        filename = os.path.basename(pdf_path)
        await query.edit_message_text(f"✅ PDF 已生成，正在傳送...")
        with open(pdf_path, "rb") as f:
            await query.message.reply_document(
                document=InputFile(f, filename=filename),
                caption=caption,
            )

        try:
            link = upload_pdf(pdf_path, filename, drive_type)
            if link:
                await query.message.reply_text(
                    f"☁️ 已上傳 Google Drive：[查看文件]({link})",
                    parse_mode="Markdown",
                    disable_web_page_preview=True,
                )
        except Exception as e:
            logger.warning(f"Drive upload error: {e}")
            await query.message.reply_text(
                f"⚠️ PDF 已生成但未能上傳 Google Drive：\n`{e}`\n\n"
                f"請確認已將 Service Account 加為 Drive 資料夾的編輯者。",
                parse_mode="Markdown",
            )

    except Exception as e:
        await query.edit_message_text(f"❌ 傳送 PDF 失敗：{e}")
    finally:
        try:
            os.unlink(pdf_path)
        except Exception:
            pass


callback_handler = CallbackQueryHandler(callback_handler_func)
