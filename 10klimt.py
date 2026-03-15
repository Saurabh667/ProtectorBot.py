import telebot
from telebot import types
import requests
import json
import time
import threading
import os
import random
import uuid
import socket
import shutil
from urllib.parse import urlencode, quote, unquote
from concurrent.futures import ThreadPoolExecutor, as_completed

# ================= CONFIGURATION =================
BOT_TOKEN = '8785107213:AAEIjT5OaHa3NGvqUOZPGioCL6-Hj3YNeBA'
MAX_WORKERS = 12

AD_ID = '968777a5-36e1-42a8-9aad-3dc36c3f77b2'
URL_MICROCART = "https://www.sheinindia.in/api/cart/microcart"
URL_CREATE = "https://www.sheinindia.in/api/cart/create"

# ================= GLOBAL STATE =================
bot = telebot.TeleBot(BOT_TOKEN)
user_states = {}
live_monitors = {} 
file_lock = threading.Lock()
print_lock = threading.Lock()

BASE_DIR = "user_data"
if not os.path.exists(BASE_DIR):
    os.makedirs(BASE_DIR)

FILE_NAMES = {
    "SVI": "500.txt", "SVC": "1k.txt", "SVD": "2k.txt", "SVH": "4k.txt",
    "REDEM": "redem.txt", "USED": "used.txt", "INV": "invalid.txt",
    "COOKIES_1": "cookies.json", "COOKIES_2": "cookies1.json",
    "SETTINGS": "settings.json"
}

DEFAULT_PROT_CONFIG = {"active": False, "interval": 30, "mode": "REDEM"}

# by meee

CHANNELS = [
    {"id": -1003864881307, "link": "https://t.me/+xs-ZbSI664xjNGU1"},
    {"id": -1003529660366, "link": "https://t.me/+LjK0YcaNjQ1hMmZl"},
    # {"id": -1003696139523, "link": "https://t.me/+afwejn5k5adlMzE1"},
    {"id": -1003696139523, "link": "https://t.me/+afwejn5k5adlMzE1"},
    {"id": -1003769555002, "link": "https://t.me/+_3yIBuDIn4A2MTM1"},
]

# ---------------- CHECK MEMBERSHIP ----------------
def check_membership(user_id):
    for channel in CHANNELS:
        try:
            member = bot.get_chat_member(channel['id'], user_id)
            if member.status not in ["member", "administrator", "creator"]:
                return False
        except:
            return False
    return True



# ================= UTILS & PARSERS =================
def parse_cookies_txt(content):
    cookies = {}
    lines = content.split('\n')
    for line in lines:
        line = line.strip()
        if not line or line.startswith('#'): continue
        if '\t' in line:
            parts = line.split('\t')
            if len(parts) >= 7: cookies[parts[5]] = parts[6]
        elif '=' in line:
            parts = line.split('=', 1)
            cookies[parts[0].strip()] = parts[1].strip()
    return cookies

def get_user_dir(user_id):
    path = os.path.join(BASE_DIR, str(user_id))
    if not os.path.exists(path): os.makedirs(path)
    return path

def get_file_path(user_id, key):
    if key not in FILE_NAMES: return None
    return os.path.join(get_user_dir(user_id), FILE_NAMES[key])

def load_user_settings(user_id):
    path = get_file_path(user_id, "SETTINGS")
    if os.path.exists(path):
        try:
            with open(path, "r") as f:
                data = json.load(f)
                config = DEFAULT_PROT_CONFIG.copy()
                config.update(data)
                return config
        except: pass
    return DEFAULT_PROT_CONFIG.copy()

def save_user_settings(user_id, config):
    path = get_file_path(user_id, "SETTINGS")
    try:
        with open(path, "w") as f: json.dump(config, f)
    except: pass

def print_console(trigger_user, code, status, msg=""):
    timestamp = time.strftime('%H:%M:%S')
    RESET, GREEN, RED, YELLOW, CYAN, BLUE = "\033[0m", "\033[92m", "\033[91m", "\033[93m", "\033[96m", "\033[94m"
    user_tag = f"USER:{str(trigger_user)[-4:]}"
    with print_lock:
        if status == "VALID": print(f"{GREEN}[{timestamp}] [{user_tag}] ✅ {code} | VALID | {msg}{RESET}")
        elif status == "REDEEMED": print(f"{BLUE}[{timestamp}] [{user_tag}] 🔄 {code} | REDEEMED{RESET}")
        elif status == "USED": print(f"{YELLOW}[{timestamp}] [{user_tag}] ⚠️ {code} | USED{RESET}")
        elif status == "INVALID": print(f"{RED}[{timestamp}] [{user_tag}] ❌ {code} | INVALID | {msg}{RESET}")
        else: print(f"{CYAN}[{timestamp}] [{user_tag}] ℹ️ {code} | {status} | {msg}{RESET}")

def check_internet():
    while True:
        try:
            socket.create_connection(("8.8.8.8", 53), timeout=3)
            return True
        except OSError: time.sleep(5)

def send_temp_file(chat_id, filename, lines):
    if not lines: return
    temp_name = f"{chat_id}_{filename}"
    try:
        with open(temp_name, "w") as f: f.write("\n".join(lines))
        with open(temp_name, "rb") as f: bot.send_document(chat_id, f, caption=f"📄 {filename} ({len(lines)})")
        os.remove(temp_name)
    except: pass

# ================= FILE OPERATIONS =================
def is_duplicate(user_id, code):
    user_path = get_user_dir(user_id)
    for fname in os.listdir(user_path):
        if not fname.endswith(".txt"): continue
        full_path = os.path.join(user_path, fname)
        try:
            with open(full_path, 'r') as f:
                if code in f.read(): return True
        except: continue
    return False

def save_cookies(user_id, data, file_key):
    filename = get_file_path(user_id, file_key)
    with file_lock:
        with open(filename, 'w') as f: json.dump(data, f, indent=4)

def load_cookies(user_id, file_key):
    filename = get_file_path(user_id, file_key)
    if not os.path.exists(filename): return None
    try:
        with file_lock:
            with open(filename, 'r') as f: 
                data = json.load(f)
                return "; ".join(f"{k}={v}" for k, v in data.items())
    except: return None

def get_account_info(user_id, file_key):
    filename = get_file_path(user_id, file_key)
    if not os.path.exists(filename): return "Not Logged In"
    try:
        with open(filename, 'r') as f:
            data = json.load(f)
            uid = data.get("U", data.get("email", "Unknown Account"))
            return f"✅ Active ({uid})"
    except: return "❌ Corrupt Data"

def logout_slot(user_id, file_key):
    filename = get_file_path(user_id, file_key)
    if os.path.exists(filename): os.remove(filename)

def smart_append(user_id, file_key, codes_list):
    if not codes_list: return
    filename = get_file_path(user_id, file_key)
    with file_lock:
        existing = set()
        if os.path.exists(filename):
            with open(filename, "r") as f: existing = set([l.strip() for l in f if l.strip()])
        new_codes = [c for c in codes_list if c not in existing]
        if new_codes:
            with open(filename, "a") as f: f.write("\n".join(new_codes) + "\n")

# ================= CART & CHECK LOGIC =================
def robust_request(session, method, url, **kwargs):
    for _ in range(3):
        try:
            if method == "POST": return session.post(url, **kwargs)
            else: return session.get(url, **kwargs)
        except: time.sleep(0.5)
    return None

def ensure_cart(session, headers, user_id, cookie_key):
    try:
        r = robust_request(session, "GET", URL_MICROCART, headers=headers)
        if r.json().get("code"): return r.json().get("code")
    except: pass
    try:
        with file_lock:
             fname = get_file_path(user_id, cookie_key)
             with open(fname, "r") as f: email = json.load(f).get('U', 'Unknown')
        pl = {"user": quote(email).replace("%40", "%40"), "accessToken": ""}
        r = robust_request(session, "POST", URL_CREATE, headers=headers, json=pl)
        if r.json().get("code"): return r.json().get("code")
    except: pass
    return None

def check_code(session, code, headers, cart_id):
    try:
        url = "https://www.sheinindia.in/api/cart/apply-voucher"
        pl = {"voucherId": code, "cartId": cart_id, "device": {"client_type": "web"}}
        r = robust_request(session, "POST", url, json=pl, headers=headers, timeout=5)
        if r is None: return "RETRY", "Network"
        data = r.json()
        if data.get("statusCode") == "success" or "errorMessage" not in data: return "VALID", "Applied"
        errs = data.get("errorMessage", {}).get("errors", [])
        if not errs:
            msg = str(data).lower()
            if "not applicable" in msg: return "USED", "Not Applicable"
            return "INVALID", "Unknown"
        msg = errs[0].get("message", "").lower()
        if "redeemed" in msg or "limit" in msg or "busy" in msg: return "REDEEMED", "Redeemed/Limit"
        elif "not applicable" in msg: return "USED", "Not Applicable"
        else: return "INVALID", msg
    except Exception as e: return "RETRY", str(e)

def reset_voucher(session, code, headers):
    try: robust_request(session, "POST", "https://www.sheinindia.in/api/cart/reset-voucher", json={"voucherId": code, "device": {"client_type": "web"}}, headers=headers)
    except: pass

# ================= WORKER & MONITOR =================
def run_scan_worker(codes, user_id, mode, cookie_key):
    check_internet()
    if mode == "PROTECTION":
        cfg = load_user_settings(user_id)
        if not cfg["active"]: return [], [], [], []
    c_str = load_cookies(user_id, cookie_key)
    if not c_str: return [], [], [], []
    session = requests.Session()
    headers = {
        "accept": "application/json", "content-type": "application/json",
        "origin": "https://www.sheinindia.in", "referer": "https://www.sheinindia.in/cart",
        "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36",
        "x-tenant-id": "SHEIN", "cookie": c_str
    }
    cart_id = ensure_cart(session, headers, user_id, cookie_key)
    if not cart_id: return [], [], [], []
    valid_res, redem_res, used_res, inv_res = [], [], [], []
    def process(code):
        if mode == "PROTECTION":
            cfg = load_user_settings(user_id)
            if not cfg["active"]: return None
        status, msg = check_code(session, code, headers, cart_id)
        if mode == "MANUAL":
            with print_lock:
                if user_id in live_monitors and live_monitors[user_id].get("active"):
                     stats = live_monitors[user_id]["stats"]
                     stats["checked"] = stats.get("checked", 0) + 1
                     k = status.lower()
                     if k in stats: stats[k] += 1
        print_console(user_id, code, status, f"{msg}")
        if status == "VALID":
            reset_voucher(session, code, headers)
            return ("VALID", code)
        elif status in ["REDEEMED", "USED", "INVALID"]: return (status, code)
        return None
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        future_to_code = {executor.submit(process, code): code for code in codes}
        for future in as_completed(future_to_code):
            res = future.result()
            if res:
                s, c = res
                if s == "VALID": valid_res.append(c)
                elif s == "REDEEMED": redem_res.append(c)
                elif s == "USED": used_res.append(c)
                elif s == "INVALID": inv_res.append(c)
    return valid_res, redem_res, used_res, inv_res

def monitor_thread():
    while True:
        try:
            for uid in list(live_monitors.keys()):
                mon = live_monitors[uid]
                if mon["active"] and mon["msg_id"]:
                    s = mon.get("stats", {})
                    txt = (f"📟 **Live Check Monitor**\n━━━━━━━━━━━━━━━━\n"
                           f"📉 **Progress:** {s.get('checked', 0)}/{s.get('total', 0)}\n"
                           f"✅ **Valid:** {s.get('valid', 0)}\n"
                           f"🔄 **Redeemed:** {s.get('redeemed', 0)}\n"
                           f"⚠️ **Used:** {s.get('used', 0)}\n"
                           f"❌ **Invalid:** {s.get('invalid', 0)}")
                    try: bot.edit_message_text(txt, mon["chat_id"], mon["msg_id"], parse_mode="Markdown")
                    except: pass
        except: pass
        time.sleep(2)
threading.Thread(target=monitor_thread, daemon=True).start()

# ================= PROTECTION LOOP =================
def multi_user_protection_loop():
    while True:
        try:
            check_internet()
            users_found = [d for d in os.listdir(BASE_DIR) if os.path.isdir(os.path.join(BASE_DIR, d))]
            for uid in users_found:
                try:
                    config = load_user_settings(uid)
                    if not config["active"]: continue
                    targets = [get_file_path(uid, "REDEM")] if config["mode"] == "REDEM" else \
                              [get_file_path(uid, k) for k in ["REDEM", "SVI", "SVC", "SVD", "SVH"]]
                    targets = [t for t in targets if t and os.path.exists(t)]
                    codes_to_check = []
                    for t in targets:
                        with open(t, 'r') as f: codes_to_check.extend([l.strip() for l in f if l.strip()])
                    codes_to_check = list(set(codes_to_check))
                    if codes_to_check:
                        val, red, used, inv = run_scan_worker(codes_to_check, uid, "PROTECTION", "COOKIES_1")
                        if not val and not red and not used and not inv:
                             val, red, used, inv = run_scan_worker(codes_to_check, uid, "PROTECTION", "COOKIES_2")
                        for code in val:
                            smart_append(uid, "SVI", [code]) 
                            try: bot.send_message(uid, f"🎉 **PROTECTION HIT!**\nCode `{code}` is now Valid!", parse_mode="Markdown")
                            except: pass
                        smart_append(uid, "USED", used); smart_append(uid, "INV", inv)
                        redem_path = get_file_path(uid, "REDEM")
                        if redem_path:
                             with open(redem_path, "w") as f: f.write("\n".join(red) + "\n" if red else "")
                except: pass
            time.sleep(5) 
        except: time.sleep(10)

# ================= TELEGRAM HANDLERS =================
def main_menu():
    m = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=False)
    m.add("🚀 Run Check", "➕ Add Codes")
    m.add("🛡️ Protector", "👤 Accounts")
    m.add("🔐 Login", "📊 Bot Status")
    m.add("❌ Remove Codes") # New Button Added
    return m

@bot.message_handler(commands=['start'])
def start(m):
    user_id = m.from_user.id
    args = m.text.split()
    referrer_id = None
    if len(args) > 1:
        try:
            referrer_id = int(args[1])
            if referrer_id == user_id:
                referrer_id = None
        except:
            referrer_id = None

    # if check_membership(user_id):
    #     main_menu(m.chat.id)
    if check_membership(user_id):
        get_user_dir(m.chat.id)
        bot.send_message(
            m.chat.id,
            "🤖 **Shein Master V12 (Isolated)**\nYour data is private.",
            reply_markup=main_menu(),
            parse_mode="Markdown"
        )
        main_menu(m.chat.id)
    else:
        send_force_join(m.chat.id)
    # get_user_dir(m.chat.id)
    # bot.send_message(m.chat.id, "🤖 **Shein Master V12 (Isolated)**\nYour data is private.", 
    #                  reply_markup=main_menu(), parse_mode="Markdown")

def send_force_join(chat_id):
    markup = types.InlineKeyboardMarkup()

    for channel in CHANNELS:
        markup.add(types.InlineKeyboardButton("Join Channel", url=channel["link"]))

    markup.add(types.InlineKeyboardButton("✅ I Joined", callback_data="check_join"))
    
    bot.send_message(chat_id, "🚨 Please join all channels first:", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data == "check_join")
def callback_check(call):
    user_id = call.from_user.id

    if check_membership(user_id):
        bot.answer_callback_query(call.id, "Verified ✅")
        bot.delete_message(call.message.chat.id, call.message.message_id)
        main_menu(call.message.chat.id)
    else:
        bot.answer_callback_query(call.id, "❌ Join all channels first!")


@bot.message_handler(func=lambda m: m.text == "🚀 Run Check")
def check_menu(m):
    mk = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
    mk.add("🌍 Check ALL", "🔄 Check Redeemed")
    mk.add("💵 Check 500", "💵 Check 1k")
    mk.add("💵 Check 2k", "💵 Check 4k")
    mk.add("🔙 Back")
    user_states[m.chat.id] = {'step': 'chk_select'}
    bot.send_message(m.chat.id, "Select what to check:", reply_markup=mk)

@bot.message_handler(func=lambda m: m.text == "➕ Add Codes")
def add_codes(m):
    user_states[m.chat.id] = {'step': 'add_input'}
    bot.send_message(m.chat.id, "📝 **Paste Codes or Upload .txt File:**\n(Max 10,000 codes)")

@bot.message_handler(func=lambda m: m.text == "❌ Remove Codes") # Handler for Remove Feature
def remove_codes_init(m):
    user_states[m.chat.id] = {'step': 'rem_input'}
    bot.send_message(m.chat.id, "🗑️ **Paste Codes or Upload .txt to REMOVE from Database:**")

@bot.message_handler(func=lambda m: m.text == "🛡️ Protector")
def prot_menu(m):
    config = load_user_settings(m.chat.id)
    mk = types.ReplyKeyboardMarkup(resize_keyboard=True)
    state = "🟢 ON" if config["active"] else "🔴 OFF"
    mk.add(f"Toggle: {state}")
    mk.add("⏱️ Set Time (30s)", "⏱️ Set Time (60s)", "⏱️ Set Time (5m)")
    mk.add("🎯 Mode: " + config["mode"], "🔙 Back")
    bot.send_message(m.chat.id, f"🛡️ **Protector Settings**\nInterval: {config['interval']}s", reply_markup=mk)

@bot.message_handler(func=lambda m: m.text == "👤 Accounts")
def acc_menu(m):
    cid = m.chat.id
    info1, info2 = get_account_info(cid, "COOKIES_1"), get_account_info(cid, "COOKIES_2")
    mk = types.ReplyKeyboardMarkup(resize_keyboard=True)
    mk.add("Logout Slot 1", "Logout Slot 2", "🔙 Back")
    bot.send_message(cid, f"👤 **My Accounts**\n1️⃣ Slot 1: {info1}\n2️⃣ Slot 2: {info2}", reply_markup=mk, parse_mode="Markdown")

@bot.message_handler(func=lambda m: m.text == "📊 Bot Status")
def stats(m):
    cid = m.chat.id
    counts, user_dir = {}, get_user_dir(cid)
    for k, v in FILE_NAMES.items():
        if v.endswith(".txt"):
            fp = os.path.join(user_dir, v)
            if os.path.exists(fp):
                with open(fp, 'r') as f: counts[k] = len(f.readlines())
            else: counts[k] = 0
    msg = "**Your Database Stats:**\n" + "\n".join([f"{k}: {v}" for k, v in counts.items()])
    bot.send_message(cid, msg, parse_mode="Markdown")

@bot.message_handler(func=lambda m: m.text == "🔐 Login")
def login_init(m):
    mk = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
    mk.add("Slot 1", "Slot 2", "🔙 Back")
    user_states[m.chat.id] = {'step': 'slot_sel_file'}
    bot.send_message(m.chat.id, "📂 Select Slot for Cookie Login:", reply_markup=mk)

# ================= CORE LOGIC HANDLER =================
@bot.message_handler(content_types=['text', 'document'])
def logic(m):
    cid = m.chat.id
    st = user_states.get(cid, {})
    step = st.get('step')
    text = m.text if m.text else ""
    if text == "🔙 Back":
        user_states[cid] = {}
        bot.send_message(cid, "Main Menu", reply_markup=main_menu())
        return

    # Handle Remove Codes Logic
    if step == 'rem_input':
        content = ""
        if m.content_type == 'document':
            raw = bot.download_file(bot.get_file(m.document.file_id).file_path)
            content = raw.decode('utf-8')
        else: content = text
        
        rem_codes = set([l.strip() for l in content.split('\n') if l.strip()])
        if not rem_codes:
            bot.send_message(cid, "❌ No codes found to remove."); return
            
        user_dir = get_user_dir(cid)
        removed_count = 0
        with file_lock:
            for key, fname in FILE_NAMES.items():
                if not fname.endswith(".txt"): continue
                path = os.path.join(user_dir, fname)
                if os.path.exists(path):
                    with open(path, "r") as f: lines = [l.strip() for l in f if l.strip()]
                    new_lines = [l for l in lines if l not in rem_codes]
                    removed_count += (len(lines) - len(new_lines))
                    with open(path, "w") as f: f.write("\n".join(new_lines) + ("\n" if new_lines else ""))
        
        bot.send_message(cid, f"✅ Done! Removed **{removed_count}** instances from database.", reply_markup=main_menu(), parse_mode="Markdown")
        user_states[cid] = {}
        return

    if text.startswith("Toggle:"):
        config = load_user_settings(cid); config["active"] = not config["active"]
        save_user_settings(cid, config); prot_menu(m)
        return
    elif "Set Time" in text:
        config = load_user_settings(cid)
        if "30s" in text: config["interval"] = 30
        elif "60s" in text: config["interval"] = 60
        elif "5m" in text: config["interval"] = 300
        save_user_settings(cid, config)
        bot.send_message(cid, f"✅ Interval set to {config['interval']}s")
        return
    elif "Mode:" in text:
        config = load_user_settings(cid); config["mode"] = "ALL" if config["mode"] == "REDEM" else "REDEM"
        save_user_settings(cid, config); prot_menu(m)
        return
    if text == "Logout Slot 1":
        logout_slot(cid, "COOKIES_1"); bot.send_message(cid, "✅ Slot 1 Out.")
        return
    elif text == "Logout Slot 2":
        logout_slot(cid, "COOKIES_2"); bot.send_message(cid, "✅ Slot 2 Out.")
        return
    if step == 'slot_sel_file':
        if "Slot" in text:
            user_states[cid] = {'step': 'wait_cookie', 'key': "COOKIES_1" if "Slot 1" in text else "COOKIES_2"}
            bot.send_message(cid, "📤 **Upload cookies.txt** or paste the cookie text:", reply_markup=types.ReplyKeyboardRemove(), parse_mode="Markdown")
        return
    elif step == 'wait_cookie':
        data = ""
        if m.content_type == 'document':
            raw = bot.download_file(bot.get_file(m.document.file_id).file_path)
            data = raw.decode('utf-8')
        else: data = text
        parsed = parse_cookies_txt(data)
        if parsed:
            if 'U' not in parsed: parsed['U'] = "Uploaded_Session"
            save_cookies(cid, parsed, st['key'])
            bot.send_message(cid, "✅ Session Saved!", reply_markup=main_menu())
        else: bot.send_message(cid, "❌ Invalid Format.")
        user_states[cid] = {}
        return
    if step == 'chk_select':
        target = []
        if text == "🌍 Check ALL": target = ["REDEM", "SVI", "SVC", "SVD", "SVH"]
        elif text == "🔄 Check Redeemed": target = ["REDEM"]
        elif "500" in text: target = ["SVI"]
        elif "1k" in text: target = ["SVC"]
        elif "2k" in text: target = ["SVD"]
        elif "4k" in text: target = ["SVH"]
        codes = []
        for k in target:
            fp = get_file_path(cid, k)
            if fp and os.path.exists(fp): 
                with open(fp, 'r') as f: codes.extend([l.strip() for l in f if l.strip()])
        codes = list(set(codes))
        if not codes: bot.send_message(cid, "❌ No codes."); return
        msg = bot.send_message(cid, "🚀 **Starting...**")
        live_monitors[cid] = {"active": True, "msg_id": msg.message_id, "chat_id": cid, 
                              "stats": {"total": len(codes), "checked": 0, "valid": 0, "redeemed": 0, "used": 0, "invalid": 0}}
        def run():
            val, red, used, inv = run_scan_worker(codes, cid, "MANUAL", "COOKIES_1")
            for c in val: smart_append(cid, "SVI", [c])
            smart_append(cid, "USED", used); smart_append(cid, "INV", inv)
            if text in ["🔄 Check Redeemed", "🌍 Check ALL"]:
                with open(get_file_path(cid, "REDEM"), "w") as f: f.write("\n".join(red) + "\n" if red else "")
            else: smart_append(cid, "REDEM", red)
            live_monitors[cid]["active"] = False
            bot.send_message(cid, "✅ Done.", reply_markup=main_menu())
        threading.Thread(target=run).start()
        user_states[cid] = {}
    elif step == 'add_input':
        content = ""
        if m.content_type == 'document' and m.document.file_name.endswith('.txt'):
            raw = bot.download_file(bot.get_file(m.document.file_id).file_path)
            content = raw.decode('utf-8')
        else: content = text
        raw_codes = [l.strip() for l in content.split('\n') if l.strip()]
        if len(raw_codes) > 10000:
            bot.send_message(cid, f"⚠️ Too many codes! Limit is 10,000. You sent {len(raw_codes)}.")
            return
        user_states[cid] = {'step': 'add_confirm', 'codes': raw_codes}
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("🔍 Check Only", callback_data="chk_only"),
                   types.InlineKeyboardButton("💾 Check & Save", callback_data="chk_save"))
        bot.send_message(cid, f"❓ Found {len(raw_codes)} codes. Choose action:", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data in ["chk_only", "chk_save"])
def add_callback(call):
    cid = call.message.chat.id
    st = user_states.get(cid, {})
    codes = st.get('codes', [])
    if not codes: return
    bot.edit_message_text(f"🚀 Processing {len(codes)}...", cid, call.message.message_id)
    live_monitors[cid] = {"active": True, "msg_id": call.message.message_id, "chat_id": cid, 
                          "stats": {"total": len(codes), "checked": 0, "valid": 0, "redeemed": 0, "used": 0, "invalid": 0}}
    def run():
        val, red, used, inv = run_scan_worker(codes, cid, "MANUAL", "COOKIES_1")
        live_monitors[cid]["active"] = False
        if call.data == "chk_save":
            for c in val: smart_append(cid, "SVI", [c])
            smart_append(cid, "REDEM", red); smart_append(cid, "USED", used); smart_append(cid, "INV", inv)
            bot.send_message(cid, "💾 **Saved!**", reply_markup=main_menu())
        else:
            send_temp_file(cid, "valid.txt", val); send_temp_file(cid, "redem.txt", red)
            bot.send_message(cid, "🔍 **Results Sent.**", reply_markup=main_menu())
    threading.Thread(target=run).start()
    user_states[cid] = {}

if __name__ == "__main__":
    threading.Thread(target=multi_user_protection_loop, daemon=True).start()
    print("✅ Bot Online (Cookie Mode)")
    while True:
        try: bot.polling(none_stop=True)
        except: time.sleep(5)