import os
import json
import logging
import threading
from flask import Flask
import telebot
from telebot import types

# ═════════════════════════════════════════════
# CONFIG
# ═════════════════════════════════════════════
BOT_TOKEN = "9203167259:AAEpEgaUJP3f39mpAAUM3oOMHGeS2obBgqA"
ADMIN_IDS = [8498419947, 6862525056]

DATA_FILE = os.path.join(os.getcwd(), "data.json")

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

bot = telebot.TeleBot(BOT_TOKEN, threaded=True)

DEFAULT_DATA = {
    "users": [],
    "req_users": [],
    "join_message": "hello! aapne join request bheji hai, admin jald approve karega.",
}

# ═════════════════════════════════════════════
# STORAGE
# ═════════════════════════════════════════════
def load_data() -> dict:
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
                for k, v in DEFAULT_DATA.items():
                    if k not in d:
                        d[k] = v
                return d
        except Exception as e:
            logger.error(f"load_data: {e}")
    return {k: (v.copy() if isinstance(v, list) else v) for k, v in DEFAULT_DATA.items()}

def save_data():
    try:
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception as e:
        logger.error(f"save_data: {e}")

data = load_data()

# state: { admin_uid: {"mode": "...", "target": int?} }
states: dict[int, dict] = {}

# ═════════════════════════════════════════════
# HELPERS
# ═════════════════════════════════════════════
def is_admin(uid: int) -> bool:
    return uid in ADMIN_IDS

def safe_send(chat_id: int, text: str, **kw) -> bool:
    try:
        bot.send_message(chat_id, text, **kw)
        return True
    except Exception as e:
        logger.warning(f"send {chat_id}: {e}")
        return False

def safe_copy(to_chat: int, from_chat: int, msg_id: int) -> bool:
    try:
        bot.copy_message(to_chat, from_chat, msg_id)
        return True
    except Exception as e:
        logger.warning(f"copy {to_chat}: {e}")
        return False

def add_user(uid: int):
    if uid not in data["users"]:
        data["users"].append(uid)
        save_data()

def add_req_user(uid: int):
    if uid not in data["req_users"]:
        data["req_users"].append(uid)
        save_data()

# ═════════════════════════════════════════════
# KEYBOARDS
# ═════════════════════════════════════════════
def main_panel_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("📢 Broadcast", callback_data="menu_broadcast"),
        types.InlineKeyboardButton("💬 Personal DM", callback_data="menu_personal"),
    )
    kb.add(
        types.InlineKeyboardButton("⚙️ Join Message", callback_data="menu_joinmsg"),
        types.InlineKeyboardButton("📊 Stats", callback_data="menu_stats"),
    )
    return kb

def back_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("⬅️ Back", callback_data="menu_main"))
    return kb

def cancel_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("❌ Cancel", callback_data="cancel_chat"))
    return kb

def reply_user_kb(uid: int) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("↩️ Reply", callback_data=f"replyto_{uid}"))
    return kb

# ═════════════════════════════════════════════
# MAIN PANEL
# ═════════════════════════════════════════════
def show_main_panel(chat_id: int, edit_msg_id: int | None = None, name: str = "Admin"):
    txt = (
        f"╔════════════════════════╗\n"
        f"║  🤖 <b>CONTROL PANEL</b>  ║\n"
        f"╚════════════════════════╝\n\n"
        f"👑 Admin: <b>{name}</b>\n"
        f"👥 Users: <b>{len(data['users'])}</b>\n"
        f"📥 Requests: <b>{len(data['req_users'])}</b>\n\n"
        f"<i>Button dabao, section khul jaayega</i>"
    )
    kb = main_panel_kb()
    if edit_msg_id:
        try:
            bot.edit_message_text(txt, chat_id, edit_msg_id,
                                  parse_mode="HTML", reply_markup=kb)
            return
        except Exception:
            pass
    bot.send_message(chat_id, txt, parse_mode="HTML", reply_markup=kb)

# ═════════════════════════════════════════════
# /start
# ═════════════════════════════════════════════
@bot.message_handler(commands=["start"])
def cmd_start(m: types.Message):
    add_user(m.from_user.id)
    if is_admin(m.from_user.id):
        states.pop(m.from_user.id, None)
        show_main_panel(m.chat.id, name=m.from_user.first_name or "Admin")
    else:
        safe_send(m.chat.id,
                  "hello! aap yahan message kar sakte ho, admin tak pahunchega. 🙂")

# ═════════════════════════════════════════════
# CALLBACKS
# ═════════════════════════════════════════════
@bot.callback_query_handler(func=lambda c: True)
def on_callback(c: types.CallbackQuery):
    uid = c.from_user.id
    if not is_admin(uid):
        bot.answer_callback_query(c.id, "❌ sirf admin", show_alert=True)
        return
    cb = c.data
    chat_id = c.message.chat.id
    msg_id = c.message.message_id
    bot.answer_callback_query(c.id)

    # ── cancel chat (reply mode band) ──
    if cb == "cancel_chat":
        states.pop(uid, None)
        try:
            bot.edit_message_text("❌ chat closed.",
                                  chat_id, msg_id)
        except Exception:
            pass
        show_main_panel(chat_id, name=c.from_user.first_name or "Admin")
        return

    if cb == "menu_main":
        states.pop(uid, None)
        show_main_panel(chat_id, edit_msg_id=msg_id,
                        name=c.from_user.first_name or "Admin")
        return

    if cb == "menu_broadcast":
        states[uid] = {"mode": "broadcast"}
        txt = (
            "📢 <b>BROADCAST</b>\n\n"
            "Jis message ko sab users ko bhejna hai, wahi message yahan bhej de "
            "(text, photo, video, document, sticker — kuch bhi).\n\n"
            f"👥 target: <b>{len(data['users'])}</b> users"
        )
        try:
            bot.edit_message_text(txt, chat_id, msg_id,
                                  parse_mode="HTML", reply_markup=back_kb())
        except Exception:
            bot.send_message(chat_id, txt, parse_mode="HTML", reply_markup=back_kb())
        return

    if cb == "menu_personal":
        states[uid] = {"mode": "personal_waitid"}
        txt = (
            "💬 <b>PERSONAL DM</b>\n\n"
            "Jis user ko DM karna hai, uska <b>user_id</b> bhej de.\n\n"
            "💡 user id milegi jab user bot ko message karega — "
            "notification me id dikhegi."
        )
        try:
            bot.edit_message_text(txt, chat_id, msg_id,
                                  parse_mode="HTML", reply_markup=back_kb())
        except Exception:
            bot.send_message(chat_id, txt, parse_mode="HTML", reply_markup=back_kb())
        return

    if cb.startswith("replyto_"):
        target = int(cb.split("_", 1)[1])
        states[uid] = {"mode": "personal_msg", "target": target}
        txt = (
            f"↩️ <b>REPLY MODE ON</b>\n\n"
            f"user: <code>{target}</code>\n\n"
            f"Ab jo bhi message bhejega — <b>sirf isi user</b> ko jaayega.\n"
            f"Jab tak ❌ Cancel nahi dabayega, mode on rahega.\n"
            f"Jitne messages chahiye bhej."
        )
        try:
            bot.edit_message_text(txt, chat_id, msg_id,
                                  parse_mode="HTML", reply_markup=cancel_kb())
        except Exception:
            bot.send_message(chat_id, txt, parse_mode="HTML", reply_markup=cancel_kb())
        return

    if cb == "menu_joinmsg":
        txt = (
            "⚙️ <b>JOIN MESSAGE</b>\n\n"
            "ye message un users ko jaata hai jo join request bhejte hain "
            "(request accept nahi hoti, bas ye DM jaata hai).\n\n"
            f"<b>current:</b>\n<blockquote>{data['join_message']}</blockquote>"
        )
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(types.InlineKeyboardButton("✏️ Change Message", callback_data="joinmsg_edit"))
        kb.add(types.InlineKeyboardButton("⬅️ Back", callback_data="menu_main"))
        try:
            bot.edit_message_text(txt, chat_id, msg_id,
                                  parse_mode="HTML", reply_markup=kb)
        except Exception:
            bot.send_message(chat_id, txt, parse_mode="HTML", reply_markup=kb)
        return

    if cb == "joinmsg_edit":
        states[uid] = {"mode": "joinmsg_set"}
        txt = (
            "✏️ naya join message bhej de.\n\n"
            "<i>yehi message join request bhejne wale ko DM jaayega</i>"
        )
        try:
            bot.edit_message_text(txt, chat_id, msg_id,
                                  parse_mode="HTML", reply_markup=cancel_kb())
        except Exception:
            bot.send_message(chat_id, txt, parse_mode="HTML", reply_markup=cancel_kb())
        return

    if cb == "menu_stats":
        txt = (
            "📊 <b>STATS</b>\n\n"
            f"👥 total users: <b>{len(data['users'])}</b>\n"
            f"📥 join requests: <b>{len(data['req_users'])}</b>\n"
            f"⚙️ join message: <b>{'set' if data['join_message'] else 'empty'}</b>"
        )
        try:
            bot.edit_message_text(txt, chat_id, msg_id,
                                  parse_mode="HTML", reply_markup=back_kb())
        except Exception:
            bot.send_message(chat_id, txt, parse_mode="HTML", reply_markup=back_kb())
        return

# ═════════════════════════════════════════════
# ADMIN STATE HANDLER
# ═════════════════════════════════════════════
@bot.message_handler(
    content_types=["text", "photo", "video", "document", "voice", "audio",
                   "sticker", "animation"],
    func=lambda m: is_admin(m.from_user.id) and m.from_user.id in states
)
def admin_state_handler(m: types.Message):
    uid = m.from_user.id
    st = states.get(uid, {})
    mode = st.get("mode")

    if mode == "joinmsg_set":
        if not m.text:
            safe_send(m.chat.id, "❌ sirf text bhejo", reply_markup=cancel_kb())
            return
        data["join_message"] = m.text.strip()
        save_data()
        states.pop(uid, None)
        safe_send(m.chat.id, "✅ join message set ho gaya")
        show_main_panel(m.chat.id, name=m.from_user.first_name or "Admin")
        return

    if mode == "personal_waitid":
        if not m.text or not m.text.strip().isdigit():
            safe_send(m.chat.id, "❌ user_id number hona chahiye",
                      reply_markup=cancel_kb())
            return
        target = int(m.text.strip())
        states[uid] = {"mode": "personal_msg", "target": target}
        safe_send(m.chat.id,
                  f"↩️ <b>REPLY MODE ON</b>\n\n"
                  f"user: <code>{target}</code>\n\n"
                  f"ab jo bhi message bhejega — sirf isi user ko jaayega.\n"
                  f"cancel dabane tak on rahega.",
                  parse_mode="HTML", reply_markup=cancel_kb())
        return

    # ── personal_msg: sirf target ko bhejta hai, koi "sent" msg nahi ──
    if mode == "personal_msg":
        target = st.get("target")
        if not target:
            states.pop(uid, None)
            return
        # silently bhej — koi confirmation nahi
        safe_copy(target, m.chat.id, m.message_id)
        # state clear NAHI karte — cancel dabane tak on rahega
        return

    if mode == "broadcast":
        states.pop(uid, None)
        users = list(data["users"])
        safe_send(m.chat.id, f"📢 broadcasting to {len(users)} users...")
        sent = failed = 0
        for u in users:
            if safe_copy(u, m.chat.id, m.message_id):
                sent += 1
            else:
                failed += 1
        report = f"✅ sent: {sent}"
        if failed:
            report += f"\n❌ failed: {failed}"
        safe_send(m.chat.id, report)
        show_main_panel(m.chat.id, name=m.from_user.first_name or "Admin")
        return

# ═════════════════════════════════════════════
# JOIN REQUEST — accept nahi, sirf DM
# ═════════════════════════════════════════════
@bot.chat_join_request_handler()
def on_join_request(req: types.ChatJoinRequest):
    uid = req.from_user.id
    add_req_user(uid)
    msg = data["join_message"] or "hello!"
    if safe_send(uid, msg):
        logger.info(f"join DM ok -> {uid}")
    else:
        logger.warning(f"join DM fail -> {uid}")

# ═════════════════════════════════════════════
# USER MESSAGE -> sirf admin ko, reply button ke saath
# ═════════════════════════════════════════════
@bot.message_handler(
    content_types=["text", "photo", "video", "document", "voice", "audio",
                   "sticker", "animation"],
    func=lambda m: not is_admin(m.from_user.id)
)
def user_to_admin(m: types.Message):
    add_user(m.from_user.id)
    u = m.from_user
    header = (
        f"📨 <b>NEW MESSAGE</b>\n"
        f"👤 {u.first_name or ''}"
        f"{(' @' + u.username) if u.username else ''}\n"
        f"🆔 <code>{u.id}</code>\n"
        f"🔗 <a href=\"tg://user?id={u.id}\">profile</a>"
    )
    for aid in ADMIN_IDS:
        try:
            bot.send_message(aid, header, parse_mode="HTML",
                             disable_web_page_preview=True,
                             reply_markup=reply_user_kb(u.id))
            bot.forward_message(aid, m.chat.id, m.message_id)
        except Exception as e:
            logger.warning(f"admin fwd {aid}: {e}")
    # user ko confirmation nahi bhejte — silent

# ═════════════════════════════════════════════
# RENDER keep-alive
# ═════════════════════════════════════════════
flask_app = Flask(__name__)

@flask_app.route("/")
def home():
    return "ok"

def run_web():
    port = int(os.environ.get("PORT", 8000))
    flask_app.run("0.0.0.0", port=port)

# ═════════════════════════════════════════════
if __name__ == "__main__":
    logger.info("starting...")
    threading.Thread(target=run_web, daemon=True).start()
    try:
        me = bot.get_me()
        logger.info(f"@{me.username} ready")
    except Exception as e:
        logger.error(f"get_me: {e}")
    logger.info(f"users={len(data['users'])} req={len(data['req_users'])}")
    bot.infinity_polling(timeout=20, long_polling_timeout=10)
