
import os
import sqlite3
import json
import hmac
import hashlib
import threading
import logging
from datetime import datetime, timezone
from urllib.parse import parse_qsl

import uvicorn
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse

from telegram import (
    Update,
    WebAppInfo,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    KeyboardButton,
)
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ConversationHandler,
    ContextTypes,
    filters,
)

# ===================== CONFIG =====================

TOKEN = os.getenv("BOT_TOKEN")
PORT = int(os.getenv("PORT", "8080"))

OWNER_ID = 8296807178

STARTING_BALANCE = 20000.0
TARGET = 1000000.0

DB = "journal.db"

WEBAPP_URL = "https://profx-trading-journal.fadehost.app"

SYMBOL, SIDE, RESULT, CURRENCY, RATE, AMOUNT, MISTAKE, NOTE = range(8)

web = FastAPI()

logging.basicConfig(level=logging.INFO)


# ===================== DATABASE =====================

def connect():
    conn = sqlite3.connect(DB, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def setup():
    with connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                date TEXT NOT NULL,
                symbol TEXT NOT NULL,
                side TEXT NOT NULL,
                result TEXT NOT NULL,
                currency TEXT NOT NULL,
                amount REAL NOT NULL,
                rate REAL NOT NULL,
                naira REAL NOT NULL,
                mistake TEXT,
                note TEXT
            )
        """)


def money(value):
    return f"₦{float(value):,.2f}"


def get_balance(user_id):
    with connect() as conn:
        net = conn.execute(
            "SELECT COALESCE(SUM(naira), 0) FROM trades WHERE user_id=?",
            (user_id,),
        ).fetchone()[0]

    return STARTING_BALANCE + float(net)


# ===================== TELEGRAM AUTH =====================

def verify_telegram(init_data):
    if not TOKEN or not init_data:
        return False

    try:
        data = dict(parse_qsl(init_data, keep_blank_values=True))

        received_hash = data.pop("hash", None)

        if not received_hash:
            return False

        check_string = "\n".join(
            f"{key}={value}" for key, value in sorted(data.items())
        )

        secret = hmac.new(
            b"WebAppData",
            TOKEN.encode(),
            hashlib.sha256,
        ).digest()

        calculated = hmac.new(
            secret,
            check_string.encode(),
            hashlib.sha256,
        ).hexdigest()

        if not hmac.compare_digest(calculated, received_hash):
            return False

        auth_date = int(data["auth_date"])

        now = datetime.now(timezone.utc).timestamp()

        if now - auth_date > 86400 or auth_date > now + 60:
            return False

        user = json.loads(data["user"])

        return int(user["id"]) == OWNER_ID

    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return False


def authorised(init_data):
    if not verify_telegram(init_data):
        raise HTTPException(
            status_code=403,
            detail="Private access only. Open this from your Prof.X Telegram bot.",
        )


# ===================== DASHBOARD PAGE =====================

@web.get("/", response_class=HTMLResponse)
async def home():

    return HTMLResponse(r'''<!doctype html>
<html>
<head>
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PROF.X Journal</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>

<style>
*{box-sizing:border-box}
body{margin:0;padding:20px;background:#090b10;color:#f4f4f5;font-family:Arial,sans-serif}
.wrap{max-width:650px;margin:auto}
.brand{font-size:13px;letter-spacing:3px;color:#aaa}
h1{font-size:29px;margin:12px 0 5px}
.sub,.muted{color:#9295a1;font-size:13px}
.panel,.tile,.trade{background:#151923;border:1px solid #292e3a;border-radius:15px;padding:17px;margin-top:14px}
.panel{padding:22px}
.small{font-size:11px;letter-spacing:1px;color:#9295a1}
.amount{font-size:31px;font-weight:bold;margin:9px 0}
.track{height:9px;background:#303543;border-radius:10px;overflow:hidden;margin:16px 0 8px}
.fill{height:100%;background:#54d69b;width:0}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:12px}
.value{font-size:19px;font-weight:bold;margin-top:7px}
.section{font-size:18px;font-weight:bold;margin-top:25px}
label{display:block;font-size:12px;letter-spacing:1px;color:#b8bdc9;margin-top:12px}
input,select,textarea{width:100%;background:#090d15;color:white;border:1px solid #343b4b;border-radius:9px;padding:13px;margin-top:7px;font-size:14px}
textarea{min-height:70px}
button{width:100%;background:#54d69b;color:#08110d;border:0;border-radius:9px;padding:14px;font-weight:bold;margin-top:15px}
button:disabled{opacity:.6}
.trade{font-size:13px;line-height:1.6}
#status{line-height:1.6}
</style>
</head>

<body>
<div class="wrap">

<div class="brand">𝐏𝐑𝐎𝐅.𝐗 | PRIVATE JOURNAL</div>

<h1>₦20K → ₦1M</h1>
<div class="sub">LOGIC BEFORE PRECISION</div>

<div class="panel" id="status">
Connecting to your private journal...
</div>

<div id="content" style="display:none">

<div class="panel">
<div class="small">CURRENT CAPITAL</div>
<div class="amount" id="balance">₦20,000.00</div>
<div class="track"><div class="fill" id="progress"></div></div>
<div class="muted" id="progressText">0% of target</div>
</div>

<div class="grid">

<div class="tile">
<div class="small">NET PROFIT / LOSS</div>
<div class="value" id="net">₦0</div>
</div>

<div class="tile">
<div class="small">WIN RATE</div>
<div class="value" id="winrate">0%</div>
</div>

<div class="tile">
<div class="small">TOTAL TRADES</div>
<div class="value" id="trades">0</div>
</div>

<div class="tile">
<div class="small">TRADING DAYS</div>
<div class="value" id="days">0</div>
</div>

</div>

<div class="section">➕ RECORD NEW TRADE</div>

<div class="panel">

<form id="tradeForm">

<label>INSTRUMENT</label>
<select id="symbol">
<option>XAUUSD</option>
<option>AUDUSD</option>
<option>BTCUSD</option>
<option>US30</option>
<option>NAS100</option>
<option>USDCHF</option>
<option>OTHER</option>
</select>

<label>TRADE DIRECTION</label>
<select id="side">
<option>BUY</option>
<option>SELL</option>
</select>

<label>TRADE RESULT</label>
<select id="result">
<option>WIN</option>
<option>LOSS</option>
</select>

<label>PROFIT / LOSS CURRENCY</label>
<select id="currency" onchange="toggleRate()">
<option value="NGN">NGN (Naira)</option>
<option value="USD">USD (Dollar)</option>
</select>

<div id="rateArea" style="display:none">
<label>USD/NGN EXCHANGE RATE</label>
<input id="rate" type="number" min="0.01" step="any" placeholder="Enter exchange rate">
</div>

<label>PROFIT / LOSS AMOUNT</label>
<input id="amount" type="number" min="0.01" step="any" placeholder="Enter amount" required>

<label>MISTAKE / FLAW</label>
<textarea id="mistake" placeholder="What mistake did you notice?"></textarea>

<label>LESSON LEARNED</label>
<textarea id="note" placeholder="What did you learn?"></textarea>

<button id="saveButton" type="submit">SAVE TRADE</button>

<div id="tradeMessage" class="muted"></div>

</form>
</div>

<div class="section">RECENT TRADES</div>
<div id="history"></div>

<button type="button" onclick="loadData()">↻ REFRESH DASHBOARD</button>

</div>
</div>

<script>

const tg = window.Telegram.WebApp;

tg.ready();
tg.expand();

function toggleRate() {
    const usd = document.getElementById("currency").value === "USD";

    document.getElementById("rateArea").style.display =
        usd ? "block" : "none";

    document.getElementById("rate").required = usd;
}

async function apiRequest(url, options = {}) {
    return fetch(url, {
        ...options,
        headers: {
            "X-Telegram-Init-Data": tg.initData,
            ...(options.headers || {})
        }
    });
}

async function loadData() {
    const status = document.getElementById("status");

    if (!tg.initData) {
        status.innerText =
            "Please open this dashboard using the button inside your Prof.X Telegram bot.";
        return;
    }

    try {
        const response = await apiRequest("/api/dashboard");

        if (!response.ok) {
            throw new Error("Access denied");
        }

        const d = await response.json();

        status.style.display = "none";
        document.getElementById("content").style.display = "block";

        document.getElementById("balance").innerText = d.balance;
        document.getElementById("net").innerText = d.net;
        document.getElementById("winrate").innerText = d.win_rate + "%";
        document.getElementById("trades").innerText = d.total;
        document.getElementById("days").innerText = d.days;

        document.getElementById("progress").style.width = d.progress + "%";

        document.getElementById("progressText").innerText =
            d.progress + "% of ₦1,000,000 target";

        const history = document.getElementById("history");

        history.replaceChildren();

        if (!d.history.length) {
            const empty = document.createElement("div");
            empty.className = "trade";
            empty.innerText = "No trades recorded yet.";
            history.appendChild(empty);
        } else {
            d.history.forEach(t => {
                const item = document.createElement("div");
                item.className = "trade";

                const heading = document.createElement("b");
                heading.innerText = t.symbol + " · " + t.date;

                const details = document.createElement("div");
                details.innerText =
                    t.side + " · " + t.result + " · " + t.impact;

                item.append(heading, details);
                history.appendChild(item);
            });
        }

    } catch (error) {
        status.innerText =
            "Unable to verify access. Close this page and reopen it from your Prof.X Telegram bot.";
    }
}

document.getElementById("tradeForm").addEventListener("submit", async e => {

    e.preventDefault();

    const button = document.getElementById("saveButton");
    const message = document.getElementById("tradeMessage");
    const currency = document.getElementById("currency").value;

    const payload = {
        symbol: document.getElementById("symbol").value,
        side: document.getElementById("side").value,
        result: document.getElementById("result").value,
        currency: currency,
        amount: Number(document.getElementById("amount").value),
        rate: currency === "USD"
            ? Number(document.getElementById("rate").value)
            : 1,
        mistake: document.getElementById("mistake").value,
        note: document.getElementById("note").value
    };

    button.disabled = true;
    button.innerText = "SAVING...";
    message.innerText = "";

    try {
        const response = await apiRequest("/api/trade", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(payload)
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.detail || "Unable to save trade.");
        }

        message.innerText =
            "✓ TRADE SAVED. Account impact: " +
            data.impact +
            ". New balance: " +
            data.balance;

        document.getElementById("tradeForm").reset();

        toggleRate();

        await loadData();

    } catch (error) {
        message.innerText = "Error: " + error.message;

    } finally {
        button.disabled = false;
        button.innerText = "SAVE TRADE";
    }
});

loadData();

</script>
</body>
</html>''')


# ===================== DASHBOARD API =====================

@web.get("/api/dashboard")
async def dashboard(x_telegram_init_data: str = Header(default="")):

    authorised(x_telegram_init_data)

    with connect() as conn:

        total, wins, net, days = conn.execute("""
            SELECT
                COUNT(*),
                COALESCE(SUM(CASE WHEN result='WIN' THEN 1 ELSE 0 END),0),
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

    total = int(total)

    win_rate = round(wins / total * 100, 1) if total else 0

    current = STARTING_BALANCE + float(net)

    progress = round(
        max(0, min(100, current / TARGET * 100)),
        2
    )

    return {
        "balance": money(current),
        "net": money(net),
        "win_rate": win_rate,
        "total": total,
        "days": int(days),
        "progress": progress,
        "history": [
            {
                "date": r["date"],
                "symbol": r["symbol"],
                "side": r["side"],
                "result": r["result"],
                "impact": money(r["naira"]),
            }
            for r in rows
        ],
    }


# ===================== WEBSITE TRADE API =====================

@web.post("/api/trade")
async def website_record_trade(
    payload: dict,
    x_telegram_init_data: str = Header(default=""),
):

    authorised(x_telegram_init_data)

    symbol = str(payload.get("symbol", "")).strip().upper()
    side = str(payload.get("side", "")).strip().upper()
    result = str(payload.get("result", "")).strip().upper()
    currency = str(payload.get("currency", "")).strip().upper()

    try:
        amount = float(payload.get("amount", 0))
        rate = float(payload.get("rate", 1))
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=400,
            detail="Invalid amount or exchange rate.",
        )

    if not symbol or len(symbol) > 30:
        raise HTTPException(status_code=400, detail="Enter a valid instrument.")

    if side not in ("BUY", "SELL"):
        raise HTTPException(status_code=400, detail="Direction must be BUY or SELL.")

    if result not in ("WIN", "LOSS"):
        raise HTTPException(status_code=400, detail="Result must be WIN or LOSS.")

    if currency not in ("NGN", "USD"):
        raise HTTPException(status_code=400, detail="Currency must be NGN or USD.")

    if not (0 < amount <= 1_000_000_000_000):
        raise HTTPException(status_code=400, detail="Enter a valid amount.")

    if currency == "NGN":
        rate = 1

    if not (0 < rate <= 100_000_000):
        raise HTTPException(status_code=400, detail="Enter a valid exchange rate.")

    mistake = str(payload.get("mistake", "")).strip()[:1000]
    note = str(payload.get("note", "")).strip()[:1000]

    naira = amount * rate * (1 if result == "WIN" else -1)

    with connect() as conn:
        conn.execute("""
            INSERT INTO trades
            (user_id,date,symbol,side,result,currency,amount,rate,naira,mistake,note)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
        """, (
            OWNER_ID,
            datetime.now().strftime("%Y-%m-%d"),
            symbol,
            side,
            result,
            currency,
            amount,
            rate,
            naira,
            mistake,
            note,
        ))

    return {
        "success": True,
        "impact": money(naira),
        "balance": money(get_balance(OWNER_ID)),
    }


# ===================== TELEGRAM BOT =====================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    if update.effective_user.id != OWNER_ID:
        await update.effective_message.reply_text("Private journal. Access denied.")
        return

    dashboard_keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton(
            "📊 OPEN PROF.X DASHBOARD",
            web_app=WebAppInfo(url=WEBAPP_URL),
        )
    ]])

    trade_keyboard = ReplyKeyboardMarkup(
        [[KeyboardButton("➕ Record Trade")]],
        resize_keyboard=True,
    )

    await update.effective_message.reply_text(
        "𝐏𝐑𝐎𝐅.𝐗 | TRADING JOURNAL\n\n"
        "Welcome to your private ₦20K → ₦1M project.\n\n"
        "Open your dashboard below.",
        reply_markup=dashboard_keyboard,
    )

    await update.effective_message.reply_text(
        "Use the button below to record a trade.",
        reply_markup=trade_keyboard,
    )


# ===================== TRADE RECORDING =====================

async def trade(update: Update, context: ContextTypes.DEFAULT_TYPE):

    if update.effective_user.id != OWNER_ID:
        return ConversationHandler.END

    context.user_data.clear()

    await update.effective_message.reply_text(
        "Which instrument? Enter XAUUSD, AUDUSD, BTCUSD or US30."
    )

    return SYMBOL


async def get_symbol(update: Update, context: ContextTypes.DEFAULT_TYPE):

    value = update.effective_message.text.strip().upper()

    if not value or len(value) > 30:
        await update.effective_message.reply_text("Enter a valid instrument.")
        return SYMBOL

    context.user_data["symbol"] = value

    await update.effective_message.reply_text("BUY or SELL?")

    return SIDE


async def get_side(update: Update, context: ContextTypes.DEFAULT_TYPE):

    value = update.effective_message.text.strip().upper()

    if value not in ("BUY", "SELL"):
        await update.effective_message.reply_text("Enter BUY or SELL.")
        return SIDE

    context.user_data["side"] = value

    await update.effective_message.reply_text("WIN or LOSS?")

    return RESULT


async def get_result(update: Update, context: ContextTypes.DEFAULT_TYPE):

    value = update.effective_message.text.strip().upper()

    if value not in ("WIN", "LOSS"):
        await update.effective_message.reply_text("Enter WIN or LOSS.")
        return RESULT

    context.user_data["result"] = value

    await update.effective_message.reply_text("NGN or USD?")

    return CURRENCY


async def get_currency(update: Update, context: ContextTypes.DEFAULT_TYPE):

    value = update.effective_message.text.strip().upper()

    if value not in ("NGN", "USD"):
        await update.effective_message.reply_text("Enter NGN or USD.")
        return CURRENCY

    context.user_data["currency"] = value

    if value == "USD":
        await update.effective_message.reply_text("Enter USD/NGN exchange rate.")
        return RATE

    context.user_data["rate"] = 1.0

    await update.effective_message.reply_text("Enter profit/loss amount in Naira.")

    return AMOUNT


async def get_rate(update: Update, context: ContextTypes.DEFAULT_TYPE):

    try:
        rate = float(update.effective_message.text.replace(",", "").strip())

        if rate <= 0:
            raise ValueError

    except ValueError:
        await update.effective_message.reply_text("Enter a valid exchange rate.")
        return RATE

    context.user_data["rate"] = rate

    await update.effective_message.reply_text("Enter profit/loss amount in USD.")

    return AMOUNT


async def get_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):

    try:
        amount = float(
            update.effective_message.text
            .replace(",", "")
            .replace("₦", "")
            .replace("$", "")
            .strip()
        )

        if amount <= 0:
            raise ValueError

    except ValueError:
        await update.effective_message.reply_text("Enter a valid amount.")
        return AMOUNT

    context.user_data["amount"] = amount

    await update.effective_message.reply_text(
        "What mistake did you notice? Type NONE if none."
    )

    return MISTAKE


async def get_mistake(upda