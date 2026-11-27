import os
import json
import asyncio
import logging
import threading
import time
from datetime import datetime
from telebot import TeleBot, types
from telethon import TelegramClient, events
from telethon.sessions import StringSession
from telethon.errors import SessionPasswordNeededError
from telethon.tl.functions.channels import JoinChannelRequest
from telethon.tl.functions.phone import JoinGroupCallRequest, GetGroupCallRequest
from telethon.tl.types import DataJSON, InputGroupCall
from flask import Flask

BOT_TOKEN = "8886140704:AAHmpPYtpWvwpjJJQlaDKJ-roH23b72OLX8"
ADMIN_ID = 6783055606
API_ID = 37344308
API_HASH = "9d7572be2c44f726721ab4d1ba2e2bcd"

app = Flask(__name__)

@app.route('/')
def home():
    return "Combo Bot is running!"

logging.basicConfig(format='%(asctime)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)

bot = TeleBot(BOT_TOKEN, threaded=True, parse_mode="HTML")

DATABASE_FILE = "combo_database.json"

def load_db():
    if os.path.exists(DATABASE_FILE):
        with open(DATABASE_FILE, 'r') as f:
            return json.load(f)
    return {"accounts": {}, "states": {}, "auto_channels": {}}

def save_db():
    with open(DATABASE_FILE, 'w') as f:
        json.dump(db, f, indent=2)

db = load_db()

telethon_loop = asyncio.new_event_loop()
telethon_thread = threading.Thread(target=telethon_loop.run_forever, daemon=True)
telethon_thread.start()

active_clients = {}

def run_async(coro):
    future = asyncio.run_coroutine_threadsafe(coro, telethon_loop)
    return future.result(timeout=60)

def get_main_menu():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("📱 Add Number", callback_data="add_number"),
        types.InlineKeyboardButton("📡 Manual Stream", callback_data="stream")
    )
    markup.add(
        types.InlineKeyboardButton("🤖 Auto Stream Setup", callback_data="auto_stream_menu"),
        types.InlineKeyboardButton("👥 My Accounts", callback_data="my_accounts")
    )
    markup.add(
        types.InlineKeyboardButton("ℹ️ Help", callback_data="help")
    )
    return markup

def get_cancel():
    markup = types.InlineKeyboardMarkup(row_width=1)
    markup.add(types.InlineKeyboardButton("❌ Cancel", callback_data="cancel"))
    return markup

def is_admin(user_id):
    return user_id == ADMIN_ID

@bot.message_handler(commands=['start'])
def cmd_start(message):
    if not is_admin(message.from_user.id):
        bot.reply_to(message, "⛔ Unauthorized")
        return
    db["states"][str(message.from_user.id)] = "idle"
    save_db()
    bot.reply_to(
        message,
        "🤖 <b>Combo Bot - Control Panel</b>\n\nChoose an option below:",
        reply_markup=get_main_menu()
    )

@bot.callback_query_handler(func=lambda call: call.data == "add_number")
def cb_add_number(call):
    if not is_admin(call.from_user.id):
        bot.answer_callback_query(call.id, "⛔", show_alert=True)
        return
    db["states"][str(call.from_user.id)] = "awaiting_number"
    save_db()
    bot.edit_message_text(
        "📱 <b>Send phone number:</b>\n\nFormat: <code>+919876543210</code>",
        chat_id=call.from_user.id,
        message_id=call.message.message_id,
        reply_markup=get_cancel()
    )
    bot.answer_callback_query(call.id)

@bot.message_handler(func=lambda m: db["states"].get(str(m.from_user.id)) == "awaiting_number")
def handle_number(m):
    user_id = m.from_user.id
    phone = m.text.strip().replace("+", "").replace(" ", "").replace("-", "")
    
    if not phone.isdigit() or len(phone) < 10:
        bot.reply_to(m, "❌ Invalid number", reply_markup=get_cancel())
        return
    
    db["states"][str(user_id)] = "awaiting_otp"
    save_db()
    
    status_msg = bot.reply_to(m, "⏳ <b>Sending OTP...</b>")
    
    def send_otp():
        async def _send():
            client = TelegramClient(StringSession(), API_ID, API_HASH)
            await client.connect()
            result = await client.send_code_request(phone)
            active_clients[str(user_id)] = {
                "client": client,
                "phone": phone,
                "code_hash": result.phone_code_hash
            }
            return result.phone_code_hash
        
        try:
            run_async(_send())
            bot.edit_message_text(
                f"✅ <b>OTP sent to {phone}!</b>\n\nEnter OTP code:",
                chat_id=user_id,
                message_id=status_msg.message_id,
                reply_markup=get_cancel()
            )
        except Exception as e:
            logger.error(f"OTP error: {e}")
            bot.edit_message_text(
                f"❌ Failed: {str(e)}",
                chat_id=user_id,
                message_id=status_msg.message_id,
                reply_markup=get_main_menu()
            )
            db["states"][str(user_id)] = "idle"
            save_db()
    
    threading.Thread(target=send_otp, daemon=True).start()

@bot.message_handler(func=lambda m: db["states"].get(str(m.from_user.id)) == "awaiting_otp")
def handle_otp(m):
    user_id = m.from_user.id
    otp = m.text.strip()
    
    client_data = active_clients.get(str(user_id))
    if not client_data:
        bot.reply_to(m, "❌ Session expired. Start again.", reply_markup=get_main_menu())
        db["states"][str(user_id)] = "idle"
        save_db()
        return
    
    status_msg = bot.reply_to(m, "⏳ <b>Verifying OTP...</b>")
    
    def verify_otp():
        async def _verify():
            client = client_data["client"]
            phone = client_data["phone"]
            code_hash = client_data["code_hash"]
            
            try:
                await client.sign_in(phone=phone, code=otp, phone_code_hash=code_hash)
            except SessionPasswordNeededError:
                db["states"][str(user_id)] = "awaiting_2fa"
                save_db()
                bot.edit_message_text(
                    "🔐 <b>2FA Password Required!</b>\n\nEnter password:",
                    chat_id=user_id,
                    message_id=status_msg.message_id,
                    reply_markup=get_cancel()
                )
                return None
            
            session_string = client.session.save()
            me = await client.get_me()
            
            if str(user_id) not in db["accounts"]:
                db["accounts"][str(user_id)] = []
            
            db["accounts"][str(user_id)].append({
                "phone": phone,
                "session": session_string,
                "name": me.first_name or "Unknown",
                "username": me.username or "",
                "added_at": datetime.now().isoformat()
            })
            
            db["states"][str(user_id)] = "idle"
            save_db()
            
            await client.disconnect()
            active_clients.pop(str(user_id), None)
            
            total = len(db["accounts"][str(user_id)])
            
            bot.edit_message_text(
                f"🎉 <b>Account Added!</b>\n\n📱 {phone}\n👤 {me.first_name}\n📊 Total: {total}",
                chat_id=user_id,
                message_id=status_msg.message_id,
                reply_markup=get_main_menu()
            )
            return me
        
        try:
            run_async(_verify())
        except Exception as e:
            logger.error(f"Verify error: {e}")
            bot.edit_message_text(
                f"❌ Failed: {str(e)}",
                chat_id=user_id,
                message_id=status_msg.message_id,
                reply_markup=get_cancel()
            )
    
    threading.Thread(target=verify_otp, daemon=True).start()

@bot.message_handler(func=lambda m: db["states"].get(str(m.from_user.id)) == "awaiting_2fa")
def handle_2fa(m):
    user_id = m.from_user.id
    password = m.text.strip()
    
    client_data = active_clients.get(str(user_id))
    if not client_data:
        bot.reply_to(m, "❌ Session expired.", reply_markup=get_main_menu())
        return
    
    status_msg = bot.reply_to(m, "⏳ <b>Verifying...</b>")
    
    def verify_2fa():
        async def _2fa():
            client = client_data["client"]
            await client.sign_in(password=password)
            
            session_string = client.session.save()
            me = await client.get_me()
            
            if str(user_id) not in db["accounts"]:
                db["accounts"][str(user_id)] = []
            
            db["accounts"][str(user_id)].append({
                "phone": client_data["phone"],
                "session": session_string,
                "name": me.first_name or "Unknown",
                "username": me.username or "",
                "added_at": datetime.now().isoformat()
            })
            
            db["states"][str(user_id)] = "idle"
            save_db()
            await client.disconnect()
            active_clients.pop(str(user_id), None)
            
            bot.edit_message_text(
                f"🎉 <b>Account Added!</b>\n\n📱 {client_data['phone']}\n👤 {me.first_name}",
                chat_id=user_id,
                message_id=status_msg.message_id,
                reply_markup=get_main_menu()
            )
        
        try:
            run_async(_2fa())
        except Exception as e:
            logger.error(f"2FA error: {e}")
            bot.edit_message_text(
                f"❌ Failed: {str(e)}",
                chat_id=user_id,
                message_id=status_msg.message_id,
                reply_markup=get_cancel()
            )
    
    threading.Thread(target=verify_2fa, daemon=True).start()

# ========== MANUAL STREAM SYSTEM ==========

@bot.callback_query_handler(func=lambda call: call.data == "stream")
def cb_stream(call):
    if not is_admin(call.from_user.id):
        bot.answer_callback_query(call.id, "⛔", show_alert=True)
        return
    accounts = db["accounts"].get(str(call.from_user.id), [])
    if not accounts:
        bot.answer_callback_query(call.id, "❌ No accounts!", show_alert=True)
        return
    db["states"][str(call.from_user.id)] = "awaiting_stream"
    save_db()
    bot.edit_message_text(
        f"📡 <b>Send VC Link:</b>\n\nAccounts: {len(accounts)}",
        chat_id=call.from_user.id,
        message_id=call.message.message_id,
        reply_markup=get_cancel()
    )
    bot.answer_callback_query(call.id)

@bot.message_handler(func=lambda m: db["states"].get(str(m.from_user.id)) == "awaiting_stream")
def handle_stream(m):
    user_id = m.from_user.id
    link = m.text.strip()
    db["states"][str(user_id)] = "idle"
    save_db()
    accounts = db["accounts"].get(str(user_id), [])
    status_msg = bot.reply_to(m, f"🚀 <b>Joining {len(accounts)} accounts...</b>", reply_markup=get_main_menu())
    
    def join_stream():
        success = 0
        failed = 0
        
        for i, acc in enumerate(accounts, 1):
            async def _join_vc():
                from telethon import functions as tl_functions
                client = TelegramClient(StringSession(acc["session"]), API_ID, API_HASH)
                await client.connect()
                
                try:
                    me = await client.get_me()
                    username = link.split("/")[-1].split("?")[0].replace("@", "")
                    entity = await client.get_entity(username)
                    
                    try:
                        await client(JoinChannelRequest(entity))
                        await asyncio.sleep(2)
                    except:
                        pass
                    
                    full_channel = await client(tl_functions.channels.GetFullChannelRequest(entity))
                    
                    if full_channel and full_channel.full_chat and full_channel.full_chat.call:
                        call_obj = full_channel.full_chat.call
                        input_call = InputGroupCall(id=call_obj.id, access_hash=call_obj.access_hash)
                        
                        for retry in range(3):
                            try:
                                await client(JoinGroupCallRequest(
                                    call=input_call,
                                    params=DataJSON(data="{}"),
                                    muted=True,
                                    join_as=me
                                ))
                                await client.disconnect()
                                return True
                            except Exception as e:
                                if "SSRC" in str(e).upper() or "RETRY" in str(e).upper():
                                    await asyncio.sleep(3)
                                    continue
                                else:
                                    raise e
                        await client.disconnect()
                        return False
                    else:
                        await client.disconnect()
                        return False
                except Exception as e:
                    logger.error(f"VC join failed for {acc['phone']}: {e}")
                    try:
                        await client.disconnect()
                    except:
                        pass
                    return False
            
            try:
                if run_async(_join_vc()):
                    success += 1
                else:
                    failed += 1
            except:
                failed += 1
            
            try:
                bot.edit_message_text(
                    f"🚀 <b>Processing...</b>\n\n✅ Success: {success}\n❌ Failed: {failed}",
                    chat_id=user_id,
                    message_id=status_msg.message_id
                )
            except:
                pass
            time.sleep(2)
        
        bot.edit_message_text(
            f"✅ <b>Complete!</b>\n\n✅ Success: {success}\n❌ Failed: {failed}",
            chat_id=user_id,
            message_id=status_msg.message_id,
            reply_markup=get_main_menu()
        )
    
    threading.Thread(target=join_stream, daemon=True).start()

# ========== AUTO STREAM SYSTEM (ENHANCED DETECTION) ==========

@bot.callback_query_handler(func=lambda call: call.data == "auto_stream_menu")
def cb_auto_stream_menu(call):
    if not is_admin(call.from_user.id):
        bot.answer_callback_query(call.id, "⛔", show_alert=True)
        return
    
    current_channel = db["auto_channels"].get(str(call.from_user.id), "Not Set")
    
    markup = types.InlineKeyboardMarkup(row_width=1)
    markup.add(
        types.InlineKeyboardButton("⚙️ Set / Change Channel", callback_data="set_auto_channel"),
        types.InlineKeyboardButton("❌ Disable Auto Stream", callback_data="disable_auto_stream"),
        types.InlineKeyboardButton("🔙 Back to Menu", callback_data="back_to_menu")
    )
    
    bot.edit_message_text(
        f"🤖 <b>Auto Stream Status</b>\n━━━━━━━━━━━━━━━━━━\nTarget Channel: <code>{current_channel}</code>\n\n<i>When active, accounts will automatically join the VC whenever it starts in this channel!</i>",
        chat_id=call.from_user.id,
        message_id=call.message.message_id,
        reply_markup=markup
    )
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data == "set_auto_channel")
def cb_set_auto_channel(call):
    db["states"][str(call.from_user.id)] = "awaiting_auto_channel"
    save_db()
    bot.edit_message_text(
        "🤖 <b>Send Auto-Stream Channel/Group Link or Username:</b>\n\nExample: <code>https://t.me/channelname</code> or <code>@channelname</code>",
        chat_id=call.from_user.id,
        message_id=call.message.message_id,
        reply_markup=get_cancel()
    )
    bot.answer_callback_query(call.id)

@bot.message_handler(func=lambda m: db["states"].get(str(m.from_user.id)) == "awaiting_auto_channel")
def handle_auto_channel(m):
    user_id = m.from_user.id
    link = m.text.strip()
    username = link.split("/")[-1].split("?")[0].replace("@", "")
    
    db["auto_channels"][str(user_id)] = username
    db["states"][str(user_id)] = "idle"
    save_db()
    
    bot.reply_to(
        m,
        f"✅ <b>Auto Stream Channel Set Successfully!</b>\nTarget: <code>@{username}</code>\n\nBot is now actively monitoring for live voice chats.",
        reply_markup=get_main_menu()
    )

@bot.callback_query_handler(func=lambda call: call.data == "disable_auto_stream")
def cb_disable_auto_stream(call):
    db["auto_channels"].pop(str(call.from_user.id), None)
    save_db()
    bot.answer_callback_query(call.id, "Auto Stream Disabled", show_alert=True)
    cb_auto_stream_menu(call)

@bot.callback_query_handler(func=lambda call: call.data == "back_to_menu")
def cb_back_menu(call):
    bot.edit_message_text(
        "🤖 <b>Combo Bot - Control Panel</b>\n\nChoose an option below:",
        chat_id=call.from_user.id,
        message_id=call.message.message_id,
        reply_markup=get_main_menu()
    )
    bot.answer_callback_query(call.id)

# Background Auto-Stream Monitor Task (Optimized & Direct Call Fetching)
def background_auto_stream_monitor():
    async def monitor_loop():
        while True:
            try:
                for user_id, channel_name in list(db.get("auto_channels", {}).items()):
                    accounts = db.get("accounts", {}).get(user_id, [])
                    if not accounts or not channel_name:
                        continue
                    
                    # Connect with the first account to scan for live call
                    client = TelegramClient(StringSession(accounts[0]["session"]), API_ID, API_HASH)
                    try:
                        await client.connect()
                        from telethon import functions as tl_functions
                        entity = await client.get_entity(channel_name)
                        
                        # Direct full channel info fetch
                        full_channel = await client(tl_functions.channels.GetFullChannelRequest(entity))
                        
                        if full_channel and full_channel.full_chat and full_channel.full_chat.call:
                            call_obj = full_channel.full_chat.call
                            
                            # Double check group call details to ensure it's actively broadcasting
                            try:
                                group_call_res = await client(GetGroupCallRequest(call=call_obj, limit=1))
                                if group_call_res:
                                    input_call = InputGroupCall(id=call_obj.id, access_hash=call_obj.access_hash)
                                    
                                    # Launch join routine for all accounts
                                    for acc in accounts:
                                        try:
                                            ac_client = TelegramClient(StringSession(acc["session"]), API_ID, API_HASH)
                                            await ac_client.connect()
                                            me = await ac_client.get_me()
                                            
                                            try:
                                                await ac_client(JoinChannelRequest(entity))
                                            except:
                                                pass
                                            
                                            await ac_client(JoinGroupCallRequest(
                                                call=input_call,
                                                params=DataJSON(data="{}"),
                                                muted=True,
                                                join_as=me
                                            ))
                                            await ac_client.disconnect()
                                        except Exception as inner_e:
                                            logger.error(f"Auto-join error for {acc['phone']}: {inner_e}")
                                    
                                    # Sleep for 10 minutes to avoid repeated triggering on the same live stream session
                                    await asyncio.sleep(600)
                            except Exception as gc_err:
                                logger.error(f"Group call check error: {gc_err}")
                                
                    except Exception as e:
                        logger.error(f"Monitor check error for @{channel_name}: {e}")
                    finally:
                        if client.is_connected():
                            await client.disconnect()
            except Exception as outer_e:
                logger.error(f"Background monitor loop error: {outer_e}")
            
            await asyncio.sleep(20) # Check every 20 seconds

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(monitor_loop())

# ========== OTHER HANDLERS ==========

@bot.callback_query_handler(func=lambda call: call.data == "my_accounts")
def cb_accounts(call):
    accounts = db["accounts"].get(str(call.from_user.id), [])
    account_list = ""
    for i, acc in enumerate(accounts, 1):
        account_list += f"\n{i}. {acc['phone']} - {acc.get('name', 'Unknown')}"
    bot.edit_message_text(
        f"👥 Total: {len(accounts)}{account_list}",
        chat_id=call.from_user.id,
        message_id=call.message.message_id,
        reply_markup=get_main_menu()
    )
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data == "help")
def cb_help(call):
    bot.edit_message_text("📚 Help: Add Number, Manual Stream, Auto Stream Setup, My Accounts", chat_id=call.from_user.id, message_id=call.message.message_id, reply_markup=get_main_menu())
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda call: call.data == "cancel")
def cb_cancel(call):
    db["states"][str(call.from_user.id)] = "idle"
    client_data = active_clients.pop(str(call.from_user.id), None)
    if client_data:
        try:
            asyncio.run_coroutine_threadsafe(client_data["client"].disconnect(), telethon_loop)
        except:
            pass
    save_db()
    bot.edit_message_text("❌ Cancelled.", chat_id=call.from_user.id, message_id=call.message.message_id, reply_markup=get_main_menu())
    bot.answer_callback_query(call.id)

def run_bot():
    logger.info("Combo Bot starting...")
    try:
        bot_info = bot.get_me()
        logger.info(f"Logged in as @{bot_info.username}")
        bot.infinity_polling(timeout=10, long_polling_timeout=5, skip_pending=True)
    except Exception as e:
        logger.critical(f"Critical error: {e}")

if __name__ == "__main__":
    bot_thread = threading.Thread(target=run_bot, daemon=True)
    bot_thread.start()
    
    monitor_thread = threading.Thread(target=background_auto_stream_monitor, daemon=True)
    monitor_thread.start()
    
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
