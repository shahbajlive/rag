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
Async Telegram Bot API Client.
"""
import logging
from typing import Optional, Any

import aiohttp

from common import settings


class TelegramClient:
    """Async client for Telegram Bot API."""
    
    BASE_URL = "https://api.telegram.org/bot{token}/{method}"
    MAX_MESSAGE_LENGTH = 4096
    
    def __init__(self, token: Optional[str] = None):
        """
        Initialize Telegram client.
        
        Args:
            token: Bot token. If not provided, uses TELEGRAM_BOT_TOKEN from settings.
        """
        self.token = token or getattr(settings, 'TELEGRAM_BOT_TOKEN', None)
        if not self.token:
            raise ValueError("TELEGRAM_BOT_TOKEN not configured")
    
    def _get_url(self, method: str) -> str:
        """Get full API URL for a method."""
        return self.BASE_URL.format(token=self.token, method=method)
    
    async def _request(
        self,
        method: str,
        data: Optional[dict] = None,
        files: Optional[dict] = None
    ) -> dict:
        """
        Make API request to Telegram.
        
        Args:
            method: API method name
            data: Request data
            files: Files to upload
        
        Returns:
            API response as dict
        """
        url = self._get_url(method)
        
        try:
            async with aiohttp.ClientSession() as session:
                if files:
                    # Multipart form data for file uploads
                    form = aiohttp.FormData()
                    if data:
                        for key, value in data.items():
                            form.add_field(key, str(value))
                    for key, file_data in files.items():
                        form.add_field(key, file_data)
                    async with session.post(url, data=form) as response:
                        return await response.json()
                else:
                    async with session.post(url, json=data) as response:
                        return await response.json()
        except Exception as e:
            logging.exception(f"Telegram API error: {e}")
            return {"ok": False, "description": str(e)}
    
    async def send_message(
        self,
        chat_id: int,
        text: str,
        parse_mode: str = "Markdown",
        reply_markup: Optional[dict] = None,
        reply_to_message_id: Optional[int] = None
    ) -> dict:
        """
        Send text message to a chat.
        
        Args:
            chat_id: Target chat ID
            text: Message text
            parse_mode: Parse mode (Markdown, HTML, MarkdownV2)
            reply_markup: Optional inline keyboard or reply keyboard
            reply_to_message_id: Optional message ID to reply to
        
        Returns:
            API response
        """
        # Split long messages
        if len(text) > self.MAX_MESSAGE_LENGTH:
            return await self._send_long_message(
                chat_id, text, parse_mode, reply_markup, reply_to_message_id
            )
        
        data = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": parse_mode
        }
        
        if reply_markup:
            data["reply_markup"] = reply_markup
        if reply_to_message_id:
            data["reply_to_message_id"] = reply_to_message_id
        
        result = await self._request("sendMessage", data)
        
        # Retry without parse_mode if markdown parsing fails
        if not result.get("ok") and "parse" in result.get("description", "").lower():
            data["parse_mode"] = None
            data.pop("parse_mode", None)
            result = await self._request("sendMessage", data)
        
        return result
    
    async def _send_long_message(
        self,
        chat_id: int,
        text: str,
        parse_mode: str,
        reply_markup: Optional[dict],
        reply_to_message_id: Optional[int]
    ) -> dict:
        """Send a message that exceeds the max length by splitting it."""
        results = []
        
        # Split at paragraph boundaries if possible
        chunks = self._split_text(text, self.MAX_MESSAGE_LENGTH)
        
        for i, chunk in enumerate(chunks):
            data = {
                "chat_id": chat_id,
                "text": chunk,
                "parse_mode": parse_mode
            }
            
            # Only add reply_markup to the last message
            if i == len(chunks) - 1 and reply_markup:
                data["reply_markup"] = reply_markup
            
            # Only reply to original message for first chunk
            if i == 0 and reply_to_message_id:
                data["reply_to_message_id"] = reply_to_message_id
            
            result = await self._request("sendMessage", data)
            results.append(result)
        
        return results[-1] if results else {"ok": False}
    
    def _split_text(self, text: str, max_length: int) -> list[str]:
        """Split text into chunks at natural boundaries."""
        if len(text) <= max_length:
            return [text]
        
        chunks = []
        current_chunk = ""
        
        # Try to split at paragraphs first
        paragraphs = text.split("\n\n")
        
        for para in paragraphs:
            if len(current_chunk) + len(para) + 2 <= max_length:
                if current_chunk:
                    current_chunk += "\n\n"
                current_chunk += para
            else:
                if current_chunk:
                    chunks.append(current_chunk)
                
                # Handle paragraphs longer than max_length
                if len(para) > max_length:
                    sentences = para.replace(". ", ".\n").split("\n")
                    current_chunk = ""
                    for sentence in sentences:
                        if len(current_chunk) + len(sentence) + 1 <= max_length:
                            if current_chunk:
                                current_chunk += " "
                            current_chunk += sentence
                        else:
                            if current_chunk:
                                chunks.append(current_chunk)
                            # Force split very long sentences
                            while len(sentence) > max_length:
                                chunks.append(sentence[:max_length])
                                sentence = sentence[max_length:]
                            current_chunk = sentence
                else:
                    current_chunk = para
        
        if current_chunk:
            chunks.append(current_chunk)
        
        return chunks
    
    async def send_chat_action(self, chat_id: int, action: str = "typing") -> dict:
        """
        Send chat action (typing indicator, etc.).
        
        Args:
            chat_id: Target chat ID
            action: Action type (typing, upload_photo, upload_document, etc.)
        
        Returns:
            API response
        """
        return await self._request("sendChatAction", {
            "chat_id": chat_id,
            "action": action
        })
    
    async def send_photo(
        self,
        chat_id: int,
        photo: Any,
        caption: Optional[str] = None,
        parse_mode: str = "Markdown"
    ) -> dict:
        """
        Send photo to a chat.
        
        Args:
            chat_id: Target chat ID
            photo: Photo file or URL
            caption: Optional caption
            parse_mode: Parse mode for caption
        
        Returns:
            API response
        """
        data = {"chat_id": chat_id}
        if caption:
            data["caption"] = caption[:1024]  # Telegram caption limit
            data["parse_mode"] = parse_mode
        
        if isinstance(photo, str) and (photo.startswith("http://") or photo.startswith("https://")):
            data["photo"] = photo
            return await self._request("sendPhoto", data)
        else:
            return await self._request("sendPhoto", data, files={"photo": photo})
    
    async def send_document(
        self,
        chat_id: int,
        document: Any,
        caption: Optional[str] = None,
        filename: Optional[str] = None
    ) -> dict:
        """
        Send document to a chat.
        
        Args:
            chat_id: Target chat ID
            document: Document file or URL
            caption: Optional caption
            filename: Optional filename
        
        Returns:
            API response
        """
        data = {"chat_id": chat_id}
        if caption:
            data["caption"] = caption[:1024]
        
        if isinstance(document, str) and document.startswith("http"):
            data["document"] = document
            return await self._request("sendDocument", data)
        else:
            return await self._request("sendDocument", data, files={"document": document})
    
    async def answer_callback_query(
        self,
        callback_query_id: str,
        text: Optional[str] = None,
        show_alert: bool = False
    ) -> dict:
        """
        Answer a callback query from inline keyboard.
        
        Args:
            callback_query_id: Callback query ID
            text: Optional notification text
            show_alert: Show as alert instead of notification
        
        Returns:
            API response
        """
        data = {"callback_query_id": callback_query_id}
        if text:
            data["text"] = text[:200]  # Telegram limit
        data["show_alert"] = show_alert
        
        return await self._request("answerCallbackQuery", data)
    
    async def edit_message_text(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        parse_mode: str = "Markdown",
        reply_markup: Optional[dict] = None
    ) -> dict:
        """
        Edit an existing message.
        
        Args:
            chat_id: Chat ID
            message_id: Message ID to edit
            text: New text
            parse_mode: Parse mode
            reply_markup: Optional new inline keyboard
        
        Returns:
            API response
        """
        data = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text[:self.MAX_MESSAGE_LENGTH],
            "parse_mode": parse_mode
        }
        
        if reply_markup:
            data["reply_markup"] = reply_markup
        
        return await self._request("editMessageText", data)
    
    async def delete_message(self, chat_id: int, message_id: int) -> dict:
        """
        Delete a message.
        
        Args:
            chat_id: Chat ID
            message_id: Message ID to delete
        
        Returns:
            API response
        """
        return await self._request("deleteMessage", {
            "chat_id": chat_id,
            "message_id": message_id
        })
    
    async def get_file(self, file_id: str) -> dict:
        """
        Get file info for downloading.
        
        Args:
            file_id: Telegram file ID
        
        Returns:
            API response with file_path
        """
        return await self._request("getFile", {"file_id": file_id})
    
    async def download_file(self, file_path: str) -> bytes:
        """
        Download a file from Telegram servers.
        
        Args:
            file_path: File path from getFile response
        
        Returns:
            File content as bytes
        """
        url = f"https://api.telegram.org/file/bot{self.token}/{file_path}"
        
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as response:
                return await response.read()
    
    async def set_webhook(
        self,
        url: str,
        secret_token: Optional[str] = None,
        max_connections: int = 40
    ) -> dict:
        """
        Set webhook URL for receiving updates.
        
        Args:
            url: Webhook URL
            secret_token: Optional secret token for verification
            max_connections: Max simultaneous connections
        
        Returns:
            API response
        """
        data = {
            "url": url,
            "max_connections": max_connections,
            "allowed_updates": ["message", "callback_query", "inline_query"]
        }
        
        if secret_token:
            data["secret_token"] = secret_token
        
        return await self._request("setWebhook", data)
    
    async def delete_webhook(self, drop_pending_updates: bool = False) -> dict:
        """
        Delete webhook.
        
        Args:
            drop_pending_updates: Whether to drop pending updates
        
        Returns:
            API response
        """
        return await self._request("deleteWebhook", {
            "drop_pending_updates": drop_pending_updates
        })
    
    async def get_webhook_info(self) -> dict:
        """
        Get current webhook info.
        
        Returns:
            API response with webhook info
        """
        return await self._request("getWebhookInfo")


# Singleton instance
_client: Optional[TelegramClient] = None


def get_telegram_client() -> TelegramClient:
    """Get or create the singleton Telegram client instance."""
    global _client
    if _client is None:
        _client = TelegramClient()
    return _client

