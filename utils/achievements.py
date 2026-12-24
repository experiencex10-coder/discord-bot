"""実績（トロフィー）＆称号システムのデータ管理。"""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
ACHIEVE_DB = DATA_DIR / "achievements.db"


@dataclass(frozen=True)
class AchievementDef:
    key: str
    name: str
    title_text: str
    emoji: str
    desc: str
    category: str


ACHIEVEMENTS: tuple[AchievementDef, ...] = (
    AchievementDef("pet_adopt", "はじめての相棒", "りすモンテイマー", "🐾", "ペットを迎える", "ペット"),
    AchievementDef("pet_lv20", "成長の証", "熟練ブリーダー", "⭐", "ペットがLv.20以上に到達", "ペット"),
    AchievementDef("pet_lv50", "伝説の最終進化", "星導の絆", "👑", "ペットがLv.50（最終進化）に到達", "ペット"),
    AchievementDef("pet_pvp_5", "闘技場の勇者", "バトルチャンプ", "⚔️", "ペットバトルで累計5勝", "ペット"),
    AchievementDef("mc_mine_10", "駆け出し坑夫", "ブロック開拓者", "⛏️", "マイクラで累計10回採掘する", "マイクラ"),
    AchievementDef("mc_diamond", "青き輝き", "ダイヤハンター", "💎", "ダイヤ以上のつるはしをクラフト", "マイクラ"),
    AchievementDef("mc_dragon", "終焉の征服者", "ドラゴンスレイヤー", "🐉", "エンダードラゴンを討伐する", "マイクラ"),
    AchievementDef("fish_10", "水辺の常連", "釣りマスター", "🎣", "魚を累計10匹釣り上げる", "釣り"),
    AchievementDef("fish_ssr", "幻の目撃者", "伝説の太公望", "🐋", "SSRまたは幻の魚を釣り上げる", "釣り"),
    AchievementDef("farm_10", "実りの季節", "スローライフ農園主", "🌾", "農園で作物を累計10回収穫する", "農園"),
    AchievementDef("casino_win", "勝負師の勘", "ラッキーハイローラー", "🎰", "カジノで累計5回勝利する", "カジノ"),
    AchievementDef("daily_7", "継続は力なり", "サーバーの顔", "🎁", "デイリー7日連続ログイン達成", "交流"),
    AchievementDef("room_like_5", "人気のお部屋", "おもてなし名人", "🏠", "マイルームでいいねを累計5回獲得", "交流"),
    AchievementDef("rich_1000", "コイン長者", "大富豪", "🪙", "マイルームコインを1,000以上所持", "経済"),
    AchievementDef("xmas_gift", "聖夜の贈り物", "サンタの相棒", "🎅", "クリスマスプレゼントを開封する", "季節"),
    AchievementDef("xmas_dragon", "聖夜の救世主", "ホーリードラゴンスレイヤー", "❄️", "聖夜の氷龍ホーリー・スノードラゴンを討伐する", "季節"),
)

ACHIEVEMENT_MAP: dict[str, AchievementDef] = {a.key: a for a in ACHIEVEMENTS}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS user_titles (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    equipped_key TEXT,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS achieve_counters (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    counter_key TEXT NOT NULL,
    value INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id, counter_key)
);
"""


class AchievementStore:
    def __init__(self, path: Path = ACHIEVE_DB) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def increment(self, guild_id: int, user_id: int, counter_key: str, amount: int = 1) -> int:
        if amount <= 0:
            return self.get_counter(guild_id, user_id, counter_key)
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO achieve_counters (guild_id, user_id, counter_key, value)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(guild_id, user_id, counter_key) DO UPDATE SET
                    value = achieve_counters.value + excluded.value
                """,
                (guild_id, user_id, counter_key, int(amount)),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT value FROM achieve_counters WHERE guild_id = ? AND user_id = ? AND counter_key = ?",
                (guild_id, user_id, counter_key),
            ).fetchone()
        return int(row[0]) if row else 0

    def get_counter(self, guild_id: int, user_id: int, counter_key: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM achieve_counters WHERE guild_id = ? AND user_id = ? AND counter_key = ?",
                (guild_id, user_id, counter_key),
            ).fetchone()
        return int(row[0]) if row else 0

    def set_title(self, guild_id: int, user_id: int, key: str | None) -> str | None:
        valid = key if (key and key in ACHIEVEMENT_MAP) else None
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO user_titles (guild_id, user_id, equipped_key)
                VALUES (?, ?, ?)
                ON CONFLICT(guild_id, user_id) DO UPDATE SET
                    equipped_key = excluded.equipped_key
                """,
                (guild_id, user_id, valid),
            )
            self._conn.commit()
        return valid

    def get_title(self, guild_id: int, user_id: int) -> AchievementDef | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT equipped_key FROM user_titles WHERE guild_id = ? AND user_id = ?",
                (guild_id, user_id),
            ).fetchone()
        if row and row[0] and str(row[0]) in ACHIEVEMENT_MAP:
            return ACHIEVEMENT_MAP[str(row[0])]
        return None
