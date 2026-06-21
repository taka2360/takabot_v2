"""通知判定ロジックと定期チェックループ。

1 分ごとに全予定を走査し、各予定の通知時刻 (JST) に達していれば
残り日数に応じてメンション通知を送る。
- イベントの daily_start_days 日前まで: interval_days 日おきに通知
- それ以降: 毎日通知
同日二重送信は last_notified_date で防止する。
"""

from __future__ import annotations

import datetime as dt
import logging
from typing import Any, Optional
from zoneinfo import ZoneInfo

import discord
from discord.ext import tasks

JST = ZoneInfo("Asia/Tokyo")
logger = logging.getLogger("takabot.scheduler")


def parse_date(value: str) -> dt.date:
    return dt.datetime.strptime(value, "%Y-%m-%d").date()


def days_remaining(event_date: str, today: dt.date) -> int:
    return (parse_date(event_date) - today).days


def should_notify_today(schedule: dict[str, Any], today: dt.date) -> bool:
    """その日が通知対象日かどうか（時刻・二重送信は呼び出し側で判定済み前提）。"""
    remaining = days_remaining(schedule["event_date"], today)
    if remaining < 0:
        return False
    if remaining == 0:
        return True
    daily_start = int(schedule.get("daily_start_days", 7))
    interval = int(schedule.get("interval_days", 3))
    if remaining <= daily_start:
        # 毎日通知フェーズ
        return True
    # 遠い期間: イベント日基準で interval 日おき
    if interval <= 0:
        interval = 1
    return remaining % interval == 0


def build_message(schedule: dict[str, Any], today: dt.date) -> str:
    remaining = days_remaining(schedule["event_date"], today)
    title = schedule.get("title", "(無題)")
    date_str = schedule["event_date"]
    mention = build_mention_prefix(schedule)
    if remaining == 0:
        body = f"📢 **{title}** は **本日** が当日です！（{date_str}）"
    else:
        body = f"⏰ **{title}** まであと **{remaining}日** です。（{date_str}）"
    return f"{mention}{body}" if mention else body


def build_mention_prefix(schedule: dict[str, Any]) -> str:
    if schedule.get("is_dm"):
        return ""  # DM ではメンション不要
    parts: list[str] = []
    if schedule.get("mention_everyone"):
        parts.append("@everyone")
    role_id = schedule.get("mention_role_id")
    if role_id:
        parts.append(f"<@&{role_id}>")
    for uid in schedule.get("mention_user_ids", []) or []:
        parts.append(f"<@{uid}>")
    return (" ".join(parts) + " ") if parts else ""


def allowed_mentions_for(schedule: dict[str, Any]) -> discord.AllowedMentions:
    """意図しない大量メンションを避けるため、設定された対象のみ許可する。"""
    return discord.AllowedMentions(
        everyone=bool(schedule.get("mention_everyone")),
        roles=bool(schedule.get("mention_role_id")),
        users=True,
    )


async def resolve_destination(
    client: discord.Client, schedule: dict[str, Any]
) -> Optional[discord.abc.Messageable]:
    """送信先チャンネル（DM 含む）を解決する。取得できなければ None。"""
    if schedule.get("is_dm"):
        try:
            user = client.get_user(schedule["creator_id"]) or await client.fetch_user(
                schedule["creator_id"]
            )
            return await user.create_dm()
        except discord.DiscordException as exc:
            logger.warning("DM 送信先の解決に失敗 (id=%s): %s", schedule.get("id"), exc)
            return None
    channel_id = schedule.get("channel_id")
    if not channel_id:
        return None
    channel = client.get_channel(channel_id)
    if channel is None:
        try:
            channel = await client.fetch_channel(channel_id)
        except discord.DiscordException as exc:
            logger.warning("チャンネル取得に失敗 (id=%s): %s", schedule.get("id"), exc)
            return None
    return channel


def create_notifier(client: discord.Client, store) -> tasks.Loop:
    """1 分ごとに通知判定を行う tasks.Loop を生成して返す。"""

    @tasks.loop(minutes=1)
    async def notifier() -> None:
        now = dt.datetime.now(JST)
        today = now.date()
        today_str = today.isoformat()
        current_hm = now.strftime("%H:%M")

        try:
            schedules = await store.list_all()
        except Exception:
            logger.exception("予定の読み込みに失敗")
            return

        for schedule in schedules:
            try:
                await _process_one(client, store, schedule, today, today_str, current_hm)
            except Exception:
                logger.exception("予定の処理中にエラー (id=%s)", schedule.get("id"))

    @notifier.before_loop
    async def _before() -> None:
        await client.wait_until_ready()

    return notifier


async def _process_one(
    client: discord.Client,
    store,
    schedule: dict[str, Any],
    today: dt.date,
    today_str: str,
    current_hm: str,
) -> None:
    remaining = days_remaining(schedule["event_date"], today)

    # 過去の予定は自動削除
    if remaining < 0:
        await store.delete(schedule["id"])
        logger.info("過去の予定を削除 (id=%s)", schedule.get("id"))
        return

    # 通知時刻に達していなければスキップ
    if schedule.get("notify_time", "09:00") != current_hm:
        return
    # 同日二重送信防止
    if schedule.get("last_notified_date") == today_str:
        return
    if not should_notify_today(schedule, today):
        return

    destination = await resolve_destination(client, schedule)
    if destination is None:
        return

    content = build_message(schedule, today)
    await destination.send(content, allowed_mentions=allowed_mentions_for(schedule))
    await store.update(schedule["id"], {"last_notified_date": today_str})
    logger.info("通知送信 (id=%s, 残り%d日)", schedule.get("id"), remaining)
