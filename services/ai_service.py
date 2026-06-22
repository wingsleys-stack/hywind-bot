import json
from datetime import date
from openai import AsyncOpenAI
from config import GEMINI_API_KEY, GEMINI_MODEL, DEFAULT_LOCATION

client = AsyncOpenAI(
    api_key=GEMINI_API_KEY,
    base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
)

EXTRACT_ORDER_TOOL = {
    "type": "function",
    "function": {
        "name": "extract_order_fields",
        "description": "從自然語言中提取龍舟訂單的所有欄位資料",
        "parameters": {
            "type": "object",
            "properties": {
                "handler": {
                    "type": "string",
                    "enum": ["WING", "KUEN"],
                    "description": "負責人，預設 WING",
                },
                "client_org": {"type": "string", "description": "機構/收件人名稱"},
                "client_contact": {"type": "string", "description": "聯絡人姓名"},
                "client_phone": {"type": "string", "description": "客戶電話"},
                "client_address": {"type": "string", "description": "客戶地址"},
                "client_email": {"type": "string", "description": "客戶電郵"},
                "service_type": {"type": "string", "description": "課程服務類型，例如：企業龍舟體驗、親子龍舟訓練等"},
                "service_details": {
                    "type": "string",
                    "description": "服務詳情，包括活動日期、時間、龍舟數目等",
                },
                "fee_description": {"type": "string", "description": "收費說明"},
                "total_amount": {
                    "type": "number",
                    "description": "總金額（港幣），數字格式",
                },
                "deposit_amount": {
                    "type": "number",
                    "description": "訂金金額，若未指定則留空（系統自動計算60%）",
                },
                "balance_amount": {
                    "type": "number",
                    "description": "尾款金額，若未指定則留空",
                },
                "payment_terms": {"type": "string", "description": "付款條款"},
                "location": {
                    "type": "string",
                    "description": f"上課地點，預設：{DEFAULT_LOCATION}",
                },
                "inclusions": {"type": "string", "description": "收費已包含的項目"},
                "cost_budget": {
                    "type": "number",
                    "description": "內部成本預算（不顯示於文件）",
                },
                "activity_date": {
                    "type": "string",
                    "description": "活動日期，格式 YYYY-MM-DD，若有多個日期取第一個",
                },
                "time_start": {
                    "type": "string",
                    "description": "活動開始時間，格式 HH:MM",
                },
                "time_end": {
                    "type": "string",
                    "description": "活動結束時間，格式 HH:MM",
                },
                "boat_count": {
                    "type": "integer",
                    "description": "龍舟數目",
                },
                "notes": {"type": "string", "description": "備注"},
            },
            "required": ["client_org", "service_type"],
        },
    },
}

SYSTEM_PROMPT = """你是海泓龍舟用品有限公司（Hywind Watersport Limited）的智能助手。
你的工作是協助處理龍舟訓練訂單，包括提取訂單資料、回答訂單查詢等。
所有回覆請使用繁體中文。
今天日期：{today}
"""


def _build_system() -> str:
    return SYSTEM_PROMPT.format(today=date.today().strftime("%Y年%m月%d日"))


async def extract_order_from_text(text: str) -> dict:
    response = await client.chat.completions.create(
        model=GEMINI_MODEL,
        max_tokens=2048,
        messages=[
            {"role": "system", "content": _build_system()},
            {"role": "user", "content": f"請從以下資訊中提取訂單欄位：\n\n{text}"},
        ],
        tools=[EXTRACT_ORDER_TOOL],
        tool_choice={"type": "function", "function": {"name": "extract_order_fields"}},
    )

    msg = response.choices[0].message
    if msg.tool_calls:
        data = json.loads(msg.tool_calls[0].function.arguments)
        if data.get("total_amount") and not data.get("deposit_amount"):
            data["deposit_amount"] = round(data["total_amount"] * 0.6)
        if data.get("total_amount") and data.get("deposit_amount") and not data.get("balance_amount"):
            data["balance_amount"] = data["total_amount"] - data["deposit_amount"]
        if not data.get("location"):
            data["location"] = DEFAULT_LOCATION
        if not data.get("handler"):
            data["handler"] = "WING"
        return data

    return {}


async def answer_order_question(question: str, orders_context: str) -> str:
    response = await client.chat.completions.create(
        model=GEMINI_MODEL,
        max_tokens=1024,
        messages=[
            {"role": "system", "content": _build_system()},
            {
                "role": "user",
                "content": (
                    f"以下是目前的訂單資料：\n\n{orders_context}\n\n"
                    f"問題：{question}"
                ),
            },
        ],
    )
    return response.choices[0].message.content


async def clarify_missing_fields(partial_data: dict, missing_fields: list[str]) -> str:
    fields_str = "、".join(missing_fields)
    response = await client.chat.completions.create(
        model=GEMINI_MODEL,
        max_tokens=512,
        messages=[
            {"role": "system", "content": _build_system()},
            {
                "role": "user",
                "content": (
                    f"訂單已有以下資料：{json.dumps(partial_data, ensure_ascii=False)}\n\n"
                    f"仍需要以下資料：{fields_str}\n\n"
                    "請用友善的繁體中文詢問客戶提供缺少的資料。"
                ),
            },
        ],
    )
    return response.choices[0].message.content


def format_order_summary(order: dict) -> str:
    lines = [
        "📋 *訂單摘要*",
        "",
        f"*機構/收件人：* {order.get('client_org', '—')}",
        f"*聯絡人：* {order.get('client_contact', '—')}",
        f"*電話：* {order.get('client_phone', '—')}",
        f"*電郵：* {order.get('client_email', '—')}",
        f"*地址：* {order.get('client_address', '—')}",
        "",
        f"*課程服務：* {order.get('service_type', '—')}",
        f"*詳情：* {order.get('service_details', '—')}",
        f"*上課地點：* {order.get('location', '—')}",
        "",
        f"*總金額：* HK${order.get('total_amount', 0):,.0f}",
        f"*訂金（60%）：* HK${order.get('deposit_amount', 0):,.0f}",
        f"*尾款：* HK${order.get('balance_amount', 0):,.0f}",
        f"*付款條款：* {order.get('payment_terms', '—')}",
        "",
        f"*活動日期：* {order.get('activity_date', '—')}",
        f"*時間：* {order.get('time_start', '—')} - {order.get('time_end', '—')}",
        f"*龍舟數目：* {order.get('boat_count', '—')}",
        f"*負責人：* {order.get('handler', 'WING')}",
    ]
    cost = order.get("cost_budget")
    if cost:
        lines += ["", f"*預計成本（內部）：* HK${float(cost):,.0f}"]
    if order.get("notes"):
        lines += ["", f"*備注：* {order.get('notes')}"]
    return "\n".join(lines)
