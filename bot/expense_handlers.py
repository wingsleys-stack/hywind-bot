import json
import logging
import os
import re
import tempfile
import uuid
from datetime import date, datetime

from openai import AsyncOpenAI
from telegram import Update
from telegram.ext import ContextTypes

from config import (
    ALLOWED_TELEGRAM_USER_IDS,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    GEMINI_VISION_MODEL,
    EXPENSE_CATEGORIES,
    GOOGLE_SHEETS_ID,
)
from bot.keyboards import (
    confirm_expense_keyboard,
    expense_category_keyboard,
    expense_payer_keyboard,
    expense_type_keyboard,
    reimbursement_keyboard,
)
from services.expense_service import (
    add_expense,
    get_expense_summary,
    get_expenses,
    get_pending_reimbursements,
    mark_reimbursed,
    update_expense_field,
)
from services.drive_service import upload_expense_receipt

logger = logging.getLogger(__name__)

# ── Conversation states ──────────────────────────────────────────────────────
# Use values 10-13 to avoid conflict with existing states 1 and 2.
EXPENSE_WAITING_DETAILS = 10
EXPENSE_WAITING_CATEGORY = 11
EXPENSE_WAITING_TYPE = 12
EXPENSE_CONFIRMING = 13

# ── In-memory store for pending expense data (keyed by user_id) ─────────────
_pending_expenses: dict[int, dict] = {}

# ── Gemini client (via OpenAI-compatible endpoint) ───────────────────────────
_ai_client = AsyncOpenAI(
    api_key=GEMINI_API_KEY,
    base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
)


# ── Helpers ──────────────────────────────────────────────────────────────────

def _is_allowed(user_id: int) -> bool:
    if not ALLOWED_TELEGRAM_USER_IDS:
        return True
    return user_id in ALLOWED_TELEGRAM_USER_IDS


def _access_denied_msg() -> str:
    return "⛔ 你沒有使用此機器人的權限。"


def _parse_amount(raw) -> float:
    """Parse a raw amount value to float, stripping currency symbols."""
    try:
        cleaned = str(raw).replace(",", "").replace("$", "").replace("HK", "").strip()
        return float(cleaned)
    except (ValueError, TypeError):
        return 0.0


def _format_hkd(amount: float) -> str:
    return f"HK${amount:,.0f}"


def _format_date_display(date_str: str) -> str:
    """Convert YYYY-MM-DD to 年月日 format for display."""
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d")
        return f"{d.year}年{d.month}月{d.day}日"
    except (ValueError, TypeError):
        return date_str or "未知日期"


def _build_pending_summary(pending: dict) -> str:
    """Build a human-readable summary of a pending expense."""
    amount = _parse_amount(pending.get("amount", 0))
    lines = [
        "📋 *支出摘要*\n",
        f"📅 日期：{_format_date_display(pending.get('date', ''))}",
        f"🏷️ 類別：{pending.get('category', '（未選擇）')}",
        f"📝 描述：{pending.get('description', '—')}",
        f"💰 金額：{_format_hkd(amount)}",
    ]
    if pending.get("expense_type"):
        lines.append(f"類型：{pending.get('expense_type')}")
    if pending.get("payer"):
        lines.append(f"付款人：{pending.get('payer')}")
    if pending.get("photo_path"):
        lines.append("📎 單據：已上傳（待儲存）")
    return "\n".join(lines)


async def _extract_expense_from_text(text: str) -> dict:
    today_str = date.today().strftime("%Y-%m-%d")
    categories_str = "、".join(EXPENSE_CATEGORIES)

    response = await _ai_client.chat.completions.create(
        model=GEMINI_MODEL,
        max_tokens=512,
        messages=[
            {
                "role": "system",
                "content": (
                    f"今天日期：{today_str}。"
                    "你是一個協助記錄支出的助手。"
                    "請從使用者輸入中提取支出資料，以JSON格式回覆。"
                    "若找不到明確日期，使用今天日期。"
                    "若金額帶有$符號或HK前綴，只返回數字。"
                    f"類別必須是以下之一（如能判斷）：{categories_str}。"
                    "若無法確定類別，category欄位留空字串。"
                    '只輸出JSON，格式：{"date":"YYYY-MM-DD","amount":數字,"description":"...","category":"..."}'
                ),
            },
            {"role": "user", "content": f"請提取以下支出資料：\n\n{text}"},
        ],
    )

    raw = response.choices[0].message.content.strip()
    json_match = re.search(r"\{.*?\}", raw, re.DOTALL)
    if json_match:
        try:
            return json.loads(json_match.group())
        except json.JSONDecodeError:
            pass
    return {}


async def _extract_expense_from_image(image_bytes: bytes, mime_type: str = "image/jpeg") -> dict:
    import base64
    today_str = date.today().strftime("%Y-%m-%d")
    image_b64 = base64.standard_b64encode(image_bytes).decode("utf-8")

    response = await _ai_client.chat.completions.create(
        model=GEMINI_VISION_MODEL,
        max_tokens=512,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime_type};base64,{image_b64}"},
                    },
                    {
                        "type": "text",
                        "text": (
                            f"今天日期：{today_str}。"
                            "這是一張收據/單據圖片。請提取："
                            "日期（格式YYYY-MM-DD）、金額（數字，HKD，不含符號）、描述（供應商或項目名稱）。"
                            "若找不到日期，使用今天日期。"
                            '只輸出JSON，格式：{"date":"YYYY-MM-DD","amount":數字,"description":"..."}'
                        ),
                    },
                ],
            }
        ],
    )

    raw = response.choices[0].message.content.strip()
    json_match = re.search(r"\{.*?\}", raw, re.DOTALL)
    if json_match:
        try:
            return json.loads(json_match.group())
        except json.JSONDecodeError:
            pass
    return {}


# ── Command handlers ──────────────────────────────────────────────────────────

async def expense_command_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/expense or /支出 — entry point for recording an expense."""
    if not _is_allowed(update.effective_user.id):
        await update.message.reply_text(_access_denied_msg())
        return

    await update.message.reply_text(
        "💰 *記錄支出*\n\n"
        "請上傳單據圖片，或直接輸入支出詳情\n"
        "（例如：倉租 $1800 6月）",
        parse_mode="Markdown",
    )


async def pending_reimbursements_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/reimbursements or /報銷 — show all pending reimbursements."""
    if not _is_allowed(update.effective_user.id):
        await update.message.reply_text(_access_denied_msg())
        return

    try:
        items = get_pending_reimbursements()
    except Exception as e:
        logger.error(f"Error fetching reimbursements: {e}")
        await update.message.reply_text(f"❌ 讀取待報銷記錄失敗：{e}")
        return

    if not items:
        await update.message.reply_text("✅ 目前沒有待報銷項目。")
        return

    # Group by payer
    by_payer: dict[str, list[dict]] = {}
    for item in items:
        payer = item.get("payer", "未知")
        by_payer.setdefault(payer, []).append(item)

    for payer, payer_items in by_payer.items():
        total = sum(_parse_amount(i.get("amount", 0)) for i in payer_items)
        lines = [f"💼 *{payer} 待報銷清單*（合計 {_format_hkd(total)}）\n"]
        for item in payer_items:
            amt = _parse_amount(item.get("amount", 0))
            lines.append(
                f"• `{item.get('expense_id', '')}` "
                f"{_format_date_display(item.get('date', ''))} "
                f"【{item.get('category', '')}】 "
                f"{item.get('description', '')} — {_format_hkd(amt)}"
            )

        text = "\n".join(lines)
        # Send each payer's block with a reimbursement keyboard on the last item
        last_id = payer_items[-1].get("expense_id", "")
        await update.message.reply_text(
            text,
            parse_mode="Markdown",
            reply_markup=reimbursement_keyboard(last_id) if last_id else None,
        )


# ── Photo handler ─────────────────────────────────────────────────────────────

async def expense_photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handles a photo sent by the user — attempts to extract expense data via Claude Vision."""
    if not _is_allowed(update.effective_user.id):
        await update.message.reply_text(_access_denied_msg())
        return

    user_id = update.effective_user.id
    msg = await update.message.reply_text("🔍 正在分析單據圖片...")

    # Download highest-resolution photo
    photo = update.message.photo[-1]
    tg_file = await photo.get_file()

    # Save to temp file
    ext = ".jpg"
    temp_path = os.path.join(tempfile.gettempdir(), f"exp_receipt_{user_id}_{uuid.uuid4().hex[:8]}{ext}")
    await tg_file.download_to_drive(temp_path)

    try:
        with open(temp_path, "rb") as f:
            image_bytes = f.read()

        extracted = await _extract_expense_from_image(image_bytes, mime_type="image/jpeg")
    except Exception as e:
        logger.error(f"Image extraction error: {e}")
        await msg.edit_text("❌ 分析圖片時出錯，請手動輸入支出詳情。")
        try:
            os.unlink(temp_path)
        except Exception:
            pass
        return

    temp_id = uuid.uuid4().hex[:8]
    pending = {
        "temp_id": temp_id,
        "date": extracted.get("date", date.today().strftime("%Y-%m-%d")),
        "amount": extracted.get("amount", ""),
        "description": extracted.get("description", ""),
        "category": "",
        "expense_type": "",
        "payer": "",
        "photo_path": temp_path,
        "recorded_by": str(update.effective_user.username or update.effective_user.id),
    }
    _pending_expenses[user_id] = pending

    amount_display = _format_hkd(_parse_amount(pending["amount"])) if pending["amount"] else "（未識別）"
    await msg.edit_text(
        f"✅ 已分析單據圖片！\n\n"
        f"📅 日期：{_format_date_display(pending['date'])}\n"
        f"💰 金額：{amount_display}\n"
        f"📝 描述：{pending['description'] or '（未識別）'}\n\n"
        "請選擇支出類別：",
        reply_markup=expense_category_keyboard(temp_id),
    )


# ── Text handler ──────────────────────────────────────────────────────────────

async def expense_text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handles free-text expense input (e.g. '倉租 $1800 6月')."""
    if not _is_allowed(update.effective_user.id):
        return

    user_id = update.effective_user.id
    text = update.message.text.strip()

    msg = await update.message.reply_text("⏳ 正在分析支出資料...")

    try:
        extracted = await _extract_expense_from_text(text)
    except Exception as e:
        logger.error(f"Text extraction error: {e}")
        await msg.edit_text("❌ 分析資料時出錯，請重試。")
        return

    if not extracted.get("amount") and not extracted.get("description"):
        await msg.edit_text(
            "⚠️ 未能識別支出資料。請輸入格式如：\n「倉租 $1800 6月」或「保險費 $2400 2026-06-15」"
        )
        return

    temp_id = uuid.uuid4().hex[:8]
    detected_category = extracted.get("category", "")
    # Validate detected category is in the allowed list
    if detected_category not in EXPENSE_CATEGORIES:
        detected_category = ""

    pending = {
        "temp_id": temp_id,
        "date": extracted.get("date", date.today().strftime("%Y-%m-%d")),
        "amount": extracted.get("amount", ""),
        "description": extracted.get("description", ""),
        "category": detected_category,
        "expense_type": "",
        "payer": "",
        "photo_path": None,
        "recorded_by": str(update.effective_user.username or update.effective_user.id),
    }
    _pending_expenses[user_id] = pending

    amount_display = _format_hkd(_parse_amount(pending["amount"])) if pending["amount"] else "（未識別）"
    summary_text = (
        f"📝 已分析支出資料：\n\n"
        f"📅 日期：{_format_date_display(pending['date'])}\n"
        f"💰 金額：{amount_display}\n"
        f"📝 描述：{pending['description'] or '—'}\n"
    )

    if detected_category:
        # Category was confidently detected — skip straight to type selection
        pending["category"] = detected_category
        summary_text += f"🏷️ 類別：{detected_category}（自動識別）\n\n請選擇支出類型："
        await msg.edit_text(
            summary_text,
            reply_markup=expense_type_keyboard(temp_id),
        )
    else:
        summary_text += "\n請選擇支出類別："
        await msg.edit_text(
            summary_text,
            reply_markup=expense_category_keyboard(temp_id),
        )


# ── Callback handler ──────────────────────────────────────────────────────────

async def expense_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handles all expense-related callback queries."""
    query = update.callback_query
    await query.answer()

    if not _is_allowed(query.from_user.id):
        await query.edit_message_text(_access_denied_msg())
        return

    data = query.data
    user_id = query.from_user.id

    # ── exp_cat:{temp_id}:{category} ─────────────────────────────────────────
    if data.startswith("exp_cat:"):
        parts = data.split(":", 2)
        if len(parts) < 3:
            return
        temp_id, category = parts[1], parts[2]

        pending = _pending_expenses.get(user_id)
        if not pending or pending.get("temp_id") != temp_id:
            await query.edit_message_text("⚠️ 支出記錄已過期，請重新輸入。")
            return

        pending["category"] = category
        await query.edit_message_text(
            f"{_build_pending_summary(pending)}\n\n請選擇支出類型：",
            parse_mode="Markdown",
            reply_markup=expense_type_keyboard(temp_id),
        )
        return

    # ── exp_type:{temp_id}:{type} ─────────────────────────────────────────────
    if data.startswith("exp_type:"):
        parts = data.split(":", 2)
        if len(parts) < 3:
            return
        temp_id, expense_type = parts[1], parts[2]

        pending = _pending_expenses.get(user_id)
        if not pending or pending.get("temp_id") != temp_id:
            await query.edit_message_text("⚠️ 支出記錄已過期，請重新輸入。")
            return

        pending["expense_type"] = expense_type

        if expense_type == "公司支出":
            # Payer is the company itself — go straight to confirm
            pending["payer"] = "公司"
            pending["reimbursed"] = "FALSE"
            await query.edit_message_text(
                f"{_build_pending_summary(pending)}\n\n請確認以下支出資料：",
                parse_mode="Markdown",
                reply_markup=confirm_expense_keyboard(temp_id),
            )
        else:
            # 報銷 — need to ask who paid
            pending["reimbursed"] = "FALSE"
            await query.edit_message_text(
                f"{_build_pending_summary(pending)}\n\n請選擇付款人：",
                parse_mode="Markdown",
                reply_markup=expense_payer_keyboard(temp_id),
            )
        return

    # ── exp_payer:{temp_id}:{payer} ───────────────────────────────────────────
    if data.startswith("exp_payer:"):
        parts = data.split(":", 2)
        if len(parts) < 3:
            return
        temp_id, payer = parts[1], parts[2]

        pending = _pending_expenses.get(user_id)
        if not pending or pending.get("temp_id") != temp_id:
            await query.edit_message_text("⚠️ 支出記錄已過期，請重新輸入。")
            return

        pending["payer"] = payer
        await query.edit_message_text(
            f"{_build_pending_summary(pending)}\n\n請確認以下支出資料：",
            parse_mode="Markdown",
            reply_markup=confirm_expense_keyboard(temp_id),
        )
        return

    # ── confirm_exp:{temp_id} ─────────────────────────────────────────────────
    if data.startswith("confirm_exp:"):
        temp_id = data.split(":", 1)[1]

        pending = _pending_expenses.get(user_id)
        if not pending or pending.get("temp_id") != temp_id:
            await query.edit_message_text("⚠️ 支出記錄已過期，請重新輸入。")
            return

        await query.edit_message_text("💾 正在儲存支出記錄...")

        photo_path = pending.pop("photo_path", None)
        # Remove internal tracking keys before saving
        pending.pop("temp_id", None)

        expense_id = None
        receipt_url = ""

        try:
            expense_id = add_expense(pending)
        except Exception as e:
            logger.error(f"Error saving expense: {e}")
            await query.edit_message_text(f"❌ 儲存支出失敗：{e}")
            # Clean up temp file if present
            if photo_path:
                try:
                    os.unlink(photo_path)
                except Exception:
                    pass
            _pending_expenses.pop(user_id, None)
            return

        # Upload receipt photo if present
        if photo_path:
            try:
                ext = os.path.splitext(photo_path)[1] or ".jpg"
                filename = f"{expense_id}{ext}"
                receipt_url = upload_expense_receipt(photo_path, filename)
                if receipt_url:
                    update_expense_field(expense_id, "receipt_url", receipt_url)
            except Exception as e:
                logger.warning(f"Receipt upload error: {e}")
            finally:
                try:
                    os.unlink(photo_path)
                except Exception:
                    pass

        _pending_expenses.pop(user_id, None)

        # Build success message
        amount = _parse_amount(pending.get("amount", 0))
        receipt_line = f"📎 單據：[已存檔]({receipt_url})" if receipt_url else ""

        sheet_url = f"https://docs.google.com/spreadsheets/d/{GOOGLE_SHEETS_ID}"
        success_text = (
            f"✅ 支出已記錄！\n\n"
            f"📋 `{expense_id}`\n"
            f"📅 {_format_date_display(pending.get('date', ''))}\n"
            f"🏷️ {pending.get('category', '')}\n"
            f"💰 {_format_hkd(amount)}\n"
            f"類型：{pending.get('expense_type', '')}\n"
        )
        if receipt_line:
            success_text += receipt_line + "\n"
        success_text += f"\n[查看所有支出]({sheet_url})"

        # If it's 報銷, show pending total for the payer
        is_reimbursement = pending.get("expense_type") == "報銷"
        payer = pending.get("payer", "")
        reimbursement_markup = None

        if is_reimbursement and payer:
            try:
                pending_items = get_pending_reimbursements(payer=payer)
                pending_total = sum(_parse_amount(i.get("amount", 0)) for i in pending_items)
                success_text += f"\n\n💼 {payer} 本季累計待報銷：{_format_hkd(pending_total)}"
                reimbursement_markup = reimbursement_keyboard(expense_id)
            except Exception as e:
                logger.warning(f"Reimbursement total error: {e}")

        await query.edit_message_text(
            success_text,
            parse_mode="Markdown",
            disable_web_page_preview=True,
            reply_markup=reimbursement_markup,
        )
        return

    # ── cancel_exp ────────────────────────────────────────────────────────────
    if data == "cancel_exp":
        pending = _pending_expenses.pop(user_id, None)
        if pending and pending.get("photo_path"):
            try:
                os.unlink(pending["photo_path"])
            except Exception:
                pass
        await query.edit_message_text("❌ 已取消記錄支出。")
        return

    # ── reimburse:{expense_id} ────────────────────────────────────────────────
    if data.startswith("reimburse:"):
        expense_id = data.split(":", 1)[1]
        try:
            success = mark_reimbursed(expense_id)
            if success:
                await query.edit_message_text(
                    f"✅ 已標記 `{expense_id}` 為已報銷。",
                    parse_mode="Markdown",
                )
            else:
                await query.edit_message_text(
                    f"⚠️ 找不到支出記錄：`{expense_id}`",
                    parse_mode="Markdown",
                )
        except Exception as e:
            logger.error(f"Mark reimbursed error: {e}")
            await query.edit_message_text(f"❌ 標記失敗：{e}")
        return
