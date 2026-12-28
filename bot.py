
import os
import json
from datetime import datetime
from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    ContextTypes, filters
)

TOKEN = os.getenv("BOT_TOKEN")
DATA_FILE = "/data/journal.json"

STARTING_CAPITAL = 20000
TARGET = 1000000

def load_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r") as f:
            return json.load(f)
    return {
        "balance": STARTING_CAPITAL,
        "trades": [],
        "mistakes": []
    }

data = load_data()

def save_data():
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=4)

def dashboard():
    balance = data["balance"]
    profit = balance - STARTING_CAPITAL
    trades = data["trades"]
    wins = sum(1 for t in trades if t["result"] == "WIN")
    losses = len(trades) - wins
    rate = (wins / len(trades) * 100) if trades else 0
    progress = balance / TARGET * 100

    return (
        "PROF.X | TRADING JOURNAL\n\n"
        f"Starting: ₦{STARTING_CAPITAL:,.2f}\n"
        f"Balance: ₦{balance:,.2f}\n"
        f"Net P/L: ₦{profit:,.2f}\n"
        f"Target: ₦{TARGET:,.2f}\n"
        f"Progress: {progress:.2f}%\n\n"
        f"Trades: {len(trades)}\n"
        f"Wins: {wins} | Losses: {losses}\n"
        f"Win rate: {rate:.1f}%\n"
        f"Recorded mistakes: {len(data['mistakes'])}"
    )

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        ["📊 Dashboard", "📝 Record Trade"],
        ["📚 History", "⚠️ Record Mistake"]
    ]
    await update.message.reply_text(
        "Welcome to PROF.X Trading Journal.\n"
        "₦20K → ₦1M PROJECT\n\n"
        "Your trading records start here.",
        reply_markup=ReplyKeyboardMarkup(
            keyboard, resize_keyboard=True
        )
    )

async def dashboard_cmd(update, context):
    await update.message.reply_text(dashboard())

async def trade(update, context):
    context.user_data["step"] = "instrument"
    await update.message.reply_text(
        "Enter instrument (XAUUSD, BTCUSD, AUDUSD, US30):"
    )

async def mistake(update, context):
    context.user_data["step"] = "mistake"
    await update.message.reply_text("Describe your trading mistake:")

async def handle(update, context):
    msg = update.message.text
    step = context.user_data.get("step")

    if msg == "📊 Dashboard":
        await update.message.reply_text(dashboard())
        return

    if msg == "📝 Record Trade":
        await trade(update, context)
        return

    if msg == "📚 History":
        trades = data["trades"][-10:]
        if not trades:
            await update.message.reply_text("No trades recorded yet.")
        else:
            result = "\n".join(
                f"{t['date']} | {t['instrument']} | "
                f"{t['result']} | {t['currency']}{t['amount']}"
                for t in trades
            )
            await update.message.reply_text(result)
        return

    if msg == "⚠️ Record Mistake":
        await mistake(update, context)
        return

    if step == "instrument":
        context.user_data["instrument"] = msg.upper()
        context.user_data["step"] = "result"
        await update.message.reply_text("Enter result: WIN or LOSS")
        return

    if step == "result":
        result = msg.upper()
        if result not in ["WIN", "LOSS"]:
            await update.message.reply_text("Enter WIN or LOSS.")
            return
        context.user_data["result"] = result
        context.user_data["step"] = "currency"
        await update.message.reply_text("Currency? NGN or USD")
        return

    
if step == "currency":
    currency = msg.upper()
    if currency not in ["NGN", "USD"]:
        await update.message.reply_text("Enter NGN or USD.")
        return

    context.user_data["currency"] = currency

    if currency == "USD":
        context.user_data["step"] = "fx_rate"
        await update.message.reply_text(
            "Enter the USD/NGN exchange rate. Example: 1500"
        )
    else:
        context.user_data["step"] = "amount"
        await update.message.reply_text("Enter profit/loss amount:")

    return

if step == "fx_rate":
    try:
        rate = float(msg.replace(",", ""))
        if rate <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("Enter a valid exchange rate.")
        return

    context.user_data["fx_rate"] = rate
    context.user_data["step"] = "amount"
    await update.message.reply_text("Enter profit/loss amount in USD:")
    return


    if step == "amount":
        try:
            amount = abs(float(msg.replace(",", "").replace("₦", "").replace("$", "")))
        except ValueError:
            await update.message.reply_text("Enter a valid number.")
            return

        result = context.user_data["result"]
        currency = context.user_data["currency"]

        if currency == "NGN":
            signed = amount if result == "WIN" else -amount
            data["balance"] += signed
        else:
            signed = amount if result == "WIN" else -amount

        data["trades"].append({
            "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "instrument": context.user_data["instrument"],
            "result": result,
            "currency": currency,
            "amount": signed
        })
        save_data()
        context.user_data.clear()

        await update.message.reply_text(
            f"Trade saved!\n{result}: {currency} {signed:,.2f}\n\n"
            + dashboard()
        )
        return

    if step == "mistake":
        data["mistakes"].append({
            "date": datetime.now().strftime("%Y-%m-%d"),
            "description": msg
        })
        save_data()
        context.user_data.clear()
        await update.message.reply_text("Mistake recorded successfully.")
        return

    await update.message.reply_text("Use the menu to select an action.")

def main():
    if not TOKEN:
        raise ValueError("BOT_TOKEN is missing.")

    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("dashboard", dashboard_cmd))
    app.add_handler(CommandHandler("trade", trade))
    app.add_handler(CommandHandler("mistake", mistake))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle))
    app.run_polling()

if __name__ == "__main__":
    main()
