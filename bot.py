import os
import json
import logging
import threading
import random
import requests
from flask import Flask
import telebot
from telebot import types
from telebot.types import MessageEntity

# ═════════════════════════════════════════════
# CONFIG
# ═════════════════════════════════════════════
BOT_TOKEN = "9203167259:AAEpEgaUJP3f39mpAAUM3oOMHGeS2obBgqA"
ADMIN_IDS = [8498419947, 6862525056]
API_URL = f"https://api.telegram.org/bot{BOT_TOKEN}"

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
    "premium_emoji_map": {},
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
    return {k: (v.copy() if isinstance(v, (dict, list)) else v) for k, v in DEFAULT_DATA.items()}

def save_data():
    try:
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception as e:
        logger.error(f"save_data: {e}")

data = load_data()
states: dict[int, dict] = {}
notified_users = set()

# ═════════════════════════════════════════════
# HELPERS
# ═════════════════════════════════════════════
def is_admin(uid: int) -> bool:
    return uid in ADMIN_IDS

def add_user(uid: int):
    if uid not in data["users"]:
        data["users"].append(uid)
        save_data()

def add_req_user(uid: int):
    if uid not in data["req_users"]:
        data["req_users"].append(uid)
        save_data()

# ═════════════════════════════════════════════
# EMOJI CONVERTER
# ═════════════════════════════════════════════
def convert_premium_emojis(text: str):
    if not text:
        return text, []
    emoji_map = data.get("premium_emoji_map", {})
    if not emoji_map:
        return text, []
    
    entities = []
    for plan_emoji, emoji_ids in emoji_map.items():
        start = 0
        while True:
            pos = text.find(plan_emoji, start)
            if pos == -1:
                break
            utf16_offset = len(text[:pos].encode('utf-16-le')) // 2
            utf16_length = len(plan_emoji.encode('utf-16-le')) // 2
            selected_id = random.choice(emoji_ids)
            entities.append(MessageEntity(
                type="custom_emoji",
                offset=utf16_offset,
                length=utf16_length,
                custom_emoji_id=selected_id
            ))
            start = pos + len(plan_emoji)
            
    entities.sort(key=lambda x: x.offset)
    return text, entities

# ═════════════════════════════════════════════
# BUTTON PARSER
# ═════════════════════════════════════════════
def parse_buttons(text: str) -> list:
    btns = []
    if not text:
        return btns
    color_map = {"blue": "primary", "green": "success", "red": "danger",
                 "primary": "primary", "success": "success", "danger": "danger"}
    for line in text.strip().split("\n"):
        if "|" not in line:
            continue
        parts = line.split("|", 1)
        t = parts[0].strip()
        rest = parts[1].strip()
        if not t or not rest:
            continue

        color = None
        row = 0
        if "/row:" in rest:
            up = rest.rsplit("/row:", 1)
            rest = up[0].strip()
            try:
                row = int(up[1].strip())
            except:
                row = 0
        if "/color:" in rest:
            up = rest.rsplit("/color:", 1)
            rest = up[0].strip()
            color = color_map.get(up[1].strip().lower())
        else:
            if rest.count("/") >= 3:
                maybe = rest.rsplit("/", 1)
                if maybe[1].lower() in color_map:
                    rest = maybe[0]
                    color = color_map.get(maybe[1].lower())

        url = rest.strip()
        if not (url.startswith("http://") or url.startswith("https://") or url.startswith("tg://")):
            continue
        btns.append({"text": t, "url": url, "color": color, "row": row})
        if len(btns) >= 10:
            break
    return btns

def build_raw_keyboard(btns: list) -> dict | None:
    if not btns:
        return None
    rows = {}
    for b in btns:
        r = b.get("row", 0)
        rows.setdefault(r, [])
        item = {"text": b["text"], "url": b["url"]}
        if b.get("color"):
            item["style"] = b["color"]
        rows[r].append(item)
    keyboard = [rows[k] for k in sorted(rows.keys())]
    return {"inline_keyboard": keyboard}

# ═════════════════════════════════════════════
# RAW SEND
# ═════════════════════════════════════════════
def raw_send(chat_id: int, method: str, payload: dict) -> bool:
    try:
        payload["chat_id"] = chat_id
        r = requests.post(f"{API_URL}/{method}", json=payload, timeout=20)
        if r.status_code != 200:
            logger.warning(f"raw_send {method} {r.status_code}: {r.text[:200]}")
            return False
        return True
    except Exception as e:
        logger.warning(f"raw_send {method}: {e}")
        return False

def send_premium(chat_id: int, text: str, reply_markup=None, raw_kb: dict = None) -> bool:
    try:
        clean, ents = convert_premium_emojis(text)
        payload = {
            "text": clean,
            "disable_web_page_preview": True,
        }
        if ents:
            payload["entities"] = [{
                "type": "custom_emoji",
                "offset": e.offset,
                "length": e.length,
                "custom_emoji_id": e.custom_emoji_id,
            } for e in ents]
        if raw_kb:
            payload["reply_markup"] = raw_kb
        elif reply_markup:
            payload["reply_markup"] = {
                "inline_keyboard": [[{"text": b.text, "url": b.url} for b in row]
                                    for row in reply_markup.keyboard]
            }
        return raw_send(chat_id, "sendMessage", payload)
    except Exception as e:
        logger.warning(f"send_premium {chat_id}: {e}")
        return False

def send_media_raw(chat_id: int, msg: types.Message, method: str, raw_kb: dict = None) -> bool:
    try:
        caption = msg.caption or ""
        clean_cap, cap_ents = convert_premium_emojis(caption)
        payload = {"caption": clean_cap}
        if cap_ents:
            payload["caption_entities"] = [{
                "type": "custom_emoji",
                "offset": e.offset,
                "length": e.length,
                "custom_emoji_id": e.custom_emoji_id,
            } for e in cap_ents]

        if method == "photo":
            payload["photo"] = msg.photo[-1].file_id
            api_method = "sendPhoto"
        elif method == "video":
            payload["video"] = msg.video.file_id
            payload["supports_streaming"] = True
            api_method = "sendVideo"
        elif method == "document":
            payload["document"] = msg.document.file_id
            api_method = "sendDocument"
        elif method == "voice":
            payload["voice"] = msg.voice.file_id
            api_method = "sendVoice"
        elif method == "audio":
            payload["audio"] = msg.audio.file_id
            api_method = "sendAudio"
        elif method == "animation":
            payload["animation"] = msg.animation.file_id
            api_method = "sendAnimation"
        elif method == "sticker":
            payload["sticker"] = msg.sticker.file_id
            api_method = "sendSticker"
        else:
            return False

        if raw_kb:
            payload["reply_markup"] = raw_kb
        return raw_send(chat_id, api_method, payload)
    except Exception as e:
        logger.warning(f"send_media_raw {chat_id}: {e}")
        return False

def deliver_message(to_chat: int, msg: types.Message, raw_kb: dict = None) -> bool:
    try:
        if msg.text:
            return send_premium(to_chat, msg.text, raw_kb=raw_kb)
        elif msg.photo: 
            if send_media_raw(to_chat, msg, "photo", raw_kb): return True
            # fallback
            try: bot.send_photo(to_chat, msg.photo[-1].file_id, caption=msg.caption or "", reply_markup=types.InlineKeyboardMarkup() if not raw_kb else None); return True
            except: return False
        elif msg.video: 
            if send_media_raw(to_chat, msg, "video", raw_kb): return True
            try: bot.send_video(to_chat, msg.video.file_id, caption=msg.caption or "", supports_streaming=True); return True
            except: return False
        elif msg.document: 
            if send_media_raw(to_chat, msg, "document", raw_kb): return True
            try: bot.send_document(to_chat, msg.document.file_id, caption=msg.caption or ""); return True
            except: return False
        elif msg.voice: 
            if send_media_raw(to_chat, msg, "voice", raw_kb): return True
            try: bot.send_voice(to_chat, msg.voice.file_id, caption=msg.caption or ""); return True
            except: return False
        elif msg.audio: 
            if send_media_raw(to_chat, msg, "audio", raw_kb): return True
            try: bot.send_audio(to_chat, msg.audio.file_id, caption=msg.caption or ""); return True
            except: return False
        elif msg.animation: 
            if send_media_raw(to_chat, msg, "animation", raw_kb): return True
            try: bot.send_animation(to_chat, msg.animation.file_id, caption=msg.caption or ""); return True
            except: return False
        elif msg.sticker: 
            if send_media_raw(to_chat, msg, "sticker", raw_kb): return True
            try: bot.send_sticker(to_chat, msg.sticker.file_id); return True
            except: return False
        return False
    except Exception as e:
        logger.warning(f"deliver {to_chat}: {e}")
        return False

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
    kb.add(
        types.InlineKeyboardButton("🧠 Learn Emoji", callback_data="menu_learn"),
        types.InlineKeyboardButton("🧹 Clear Emojis", callback_data="menu_clear_emoji"),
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
        f"📥 Requests: <b>{len(data['req_users'])}</b>\n"
        f"🧠 Emojis: <b>{len(data.get('premium_emoji_map', {}))}</b>\n\n"
        f"<i>Button dabao, section khul jaayega</i>"
    )
    kb = main_panel_kb()
    if edit_msg_id:
        try:
            bot.edit_message_text(txt, chat_id, edit_msg_id, parse_mode="HTML", reply_markup=kb)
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
        send_premium(m.chat.id, "hello! aap yahan message kar sakte ho, admin tak pahunchega. 🙂")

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

    if cb == "cancel_chat":
        states.pop(uid, None)
        try: bot.edit_message_text("❌ chat closed.", chat_id, msg_id)
        except: pass
        show_main_panel(chat_id, name=c.from_user.first_name or "Admin")
        return

    if cb == "menu_main":
        states.pop(uid, None)
        show_main_panel(chat_id, edit_msg_id=msg_id, name=c.from_user.first_name or "Admin")
        return

    if cb == "menu_broadcast":
        states[uid] = {"mode": "broadcast_wait_msg"}
        txt = (
            "📢 <b>BROADCAST</b>\n\n"
            "Jis message ko sab users ko bhejna hai, wahi message yahan bhej de "
            "(text, photo, video, document, sticker — kuch bhi).\n\n"
            f"👥 target: <b>{len(data['users'])}</b> users\n\n"
            "message bhejne ke baad bot buttons puchhega."
        )
        try: bot.edit_message_text(txt, chat_id, msg_id, parse_mode="HTML", reply_markup=back_kb())
        except: bot.send_message(chat_id, txt, parse_mode="HTML", reply_markup=back_kb())
        return

    if cb == "bc_with_buttons":
        st = states.get(uid, {})
        if st.get("mode") != "broadcast_buttons_wait":
            return
        st["mode"] = "broadcast_buttons_input"
        states[uid] = st
        txt = (
            "🔘 <b>BUTTONS BHEJ</b>\n\n"
            "format:\n"
            "<code>Text 1 | https://url1.com/blue/row:1\n"
            "Text 2 | https://url2.com/green/row:1\n"
            "Text 3 | https://url3.com/red/row:2</code>\n\n"
            "row same = ek hi line me. color: blue/green/red (optional)."
        )
        try: bot.edit_message_text(txt, chat_id, msg_id, parse_mode="HTML", reply_markup=cancel_kb())
        except: bot.send_message(chat_id, txt, parse_mode="HTML", reply_markup=cancel_kb())
        return

    if cb == "bc_no_buttons":
        st = states.get(uid, {})
        if st.get("mode") != "broadcast_buttons_wait":
            return
        saved_msg = st.get("saved_msg")
        if not saved_msg:
            states.pop(uid, None)
            return
        states.pop(uid, None)
        do_broadcast(uid, chat_id, saved_msg, [])
        return

    if cb == "menu_personal":
        states[uid] = {"mode": "personal_waitid"}
        txt = "💬 <b>PERSONAL DM</b>\n\nJis user ko DM karna hai, uska <b>user_id</b> bhej de."
        try: bot.edit_message_text(txt, chat_id, msg_id, parse_mode="HTML", reply_markup=back_kb())
        except: bot.send_message(chat_id, txt, parse_mode="HTML", reply_markup=back_kb())
        return

    if cb.startswith("replyto_"):
        target = int(cb.split("_", 1)[1])
        states[uid] = {"mode": "personal_msg", "target": target}
        txt = f"↩️ <b>REPLY MODE ON</b>\n\nuser: <code>{target}</code>\n\nAb jo bhi message bhejega — <b>sirf isi user</b> ko jaayega.\nCancel dabane tak on rahega."
        try: bot.edit_message_text(txt, chat_id, msg_id, parse_mode="HTML", reply_markup=cancel_kb())
        except: bot.send_message(chat_id, txt, parse_mode="HTML", reply_markup=cancel_kb())
        return

    if cb == "menu_joinmsg":
        txt = f"⚙️ <b>JOIN MESSAGE</b>\n\n<b>current:</b>\n<blockquote>{data['join_message']}</blockquote>"
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(types.InlineKeyboardButton("✏️ Change Message", callback_data="joinmsg_edit"))
        kb.add(types.InlineKeyboardButton("⬅️ Back", callback_data="menu_main"))
        try: bot.edit_message_text(txt, chat_id, msg_id, parse_mode="HTML", reply_markup=kb)
        except: bot.send_message(chat_id, txt, parse_mode="HTML", reply_markup=kb)
        return

    if cb == "joinmsg_edit":
        states[uid] = {"mode": "joinmsg_set"}
        txt = "✏️ naya join message bhej de.\n\n<i>yehi message join request bhejne wale ko DM jaayega</i>"
        try: bot.edit_message_text(txt, chat_id, msg_id, parse_mode="HTML", reply_markup=cancel_kb())
        except: bot.send_message(chat_id, txt, parse_mode="HTML", reply_markup=cancel_kb())
        return

    if cb == "menu_stats":
        txt = (
            f"📊 <b>STATS</b>\n\n"
            f"👥 users: <b>{len(data['users'])}</b>\n"
            f"📥 requests: <b>{len(data['req_users'])}</b>\n"
            f"🧠 emojis: <b>{len(data.get('premium_emoji_map', {}))}</b>"
        )
        try: bot.edit_message_text(txt, chat_id, msg_id, parse_mode="HTML", reply_markup=back_kb())
        except: bot.send_message(chat_id, txt, parse_mode="HTML", reply_markup=back_kb())
        return
        
    if cb == "menu_learn":
        states[uid] = {"mode": "learn_emoji"}
        txt = "🧠 <b>LEARN EMOJI</b>\n\nAb jitne chahe premium emojis bhej de.\nBot unka ID nikal kar save kar lega.\n\nJab ho jaaye to ❌ Cancel dabao."
        try: bot.edit_message_text(txt, chat_id, msg_id, parse_mode="HTML", reply_markup=cancel_kb())
        except: bot.send_message(chat_id, txt, parse_mode="HTML", reply_markup=cancel_kb())
        return

    if cb == "menu_clear_emoji":
        count = len(data.get("premium_emoji_map", {}))
        if count == 0:
            txt = "🧹 <b>CLEAR EMOJIS</b>\n\nabhi koi emoji saved nahi hai."
            try: bot.edit_message_text(txt, chat_id, msg_id, parse_mode="HTML", reply_markup=back_kb())
            except: bot.send_message(chat_id, txt, parse_mode="HTML", reply_markup=back_kb())
            return
        txt = f"🧹 <b>CLEAR EMOJIS</b>\n\nabhi <b>{count}</b> emoji saved hain.\n\n⚠️ ye sab delete ho jaayenge. pakka?"
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(
            types.InlineKeyboardButton("✅ Haan, delete", callback_data="clear_emoji_confirm"),
            types.InlineKeyboardButton("❌ Nahi", callback_data="menu_main"),
        )
        try: bot.edit_message_text(txt, chat_id, msg_id, parse_mode="HTML", reply_markup=kb)
        except: bot.send_message(chat_id, txt, parse_mode="HTML", reply_markup=kb)
        return

    if cb == "clear_emoji_confirm":
        data["premium_emoji_map"] = {}
        save_data()
        txt = "✅ saare premium emojis delete ho gaye."
        try: bot.edit_message_text(txt, chat_id, msg_id, parse_mode="HTML", reply_markup=back_kb())
        except: bot.send_message(chat_id, txt, parse_mode="HTML", reply_markup=back_kb())
        return

# ═════════════════════════════════════════════
# BROADCAST EXECUTOR
# ═════════════════════════════════════════════
def do_broadcast(admin_uid: int, chat_id: int, saved_msg: types.Message, btns: list):
    raw_kb = build_raw_keyboard(btns)
    users = list(data["users"])
    send_premium(chat_id, f"📢 broadcasting to {len(users)} users...")
    sent = failed = 0
    for u in users:
        if deliver_message(u, saved_msg, raw_kb=raw_kb):
            sent += 1
        else:
            failed += 1
    report = f"✅ sent: {sent}"
    if failed: report += f"\n❌ failed: {failed}"
    send_premium(chat_id, report)
    show_main_panel(chat_id, name="Admin")

# ═════════════════════════════════════════════
# ADMIN STATE HANDLER
# ═════════════════════════════════════════════
@bot.message_handler(
    content_types=["text", "photo", "video", "document", "voice", "audio", "sticker", "animation"],
    func=lambda m: is_admin(m.from_user.id) and m.from_user.id in states
)
def admin_state_handler(m: types.Message):
    uid = m.from_user.id
    st = states.get(uid, {})
    mode = st.get("mode")

    if mode == "joinmsg_set":
        if not m.text:
            send_premium(m.chat.id, "❌ sirf text bhejo")
            return
        data["join_message"] = m.text.strip()
        save_data()
        states.pop(uid, None)
        send_premium(m.chat.id, "✅ join message set ho gaya")
        show_main_panel(m.chat.id, name=m.from_user.first_name or "Admin")
        return

    if mode == "personal_waitid":
        if not m.text or not m.text.strip().isdigit():
            send_premium(m.chat.id, "❌ user_id number hona chahiye")
            return
        target = int(m.text.strip())
        states[uid] = {"mode": "personal_msg", "target": target}
        send_premium(m.chat.id, f"↩️ <b>REPLY MODE ON</b>\n\nuser: <code>{target}</code>\n\nab jo bhi message bhejega — sirf isi user ko jaayega.")
        return

    if mode == "personal_msg":
        target = st.get("target")
        if not target:
            states.pop(uid, None)
            return
        deliver_message(target, m)
        return

    if mode == "broadcast_wait_msg":
        states[uid] = {"mode": "broadcast_buttons_wait", "saved_msg": m}
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(
            types.InlineKeyboardButton("🔘 Haan, buttons lagao", callback_data="bc_with_buttons"),
            types.InlineKeyboardButton("⏭️ Nahi, bina buttons", callback_data="bc_no_buttons"),
        )
        bot.send_message(
            m.chat.id,
            "✅ message saved.\n\nis message ke saath <b>buttons</b> lagane hain?",
            parse_mode="HTML", reply_markup=kb
        )
        return

    if mode == "broadcast_buttons_input":
        saved_msg = st.get("saved_msg")
        if not saved_msg:
            states.pop(uid, None)
            send_premium(m.chat.id, "❌ saved message nahi mila")
            return
        btns = parse_buttons(m.text or "")
        if not btns:
            send_premium(
                m.chat.id,
                "❌ koi valid button nahi mila.\n"
                "format: <code>Text | https://url.com/blue/row:1</code>"
            )
            return
        states.pop(uid, None)
        do_broadcast(uid, m.chat.id, saved_msg, btns)
        return

    if mode == "learn_emoji":
        if not m.entities:
            bot.send_message(m.chat.id, "❌ koi premium emoji nahi mila. premium emoji bhejo.")
            return
            
        learned_count = 0
        for ent in m.entities:
            if ent.type == "custom_emoji":
                utf16_text = m.text.encode('utf-16-le')
                start = ent.offset * 2
                length = ent.length * 2
                emoji_char = utf16_text[start:start+length].decode('utf-16-le')
                
                if "premium_emoji_map" not in data:
                    data["premium_emoji_map"] = {}
                
                if emoji_char in data["premium_emoji_map"]:
                    if ent.custom_emoji_id not in data["premium_emoji_map"][emoji_char]:
                        data["premium_emoji_map"][emoji_char].append(ent.custom_emoji_id)
                else:
                    data["premium_emoji_map"][emoji_char] = [ent.custom_emoji_id]
                learned_count += 1
                
        if learned_count > 0:
            save_data()
            send_premium(m.chat.id, f"✅ {learned_count} emoji learn ho gaye!\nTotal emojis: {len(data.get('premium_emoji_map', {}))}")
        else:
            bot.send_message(m.chat.id, "❌ koi custom_emoji nahi mila. Sirf premium emoji bhejo.")

# ═════════════════════════════════════════════
# JOIN REQUEST — accept nahi, sirf DM
# ═════════════════════════════════════════════
@bot.chat_join_request_handler()
def on_join_request(req: types.ChatJoinRequest):
    uid = req.from_user.id
    add_req_user(uid)
    msg = data["join_message"] or "hello!"
    if send_premium(uid, msg):
        logger.info(f"join DM ok -> {uid}")

# ═════════════════════════════════════════════
# USER MESSAGE -> pehli baar reply btn, phir silent forward
# ═════════════════════════════════════════════
@bot.message_handler(
    content_types=["text", "photo", "video", "document", "voice", "audio", "sticker", "animation"],
    func=lambda m: not is_admin(m.from_user.id)
)
def user_to_admin(m: types.Message):
    add_user(m.from_user.id)
    u = m.from_user
    for aid in ADMIN_IDS:
        try:
            admin_state = states.get(aid, {})
            if admin_state.get("mode") == "personal_msg" and admin_state.get("target") != u.id:
                bot.forward_message(aid, m.chat.id, m.message_id)
                continue
            if (aid, u.id) in notified_users:
                bot.forward_message(aid, m.chat.id, m.message_id)
                continue
            header = f"📨 <b>NEW MESSAGE</b>\n👤 {u.first_name or ''}{(' @' + u.username) if u.username else ''}\n🆔 <code>{u.id}</code>\n🔗 <a href=\"tg://user?id={u.id}\">profile</a>"
            bot.send_message(aid, header, parse_mode="HTML", disable_web_page_preview=True, reply_markup=reply_user_kb(u.id))
            bot.forward_message(aid, m.chat.id, m.message_id)
            notified_users.add((aid, u.id))
        except Exception as e:
            logger.warning(f"admin fwd {aid}: {e}")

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
    bot.infinity_polling(timeout=20, long_polling_timeout=10)
