import os
import json
import asyncio
from aiohttp import web
from telethon import TelegramClient, events
from telethon.sessions import StringSession
from telethon.errors import FloodWaitError, SessionPasswordNeededError
from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    ChatJoinRequestHandler,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

# --- Config ---
TITLE = os.getenv("TITLE", "Yaarwin")
BOT_TOKEN = os.getenv("BOT_TOKEN", "9065028572:AAE2ta4QkUt7xbAADfzWeX8XQh2B_lbPf1o").strip()
API_ID = int(os.getenv("API_ID", "37344308"))
API_HASH = os.getenv("API_HASH", "9d7572be2c44f726721ab4d1ba2e2bcd").strip()
PORT = int(os.getenv("PORT", "10000"))

ADMIN_USER_IDS = {
    int(uid.strip())
    for uid in os.getenv("ADMIN_USER_IDS", "").split(",")
    if uid.strip().isdigit()
}

STATE_FILE = "state.json"

STATE = {
    "string_session": os.getenv("TG_STRING_SESSION", "").strip(),
    "welcome_message": os.getenv(
        "WELCOME_MESSAGE",
        f"Thanks for joining {{first_name}}! Welcome to {TITLE} 🎉"
    ),
    "offline_message": os.getenv(
        "OFFLINE_MESSAGE",
        "Owner अभी offline है, कृपया बाद में संपर्क करें। 🙏"
    ),
    "join_message": os.getenv(
        "JOIN_MESSAGE",
        "नमस्ते {first_name}! आपने {channel} में जॉइन रिक्वेस्ट भेजी थी, "
        "इसलिए यह संदेश भेजा गया है। अगर आप ऐसे संदेश नहीं चाहते, तो कृपया इस चैट को ब्लॉक करें। 🙏"
    ),
    "offline_reply_enabled": False,
    "join_dm_enabled": False,
    "dm_delay": float(os.getenv("DM_DELAY_SECONDS", "4")),
}

user_client: TelegramClient | None = None
dm_lock = asyncio.Lock()
pending_logins: dict[int, dict] = {}
offline_replied: dict[int, float] = {}
OFFLINE_REPLY_COOLDOWN = 3600  # एक ही व्यक्ति को 1 घंटे में केवल एक बार offline जवाब


def save_state():
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(STATE, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[STATE SAVE ERROR] {e}")


def load_state():
    global STATE
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                STATE.update({k: v for k, v in data.items() if v is not None})
        except Exception as e:
            print(f"[STATE LOAD ERROR] {e}")


def is_admin(user_id: int) -> bool:
    if not ADMIN_USER_IDS:
        ADMIN_USER_IDS.add(user_id)
        return True
    return user_id in ADMIN_USER_IDS


async def register_user_client_handlers():
    """user_client पर offline auto-reply हैंडलर पंजीकृत करें (डुप्लीकेट से बचें)।"""
    if not user_client:
        return
    user_client.remove_event_handler(offline_reply_handler)
    user_client.add_event_handler(
        offline_reply_handler, events.NewMessage(incoming=True)
    )


async def offline_reply_handler(event):
    """निजी संदेश आने पर offline संदेश के साथ जवाब दें।"""
    if not event.is_private:
        return
    if event.out:
        return
    if not STATE.get("offline_reply_enabled", False):
        return

    sender = await event.get_sender()
    me = await user_client.get_me()
    if not sender or sender.bot or sender.id == me.id:
        return

    now = asyncio.get_event_loop().time()
    last = offline_replied.get(sender.id, 0)
    if now - last < OFFLINE_REPLY_COOLDOWN:
        return

    await asyncio.sleep(float(STATE["dm_delay"]))
    try:
        await event.reply(STATE["offline_message"])
        offline_replied[sender.id] = now
        print(f"[OFFLINE REPLY] {sender.id} को offline संदेश भेजा गया")
    except FloodWaitError as e:
        print(f"[OFFLINE FLOODWAIT] {e.seconds}s इंतज़ार")
        await asyncio.sleep(e.seconds + 1)
    except Exception as e:
        print(f"[OFFLINE REPLY FAILED] {sender.id}: {e}")


async def set_active_user_client(string_session: str) -> tuple[bool, str]:
    global user_client
    string_session = (string_session or "").strip()
    if not string_session:
        return False, "Session खाली है।"

    new_client = TelegramClient(StringSession(string_session), API_ID, API_HASH)
    await new_client.connect()
    if not await new_client.is_user_authorized():
        await new_client.disconnect()
        return False, "Session authorized नहीं है।"

    if user_client:
        try:
            await user_client.disconnect()
        except Exception:
            pass

    user_client = new_client
    STATE["string_session"] = string_session
    save_state()

    await register_user_client_handlers()

    me = await user_client.get_me()
    return True, f"✅ Logged in as: {me.first_name} ({me.id})"


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message:
        return
    await update.message.reply_text(
        f"👋 *{TITLE}*\n"
        f"`/login` — लॉगिन शुरू करें\n"
        f"`/setsession <string>` — StringSession सेट करें\n"
        f"`/setmsg <text>` — Welcome मैसेज सेट करें\n"
        f"`/setofflinemsg <text>` — Offline मैसेज सेट करें\n"
        f"`/setjoinmsg <text>` — Join request मैसेज सेट करें\n"
        f"`/offlinereply` — Offline auto-reply चालू/बंद करें\n"
        f"`/joindm` — Join request पर DM चालू/बंद करें\n"
        f"`/status` — स्टेटस देखें\n"
        f"`/cancel` — लॉगिन रद्द करें",
        parse_mode="Markdown",
    )


async def status_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not is_admin(user.id) or not update.message:
        return

    logged_in = False
    who = "Not logged in"
    if user_client and user_client.is_connected() and await user_client.is_user_authorized():
        me = await user_client.get_me()
        logged_in = True
        who = f"{me.first_name} ({me.id})"

    await update.message.reply_text(
        f"📊 *{TITLE} Status*\n"
        f"• User ID Login: `{'Active' if logged_in else 'Inactive'}` ({who})\n"
        f"• Delay: `{STATE['dm_delay']}s`\n"
        f"• Offline Auto-Reply: `{'ON' if STATE.get('offline_reply_enabled') else 'OFF'}`\n"
        f"• Join Request DM: `{'ON' if STATE.get('join_dm_enabled') else 'OFF'}`\n"
        f"• Welcome Msg:\n{STATE['welcome_message']}\n"
        f"• Offline Msg:\n{STATE['offline_message']}\n"
        f"• Join Msg:\n{STATE['join_message']}",
        parse_mode="Markdown",
    )


async def set_session_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return
    if not is_admin(user.id):
        await update.message.reply_text("❌ सिर्फ़ Admin सेशन सेट कर सकता है।")
        return

    raw_session = " ".join(context.args).strip()
    if not raw_session:
        await update.message.reply_text("इस्तेमाल: `/setsession <your_string_session>`")
        return

    try:
        ok, info = await set_active_user_client(raw_session)
        await update.message.reply_text(info)
    except Exception as e:
        await update.message.reply_text(f"❌ Session Error: `{e}`", parse_mode="Markdown")


async def login_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return
    if not is_admin(user.id):
        await update.message.reply_text("❌ सिर्फ़ Admin ही लॉगिन कर सकता है।")
        return

    old = pending_logins.get(user.id)
    if old and old.get("client"):
        try:
            await old["client"].disconnect()
        except Exception:
            pass

    client = TelegramClient(StringSession(), API_ID, API_HASH)
    await client.connect()

    pending_logins[user.id] = {
        "step": "phone",
        "client": client,
    }
    await update.message.reply_text(
        "📱 अपना **Phone Number** (country code के साथ, जैसे `+919876543210`) भेजें:",
        parse_mode="Markdown",
    )


async def cancel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return
    pending = pending_logins.pop(user.id, None)
    if pending and pending.get("client"):
        try:
            await pending["client"].disconnect()
        except Exception:
            pass
    await update.message.reply_text("✅ प्रक्रिया रद्द कर दी गई।")


async def set_msg_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return
    if not is_admin(user.id):
        await update.message.reply_text("❌ सिर्फ़ Admin मैसेज बदल सकता है।")
        return

    new_msg = " ".join(context.args).strip()
    if not new_msg:
        await update.message.reply_text("इस्तेमाल: `/setmsg Thanks for joining {first_name}!`")
        return

    STATE["welcome_message"] = new_msg
    save_state()
    await update.message.reply_text(f"✅ नया Welcome मैसेज सेट हो गया:\n\n{STATE['welcome_message']}")


async def set_offline_msg_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return
    if not is_admin(user.id):
        await update.message.reply_text("❌ सिर्फ़ Admin मैसेज बदल सकता है।")
        return

    new_msg = " ".join(context.args).strip()
    if not new_msg:
        await update.message.reply_text(
            "इस्तेमाल: `/setofflinemsg Owner अभी offline है, कृपया बाद में संपर्क करें`"
        )
        return

    STATE["offline_message"] = new_msg
    save_state()
    await update.message.reply_text(f"✅ नया Offline मैसेज सेट हो गया:\n\n{STATE['offline_message']}")


async def set_join_msg_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return
    if not is_admin(user.id):
        await update.message.reply_text("❌ सिर्फ़ Admin मैसेज बदल सकता है।")
        return

    new_msg = " ".join(context.args).strip()
    if not new_msg:
        await update.message.reply_text(
            "इस्तेमाल: `/setjoinmsg नमस्ते {first_name}! {channel} में जॉइन करने के लिए धन्यवाद`"
        )
        return

    STATE["join_message"] = new_msg
    save_state()
    await update.message.reply_text(f"✅ नया Join मैसेज सेट हो गया:\n\n{STATE['join_message']}")


async def toggle_offline_reply_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return
    if not is_admin(user.id):
        await update.message.reply_text("❌ सिर्फ़ Admin यह बदल सकता है।")
        return

    if not user_client or not await user_client.is_user_authorized():
        await update.message.reply_text("⚠️ पहले अपना खाता लॉगिन करें (`/login` या `/setsession`).")
        return

    STATE["offline_reply_enabled"] = not STATE.get("offline_reply_enabled", False)
    save_state()
    status = "चालू ✅" if STATE["offline_reply_enabled"] else "बंद ❌"
    await update.message.reply_text(f"Offline स्वचालित उत्तर: {status}")


async def toggle_join_dm_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user or not update.message:
        return
    if not is_admin(user.id):
        await update.message.reply_text("❌ सिर्फ़ Admin यह बदल सकता है।")
        return

    if not user_client or not await user_client.is_user_authorized():
        await update.message.reply_text("⚠️ पहले अपना खाता लॉगिन करें (`/login` या `/setsession`).")
        return

    STATE["join_dm_enabled"] = not STATE.get("join_dm_enabled", False)
    save_state()
    status = "चालू ✅" if STATE["join_dm_enabled"] else "बंद ❌"
    await update.message.reply_text(
        f"Join Request पर DM: {status}\n\n"
        f"⚠️ ध्यान दें: यह सुविधा आपके व्यक्तिगत खाते को स्पैम रिपोर्ट से प्रतिबंधित कर सकती है। "
        f"केवल कम लोगों पर, स्पष्ट संदेश के साथ उपयोग करें।"
    )


async def text_input_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
        return
    user = update.effective_user
    if not user or user.id not in pending_logins:
        return

    flow = pending_logins[user.id]
    step = flow["step"]
    client: TelegramClient = flow["client"]
    text = update.message.text.strip()

    try:
        if step == "phone":
            phone = text.replace(" ", "")
            if not client.is_connected():
                await client.connect()

            sent = await client.send_code_request(phone)
            delivery_type = type(sent.type).__name__
            flow["phone"] = phone
            flow["phone_code_hash"] = sent.phone_code_hash
            flow["step"] = "otp"

            print(f"[LOGIN DEBUG] Phone={phone} | Type={delivery_type} | Hash={sent.phone_code_hash}")
            await update.message.reply_text(
                f"🔐 Code request processed.\n"
                f"• Delivery Type: `{delivery_type}`\n"
                f"अपना OTP भेजें (रिक्त स्थान के साथ, जैसे `1 2 3 4 5`, ताकि Telegram इसे साझा कोड न समझे):",
                parse_mode="Markdown",
            )

        elif step == "otp":
            otp = text.replace(" ", "").replace("-", "")
            try:
                await client.sign_in(
                    phone=flow["phone"],
                    code=otp,
                    phone_code_hash=flow.get("phone_code_hash"),
                )
            except SessionPasswordNeededError:
                flow["step"] = "2fa"
                await update.message.reply_text("🔑 **2FA Password** भेजें:")
                return

            saved_str = client.session.save()
            pending_logins.pop(user.id, None)
            await client.disconnect()

            ok, info = await set_active_user_client(saved_str)
            await update.message.reply_text(f"{info}\n\nSession:\n`{saved_str}`", parse_mode="Markdown")

        elif step == "2fa":
            await client.sign_in(password=text)
            saved_str = client.session.save()
            pending_logins.pop(user.id, None)
            await client.disconnect()

            ok, info = await set_active_user_client(saved_str)
            await update.message.reply_text(f"{info}\n\nSession:\n`{saved_str}`", parse_mode="Markdown")

    except Exception as e:
        pending_logins.pop(user.id, None)
        try:
            await client.disconnect()
        except Exception:
            pass
        print(f"[LOGIN ERROR] {type(e).__name__}: {e}")
        await update.message.reply_text(
            f"❌ Login Error (`{type(e).__name__}`): `{e}`",
            parse_mode="Markdown",
        )


async def send_dm_from_user_id(target_user_id: int, text: str):
    global user_client
    if not user_client:
        print("[USER DM FAILED] Koi User ID logged in nahi hai.")
        return

    async with dm_lock:
        try:
            if not user_client.is_connected():
                await user_client.connect()

            await user_client.send_message(target_user_id, text)
            print(f"[USER DM SENT] ({TITLE}) User ID -> {target_user_id}")
            await asyncio.sleep(float(STATE["dm_delay"]))

        except FloodWaitError as e:
            print(f"[USER FLOODWAIT] {e.seconds}s wait kar raha hai...")
            await asyncio.sleep(e.seconds + 1)
        except Exception as e:
            print(f"[USER DM FAILED] Target {target_user_id}: {e}")


async def handle_join_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    req = update.chat_join_request
    if not req:
        return

    # स्विच जांचें: join request पर DM भेजना चालू है या नहीं
    if not STATE.get("join_dm_enabled", False):
        print(f"[JOIN REQUEST] {req.from_user.id} की रिक्वेस्ट आई, लेकिन join DM बंद है।")
        return

    user = req.from_user
    chat = req.chat
    template = STATE["join_message"]

    try:
        msg = template.format(
            name=user.full_name or "User",
            first_name=user.first_name or "User",
            channel=chat.title or "Channel",
            title=TITLE,
        )
    except Exception:
        msg = template

    asyncio.create_task(send_dm_from_user_id(user.id, msg))


# --- Render Web Server ---
async def health_handler(request: web.Request) -> web.Response:
    return web.Response(text=f"{TITLE} is running!")


async def start_web_server():
    app_web = web.Application()
    app_web.router.add_get("/", health_handler)
    app_web.router.add_get("/health", health_handler)

    runner = web.AppRunner(app_web)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    print(f"[WEB] {TITLE} listening on port {PORT}")


async def main():
    load_state()
    await start_web_server()

    if STATE.get("string_session"):
        ok, info = await set_active_user_client(STATE["string_session"])
        print(f"[STARTUP SESSION] {info}")

    tg_app = ApplicationBuilder().token(BOT_TOKEN).build()
    tg_app.add_handler(CommandHandler("start", start_cmd))
    tg_app.add_handler(CommandHandler("status", status_cmd))
    tg_app.add_handler(CommandHandler("login", login_cmd))
    tg_app.add_handler(CommandHandler("setsession", set_session_cmd))
    tg_app.add_handler(CommandHandler("cancel", cancel_cmd))
    tg_app.add_handler(CommandHandler("setmsg", set_msg_cmd))
    tg_app.add_handler(CommandHandler("setofflinemsg", set_offline_msg_cmd))
    tg_app.add_handler(CommandHandler("setjoinmsg", set_join_msg_cmd))
    tg_app.add_handler(CommandHandler("offlinereply", toggle_offline_reply_cmd))
    tg_app.add_handler(CommandHandler("joindm", toggle_join_dm_cmd))
    tg_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_input_handler))
    tg_app.add_handler(ChatJoinRequestHandler(handle_join_request))

    await tg_app.initialize()
    await tg_app.start()
    await tg_app.updater.start_polling(
        allowed_updates=["message", "chat_join_request"]
    )
    print(f"[BOT] {TITLE} ready!")

    try:
        while True:
            await asyncio.sleep(3600)
    finally:
        await tg_app.updater.stop()
        await tg_app.stop()
        await tg_app.shutdown()
        if user_client:
            await user_client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
