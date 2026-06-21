"""予定リマインダー Discord Bot のエントリポイント。

環境変数:
  DISCORD_TOKEN  Bot トークン（必須）
  DATA_FILE      予定 JSON の保存先（既定: data/schedules.json）
"""

from __future__ import annotations

import logging
import os
import sys

import discord
from discord import app_commands

from commands import setup_commands
from scheduler import create_notifier
from storage import ScheduleStore

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("takabot")


class ReminderBot(discord.Client):
    def __init__(self) -> None:
        # メッセージ内容 Intent は不要（スラッシュコマンドのみ）
        intents = discord.Intents.default()
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)
        self.store = ScheduleStore()
        self.notifier = create_notifier(self, self.store)

    async def setup_hook(self) -> None:
        setup_commands(self.tree, self.store)
        synced = await self.tree.sync()
        logger.info("スラッシュコマンドを同期しました (%d 件)", len(synced))
        self.notifier.start()

    async def on_ready(self) -> None:
        logger.info("ログインしました: %s (id=%s)", self.user, getattr(self.user, "id", "?"))


def main() -> None:
    token = os.environ.get("DISCORD_TOKEN")
    if not token:
        logger.error("環境変数 DISCORD_TOKEN が設定されていません。")
        sys.exit(1)

    bot = ReminderBot()
    bot.run(token, log_handler=None)


if __name__ == "__main__":
    main()
