import requests
import sqlite3
import logging
from datetime import datetime, timedelta
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from telegram.request import HTTPXRequest

# ========== إعدادات ==========
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BOT_TOKEN = "8636472190:AAEXr1HtxMR2rWq0z7YHlH9Ia5g1cyQBsa8"
CLIENT_ID = "6E6CwTkp8H1CyQxraPmcEJPQ7xka"
CLIENT_SECRET = "MVpXHW_ImuMsxKIwrJpoVVMHjRsa"
BASE_URL = "https://apim.djezzy.dz"

REQUEST = HTTPXRequest(connect_timeout=30, read_timeout=30)

# ========== قاعدة البيانات ==========
conn = sqlite3.connect('users.db', check_same_thread=False)
c = conn.cursor()
c.execute('''CREATE TABLE IF NOT EXISTS users 
             (user_id INTEGER PRIMARY KEY, 
              phone TEXT, 
              access_token TEXT, 
              token_expiry TEXT, 
              csrf_token TEXT,
              last_activation TEXT)''')
conn.commit()

# ========== دوال API ==========
def request_otp(phone):
    if phone.startswith('07') or phone.startswith('05'):
        prefix = phone[1:2]
        idn = '213' + prefix + phone[2:]
    else:
        return False, None
    url = f"{BASE_URL}/oauth2/registration"
    params = {"msisdn": idn, "scope": "smsotp", "client_id": CLIENT_ID}
    body = {"consent-agreement": [{"marketing-notifications": False}], "is-consent": True}
    headers = {"User-Agent": "Djezzy/2.7.5", "Content-Type": "application/json", "Accept": "*/*"}
    try:
        r = requests.post(url, params=params, json=body, headers=headers, timeout=30)
        if r.status_code == 200:
            csrf = r.cookies.get('TS01920435') or r.headers.get('X-CSRF-Token')
            return True, csrf
        return False, None
    except Exception as e:
        logger.error(f"OTP error: {e}")
        return False, None

def verify_otp(phone, otp, csrf_token=None):
    if phone.startswith('07') or phone.startswith('05'):
        prefix = phone[1:2]
        idn = '213' + prefix + phone[2:]
    else:
        return None
    url = f"{BASE_URL}/oauth2/token"
    data = {"otp": otp, "mobileNumber": idn, "scope": "openid", "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET, "grant_type": "mobile"}
    headers = {"User-Agent": "Djezzy/2.7.5", "Content-Type": "application/x-www-form-urlencoded", "Accept": "*/*"}
    if csrf_token:
        headers["x-csrf-token"] = csrf_token
    try:
        r = requests.post(url, data=data, headers=headers, timeout=30)
        if r.status_code == 200:
            return r.json().get('access_token')
        return None
    except Exception as e:
        logger.error(f"Verify OTP error: {e}")
        return None

def activate_2gb_package(access_token, phone):
    url = f"{BASE_URL}/djezzy-api/api/v1/offers/2gb-2weeks/activate"
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json", "User-Agent": "Djezzy/2.7.5"}
    data = {"msisdn": phone}
    try:
        r = requests.post(url, json=data, headers=headers, timeout=30)
        return r.status_code == 200, r.text
    except Exception as e:
        return False, str(e)

# ========== دوال البوت ==========
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🎯 **بوت تفعيل باقة 2 جيغا - جيزي**\n\n"
        "✅ يدعم أرقام **05xxxxxxxx** و **07xxxxxxxx**\n"
        "❌ يُسمح فقط بإدخال الأرقام (بدون حروف أو رموز)\n\n"
        "📌 **الخطوات:**\n"
        "1️⃣ أرسل رقمك (مثال: 0777123456)\n"
        "2️⃣ ستصل رسالة OTP، أرسل الرمز\n"
        "3️⃣ سيتم تفعيل الباقة تلقائياً\n\n"
        "📌 **الأوامر:**\n"
        "/activate - تفعيل الباقة يدوياً\n"
        "/resend - إعادة إرسال رمز OTP\n"
        "/cancel - إلغاء العملية الحالية\n"
        "/status - عرض الوقت المتبقي (تقديري)",
        parse_mode='Markdown'
    )
    context.user_data.clear()

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("❌ تم إلغاء العملية. استخدم /start للبدء من جديد.")

async def resend(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    c.execute("SELECT phone FROM users WHERE user_id=?", (user_id,))
    row = c.fetchone()
    if not row or not row[0]:
        await update.message.reply_text("❌ لا يوجد رقم مسجل. استخدم /start")
        return
    phone = row[0]
    msg = await update.message.reply_text("📤 جاري إعادة إرسال الرمز...")
    success, csrf = request_otp(phone)
    if success:
        c.execute("UPDATE users SET csrf_token=? WHERE user_id=?", (csrf, user_id))
        conn.commit()
        await msg.edit_text(f"✅ تم إعادة إرسال الرمز إلى `{phone}`\n📲 أدخل الرمز:", parse_mode='Markdown')
        context.user_data['step'] = 'waiting_otp'
    else:
        await msg.edit_text("❌ فشل إعادة إرسال الرمز. حاول لاحقاً.")

async def phone_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    raw = update.message.text.strip()
    if not raw.isdigit():
        await update.message.reply_text("❌ **خطأ: يُسمح فقط بإدخال الأرقام.**\nيرجى إرسال رقم هاتفك بصيغة `0777123456` أو `0555123456`", parse_mode='Markdown')
        return
    phone = raw
    if phone.startswith('2137') or phone.startswith('2135'):
        phone = '0' + phone[3:]
    if len(phone) == 9 and phone.startswith(('5', '7')):
        phone = '0' + phone
    if len(phone) == 10 and phone.startswith(('5', '7')):
        phone = '0' + phone[1:]
    if len(phone) != 10 or not (phone.startswith('05') or phone.startswith('07')):
        await update.message.reply_text("❌ **رقم غير صحيح.**\nيُسمح فقط بأرقام جيزي التي تبدأ بـ `05` أو `07`.\nمثال: `0777123456` أو `0555123456`", parse_mode='Markdown')
        return
    user_id = update.effective_user.id
    msg = await update.message.reply_text("📤 جاري إرسال رمز التحقق...")
    success, csrf = request_otp(phone)
    if success:
        c.execute("INSERT OR REPLACE INTO users (user_id, phone, csrf_token) VALUES (?, ?, ?)", (user_id, phone, csrf))
        conn.commit()
        await msg.edit_text(f"✅ تم إرسال الرمز إلى `{phone}`\n📲 أدخل الرمز المكون من 6 أرقام:", parse_mode='Markdown')
        context.user_data['step'] = 'waiting_otp'
    else:
        await msg.edit_text("❌ فشل إرسال الرمز. تأكد من الرقم وحاول لاحقاً.")

async def otp_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    otp = update.message.text.strip()
    if not otp.isdigit() or len(otp) not in (4,5,6):
        await update.message.reply_text("❌ الرمز يجب أن يكون 4-6 أرقام فقط")
        return
    user_id = update.effective_user.id
    c.execute("SELECT phone, csrf_token FROM users WHERE user_id=?", (user_id,))
    row = c.fetchone()
    if not row:
        await update.message.reply_text("❌ لم يتم العثور على رقمك. استخدم /start")
        context.user_data.clear()
        return
    phone, csrf = row
    msg = await update.message.reply_text("🔄 جاري التحقق من الرمز...")
    token = verify_otp(phone, otp, csrf)
    if not token:
        await msg.edit_text("❌ رمز خاطئ أو منتهي الصلاحية. استخدم /resend لإعادة المحاولة")
        context.user_data.clear()
        return
    expiry = (datetime.now() + timedelta(hours=4)).isoformat()
    c.execute("UPDATE users SET access_token=?, token_expiry=?, last_activation=? WHERE user_id=?", (token, expiry, datetime.now().isoformat(), user_id))
    conn.commit()
    await msg.edit_text("✅ تم التحقق بنجاح!\n🔄 جاري تفعيل الباقة...")
    success, resp = activate_2gb_package(token, phone)
    if success:
        await msg.edit_text("✅ **تم تفعيل باقة 2 جيغا / 2 أسبوع بنجاح!**\nاستخدم /status لمعرفة المتبقي", parse_mode='Markdown')
    else:
        await msg.edit_text(f"⚠️ تم التحقق لكن فشل التفعيل.\nقد تحتاج لتفعيلها يدوياً.\nرد الخادم: `{resp[:200]}`", parse_mode='Markdown')
    context.user_data.clear()

async def activate_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    c.execute("SELECT phone, access_token FROM users WHERE user_id=?", (user_id,))
    row = c.fetchone()
    if not row or not row[0]:
        await update.message.reply_text("❌ أنت غير مسجل. استخدم /start")
        return
    phone, token = row
    if not token:
        await update.message.reply_text("❌ لا يوجد توكن صالح. استخدم /start")
        return
    msg = await update.message.reply_text("🔄 جاري تفعيل الباقة...")
    success, resp = activate_2gb_package(token, phone)
    if success:
        await msg.edit_text("✅ تم تفعيل الباقة بنجاح!")
    else:
        await msg.edit_text(f"❌ فشل التفعيل: `{resp[:200]}`", parse_mode='Markdown')

async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    c.execute("SELECT phone, last_activation FROM users WHERE user_id=?", (user_id,))
    row = c.fetchone()
    if not row or not row[0]:
        await update.message.reply_text("❌ أنت غير مسجل. استخدم /start")
        return
    phone, last_activation = row
    if last_activation:
        try:
            last = datetime.fromisoformat(last_activation)
            days = (datetime.now() - last).days
            remaining = max(0, 14 - days)
            await update.message.reply_text(f"📊 **حالة الباقة (تقديري)**\n\n📱 الرقم: `{phone}`\n📅 آخر تفعيل: {last.strftime('%Y-%m-%d')}\n⏰ الأيام المتبقية: {remaining} من 14\n📌 المتبقي: {remaining/7:.1f} أسبوع\n\n⚠️ هذا تقدير. لجلب بيانات دقيقة، نحتاج رابط API للاستعلام.", parse_mode='Markdown')
        except:
            await update.message.reply_text("📊 لا توجد معلومات كافية.")
    else:
        await update.message.reply_text("📊 لم يتم تفعيل الباقة بعد. استخدم /activate")

async def any_text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get('step') == 'waiting_otp':
        await otp_handler(update, context)
    else:
        await phone_handler(update, context)

def main():
    app = Application.builder().token(BOT_TOKEN).request(REQUEST).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("activate", activate_command))
    app.add_handler(CommandHandler("status", status_command))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CommandHandler("resend", resend))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, any_text_handler))
    print("="*50)
    print("✅ بوت جيزي شغال...")
    print("📌 يدعم أرقام 05 و 07 فقط")
    print("📌 يمنع إدخال الحروف أو الرموز")
    print("="*50)
    app.run_polling()

if __name__ == "__main__":
    main()