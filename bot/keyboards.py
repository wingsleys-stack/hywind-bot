from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from config import EXPENSE_CATEGORIES, EXPENSE_PAYERS, FIXED_PARTNERS, COURSE_TYPES


def new_order_type_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("👥 固定合作夥伴", callback_data="new_partner_list")],
        [InlineKeyboardButton("✍️ 輸入新客戶資料", callback_data="new_custom")],
    ])


def partner_picker_keyboard() -> InlineKeyboardMarkup:
    rows = []
    for i, p in enumerate(FIXED_PARTNERS):
        rows.append([InlineKeyboardButton(
            f"{p['org']}  ({p['contact']})",
            callback_data=f"pick_partner:{i}",
        )])
    rows.append([InlineKeyboardButton("🔙 返回", callback_data="new_order_back")])
    return InlineKeyboardMarkup(rows)


def course_type_keyboard() -> InlineKeyboardMarkup:
    rows = []
    for key, ct in COURSE_TYPES.items():
        rows.append([InlineKeyboardButton(ct["label"], callback_data=f"pick_course:{key}")])
    rows.append([InlineKeyboardButton("🔙 返回", callback_data="new_order_back")])
    return InlineKeyboardMarkup(rows)


def confirm_order_keyboard(temp_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ 確認建立訂單", callback_data=f"confirm_order:{temp_id}"),
            InlineKeyboardButton("❌ 取消", callback_data="cancel_order"),
        ]
    ])


def edit_order_keyboard(temp_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✏️ 修改資料", callback_data=f"edit_order:{temp_id}")],
        [InlineKeyboardButton("✅ 確認建立", callback_data=f"confirm_order:{temp_id}")],
        [InlineKeyboardButton("❌ 取消", callback_data="cancel_order")],
    ])


def order_action_keyboard(doc_number: str) -> InlineKeyboardMarkup:
    dn = doc_number.replace("#", "")
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📄 報價單", callback_data=f"gen_quote:{dn}"),
        ],
        [
            InlineKeyboardButton("🧾 訂金發票", callback_data=f"gen_inv_dep:{dn}"),
            InlineKeyboardButton("🧾 尾款發票", callback_data=f"gen_inv_bal:{dn}"),
            InlineKeyboardButton("🧾 全數發票", callback_data=f"gen_inv_full:{dn}"),
        ],
        [
            InlineKeyboardButton("✉️ 收據", callback_data=f"gen_receipt:{dn}"),
            InlineKeyboardButton("💰 記錄付款", callback_data=f"record_pay:{dn}"),
        ],
        [
            InlineKeyboardButton("❌ 取消訂單", callback_data=f"cancel_doc:{dn}"),
        ],
    ])


def payment_type_keyboard(doc_number: str) -> InlineKeyboardMarkup:
    dn = doc_number.replace("#", "")
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("訂金", callback_data=f"pay_type:{dn}:訂金"),
            InlineKeyboardButton("尾款", callback_data=f"pay_type:{dn}:尾款"),
            InlineKeyboardButton("全數", callback_data=f"pay_type:{dn}:全數"),
        ]
    ])


def payment_confirm_keyboard(doc_number: str, amount: float) -> InlineKeyboardMarkup:
    dn = doc_number.replace("#", "")
    amt = int(amount)
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("訂金", callback_data=f"pay_confirm:{dn}:{amt}:訂金"),
            InlineKeyboardButton("尾款", callback_data=f"pay_confirm:{dn}:{amt}:尾款"),
            InlineKeyboardButton("全數", callback_data=f"pay_confirm:{dn}:{amt}:全數"),
        ],
        [InlineKeyboardButton("✏️ 手動輸入金額", callback_data=f"pay_manual:{dn}")],
        [InlineKeyboardButton("❌ 取消", callback_data="pay_cancel")],
    ])


def invoice_type_keyboard(doc_number: str) -> InlineKeyboardMarkup:
    dn = doc_number.replace("#", "")
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("訂金發票", callback_data=f"inv_type:{dn}:deposit"),
            InlineKeyboardButton("尾款發票", callback_data=f"inv_type:{dn}:balance"),
            InlineKeyboardButton("全數發票", callback_data=f"inv_type:{dn}:full"),
        ]
    ])


def cancel_confirm_keyboard(doc_number: str) -> InlineKeyboardMarkup:
    dn = doc_number.replace("#", "")
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("⚠️ 確認取消此訂單", callback_data=f"confirm_cancel:{dn}"),
            InlineKeyboardButton("保留", callback_data="noop"),
        ]
    ])


def back_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔙 返回", callback_data="noop")]
    ])


def order_picker_keyboard(orders: list, action: str) -> InlineKeyboardMarkup:
    rows = []
    for o in orders[:10]:
        dn = o.get("doc_number", "").replace("#", "")
        date_str = o.get("activity_date", "—")
        label = f"{o.get('client_org','—')} | {date_str}"
        if len(label) > 35:
            label = label[:33] + "…"
        rows.append([InlineKeyboardButton(label, callback_data=f"sel:{action}:{dn}")])
    return InlineKeyboardMarkup(rows)


# ── Expense keyboards ────────────────────────────────────────────────────────

def expense_category_keyboard(temp_id: str) -> InlineKeyboardMarkup:
    """Two categories per row."""
    rows = []
    cats = EXPENSE_CATEGORIES
    for i in range(0, len(cats), 2):
        pair = cats[i:i + 2]
        rows.append([
            InlineKeyboardButton(c, callback_data=f"exp_cat:{temp_id}:{c}")
            for c in pair
        ])
    return InlineKeyboardMarkup(rows)


def expense_type_keyboard(temp_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("公司支出", callback_data=f"exp_type:{temp_id}:公司支出"),
            InlineKeyboardButton("報銷", callback_data=f"exp_type:{temp_id}:報銷"),
        ]
    ])


def expense_payer_keyboard(temp_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(p, callback_data=f"exp_payer:{temp_id}:{p}")
            for p in EXPENSE_PAYERS
        ]
    ])


def confirm_expense_keyboard(temp_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ 確認記帳", callback_data=f"confirm_exp:{temp_id}"),
            InlineKeyboardButton("❌ 取消", callback_data="cancel_exp"),
        ]
    ])


def reimbursement_keyboard(expense_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ 標記已報銷", callback_data=f"reimburse:{expense_id}")]
    ])
