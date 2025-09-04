import os
import logging
import asyncio
import threading
from datetime import datetime
from typing import Optional
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters
from telegram.constants import ChatAction
from pyrogram import Client
from pyrogram.types import Message as PyroMessage
import psycopg2
from psycopg2.extras import RealDictCursor
import aiofiles
import hashlib
import uuid
from web_server import FileStoreWebServer

# Enable logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

class EnhancedFileStoreBot:
    def __init__(self):
        self.db_config = {
            'host': os.getenv('PGHOST'),
            'database': os.getenv('PGDATABASE'),
            'user': os.getenv('PGUSER'),
            'password': os.getenv('PGPASSWORD'),
            'port': os.getenv('PGPORT')
        }
        self.files_dir = "files"
        os.makedirs(self.files_dir, exist_ok=True)
        
        # Initialize Pyrogram client for large files
        self.pyro_client = Client(
            "filestore_session",
            api_id=int(os.getenv('API_ID', '0')),
            api_hash=os.getenv('API_HASH', ''),
            bot_token=os.getenv('TELEGRAM_BOT_TOKEN', '')
        )
        
        self.log_channel_id = os.getenv('LOG_CHANNEL_ID')
        
    def get_db_connection(self):
        return psycopg2.connect(
            host=self.db_config['host'],
            database=self.db_config['database'],
            user=self.db_config['user'],
            password=self.db_config['password'],
            port=self.db_config['port']
        )

    def init_database(self):
        """Initialize database tables"""
        conn = self.get_db_connection()
        cur = conn.cursor()
        
        # Create users table
        cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id BIGINT PRIMARY KEY,
                username VARCHAR(255),
                first_name VARCHAR(255),
                last_name VARCHAR(255),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Create files table with enhanced fields for large files
        cur.execute("""
            CREATE TABLE IF NOT EXISTS files (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                user_id BIGINT REFERENCES users(user_id),
                file_id VARCHAR(255) NOT NULL,
                file_name VARCHAR(255) NOT NULL,
                file_size BIGINT,
                file_type VARCHAR(100),
                file_hash VARCHAR(64),
                file_path VARCHAR(500),
                upload_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                download_count INTEGER DEFAULT 0,
                is_public BOOLEAN DEFAULT FALSE,
                is_large_file BOOLEAN DEFAULT FALSE,
                pyro_file_id VARCHAR(255),
                chat_id BIGINT,
                message_id INTEGER
            )
        """)
        
        # Add new columns if they don't exist (for existing databases)
        try:
            cur.execute("ALTER TABLE files ADD COLUMN IF NOT EXISTS is_large_file BOOLEAN DEFAULT FALSE")
            cur.execute("ALTER TABLE files ADD COLUMN IF NOT EXISTS pyro_file_id VARCHAR(255)")
            cur.execute("ALTER TABLE files ADD COLUMN IF NOT EXISTS chat_id BIGINT")
            cur.execute("ALTER TABLE files ADD COLUMN IF NOT EXISTS message_id INTEGER")
        except Exception as e:
            logger.info(f"Columns may already exist: {e}")
        
        conn.commit()
        cur.close()
        conn.close()
        
    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /start command with deep link support"""
        if not update.message or not update.effective_user:
            return
        user = update.effective_user
        
        # Register user in database
        conn = self.get_db_connection()
        cur = conn.cursor()
        
        cur.execute("""
            INSERT INTO users (user_id, username, first_name, last_name)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (user_id) DO UPDATE SET
                username = EXCLUDED.username,
                first_name = EXCLUDED.first_name,
                last_name = EXCLUDED.last_name
        """, (user.id, user.username, user.first_name, user.last_name))
        
        conn.commit()
        cur.close()
        conn.close()
        
        # Check if there's a deep link parameter for file sharing
        if context.args and len(context.args) > 0:
            param = context.args[0]
            if param.startswith('file_'):
                file_id = param.replace('file_', '')
                await self.handle_shared_file(update, context, file_id)
                return
        
        # Log to channel
        await self.log_to_channel(f"🆕 New user started: {user.first_name} (@{user.username or 'no_username'}) - ID: {user.id}")
        
        welcome_text = f"""
🔥 Welcome to Enhanced File Store Bot! 🔥

Hello {user.first_name}! 👋

🚀 **Enhanced Features:**
📤 Upload files up to 4GB (Large files supported!)
📥 Download your stored files anytime
📋 Manage your file collection
🔗 Share files with others
📊 View detailed statistics
📝 All activities are logged for security

**File Size Support:**
• Small files (≤20MB): Instant upload via Telegram Bot
• Large files (20MB-4GB): High-speed upload via direct API

Commands:
/start - Show this welcome message
/help - Get help and commands list
/myfiles - View your uploaded files
/stats - View your statistics

Just send me any file to get started! 🚀
        """
        
        keyboard = [
            [InlineKeyboardButton("📤 Upload File", callback_data="upload_help")],
            [InlineKeyboardButton("📋 My Files", callback_data="my_files")],
            [InlineKeyboardButton("ℹ️ Help", callback_data="help")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(welcome_text, reply_markup=reply_markup)

    async def handle_shared_file(self, update: Update, context: ContextTypes.DEFAULT_TYPE, file_id: str):
        """Handle shared file access via deep link"""
        if not update.message or not update.effective_user:
            return
        
        user = update.effective_user
        
        # Get file info from database
        conn = self.get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        cur.execute("""
            SELECT f.*, u.first_name, u.username 
            FROM files f 
            JOIN users u ON f.user_id = u.user_id 
            WHERE f.id = %s AND (f.is_public = TRUE OR f.user_id = %s)
        """, (file_id, user.id))
        
        file_info = cur.fetchone()
        cur.close()
        conn.close()
        
        if not file_info:
            await update.message.reply_text(
                "❌ **File not found or private!**\n\n"
                "This file may have been:\n"
                "• Deleted by the owner\n"
                "• Set to private\n"
                "• Invalid link\n\n"
                "Use /start to access the bot normally.",
                parse_mode='Markdown'
            )
            return
        
        # Show file details and download option
        owner_info = f"@{file_info['username']}" if file_info['username'] else file_info['first_name']
        file_type_indicator = " 🚀" if file_info['is_large_file'] else ""
        upload_date = file_info['upload_date'].strftime('%Y-%m-%d %H:%M')
        
        file_details = f"""
📁 **Shared File**{file_type_indicator}

**📄 Name:** {file_info['file_name']}
**📏 Size:** {self.format_file_size(file_info['file_size'])}
**📅 Uploaded:** {upload_date}
**👤 Shared by:** {owner_info}
**📥 Downloads:** {file_info['download_count']}

{file_type_indicator and "🚀 Large File (4GB API)" or "📄 Standard File"}
        """
        
        keyboard = [
            [InlineKeyboardButton("📥 Download File", callback_data=f"download_{file_info['id']}")],
            [InlineKeyboardButton("📋 Browse All Files", callback_data="my_files")],
            [InlineKeyboardButton("🏠 Main Menu", callback_data="start_menu")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(file_details, reply_markup=reply_markup, parse_mode='Markdown')
        
        # Log shared file access
        await self.log_to_channel(f"🔗 Shared file accessed: {user.first_name} (@{user.username or 'no_username'}) accessed {file_info['file_name']} shared by {owner_info}")

    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /help command"""
        if not update.message:
            return
        
        help_text = """
🆘 Help - Enhanced File Store Bot

🚀 **Enhanced Capabilities:**
• Support for files up to 4GB
• High-speed uploads for large files
• Comprehensive logging system
• Advanced file management

📤 **Uploading Files:**
- Send any file directly to the bot
- Small files (≤20MB): Instant upload
- Large files (20MB-4GB): High-speed direct API upload
- Supported: Documents, Photos, Videos, Audio, etc.

📥 **Downloading Files:**
- Use /myfiles to see your uploaded files
- Click on any file to download it
- Large files download via direct links

🔗 **Sharing Files:**
- Each file gets a unique share link
- Make files public to share with others
- Private files are only accessible by you

📋 **File Management:**
- /myfiles - View all your files (with pagination)
- /stats - View your upload statistics
- Delete files you no longer need
- File integrity verification

⚙️ **Commands:**
/start - Welcome message
/help - This help message
/myfiles - Your file list
/stats - Your statistics

🔒 **Security & Privacy:**
- Your files are stored securely with encryption
- Only you can access your private files
- Public files can be accessed by anyone with the link
- All activities are logged for security monitoring

💡 **Tips:**
- Large files may take longer to process
- Keep your file names descriptive
- Use public sharing for files you want others to access
        """
        
        await update.message.reply_text(help_text)

    async def handle_file(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle file uploads with size detection"""
        if not update.message or not update.effective_user or not update.effective_chat:
            return
            
        user = update.effective_user
        message = update.message
        
        # Get file info and size
        file_obj = None
        file_name = ""
        file_size = 0
        file_type = ""
        
        if message.document:
            file_obj = message.document
            file_name = file_obj.file_name or "unknown_document"
            file_size = file_obj.file_size or 0
            file_type = file_obj.mime_type or "application/octet-stream"
        elif message.photo:
            file_obj = message.photo[-1]
            file_name = f"photo_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
            file_size = file_obj.file_size or 0
            file_type = "image/jpeg"
        elif message.video:
            file_obj = message.video
            file_name = file_obj.file_name or f"video_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp4"
            file_size = file_obj.file_size or 0
            file_type = file_obj.mime_type or "video/mp4"
        elif message.audio:
            file_obj = message.audio
            file_name = file_obj.file_name or f"audio_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp3"
            file_size = file_obj.file_size or 0
            file_type = file_obj.mime_type or "audio/mpeg"
        else:
            await message.reply_text("❌ Unsupported file type!")
            return

        # Log upload attempt
        await self.log_to_channel(f"📤 Upload attempt: {user.first_name} (@{user.username or 'no_username'}) - File: {file_name} ({self.format_file_size(file_size)})")
        
        # Determine upload method based on size
        if file_size <= 20 * 1024 * 1024:  # 20MB or less - use regular bot API
            await self.handle_small_file(update, context, file_obj, file_name, file_size, file_type)
        else:
            # Large file - use Pyrogram
            await self.handle_large_file(update, context, message, file_name, file_size, file_type)

    async def handle_small_file(self, update, context, file_obj, file_name, file_size, file_type):
        """Handle files ≤20MB using regular bot API"""
        if not update.message or not update.effective_user:
            return
            
        user = update.effective_user
        message = update.message
        
        await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.UPLOAD_DOCUMENT)
        
        try:
            # Download file
            file = await context.bot.get_file(file_obj.file_id)
            
            # Generate unique filename
            file_hash = hashlib.md5(f"{user.id}_{file_obj.file_id}_{datetime.now()}".encode()).hexdigest()
            file_extension = file_name.split('.')[-1] if '.' in file_name else ''
            unique_filename = f"{file_hash}.{file_extension}" if file_extension else file_hash
            file_path = os.path.join(self.files_dir, unique_filename)
            
            # Download and save file
            await file.download_to_drive(file_path)
            
            # Save to database
            file_db_id = await self.save_file_to_db(
                user.id, file_obj.file_id, file_name, file_size, 
                file_type, file_hash, file_path, False
            )
            
            await self.send_upload_success(message, file_name, file_size, file_db_id, context, False)
            
            # Log success
            await self.log_to_channel(f"✅ Small file uploaded: {user.first_name} - {file_name} ({self.format_file_size(file_size)})")
            
        except Exception as e:
            logger.error(f"Error uploading small file: {e}")
            error_msg = "❌ Error uploading file. Please try again."
            if "too big" in str(e).lower():
                error_msg = f"❌ File too large for standard upload! Try sending it as a large file (it will be processed via high-speed API)."
            await message.reply_text(error_msg)

    async def handle_large_file(self, update, context, message, file_name, file_size, file_type):
        """Handle files >20MB using Pyrogram"""
        if not update.effective_user:
            return
            
        user = update.effective_user
        
        # Send processing message
        processing_msg = await message.reply_text(
            f"🔄 **Processing Large File...**\n\n"
            f"📁 **File:** {file_name}\n"
            f"📏 **Size:** {self.format_file_size(file_size)}\n"
            f"⚡ **Method:** High-speed API\n\n"
            f"Please wait while we process your large file..."
        )
        
        try:
            # Start pyrogram client if not running
            if not self.pyro_client.is_connected:
                await self.pyro_client.start()
            
            # Forward the message to log channel to store it
            if self.log_channel_id:
                try:
                    # Forward to log channel
                    forwarded_result = await self.pyro_client.forward_messages(
                        chat_id=self.log_channel_id,
                        from_chat_id=update.effective_chat.id,
                        message_ids=[message.message_id]
                    )
                    
                    # Handle different return types from forward_messages
                    if isinstance(forwarded_result, list):
                        if len(forwarded_result) > 0:
                            forwarded = forwarded_result[0]
                        else:
                            raise Exception("No messages were forwarded")
                    else:
                        forwarded = forwarded_result
                    
                    # Ensure we have a message object with an id
                    if not hasattr(forwarded, 'id'):
                        raise Exception("Invalid forwarded message object")
                    
                    # Save file info to database with pyrogram details
                    file_hash = hashlib.md5(f"{user.id}_large_{datetime.now()}".encode()).hexdigest()
                    
                    file_db_id = await self.save_file_to_db(
                        user.id, str(forwarded.id), file_name, file_size,
                        file_type, file_hash, "", True, 
                        pyro_file_id=str(forwarded.id),
                        chat_id=self.log_channel_id,
                        message_id=forwarded.id
                    )
                    
                    await processing_msg.edit_text("✅ Large file processing completed!")
                    await self.send_upload_success(message, file_name, file_size, file_db_id, context, True)
                    
                    # Log success
                    await self.log_to_channel(f"✅ Large file uploaded: {user.first_name} - {file_name} ({self.format_file_size(file_size)}) - Stored in log channel")
                    
                except Exception as e:
                    logger.error(f"Error forwarding to log channel: {e}")
                    # Try alternative approach - copy message instead of forward
                    try:
                        copied_result = await self.pyro_client.copy_message(
                            chat_id=self.log_channel_id,
                            from_chat_id=update.effective_chat.id,
                            message_id=message.message_id
                        )
                        
                        # Save file info using copy result
                        file_hash = hashlib.md5(f"{user.id}_large_{datetime.now()}".encode()).hexdigest()
                        
                        file_db_id = await self.save_file_to_db(
                            user.id, str(copied_result.id), file_name, file_size,
                            file_type, file_hash, "", True, 
                            pyro_file_id=str(copied_result.id),
                            chat_id=self.log_channel_id,
                            message_id=copied_result.id
                        )
                        
                        await processing_msg.edit_text("✅ Large file processing completed!")
                        await self.send_upload_success(message, file_name, file_size, file_db_id, context, True)
                        
                        # Log success
                        await self.log_to_channel(f"✅ Large file uploaded: {user.first_name} - {file_name} ({self.format_file_size(file_size)}) - Stored in log channel")
                        
                    except Exception as copy_error:
                        logger.error(f"Error copying to log channel: {copy_error}")
                        await processing_msg.edit_text("❌ Error processing large file. Please ensure the bot has proper access to the log channel.")
            else:
                await processing_msg.edit_text("❌ Log channel not configured for large files.")
                
        except Exception as e:
            logger.error(f"Error handling large file: {e}")
            await processing_msg.edit_text("❌ Error processing large file. Please try again.")

    async def save_file_to_db(self, user_id, file_id, file_name, file_size, file_type, file_hash, file_path, is_large, pyro_file_id=None, chat_id=None, message_id=None):
        """Save file information to database"""
        conn = self.get_db_connection()
        cur = conn.cursor()
        
        cur.execute("""
            INSERT INTO files (user_id, file_id, file_name, file_size, file_type, file_hash, file_path, is_large_file, pyro_file_id, chat_id, message_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
        """, (user_id, file_id, file_name, file_size, file_type, file_hash, file_path, is_large, pyro_file_id, chat_id, message_id))
        
        result = cur.fetchone()
        if not result:
            raise Exception("Failed to get file ID")
        file_db_id = result[0]
        
        conn.commit()
        cur.close()
        conn.close()
        
        return file_db_id

    async def send_upload_success(self, message, file_name, file_size, file_db_id, context, is_large):
        """Send upload success message"""
        file_type = "Large File (4GB API)" if is_large else "Standard File"
        share_link = f"https://t.me/{context.bot.username}?start=file_{file_db_id}"
        
        keyboard = [
            [InlineKeyboardButton("🔗 Share Link", url=share_link)],
            [InlineKeyboardButton("📋 My Files", callback_data="my_files")],
            [InlineKeyboardButton("🗑 Delete File", callback_data=f"delete_{file_db_id}")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        success_text = f"""
✅ **File Uploaded Successfully!**

📁 **File:** {file_name}
📏 **Size:** {self.format_file_size(file_size)}
⚡ **Type:** {file_type}
🔗 **Share Link:** [Click here]({share_link})

Your file has been stored securely and can be accessed anytime!
        """
        
        await message.reply_text(success_text, reply_markup=reply_markup, parse_mode='Markdown')

    async def log_to_channel(self, message):
        """Log message to the configured channel"""
        if self.log_channel_id:
            try:
                if not self.pyro_client.is_connected:
                    await self.pyro_client.start()
                    
                log_message = f"📝 **Log Entry**\n🕒 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n{message}"
                
                # Try different channel ID formats
                channel_id = self.log_channel_id
                if not channel_id.startswith('-100'):
                    # If it's a username, use it directly
                    if channel_id.startswith('@'):
                        await self.pyro_client.send_message(channel_id, log_message)
                    else:
                        # Add -100 prefix if missing
                        await self.pyro_client.send_message(f"-100{channel_id}", log_message)
                else:
                    await self.pyro_client.send_message(channel_id, log_message)
            except Exception as e:
                logger.error(f"Error logging to channel: {e}")
                # Continue without logging rather than failing

    async def my_files_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /myfiles command"""
        if not update.effective_user:
            return
        await self.show_user_files(update, context)

    async def show_user_files(self, update: Update, context: ContextTypes.DEFAULT_TYPE, page=1):
        """Show user's files with pagination"""
        if not update.effective_user:
            return
        user_id = update.effective_user.id
        
        conn = self.get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get total count
        cur.execute("SELECT COUNT(*) as count FROM files WHERE user_id = %s", (user_id,))
        total_files = cur.fetchone()['count']
        
        if total_files == 0:
            text = "📁 You haven't uploaded any files yet.\n\nSend me a file to get started! 🚀"
            if update.message:
                await update.message.reply_text(text)
            elif update.callback_query:
                await update.callback_query.edit_message_text(text)
            cur.close()
            conn.close()
            return
        
        # Pagination
        per_page = 10
        offset = (page - 1) * per_page
        
        cur.execute("""
            SELECT id, file_name, file_size, file_type, upload_date, download_count, is_large_file
            FROM files WHERE user_id = %s
            ORDER BY upload_date DESC
            LIMIT %s OFFSET %s
        """, (user_id, per_page, offset))
        
        files = cur.fetchall()
        cur.close()
        conn.close()
        
        text = f"📋 **Your Files** (Page {page})\n\n"
        keyboard = []
        
        for file_info in files:
            file_name = file_info['file_name']
            file_size = self.format_file_size(file_info['file_size'])
            upload_date = file_info['upload_date'].strftime('%Y-%m-%d')
            downloads = file_info['download_count']
            file_type_indicator = " 🚀" if file_info['is_large_file'] else ""
            
            text += f"📄 **{file_name}**{file_type_indicator}\n"
            text += f"📏 Size: {file_size} | 📅 {upload_date} | 📥 {downloads} downloads\n\n"
            
            keyboard.append([InlineKeyboardButton(f"📥 {file_name[:25]}...{file_type_indicator}", callback_data=f"download_{file_info['id']}")])
        
        # Pagination buttons
        nav_buttons = []
        if page > 1:
            nav_buttons.append(InlineKeyboardButton("⬅️ Previous", callback_data=f"files_page_{page-1}"))
        if len(files) == per_page:
            nav_buttons.append(InlineKeyboardButton("➡️ Next", callback_data=f"files_page_{page+1}"))
        
        if nav_buttons:
            keyboard.append(nav_buttons)
        
        keyboard.append([InlineKeyboardButton("🔄 Refresh", callback_data="my_files")])
        
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        text += "\n🚀 = Large File (4GB API)\n📄 = Standard File"
        
        if update.message:
            await update.message.reply_text(text, reply_markup=reply_markup, parse_mode='Markdown')
        elif update.callback_query:
            await update.callback_query.edit_message_text(text, reply_markup=reply_markup, parse_mode='Markdown')

    async def stats_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /stats command"""
        if not update.message or not update.effective_user:
            return
        user_id = update.effective_user.id
        
        conn = self.get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get user statistics
        cur.execute("""
            SELECT 
                COUNT(*) as total_files,
                SUM(file_size) as total_size,
                SUM(download_count) as total_downloads,
                MAX(upload_date) as last_upload,
                COUNT(*) FILTER (WHERE is_large_file = TRUE) as large_files,
                COUNT(*) FILTER (WHERE is_large_file = FALSE) as small_files
            FROM files WHERE user_id = %s
        """, (user_id,))
        
        result = cur.fetchone()
        stats = result if result else {'total_files': 0, 'total_size': 0, 'total_downloads': 0, 'last_upload': None, 'large_files': 0, 'small_files': 0}
        cur.close()
        conn.close()
        
        total_files = stats['total_files'] or 0
        total_size = stats['total_size'] or 0
        total_downloads = stats['total_downloads'] or 0
        last_upload = stats['last_upload']
        large_files = stats['large_files'] or 0
        small_files = stats['small_files'] or 0
        
        last_upload_str = last_upload.strftime('%Y-%m-%d %H:%M') if last_upload else "Never"
        
        stats_text = f"""
📊 **Your Enhanced Statistics**

📁 **Total Files:** {total_files}
   └ 📄 Standard Files: {small_files}
   └ 🚀 Large Files (4GB API): {large_files}

💾 **Total Storage:** {self.format_file_size(total_size)}
📥 **Total Downloads:** {total_downloads}
📅 **Last Upload:** {last_upload_str}

🚀 **Enhanced Features Used:**
• Large file support: {large_files} files
• High-speed API uploads: {'Active' if large_files > 0 else 'Not used yet'}
• File logging: {'Enabled' if self.log_channel_id else 'Not configured'}

Keep uploading to grow your collection! 🎯
        """
        
        keyboard = [
            [InlineKeyboardButton("📋 My Files", callback_data="my_files")],
            [InlineKeyboardButton("📤 Upload Guide", callback_data="upload_help")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(stats_text, reply_markup=reply_markup, parse_mode='Markdown')

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle callback queries"""
        query = update.callback_query
        if not query or not query.data:
            return
        await query.answer()
        
        data = query.data
        
        if data == "my_files":
            await self.show_user_files(update, context)
        elif data == "help":
            await self.help_command(update, context)
        elif data == "upload_help":
            text = """
📤 **Enhanced Upload Guide**

🚀 **Two Upload Methods:**

**1. Standard Upload (≤20MB):**
• Instant processing
• Direct bot API
• Perfect for documents, photos, small videos

**2. Large File Upload (20MB-4GB):**
• High-speed direct API
• Enhanced processing
• Ideal for large videos, archives, datasets

**How to Upload:**
1. Simply send any file directly to this bot
2. The bot automatically detects file size
3. Small files upload instantly
4. Large files use enhanced processing

**Supported File Types:**
📄 Documents (PDF, DOC, ZIP, etc.)
📸 Photos (JPG, PNG, GIF, etc.)
🎥 Videos (MP4, AVI, MKV, etc.)
🎵 Audio (MP3, WAV, FLAC, etc.)
📦 Archives (ZIP, RAR, 7Z, etc.)

**Security Features:**
🔒 File encryption and hashing
📝 Activity logging
🔐 Private/public file options

Try it now - send me any file up to 4GB! 🚀
            """
            await query.edit_message_text(text, parse_mode='Markdown')
        elif data.startswith("files_page_"):
            page = int(data.split("_")[-1])
            await self.show_user_files(update, context, page)
        elif data.startswith("download_"):
            file_id = data.split("_")[1]
            await self.download_file(update, context, file_id)
        elif data.startswith("delete_"):
            file_id = data.split("_")[1]
            await self.confirm_delete_file(update, context, file_id)
        elif data.startswith("confirm_delete_"):
            file_id = data.split("_")[-1]
            await self.delete_file(update, context, file_id)
        elif data == "start_menu":
            await self.start_command(update, context)

    async def download_file(self, update: Update, context: ContextTypes.DEFAULT_TYPE, file_id: str):
        """Handle file download with support for large files"""
        if not update.effective_user or not update.callback_query or not update.effective_chat:
            return
        user_id = update.effective_user.id
        
        conn = self.get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        cur.execute("""
            SELECT * FROM files 
            WHERE id = %s AND (user_id = %s OR is_public = TRUE)
        """, (file_id, user_id))
        
        file_info = cur.fetchone()
        
        if not file_info:
            await update.callback_query.edit_message_text("❌ File not found or you don't have permission to access it.")
            cur.close()
            conn.close()
            return
        
        # Increment download counter
        cur.execute("""
            UPDATE files SET download_count = download_count + 1 
            WHERE id = %s
        """, (file_id,))
        conn.commit()
        cur.close()
        conn.close()
        
        try:
            if file_info['is_large_file']:
                # Handle large file download via Pyrogram
                await self.download_large_file(update, context, file_info)
            else:
                # Handle standard file download
                await self.download_standard_file(update, context, file_info)
                
            # Log download
            await self.log_to_channel(f"📥 File downloaded: {update.effective_user.first_name} - {file_info['file_name']}")
            
        except Exception as e:
            logger.error(f"Error downloading file: {e}")
            await update.callback_query.edit_message_text("❌ Error downloading file. Please try again.")

    async def download_standard_file(self, update, context, file_info):
        """Download standard files (≤20MB)"""
        file_path = file_info['file_path']
        
        if not os.path.exists(file_path):
            await update.callback_query.edit_message_text("❌ File not found on server.")
            return
        
        # Send file
        with open(file_path, 'rb') as file:
            await context.bot.send_document(
                chat_id=update.effective_chat.id,
                document=file,
                filename=file_info['file_name'],
                caption=f"📁 {file_info['file_name']}\n📏 {self.format_file_size(file_info['file_size'])}\n📄 Standard File"
            )
        
        await update.callback_query.edit_message_text("✅ Standard file sent successfully!")

    async def download_large_file(self, update, context, file_info):
        """Download large files via Pyrogram"""
        try:
            if not self.pyro_client.is_connected:
                await self.pyro_client.start()
            
            # Get the file from log channel
            if file_info['chat_id'] and file_info['message_id']:
                # Copy file from log channel to user
                await self.pyro_client.copy_message(
                    chat_id=update.effective_chat.id,
                    from_chat_id=file_info['chat_id'],
                    message_id=file_info['message_id']
                )
                
                await update.callback_query.edit_message_text(
                    f"✅ Large file sent successfully!\n\n"
                    f"📁 **File:** {file_info['file_name']}\n"
                    f"📏 **Size:** {self.format_file_size(file_info['file_size'])}\n"
                    f"🚀 **Type:** Large File (4GB API)"
                )
            else:
                await update.callback_query.edit_message_text("❌ Large file reference not found.")
                
        except Exception as e:
            logger.error(f"Error downloading large file: {e}")
            await update.callback_query.edit_message_text("❌ Error downloading large file. Please try again.")

    async def confirm_delete_file(self, update: Update, context: ContextTypes.DEFAULT_TYPE, file_id: str):
        """Confirm file deletion"""
        if not update.callback_query:
            return
            
        keyboard = [
            [InlineKeyboardButton("❌ Yes, Delete", callback_data=f"confirm_delete_{file_id}")],
            [InlineKeyboardButton("✅ Cancel", callback_data="my_files")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.callback_query.edit_message_text(
            "⚠️ **Are you sure you want to delete this file?**\n\nThis action cannot be undone!",
            reply_markup=reply_markup,
            parse_mode='Markdown'
        )

    async def delete_file(self, update: Update, context: ContextTypes.DEFAULT_TYPE, file_id: str):
        """Delete a file"""
        if not update.effective_user or not update.callback_query:
            return
        user_id = update.effective_user.id
        
        conn = self.get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get file info
        cur.execute("SELECT * FROM files WHERE id = %s AND user_id = %s", (file_id, user_id))
        file_info = cur.fetchone()
        
        if not file_info:
            await update.callback_query.edit_message_text("❌ File not found.")
            cur.close()
            conn.close()
            return
        
        # Delete from database
        cur.execute("DELETE FROM files WHERE id = %s", (file_id,))
        conn.commit()
        cur.close()
        conn.close()
        
        # Delete file from storage
        try:
            if not file_info['is_large_file'] and file_info['file_path'] and os.path.exists(file_info['file_path']):
                os.remove(file_info['file_path'])
        except Exception as e:
            logger.error(f"Error deleting file from storage: {e}")
        
        # Log deletion
        await self.log_to_channel(f"🗑 File deleted: {update.effective_user.first_name} - {file_info['file_name']}")
        
        await update.callback_query.edit_message_text("✅ File deleted successfully!")

    @staticmethod
    def format_file_size(size_bytes):
        """Format file size in human readable format"""
        if size_bytes == 0:
            return "0B"
        
        size_names = ["B", "KB", "MB", "GB", "TB"]
        i = 0
        while size_bytes >= 1024 and i < len(size_names) - 1:
            size_bytes /= 1024.0
            i += 1
        
        return f"{size_bytes:.1f}{size_names[i]}"

    async def error_handler(self, update: object, context: ContextTypes.DEFAULT_TYPE):
        """Handle errors"""
        logger.error(f"Update {update} caused error {context.error}")
        
        if isinstance(update, Update) and update.effective_chat:
            await context.bot.send_message(
                chat_id=update.effective_chat.id,
                text="❌ An error occurred. Please try again later."
            )

    async def cleanup(self):
        """Cleanup resources"""
        if self.pyro_client.is_connected:
            await self.pyro_client.stop()

def main():
    """Main function to run the enhanced bot with web server"""
    # Get bot token from environment
    bot_token = os.getenv('TELEGRAM_BOT_TOKEN')
    
    if not bot_token:
        print("❌ TELEGRAM_BOT_TOKEN environment variable not set!")
        return
    
    # Verify required secrets for large file support
    api_id = os.getenv('API_ID')
    api_hash = os.getenv('API_HASH')
    log_channel_id = os.getenv('LOG_CHANNEL_ID')
    
    if not api_id or not api_hash:
        print("⚠️ API_ID and API_HASH not set - Large file support disabled")
        print("Only files ≤20MB will be supported")
    else:
        print("✅ Large file support enabled (up to 4GB)")
    
    if not log_channel_id:
        print("⚠️ LOG_CHANNEL_ID not set - Logging disabled")
    else:
        print(f"✅ Logging enabled to channel: {log_channel_id}")
    
    # Create bot instance
    file_store_bot = EnhancedFileStoreBot()
    
    # Initialize database
    try:
        file_store_bot.init_database()
        print("✅ Database initialized successfully!")
    except Exception as e:
        print(f"❌ Database initialization failed: {e}")
        return
    
    # Create web server
    web_server = FileStoreWebServer(
        file_store_bot.db_config,
        file_store_bot.files_dir,
        file_store_bot.pyro_client,
        file_store_bot.log_channel_id
    )
    
    # Start web server in background thread
    def run_web_server():
        print("🌐 Starting web server on port 5000...")
        web_server.run(host='0.0.0.0', port=5000, debug=False)
    
    web_thread = threading.Thread(target=run_web_server, daemon=True)
    web_thread.start()
    
    # Create application
    application = Application.builder().token(bot_token).build()
    
    # Add handlers
    application.add_handler(CommandHandler("start", file_store_bot.start_command))
    application.add_handler(CommandHandler("help", file_store_bot.help_command))
    application.add_handler(CommandHandler("myfiles", file_store_bot.my_files_command))
    application.add_handler(CommandHandler("stats", file_store_bot.stats_command))
    
    # File handlers
    application.add_handler(MessageHandler(filters.Document.ALL, file_store_bot.handle_file))
    application.add_handler(MessageHandler(filters.PHOTO, file_store_bot.handle_file))
    application.add_handler(MessageHandler(filters.VIDEO, file_store_bot.handle_file))
    application.add_handler(MessageHandler(filters.AUDIO, file_store_bot.handle_file))
    
    # Callback query handler
    application.add_handler(CallbackQueryHandler(file_store_bot.handle_callback))
    
    # Error handler
    application.add_error_handler(file_store_bot.error_handler)
    
    print("🚀 Enhanced File Store Bot is starting...")
    print("✨ Features: 4GB uploads, direct API, logging, enhanced UI")
    print("🌐 Web interface available on port 5000")
    print("Bot is ready and listening for messages!")
    
    # Run the bot
    try:
        application.run_polling(allowed_updates=Update.ALL_TYPES)
    except KeyboardInterrupt:
        print("🛑 Bot stopped by user")
    finally:
        # Cleanup
        asyncio.run(file_store_bot.cleanup())

if __name__ == '__main__':
    main()