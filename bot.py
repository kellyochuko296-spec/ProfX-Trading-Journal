
import os
import sqlite3
from datetime import datetime

from telegram import (
    Update,
    ReplyKeyboardMarkup,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ConversationHandler,
    ContextTypes,
    filters,
)

TOKEN = os.getenv("BOT_TOKEN")
STARTING_BALANCE = 20000
TARGET = 1000000
DB = "journal.db"

SYMBOL, SIDE, RESULT, CURRENCY, RATE, AMOUNT, MISTAKE, NOTE = range(8)


def setup():
    conn = sqlite3.connect(DB)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            date TEXT,
            symbol TEXT,
            side TEXT,
            result TEXT,
            currency TEXT,
            amount REAL,
            rate REAL,
            naira REAL,
            mistake TEXT,
            note TEXT
        )
    """)
    conn.commit()
    conn.close()


def money(value):
    return f"₦{value:,.2f}"


def balance(user):
    conn = sqlite3.connect(DB)
    total = conn.execute(
        "SELECT COALESCE(SUM(naira),0) FROM trades WHERE user_id=?",
        (user,)
    ).fetchone()[0]
    conn.close()
    return STARTING_BALANCE + total


def dashboard_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("➕ Record Trade", callback_data="trade"),
            InlineKeyboardButton("💰 Balance", callback_data="balance"),
        ],
        [
            InlineKeyboardButton("📈 Statistics", callback_data="stats"),
            InlineKeyboardButton("📜 History", callback_data="history"),
        ],
        [
            InlineKeyboardButton("🎯 Milestones", callback_data="milestones"),
            InlineKeyboardButton("⚠️ Mistakes", callback_data="mistakes"),
        ],
        [
            InlineKeyboardButton("🔄 Refresh Dashboard", callback_data="dashboard"),
        ],
    ])


def dashboard_text(user):
    conn = sqlite3.connect(DB)
    total, wins, losses, net, days = conn.execute("""
        SELECT COUNT(*),
        SUM(CASE WHEN result='WIN' THEN 1 ELSE 0 END),
        SUM(CASE WHEN result='LOSS' THEN 1 ELSE 0 END),
        COALESCE(SUM(naira),0),
        COUNT(DISTINCT date)
        FROM trades WHERE user_id=?
    """, (user,)).fetchone()
    conn.close()

    wins = wins or 0
    losses = losses or 0
    current = STARTING_BALANCE + net
    win_rate = wins / total * 100 if total else 0
    progress = max(0, min(100, current / TARGET * 100))

    bar_length = 10
    filled = round(progress / 10)
    bar = "🟩" * filled + "⬜" * (bar_length - filled)

    return (
        "𝐏𝐑𝐎𝐅.𝐗 | 𝐓𝐑𝐀𝐃𝐈𝐍𝐆 𝐉𝐎𝐔𝐑𝐍𝐀𝐋\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"💰 Current Capital\n{money(current)}\n\n"
        f"🎯 Target: {money(TARGET)}\n"
        f"{bar} {progress:.2f}%\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"📊 Net P/L: {money(net)}\n"
        f"🏆 Wins: {wins}\n"
        f"🔻 Losses: {losses}\n"
        f"📈 Win Rate: {win_rate:.1f}%\n"
        f"📝 Total Trades: {total}\n"
        f"📅 Trading Days: {days}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "𝐋𝐎𝐆𝐈𝐂 𝐁𝐄𝐅𝐎𝐑𝐄 𝐏𝐑𝐄𝐂𝐈𝐒𝐈𝐎𝐍"
    )


async def show_dashboard(update, context):
    user = update.effective_user.id
    await update.effective_message.reply_text(
        dashboard_text(user),
        reply_markup=dashboard_keyboard()
    )


async def button_handler(update, context):
    query = update.callback_query
    await query.answer()

    action = query.data
    user = query.from_user.id

    if action == "trade":
        context.user_data.clear()
        await query.message.reply_text(
            "Which instrument did you trade?\n"
            "Example: XAUUSD, BTCUSD, AUDUSD or US30"
        )
        return SYMBOL

    if action == "dashboard":
        await query.edit_message_text(
            dashboard_text(user),
            reply_markup=dashboard_keyboard()
        )

    elif action == "balance":
        current = balance(user)
        await query.edit_message_text(
            "𝐀𝐂𝐂𝐎𝐔𝐍𝐓 𝐁𝐀𝐋𝐀𝐍𝐂𝐄\n\n"
            f"Starting: {money(STARTING_BALANCE)}\n"
            f"Current: {money(current)}\n"
            f"Target: {money(TARGET)}\n"
            f"Remaining: {money(max(0, TARGET-current))}",
            reply_markup=dashboard_keyboard()
        )

    elif action == "stats":
        conn = sqlite3.connect(DB)
        total, wins, losses, net, days = conn.execute("""
            SELECT COUNT(*),
            SUM(CASE WHEN result='WIN' THEN 1 ELSE 0 END),
            SUM(CASE WHEN result='LOSS' THEN 1 ELSE 0 END),
            COALESCE(SUM(naira),0),
            COUNT(DISTINCT date)
            FROM trades WHERE user_id=?
        """, (user,)).fetchone()
        conn.close()

        wins = wins or 0
        losses = losses or 0
        rate = wins / total * 100 if total else 0

        await query.edit_message_text(
            "𝐓𝐑𝐀𝐃𝐈𝐍𝐆 𝐒𝐓𝐀𝐓𝐒\n\n"
            f"Total trades: {total}\n"
            f"Wins: {wins}\n"
            f"Losses: {losses}\n"
            f"Win rate: {rate:.1f}%\n"
            f"Net P/L: {money(net)}\n"
            f"Trading days: {days}",
            reply_markup=dashboard_keyboard()
        )

    elif action == "history":
        conn = sqlite3.connect(DB)
        rows = conn.execute("""
            SELECT date, symbol, side, result, amount, currency, naira
            FROM trades WHERE user_id=?
            ORDER BY id DESC LIMIT 10
        """, (user,)).fetchall()
        conn.close()

        message = "𝐑𝐄𝐂𝐄𝐍𝐓 𝐓𝐑𝐀𝐃𝐄𝐒\n\n"
        if rows:
            for date, symbol, side, result, amount, currency, naira in rows:
                message += (
                    f"{date} | {symbol}\n"
                    f"{side} | {result}\n"
                    f"{amount:,.2f} {currency} | {money(naira)}\n\n"
                )
        else:
            message += "No trades recorded yet."

        await query.edit_message_text(
            message,
            reply_markup=dashboard_keyboard()
        )

    elif action == "milestones":
        current = balance(user)
        progress = max(0, min(100, current / TARGET * 100))
        await query.edit_message_text(
            "𝐏𝐑𝐎𝐉𝐄𝐂𝐓 𝐏𝐑𝐎𝐆𝐑𝐄𝐒𝐒\n\n"
            f"Current: {money(current)}\n"
            f"Target: {money(TARGET)}\n"
            f"Progress: {progress:.2f}%\n"
            f"Remaining: {money(max(0, TARGET-current))}",
            reply_markup=dashboard_keyboard()
        )

    elif action == "mistakes":
        conn = sqlite3.connect(DB)
        rows = conn.execute("""
            SELECT date, symbol, mistake FROM trades
            WHERE user_id=? AND UPPER(mistake) != 'NONE'
            ORDER BY id DESC LIMIT 15
        """, (user,)).fetchall()
        conn.close()

        message = "𝐌𝐈𝐒𝐓𝐀𝐊𝐄 𝐑𝐄𝐕𝐈𝐄𝐖\n\n"
        if rows:
            for date, symbol, mistake in rows:
                message += f"{date} | {symbol}\n{mistake}\n\n"
        else:
            message += "No recorded mistakes."

        await query.edit_message_text(
            message,
            reply_markup=dashboard_keyboard()
        )

    return ConversationHandler.END


async def start(update, context):
    await show_dashboard(update, context)


async def trade(update, context):
    context.user_data.clear()
    await update.message.reply_text("Which instrument did you trade?")
    return SYMBOL


async def get_symbol(update, context):
    context.user_data["symbol"] = update.message.text.upper().strip()
    await update.message.reply_text("BUY or SELL?")
    return SIDE


async def get_side(update, context):
    side = update.message.text.upper().strip()
    if side not in ("BUY", "SELL"):
        await update.message.reply_text("Enter BUY or SELL.")
        return SIDE
    context.user_data["side"] = side
    await update.message.reply_text("Enter WIN or LOSS.")
    return RESULT


async def get_result(update, context):
    result = update.message.text.upper().strip()
    if result not in ("WIN", "LOSS"):
        await update.message.reply_text("Enter WIN or LOSS.")
        return RESULT
    context.user_data["result"] = result
    await update.message.reply_text("Enter NGN or USD.")
    return CURRENCY


async def get_currency(update, context):
    currency = update.message.text.upper().strip()
    if currency not in ("NGN", "USD"):
        await update.message.reply_text("Enter NGN or USD.")
        return CURRENCY
    context.user_data["currency"] = currency

    if currency == "USD":
        await update.message.reply_text("Enter USD/NGN exchange rate.")
        return RATE

    context.user_data["rate"] = 1
    await update.message.reply_text("Enter profit/loss amount in Naira.")
    return AMOUNT


async def get_rate(update, context):
    try:
        rate = float(update.message.text.replace(",", "").strip())
        if rate <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("Enter a valid exchange rate.")
        return RATE
    context.user_data["rate"] = rate
    await update.message.reply_text("Enter profit/loss amount in USD.")
    return AMOUNT


async def get_amount(update, context):
    try:
        amount = abs(float(
            update.message.text.replace(",", "")
            .replace("₦", "").replace("$", "").strip()
        ))
        if amount <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("Enter a valid amount.")
        return AMOUNT
    context.user_data["amount"] = amount
    await update.message.reply_text(
        "What mistake did you notice? Type NONE if none."
    )
    return MISTAKE


async def get_mistake(update, context):
    context.user_data["mistake"] = update.message.text.strip()
    await update.message.reply_text(
        "What lesson did you learn? Type NONE if none."
    )
    return NOTE


async def get_note(update, context):
    data = context.user_data
    data["note"] = update.message.text.strip()

    amount = data["amount"]
    rate = data["rate"]
    naira = amount * rate
    if data["result"] == "LOSS":
        naira = -naira

    conn = sqlite3.connect(DB)
    conn.execute("""
        INSERT INTO trades
        (user_id, date, symbol, side, result, currency,
         amount, rate, naira, mistake, note)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        update.effective_user.id,
        datetime.now().strftime("%Y-%m-%d"),
        data["symbol"], data["side"], data["result"],
        data["currency"], amount, rate, naira,
        data["mistake"], data["note"]
    ))
    conn.commit()
    conn.close()

    current = balance(update.effective_user.id)
    context.user_data.clear()

    await update.message.reply_text(
        "𝐓𝐑𝐀𝐃𝐄 𝐒𝐀𝐕𝐄𝐃 ✓\n\n"
        f"Instrument: {data['symbol']}\n"
        f"Direction: {data['side']}\n"
        f"Result: {data['result']}\n"
        f"Account impact: {money(naira)}\n"
        f"Current balance: {money(current)}",
        reply_markup=dashboard_keyboard()
    )
    return ConversationHandler.END


async def cancel(update, context):
    context.user_data.clear()
    await update.message.reply_text("Trade entry cancelled.")
    return ConversationHandler.END


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable is missing.")

    setup()
    app = ApplicationBuilder().token(TOKEN).build()

    conversation = ConversationHandler(
        entry_points=[CommandHandler("trade", trade)],
        states={
            SYMBOL: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_symbol)],
            SIDE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_side)],
            RESULT: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_result)],
            CURRENCY: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_currency)],
            RATE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_rate)],
            AMOUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_amount)],
            MISTAKE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_mistake)],
            NOTE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_note)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True,
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(conversation)
    app.add_handler(CallbackQueryHandler(button_handler))
    print("PROF.X JOURNAL BOT RUNNING")
    app.run_polling()


if __name__ == "__main__":
    main()
