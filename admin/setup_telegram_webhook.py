#!/usr/bin/env python3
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
Telegram Webhook Setup CLI Tool.

Usage:
    python -m admin.setup_telegram_webhook set --url https://yourdomain.com/v1/telegram/webhook
    python -m admin.setup_telegram_webhook info
    python -m admin.setup_telegram_webhook delete
    python -m admin.setup_telegram_webhook test

Environment Variables:
    TELEGRAM_BOT_TOKEN: Your Telegram bot token from @BotFather
    TELEGRAM_WEBHOOK_SECRET: Optional secret for webhook verification
"""
import argparse
import asyncio
import os
import sys

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


async def set_webhook(url: str, secret: str = None):
    """Set Telegram webhook URL."""
    from api.utils.telegram_client import TelegramClient
    
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        print("Error: TELEGRAM_BOT_TOKEN environment variable not set")
        sys.exit(1)
    
    client = TelegramClient(token)
    
    print(f"Setting webhook to: {url}")
    if secret:
        print(f"With secret token: {secret[:8]}...")
    
    result = await client.set_webhook(url, secret_token=secret)
    
    if result.get("ok"):
        print("✅ Webhook set successfully!")
        print(f"   URL: {url}")
    else:
        print(f"❌ Failed to set webhook: {result.get('description', 'Unknown error')}")
        sys.exit(1)


async def get_webhook_info():
    """Get current webhook info."""
    from api.utils.telegram_client import TelegramClient
    
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        print("Error: TELEGRAM_BOT_TOKEN environment variable not set")
        sys.exit(1)
    
    client = TelegramClient(token)
    result = await client.get_webhook_info()
    
    if result.get("ok"):
        info = result.get("result", {})
        print("📡 Webhook Info:")
        print(f"   URL: {info.get('url') or '(not set)'}")
        print(f"   Has custom certificate: {info.get('has_custom_certificate', False)}")
        print(f"   Pending update count: {info.get('pending_update_count', 0)}")
        print(f"   Max connections: {info.get('max_connections', 40)}")
        print(f"   Allowed updates: {info.get('allowed_updates', [])}")
        
        if info.get("last_error_date"):
            from datetime import datetime
            last_error = datetime.fromtimestamp(info["last_error_date"])
            print(f"   Last error: {last_error} - {info.get('last_error_message', '')}")
    else:
        print(f"❌ Failed to get webhook info: {result.get('description', 'Unknown error')}")
        sys.exit(1)


async def delete_webhook(drop_pending: bool = False):
    """Delete webhook."""
    from api.utils.telegram_client import TelegramClient
    
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        print("Error: TELEGRAM_BOT_TOKEN environment variable not set")
        sys.exit(1)
    
    client = TelegramClient(token)
    
    print("Deleting webhook...")
    if drop_pending:
        print("(Also dropping pending updates)")
    
    result = await client.delete_webhook(drop_pending_updates=drop_pending)
    
    if result.get("ok"):
        print("✅ Webhook deleted successfully!")
    else:
        print(f"❌ Failed to delete webhook: {result.get('description', 'Unknown error')}")
        sys.exit(1)


async def test_bot():
    """Test bot connection."""
    import aiohttp
    
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        print("Error: TELEGRAM_BOT_TOKEN environment variable not set")
        sys.exit(1)
    
    print("Testing bot connection...")
    
    url = f"https://api.telegram.org/bot{token}/getMe"
    
    async with aiohttp.ClientSession() as session:
        async with session.get(url) as response:
            result = await response.json()
    
    if result.get("ok"):
        bot = result.get("result", {})
        print("✅ Bot connection successful!")
        print(f"   Bot ID: {bot.get('id')}")
        print(f"   Bot Name: {bot.get('first_name')}")
        print(f"   Username: @{bot.get('username')}")
        print(f"   Can join groups: {bot.get('can_join_groups', False)}")
        print(f"   Can read group messages: {bot.get('can_read_all_group_messages', False)}")
        print(f"   Supports inline queries: {bot.get('supports_inline_queries', False)}")
    else:
        print(f"❌ Bot connection failed: {result.get('description', 'Unknown error')}")
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description="Telegram Webhook Setup CLI Tool",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  Set webhook:
    export TELEGRAM_BOT_TOKEN="your_token"
    python -m admin.setup_telegram_webhook set --url https://yourdomain.com/v1/telegram/webhook
    
  Get webhook info:
    python -m admin.setup_telegram_webhook info
    
  Delete webhook:
    python -m admin.setup_telegram_webhook delete
    
  Test bot connection:
    python -m admin.setup_telegram_webhook test
"""
    )
    
    subparsers = parser.add_subparsers(dest="command", help="Command to execute")
    
    # Set webhook command
    set_parser = subparsers.add_parser("set", help="Set webhook URL")
    set_parser.add_argument(
        "--url", "-u",
        required=True,
        help="Webhook URL (e.g., https://yourdomain.com/v1/telegram/webhook)"
    )
    set_parser.add_argument(
        "--secret", "-s",
        default=os.environ.get("TELEGRAM_WEBHOOK_SECRET"),
        help="Secret token for verification (or use TELEGRAM_WEBHOOK_SECRET env var)"
    )
    
    # Info command
    subparsers.add_parser("info", help="Get current webhook info")
    
    # Delete command
    delete_parser = subparsers.add_parser("delete", help="Delete webhook")
    delete_parser.add_argument(
        "--drop-pending",
        action="store_true",
        help="Drop pending updates"
    )
    
    # Test command
    subparsers.add_parser("test", help="Test bot connection")
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        sys.exit(1)
    
    if args.command == "set":
        asyncio.run(set_webhook(args.url, args.secret))
    elif args.command == "info":
        asyncio.run(get_webhook_info())
    elif args.command == "delete":
        asyncio.run(delete_webhook(args.drop_pending))
    elif args.command == "test":
        asyncio.run(test_bot())


if __name__ == "__main__":
    main()

