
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
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import (
    ApplicationBuilder, CommandHandler, MessageHandler, ConversationHandler,
    ContextTypes, filters
)

# =========================
# CONFIG
# =========================
TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TOKEN")
PORT = int(os.getenv("PORT", "8080"))
OWNER_ID = 8296807178
STARTING_BALANCE = 20000.0
TARGET = 1000000.0
DB = os.getenv("DATABASE_PATH", "journal.db")
WEBAPP_URL = "https://profx-trading-journal.fadehost.app"

SYMBOL, SIDE, RESULT, CURRENCY, RATE, AMOUNT, MISTAKE, NOTE = range(8)
web = FastAPI(title="PROF.X Private Trading Journal")


# =========================
# DATABASE
# =========================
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
                mistake TEXT DEFAULT '',
                note TEXT DEFAULT ''
            )
        """)


def money(value):
    return f"₦{value:,.2f}"


def save_trade(user_id, symbol, side, result, currency, amount, rate, mistake, note):
    naira = amount * rate
    if result == "LOSS":
        naira = -naira
    with connect() as conn:
        conn.execute("""
            INSERT INTO trades
            (user_id, date, symbol, side, result, currency, amount, rate, naira, mistake, note)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user_id, datetime.now().strftime("%Y-%m-%d"),
            symbol, side, result, currency, amount, rate, naira,
            mistake[:1000], note[:1000]
        ))
    return naira


def get_balance(user_id):
    with connect() as conn:
        net = conn.execute(
            "SELECT COALESCE(SUM(naira), 0) FROM trades WHERE user_id=?",
            (user_id,)
        ).fetchone()[0]
    return STARTING_BALANCE + net


# =========================
# TELEGRAM MINI APP AUTH
# =========================
def verify_telegram(init_data):
    if not TOKEN or not init_data:
        return False
    try:
        data = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = data.pop("hash", None)
        if not received_hash:
            return False

        check_string = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
        secret = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
        calculated = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calculated, received_hash):
            return False

        auth_date = int(data["auth_date"])
        now = datetime.now(timezone.utc).timestamp()
        if now - auth_date > 86400 or auth_date > now + 60:
            return False

        user = json.loads(data["user"])
        return int(user["id"]) == OWNER_ID
    except Exception:
        return False


def authorised(init_data):
    if not verify_telegram(init_data):
        raise HTTPException(status_code=403, detail="Private access only.")


# =========================
# DASHBOARD PAGE
# =========================
@web.get("/", response_class=HTMLResponse)
async def home():
    return HTMLResponse(r"""<!doctype html>
<html>
<head>
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PROF.X Private Journal</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
*{box-sizing:border-box}body{margin:0;padding:22px;background:#090b10;color:#f4f4f5;font-family:Arial,sans-serif}
.wrap{max-width:650px;margin:auto}.brand{font-size:13px;letter-spacing:3px;color:#a1a1aa}
h1{font-size:29px;margin:12px 0 5px}.sub,.muted{color:#9295a1;font-size:13px}
.panel,.box,.trade{background:#151923;border:1px solid #292e3a;border-radius:15px;padding:18px;margin-top:14px}
.amount{font-size:31px;font-weight:bold;margin-top:10px}.track{height:9px;background:#303543;border-radius:20px;overflow:hidden;margin:18px 0 8px}
.fill{height:100%;background:#54d69b;width:0}.grid{display:grid;grid-template-columns:1fr 1fr;gap:11px;margin-top:14px}
.small,label{font-size:11px;letter-spacing:1px;color:#aeb4c2}.value{font-size:19px;font-weight:bold;margin-top:8px}
.section{margin-top:25px;font-weight:bold;font-size:18px}input,select,textarea{width:100%;background:#090d15;color:white;border:1px solid #343b4b;border-radius:9px;padding:13px;margin:7px 0 14px;font-size:14px}
textarea{min-height:70px}button{background:#54d69b;color:#08110d;border:0;padding:14px;border-radius:10px;font-weight:bold;width:100%;margin-top:10px;font-size:14px}
button:disabled{opacity:.6}#status,#message{line-height:1.5;font-size:13px}
</style>
</head>
<body><div class="wrap">
<div class="brand">𝐏𝐑𝐎𝐅.𝐗 | PRIVATE JOURNAL</div>
<h1>₦20K → ₦1M</h1><div class="sub">LOGIC BEFORE PRECISION</div>
<div id="status" class="panel">Connecting to your private journal...</div>
<div id="content" style="display:none">
<div class="panel"><div class="small">CURRENT CAPITAL</div><div class="amount" id="balance">₦20,000.00</div>
<div class="track"><div class="fill" id="progress"></div></div><div class="muted" id="progressText">0% of target</div></div>
<div class="grid">
<div class="box"><div class="small">NET PROFIT / LOSS</div><div class="value" id="net">₦0</div></div>
<div class="box"><div class="small">WIN RATE</div><div class="value" id="winrate">0%</div></div>
<div class="box"><div class="small">TOTAL TRADES</div><div class="value" id="trades">0</div></div>
<div class="box"><div class="small">TRADING DAYS</div><div class="value" id="days">0</div></div></div>
<div class="section">➕ RECORD NEW TRADE</div><div class="panel"><form id="tradeForm">
<label>INSTRUMENT</label><select id="symbol"><option>XAUUSD</option><option>AUDUSD</option><option>BTCUSD</option><option>US30</option><option>NAS100</option><option>USDCHF</option><option>OTHER</option></select>
<label>TRADE DIRECTION</label><select id="side"><option>BUY</option><option>SELL</option></select>
<label>TRADE RESULT</label><select id="result"><option>WIN</option><option>LOSS</option></select>
<label>PROFIT / LOSS CURRENCY</label><select id="currency"><option value="NGN">NGN (Naira)</option><option value="USD">USD (Dollar)</option></select>
<div id="rateArea" style="display:none"><label>USD/NGN EXCHANGE RATE</label><input id="rate" type="number" min="0.01" step="any" placeholder="Enter exchange rate"></div>
<label>PROFIT / LOSS AMOUNT</label><input id="amount" type="number" min="0.01" step="any" placeholder="Enter amount" required>
<label>MISTAKE / FLAW</label><textarea id="mistake" placeholder="What mistake did you notice?"></textarea>
<label>LESSON LEARNED</label><textarea id="note" placeholder="What did you learn?"></textarea>
<button id="saveButton" type="submit">SAVE TRADE</button><div id="message"></div></form></div>
<div class="section">RECENT TRADES</div><div id="history"></div><button type="button" onclick="loadData()">↻ REFRESH DASHBOARD</button>
</div></div>
<script>
const tg=window.Telegram.WebApp;tg.ready();tg.expand();
const el=id=>document.getElementById(id);
el("currency").addEventListener("change",()=>{const usd=el("currency").value==="USD";el("rateArea").style.display=usd?"block":"none";el("rate").required=usd;});
async function api(url,options={}){return fetch(url,{...options,headers:{"X-Telegram-Init-Data":tg.initData,...(options.headers||{})}});}
async function loadData(){
 if(!tg.initData){el("status").innerText="Open this dashboard using the button inside your Prof.X Telegram bot.";return;}
 try{
  const r=await api("/api/dashboard");if(!r.ok)throw Error("Access denied");const d=await r.json();
  el("status").style.display="none";el("content").style.display="block";
  el("balance").innerText=d.balance;el("net").innerText=d.net;el("winrate").innerText=d.win_rate+"%";
  el("trades").innerText=d.total;el("days").innerText=d.days;el("progress").style.width=d.progress+"%";
  el("progressText").innerText=d.progress+"% of ₦1,000,000 target";
  el("history").replaceChildren();
  if(!d.history.length){const x=document.createElement("div");x.className="trade";x.innerText="No trades recorded yet.";el("history").appendChild(x);}
  d.history.forEach(t=>{const x=document.createElement("div");x.className="trade";const b=document.createElement("b");b.innerText=t.symbol+" · "+t.date;const p=document.createElement("div");p.innerText=t.side+" · "+t.result+" · "+t.impact;x.append(b,p);el("history").appendChild(x);});
 }catch(e){el("status").innerText="Unable to verify access. Reopen the dashboard from your Telegram bot.";}
}
el("tradeForm").addEventListener("submit",async e=>{
 e.preventDefault();const b=el("saveButton");b.disabled=true;b.innerText="SAVING...";el("message").innerText="";
 const currency=el("currency").value;
 const payload={symbol:el("symbol").value,side:el("side").value,result:el("result").value,currency,
 amount:Number(el("amount").value),rate:currency==="USD"?Number(el("rate").value):1,
 mistake:el("mistake").value,note:el("note").value};
 try{const r=await api("/api/trade",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
 const d=await r.json();if(!r.ok)throw Error(d.detail||"Unable to save trade.");
 el("message").innerText="✓ TRADE SAVED. Account impact: "+d.impact+". New balance: "+d.balance;
 el("tradeForm").reset();el("rateArea").style.display="none";el("rate").required=false;await loadData();
 }catch(err){el("message").innerText="Error: "+err.message;}finally{b.disabled=false;b.innerText="SAVE TRADE";}
});
loadData();
</script></body></html>""")


# =========================
# DASHBOARD API
# =========================
@web.get("/api/dashboard")
async def dashboard(x_telegram_init_data: str = Header(default="")):
    authorised(x_telegram_init_data)
    with connect() as conn:
        total, wins, net, days = conn.execute("""
            SELECT COUNT(*),
                   COALESCE(SUM(CASE WHEN result='WIN' THEN 1 ELSE 0 END),0),
                   COALESCE(SUM(naira),0),
                   COUNT(DISTINCT date)
            FROM trades WHERE user_id=?
        """, (OWNER_ID,)).fetchone()
        rows = conn.execute("""
            SELECT date,symbol,side,result,naira FROM trades
            WHERE user_id=? ORDER BY id DESC LIMIT 10
        """, (OWNER_ID,)).fetchall()
    current = STARTING_BALANCE + net
    return {
        "balance": money(current), "net": money(net),
        "win_rate": round(wins / total * 100, 1) if total else 0,
        "total": total, "days": days,
        "progress": round(max(0, min(100, current / TARGET * 100)), 2),
        "history": [{"date": r["date"], "symbol": r["symbol"], "side": r["side"],
                     "result": r["result"], "impact": money(r["naira"])} for r in rows]
    }


@web.post("/api/trade")
async def website_record_trade(payload: dict, x_telegram_init_data: str = Header(default="")):
    authorised(x_telegram_init_data)
    symbol = str(payload.get("symbol", "")).strip().upper()
    side = str(payload.get("side", "")).strip().upper()
    result = str(payload.get("result", "")).strip().upper()
    currency = str(payload.get("currency", "")).strip().upper()
    try:
        amount = float(payload.get("amount", 0))
        rate = float(payload.get("rate", 1))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid amount or exchange rate.")
    if not symbol or len(symbol) > 30:
        raise HTTPException(status_code=400, detail="Enter a valid instrument.")
    if side not in ("BUY", "SELL") or result not in ("WIN", "LOSS"):
        raise HTTPException(status_code=400, detail="Invalid direction or result.")
    if currency not in ("NGN", "USD"):
        raise HTTPException(status_code=400, detail="Currency must be NGN or USD.")
    if amount <= 0 or amount > 1_000_000_000_000:
        raise HTTPException(status_code=400, detail="Enter a valid amount.")
    if currency == "NGN":
        rate = 1
    if rate <= 0 or rate > 100_000_000:
        raise HTTPException(status_code=400, detail="Enter a valid exchange rate.")
    impact = save_trade(OWNER_ID, symbol, side, result, currency, amount, rate,
                        str(payload.get("mistake", "")), str(payload.get("note", "")))
    return {"success": True, "impact": money(impact), "balance": money(get_balance(OWNER_ID))}


# =========================
# TELEGRAM BOT
# =========================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        await update.effective_message.reply_text("Private journal. Access denied.")
        return
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("📊 OPEN PROF.X DASHBOARD", web_app=WebAppInfo(url=WEBAPP_URL))
    ]])
    trade_keyboard = ReplyKeyboardMarkup([[KeyboardButton("➕ Record Trade")]], resize_keyboard=True)
    await update.effective_message.reply_text(
        "𝐏𝐑𝐎𝐅.𝐗 | TRADING JOURNAL\n\nWelcome to your private ₦20K → ₦1M project.\n\nOpen your dashboard below.",
        reply_markup=keyboard
    )
    await update.effective_message.reply_text("Use the button below to record a trade.", reply_markup=trade_keyboard)


async def trade(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return ConversationHandler.END
    context.user_data.clear()
    await update.effective_message.reply_text("Which instrument? (e.g. XAUUSD, AUDUSD, BTCUSD or US30)")
    return SYMBOL


async def get_symbol(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["symbol"] = update.message.text.strip().upper()[:30]
    await update.message.reply_text("BUY or SELL?")
    return SIDE


async def get_side(update: Update, context: ContextTypes.DEFAULT_TYPE):
    value = update.message.text.strip().upper()
    if value not in ("BUY", "SELL"):
        await update.message.reply_text("Please enter BUY or SELL.")
        return SIDE
    context.user_data["side"] = value
    await update.message.reply_text("WIN or LOSS?")
    return RESULT


async def get_result(update: Update, context: ContextTypes.DEFAULT_TYPE):
    value = update.message.text.strip().upper()
    if value not in ("WIN", "LOSS"):
        await update.message.reply_text("Please enter WIN or LOSS.")
        return RESULT
    context.user_data["result"] = value
    await update.message.reply_text("NGN or USD?")
    return CURRENCY


async def get_currency(update: Update, context: ContextTypes.DEFAULT_TYPE):
    value = update.message.text.strip().upper()
    if value not in ("NGN", "USD"):
        await update.message.reply_text("Please enter NGN or USD.")
        return CURRENCY
    context.user_data["currency"] = value
    if value == "USD":
        await update.message.reply_text("Enter the USD/NGN exchange rate.")
        return RATE
    context.user_data["rate"] = 1.0
    await update.message.reply_text("Enter profit/loss amount in Naira (numbers only).")
    return AMOUNT


async def get_rate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        rate = float(update.message.text.replace(",", "").strip())
        if rate <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("Enter a valid exchange rate, e.g. 1500.")
        return RATE
    context.user_data["rate"] = rate
    await update.message.reply_text("Enter profit/loss amount in USD (numbers only).")
    return AMOUNT


async def get_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        amount = float(update.message.text.replace(",", "").strip())
        if amount <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("Enter a valid amount greater than zero.")
        return AMOUNT
    context.user_data["amount"] = amount
    await update.message.reply_text("What mistake did you notice? Type NONE if none.")
    return MISTAKE


async def get_mistake(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["mistake"] = update.message.text.strip()
    await update.message.reply_text("What lesson did you learn? Type NONE if none.")
    return NOTE


async def get_note(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = context.user_data
    data["note"] = update.message.text.strip()
    try:
        impact = save_trade(
            OWNER_ID, data["symbol"], data["side"], data["result"],
            data["currency"], data["amount"], data.get("rate", 1.0),
            data.get("mistake", ""), data["note"]
        )
        balance = get_balance(OWNER_ID)
        await update.message.reply_text(
            "✓ TRADE SAVED\n"
            f"Account impact: {money(impact)}\n"
            f"Current balance: {money(balance)}\n\n"
            "Use /start to return to your dashboard."
        )
    except Exception as exc:
        await update.message.reply_text("Could not save the trade. Please try again.")
        print("Trade save error:", repr(exc))
    context.user_data.clear()
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("Trade recording cancelled.")
    return ConversationHandler.END


# =========================
# START SERVER + BOT
# =========================
def run_web():
    uvicorn.run(web, host="0.0.0.0", port=PORT, log_level="info")


def main():
    if not TOKEN:
        raise RuntimeError("Missing BOT_TOKEN environment variable.")
    setup()
    threading.Thread(target=run_web, daemon=True).start()

    app = ApplicationBuilder().token(TOKEN).build()
    conversation = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex(r"^➕ Record Trade$"), trade)],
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
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
