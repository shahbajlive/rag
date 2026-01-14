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
Telegram Bot Webhook Handler.

This module handles incoming Telegram updates and routes them to the appropriate
handlers for bot commands and agent conversations.
"""
import asyncio
import json
import logging
from typing import Optional

from quart import request

from api.db.services.telegram_service import TelegramUserService, TelegramSessionService
from api.db.services.canvas_service import completion as agent_completion, UserCanvasService
from api.utils.api_utils import get_json_result, get_error_data_result, get_request_json
from api.utils.telegram_client import get_telegram_client, TelegramClient
from api.utils.telegram_utils import (
    get_message, format_agent_response, format_agent_list,
    format_current_agent, parse_command
)
from common import settings


# Telegram webhook secret for verification
WEBHOOK_SECRET = getattr(settings, 'TELEGRAM_WEBHOOK_SECRET', None)


@manager.route('/webhook', methods=['POST'])  # noqa: F821
async def telegram_webhook():
    """
    Handle Telegram webhook requests.
    
    Telegram sends updates to this endpoint for all bot interactions.
    """
    try:
        # Verify webhook secret if configured
        if WEBHOOK_SECRET:
            secret_header = request.headers.get('X-Telegram-Bot-Api-Secret-Token')
            if secret_header != WEBHOOK_SECRET:
                logging.warning("Invalid Telegram webhook secret")
                return get_error_data_result(message="Unauthorized"), 401
        
        # Parse Telegram update
        update = await get_request_json()
        
        if not update:
            return get_json_result(data=True)
        
        # Route to appropriate handler
        if "message" in update:
            await handle_message(update["message"])
        elif "callback_query" in update:
            await handle_callback_query(update["callback_query"])
        
        # Always return success to Telegram
        return get_json_result(data=True)
    
    except Exception as e:
        logging.exception(f"Telegram webhook error: {e}")
        # Return success to avoid Telegram retries
        return get_json_result(data=True)


@manager.route('/health', methods=['GET'])  # noqa: F821
async def telegram_health():
    """Health check endpoint for Telegram bot."""
    bot_token = getattr(settings, 'TELEGRAM_BOT_TOKEN', None)
    
    return get_json_result(data={
        "status": "ok",
        "bot_configured": bool(bot_token),
        "webhook_secret_configured": bool(WEBHOOK_SECRET)
    })


async def handle_message(message: dict):
    """
    Handle incoming Telegram message.
    
    Routes to command handlers or agent conversation.
    """
    # Extract message data
    telegram_user_id = message["from"]["id"]
    chat_id = message["chat"]["id"]
    text = message.get("text", "")
    
    # Get user info
    from_user = message["from"]
    language_code = from_user.get("language_code", "en")
    
    # Get or create Telegram user
    telegram_user, is_new = TelegramUserService.get_or_create_user(
        telegram_user_id=telegram_user_id,
        telegram_username=from_user.get("username"),
        first_name=from_user.get("first_name"),
        last_name=from_user.get("last_name"),
        language_code=language_code
    )
    
    # Get Telegram client
    client = get_telegram_client()
    
    # Check if it's a command
    command, argument = parse_command(text)
    
    if command:
        await handle_command(
            client=client,
            command=command,
            argument=argument,
            telegram_user=telegram_user,
            chat_id=chat_id,
            message=message
        )
    else:
        # Regular message - send to agent
        await handle_agent_message(
            client=client,
            telegram_user=telegram_user,
            chat_id=chat_id,
            text=text,
            message=message
        )


async def handle_command(
    client: TelegramClient,
    command: str,
    argument: Optional[str],
    telegram_user,
    chat_id: int,
    message: dict
):
    """Handle bot commands."""
    language = telegram_user.language_code or "en"
    
    if command == "/start":
        await client.send_message(chat_id, get_message("welcome", language))
    
    elif command == "/help":
        await client.send_message(chat_id, get_message("help", language))
    
    elif command == "/link":
        if not argument:
            await client.send_message(
                chat_id, 
                "Please provide your API key:\n`/link <api_key>`",
                parse_mode="Markdown"
            )
            return
        
        if telegram_user.is_linked:
            await client.send_message(chat_id, get_message("already_linked", language))
            return
        
        success, msg = TelegramUserService.link_account(
            telegram_user.telegram_user_id, 
            argument.strip()
        )
        
        if success:
            await client.send_message(chat_id, get_message("link_success", language))
        else:
            await client.send_message(chat_id, get_message("invalid_api_key", language))
    
    elif command == "/unlink":
        if not telegram_user.is_linked:
            await client.send_message(chat_id, get_message("not_linked", language))
            return
        
        success, msg = TelegramUserService.unlink_account(telegram_user.telegram_user_id)
        await client.send_message(chat_id, get_message("unlink_success", language))
    
    elif command == "/agents":
        if not telegram_user.is_linked:
            await client.send_message(chat_id, get_message("not_linked", language))
            return
        
        agents = TelegramUserService.get_user_agents(telegram_user.telegram_user_id)
        text, keyboard = format_agent_list(agents, telegram_user.default_agent_id)
        
        await client.send_message(chat_id, text, reply_markup=keyboard)
    
    elif command == "/select":
        if not telegram_user.is_linked:
            await client.send_message(chat_id, get_message("not_linked", language))
            return
        
        if not argument:
            await client.send_message(
                chat_id,
                "Please provide agent ID:\n`/select <agent_id>`\n\nUse /agents to see available agents.",
                parse_mode="Markdown"
            )
            return
        
        success, msg = TelegramUserService.set_default_agent(
            telegram_user.telegram_user_id,
            argument.strip()
        )
        
        if success:
            # Start new session with selected agent
            TelegramSessionService.start_new_session(
                telegram_user.telegram_user_id,
                chat_id,
                argument.strip()
            )
            await client.send_message(chat_id, f"✅ {msg}\n\nSend a message to start chatting!")
        else:
            await client.send_message(chat_id, get_message("agent_not_found", language))
    
    elif command == "/current":
        if not telegram_user.is_linked:
            await client.send_message(chat_id, get_message("not_linked", language))
            return
        
        # Get current agent info
        agent_id = telegram_user.default_agent_id
        agent_title = None
        
        if agent_id:
            canvas = UserCanvasService.query(id=agent_id)
            if canvas:
                agent_title = canvas[0].title
        
        await client.send_message(
            chat_id,
            format_current_agent(agent_title, agent_id)
        )
    
    elif command == "/new":
        if not telegram_user.is_linked:
            await client.send_message(chat_id, get_message("not_linked", language))
            return
        
        # Start new session
        TelegramSessionService.start_new_session(
            telegram_user.telegram_user_id,
            chat_id,
            telegram_user.default_agent_id
        )
        await client.send_message(chat_id, get_message("session_cleared", language))
    
    elif command == "/clear":
        if not telegram_user.is_linked:
            await client.send_message(chat_id, get_message("not_linked", language))
            return
        
        # Archive current session and start new
        TelegramSessionService.start_new_session(
            telegram_user.telegram_user_id,
            chat_id,
            telegram_user.default_agent_id
        )
        await client.send_message(chat_id, get_message("session_cleared", language))
    
    else:
        # Unknown command
        await client.send_message(
            chat_id,
            f"Unknown command: {command}\n\nUse /help to see available commands."
        )


async def handle_agent_message(
    client: TelegramClient,
    telegram_user,
    chat_id: int,
    text: str,
    message: dict
):
    """Handle regular message by sending to agent."""
    language = telegram_user.language_code or "en"
    
    # Check if account is linked
    if not telegram_user.is_linked:
        await client.send_message(chat_id, get_message("not_linked", language))
        return
    
    # Get agent ID
    agent_id = telegram_user.default_agent_id
    if not agent_id:
        await client.send_message(chat_id, get_message("no_agent", language))
        return
    
    # Get or create session
    session = TelegramSessionService.get_or_create_session(
        telegram_user.telegram_user_id,
        chat_id,
        agent_id
    )
    
    # Send typing indicator
    await client.send_chat_action(chat_id, "typing")
    
    # Execute agent
    try:
        full_response = ""
        reference = {}
        
        # Keep sending typing indicator during long operations
        typing_task = asyncio.create_task(
            keep_typing(client, chat_id)
        )
        
        try:
            async for answer in agent_completion(
                tenant_id=telegram_user.ragflow_user_id,
                agent_id=agent_id,
                session_id=session.api_session_id,
                query=text,
                user_id=str(telegram_user.telegram_user_id)
            ):
                if isinstance(answer, str):
                    try:
                        # Parse SSE data
                        ans = json.loads(answer[5:])  # Remove "data:" prefix
                        
                        # Update session with API session ID on first response
                        if ans.get("session_id") and not session.api_session_id:
                            TelegramSessionService.update_session(
                                session.id,
                                api_session_id=ans["session_id"]
                            )
                        
                        # Collect response content
                        if ans.get("event") == "message":
                            content = ans.get("data", {}).get("content", "")
                            # Skip thinking tags
                            if not ans.get("data", {}).get("start_to_think") and \
                               not ans.get("data", {}).get("end_to_think"):
                                full_response += content
                        
                        # Collect reference data
                        if ans.get("data", {}).get("reference"):
                            reference.update(ans["data"]["reference"])
                    
                    except (json.JSONDecodeError, IndexError):
                        continue
        
        finally:
            # Stop typing indicator
            typing_task.cancel()
            try:
                await typing_task
            except asyncio.CancelledError:
                pass
        
        # Update message count
        TelegramSessionService.update_session(session.id, increment_message=True)
        
        # Format and send response
        if full_response:
            formatted_response = format_agent_response(full_response, reference)
            await client.send_message(
                chat_id,
                formatted_response,
                reply_to_message_id=message.get("message_id")
            )
        else:
            await client.send_message(
                chat_id,
                get_message("agent_error", language),
                reply_to_message_id=message.get("message_id")
            )
    
    except Exception as e:
        logging.exception(f"Agent execution error: {e}")
        await client.send_message(
            chat_id,
            get_message("agent_error", language),
            reply_to_message_id=message.get("message_id")
        )


async def keep_typing(client: TelegramClient, chat_id: int, interval: int = 4):
    """Keep sending typing indicator until cancelled."""
    try:
        while True:
            await client.send_chat_action(chat_id, "typing")
            await asyncio.sleep(interval)
    except asyncio.CancelledError:
        pass


async def handle_callback_query(callback_query: dict):
    """Handle callback query from inline keyboard."""
    callback_id = callback_query["id"]
    data = callback_query.get("data", "")
    message = callback_query.get("message", {})
    chat_id = message.get("chat", {}).get("id")
    from_user = callback_query.get("from", {})
    telegram_user_id = from_user.get("id")
    
    client = get_telegram_client()
    
    # Get telegram user
    telegram_user = TelegramUserService.get_by_telegram_id(telegram_user_id)
    if not telegram_user:
        await client.answer_callback_query(callback_id, "Please send a message first")
        return
    
    language = telegram_user.language_code or "en"
    
    # Parse callback data
    if data.startswith("select_agent:"):
        agent_id = data.split(":", 1)[1]
        
        success, msg = TelegramUserService.set_default_agent(
            telegram_user_id,
            agent_id
        )
        
        if success:
            # Start new session
            TelegramSessionService.start_new_session(
                telegram_user_id,
                chat_id,
                agent_id
            )
            
            await client.answer_callback_query(callback_id, "Agent selected!")
            
            # Update the message with new selection
            agents = TelegramUserService.get_user_agents(telegram_user_id)
            text, keyboard = format_agent_list(agents, agent_id)
            
            await client.edit_message_text(
                chat_id=chat_id,
                message_id=message.get("message_id"),
                text=text,
                reply_markup=keyboard
            )
        else:
            await client.answer_callback_query(
                callback_id, 
                get_message("agent_not_found", language),
                show_alert=True
            )
    else:
        await client.answer_callback_query(callback_id, "Unknown action")

