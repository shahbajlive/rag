# Telegram Bot Integration Design

## Overview

Telegram bot integration provides a conversational interface for RAGFlow agents, allowing users to interact with agents via Telegram. The bot acts as a client to existing RAGFlow APIs, requiring minimal changes to the core system.

## Problem Statement

### Current State

RAGFlow currently has:
- **Web UI**: React frontend for desktop/web access
- **REST API**: Quart backend with comprehensive endpoints

### Missing Capability

**Telegram Bot Interface** for:
- Mobile-first user experience
- Conversational interaction model
- Real-time notifications
- Easy access without browser

## Design Approach

### Strategy: Telegram Bot as API Client

**Key Decision**: Telegram bot acts as a client to existing RAGFlow APIs, not a replacement.

**Rationale**:
- No changes to existing agent execution
- Reuses all existing services
- Minimal code changes
- Easy to maintain and extend

### Architecture

```mermaid
graph LR
    TelegramUser[Telegram User] -->|Message| TelegramAPI[Telegram API]
    TelegramAPI -->|Webhook| RAGFlowAPI[RAGFlow API]
    RAGFlowAPI -->|Auth| TelegramService[Telegram Service]
    TelegramService -->|Map User| RAGFlowUser[RAGFlow User]
    RAGFlowAPI -->|Execute| AgentSystem[Agent System]
    AgentSystem -->|Response| RAGFlowAPI
    RAGFlowAPI -->|Format| TelegramAPI
    TelegramAPI -->|Response| TelegramUser
```

## Features

### Bot Commands

| Command | Description |
|---------|-------------|
| `/start` | Start bot, show welcome message and help |
| `/help` | Show available commands |
| `/agents` | List available agents |
| `/select <agent_id>` | Select an agent for conversation |
| `/current` | Show current active agent |
| `/new` | Start a new conversation session |
| `/clear` | Clear conversation history |
| `/link <api_key>` | Link Telegram account to RAGFlow |
| `/unlink` | Unlink Telegram account |

### Supported Message Types

- **Text**: Regular text messages for agent queries
- **Photos**: Send images for vision-capable agents
- **Documents**: Upload files for document processing
- **Voice**: Voice messages (transcribed via ASR if configured)

### UX Features

- **Typing Indicator**: Shows "typing..." while agent is processing
- **Inline Keyboards**: For agent selection and quick actions
- **Long Message Splitting**: Auto-split responses > 4096 chars
- **Markdown Formatting**: Support for Telegram markdown
- **Reference Citations**: Include sources in responses

## Database Schema

### Telegram User Model

**File**: `api/db/db_models.py`

```python
class TelegramUser(DataBaseModel):
    """Maps Telegram users to RAGFlow users."""
    telegram_user_id = BigIntegerField(primary_key=True, 
                                       help_text="Telegram user ID")
    ragflow_user_id = CharField(max_length=32, null=True, 
                               help_text="RAGFlow user/tenant ID", index=True)
    telegram_username = CharField(max_length=255, null=True, 
                                 help_text="Telegram username")
    first_name = CharField(max_length=255, null=True)
    last_name = CharField(max_length=255, null=True)
    language_code = CharField(max_length=10, null=True, default="en")
    default_agent_id = CharField(max_length=32, null=True,
                                help_text="Default agent for conversations")
    is_linked = BooleanField(default=False, 
                            help_text="Whether account is linked to RAGFlow")
    
    class Meta:
        db_table = "telegram_users"
```

### Telegram Session Model

**File**: `api/db/db_models.py`

```python
class TelegramSession(DataBaseModel):
    """Manages Telegram conversation sessions."""
    id = CharField(max_length=32, primary_key=True)
    telegram_user_id = BigIntegerField(null=False, index=True,
                                      help_text="Telegram user ID")
    agent_id = CharField(max_length=32, null=True, index=True,
                         help_text="Agent/canvas ID")
    api_session_id = CharField(max_length=32, null=True, index=True,
                              help_text="RAGFlow API session ID")
    chat_id = BigIntegerField(null=False, index=True,
                             help_text="Telegram chat ID")
    state = CharField(max_length=32, default="active",
                     help_text="active|paused|archived")
    message_count = IntegerField(default=0,
                                help_text="Number of messages in session")
    
    class Meta:
        db_table = "telegram_sessions"
```

### Migration SQL

**File**: `docker/telegram_migration.sql`

```sql
-- Telegram Users Table
CREATE TABLE telegram_users (
    telegram_user_id BIGINT PRIMARY KEY,
    ragflow_user_id VARCHAR(32),
    telegram_username VARCHAR(255),
    first_name VARCHAR(255),
    last_name VARCHAR(255),
    language_code VARCHAR(10) DEFAULT 'en',
    default_agent_id VARCHAR(32),
    is_linked TINYINT(1) DEFAULT 0,
    create_time BIGINT,
    create_date DATETIME,
    update_time BIGINT,
    update_date DATETIME,
    INDEX idx_ragflow_user_id (ragflow_user_id),
    INDEX idx_is_linked (is_linked)
);

-- Telegram Sessions Table
CREATE TABLE telegram_sessions (
    id VARCHAR(32) PRIMARY KEY,
    telegram_user_id BIGINT NOT NULL,
    agent_id VARCHAR(32),
    api_session_id VARCHAR(32),
    chat_id BIGINT NOT NULL,
    state VARCHAR(32) DEFAULT 'active',
    message_count INT DEFAULT 0,
    create_time BIGINT,
    create_date DATETIME,
    update_time BIGINT,
    update_date DATETIME,
    INDEX idx_telegram_user_id (telegram_user_id),
    INDEX idx_agent_id (agent_id),
    INDEX idx_chat_id (chat_id),
    INDEX idx_state (state)
);
```

## Service Layer

### Telegram Service

**File**: `api/db/services/telegram_service.py`

Key methods:
- `get_or_create_user()` - Get/create Telegram user mapping
- `link_account()` - Link Telegram to RAGFlow account via API key
- `unlink_account()` - Unlink Telegram account
- `get_or_create_session()` - Manage conversation sessions
- `get_active_session()` - Get current active session
- `set_default_agent()` - Set user's default agent
- `get_user_agents()` - List available agents for user
- `archive_session()` - Archive a session

## API Routes

### Telegram Webhook Handler

**File**: `api/apps/telegram_app.py`

Endpoints:
- `POST /v1/telegram/webhook` - Main webhook for Telegram updates
- `POST /v1/telegram/set_webhook` - Set webhook URL (admin)
- `GET /v1/telegram/health` - Health check

## Telegram Utilities

### TelegramClient

**File**: `api/utils/telegram_client.py`

Async client for Telegram Bot API:
- `send_message()` - Send text message
- `send_chat_action()` - Send typing indicator
- `send_photo()` - Send photo
- `send_document()` - Send document
- `answer_callback_query()` - Answer inline button clicks
- `edit_message_text()` - Edit existing message
- `delete_message()` - Delete message

### Message Formatting

**File**: `api/utils/telegram_utils.py`

Utilities:
- `format_agent_response()` - Format agent output for Telegram
- `escape_markdown()` - Escape special markdown characters
- `split_message()` - Split long messages
- `format_agent_list()` - Format agent list with inline buttons
- `format_reference()` - Format citation references

## Configuration

### Environment Variables

```bash
# Required
TELEGRAM_BOT_TOKEN=your_bot_token_from_botfather
TELEGRAM_WEBHOOK_URL=https://yourdomain.com/v1/telegram/webhook

# Optional
TELEGRAM_WEBHOOK_SECRET=optional_secret_for_verification
TELEGRAM_MAX_MESSAGE_LENGTH=4096
TELEGRAM_TYPING_INTERVAL=5
```

### Settings

**File**: `common/settings.py`

```python
# Telegram Bot Settings
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_WEBHOOK_URL = os.environ.get("TELEGRAM_WEBHOOK_URL")
TELEGRAM_WEBHOOK_SECRET = os.environ.get("TELEGRAM_WEBHOOK_SECRET")
TELEGRAM_MAX_MESSAGE_LENGTH = int(os.environ.get("TELEGRAM_MAX_MESSAGE_LENGTH", 4096))
```

## Message Flow

### Text Message Flow

```mermaid
sequenceDiagram
    participant User as Telegram User
    participant TG as Telegram API
    participant WH as Webhook Handler
    participant TS as TelegramService
    participant Agent as Agent Canvas

    User->>TG: Send Message
    TG->>WH: POST /webhook
    WH->>TS: Get/Create User & Session
    WH->>TG: Send "typing..." action
    WH->>Agent: Execute completion()
    loop Streaming Response
        Agent->>WH: Yield response chunk
    end
    WH->>TG: Send formatted response
    TG->>User: Display response
```

### Account Linking Flow

```mermaid
sequenceDiagram
    participant User as Telegram User
    participant TG as Telegram API
    participant WH as Webhook Handler
    participant TS as TelegramService
    participant Auth as RAGFlow Auth

    User->>TG: /link <api_key>
    TG->>WH: POST /webhook
    WH->>Auth: Validate API key
    Auth->>WH: Return tenant_id
    WH->>TS: Link accounts
    WH->>TG: Send confirmation
    TG->>User: "Account linked!"
```

## Security Considerations

1. **Webhook Verification**: Verify Telegram webhook using secret token
2. **Account Linking**: API keys validated before linking
3. **Rate Limiting**: Implement per-user rate limiting
4. **Input Validation**: Sanitize all incoming messages
5. **Error Handling**: Don't expose internal errors to users
6. **Logging**: Log all interactions for audit (without sensitive data)

## Error Messages (i18n)

```python
ERROR_MESSAGES = {
    "en": {
        "not_linked": "Please link your account first with /link <api_key>",
        "no_agent": "No agent selected. Use /agents to see available agents.",
        "agent_error": "Sorry, there was an error processing your request.",
        "invalid_api_key": "Invalid API key. Please check and try again.",
        "rate_limited": "Too many requests. Please wait a moment.",
    },
    "zh": {
        "not_linked": "请先使用 /link <api_key> 绑定您的账户",
        "no_agent": "未选择代理。使用 /agents 查看可用代理。",
        "agent_error": "抱歉，处理您的请求时出错。",
        "invalid_api_key": "API密钥无效。请检查后重试。",
        "rate_limited": "请求过多。请稍候。",
    }
}
```

## CLI Tools

### Webhook Setup Script

**File**: `admin/setup_telegram_webhook.py`

```bash
# Set webhook
python -m admin.setup_telegram_webhook set --url https://yourdomain.com/v1/telegram/webhook

# Get webhook info
python -m admin.setup_telegram_webhook info

# Delete webhook
python -m admin.setup_telegram_webhook delete
```

## Implementation Files

| File | Description |
|------|-------------|
| `api/db/db_models.py` | Add TelegramUser, TelegramSession models |
| `api/db/services/telegram_service.py` | Telegram user/session service |
| `api/apps/telegram_app.py` | Webhook handler and routes |
| `api/utils/telegram_client.py` | Async Telegram API client |
| `api/utils/telegram_utils.py` | Message formatting utilities |
| `common/settings.py` | Add Telegram settings |
| `docker/telegram_migration.sql` | Database migration |
| `admin/setup_telegram_webhook.py` | Webhook CLI tool |

## Testing Strategy

### Unit Tests

**File**: `test/unit_test/test_telegram_service.py`

- Test user creation/retrieval
- Test session management
- Test account linking/unlinking
- Test message formatting

### Integration Tests

**File**: `test/testcases/test_telegram_integration.py`

- Test webhook handling
- Test agent execution via Telegram
- Test error handling
- Test rate limiting

### Manual Testing

1. Create bot with @BotFather
2. Set webhook URL
3. Test all commands
4. Test agent conversations
5. Test error scenarios

## Deployment

### Docker Compose Addition

```yaml
# Add to docker-compose.yml environment
services:
  ragflow:
    environment:
      - TELEGRAM_BOT_TOKEN=${TELEGRAM_BOT_TOKEN}
      - TELEGRAM_WEBHOOK_URL=${TELEGRAM_WEBHOOK_URL}
```

### Webhook Registration

After deployment:
```bash
curl -X POST "https://api.telegram.org/bot<TOKEN>/setWebhook" \
  -H "Content-Type: application/json" \
  -d '{"url": "https://yourdomain.com/v1/telegram/webhook"}'
```

## Future Enhancements

1. **Voice Messages**: Integrate ASR for voice-to-text
2. **Inline Mode**: Support @bot inline queries
3. **Group Chat**: Support bot in group chats
4. **Broadcast**: Admin broadcast to all users
5. **Analytics**: Usage analytics dashboard
6. **Multi-language**: Full i18n support
