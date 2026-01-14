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
Telegram Service for managing Telegram users and conversation sessions.
"""
import logging
from datetime import datetime
from typing import Optional

from api.db.db_models import DB, TelegramUser, TelegramSession, APIToken
from api.db.services.common_service import CommonService
from api.db.services.canvas_service import UserCanvasService
from common.misc_utils import get_uuid


class TelegramUserService(CommonService):
    """Service for managing Telegram user mappings."""
    model = TelegramUser

    @classmethod
    @DB.connection_context()
    def get_or_create_user(
        cls,
        telegram_user_id: int,
        telegram_username: Optional[str] = None,
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
        language_code: str = "en"
    ) -> tuple[TelegramUser, bool]:
        """
        Get existing Telegram user or create new one.
        
        Args:
            telegram_user_id: Telegram user ID
            telegram_username: Telegram username
            first_name: User's first name
            last_name: User's last name
            language_code: Language code (e.g., 'en', 'zh')
        
        Returns:
            (TelegramUser, is_new: bool)
        """
        user = cls.model.get_or_none(cls.model.telegram_user_id == telegram_user_id)
        
        if user:
            # Update user info if changed
            update_needed = False
            if telegram_username and user.telegram_username != telegram_username:
                user.telegram_username = telegram_username
                update_needed = True
            if first_name and user.first_name != first_name:
                user.first_name = first_name
                update_needed = True
            if last_name and user.last_name != last_name:
                user.last_name = last_name
                update_needed = True
            if language_code and user.language_code != language_code:
                user.language_code = language_code
                update_needed = True
            if update_needed:
                user.save()
            return user, False
        
        # Create new user (unlinked by default)
        new_user = cls.model(
            telegram_user_id=telegram_user_id,
            ragflow_user_id=None,  # Will be set when linked
            telegram_username=telegram_username,
            first_name=first_name,
            last_name=last_name,
            language_code=language_code,
            default_agent_id=None,
            is_linked=False
        )
        new_user.save(force_insert=True)
        
        return new_user, True

    @classmethod
    @DB.connection_context()
    def get_by_telegram_id(cls, telegram_user_id: int) -> Optional[TelegramUser]:
        """Get Telegram user by Telegram ID."""
        return cls.model.get_or_none(cls.model.telegram_user_id == telegram_user_id)

    @classmethod
    @DB.connection_context()
    def link_account(cls, telegram_user_id: int, api_key: str) -> tuple[bool, str]:
        """
        Link Telegram account to RAGFlow using API key.
        
        Args:
            telegram_user_id: Telegram user ID
            api_key: RAGFlow API key
        
        Returns:
            (success: bool, message: str)
        """
        # Validate API key
        objs = APIToken.query(token=api_key)
        if not objs:
            return False, "Invalid API key"
        
        tenant_id = objs[0].tenant_id
        
        # Get or create Telegram user
        user = cls.model.get_or_none(cls.model.telegram_user_id == telegram_user_id)
        if not user:
            return False, "Telegram user not found. Please send a message first."
        
        # Link the account
        user.ragflow_user_id = tenant_id
        user.is_linked = True
        user.save()
        
        logging.info(f"Linked Telegram user {telegram_user_id} to RAGFlow tenant {tenant_id}")
        return True, f"Account linked successfully!"

    @classmethod
    @DB.connection_context()
    def unlink_account(cls, telegram_user_id: int) -> tuple[bool, str]:
        """
        Unlink Telegram account from RAGFlow.
        
        Args:
            telegram_user_id: Telegram user ID
        
        Returns:
            (success: bool, message: str)
        """
        user = cls.model.get_or_none(cls.model.telegram_user_id == telegram_user_id)
        if not user:
            return False, "User not found"
        
        if not user.is_linked:
            return False, "Account is not linked"
        
        user.ragflow_user_id = None
        user.is_linked = False
        user.default_agent_id = None
        user.save()
        
        # Archive all sessions
        TelegramSessionService.archive_all_sessions(telegram_user_id)
        
        logging.info(f"Unlinked Telegram user {telegram_user_id}")
        return True, "Account unlinked successfully"

    @classmethod
    @DB.connection_context()
    def set_default_agent(cls, telegram_user_id: int, agent_id: str) -> tuple[bool, str]:
        """
        Set default agent for a Telegram user.
        
        Args:
            telegram_user_id: Telegram user ID
            agent_id: Agent/canvas ID
        
        Returns:
            (success: bool, message: str)
        """
        user = cls.model.get_or_none(cls.model.telegram_user_id == telegram_user_id)
        if not user:
            return False, "User not found"
        
        if not user.is_linked:
            return False, "Please link your account first"
        
        # Verify agent exists and user has access
        canvas = UserCanvasService.query(id=agent_id, user_id=user.ragflow_user_id)
        if not canvas:
            return False, "Agent not found or access denied"
        
        user.default_agent_id = agent_id
        user.save()
        
        return True, f"Default agent set to: {canvas[0].title}"

    @classmethod
    @DB.connection_context()
    def get_user_agents(cls, telegram_user_id: int) -> list:
        """
        Get list of agents available to a Telegram user.
        
        Args:
            telegram_user_id: Telegram user ID
        
        Returns:
            List of agent dictionaries with id and title
        """
        user = cls.model.get_or_none(cls.model.telegram_user_id == telegram_user_id)
        if not user or not user.is_linked:
            return []
        
        agents = UserCanvasService.get_list(
            tenant_id=user.ragflow_user_id,
            page_number=1,
            items_per_page=50,
            orderby="update_time",
            desc=True,
            id=None,
            title=None
        )
        
        return [{"id": a["id"], "title": a["title"]} for a in agents]


class TelegramSessionService(CommonService):
    """Service for managing Telegram conversation sessions."""
    model = TelegramSession

    @classmethod
    @DB.connection_context()
    def get_or_create_session(
        cls,
        telegram_user_id: int,
        chat_id: int,
        agent_id: Optional[str] = None
    ) -> TelegramSession:
        """
        Get or create a conversation session for Telegram user.
        
        Args:
            telegram_user_id: Telegram user ID
            chat_id: Telegram chat ID
            agent_id: Agent/canvas ID (optional)
        
        Returns:
            TelegramSession
        """
        # Find existing active session for this user and agent
        query = cls.model.select().where(
            cls.model.telegram_user_id == telegram_user_id,
            cls.model.chat_id == chat_id,
            cls.model.state == "active"
        )
        
        if agent_id:
            query = query.where(cls.model.agent_id == agent_id)
        
        session = query.first()
        
        if session:
            return session
        
        # Create new session
        new_session = cls.model(
            id=get_uuid(),
            telegram_user_id=telegram_user_id,
            chat_id=chat_id,
            agent_id=agent_id,
            api_session_id=None,  # Will be set on first agent call
            state="active",
            message_count=0
        )
        new_session.save(force_insert=True)
        
        return new_session

    @classmethod
    @DB.connection_context()
    def get_active_session(
        cls,
        telegram_user_id: int,
        chat_id: int
    ) -> Optional[TelegramSession]:
        """
        Get active session for a Telegram user in a specific chat.
        
        Args:
            telegram_user_id: Telegram user ID
            chat_id: Telegram chat ID
        
        Returns:
            TelegramSession or None
        """
        return cls.model.select().where(
            cls.model.telegram_user_id == telegram_user_id,
            cls.model.chat_id == chat_id,
            cls.model.state == "active"
        ).first()

    @classmethod
    @DB.connection_context()
    def update_session(
        cls,
        session_id: str,
        api_session_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        increment_message: bool = False
    ) -> bool:
        """
        Update session with new data.
        
        Args:
            session_id: Session ID
            api_session_id: RAGFlow API session ID
            agent_id: Agent ID
            increment_message: Whether to increment message count
        
        Returns:
            success: bool
        """
        session = cls.model.get_or_none(cls.model.id == session_id)
        if not session:
            return False
        
        if api_session_id:
            session.api_session_id = api_session_id
        if agent_id:
            session.agent_id = agent_id
        if increment_message:
            session.message_count += 1
        
        session.save()
        return True

    @classmethod
    @DB.connection_context()
    def archive_session(cls, session_id: str) -> bool:
        """Archive a session."""
        session = cls.model.get_or_none(cls.model.id == session_id)
        if not session:
            return False
        
        session.state = "archived"
        session.save()
        return True

    @classmethod
    @DB.connection_context()
    def archive_all_sessions(cls, telegram_user_id: int) -> int:
        """
        Archive all active sessions for a Telegram user.
        
        Args:
            telegram_user_id: Telegram user ID
        
        Returns:
            Number of sessions archived
        """
        count = cls.model.update(state="archived").where(
            cls.model.telegram_user_id == telegram_user_id,
            cls.model.state == "active"
        ).execute()
        return count

    @classmethod
    @DB.connection_context()
    def start_new_session(
        cls,
        telegram_user_id: int,
        chat_id: int,
        agent_id: Optional[str] = None
    ) -> TelegramSession:
        """
        Start a new session, archiving any existing active session.
        
        Args:
            telegram_user_id: Telegram user ID
            chat_id: Telegram chat ID
            agent_id: Agent/canvas ID
        
        Returns:
            New TelegramSession
        """
        # Archive existing sessions in this chat
        cls.model.update(state="archived").where(
            cls.model.telegram_user_id == telegram_user_id,
            cls.model.chat_id == chat_id,
            cls.model.state == "active"
        ).execute()
        
        # Create new session
        return cls.get_or_create_session(telegram_user_id, chat_id, agent_id)

