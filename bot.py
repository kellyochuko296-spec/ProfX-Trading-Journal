
import os
import sqlite3
from datetime import datetime, timedelta

from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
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


def balance(user):
    conn = sqlite3.connect(DB)
    total = conn.execute(
        "SELECT COALESCE(SUM(naira),0) FROM trades WHERE user_id=?",
        (user,)
    ).fetchone()[0]
    conn.close()
    return STARTING_BALANCE + total


def money(value):
    return f"₦{value:,.2f}"


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "𝐏𝐑𝐎𝐅.𝐗 | TRADING JOURNAL\n\n"
        "Welcome to your ₦20K → ₦1M project.\n\n"
        "Starting balance: ₦20,000\n"
        "Target: ₦1,000,000\n\n"
        "Commands:\n"
        "/trade - Record a trade\n"
        "/balance - Current balance\n"
        "/history - Recent trades\n"
        "/stats - Trading statistics\n"
        "/mistakes - Review mistakes\n"
        "/milestones - Progress to target\n"
        "/cancel - Cancel current entry"
    )


async def trade(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        "Which instrument did you trade?\n"
        "Example: XAUUSD, BTCUSD, AUDUSD or US30"
    )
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
    await update.message.reply_text("Currency? Enter NGN or USD.")
    return CURRENCY


async def get_currency(update, context):
    currency = update.message.text.upper().strip()

    if currency not in ("NGN", "USD"):
        await update.message.reply_text("Enter NGN or USD.")
        return CURRENCY

    context.user_data["currency"] = currency

    if currency == "USD":
        await update.message.reply_text(
            "Enter the current USD/NGN exchange rate.\n"
            "Example: 1500"
        )
        return RATE

    context.user_data["rate"] = 1
    await update.message.reply_text("Enter your profit/loss amount in Naira.")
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
    await update.message.reply_text("Enter your profit/loss amount in USD.")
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
        "What mistake or execution flaw did you notice?\n"
        "Type NONE if there was none."
    )
    return MISTAKE


async def get_mistake(update, context):
    context.user_data["mistake"] = update.message.text.strip()
    await update.message.reply_text(
        "What is your lesson or observation from this trade?\n"
        "Type NONE if you have nothing to add."
    )
    return NOTE


async def get_note(update, context):
    context.user_data["note"] = update.message.text.strip()

    data = context.user_data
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
        (datetime.now() + timedelta(hours=1)).strftime("%Y-%m-%d"),
        data["symbol"],
        data["side"],
        data["result"],
        data["currency"],
        amount,
        rate,
        naira,
        data["mistake"],
        data["note"]
    ))
    conn.commit()
    conn.close()

    current = balance(update.effective_user.id)

    await update.message.reply_text(
        "𝐓𝐑𝐀𝐃𝐄 𝐒𝐀𝐕𝐄𝐃 ✓\n\n"
        f"Instrument: {data['symbol']}\n"
        f"Direction: {data['side']}\n"
        f"Result: {data['result']}\n"
        f"Amount: {amount:,.2f} {data['currency']}\n"
        f"Exchange rate: {rate:,.2f}\n"
        f"Account impact: {money(naira)}\n\n"
        f"Current balance: {money(current)}\n"
        f"Target: {money(TARGET)}"
    )

    context.user_data.clear()
    return ConversationHandler.END


async def show_balance(update, context):
    current = balance(update.effective_user.id)
    await update.message.reply_text(
        "𝐀𝐂𝐂𝐎𝐔𝐍𝐓 𝐁𝐀𝐋𝐀𝐍𝐂𝐄\n\n"
        f"Starting capital: {money(STARTING_BALANCE)}\n"
        f"Current balance: {money(current)}\n"
        f"Target: {money(TARGET)}\n"
        f"Remaining: {money(max(0, TARGET-current))}"
    )


async def history(update, context):
    conn = sqlite3.connect(DB)
    rows = conn.execute("""
        SELECT date, symbol, side, result, amount, currency, naira
        FROM trades WHERE user_id=?
        ORDER BY id DESC LIMIT 10
    """, (update.effective_user.id,)).fetchall()
    conn.close()

    if not rows:
        await update.message.reply_text("No trades recorded yet.")
        return

    message = "𝐑𝐄𝐂𝐄𝐍𝐓 𝐓𝐑𝐀𝐃𝐄𝐒\n\n"
    for row in rows:
        date, symbol, side, result, amount, currency, naira = row
        message += (
            f"{date} | {symbol}\n"
            f"{side} | {result}\n"
            f"{amount:,.2f} {currency} | {money(naira)}\n\n"
        )

    await update.message.reply_text(message)


async def stats(update, context):
    user = update.effective_user.id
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
    win_rate = (wins / total * 100) if total else 0

    await update.message.reply_text(
        "𝐓𝐑𝐀𝐃𝐈𝐍𝐆 𝐒𝐓𝐀𝐓𝐒\n\n"
        f"Total trades: {total}\n"
        f"Wins: {wins}\n"
        f"Losses: {losses}\n"
        f"Win rate: {win_rate:.1f}%\n"
        f"Net P/L: {money(net)}\n"
        f"Trading days: {days}"
    )


async def mistakes(update, context):
    conn = sqlite3.connect(DB)
    rows = conn.execute("""
        SELECT date, symbol, mistake FROM trades
        WHERE user_id=? AND UPPER(mistake) != 'NONE'
        ORDER BY id DESC LIMIT 15
    """, (update.effective_user.id,)).fetchall()
    conn.close()

    if not rows:
        await update.message.reply_text("No recorded mistakes.")
        return

    message = "𝐌𝐈𝐒𝐓𝐀𝐊𝐄 𝐑𝐄𝐕𝐈𝐄𝐖\n\n"
    for date, symbol, mistake in rows:
        message += f"{date} | {symbol}\n{mistake}\n\n"

    await update.message.reply_text(message)


async def milestones(update, context):
    current = balance(update.effective_user.id)
    progress = max(0, min(100, current / TARGET * 100))

    await update.message.reply_text(
        "𝐏𝐑𝐎𝐉𝐄𝐂𝐓 𝐏𝐑𝐎𝐆𝐑𝐄𝐒𝐒\n\n"
        f"Current capital: {money(current)}\n"
        f"Final target: {money(TARGET)}\n"
        f"Progress: {progress:.2f}%\n"
        f"Remaining: {money(max(0, TARGET-current))}"
    )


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
    app.add_handler(CommandHandler("balance", show_balance))
    app.add_handler(CommandHandler("history", history))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("mistakes", mistakes))
    app.add_handler(CommandHandler("milestones", milestones))

    print("PROF.X JOURNAL BOT RUNNING")
    app.run_polling()


if __name__ == "__main__":
    main()
