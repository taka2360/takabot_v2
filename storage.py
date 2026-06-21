"""予定データの JSON 永続化と CRUD。

全予定を 1 つの JSON ファイル ({"schedules": [...]}) に保存する。
asyncio.Lock で読み書きを直列化し、同時書き込みによる破損を防ぐ。
保存は一時ファイルへ書いてから置き換える atomic write を行う。
"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import uuid
from typing import Any, Optional

DEFAULT_DATA_FILE = os.environ.get("DATA_FILE", os.path.join("data", "schedules.json"))


class ScheduleStore:
    def __init__(self, path: str = DEFAULT_DATA_FILE) -> None:
        self.path = path
        self._lock = asyncio.Lock()

    # --- 内部ヘルパ（ロック取得済み前提） ---

    def _read_all(self) -> list[dict[str, Any]]:
        if not os.path.exists(self.path):
            return []
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError):
            # 壊れている場合は空として扱い、次回保存で上書き
            return []
        return data.get("schedules", [])

    def _write_all(self, schedules: list[dict[str, Any]]) -> None:
        directory = os.path.dirname(self.path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        payload = {"schedules": schedules}
        # 同ディレクトリへ一時ファイルを書いてから置換（atomic write）
        target_dir = directory or "."
        fd, tmp_path = tempfile.mkstemp(dir=target_dir, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, self.path)
        except BaseException:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            raise

    # --- 公開 API ---

    async def list_all(self) -> list[dict[str, Any]]:
        async with self._lock:
            return self._read_all()

    async def list_for_scope(
        self, *, guild_id: Optional[int], creator_id: int, is_dm: bool
    ) -> list[dict[str, Any]]:
        """一覧表示用。DM では作成者本人の予定、ギルドではそのギルドの予定を返す。"""
        async with self._lock:
            items = self._read_all()
        if is_dm:
            return [s for s in items if s.get("is_dm") and s.get("creator_id") == creator_id]
        return [s for s in items if s.get("guild_id") == guild_id]

    async def get(self, schedule_id: str) -> Optional[dict[str, Any]]:
        async with self._lock:
            for s in self._read_all():
                if s.get("id") == schedule_id:
                    return s
        return None

    async def add(self, schedule: dict[str, Any]) -> str:
        async with self._lock:
            items = self._read_all()
            schedule_id = uuid.uuid4().hex[:8]
            existing_ids = {s.get("id") for s in items}
            while schedule_id in existing_ids:
                schedule_id = uuid.uuid4().hex[:8]
            schedule["id"] = schedule_id
            items.append(schedule)
            self._write_all(items)
            return schedule_id

    async def update(self, schedule_id: str, changes: dict[str, Any]) -> Optional[dict[str, Any]]:
        async with self._lock:
            items = self._read_all()
            for s in items:
                if s.get("id") == schedule_id:
                    s.update(changes)
                    self._write_all(items)
                    return s
            return None

    async def delete(self, schedule_id: str) -> bool:
        async with self._lock:
            items = self._read_all()
            new_items = [s for s in items if s.get("id") != schedule_id]
            if len(new_items) == len(items):
                return False
            self._write_all(new_items)
            return True
