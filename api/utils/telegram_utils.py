#
#  Copyright 2024 The InfiniFlow Authors. All Rights Reserved.
#
#  Licensed under the Apache License, Version 2.0 (the "License");
#  you may not use this file except in compliance with the License.
#  You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
#  Unless required by applicable law or agreed to in writing, software
#  distributed under the License is distributed on an "AS IS" BASIS,
#  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#  See the License for the specific language governing permissions and
#  limitations under the License.
#
"""
Telegram message formatting utilities.
"""
import re
from typing import Optional


# Error messages with i18n support
ERROR_MESSAGES = {
    "en": {
        "not_linked": "🔗 Please link your account first with `/link <api_key>`\n\nGet your API key from RAGFlow settings.",
        "no_agent": "🤖 No agent selected.\n\nUse /agents to see available agents, then select one with /select <id>",
        "agent_error": "❌ Sorry, there was an error processing your request. Please try again.",
        "invalid_api_key": "❌ Invalid API key. Please check and try again.",
        "rate_limited": "⏳ Too many requests. Please wait a moment.",
        "agent_not_found": "❌ Agent not found. Use /agents to see available agents.",
        "already_linked": "✅ Your account is already linked.",
        "link_success": "✅ Account linked successfully! Use /agents to see your agents.",
        "unlink_success": "✅ Account unlinked. Your conversation history has been cleared.",
        "session_cleared": "🗑️ Conversation history cleared. Starting fresh!",
        "no_agents_available": "📭 No agents available. Please create an agent in RAGFlow first.",
        "select_agent_prompt": "👆 Select an agent from the list above.",
        "welcome": "👋 Welcome to RAGFlow Bot!\n\n"
                   "To get started:\n"
                   "1. Get your API key from RAGFlow settings\n"
                   "2. Link your account: `/link <api_key>`\n"
                   "3. Select an agent: /agents\n\n"
                   "Use /help for all available commands.",
        "help": "🤖 *RAGFlow Bot Commands*\n\n"
                "*Account*\n"
                "/link `<api_key>` - Link your RAGFlow account\n"
                "/unlink - Unlink your account\n\n"
                "*Agents*\n"
                "/agents - List available agents\n"
                "/select `<id>` - Select an agent\n"
                "/current - Show current agent\n\n"
                "*Conversation*\n"
                "/new - Start new conversation\n"
                "/clear - Clear conversation history\n\n"
                "*Other*\n"
                "/help - Show this help message",
    },
    "zh": {
        "not_linked": "🔗 请先使用 `/link <api_key>` 绑定您的账户\n\n从RAGFlow设置中获取API密钥。",
        "no_agent": "🤖 未选择代理。\n\n使用 /agents 查看可用代理，然后使用 /select <id> 选择一个",
        "agent_error": "❌ 抱歉，处理您的请求时出错。请重试。",
        "invalid_api_key": "❌ API密钥无效。请检查后重试。",
        "rate_limited": "⏳ 请求过多。请稍候。",
        "agent_not_found": "❌ 未找到代理。使用 /agents 查看可用代理。",
        "already_linked": "✅ 您的账户已绑定。",
        "link_success": "✅ 账户绑定成功！使用 /agents 查看您的代理。",
        "unlink_success": "✅ 账户已解除绑定。您的对话历史已清除。",
        "session_cleared": "🗑️ 对话历史已清除。开始新对话！",
        "no_agents_available": "📭 没有可用的代理。请先在RAGFlow中创建代理。",
        "select_agent_prompt": "👆 从上方列表中选择一个代理。",
        "welcome": "👋 欢迎使用 RAGFlow Bot！\n\n"
                   "开始使用：\n"
                   "1. 从RAGFlow设置中获取API密钥\n"
                   "2. 绑定账户：`/link <api_key>`\n"
                   "3. 选择代理：/agents\n\n"
                   "使用 /help 查看所有命令。",
        "help": "🤖 *RAGFlow Bot 命令*\n\n"
                "*账户*\n"
                "/link `<api_key>` - 绑定RAGFlow账户\n"
                "/unlink - 解除绑定\n\n"
                "*代理*\n"
                "/agents - 列出可用代理\n"
                "/select `<id>` - 选择代理\n"
                "/current - 显示当前代理\n\n"
                "*对话*\n"
                "/new - 开始新对话\n"
                "/clear - 清除对话历史\n\n"
                "*其他*\n"
                "/help - 显示帮助",
    }
}


def get_message(key: str, language: str = "en") -> str:
    """
    Get localized error message.
    
    Args:
        key: Message key
        language: Language code (en, zh)
    
    Returns:
        Localized message string
    """
    lang = language if language in ERROR_MESSAGES else "en"
    messages = ERROR_MESSAGES.get(lang, ERROR_MESSAGES["en"])
    return messages.get(key, messages.get(key, f"Unknown message: {key}"))


def escape_markdown(text: str) -> str:
    """
    Escape special characters for Telegram Markdown.
    
    Args:
        text: Input text
    
    Returns:
        Escaped text safe for Markdown
    """
    # Characters that need escaping in Markdown
    special_chars = ['_', '*', '[', ']', '(', ')', '~', '`', '>', '#', '+', '-', '=', '|', '{', '}', '.', '!']
    
    for char in special_chars:
        text = text.replace(char, f'\\{char}')
    
    return text


def escape_markdown_v2(text: str) -> str:
    """
    Escape special characters for Telegram MarkdownV2.
    
    Args:
        text: Input text
    
    Returns:
        Escaped text safe for MarkdownV2
    """
    # MarkdownV2 requires escaping more characters
    special_chars = [
        '_', '*', '[', ']', '(', ')', '~', '`', '>', '#', 
        '+', '-', '=', '|', '{', '}', '.', '!'
    ]
    
    for char in special_chars:
        text = text.replace(char, f'\\{char}')
    
    return text


def format_agent_response(response_text: str, reference: Optional[dict] = None) -> str:
    """
    Format agent response for Telegram.
    
    Handles:
    - Code blocks
    - Citations/references
    - Long text truncation
    
    Args:
        response_text: Agent response text
        reference: Optional reference/citation data
    
    Returns:
        Formatted text for Telegram
    """
    formatted = response_text
    
    # Convert HTML-style code blocks to Telegram markdown
    formatted = re.sub(r'<code>(.*?)</code>', r'`\1`', formatted, flags=re.DOTALL)
    formatted = re.sub(r'<pre>(.*?)</pre>', r'```\n\1\n```', formatted, flags=re.DOTALL)
    
    # Handle thinking tags (hide them or format differently)
    formatted = re.sub(r'<think>.*?</think>', '', formatted, flags=re.DOTALL)
    
    # Add references if available
    if reference and isinstance(reference, dict):
        chunks = reference.get("chunks", [])
        doc_aggs = reference.get("doc_aggs", [])
        
        if chunks or doc_aggs:
            formatted += "\n\n📚 *References:*\n"
            
            # Add document references
            seen_docs = set()
            for i, chunk in enumerate(chunks[:5], 1):  # Limit to 5 references
                doc_name = chunk.get("doc_name") or chunk.get("docnm_kwd", "Unknown")
                if doc_name not in seen_docs:
                    seen_docs.add(doc_name)
                    formatted += f"{i}. {doc_name}\n"
    
    return formatted


def format_agent_list(agents: list, current_agent_id: Optional[str] = None) -> tuple[str, dict]:
    """
    Format agent list with inline keyboard.
    
    Args:
        agents: List of agent dictionaries with id and title
        current_agent_id: Currently selected agent ID
    
    Returns:
        (message_text, inline_keyboard)
    """
    if not agents:
        return get_message("no_agents_available"), None
    
    text = "🤖 *Available Agents:*\n\n"
    
    buttons = []
    for i, agent in enumerate(agents, 1):
        agent_id = agent.get("id", "")
        title = agent.get("title", "Untitled")
        
        # Mark current agent
        marker = "✅ " if agent_id == current_agent_id else ""
        text += f"{i}. {marker}*{title}*\n   `{agent_id[:8]}...`\n\n"
        
        # Create inline button
        buttons.append([{
            "text": f"{'✅ ' if agent_id == current_agent_id else ''}{title}",
            "callback_data": f"select_agent:{agent_id}"
        }])
    
    text += "\n👆 Tap an agent to select it."
    
    keyboard = {
        "inline_keyboard": buttons
    }
    
    return text, keyboard


def format_current_agent(agent_title: Optional[str], agent_id: Optional[str]) -> str:
    """
    Format current agent info.
    
    Args:
        agent_title: Agent title
        agent_id: Agent ID
    
    Returns:
        Formatted message
    """
    if not agent_id:
        return "🤖 No agent currently selected.\n\nUse /agents to see available agents."
    
    return f"🤖 *Current Agent:*\n\n*{agent_title or 'Untitled'}*\n`{agent_id}`\n\nSend a message to start chatting!"


def parse_command(text: str) -> tuple[Optional[str], Optional[str]]:
    """
    Parse command and argument from message text.
    
    Args:
        text: Message text
    
    Returns:
        (command, argument) or (None, None) if not a command
    """
    if not text or not text.startswith('/'):
        return None, None
    
    parts = text.split(maxsplit=1)
    command = parts[0].lower()
    
    # Remove @bot_username if present
    if '@' in command:
        command = command.split('@')[0]
    
    argument = parts[1].strip() if len(parts) > 1 else None
    
    return command, argument


def truncate_text(text: str, max_length: int = 4096, suffix: str = "...") -> str:
    """
    Truncate text to max length while preserving word boundaries.
    
    Args:
        text: Input text
        max_length: Maximum length
        suffix: Suffix to add when truncated
    
    Returns:
        Truncated text
    """
    if len(text) <= max_length:
        return text
    
    # Find last space before max_length
    truncate_at = max_length - len(suffix)
    last_space = text.rfind(' ', 0, truncate_at)
    
    if last_space > 0:
        return text[:last_space] + suffix
    else:
        return text[:truncate_at] + suffix


def is_private_chat(update: dict) -> bool:
    """
    Check if the update is from a private chat.
    
    Args:
        update: Telegram update object
    
    Returns:
        True if private chat
    """
    message = update.get("message") or update.get("callback_query", {}).get("message", {})
    chat = message.get("chat", {})
    return chat.get("type") == "private"

