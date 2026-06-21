"""スラッシュコマンド定義。

予定の追加 / 一覧 / 削除 / 編集 / ヘルプ を提供する。
ギルドチャンネルと DM の両方で利用できる。
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Optional
from zoneinfo import ZoneInfo

import discord
from discord import app_commands

from scheduler import days_remaining

JST = ZoneInfo("Asia/Tokyo")

DEFAULT_NOTIFY_TIME = "09:00"
DEFAULT_DAILY_START = 7
DEFAULT_INTERVAL = 3


# --- バリデーション ---

def validate_date(value: str) -> Optional[str]:
    """YYYY-MM-DD を検証し、正規化文字列を返す。不正なら None。"""
    try:
        d = dt.datetime.strptime(value.strip(), "%Y-%m-%d").date()
    except ValueError:
        return None
    return d.isoformat()


def validate_time(value: str) -> Optional[str]:
    """HH:MM (24時間) を検証し、正規化文字列を返す。不正なら None。"""
    try:
        t = dt.datetime.strptime(value.strip(), "%H:%M").time()
    except ValueError:
        return None
    return t.strftime("%H:%M")


def can_manage(interaction: discord.Interaction, schedule: dict[str, Any]) -> bool:
    """編集・削除権限: 作成者本人、またはギルドの管理者。"""
    if interaction.user.id == schedule.get("creator_id"):
        return True
    perms = getattr(interaction.user, "guild_permissions", None)
    if perms is not None and perms.manage_guild:
        return True
    return False


def describe_targets(schedule: dict[str, Any]) -> str:
    if schedule.get("is_dm"):
        return "DM（作成者へ）"
    parts: list[str] = []
    if schedule.get("mention_everyone"):
        parts.append("@everyone")
    if schedule.get("mention_role_id"):
        parts.append(f"<@&{schedule['mention_role_id']}>")
    for uid in schedule.get("mention_user_ids", []) or []:
        parts.append(f"<@{uid}>")
    return " ".join(parts) if parts else "（メンションなし）"


def setup_commands(tree: app_commands.CommandTree, store) -> None:
    """tree にコマンドを登録する。"""

    @tree.command(name="schedule_add", description="予定を追加します（n日前まで3日おき→以降毎日通知）")
    @app_commands.describe(
        title="予定名",
        date="対象日 (YYYY-MM-DD)",
        time="通知時刻 HH:MM (JST, 既定 09:00)",
        daily_start="毎日通知を開始する残り日数 (既定 7)",
        interval="それ以前の通知間隔(日) (既定 3)",
        mention_role="メンションするロール",
        mention_user="メンションするユーザー",
        mention_everyone="@everyone するか",
        channel="通知を送るチャンネル (未指定なら実行場所)",
    )
    async def schedule_add(
        interaction: discord.Interaction,
        title: str,
        date: str,
        time: Optional[str] = None,
        daily_start: Optional[int] = None,
        interval: Optional[int] = None,
        mention_role: Optional[discord.Role] = None,
        mention_user: Optional[discord.Member] = None,
        mention_everyone: Optional[bool] = None,
        channel: Optional[discord.TextChannel] = None,
    ) -> None:
        norm_date = validate_date(date)
        if norm_date is None:
            await interaction.response.send_message(
                "❌ 日付の形式が不正です。`YYYY-MM-DD` で指定してください。", ephemeral=True
            )
            return
        norm_time = DEFAULT_NOTIFY_TIME
        if time is not None:
            norm_time = validate_time(time)
            if norm_time is None:
                await interaction.response.send_message(
                    "❌ 時刻の形式が不正です。`HH:MM`（24時間）で指定してください。", ephemeral=True
                )
                return
        if dt.date.fromisoformat(norm_date) < dt.datetime.now(JST).date():
            await interaction.response.send_message(
                "❌ 過去の日付は指定できません。", ephemeral=True
            )
            return

        ds = DEFAULT_DAILY_START if daily_start is None else daily_start
        iv = DEFAULT_INTERVAL if interval is None else interval
        if ds < 0 or iv < 1:
            await interaction.response.send_message(
                "❌ daily_start は0以上、interval は1以上で指定してください。", ephemeral=True
            )
            return

        is_dm = interaction.guild is None
        target_channel_id = None
        if not is_dm:
            target_channel_id = channel.id if channel else interaction.channel_id

        schedule = {
            "title": title,
            "event_date": norm_date,
            "notify_time": norm_time,
            "daily_start_days": ds,
            "interval_days": iv,
            "creator_id": interaction.user.id,
            "is_dm": is_dm,
            "channel_id": target_channel_id,
            "guild_id": interaction.guild_id,
            "mention_role_id": mention_role.id if (mention_role and not is_dm) else None,
            "mention_user_ids": [mention_user.id] if (mention_user and not is_dm) else [],
            "mention_everyone": bool(mention_everyone) and not is_dm,
            "last_notified_date": None,
        }
        schedule_id = await store.add(schedule)

        remaining = days_remaining(norm_date, dt.datetime.now(JST).date())
        embed = discord.Embed(title="✅ 予定を追加しました", color=0x57F287)
        embed.add_field(name="ID", value=f"`{schedule_id}`", inline=True)
        embed.add_field(name="予定名", value=title, inline=True)
        embed.add_field(name="対象日", value=f"{norm_date}（あと{remaining}日）", inline=False)
        embed.add_field(name="通知時刻", value=f"{norm_time} (JST)", inline=True)
        embed.add_field(name="毎日通知開始", value=f"残り{ds}日から", inline=True)
        embed.add_field(name="それ以前の間隔", value=f"{iv}日おき", inline=True)
        embed.add_field(name="メンション対象", value=describe_targets(schedule), inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=is_dm)

    @tree.command(name="schedule_list", description="登録済みの予定を一覧表示します")
    async def schedule_list(interaction: discord.Interaction) -> None:
        is_dm = interaction.guild is None
        items = await store.list_for_scope(
            guild_id=interaction.guild_id,
            creator_id=interaction.user.id,
            is_dm=is_dm,
        )
        if not items:
            await interaction.response.send_message(
                "予定はまだありません。`/schedule_add` で追加してください。", ephemeral=True
            )
            return

        today = dt.datetime.now(JST).date()
        items.sort(key=lambda s: s["event_date"])
        embed = discord.Embed(title="📅 予定一覧", color=0x5865F2)
        for s in items[:25]:
            remaining = days_remaining(s["event_date"], today)
            value = (
                f"📆 {s['event_date']}（あと{remaining}日）\n"
                f"🔔 {s.get('notify_time', DEFAULT_NOTIFY_TIME)} / "
                f"残り{s.get('daily_start_days', DEFAULT_DAILY_START)}日から毎日 / "
                f"{s.get('interval_days', DEFAULT_INTERVAL)}日おき\n"
                f"👥 {describe_targets(s)}"
            )
            embed.add_field(name=f"`{s['id']}` {s['title']}", value=value, inline=False)
        if len(items) > 25:
            embed.set_footer(text=f"他 {len(items) - 25} 件は省略されました")
        await interaction.response.send_message(embed=embed, ephemeral=is_dm)

    @tree.command(name="schedule_delete", description="指定したIDの予定を削除します")
    @app_commands.describe(id="削除する予定のID（/schedule_list で確認）")
    async def schedule_delete(interaction: discord.Interaction, id: str) -> None:
        schedule = await store.get(id.strip())
        if schedule is None:
            await interaction.response.send_message(
                f"❌ ID `{id}` の予定が見つかりません。", ephemeral=True
            )
            return
        if not can_manage(interaction, schedule):
            await interaction.response.send_message(
                "❌ この予定を削除する権限がありません（作成者または管理者のみ）。", ephemeral=True
            )
            return
        await store.delete(id.strip())
        await interaction.response.send_message(
            f"🗑️ 予定 `{id}`（{schedule['title']}）を削除しました。",
            ephemeral=(interaction.guild is None),
        )

    @tree.command(name="schedule_edit", description="予定の各項目を編集します（指定した項目のみ変更）")
    @app_commands.describe(
        id="編集する予定のID（/schedule_list で確認）",
        title="新しい予定名",
        date="新しい対象日 (YYYY-MM-DD)",
        time="新しい通知時刻 HH:MM (JST)",
        daily_start="毎日通知を開始する残り日数",
        interval="それ以前の通知間隔(日)",
        mention_role="メンションするロール",
        mention_user="メンションするユーザー",
        mention_everyone="@everyone するか",
        channel="通知を送るチャンネル",
    )
    async def schedule_edit(
        interaction: discord.Interaction,
        id: str,
        title: Optional[str] = None,
        date: Optional[str] = None,
        time: Optional[str] = None,
        daily_start: Optional[int] = None,
        interval: Optional[int] = None,
        mention_role: Optional[discord.Role] = None,
        mention_user: Optional[discord.Member] = None,
        mention_everyone: Optional[bool] = None,
        channel: Optional[discord.TextChannel] = None,
    ) -> None:
        schedule = await store.get(id.strip())
        if schedule is None:
            await interaction.response.send_message(
                f"❌ ID `{id}` の予定が見つかりません。", ephemeral=True
            )
            return
        if not can_manage(interaction, schedule):
            await interaction.response.send_message(
                "❌ この予定を編集する権限がありません（作成者または管理者のみ）。", ephemeral=True
            )
            return

        is_dm = schedule.get("is_dm", False)
        changes: dict[str, Any] = {}

        if title is not None:
            changes["title"] = title
        if date is not None:
            norm_date = validate_date(date)
            if norm_date is None:
                await interaction.response.send_message(
                    "❌ 日付の形式が不正です。`YYYY-MM-DD` で指定してください。", ephemeral=True
                )
                return
            if dt.date.fromisoformat(norm_date) < dt.datetime.now(JST).date():
                await interaction.response.send_message(
                    "❌ 過去の日付は指定できません。", ephemeral=True
                )
                return
            changes["event_date"] = norm_date
            changes["last_notified_date"] = None  # 日付変更で通知履歴をリセット
        if time is not None:
            norm_time = validate_time(time)
            if norm_time is None:
                await interaction.response.send_message(
                    "❌ 時刻の形式が不正です。`HH:MM`（24時間）で指定してください。", ephemeral=True
                )
                return
            changes["notify_time"] = norm_time
        if daily_start is not None:
            if daily_start < 0:
                await interaction.response.send_message(
                    "❌ daily_start は0以上で指定してください。", ephemeral=True
                )
                return
            changes["daily_start_days"] = daily_start
        if interval is not None:
            if interval < 1:
                await interaction.response.send_message(
                    "❌ interval は1以上で指定してください。", ephemeral=True
                )
                return
            changes["interval_days"] = interval

        # メンション対象（DM では変更不可）
        if not is_dm:
            if mention_role is not None:
                changes["mention_role_id"] = mention_role.id
            if mention_user is not None:
                changes["mention_user_ids"] = [mention_user.id]
            if mention_everyone is not None:
                changes["mention_everyone"] = bool(mention_everyone)
            if channel is not None:
                changes["channel_id"] = channel.id

        if not changes:
            await interaction.response.send_message(
                "変更する項目を1つ以上指定してください。", ephemeral=True
            )
            return

        updated = await store.update(id.strip(), changes)
        embed = discord.Embed(title="✏️ 予定を更新しました", color=0xFEE75C)
        embed.add_field(name="ID", value=f"`{updated['id']}`", inline=True)
        embed.add_field(name="予定名", value=updated["title"], inline=True)
        embed.add_field(name="対象日", value=updated["event_date"], inline=False)
        embed.add_field(name="通知時刻", value=f"{updated['notify_time']} (JST)", inline=True)
        embed.add_field(name="毎日通知開始", value=f"残り{updated['daily_start_days']}日から", inline=True)
        embed.add_field(name="間隔", value=f"{updated['interval_days']}日おき", inline=True)
        embed.add_field(name="メンション対象", value=describe_targets(updated), inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=is_dm)

    @tree.command(name="help", description="このBotの使い方を表示します")
    async def help_command(interaction: discord.Interaction) -> None:
        embed = discord.Embed(
            title="🤖 予定リマインダー Bot ヘルプ",
            description=(
                "予定を登録すると、当日が近づくにつれて自動でメンション通知します。\n"
                "**通知の仕組み**: 残り日数が *毎日通知開始* 日数より多い間は *間隔* 日おき、"
                "それ以降は毎日通知し、残り日数をお知らせします。"
            ),
            color=0x5865F2,
        )
        embed.add_field(
            name="/schedule_add",
            value=(
                "予定を追加します。\n"
                "`title`(予定名), `date`(YYYY-MM-DD) は必須。\n"
                "任意: `time`(HH:MM 既定09:00), `daily_start`(既定7), `interval`(既定3), "
                "`mention_role`, `mention_user`, `mention_everyone`, `channel`"
            ),
            inline=False,
        )
        embed.add_field(name="/schedule_list", value="登録済みの予定をID付きで一覧表示します。", inline=False)
        embed.add_field(name="/schedule_delete", value="`id` を指定して予定を削除します。", inline=False)
        embed.add_field(
            name="/schedule_edit",
            value=(
                "`id` と変更したい項目を指定して編集します（指定した項目のみ変更）。\n"
                "メンション対象・毎日通知開始日・通知時刻なども変更できます。"
            ),
            inline=False,
        )
        embed.add_field(
            name="💬 DM対応 / ⏰ 時刻",
            value=(
                "BotとのDMでも同じコマンドが使えます（DMでは作成者本人へ通知）。\n"
                "日付は `YYYY-MM-DD`、時刻は `HH:MM`（日本時間/JST）で指定します。"
            ),
            inline=False,
        )
        await interaction.response.send_message(embed=embed, ephemeral=(interaction.guild is None))
