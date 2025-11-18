# bot.py (REVISI FINAL)
import telebot
from telebot import types
import requests
import base64
import re
from PIL import Image
import io
import os
import time

# ================== CONFIG ==================
TOKEN = "8554032746:AAEp_t1d6oJt-Wg7S9RrG8UP4-hrMSZ3zpc"
GROUP_ID = -5064017123
GAS_URL = "https://script.google.com/macros/s/AKfycbywYak_nIqVPEEw0rNfMZLY1ZbxQf4Kq2rRttOti38L-KCw3Tv1zrLXAQoM7SYxOlAv/exec"

# compression settings
MAX_SIZE_PX = 1280
JPEG_QUALITY = 80

bot = telebot.TeleBot(TOKEN)

# session storage (in-memory). For production, replace with persistent storage if needed.
user_state = {}
user_data = {}

# inline options
jenis_pekerjaan_list = ["TIKET REGULER", "LAPSUNG", "SQM", "EKSTERNAL", "BENJAR", "DISMANTLE", "GAMAS", "VALINS", "PT2", "LAIN-LAIN"]
material_list = ["DROPCORE", "ONT", "STB", "ADAPTER", "PATHCORE", "SOC", "TRAY CABLE", "SLEEVE PROTECTOR", "LAINNYA", "TIDAK ADA"]

# ================== HELPERS ==================
def compress_image_bytes(raw_bytes, max_size=MAX_SIZE_PX, quality=JPEG_QUALITY):
    """
    Resize & compress image bytes, return compressed bytes (JPEG).
    """
    img = Image.open(io.BytesIO(raw_bytes))
    img = img.convert("RGB")  # ensure JPEG-compatible
    img.thumbnail((max_size, max_size))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=quality)
    out.seek(0)
    return out.getvalue()

def post_to_gas(payload):
    """
    POST JSON payload to GAS_URL. Returns tuple(success_boolean, response_text).
    """
    try:
        r = requests.post(GAS_URL, json=payload, timeout=30)
        return (r.status_code == 200, r.text)
    except Exception as ex:
        return (False, str(ex))

def make_media_from_bytes(bbytes, caption=None):
    """
    Return an InputMediaPhoto built from raw bytes wrapped in BytesIO.
    """
    bio = io.BytesIO(bbytes)
    bio.name = "image.jpg"
    bio.seek(0)
    if caption:
        return types.InputMediaPhoto(media=bio, caption=caption)
    else:
        return types.InputMediaPhoto(media=bio)

def bytes_to_filelike(b):
    bio = io.BytesIO(b)
    bio.name = "image.jpg"
    bio.seek(0)
    return bio

# ================== MENU (GUI) ==================
def send_main_menu(chat_id):
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("📝 Buat Laporan Baru", callback_data="menu_buat"))
    kb.add(types.InlineKeyboardButton("📊 Cek Status Laporan", callback_data="menu_status"))
    kb.add(types.InlineKeyboardButton("❓ Bantuan", callback_data="menu_help"),
           types.InlineKeyboardButton("ℹ️ Tentang Bot", callback_data="menu_about"))
    bot.send_message(chat_id, "📋 *MENU UTAMA*\nSilakan pilih aksi:", reply_markup=kb, parse_mode="Markdown")

@bot.message_handler(commands=['start'])
def start_handler(msg):
    chat_id = msg.chat.id
    user_state.pop(chat_id, None)
    user_data.pop(chat_id, None)
    send_main_menu(chat_id)

# ================== CALLBACK HANDLER (menu + inline options) ==================
@bot.callback_query_handler(func=lambda call: True)
def callback_handler(call):
    # very important: answer callback to avoid "stuck" UI on client
    try:
        bot.answer_callback_query(call.id)
    except:
        pass

    chat_id = call.message.chat.id
    data = call.data

    # MAIN MENU
    if data == "menu_buat":
        user_state[chat_id] = "nama"
        # initialize all expected keys to avoid KeyError later
        user_data[chat_id] = {
            "nama": "",
            "jenis": "",
            "tiket": "",
            "layanan": "",
            "nama_pelanggan": "",
            "penyebab": "",
            "perbaikan": "",
            "material": "",
            "evidence_sebelum_b64": "",
            "evidence_sesudah_b64": "",
            "evidence_sebelum_bytes": None,
            "evidence_sesudah_bytes": None,
            "timestamp": ""
        }
        bot.send_message(chat_id, "📝 *Buat Laporan Baru*\nMasukkan *Nama Petugas*:", parse_mode="Markdown")
        return

    if data == "menu_status":
        bot.send_message(chat_id, "📊 Fitur cek status sedang dikembangkan. (Nanti akan terhubung ke Sheet).")
        send_main_menu(chat_id)
        return

    if data == "menu_help":
        bot.send_message(chat_id, "❓ *Bantuan*\nGunakan tombol *Buat Laporan Baru* untuk memulai.\nKirim /start untuk kembali ke menu.", parse_mode="Markdown")
        return

    if data == "menu_about":
        bot.send_message(chat_id, "ℹ️ Bot Laporan Teknis — fitur: inline menu, validasi, upload foto, kirim ke Sheet & grup.", parse_mode="Markdown")
        return

    # JENIS PEKERJAAN (inline options)
    if data.startswith("jenis_"):
        jenis = data.replace("jenis_", "")
        # ensure user_data exists
        user_data.setdefault(chat_id, {})
        user_data[chat_id]["jenis"] = jenis
        user_state[chat_id] = "tiket"
        bot.send_message(chat_id, "Masukkan *No Tiket* (alfanumerik, boleh '-'): ", parse_mode="Markdown")
        return

    # MATERIAL (inline options)
    if data.startswith("material_"):
        material = data.replace("material_", "")
        user_data.setdefault(chat_id, {})
        user_data[chat_id]["material"] = material
        # next: request evidence sebelum
        user_state[chat_id] = "foto_sebelum"
        bot.send_message(chat_id, "📸 Silakan kirim *Evidence Sebelum* (foto).", parse_mode="Markdown")
        return

# ================== MESSAGE HANDLER (flow + validation) ==================
@bot.message_handler(content_types=['text', 'photo'])
def main_flow(msg):
    chat_id = msg.chat.id
    if chat_id not in user_state:
        return  # ignore messages outside flow

    state = user_state[chat_id]

    # 1) Nama (mandatory, non-empty)
    if state == "nama":
        text = (msg.text or "").strip()
        if not text or len(text) < 2:
            return bot.send_message(chat_id, "❌ Nama tidak boleh kosong. Masukkan nama yang benar.")
        user_data.setdefault(chat_id, {})["nama"] = text

        # ask jenis pekerjaan via inline keyboard
        kb = types.InlineKeyboardMarkup()
        for j in jenis_pekerjaan_list:
            kb.add(types.InlineKeyboardButton(j, callback_data=f"jenis_{j}"))
        user_state[chat_id] = "waiting_jenis"  # waiting for callback
        return bot.send_message(chat_id, "Pilih *Jenis Pekerjaan*:", reply_markup=kb, parse_mode="Markdown")

    # waiting_jenis is handled by callback; protect other flows
    if state == "waiting_jenis":
        return bot.send_message(chat_id, "⚠️ Silakan pilih *Jenis Pekerjaan* melalui tombol yang tersedia.", parse_mode="Markdown")

    # 2) No Tiket (alfanumeric + '-')
    if state == "tiket":
        text = (msg.text or "").strip()
        if not re.match(r"^[A-Za-z0-9-]+$", text):
            return bot.send_message(chat_id, "❌ Format No Tiket salah. Contoh: TK-12345 atau A123.")
        user_data.setdefault(chat_id, {})["tiket"] = text
        user_state[chat_id] = "layanan"
        return bot.send_message(chat_id, "Masukkan *Nomor Layanan* (angka saja):", parse_mode="Markdown")

    # 3) Nomor Layanan (digits only)
    if state == "layanan":
        text = (msg.text or "").strip()
        if not text.isdigit():
            return bot.send_message(chat_id, "❌ Nomor layanan harus angka. Silakan masukkan kembali.")
        user_data.setdefault(chat_id, {})["layanan"] = text
        # next ask: nama pelanggan
        user_state[chat_id] = "pelanggan"
        return bot.send_message(chat_id, "Masukkan *Nama Pelanggan*:", parse_mode="Markdown")

    # 4) Nama Pelanggan
    if state == "pelanggan":
        text = (msg.text or "").strip()
        if not text:
            return bot.send_message(chat_id, "❌ Nama pelanggan tidak boleh kosong.")
        user_data.setdefault(chat_id, {})["nama_pelanggan"] = text
        user_state[chat_id] = "penyebab"
        return bot.send_message(chat_id, "Masukkan *Penyebab Gangguan*:", parse_mode="Markdown")

    # 5) Penyebab Gangguan
    if state == "penyebab":
        text = (msg.text or "").strip()
        if not text:
            return bot.send_message(chat_id, "❌ Penyebab tidak boleh kosong.")
        user_data.setdefault(chat_id, {})["penyebab"] = text
        user_state[chat_id] = "perbaikan"
        return bot.send_message(chat_id, "Masukkan *Perbaikan (RFO)*:", parse_mode="Markdown")

    # 6) Perbaikan (RFO)
    if state == "perbaikan":
        text = (msg.text or "").strip()
        if not text:
            return bot.send_message(chat_id, "❌ Perbaikan (RFO) tidak boleh kosong.")
        user_data.setdefault(chat_id, {})["perbaikan"] = text
        # next: choose material via inline keyboard
        kb = types.InlineKeyboardMarkup()
        for m in material_list:
            kb.add(types.InlineKeyboardButton(m, callback_data=f"material_{m}"))
        user_state[chat_id] = "waiting_material"
        return bot.send_message(chat_id, "Pilih *Material*:", reply_markup=kb, parse_mode="Markdown")

    if state == "waiting_material":
        return bot.send_message(chat_id, "⚠️ Silakan pilih *Material* melalui tombol yang tersedia.", parse_mode="Markdown")

    # After material, callback handler sets state to foto_sebelum

    # 7) Evidence Sebelum (photo mandatory)
    if state == "foto_sebelum":
        if msg.content_type != "photo":
            return bot.send_message(chat_id, "❌ Mohon kirim *foto* Evidence Sebelum.")
        # download best quality
        file_id = msg.photo[-1].file_id
        file_info = bot.get_file(file_id)
        raw = bot.download_file(file_info.file_path)
        compressed = compress_image_bytes(raw)
        user_data.setdefault(chat_id, {})["evidence_sebelum_b64"] = base64.b64encode(compressed).decode()
        user_data[chat_id]["evidence_sebelum_bytes"] = compressed
        user_state[chat_id] = "foto_sesudah"
        return bot.send_message(chat_id, "📸 Sekarang kirim *Evidence Sesudah* (foto).", parse_mode="Markdown")

    # 8) Evidence Sesudah (photo mandatory) -> finalize
    if state == "foto_sesudah":
        if msg.content_type != "photo":
            return bot.send_message(chat_id, "❌ Mohon kirim *foto* Evidence Sesudah.")
        file_id = msg.photo[-1].file_id
        file_info = bot.get_file(file_id)
        raw = bot.download_file(file_info.file_path)
        compressed = compress_image_bytes(raw)
        user_data.setdefault(chat_id, {})["evidence_sesudah_b64"] = base64.b64encode(compressed).decode()
        user_data[chat_id]["evidence_sesudah_bytes"] = compressed

        # add timestamp
        user_data[chat_id]["timestamp"] = int(time.time())

        # Prepare payload for GAS (text + base64 images)
        payload = {
            "nama_petugas": user_data[chat_id].get("nama", ""),
            "jenis_pekerjaan": user_data[chat_id].get("jenis", ""),
            "no_tiket": user_data[chat_id].get("tiket", ""),
            "nomer_layanan": user_data[chat_id].get("layanan", ""),
            "nama_pelanggan": user_data[chat_id].get("nama_pelanggan", ""),
            "penyebab": user_data[chat_id].get("penyebab", ""),
            "perbaikan": user_data[chat_id].get("perbaikan", ""),
            "material": user_data[chat_id].get("material", ""),
            "evidence_sebelum": user_data[chat_id].get("evidence_sebelum_b64", ""),
            "evidence_sesudah": user_data[chat_id].get("evidence_sesudah_b64", ""),
            "timestamp": user_data[chat_id].get("timestamp", "")
        }

        success, resp = post_to_gas(payload)
        if not success:
            bot.send_message(chat_id, "❌ Gagal menyimpan ke Google Sheet / Drive: " + str(resp))
            # do not drop session so user can retry or contact admin
            return

        # send summary to group
        summary = f"""📢 *LAPORAN BARU*

👷 Petugas: {payload['nama_petugas']}
🛠 Pekerjaan: {payload['jenis_pekerjaan']}
🎫 Tiket: {payload['no_tiket']}
☎ Layanan: {payload['nomer_layanan']}
👥 Pelanggan: {payload['nama_pelanggan']}
⚠ Penyebab: {payload['penyebab']}
🔧 Perbaikan: {payload['perbaikan']}
📦 Material: {payload['material']}
"""
        bot.send_message(GROUP_ID, summary, parse_mode="Markdown")

        # send media group: construct InputMediaPhoto with BytesIO
        media = [
            make_media_from_bytes(user_data[chat_id]["evidence_sebelum_bytes"], caption="🟡 Evidence Sebelum"),
            make_media_from_bytes(user_data[chat_id]["evidence_sesudah_bytes"], caption="🟢 Evidence Sesudah")
        ]
        try:
            bot.send_media_group(GROUP_ID, media)
        except Exception as ex:
            # fallback: send individual photos (wrap bytes as BytesIO)
            bot.send_message(GROUP_ID, "⚠️ Grup tidak support media group atau gagal, mengirim foto satu-per-satu.")
            bot.send_photo(GROUP_ID, bytes_to_filelike(user_data[chat_id]["evidence_sebelum_bytes"]), caption="🟡 Evidence Sebelum")
            bot.send_photo(GROUP_ID, bytes_to_filelike(user_data[chat_id]["evidence_sesudah_bytes"]), caption="🟢 Evidence Sesudah")

        bot.send_message(chat_id, "✅ *Laporan berhasil dikirim & disimpan!*", parse_mode="Markdown")

        # clear session
        user_state.pop(chat_id, None)
        user_data.pop(chat_id, None)
        return

# ================== RUN BOT ==================
if __name__ == "__main__":
    print("Bot is running...")
    bot.infinity_polling(timeout=60, long_polling_timeout=60)
