#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════╗
║  🏆 ULTIMATE AUTO ACCEPT BOT v4.0         ║
║  ALL FEATURES | GLOWING | PREMIUM | FIXED ║
╚══════════════════════════════════════════════╝
"""

import asyncio, os, json
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    ChatJoinRequestHandler, CallbackQueryHandler,
    ConversationHandler, ContextTypes, filters
)
from telegram.constants import ParseMode

# ═══════════ CONFIG ═══════════
BOT_TOKEN = os.getenv("BOT_TOKEN", "PASTE_NEW_BOT_TOKEN_HERE")
ADMIN_IDS = [8498419947]

BASE_DIR = "/data/data/com.termux/files/home/probots"
DATA_FILE = os.path.join(BASE_DIR, "data.json")
WELCOME_DIR = os.path.join(BASE_DIR, "welcome_files")
os.makedirs(BASE_DIR, exist_ok=True)
os.makedirs(WELCOME_DIR, exist_ok=True)

ADDING_CONTENT = 1
EDITING_CONTENT = 2
FORCE_SUB_STATE = 3
OWNER_LINK_SELECT = 4
OWNER_LINK_URL = 5
OWNER_LINK_LABEL = 6

DEFAULT_DATA = {
    "channels": {},
    "global_welcome_contents": [],
    "global_buttons": [],
    "owner_links": {},  # content number -> {url, text}
    "force_sub_channels": [],
    "global_stats": {"total_approved": 0, "today_approved": 0, "last_reset": str(datetime.now().date()), "total_failed": 0},
    "settings": {"delay": 2, "notify_admin": True},
    "blacklist": [],
}

def load_data():
    try:
        if os.path.exists(DATA_FILE):
            with open(DATA_FILE, 'r') as f:
                loaded = json.load(f)
                for k in DEFAULT_DATA:
                    if k not in loaded: loaded[k] = DEFAULT_DATA[k]
                return loaded
    except: pass
    return DEFAULT_DATA.copy()

def save_data(d):
    with open(DATA_FILE, 'w') as f: json.dump(d, f, indent=4)

data = load_data()

def is_admin(uid): return uid in ADMIN_IDS

def check_daily():
    today = str(datetime.now().date())
    if data["global_stats"]["last_reset"] != today:
        data["global_stats"]["today_approved"] = 0
        data["global_stats"]["last_reset"] = today
        save_data(data)

def get_contents(chat_id):
    cid = str(chat_id)
    if cid in data["channels"] and data["channels"][cid].get("welcome_contents"):
        return data["channels"][cid]["welcome_contents"]
    return data.get("global_welcome_contents", [])

def get_buttons(chat_id):
    cid = str(chat_id)
    if cid in data["channels"] and data["channels"][cid].get("buttons"):
        return data["channels"][cid]["buttons"]
    return data.get("global_buttons", [])

def shift_owner_links_after_delete(deleted_number):
    old = data.get("owner_links", {})
    new = {}
    for key, value in old.items():
        try: n = int(key)
        except: continue
        if n == deleted_number: continue
        new[str(n - 1 if n > deleted_number else n)] = value
    data["owner_links"] = new

def move_owner_link_numbers(old_number, new_number):
    old_links = data.get("owner_links", {})
    values = [old_links.get(str(i)) for i in range(1, len(data.get("global_welcome_contents", [])) + 1)]
    if 1 <= old_number <= len(values) and 1 <= new_number <= len(values):
        moved = values.pop(old_number - 1)
        values.insert(new_number - 1, moved)
        data["owner_links"] = {str(i): value for i, value in enumerate(values, 1) if value}

# ═══════════ FORCE SUB CHECK ═══════════
async def check_force_sub(user_id, context):
    for chan_id in data.get("force_sub_channels", []):
        try:
            member = await context.bot.get_chat_member(chan_id, user_id)
            if member.status in ['left', 'kicked', 'banned']:
                return False, chan_id
        except: pass
    return True, None

# ═══════════ JOIN HANDLER ═══════════
async def handle_join(update: Update, context: ContextTypes.DEFAULT_TYPE):
    check_daily()
    req = update.chat_join_request
    user = req.from_user
    chat = update.effective_chat
    uid = user.id
    name = user.first_name
    chat_id = chat.id
    channel = chat.title

    if uid in data.get("blacklist", []):
        try: await req.decline()
        except: pass
        return

    ckey = str(chat_id)
    if ckey not in data["channels"]:
        data["channels"][ckey] = {
            "name": channel, "welcome_contents": [], "buttons": [],
            "stats": {"approved": 0}, "settings": {"send_welcome": True}
        }

    try:
        await req.approve()
        data["global_stats"]["total_approved"] += 1
        data["global_stats"]["today_approved"] += 1
        data["channels"][ckey]["stats"]["approved"] += 1
        save_data(data)

        await asyncio.sleep(data["settings"].get("delay", 2))

        # FORCE SUB CHECK
        sub_ok, missing = await check_force_sub(uid, context)
        if not sub_ok:
            try:
                cinfo = await context.bot.get_chat(missing)
                await context.bot.send_message(uid,
                    f"⚠️ Join {cinfo.title} first!",
                    reply_markup=InlineKeyboardMarkup([[
                        InlineKeyboardButton(f"✨ Join {cinfo.title} ✨", url=f"https://t.me/{cinfo.username}")
                    ]])
                )
                return
            except: pass

        # SEND WELCOME
        if data["channels"][ckey]["settings"].get("send_welcome", True):
            contents = get_contents(chat_id)
            buttons = get_buttons(chat_id)

            if contents:
                for content_no, item in enumerate(contents, 1):
                    try:
                        owner_link = data.get("owner_links", {}).get(str(content_no))
                        owner_markup = None
                        if owner_link and owner_link.get("url"):
                            owner_label = owner_link.get("text") or "💬 Contact Owner"
                            owner_markup = InlineKeyboardMarkup([[InlineKeyboardButton(owner_label, url=owner_link["url"])]] )

                        if item["type"] == "text":
                            txt = item["content"].replace("{name}", name).replace("{channel}", channel)
                            await context.bot.send_message(uid, txt, parse_mode=ParseMode.HTML, reply_markup=owner_markup)
                        elif item["type"] == "document":
                            if os.path.exists(item["content"]):
                                with open(item["content"], 'rb') as f:
                                    await context.bot.send_document(uid, f, filename=item.get("filename","file"), caption=item.get("caption",""), reply_markup=owner_markup)
                        elif item["type"] == "video":
                            if os.path.exists(item["content"]):
                                with open(item["content"], 'rb') as f:
                                    await context.bot.send_video(uid, f, caption=item.get("caption",""), reply_markup=owner_markup)
                        elif item["type"] == "photo":
                            if os.path.exists(item["content"]):
                                with open(item["content"], 'rb') as f:
                                    await context.bot.send_photo(uid, f, caption=item.get("caption",""), reply_markup=owner_markup)
                        elif item["type"] == "voice":
                            if os.path.exists(item["content"]):
                                with open(item["content"], 'rb') as f:
                                    await context.bot.send_voice(uid, f, caption=item.get("caption",""), reply_markup=owner_markup)
                        await asyncio.sleep(0.3)
                    except: pass

            if buttons:
                keyboard = []
                for btn in buttons:
                    keyboard.append([InlineKeyboardButton(f"✨ {btn['text']} ✨", url=btn["url"])])
                if keyboard:
                    await context.bot.send_message(uid, "", reply_markup=InlineKeyboardMarkup(keyboard))

        if data["settings"].get("notify_admin"):
            for aid in ADMIN_IDS:
                try: await context.bot.send_message(aid, f"✅ {name} → {channel}")
                except: pass

    except Exception as e:
        data["global_stats"]["total_failed"] += 1
        save_data(data)
        print(f"Error: {e}")

# ═══════════ COMMANDS ═══════════
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if is_admin(update.effective_user.id):
        await update.message.reply_text(
            f"🤖 <b>ULTIMATE BOT v4.0</b>\n\n"
            f"🎨 /welcome - Builder\n📊 /stats - Stats\n📢 /channels - Channels\n"
            f"🔒 /force - Force Sub\n🚫 /blacklist - Blacklist\n"
            f"💾 /backup - Backup\n⚙️ /settings - Settings\n🔄 /reset - Reset",
            parse_mode=ParseMode.HTML
        )
    else:
        await update.message.reply_text("🤖 Bot Active!")

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "<b>COMMANDS:</b>\n/welcome /stats /channels /force /blacklist /backup /settings /reset",
        parse_mode=ParseMode.HTML
    )

async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    check_daily()
    gs = data["global_stats"]
    await update.message.reply_text(
        f"📊 <b>STATS</b>\n\nToday: {gs['today_approved']}\nTotal: {gs['total_approved']}\nFailed: {gs['total_failed']}\nChannels: {len(data['channels'])}",
        parse_mode=ParseMode.HTML
    )

async def channels_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    if not data["channels"]:
        await update.message.reply_text("📢 No channels! Add bot as admin.")
        return
    text = "📢 <b>CHANNELS</b>\n\n"
    for cid, info in data["channels"].items():
        text += f"• {info['name']}\n  Approved: {info['stats']['approved']} | ID: <code>{cid}</code>\n\n"
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)

async def backup_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    try:
        with open(DATA_FILE, 'rb') as f:
            await update.message.reply_document(f, filename=f"backup_{datetime.now():%Y%m%d}.json", caption="💾 Backup")
    except Exception as e:
        await update.message.reply_text(f"❌ {e}")

async def reset_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    data["global_stats"] = DEFAULT_DATA["global_stats"].copy()
    for c in data["channels"]: data["channels"][c]["stats"] = {"approved": 0}
    save_data(data)
    await update.message.reply_text("✅ Stats reset!")

# ═══════════ SETTINGS ═══════════
async def settings_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    s = data["settings"]
    await update.message.reply_text(
        f"⚙️ <b>SETTINGS</b>\n\nDelay: {s['delay']}s\nNotify: {'✅' if s['notify_admin'] else '❌'}\n\n/setdelay 3 /notifyon /notifyoff",
        parse_mode=ParseMode.HTML
    )

async def set_delay(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    try:
        d = int(context.args[0])
        if 0 <= d <= 10:
            data["settings"]["delay"] = d; save_data(data)
            await update.message.reply_text(f"✅ Delay: {d}s")
    except: pass

async def notify_on(update, context):
    if not is_admin(update.effective_user.id): return
    data["settings"]["notify_admin"] = True; save_data(data)
    await update.message.reply_text("🔔 Notify: ON")

async def notify_off(update, context):
    if not is_admin(update.effective_user.id): return
    data["settings"]["notify_admin"] = False; save_data(data)
    await update.message.reply_text("🔔 Notify: OFF")

# ═══════════ FORCE SUBSCRIBE ═══════════
async def force_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    force = data.get("force_sub_channels", [])
    text = f"🔒 <b>FORCE SUB</b> ({len(force)})\n\n"
    for i, cid in enumerate(force, 1):
        try:
            chat = await context.bot.get_chat(cid)
            text += f"{i}. {chat.title}\n"
        except: text += f"{i}. Unknown\n"
    text += "\n/addforce - Add\n/delforce - Remove"
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)

async def add_force_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return ConversationHandler.END
    await update.message.reply_text("🔒 Channel @username ya ID bhejo:\n/cancel", parse_mode=ParseMode.HTML)
    return FORCE_SUB_STATE

async def add_force_save(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chan = update.message.text.strip()
    try:
        chat = await context.bot.get_chat(chan)
        cid = str(chat.id)
        if cid not in data.get("force_sub_channels", []):
            data.setdefault("force_sub_channels", []).append(cid)
            save_data(data)
            await update.message.reply_text(f"✅ {chat.title} added!")
        else: await update.message.reply_text("⚠️ Already added!")
    except Exception as e:
        await update.message.reply_text(f"❌ {e}")
    return ConversationHandler.END

# ═══════════ BLACKLIST ═══════════
async def blacklist_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    bl = data.get("blacklist", [])
    text = f"🚫 <b>BLACKLIST</b> ({len(bl)})\n\n"
    for uid in bl[:20]: text += f"• <code>{uid}</code>\n"
    text += "\n/addblack - Add\n/delblack - Remove"
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)

async def add_black(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return ConversationHandler.END
    await update.message.reply_text("User ID bhejo:\n/cancel")
    return 99

async def save_black(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        uid = int(update.message.text.strip())
        if uid not in data.get("blacklist", []):
            data.setdefault("blacklist", []).append(uid)
            save_data(data)
            await update.message.reply_text(f"✅ {uid} blacklisted!")
        else: await update.message.reply_text("⚠️ Already!")
    except: await update.message.reply_text("❌ Invalid ID!")
    return ConversationHandler.END

# ═══════════ WELCOME MENU ═══════════
async def welcome_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("❌ Admin only!")
        return

    contents = data.get("global_welcome_contents", [])
    buttons = data.get("global_buttons", [])

    text = f"🎨 <b>WELCOME BUILDER v4.0</b>\n\n📝 Contents: {len(contents)}\n🔘 Buttons: {len(buttons)}\n🔒 Force: {len(data.get('force_sub_channels',[]))}\n\n"

    if contents:
        text += "<b>Current Order:</b>\n"
        for i, item in enumerate(contents, 1):
            if item["type"] == "text": text += f"  {i}. 📝 {item['content'][:40]}...\n"
            else: text += f"  {i}. 📁 {item['type'].upper()}\n"

    text += "\n⚡ <b>Choose Action:</b>"

    keyboard = [
        [InlineKeyboardButton("✨ ➕ Add Content ✨", callback_data="w_add")],
        [InlineKeyboardButton("🔗 Set Owner Link", callback_data="w_owner")],
        [InlineKeyboardButton("🔗 Add Glowing Button", callback_data="w_btn")],
        [InlineKeyboardButton("✏️ Edit Content", callback_data="w_edit"),
         InlineKeyboardButton("🗑️ Delete", callback_data="w_del")],
        [InlineKeyboardButton("🔄 Reorder", callback_data="w_order"),
         InlineKeyboardButton("👁️ Preview", callback_data="w_preview")],
        [InlineKeyboardButton("💥 Clear All", callback_data="w_clear"),
         InlineKeyboardButton("📊 Stats", callback_data="w_stats")],
    ]

    if isinstance(update, Update) and update.message:
        await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(keyboard))
    else:
        await update.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(keyboard))

# ═══════════ WELCOME CALLBACKS ═══════════
async def welcome_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if not is_admin(query.from_user.id): return

    cmd = query.data
    contents = data.get("global_welcome_contents", [])

    if cmd == "w_add":
        await query.edit_message_text("📤 <b>ADD CONTENT</b>\n\nJo add karna hai wahi bhejo!\n• Text/Emoji\n• APK/Document\n• Video\n• Photo\n• Voice\n\n/cancel", parse_mode=ParseMode.HTML)
        context.user_data["welcome_action"] = "add"
        return ADDING_CONTENT

    elif cmd == "w_btn":
        await query.edit_message_text("🔘 <b>ADD BUTTON</b>\n\nFormat: <code>Text | URL</code>\nExample: <code>Join | https://t.me/abc</code>\n\n/cancel", parse_mode=ParseMode.HTML)
        context.user_data["welcome_action"] = "button"
        return ADDING_CONTENT

    elif cmd == "w_owner":
        if not contents:
            await query.edit_message_text("⚠️ Pehle welcome content add karo. /welcome")
            return ConversationHandler.END
        prompt = "🔗 <b>SET OWNER LINK</b>\n\nContent number bhejo jiske saath owner link attach karna hai:\n\n"
        for i, item in enumerate(contents, 1):
            kind = "📝 Text" if item.get("type") == "text" else "📁 " + item.get("type", "content").upper()
            prompt += f"{i}. {kind}\n"
        prompt += "\nNumber bhejo (0 = cancel):"
        await query.edit_message_text(prompt, parse_mode=ParseMode.HTML)
        context.user_data["welcome_action"] = "owner_select"
        return EDITING_CONTENT

    elif cmd == "w_edit":
        if not contents: await query.edit_message_text("⚠️ No content!"); return ConversationHandler.END
        text = "✏️ <b>SELECT TO EDIT:</b>\n\n"
        for i, item in enumerate(contents, 1): text += f"{i}. {'📝' if item['type']=='text' else '📁'} {item.get('content','')[:40]}...\n"
        text += "\nNumber bhejo:"
        await query.edit_message_text(text, parse_mode=ParseMode.HTML)
        context.user_data["welcome_action"] = "edit_select"
        return EDITING_CONTENT

    elif cmd == "w_del":
        if not contents: await query.edit_message_text("⚠️ No content!"); return ConversationHandler.END
        text = "🗑️ <b>SELECT TO DELETE:</b>\n\n"
        for i, item in enumerate(contents, 1): text += f"{i}. {'📝' if item['type']=='text' else '📁'} {item.get('content','')[:40]}...\n"
        text += "\nNumber (0=cancel):"
        await query.edit_message_text(text, parse_mode=ParseMode.HTML)
        context.user_data["welcome_action"] = "delete"
        return EDITING_CONTENT

    elif cmd == "w_order":
        if len(contents) < 2: await query.edit_message_text("⚠️ Need 2+ items!"); return ConversationHandler.END
        text = "🔄 <b>REORDER</b>\n\n"
        for i, item in enumerate(contents, 1): text += f"{i}. {'📝' if item['type']=='text' else '📁'} {item['type'].upper()}\n"
        text += "\nFormat: <code>old new</code>\nExample: <code>2 1</code>"
        await query.edit_message_text(text, parse_mode=ParseMode.HTML)
        context.user_data["welcome_action"] = "reorder"
        return EDITING_CONTENT

    elif cmd == "w_preview":
        if not contents: await query.edit_message_text("⚠️ No content!"); return ConversationHandler.END
        text = "👁️ <b>PREVIEW</b>\n\n"
        for i, item in enumerate(contents, 1): text += f"{i}. {'📝' if item['type']=='text' else '📁'} {item.get('content','')[:80]}...\n\n"
        text += f"🔘 Buttons: {len(data.get('global_buttons',[]))}"
        kb = [[InlineKeyboardButton("🔙 Back to Menu", callback_data="w_back")]]
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return ConversationHandler.END

    elif cmd == "w_clear":
        data["global_welcome_contents"] = []; data["global_buttons"] = []; data["owner_links"] = {}
        save_data(data)
        await query.edit_message_text("✅ Cleared! /welcome")
        return ConversationHandler.END

    elif cmd == "w_back":
        await welcome_menu(query, context)
        return ConversationHandler.END

    elif cmd == "w_stats":
        gs = data["global_stats"]
        kb = [[InlineKeyboardButton("🔙 Back", callback_data="w_back")]]
        await query.edit_message_text(f"📊 <b>STATS</b>\n\nToday: {gs['today_approved']}\nTotal: {gs['total_approved']}\nChannels: {len(data['channels'])}", parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return ConversationHandler.END

    return ConversationHandler.END

# ═══════════ SAVE CONTENT ═══════════
async def save_content(update: Update, context: ContextTypes.DEFAULT_TYPE):
    action = context.user_data.get("welcome_action", "")
    msg = update.message

    if action == "add":
        fname = f"w_{len(data['global_welcome_contents'])}_{datetime.now():%H%M%S}"
        saved = False
        if msg.text:
            data["global_welcome_contents"].append({"type": "text", "content": msg.text, "caption": ""})
            saved = True
        elif msg.document:
            try:
                file = await msg.document.get_file()
                ext = os.path.splitext(msg.document.file_name or ".file")[1]
                fpath = os.path.join(WELCOME_DIR, f"{fname}{ext}")
                await file.download_to_drive(fpath)
                data["global_welcome_contents"].append({"type": "document", "content": fpath, "filename": msg.document.file_name or "file", "caption": msg.caption or ""})
                saved = True
            except Exception as e: await msg.reply_text(f"❌ {e}")
        elif msg.video:
            try:
                file = await msg.video.get_file()
                fpath = os.path.join(WELCOME_DIR, f"{fname}.mp4")
                await file.download_to_drive(fpath)
                data["global_welcome_contents"].append({"type": "video", "content": fpath, "caption": msg.caption or ""})
                saved = True
            except Exception as e: await msg.reply_text(f"❌ {e}")
        elif msg.photo:
            try:
                file = await msg.photo[-1].get_file()
                fpath = os.path.join(WELCOME_DIR, f"{fname}.jpg")
                await file.download_to_drive(fpath)
                data["global_welcome_contents"].append({"type": "photo", "content": fpath, "caption": msg.caption or ""})
                saved = True
            except Exception as e: await msg.reply_text(f"❌ {e}")
        elif msg.voice:
            try:
                file = await msg.voice.get_file()
                fpath = os.path.join(WELCOME_DIR, f"{fname}.ogg")
                await file.download_to_drive(fpath)
                data["global_welcome_contents"].append({"type": "voice", "content": fpath, "caption": msg.caption or ""})
                saved = True
            except Exception as e: await msg.reply_text(f"❌ {e}")

        if saved:
            save_data(data)
            await msg.reply_text(f"✅ Added! ({len(data['global_welcome_contents'])} items)\n/welcome")
        else:
            await msg.reply_text("❌ Unsupported!")
            return ADDING_CONTENT
        context.user_data["welcome_action"] = ""
        return ConversationHandler.END

    elif action == "owner_url":
        idx = context.user_data.get("owner_content_index", 0)
        if msg.text and msg.text.strip().lower() == "/skip":
            data.setdefault("owner_links", {}).pop(str(idx), None)
            save_data(data)
            context.user_data["welcome_action"] = ""
            context.user_data.pop("owner_content_index", None)
            await msg.reply_text(f"✅ Owner link removed from content #{idx}.\n/welcome")
            return ConversationHandler.END
        link = (msg.text or "").strip()
        if not (link.startswith("https://t.me/") or link.startswith("http://t.me/")):
            await msg.reply_text("❌ Telegram link bhejo (https://t.me/...) ya /skip se remove karo.")
            return ADDING_CONTENT
        context.user_data["owner_pending_url"] = link
        context.user_data["welcome_action"] = "owner_label"
        await msg.reply_text("✏️ Owner button ka text bhejo (ya /skip = 💬 Contact Owner):")
        return ADDING_CONTENT

    elif action == "owner_label":
        idx = context.user_data.get("owner_content_index", 0)
        label = (msg.text or "").strip()
        if label.lower() == "/skip" or not label:
            label = "💬 Contact Owner"
        data.setdefault("owner_links", {})[str(idx)] = {
            "url": context.user_data.get("owner_pending_url", ""),
            "text": label[:64]
        }
        save_data(data)
        context.user_data["welcome_action"] = ""
        context.user_data.pop("owner_content_index", None)
        context.user_data.pop("owner_pending_url", None)
        await msg.reply_text(f"✅ Owner button saved for content #{idx}.\n/welcome")
        return ConversationHandler.END

    elif action == "button":
        if "|" in msg.text:
            parts = msg.text.split("|", 1)
            data["global_buttons"].append({"text": parts[0].strip(), "url": parts[1].strip()})
            save_data(data)
            await msg.reply_text(f"✅ Button added!\n/welcome")
        else:
            await msg.reply_text("❌ Format: Text | URL")
            return ADDING_CONTENT
        context.user_data["welcome_action"] = ""
        return ConversationHandler.END

    return ConversationHandler.END

# ═══════════ EDIT HANDLERS ═══════════
async def handle_edit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    action = context.user_data.get("welcome_action", "")
    msg = update.message
    contents = data["global_welcome_contents"]

    if action in ["edit_select", "delete"]:
        try:
            idx = int(msg.text.strip()) - 1
            if idx == -1 and action == "delete":
                await msg.reply_text("❌ Cancelled"); return ConversationHandler.END
            if 0 <= idx < len(contents):
                if action == "edit_select":
                    context.user_data["edit_index"] = idx
                    await msg.reply_text(f"✏️ Editing #{idx+1}. Naya content bhejo:\n/cancel")
                    context.user_data["welcome_action"] = "edit_save"
                    return ADDING_CONTENT
                else:
                    deleted = contents.pop(idx)
                    shift_owner_links_after_delete(idx + 1)
                    if deleted["type"] != "text" and os.path.exists(deleted.get("content","")):
                        try: os.remove(deleted["content"])
                        except: pass
                    save_data(data)
                    await msg.reply_text(f"✅ Deleted! /welcome")
            else: await msg.reply_text("❌ Invalid!")
        except: await msg.reply_text("❌ Number bhejo!")
        context.user_data["welcome_action"] = ""
        return ConversationHandler.END

    elif action == "owner_select":
        try:
            idx = int(msg.text.strip())
            if idx == 0:
                await msg.reply_text("❌ Cancelled. /welcome")
                context.user_data["welcome_action"] = ""
                return ConversationHandler.END
            if idx < 1 or idx > len(contents):
                await msg.reply_text("❌ Content number valid nahi. Dobara number bhejo:")
                return EDITING_CONTENT
            context.user_data["owner_content_index"] = idx
            context.user_data["welcome_action"] = "owner_url"
            current = data.get("owner_links", {}).get(str(idx))
            status = f"\nCurrent link: {current.get('url')}" if current else "\nIs content par abhi owner link set nahi hai."
            await msg.reply_text(f"🔗 Content #{idx} selected.{status}\n\nOwner DM link paste karo, ya /skip se remove karo:")
            return ADDING_CONTENT
        except ValueError:
            await msg.reply_text("❌ Number bhejo:")
            return EDITING_CONTENT

    elif action == "reorder":
        try:
            parts = msg.text.strip().split()
            old, new = int(parts[0])-1, int(parts[1])-1
            if 0 <= old < len(contents) and 0 <= new < len(contents):
                item = contents.pop(old)
                contents.insert(new, item)
                move_owner_link_numbers(old + 1, new + 1)
                save_data(data)
                await msg.reply_text(f"✅ Reordered! /welcome")
            else: await msg.reply_text("❌ Invalid!")
        except: await msg.reply_text("❌ Format: old new")
        context.user_data["welcome_action"] = ""
        return ConversationHandler.END

    return ConversationHandler.END

async def save_edit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    idx = context.user_data.get("edit_index", -1)
    contents = data["global_welcome_contents"]
    if idx < 0 or idx >= len(contents):
        await update.message.reply_text("❌ Error!"); return ConversationHandler.END

    msg = update.message
    old = contents[idx]
    if old["type"] != "text" and os.path.exists(old.get("content","")):
        try: os.remove(old["content"])
        except: pass

    fname = f"edit_{idx}_{datetime.now():%H%M%S}"
    if msg.text: contents[idx] = {"type": "text", "content": msg.text, "caption": ""}
    elif msg.document:
        file = await msg.document.get_file()
        ext = os.path.splitext(msg.document.file_name or ".file")[1]
        fpath = os.path.join(WELCOME_DIR, f"{fname}{ext}")
        await file.download_to_drive(fpath)
        contents[idx] = {"type": "document", "content": fpath, "filename": msg.document.file_name or "file", "caption": msg.caption or ""}
    elif msg.video:
        file = await msg.video.get_file()
        fpath = os.path.join(WELCOME_DIR, f"{fname}.mp4")
        await file.download_to_drive(fpath)
        contents[idx] = {"type": "video", "content": fpath, "caption": msg.caption or ""}
    elif msg.photo:
        file = await msg.photo[-1].get_file()
        fpath = os.path.join(WELCOME_DIR, f"{fname}.jpg")
        await file.download_to_drive(fpath)
        contents[idx] = {"type": "photo", "content": fpath, "caption": msg.caption or ""}
    elif msg.voice:
        file = await msg.voice.get_file()
        fpath = os.path.join(WELCOME_DIR, f"{fname}.ogg")
        await file.download_to_drive(fpath)
        contents[idx] = {"type": "voice", "content": fpath, "caption": msg.caption or ""}
    else:
        await update.message.reply_text("❌ Unsupported!"); return ADDING_CONTENT

    save_data(data)
    context.user_data["edit_index"] = -1
    context.user_data["welcome_action"] = ""
    await update.message.reply_text("✅ Updated! /welcome")
    return ConversationHandler.END

# ═══════════ CANCEL ═══════════
async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("❌ Cancelled\n/welcome")
    return ConversationHandler.END

# ═══════════ MAIN ═══════════
def main():
    print("\n" + "="*60)
    print("🏆 ULTIMATE BOT v4.0 - ALL FEATURES!")
    print("="*60 + "\n")

    if not BOT_TOKEN or BOT_TOKEN == "PASTE_NEW_BOT_TOKEN_HERE":
        raise RuntimeError("Set BOT_TOKEN environment variable to your new BotFather token first.")
    app = Application.builder().token(BOT_TOKEN).build()

    # JOIN
    app.add_handler(ChatJoinRequestHandler(handle_join))

    # COMMANDS
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("welcome", welcome_menu))
    app.add_handler(CommandHandler("admin", welcome_menu))
    app.add_handler(CommandHandler("stats", stats_cmd))
    app.add_handler(CommandHandler("channels", channels_cmd))
    app.add_handler(CommandHandler("backup", backup_cmd))
    app.add_handler(CommandHandler("reset", reset_cmd))
    app.add_handler(CommandHandler("force", force_menu))
    app.add_handler(CommandHandler("blacklist", blacklist_menu))
    app.add_handler(CommandHandler("settings", settings_cmd))
    app.add_handler(CommandHandler("setdelay", set_delay))
    app.add_handler(CommandHandler("notifyon", notify_on))
    app.add_handler(CommandHandler("notifyoff", notify_off))

    # WELCOME CONVERSATION
    conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(welcome_callback, pattern="^w_")],
        statesimport os
import json
import logging
import threading
import random
from flask import Flask
import telebot
from telebot import types
from telebot.types import MessageEntity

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
# 20 PREMIUM EMOJIS
# ═════════════════════════════════════════════
PREMIUM_EMOJI_MAP = {
    "✅": ["6113743365826677162"],
    "📢": ["5931641120458018914"],
    "🧠": ["6271505894089952985"],
    "🔄": ["6242148104699648157"],
    "🥳": ["6242018680155152197"],
    "🦸‍♂": ["6242014252043868089"],
    "😄": ["6240160909231135849"],
    "🥏": ["6242113113601089103"],
    "❤️‍🔥": ["6242105356890151132"],
    "🔗": ["6116012762121377264"],
    "📎": ["6118262478875922552"],
    "🔺": ["5823288729191584314"],
    "📌": ["6068848489293422081"],
    "☄️": ["6068866888933317376"],
    "💁‍♀": ["6068998173198655021"],
    "💸": ["6332581398485931268"],
    "🔴": ["4992743110430687913"],
    "😉": ["6242158090498610126"],
    "😌": ["6242183396445918139"],
    "😍": ["6242440158180808121"],
    "🥰": ["6242062076504709224"],
    "📥": ["6330021121236145815"],
    "🔥": ["6332589971240655050"],
    "🚨": ["6334665239308537561"],
    "🚀": ["6332241232781121574"],
    "🔮": ["5042302287087666158"],
    "👑": ["5816539591812845173"],
    "🔛": ["5990026957419453239"],
    "👀": ["6053362469311617342"],
    "🤡": ["5323588426971227340"],
    "😀": ["6105039966788655018"],
    "🔼": ["6105002832501414007"],
    "🆘": ["5294057271226017876"],
    "🆑": ["5294125024335112026"],
    "🅾️": ["5292250898175633031"],
    "🅱️": ["5294194388056941995"],
    "🆎": ["5294467530797098107"],
    "🌹": ["6278173680493137560"],
    "💎": ["6204123844400124499"],
    "😂": ["6246887506621507085"],
    "📈": ["6093561301617875302"],
    "🎁": ["6093372095423585554"],
    "👆": ["6084832734071493634"],
    "💘": ["6266818250818983044"],
    "🎥": ["6264778055454036969"],
    "⭐": ["6138574830917655563"],
    "🍓": ["6242379654976509431"],
    "🍒": ["6242014252043868089"],
    "🍎": ["6242347743369500459"],
    "🍅": ["5900140601948507995"],
    "🌶️": ["5785281906459283269"],
    "🍉": ["6014898614814382254"],
    "🍑": ["6267225207560214192"],
    "🍊": ["6267291337171670780"],
    "🥕": ["6266787022111773140"],
    "🥭": ["6265037836550936046"],
    "🍍": ["6266955436369385728"],
    "🍌": ["6266973397922616654"],
    "🌽": ["6264720734820505831"],
    "🍋": ["6267128480601741166"],
    "🍋‍🟩": ["6267097569722111582"],
    "🍈": ["6267019543051244106"],
    "🍐": ["6267264360482084046"],
    "🥬": ["5244837092042750681"],
    "🫑": ["5246762912428603768"],
    "🍏": ["5224607267797606837"],
    "🥝": ["5276032951342088188"],
    "🥑": ["6111778259374971023"],
    "🫒": ["5949775417274536507"],
    "🥦": ["6246589483135802654"],
    "🥒": ["6244267675355193452"],
    "🫐": ["6246859052463170661"],
    "🍆": ["6246994769134756588"],
    "🍠": ["6242198351522045253"],
    "🫜": ["6242126625568200803"],
    "🥥": ["6030520420187246063"],
    "🥔": ["6030366192206614299"],
    "🍄‍🟫": ["6030433717682442920"],
    "🧅": ["6028145874503208169"],
    "🫚": ["6028220478085140634"],
    "🧄": ["6030617915944866144"],
    "🫘": ["6035277294036061660"],
    "🌰": ["6267152480878990865"],
    "🥜": ["6266818688905648040"],
    "🍞": ["6267264360482084046"],
    "🫓": ["6282702779341346176"],
    "🥐": ["5990107500941155180"],
    "🥖": ["5989930621303004669"],
    "🥯": ["5990238269810415926"],
    "🧇": ["5990350016269523841"],
    "🥞": ["6332180738166755902"],
    "🍳": ["6332256157792474083"],
    "🥚": ["6332473066525824816"],
    "🧀": ["6332189220727165527"],
    "🥓": ["6332297784615506761"],
    "🥩": ["6334316251740902076"],
    "🍗": ["6332595717906895459"],
    "🍖": ["6334586168960619847"],
    "🍔": ["6332546471811880304"],
    "🌭": ["6332159589747790307"],
    "🥪": ["6332240524111517402"],
    "🥨": ["6075586403922613321"],
    "🏳": ["6339025777870246403"],
    "🏴": ["6339262095560807956"],
    "🏁": ["6339005123372531098"],
    "🚩": ["6053143898425923591"],
    "🏳‍🌈": ["6053102331732432506"],
    "🇺🇳": ["6339065871389955418"],
    "🇦🇫": ["6052857209358914564"],
    "🇦🇽": ["6339066575764592250"],
    "🇦🇱": ["6339262924489496713"],
    "🇩🇿": ["6237985246302703400"],
    "🇦🇸": ["6240082457358503826"],
    "🇨🇨": ["6285188903980767740"],
    "🇨🇴": ["6284987710532754549"],
    "🇰🇲": ["6287052181052856661"],
    "🇨🇬": ["6287104253236355155"],
    "🇨🇩": ["6287267320259681921"],
    "🇨🇰": ["6285263550512373440"],
    "🇨🇷": ["6287385861357051284"],
    "🇹🇷": ["5354992008068876024"],
    "🇹🇹": ["5355007482836043677"],
    "🇹🇻": ["5377341072257074555"],
    "🇹🇼": ["5375458772774828569"],
    "🇹🇿": ["5375418116614404422"],
    "🇺🇦": ["5375173015715725713"],
    "🇺🇬": ["6222270837139968654"],
    "🇺🇲": ["6221943109660447566"],
    "🇺🇳": ["6221953348862481057"],
    "🇺🇸": ["6222199261509980700"],
    "🇺🇾": ["6221901877974406204"],
    "🇺🇿": ["5346146797800672155"],
    "🇻🇦": ["6224489303712472312"],
    "🇻🇨": ["6093456762113888541"],
    "🇻🇪": ["5809816842713174497"],
    "✔️": ["5330165881622244007"],
    "☑️": ["5332315315185396200"],
    "⬆️": ["5330515320161446557"],
    "↗️": ["5332355889741442089"],
    "➡️": ["5332554068122414227"],
    "↘️": ["5332617728127674636"],
    "⬇️": ["5330533062671346265"],
    "↙️": ["5332732390869578276"],
    "⬅️": ["5332651666959249030"],
    "↖️": ["5330417699849776583"],
    "↕️": ["5330394730364677082"],
    "↔️": ["6111742817304841054"],
    "↩️": ["6269048584386122161"],
    "↪️": ["6269400956387987689"],
    "⤴️": ["6269232765468676321"],
    "⤵️": ["6149904924579731857"],
    "🔃": ["6269377265348383859"],
    "🔄": ["6269458311381258421"],
    "🔙": ["6156513311585211842"],
    "🔛": ["6319056439096644016"],
    "🔝": ["6147942648511469492"],
    "🔚": ["6149683785303595272"],
    "🔜": ["5323442290708985472"],
    "🆕": ["5397782960512444700"],
    "🆓": ["6244574039667383201"],
    "🆙": ["6246891007019850969"],
    "🤷‍♀": ["6247042980142652905"],
    "🆗": ["6246515983360465678"],
    "🆒": ["6246999343274925978"],
    "🆖": ["6241993399977647842"],
    "ℹ️": ["6035277294036061660"],
    "🅿️": ["5785281906459283269"],
    "🈁": ["6014898614814382254"],
    "🈂️": ["6266787717896476444"],
    "🈳": ["6264695922794435129"],
    "🔣": ["6264989131621798851"],
    "🔤": ["6332410244039184167"],
    "🔠": ["6334811650448692061"],
    "🔡": ["6332480157516829285"],
    "🔢": ["6332254542884770988"],
    "#️⃣": ["6332445342511927824"],
    "*️⃣": ["6332502731864937801"],
    "0️⃣": ["6334677754843239333"],
    "1️⃣": ["6332592616940508489"],
    "2️⃣": ["6075586403922613321"],
    "3️⃣": ["6199705590067892461"],
    "4️⃣": ["5203924002380212799"],
    "5️⃣": ["5204354538491899693"],
    "6️⃣": ["5201729420120847803"],
    "7️⃣": ["5204439853722269655"]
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
    entities = []
    for plan_emoji, emoji_ids in PREMIUM_EMOJI_MAP.items():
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

def send_premium(chat_id: int, text: str, reply_markup=None) -> bool:
    """text me premium emoji convert karke bhejta hai"""
    try:
        clean, ents = convert_premium_emojis(text)
        if ents:
            bot.send_message(chat_id, clean, entities=ents,
                             reply_markup=reply_markup,
                             disable_web_page_preview=True)
        else:
            bot.send_message(chat_id, clean,
                             reply_markup=reply_markup,
                             disable_web_page_preview=True)
        return True
    except Exception as e:
        logger.warning(f"send_premium {chat_id}: {e}")
        return False

def send_media_premium(chat_id: int, msg: types.Message,
                       method: str = "photo") -> bool:
    """media + premium caption bhejta hai"""
    try:
        caption = msg.caption or ""
        clean_cap, cap_ents = convert_premium_emojis(caption)

        if method == "photo":
            bot.send_photo(chat_id, msg.photo[-1].file_id,
                           caption=clean_cap,
                           caption_entities=cap_ents if cap_ents else None)
        elif method == "video":
            bot.send_video(chat_id, msg.video.file_id,
                           caption=clean_cap,
                           caption_entities=cap_ents if cap_ents else None,
                           supports_streaming=True)
        elif method == "document":
            bot.send_document(chat_id, msg.document.file_id,
                              caption=clean_cap,
                              caption_entities=cap_ents if cap_ents else None)
        elif method == "voice":
            bot.send_voice(chat_id, msg.voice.file_id,
                           caption=clean_cap,
                           caption_entities=cap_ents if cap_ents else None)
        elif method == "audio":
            bot.send_audio(chat_id, msg.audio.file_id,
                           caption=clean_cap,
                           caption_entities=cap_ents if cap_ents else None)
        elif method == "animation":
            bot.send_animation(chat_id, msg.animation.file_id,
                               caption=clean_cap,
                               caption_entities=cap_ents if cap_ents else None)
        elif method == "sticker":
            bot.send_sticker(chat_id, msg.sticker.file_id)
        return True
    except Exception as e:
        logger.warning(f"send_media {chat_id}: {e}")
        return False

def deliver_message(to_chat: int, msg: types.Message) -> bool:
    """kisi bhi type ka message premium emoji ke saath bhejta hai"""
    try:
        if msg.text:
            return send_premium(to_chat, msg.text)
        elif msg.photo:
            return send_media_premium(to_chat, msg, "photo")
        elif msg.video:
            return send_media_premium(to_chat, msg, "video")
        elif msg.document:
            return send_media_premium(to_chat, msg, "document")
        elif msg.voice:
            return send_media_premium(to_chat, msg, "voice")
        elif msg.audio:
            return send_media_premium(to_chat, msg, "audio")
        elif msg.animation:
            return send_media_premium(to_chat, msg, "animation")
        elif msg.sticker:
            return send_media_premium(to_chat, msg, "sticker")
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
        send_premium(m.chat.id,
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

    if cb == "cancel_chat":
        states.pop(uid, None)
        try:
            bot.edit_message_text("❌ chat closed.", chat_id, msg_id)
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
        send_premium(m.chat.id,
                     f"↩️ <b>REPLY MODE ON</b>\n\n"
                     f"user: <code>{target}</code>\n\n"
                     f"ab jo bhi message bhejega — sirf isi user ko jaayega.\n"
                     f"cancel dabane tak on rahega.")
        return

    if mode == "personal_msg":
        target = st.get("target")
        if not target:
            states.pop(uid, None)
            return
        deliver_message(target, m)
        return

    if mode == "broadcast":
        states.pop(uid, None)
        users = list(data["users"])
        send_premium(m.chat.id, f"📢 broadcasting to {len(users)} users...")
        sent = failed = 0
        for u in users:
            if deliver_message(u, m):
                sent += 1
            else:
                failed += 1
        report = f"✅ sent: {sent}"
        if failed:
            report += f"\n❌ failed: {failed}"
        send_premium(m.chat.id, report)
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
    if send_premium(uid, msg):
        logger.info(f"join DM ok -> {uid}")
    else:
        logger.warning(f"join DM fail -> {uid}")

# ═════════════════════════════════════════════
# USER MESSAGE -> pehli baar reply btn, phir silent forward
# ═════════════════════════════════════════════
@bot.message_handler(
    content_types=["text", "photo", "video", "document", "voice", "audio",
                   "sticker", "animation"],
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

            header = (
                f"📨 <b>NEW MESSAGE</b>\n"
                f"👤 {u.first_name or ''}"
                f"{(' @' + u.username) if u.username else ''}\n"
                f"🆔 <code>{u.id}</code>\n"
                f"🔗 <a href=\"tg://user?id={u.id}\">profile</a>"
            )
            bot.send_message(aid, header, parse_mode="HTML",
                             disable_web_page_preview=True,
                             reply_markup=reply_user_kb(u.id))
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
    logger.info(f"users={len(data['users'])} req={len(data['req_users'])}")
    bot.infinity_polling(timeout=20, long_polling_timeout=10)
