-- Telegram Bot Integration Migration
-- Run this SQL to add Telegram tables to existing RAGFlow installation

-- Telegram Users Table
-- Maps Telegram users to RAGFlow users for bot integration
CREATE TABLE IF NOT EXISTS telegram_users (
    telegram_user_id BIGINT PRIMARY KEY COMMENT 'Telegram user ID',
    ragflow_user_id VARCHAR(32) COMMENT 'RAGFlow user/tenant ID',
    telegram_username VARCHAR(255) COMMENT 'Telegram username',
    first_name VARCHAR(255) COMMENT 'User first name',
    last_name VARCHAR(255) COMMENT 'User last name',
    language_code VARCHAR(10) DEFAULT 'en' COMMENT 'Language code',
    default_agent_id VARCHAR(32) COMMENT 'Default agent for conversations',
    is_linked TINYINT(1) DEFAULT 0 COMMENT 'Whether account is linked to RAGFlow',
    create_time BIGINT,
    create_date DATETIME,
    update_time BIGINT,
    update_date DATETIME,
    INDEX idx_ragflow_user_id (ragflow_user_id),
    INDEX idx_is_linked (is_linked),
    INDEX idx_default_agent_id (default_agent_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Telegram Sessions Table
-- Manages conversation sessions between Telegram users and RAGFlow agents
CREATE TABLE IF NOT EXISTS telegram_sessions (
    id VARCHAR(32) PRIMARY KEY COMMENT 'Session ID',
    telegram_user_id BIGINT NOT NULL COMMENT 'Telegram user ID',
    agent_id VARCHAR(32) COMMENT 'Agent/canvas ID',
    api_session_id VARCHAR(32) COMMENT 'RAGFlow API session ID',
    chat_id BIGINT NOT NULL COMMENT 'Telegram chat ID',
    state VARCHAR(32) DEFAULT 'active' COMMENT 'Session state: active|paused|archived',
    message_count INT DEFAULT 0 COMMENT 'Number of messages in session',
    create_time BIGINT,
    create_date DATETIME,
    update_time BIGINT,
    update_date DATETIME,
    INDEX idx_telegram_user_id (telegram_user_id),
    INDEX idx_agent_id (agent_id),
    INDEX idx_chat_id (chat_id),
    INDEX idx_state (state),
    INDEX idx_api_session_id (api_session_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Note: The tables will be automatically created by RAGFlow on startup
-- This file is provided for manual migration if needed

