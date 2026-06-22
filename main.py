import logging
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ConversationHandler, ContextTypes, CallbackQueryHandler
from config import TELEGRAM_BOT_TOKEN
from bot.handlers import (
    start_handler,
    new_order_handler,
    receive_order_info_handler,
    confirm_order_handler,
    cancel_order_input_handler,
    status_handler,
    schedule_handler,
    quote_handler,
    invoice_handler,
    receipt_handler,
    payment_handler,
    reschedule_handler,
    cancel_handler,
    report_handler,
    natural_language_handler,
    callback_handler,
    payment_photo_handler,
    NEW_ORDER_COLLECTING,
    NEW_ORDER_CONFIRMING,
)
from bot.expense_handlers import (
    expense_command_handler,
    expense_photo_handler,
    expense_text_handler,
    expense_callback_handler,
    pending_reimbursements_handler,
    EXPENSE_WAITING_DETAILS,
    EXPENSE_WAITING_CATEGORY,
    EXPENSE_WAITING_TYPE,
    EXPENSE_CONFIRMING,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)


async def myid_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    await update.message.reply_text(
        f"👤 你的 Telegram 資料：\n\n"
        f"User ID: `{user.id}`\n"
        f"名稱: {user.full_name}\n"
        f"Username: @{user.username or '（沒有）'}\n\n"
        f"請將此 ID 填入 `.env` 的 `ALLOWED_TELEGRAM_USER_IDS=`",
        parse_mode="Markdown",
    )


def main() -> None:
    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()

    new_order_conv = ConversationHandler(
        entry_points=[CommandHandler("new", new_order_handler)],
        states={
            NEW_ORDER_COLLECTING: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_order_info_handler)
            ],
            NEW_ORDER_CONFIRMING: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, confirm_order_handler)
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel_order_input_handler)],
        allow_reentry=True,
    )

    app.add_handler(CommandHandler("myid", myid_handler))
    app.add_handler(CommandHandler("start", start_handler))
    app.add_handler(new_order_conv)
    app.add_handler(CommandHandler("status", status_handler))
    app.add_handler(CommandHandler("schedule", schedule_handler))
    app.add_handler(CommandHandler("quote", quote_handler))
    app.add_handler(CommandHandler("invoice", invoice_handler))
    app.add_handler(CommandHandler("receipt", receipt_handler))
    app.add_handler(CommandHandler("payment", payment_handler))
    app.add_handler(CommandHandler("reschedule", reschedule_handler))
    app.add_handler(CommandHandler("cancel", cancel_handler))
    app.add_handler(CommandHandler("report", report_handler))
    app.add_handler(CommandHandler("expense", expense_command_handler))
    app.add_handler(CommandHandler("reimbursements", pending_reimbursements_handler))
    app.add_handler(CallbackQueryHandler(expense_callback_handler, pattern=r"^(exp_cat:|exp_type:|exp_payer:|confirm_exp:|cancel_exp$|reimburse:)"))
    app.add_handler(MessageHandler(filters.PHOTO & ~filters.COMMAND, payment_photo_handler))
    app.add_handler(MessageHandler(filters.PHOTO & ~filters.COMMAND, expense_photo_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, natural_language_handler))
    app.add_handler(callback_handler)

    logger.info("海泓龍舟 Bot 啟動中...")
    app.run_polling(allowed_updates=["message", "callback_query"])


if __name__ == "__main__":
    main()
