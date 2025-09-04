# File Store Telegram Bot

## Overview

A Telegram bot application that provides file storage and management capabilities. The bot allows users to upload, store, and retrieve files through Telegram's messaging interface. The system uses PostgreSQL for data persistence and implements a file-based storage system for handling uploaded documents, images, and other media files.

## User Preferences

Preferred communication style: Simple, everyday language.

## System Architecture

### Core Components

**Bot Framework**: Built using the python-telegram-bot library, providing asynchronous handling of Telegram API interactions. The bot uses handlers for commands, messages, and callback queries to manage different types of user interactions.

**Database Layer**: PostgreSQL database with psycopg2 driver for storing user information, file metadata, and relationships. The system uses RealDictCursor for easier data manipulation and includes proper connection management.

**File Storage**: Local file system storage with organized directory structure. Files are stored in a dedicated "files" directory with proper file handling using aiofiles for asynchronous operations.

**Security Features**: Implements file hashing (using hashlib) and UUID generation for unique file identification and integrity verification.

### Design Patterns

**Asynchronous Architecture**: The bot uses async/await patterns throughout to handle multiple concurrent users and file operations without blocking.

**Database Connection Management**: Connection pooling through environment variable configuration, allowing for easy deployment across different environments.

**Error Handling**: Comprehensive logging system using Python's logging module for monitoring and debugging bot operations.

**User Interface**: Implements inline keyboard markup for interactive user experiences within Telegram conversations.

## External Dependencies

### Core Services
- **Telegram Bot API**: Primary interface for bot functionality and user interactions
- **PostgreSQL Database**: Data persistence layer for user accounts, file metadata, and system state

### Python Libraries
- **python-telegram-bot**: Telegram API wrapper and bot framework
- **psycopg2**: PostgreSQL database adapter with real dictionary cursor support
- **aiofiles**: Asynchronous file operations for handling uploads and downloads
- **hashlib**: File integrity verification through hashing
- **uuid**: Unique identifier generation for files and sessions

### Infrastructure Requirements
- Environment variables for database connection (PGHOST, PGDATABASE, PGUSER, PGPASSWORD, PGPORT)
- File system access for local file storage
- Network connectivity for Telegram API communication