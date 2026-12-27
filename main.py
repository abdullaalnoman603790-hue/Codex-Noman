
import os
import sqlite3
import logging
import uuid
from pathlib import Path

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

# ========== CONFIG ==========

TOKEN = os.environ["9123760439:AAFjSnDf4kgnBd1mbu8RPivTVt5fOZ578fY"]
ADMIN_ID = int(os.environ["7679000943"])
CHANNEL = os.getenv("CHANNEL", "@nomanapk")

DATA_DIR = Path(os.getenv("DATA_DIR", "/data"))
FILES_DIR = DATA_DIR / "files"
DB_PATH = DATA_DIR / "files.db"

DATA_DIR.mkdir(parents=True, exist_ok=True)
FILES_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO
)

log = logging.getLogger(__name__)


# ========== DATABASE ==========

def init_db():
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS files (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                path TEXT NOT NULL,
                size INTEGER DEFAULT 0
            )
        """)


def save_file(file_id, name, path, size):
    with sqlite3.connect(DB_PATH) as db:
        db.execute(
            "INSERT INTO files VALUES (?, ?, ?, ?)",
            (file_id, name, str(path), size)
        )


def get_file(file_id):
    with sqlite3.connect(DB_PATH) as db:
        return db.execute(
            "SELECT name, path, size FROM files WHERE id=?",
            (file_id,)
        ).fetchone()


def get_stats():
    with sqlite3.connect(DB_PATH) as db:
        return db.execute(
            "SELECT COUNT(*), COALESCE(SUM(size), 0) FROM files"
        ).fetchone()


# ========== CHANNEL CHECK ==========

async def is_joined(user_id, context):
    try:
        member = await context.bot.get_chat_member(
            chat_id=CHANNEL,
            user_id=user_id
        )

        return (
            member.status in ("creator", "administrator", "member")
            or (
                member.status == "restricted"
                and member.is_member
            )
        )

    except Exception as e:
        log.error("Channel check failed: %s", e)
        return False


async def join_message(update, context, file_id):
    bot_username = (await context.bot.get_me()).username

    await update.effective_message.reply_text(
        "❌ ফাইল পাওয়ার আগে আমাদের Channel-এ Join করুন।\n\n"
        "Channel: https://t.me/nomanapk\n\n"
        "Join করার পর নিচের লিংকে আবার ক্লিক করুন:\n"
        f"https://t.me/{bot_username}?start={file_id}"
    )


# ========== START ==========

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    args = context.args

    if not args:
        await update.message.reply_text(
            "👋 Welcome to Noman File Bot!\n\n"
            "ফাইল পেতে আপনার Share Link ব্যবহার করুন।"
        )
        return

    file_id = args[0]

    # Validate ID format
    try:
        uuid.UUID(file_id)
    except ValueError:
        await update.message.reply_text("❌ Invalid file link.")
        return

    file_data = get_file(file_id)

    if not file_data:
        await update.message.reply_text("❌ File not found.")
        return

    name, path, size = file_data

    if not await is_joined(user.id, context):
        await join_message(update, context, file_id)
        return

    file_path = Path(path)

    if not file_path.is_file():
        await update.message.reply_text(
            "❌ File is currently unavailable."
        )
        return

    await update.message.reply_text("📤 আপনার ফাইল পাঠানো হচ্ছে...")

    with file_path.open("rb") as f:
        await context.bot.send_document(
            chat_id=user.id,
            document=f,
            filename=name,
            caption="✅ File delivered by Noman File Bot"
        )


# ========== ADMIN UPLOAD ==========

async def upload(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    if user.id != ADMIN_ID:
        await update.message.reply_text("❌ Admin only.")
        return

    document = update.message.document

    if not document:
        await update.message.reply_text(
            "একটি Document হিসেবে ফাইল পাঠান।"
        )
        return

    # Telegram Bot API cloud download limit
    if document.file_size and document.file_size > 20 * 1024 * 1024:
        await update.message.reply_text(
            "❌ ফাইলটি ২০ MB-এর বেশি। ছোট ফাইল পাঠান।"
        )
        return

    file_id = str(uuid.uuid4())
    original_name = Path(document.file_name or "file.bin").name

    # Avoid overwriting existing files
    safe_name = f"{file_id}_{original_name}"
    destination = FILES_DIR / safe_name

    try:
        tg_file = await context.bot.get_file(document.file_id)
        await tg_file.download_to_drive(custom_path=destination)

        save_file(
            file_id,
            original_name,
            destination,
            destination.stat().st_size
        )

        bot_username = (await context.bot.get_me()).username
        share_link = (
            f"https://t.me/{bot_username}?start={file_id}"
        )

        await update.message.reply_text(
            "✅ File Uploaded Successfully!\n\n"
            f"📁 Name: {original_name}\n"
            f"📦 Size: {destination.stat().st_size} bytes\n\n"
            f"🔗 Share Link:\n{share_link}\n\n"
            "এই লিংক Channel-এ Share করতে পারো।"
        )

    except Exception as e:
        destination.unlink(missing_ok=True)
        log.exception("Upload failed")
        await update.message.reply_text(
            f"❌ Upload failed: {e}"
        )


# ========== ADMIN COMMANDS ==========

async def stats(update, context):
    if update.effective_user.id != ADMIN_ID:
        return

    count, total_size = get_stats()

    await update.message.reply_text(
        "📊 Noman Hosting Statistics\n\n"
        f"Total Files: {count}\n"
        f"Storage Used: {total_size / (1024*1024):.2f} MB"
    )


async def myid(update, context):
    await update.message.reply_text(
        f"Your Telegram ID: {update.effective_user.id}"
    )


async def help_command(update, context):
    if update.effective_user.id == ADMIN_ID:
        await update.message.reply_text(
            "Admin Commands:\n\n"
            "/start - Start Bot\n"
            "/stats - File Statistics\n"
            "/id - Get Telegram ID\n\n"
            "Upload: Send a file as Document."
        )
    else:
        await update.message.reply_text(
            "ফাইল পেতে Share Link ব্যবহার করুন।"
        )


# ========== MAIN ==========

def main():
    init_db()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("id", myid))
    app.add_handler(CommandHandler("help", help_command))

    app.add_handler(
        MessageHandler(filters.Document.ALL, upload)
    )

    log.info("Noman File Bot started!")

    app.run_polling(
        allowed_updates=Update.ALL_TYPES
    )


if __name__ == "__main__":
    main()
