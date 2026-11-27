import os
import json
import asyncio
import threading
import time
from flask import Flask
import telebot
from telebot import types
from telethon import TelegramClient, events
from telethon.sessions import StringSession
from telethon.errors import FloodWaitError, SessionPasswordNeededError

# ==================== CONFIG ====================
TITLE = os.getenv("TITLE", "Yaarwin")
BOT_TOKEN = os.getenv("BOT_TOKEN", "9203167259:AAEpEgaUJP3f39mpAAUM3oOMHGeS2obBgqA").strip()
API_ID = int(os.getenv("API_ID", "35055508"))
API_HASH = os.getenv("API_HASH", "e5b9b02c6a3e789158d243fd2a0e24b4").strip()
PORT = int(os.getenv("PORT", "10000"))

# 🔐 सिर्फ तुम admin हो — हार्डकोडेड
ADMIN_USER_IDS = {8498419947}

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

# ==================== GLOBALS ====================
bot = telebot.TeleBot(BOT_TOKEN)
flask_app = Flask(__name__)

user_client: TelegramClient | None = None
telethon_loop: asyncio.AbstractEventLoop | None = None
dm_lock: asyncio.Lock | None = None
pending_logins: dict[int, dict] = {}
offline_replied: dict[int, float] = {}
OFFLINE_REPLY_COOLDOWN = 3600  # 1 घंटा


# ==================== STATE HELPERS ====================
def save_state():
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(STATE, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[STATE SAVE ERROR] {e}")


def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                STATE.update({k: v for k, v in data.items() if v is not None})
        except Exception as e:
            print(f"[STATE LOAD ERROR] {e}")


def is_admin(user_id: int) -> bool:
    """सिर्फ हार्डकोडेड admin ID ही admin है।"""
    return user_id in ADMIN_USER_IDS


# ==================== TELETHON ASYNC HELPERS ====================
async def _is_logged_in() -> bool:
    return bool(user_client and await user_client.is_user_authorized())


async def _set_active_user_client(string_session: str) -> tuple[bool, str]:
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

    user_client.add_event_handler(_offline_reply_handler, events.NewMessage(incoming=True))

    me = await user_client.get_me()
    return True, f"✅ Logged in as: {me.first_name} ({me.id})"


async def _offline_reply_handler(event):
    if not event.is_private or event.out:
        return
    if not STATE.get("offline_reply_enabled", False):
        return

    sender = await event.get_sender()
    me = await user_client.get_me()
    if not sender or sender.bot or sender.id == me.id:
        return

    now = asyncio.get_event_loop().time()
    if now - offline_replied.get(sender.id, 0) < OFFLINE_REPLY_COOLDOWN:
        return

    await asyncio.sleep(float(STATE["dm_delay"]))
    try:
        await event.reply(STATE["offline_message"])
        offline_replied[sender.id] = now
        print(f"[OFFLINE REPLY] {sender.id}")
    except FloodWaitError as e:
        print(f"[OFFLINE FLOODWAIT] {e.seconds}s")
        await asyncio.sleep(e.seconds + 1)
    except Exception as e:
        print(f"[OFFLINE REPLY FAILED] {e}")


async def _send_dm(target_user_id: int, text: str):
    global dm_lock
    if not user_client:
        print("[DM FAILED] user_client not logged in")
        return
    async with dm_lock:
        try:
            if not user_client.is_connected():
                await user_client.connect()
            await user_client.send_message(target_user_id, text)
            print(f"[DM SENT] -> {target_user_id}")
            await asyncio.sleep(float(STATE["dm_delay"]))
        except FloodWaitError as e:
            print(f"[DM FLOODWAIT] {e.seconds}s")
            await asyncio.sleep(e.seconds + 1)
        except Exception as e:
            print(f"[DM FAILED] {target_user_id}: {e}")


# ==================== BRIDGE: sync -> async ====================
def run_async(coro):
    if telethon_loop is None:
        raise RuntimeError("Telethon loop not started")
    future = asyncio.run_coroutine_threadsafe(coro, telethon_loop)
    return future.result(timeout=120)


# ==================== TELETHON THREAD ====================
def start_telethon_loop():
    global telethon_loop, dm_lock
    telethon_loop = asyncio.new_event_loop()
    asyncio.set_event_loop(telethon_loop)
    dm_lock = asyncio.Lock()

    if STATE.get("string_session"):
        try:
            ok, info = run_async(_set_active_user_client(STATE["string_session"]))
            print(f"[STARTUP SESSION] {info}")
        except Exception as e:
            print(f"[STARTUP SESSION ERROR] {e}")

    telethon_loop.run_forever()


# ==================== FLASK ====================
@flask_app.route("/")
@flask_app.route("/health")
def health():
    return f"{TITLE} is running!"


# ==================== ADMIN GUARD ====================
def admin_only(func):
    def wrapper(message: types.Message, *args, **kwargs):
        if not is_admin(message.from_user.id):
            bot.reply_to(message, "⛔ यह command सिर्फ owner के लिए है।")
            return
        return func(message, *args, **kwargs)
    wrapper.__name__ = func.__name__
    return wrapper


# ==================== BOT COMMANDS ====================
@bot.message_handler(commands=["start"])
def cmd_start(message: types.Message):
    if not is_admin(message.from_user.id):
        bot.reply_to(message, f"👋 {TITLE} में आपका स्वागत है!")
        return
    bot.reply_to(
        message,
        f"👑 *{TITLE} — Owner Panel*\n\n"
        f"/login — लॉगिन शुरू करें\n"
        f"/setsession <string> — StringSession सेट करें\n"
        f"/setmsg <text> — Welcome मैसेज\n"
        f"/setofflinemsg <text> — Offline मैसेज\n"
        f"/setjoinmsg <text> — Join request मैसेज\n"
        f"/offlinereply — Offline auto-reply चालू/बंद\n"
        f"/joindm — Join request पर DM चालू/बंद\n"
        f"/status — स्टेटस\n"
        f"/cancel — लॉगिन रद्द करें",
        parse_mode="Markdown",
    )


@bot.message_handler(commands=["status"])
@admin_only
def cmd_status(message: types.Message):
    logged_in = False
    who = "Not logged in"
    try:
        if user_client and run_async(_is_logged_in()):
            me = run_async(user_client.get_me())
            logged_in = True
            who = f"{me.first_name} ({me.id})"
    except Exception as e:
        print(f"[STATUS ERROR] {e}")

    bot.reply_to(
        message,
        f"📊 *{TITLE} Status*\n"
        f"• User Login: `{'Active' if logged_in else 'Inactive'}` ({who})\n"
        f"• Delay: `{STATE['dm_delay']}s`\n"
        f"• Offline Reply: `{'ON' if STATE.get('offline_reply_enabled') else 'OFF'}`\n"
        f"• Join DM: `{'ON' if STATE.get('join_dm_enabled') else 'OFF'}`\n"
        f"• Welcome Msg:\n{STATE['welcome_message']}\n"
        f"• Offline Msg:\n{STATE['offline_message']}\n"
        f"• Join Msg:\n{STATE['join_message']}",
        parse_mode="Markdown",
    )


def get_command_args(message: types.Message) -> str:
    parts = message.text.split(maxsplit=1)
    return parts[1].strip() if len(parts) > 1 else ""


@bot.message_handler(commands=["setsession"])
@admin_only
def cmd_setsession(message: types.Message):
    raw = get_command_args(message)
    if not raw:
        bot.reply_to(message, "इस्तेमाल: `/setsession <your_string_session>`", parse_mode="Markdown")
        return
    try:
        ok, info = run_async(_set_active_user_client(raw))
        bot.reply_to(message, info)
    except Exception as e:
        bot.reply_to(message, f"❌ Session Error: `{e}`", parse_mode="Markdown")


@bot.message_handler(commands=["setmsg"])
@admin_only
def cmd_setmsg(message: types.Message):
    new_msg = get_command_args(message)
    if not new_msg:
        bot.reply_to(message, "इस्तेमाल: `/setmsg Thanks for joining {first_name}!`", parse_mode="Markdown")
        return
    STATE["welcome_message"] = new_msg
    save_state()
    bot.reply_to(message, f"✅ Welcome मैसेज सेट:\n\n{new_msg}")


@bot.message_handler(commands=["setofflinemsg"])
@admin_only
def cmd_setofflinemsg(message: types.Message):
    new_msg = get_command_args(message)
    if not new_msg:
        bot.reply_to(message, "इस्तेमाल: `/setofflinemsg Owner अभी offline है`", parse_mode="Markdown")
        return
    STATE["offline_message"] = new_msg
    save_state()
    bot.reply_to(message, f"✅ Offline मैसेज सेट:\n\n{new_msg}")


@bot.message_handler(commands=["setjoinmsg"])
@admin_only
def cmd_setjoinmsg(message: types.Message):
    new_msg = get_command_args(message)
    if not new_msg:
        bot.reply_to(message, "इस्तेमाल: `/setjoinmsg नमस्ते {first_name}!`", parse_mode="Markdown")
        return
    STATE["join_message"] = new_msg
    save_state()
    bot.reply_to(message, f"✅ Join मैसेज सेट:\n\n{new_msg}")


@bot.message_handler(commands=["offlinereply"])
@admin_only
def cmd_offlinereply(message: types.Message):
    try:
        if not run_async(_is_logged_in()):
            bot.reply_to(message, "⚠️ पहले अपना खाता लॉगिन करें (`/login` या `/setsession`).")
            return
    except Exception as e:
        bot.reply_to(message, f"❌ Error: {e}")
        return
    STATE["offline_reply_enabled"] = not STATE.get("offline_reply_enabled", False)
    save_state()
    status = "चालू ✅" if STATE["offline_reply_enabled"] else "बंद ❌"
    bot.reply_to(message, f"Offline Auto-Reply: {status}")


@bot.message_handler(commands=["joindm"])
@admin_only
def cmd_joindm(message: types.Message):
    try:
        if not run_async(_is_logged_in()):
            bot.reply_to(message, "⚠️ पहले अपना खाता लॉगिन करें (`/login` या `/setsession`).")
            return
    except Exception as e:
        bot.reply_to(message, f"❌ Error: {e}")
        return
    STATE["join_dm_enabled"] = not STATE.get("join_dm_enabled", False)
    save_state()
    status = "चालू ✅" if STATE["join_dm_enabled"] else "बंद ❌"
    bot.reply_to(
        message,
        f"Join Request पर DM: {status}\n\n"
        f"⚠️ यह सुविधा आपके खाते को स्पैम रिपोर्ट से प्रतिबंधित कर सकती है। समझदारी से उपयोग करें।",
    )


@bot.message_handler(commands=["cancel"])
@admin_only
def cmd_cancel(message: types.Message):
    pending = pending_logins.pop(message.from_user.id, None)
    if pending:
        bot.reply_to(message, "✅ प्रक्रिया रद्द कर दी गई।")
    else:
        bot.reply_to(message, "कोई प्रक्रिया चल नहीं रही।")


@bot.message_handler(commands=["login"])
@admin_only
def cmd_login(message: types.Message):
    old = pending_logins.get(message.from_user.id)
    if old and old.get("client"):
        try:
            run_async(old["client"].disconnect())
        except Exception:
            pass

    client = TelegramClient(StringSession(), API_ID, API_HASH)
    run_async(client.connect())
    pending_logins[message.from_user.id] = {"step": "phone", "client": client}
    bot.reply_to(
        message,
        "📱 अपना Phone Number (country code के साथ, जैसे `+919876543210`) भेजें:",
        parse_mode="Markdown",
    )


# ==================== LOGIN TEXT FLOW ====================
@bot.message_handler(
    func=lambda m: m.from_user.id in pending_logins and is_admin(m.from_user.id),
    content_types=["text"],
)
def handle_login_text(message: types.Message):
    flow = pending_logins.get(message.from_user.id)
    if not flow:
        return
    step = flow["step"]
    client: TelegramClient = flow["client"]
    text = message.text.strip()

    try:
        if step == "phone":
            phone = text.replace(" ", "")
            sent = run_async(client.send_code_request(phone))
            flow["phone"] = phone
            flow["phone_code_hash"] = sent.phone_code_hash
            flow["step"] = "otp"
            delivery = type(sent.type).__name__
            bot.reply_to(
                message,
                f"🔐 Code request processed.\n"
                f"• Delivery: `{delivery}`\n"
                f"अपना OTP भेजें (जैसे `1 2 3 4 5`, ताकि Telegram इसे साझा कोड न समझे):",
                parse_mode="Markdown",
            )

        elif step == "otp":
            otp = text.replace(" ", "").replace("-", "")
            try:
                run_async(client.sign_in(
                    phone=flow["phone"],
                    code=otp,
                    phone_code_hash=flow.get("phone_code_hash"),
                ))
            except SessionPasswordNeededError:
                flow["step"] = "2fa"
                bot.reply_to(message, "🔑 2FA Password भेजें:")
                return

            saved = client.session.save()
            pending_logins.pop(message.from_user.id, None)
            run_async(client.disconnect())
            ok, info = run_async(_set_active_user_client(saved))
            bot.reply_to(message, f"{info}\n\nSession:\n`{saved}`", parse_mode="Markdown")

        elif step == "2fa":
            run_async(client.sign_in(password=text))
            saved = client.session.save()
            pending_logins.pop(message.from_user.id, None)
            run_async(client.disconnect())
            ok, info = run_async(_set_active_user_client(saved))
            bot.reply_to(message, f"{info}\n\nSession:\n`{saved}`", parse_mode="Markdown")

    except Exception as e:
        pending_logins.pop(message.from_user.id, None)
        try:
            run_async(client.disconnect())
        except Exception:
            pass
        print(f"[LOGIN ERROR] {type(e).__name__}: {e}")
        bot.reply_to(message, f"❌ Login Error (`{type(e).__name__}`): `{e}`", parse_mode="Markdown")


# ==================== JOIN REQUEST HANDLER ====================
@bot.chat_join_request_handler()
def handle_join_request(message: types.ChatJoinRequest):
    if not STATE.get("join_dm_enabled", False):
        print(f"[JOIN] {message.from_user.id} request ignored (join_dm off)")
        return
    user = message.from_user
    chat = message.chat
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

    try:
        run_async(_send_dm(user.id, msg))
    except Exception as e:
        print(f"[JOIN DM ERROR] {e}")


# ==================== NON-ADMIN GUARD ====================
@bot.message_handler(
    func=lambda m: not is_admin(m.from_user.id),
    content_types=["text"],
)
def reject_non_admin(message: types.Message):
    if message.text and message.text.startswith("/"):
        bot.reply_to(message, "⛔ यह बॉट सिर्फ owner के लिए है।")


# ==================== STARTUP ====================
def start_bot_polling():
    bot.polling(non_stop=True, skip_pending=True, allowed_updates=["message", "chat_join_request"])


def start_flask():
    flask_app.run(host="0.0.0.0", port=PORT)


def main():
    load_state()

    threading.Thread(target=start_telethon_loop, daemon=True).start()
    time.sleep(2)

    threading.Thread(target=start_bot_polling, daemon=True).start()

    start_flask()


if __name__ == "__main__":
    main()
