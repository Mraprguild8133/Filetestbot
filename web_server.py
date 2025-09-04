import os
import asyncio
import threading
from flask import Flask, request, send_file, render_template_string, jsonify, redirect, url_for
from flask_cors import CORS
import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import datetime
import mimetypes

class FileStoreWebServer:
    def __init__(self, db_config, files_dir, pyro_client, log_channel_id):
        self.app = Flask(__name__)
        CORS(self.app)
        self.db_config = db_config
        self.files_dir = files_dir
        self.pyro_client = pyro_client
        self.log_channel_id = log_channel_id
        self.setup_routes()
        
    def get_db_connection(self):
        return psycopg2.connect(**self.db_config)
    
    def setup_routes(self):
        @self.app.route('/')
        def index():
            return render_template_string("""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>📁 File Store Bot - Web Interface</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            color: #333;
        }
        .container {
            max-width: 1200px;
            margin: 0 auto;
            padding: 20px;
        }
        .header {
            text-align: center;
            color: white;
            margin-bottom: 30px;
        }
        .header h1 {
            font-size: 2.5em;
            margin-bottom: 10px;
        }
        .header p {
            font-size: 1.2em;
            opacity: 0.9;
        }
        .card {
            background: white;
            border-radius: 15px;
            padding: 30px;
            box-shadow: 0 10px 30px rgba(0,0,0,0.2);
            margin-bottom: 20px;
        }
        .features {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
            gap: 20px;
            margin-bottom: 30px;
        }
        .feature {
            background: #f8f9fa;
            border-radius: 10px;
            padding: 20px;
            text-align: center;
        }
        .feature-icon {
            font-size: 3em;
            margin-bottom: 15px;
        }
        .feature h3 {
            color: #5a67d8;
            margin-bottom: 10px;
        }
        .cta {
            text-align: center;
        }
        .btn {
            display: inline-block;
            background: #5a67d8;
            color: white;
            padding: 15px 30px;
            border-radius: 50px;
            text-decoration: none;
            font-weight: bold;
            font-size: 1.1em;
            transition: transform 0.3s ease, box-shadow 0.3s ease;
            margin: 10px;
        }
        .btn:hover {
            transform: translateY(-2px);
            box-shadow: 0 5px 15px rgba(90, 103, 216, 0.4);
        }
        .stats {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 20px;
            margin-top: 20px;
        }
        .stat {
            text-align: center;
            background: #eef2ff;
            border-radius: 10px;
            padding: 20px;
        }
        .stat-number {
            font-size: 2em;
            font-weight: bold;
            color: #5a67d8;
        }
        .footer {
            text-align: center;
            color: white;
            margin-top: 40px;
            opacity: 0.8;
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>🔥 File Store Bot</h1>
            <p>Professional File Storage & Sharing Platform</p>
        </div>
        
        <div class="card">
            <div class="features">
                <div class="feature">
                    <div class="feature-icon">🚀</div>
                    <h3>4GB File Support</h3>
                    <p>Upload and store files up to 4GB using our enhanced direct API technology.</p>
                </div>
                <div class="feature">
                    <div class="feature-icon">⚡</div>
                    <h3>High-Speed Processing</h3>
                    <p>Lightning-fast uploads and downloads with smart size detection.</p>
                </div>
                <div class="feature">
                    <div class="feature-icon">🔗</div>
                    <h3>Easy Sharing</h3>
                    <p>Generate unique share links for seamless file distribution.</p>
                </div>
                <div class="feature">
                    <div class="feature-icon">🔒</div>
                    <h3>Secure Storage</h3>
                    <p>Enterprise-grade security with encryption and access logging.</p>
                </div>
                <div class="feature">
                    <div class="feature-icon">📊</div>
                    <h3>Analytics Dashboard</h3>
                    <p>Track downloads, manage files, and monitor usage statistics.</p>
                </div>
                <div class="feature">
                    <div class="feature-icon">📱</div>
                    <h3>Multi-Platform</h3>
                    <p>Access via Telegram bot or web interface - your choice!</p>
                </div>
            </div>
            
            <div class="cta">
                <a href="https://t.me/{{ bot_username }}" class="btn">📱 Open Telegram Bot</a>
                <a href="/files" class="btn">📁 Browse Files</a>
                <a href="/upload" class="btn">📤 Upload Files</a>
            </div>
        </div>
        
        <div class="footer">
            <p>🌟 Professional file storage made simple • Secure • Fast • Reliable</p>
        </div>
    </div>
</body>
</html>
            """)
        
        @self.app.route('/file/<file_id>')
        def get_file(file_id):
            try:
                # Get file info from database
                conn = self.get_db_connection()
                cur = conn.cursor(cursor_factory=RealDictCursor)
                
                cur.execute("""
                    SELECT f.*, u.first_name, u.username 
                    FROM files f 
                    JOIN users u ON f.user_id = u.user_id 
                    WHERE f.id = %s AND f.is_public = TRUE
                """, (file_id,))
                
                file_info = cur.fetchone()
                cur.close()
                conn.close()
                
                if not file_info:
                    return render_template_string("""
                    <html><body style="font-family: Arial; text-align: center; padding: 50px;">
                    <h2>❌ File Not Found</h2>
                    <p>This file may be private, deleted, or the link is invalid.</p>
                    <a href="/" style="color: #5a67d8;">← Back to Home</a>
                    </body></html>
                    """), 404
                
                # Increment download counter
                conn = self.get_db_connection()
                cur = conn.cursor()
                cur.execute("UPDATE files SET download_count = download_count + 1 WHERE id = %s", (file_id,))
                conn.commit()
                cur.close()
                conn.close()
                
                # For large files, redirect to Telegram
                if file_info['is_large_file']:
                    telegram_link = f"https://t.me/{os.getenv('BOT_USERNAME', 'yourbot')}?start=file_{file_id}"
                    return render_template_string("""
                    <html><body style="font-family: Arial; text-align: center; padding: 50px;">
                    <h2>🚀 Large File Download</h2>
                    <p>This is a large file (4GB API). Please use Telegram for download:</p>
                    <a href="{{ telegram_link }}" style="background: #5a67d8; color: white; padding: 15px 30px; border-radius: 25px; text-decoration: none;">📱 Open in Telegram</a>
                    <br><br><a href="/" style="color: #5a67d8;">← Back to Home</a>
                    </body></html>
                    """, telegram_link=telegram_link)
                
                # For standard files, serve directly
                if file_info['file_path'] and os.path.exists(file_info['file_path']):
                    return send_file(
                        file_info['file_path'], 
                        as_attachment=True,
                        download_name=file_info['file_name']
                    )
                else:
                    return "File not found on server", 404
                    
            except Exception as e:
                return f"Error: {str(e)}", 500
        
        @self.app.route('/files')
        def list_files():
            try:
                # Get recent public files
                conn = self.get_db_connection()
                cur = conn.cursor(cursor_factory=RealDictCursor)
                
                cur.execute("""
                    SELECT f.*, u.first_name, u.username 
                    FROM files f 
                    JOIN users u ON f.user_id = u.user_id 
                    WHERE f.is_public = TRUE 
                    ORDER BY f.upload_date DESC 
                    LIMIT 50
                """)
                
                files = cur.fetchall()
                cur.close()
                conn.close()
                
                files_html = ""
                for file in files:
                    size = self.format_file_size(file['file_size'])
                    date = file['upload_date'].strftime('%Y-%m-%d')
                    owner = f"@{file['username']}" if file['username'] else file['first_name']
                    file_type = "🚀 Large File" if file['is_large_file'] else "📄 Standard File"
                    
                    files_html += f"""
                    <div class="file-item">
                        <div class="file-info">
                            <h3>📁 {file['file_name']}</h3>
                            <p>📏 {size} • 📅 {date} • 👤 {owner} • {file_type}</p>
                            <p>📥 {file['download_count']} downloads</p>
                        </div>
                        <div class="file-actions">
                            <a href="/file/{file['id']}" class="btn-small">📥 Download</a>
                        </div>
                    </div>
                    """
                
                return render_template_string("""
                <!DOCTYPE html>
                <html>
                <head>
                    <title>📁 Public Files - File Store Bot</title>
                    <style>
                        body { font-family: Arial; margin: 0; padding: 20px; background: #f5f5f5; }
                        .container { max-width: 800px; margin: 0 auto; }
                        .header { background: #5a67d8; color: white; padding: 20px; border-radius: 10px; text-align: center; margin-bottom: 20px; }
                        .file-item { background: white; padding: 20px; margin-bottom: 15px; border-radius: 10px; box-shadow: 0 2px 5px rgba(0,0,0,0.1); display: flex; justify-content: space-between; align-items: center; }
                        .file-info h3 { margin: 0 0 10px 0; color: #333; }
                        .file-info p { margin: 5px 0; color: #666; font-size: 14px; }
                        .btn-small { background: #5a67d8; color: white; padding: 8px 16px; border-radius: 5px; text-decoration: none; font-size: 14px; }
                        .btn-small:hover { background: #4c51bf; }
                        .back-link { display: inline-block; margin-bottom: 20px; color: #5a67d8; text-decoration: none; }
                    </style>
                </head>
                <body>
                    <div class="container">
                        <a href="/" class="back-link">← Back to Home</a>
                        <div class="header">
                            <h1>📁 Public Files</h1>
                            <p>Browse and download public files</p>
                        </div>
                        {{ files_content }}
                        {% if not files_content %}
                        <div style="text-align: center; padding: 40px; background: white; border-radius: 10px;">
                            <h3>No public files yet</h3>
                            <p>Files will appear here when users share them publicly.</p>
                        </div>
                        {% endif %}
                    </div>
                </body>
                </html>
                """, files_content=files_html)
                
            except Exception as e:
                return f"Error: {str(e)}", 500
        
        @self.app.route('/upload')
        def upload_page():
            bot_username = os.getenv('BOT_USERNAME', 'yourbot')
            return render_template_string("""
            <!DOCTYPE html>
            <html>
            <head>
                <title>📤 Upload Files - File Store Bot</title>
                <style>
                    body { font-family: Arial; margin: 0; padding: 20px; background: #f5f5f5; }
                    .container { max-width: 600px; margin: 0 auto; }
                    .card { background: white; padding: 30px; border-radius: 15px; box-shadow: 0 5px 15px rgba(0,0,0,0.1); text-align: center; }
                    .header { color: #5a67d8; margin-bottom: 20px; }
                    .feature { background: #f8f9fa; padding: 20px; border-radius: 10px; margin: 15px 0; }
                    .btn { display: inline-block; background: #5a67d8; color: white; padding: 15px 30px; border-radius: 50px; text-decoration: none; font-weight: bold; margin: 10px; }
                    .btn:hover { background: #4c51bf; }
                    .back-link { display: inline-block; margin-bottom: 20px; color: #5a67d8; text-decoration: none; }
                </style>
            </head>
            <body>
                <div class="container">
                    <a href="/" class="back-link">← Back to Home</a>
                    <div class="card">
                        <div class="header">
                            <h1>📤 Upload Files</h1>
                            <p>Upload files up to 4GB using our Telegram bot</p>
                        </div>
                        
                        <div class="feature">
                            <h3>🚀 Enhanced Upload System</h3>
                            <p>• Files ≤20MB: Instant upload<br>• Files 20MB-4GB: High-speed direct API</p>
                        </div>
                        
                        <div class="feature">
                            <h3>📱 How to Upload</h3>
                            <p>1. Click the button below to open our Telegram bot<br>2. Send any file directly to the bot<br>3. Get your shareable download link instantly</p>
                        </div>
                        
                        <a href="https://t.me/{{ bot_username }}" class="btn">📱 Open Telegram Bot</a>
                        
                        <p style="margin-top: 20px; color: #666; font-size: 14px;">
                            Supported: Documents, Photos, Videos, Audio, Archives<br>
                            Secure storage with encryption and access logging
                        </p>
                    </div>
                </div>
            </body>
            </html>
            """, bot_username=bot_username)
        
        @self.app.route('/api/stats')
        def api_stats():
            try:
                conn = self.get_db_connection()
                cur = conn.cursor(cursor_factory=RealDictCursor)
                
                cur.execute("""
                    SELECT 
                        COUNT(*) as total_files,
                        COUNT(*) FILTER (WHERE is_public = TRUE) as public_files,
                        COUNT(*) FILTER (WHERE is_large_file = TRUE) as large_files,
                        SUM(file_size) as total_size,
                        SUM(download_count) as total_downloads
                    FROM files
                """)
                
                stats = cur.fetchone()
                cur.close()
                conn.close()
                
                return jsonify({
                    'total_files': stats['total_files'] or 0,
                    'public_files': stats['public_files'] or 0,
                    'large_files': stats['large_files'] or 0,
                    'total_size': stats['total_size'] or 0,
                    'total_downloads': stats['total_downloads'] or 0,
                    'total_size_formatted': self.format_file_size(stats['total_size'] or 0)
                })
                
            except Exception as e:
                return jsonify({'error': str(e)}), 500
    
    @staticmethod
    def format_file_size(size_bytes):
        if size_bytes == 0:
            return "0B"
        
        size_names = ["B", "KB", "MB", "GB", "TB"]
        i = 0
        while size_bytes >= 1024 and i < len(size_names) - 1:
            size_bytes /= 1024.0
            i += 1
        
        return f"{size_bytes:.1f}{size_names[i]}"
    
    def run(self, host='0.0.0.0', port=5000, debug=False):
        # Disable Flask's request logging to avoid conflicts
        import logging
        log = logging.getLogger('werkzeug')
        log.setLevel(logging.ERROR)
        
        self.app.run(host=host, port=port, debug=debug, threaded=True)