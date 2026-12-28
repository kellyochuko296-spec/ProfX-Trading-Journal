
import os
import sqlite3
import json
import hmac
import hashlib
import threading
from datetime import datetime, timezone
from urllib.parse import parse_qsl

import uvicorn
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse

from telegram import (
    Update,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
    InlineKeyboardButton,
    InlineKeyboardMarkup
)

from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ConversationHandler,
    ContextTypes,
    filters
)

# ==============================
# CONFIGURATION
# ==============================

TOKEN = os.getenv("BOT_TOKEN")
PORT = int(os.getenv("PORT", "8080"))

OWNER_ID = 8296807178

STARTING_BALANCE = 20000
TARGET = 1000000

DB = "journal.db"

WEBAPP_URL = "https://profx-trading-journal.fadehost.app"

SYMBOL, SIDE, RESULT, CURRENCY, RATE, AMOUNT, MISTAKE, NOTE = range(8)

web = FastAPI()


# ==============================
# DATABASE
# ==============================

def connect():
    return sqlite3.connect(DB)


def setup():
    conn = connect()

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


def get_balance(user):
    conn = connect()

    net = conn.execute(
        "SELECT COALESCE(SUM(naira),0) FROM trades WHERE user_id=?",
        (user,)
    ).fetchone()[0]

    conn.close()

    return STARTING_BALANCE + net


# ==============================
# TELEGRAM AUTHENTICATION
# ==============================

def verify_telegram(init_data):

    if not TOKEN or not init_data:
        return False

    try:
        data = dict(parse_qsl(init_data, keep_blank_values=True))

        received_hash = data.pop("hash", None)

        if not received_hash:
            return False

        check_string = "\n".join(
            f"{key}={value}"
            for key, value in sorted(data.items())
        )

        secret = hmac.new(
            b"WebAppData",
            TOKEN.encode(),
            hashlib.sha256
        ).digest()

        calculated = hmac.new(
            secret,
            check_string.encode(),
            hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(calculated, received_hash):
            return False

        auth_date = int(data["auth_date"])

        if abs(
            datetime.now(timezone.utc).timestamp() - auth_date
        ) > 86400:
            return False

        user = json.loads(data["user"])

        return int(user["id"]) == OWNER_ID

    except Exception:
        return False


def authorised(init_data):

    if not verify_telegram(init_data):
        raise HTTPException(
            status_code=403,
            detail="Private access only."
        )


# ==============================
# DASHBOARD PAGE
# ==============================

@web.get("/", response_class=HTMLResponse)
async def home():

    return HTMLResponse("""<!DOCTYPE html>
<html>
<head>

<meta name="viewport" content="width=device-width, initial-scale=1">

<title>PROF.X Private Journal</title>

<script src="https://telegram.org/js/telegram-web-app.js"></script>

<style>

* {
    box-sizing: border-box;
}

body {
    margin: 0;
    background: #090b10;
    color: #f4f4f5;
    font-family: Arial, sans-serif;
    padding: 22px;
}

.wrap {
    max-width: 650px;
    margin: auto;
}

.brand {
    font-size: 13px;
    letter-spacing: 4px;
    color: #a1a1aa;
}

h1 {
    font-size: 29px;
    margin: 12px 0 5px;
}

.sub {
    color: #9295a1;
    font-size: 13px;
}

.main {
    background: #151923;
    border: 1px solid #292e3a;
    padding: 23px;
    border-radius: 18px;
    margin-top: 24px;
}

.amount {
    font-size: 32px;
    font-weight: bold;
    margin-top: 10px;
}

.green {
    color: #54d69b;
}

.track {
    height: 9px;
    background: #303543;
    border-radius: 20px;
    overflow: hidden;
    margin: 18px 0 8px;
}

.fill {
    height: 100%;
    background: #54d69b;
    width: 0;
}

.grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
    margin-top: 15px;
}

.box {
    background: #151923;
    border: 1px solid #292e3a;
    padding: 17px;
    border-radius: 14px;
}

.value {
    font-size: 19px;
    font-weight: bold;
    margin-top: 8px;
}

.small {
    font-size: 11px;
    color: #9295a1;
    letter-spacing: 1px;
}

.section {
    margin-top: 27px;
    font-weight: bold;
}

.trade {
    background: #151923;
    border: 1px solid #292e3a;
    border-radius: 12px;
    padding: 14px;
    margin-top: 10px;
    font-size: 13px;
}

button {
    background: #54d69b;
    color: #08110d;
    border: 0;
    padding: 14px;
    border-radius: 10px;
    font-weight: bold;
    width: 100%;
    margin-top: 20px;
}

</style>
</head>

<body>

<div class="wrap">

<div class="brand">
𝐏𝐑𝐎𝐅.𝐗 | PRIVATE JOURNAL
</div>

<h1>₦20K → ₦1M</h1>

<div class="sub">
LOGIC BEFORE PRECISION
</div>

<div id="status" class="main">
Connecting to your private journal...
</div>

<div id="content" style="display:none">

<div class="main">

<div class="small">CURRENT CAPITAL</div>

<div class="amount" id="balance">
₦20,000.00
</div>

<div class="track">
<div class="fill" id="progress"></div>
</div>

<div class="sub" id="progressText">
0% of target
</div>

</div>

<div class="grid">

<div class="box">
<div class="small">NET PROFIT / LOSS</div>
<div class="value" id="net">₦0</div>
</div>

<div class="box">
<div class="small">WIN RATE</div>
<div class="value" id="winrate">0%</div>
</div>

<div class="box">
<div class="small">TOTAL TRADES</div>
<div class="value" id="trades">0</div>
</div>

<div class="box">
<div class="small">TRADING DAYS</div>
<div class="value" id="days">0</div>
</div>

</div>

<div class="section">
RECENT TRADES
</div>

<div id="history"></div>

<button onclick="loadData()">
↻ REFRESH DASHBOARD
</button>

</div>
</div>

<script>

const tg = window.Telegram.WebApp;

tg.ready();
tg.expand();

async function loadData() {

    const status = document.getElementById("status");

    const initData = tg.initData;

    if (!initData) {

        status.innerText =
        "Please open this dashboard using the dashboard button inside your Prof.X Telegram bot.";

        return;
    }

    try {

        const response = await fetch("/api/dashboard", {

            headers: {
                "X-Telegram-Init-Data": initData
            }

        });

        if (!response.ok) {
            throw new Error("Private access denied");
        }

        const d = await response.json();

        status.style.display = "none";

        document.getElementById("content").style.display = "block";

        document.getElementById("balance").innerText = d.balance;

        document.getElementById("net").innerText = d.net;

        document.getElementById("winrate").innerText =
            d.win_rate + "%";

        document.getElementById("trades").innerText = d.total;

        document.getElementById("days").innerText = d.days;

        document.getElementById("progress").style.width =
            d.progress + "%";

        document.getElementById("progressText").innerText =
            d.progress + "% of ₦1,000,000 target";

        document.getElementById("history").innerHTML =
            d.history.length
            ? d.history.map(t => `
                <div class="trade">
                    <b>${t.symbol}</b> · ${t.date}<br>
                    ${t.side} · ${t.result}<br>
                    ${t.impact}
                </div>
            `).join("")
            : '<div class="trade">No trades recorded yet.</div>';

    } catch (e) {

        status.innerText =
        "Unable to verify access. Please reopen the dashboard from your Telegram bot.";

    }

}

loadData();

</script>

</body>
</html>""")


# ==============================
# DASHBOARD API
# ==============================

@web.get("/api/dashboard")
async def dashboard(
    x_telegram_init_data: str = Header(default="")
):

    authorised(x_telegram_init_data)

    conn = connect()

    total, wins, losses, net, days = conn.execute("""
        SELECT
        COUNT(*),
        SUM(CASE WHEN result='WIN' THEN 1 ELSE 0 END),
        SUM(CASE WHEN result='LOSS' THEN 1 ELSE 0 END),
        COALESCE(SUM(naira),0),
        COUNT(DISTINCT date)

        FROM trades
        WHERE user_id=?
    """, (OWNER_ID,)).fetchone()

    rows = conn.execute("""
        SELECT date,symbol,side,result,naira
        FROM trades
        WHERE user_id=?
        ORDER BY id DESC
        LIMIT 10
    """, (OWNER_ID,)).fetchall()

    conn.close()

    wins = wins or 0

    win_rate = round(wins / total * 100, 1) if total else 0

    current = STARTING_BALANCE + net

    progress = round(
        max(0, min(100, current / TARGET * 100)),
        2
    )

    return {

        "balance": money(current),

        "net": money(net),

        "win_rate": win_rate,

        "total": total,

        "days": days,

        "progress": progress,

        "history": [
            {
                "date": r[0],
                "symbol": r[1],
                "side": r[2],
                "result": r[3],
                "impact": money(r[4])
            }
            for r in rows
        ]

    }


# ==============================
# TELEGRAM START COMMAND
# ==============================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    dashboard_keyboard = InlineKeyboardMarkup([

        [
            InlineKeyboardButton(
                "📊 OPEN PROF.X DASHBOARD",
                web_app=WebAppInfo(url=WEBAPP_URL)
            )
        ]

    ])

    trade_keyboard = ReplyKeyboardMarkup(

        [
            [KeyboardButton("➕ Record Trade")]
        ],

        resize_keyboard=True

    )

    await update.message.reply_text(

        "𝐏𝐑𝐎𝐅.𝐗 | TRADING JOURNAL\n\n"

        "Welcome to your private ₦20K → ₦1M project.\n\n"

        "Open your dashboard below or record a trade.",

        reply_markup=dashboard_keyboard

    )

    await update.message.reply_text(

        "Use the button below to record a trade.",

        reply_markup=trade_keyboard

    )


# ==============================
# RECORD TRADE
# ==============================

async def trade(update, context):

    context.user_data.clear()

    await update.message.reply_text(
        "Which instrument? XAUUSD, BTCUSD, AUDUSD or US30"
    )

    return SYMBOL


async def get_symbol(update, context):

    context.user_data["symbol"] = update.message.text.upper().strip()

    await update.message.reply_text("BUY or SELL?")

    return SIDE


async def get_side(update, context):

    value = update.message.text.upper().strip()

    if value not in ("BUY", "SELL"):

        await update.message.reply_text("Enter BUY or SELL.")

        return SIDE

    context.user_data["side"] = value

    await update.message.reply_text("WIN or LOSS?")

    return RESULT


async def get_result(update, context):

    value = update.message.text.upper().strip()

    if value not in ("WIN", "LOSS"):

        await update.message.reply_text("Enter WIN or LOSS.")

        return RESULT

    context.user_data["result"] = value

    await update.message.reply_text("NGN or USD?")

    return CURRENCY


async def get_currency(update, context):

    value = update.message.text.upper().strip()

    if value not in ("NGN", "USD"):

        await update.message.reply_text("Enter NGN or USD.")

        return CURRENCY

    context.user_data["currency"] = value

    if value == "USD":

        await update.message.reply_text(
            "Enter USD/NGN exchange rate."
        )

        return RATE

    context.user_data["rate"] = 1

    await update.message.reply_text(
        "Enter profit/loss amount in Naira."
    )

    return AMOUNT


async def get_rate(update, context):

    try:

        rate = float(
            update.message.text.replace(",", "").strip()
        )

        if rate <= 0:
            raise ValueError

    except ValueError:

        await update.message.reply_text(
            "Enter a valid exchange rate."
        )

        return RATE

    context.user_data["rate"] = rate

    await update.message.reply_text("Enter amount in USD.")

    return AMOUNT


async def get_amount(update, context):

    try:

        amount = abs(float(
            update.message.text
            .replace(",", "")
            .replace("₦", "")
            .replace("$", "")
            .strip()
        ))

        if amount <= 0:
            raise ValueError

    except ValueError:

        await update.message.reply_text(
            "Enter a valid amount."
        )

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

    amount = data["amount"]

    rate = data["rate"]

    naira = amount * rate

    if data["result"] == "LOSS":
        naira = -naira

    conn = connect()

    conn.execute("""

        INSERT INTO trades
        (
            user_id,
            date,
            symbol,
            side,
            result,
            currency,
            amount,
            rate,
            naira,
            mistake,
            note
        )

        VALUES (?,?,?,?,?,?,?,?,?,?,?)

    """, (

        OWNER_ID,

        datetime.now().strftime("%Y-%m-%d"),

        data["symbol"],

        data["side"],

        data["result"],

        data["currency"],

        amount,

        rate,

        naira,

        data["mistake"],

        update.message.text.strip()

    ))

    conn.commit()

    conn.close()

    current = get_balance(OWNER_ID)

    context.user_data.clear()

    await update.message.reply_text(

        "𝐓𝐑𝐀𝐃𝐄 𝐒𝐀𝐕𝐄𝐃 ✓\n\n"

        f"Account impact: {money(naira)}\n"

        f"Current balance: {money(current)}"

    )

    return ConversationHandler.END


# ==============================
# CANCEL TRADE
# ==============================

async def cancel(update, context):

    context.user_data.clear()

    await update.message.reply_text(
        "Trade entry cancelled."
    )

    return ConversationHandler.END


# ==============================
# WEB SERVER
# ==============================

def run_web():

    uvicorn.run(
        web,
        host="0.0.0.0",
        port=PORT,
        log_level="info"
    )


# ==============================
# START BOT
# ==============================

def main():

    if not TOKEN:

        raise RuntimeError(
            "BOT_TOKEN environment variable is missing."
        )

    setup()

    threading.Thread(
        target=run_web,
        daemon=True
    ).start()

    bot = ApplicationBuilder().token(TOKEN).build()

    conversation = ConversationHandler(

        entry_points=[

            CommandHandler("trade", trade),

            MessageHandler(
                filters.Regex("^➕ Record Trade$"),
                trade
            )

        ],

        states={

            SYMBOL: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    get_symbol
                )
            ],

            SIDE: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    get_side
                )
            ],

            RESULT: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    get_result
                )
            ],

            CURRENCY: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    get_currency
                )
            ],

            RATE: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    get_rate
                )
            ],

            AMOUNT: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    get_amount
                )
            ],

            MISTAKE: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    get_mistake
                )
            ],

            NOTE: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    get_note
                )
            ]

        },

        fallbacks=[
            CommandHandler("cancel", cancel)
        ],

        allow_reentry=True

    )

    bot.add_handler(CommandHandler("start", start))

    bot.add_handler(conversation)

    bot.run_polling()


if __name__ == "__main__":

    main()
