"""りすモンのバトル・バトルタイム・ダンジョン・レイド・記念日ボス・スカウト・装備ロジック。"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from utils.pets import Pet, PetGuildSettings, SPECIAL_SPECIES, evolution_stage, growth_stage

JST = timezone(timedelta(hours=9))

# 種族ごとのステータス倍率と固有必殺技（スカウト限定種族も含む）
SPECIES_COMBAT: dict[str, dict] = {
    "dog": {
        "hp_mult": 1.06,
        "atk_mult": 1.00,
        "def_mult": 1.04,
        "spd_mult": 0.99,
        "crit_bonus": 0.04,
        "job_name": "勇者",
        "skill_name": "星天斬・ルミナスブレイド",
        "support_skill": "聖光の癒やし・ルミエール",
        "skill_emoji": "⚔️",
    },
    "cat": {
        "hp_mult": 0.97,
        "atk_mult": 1.06,
        "def_mult": 0.96,
        "spd_mult": 1.12,
        "crit_bonus": 0.08,
        "job_name": "戦士",
        "skill_name": "蒼狼覇撃・フェンリルファング",
        "support_skill": "聖盾結界・イージスウォール",
        "skill_emoji": "🛡️",
    },
    "fox": {
        "hp_mult": 0.98,
        "atk_mult": 1.08,
        "def_mult": 0.95,
        "spd_mult": 1.06,
        "crit_bonus": 0.06,
        "job_name": "魔法使い",
        "skill_name": "紅蓮星雨・アストラルメテオ",
        "support_skill": "星辰覚醒・アルカナブースト",
        "skill_emoji": "🔮",
    },
    "owl": {
        "hp_mult": 1.03,
        "atk_mult": 0.97,
        "def_mult": 1.06,
        "spd_mult": 0.98,
        "crit_bonus": 0.04,
        "job_name": "僧侶",
        "skill_name": "天界裁光・セラフィムレイ",
        "support_skill": "星導の福音・セレスティアルヒール",
        "skill_emoji": "✨",
    },
    # スカウト限定の特別りすモン
    "dragon": {
        "hp_mult": 1.22,
        "atk_mult": 1.24,
        "def_mult": 1.12,
        "spd_mult": 1.05,
        "crit_bonus": 0.10,
        "job_name": "勇者",
        "skill_name": "星天斬・ルミナスブレイド",
        "support_skill": "聖光の癒やし・ルミエール",
        "skill_emoji": "⚔️",
    },
    "unicorn": {
        "hp_mult": 1.14,
        "atk_mult": 1.15,
        "def_mult": 1.16,
        "spd_mult": 1.24,
        "crit_bonus": 0.12,
        "job_name": "僧侶",
        "skill_name": "天界裁光・セラフィムレイ",
        "support_skill": "星導の福音・セレスティアルヒール",
        "skill_emoji": "✨",
    },
    "phoenix": {
        "hp_mult": 1.18,
        "atk_mult": 1.26,
        "def_mult": 1.06,
        "spd_mult": 1.16,
        "crit_bonus": 0.14,
        "job_name": "魔法使い",
        "skill_name": "紅蓮星雨・アストラルメテオ",
        "support_skill": "星辰覚醒・アルカナブースト",
        "skill_emoji": "🔮",
    },
    "fenrir": {
        "hp_mult": 1.16,
        "atk_mult": 1.24,
        "def_mult": 1.10,
        "spd_mult": 1.20,
        "crit_bonus": 0.12,
        "job_name": "戦士",
        "skill_name": "蒼狼覇撃・フェンリルファング",
        "support_skill": "聖盾結界・イージスウォール",
        "skill_emoji": "🛡️",
    },
    "carbuncle": {
        "hp_mult": 1.15,
        "atk_mult": 1.12,
        "def_mult": 1.22,
        "spd_mult": 1.16,
        "crit_bonus": 0.10,
        "job_name": "僧侶",
        "skill_name": "天界裁光・セラフィムレイ",
        "support_skill": "星導の福音・セレスティアルヒール",
        "skill_emoji": "✨",
    },
    "griffin": {
        "hp_mult": 1.18,
        "atk_mult": 1.22,
        "def_mult": 1.12,
        "spd_mult": 1.22,
        "crit_bonus": 0.11,
        "job_name": "勇者",
        "skill_name": "星天斬・ルミナスブレイド",
        "support_skill": "聖光の癒やし・ルミエール",
        "skill_emoji": "⚔️",
    },
    "snow_rabbit": {
        "hp_mult": 1.12,
        "atk_mult": 1.22,
        "def_mult": 1.10,
        "spd_mult": 1.26,
        "crit_bonus": 0.14,
        "job_name": "魔法使い",
        "skill_name": "紅蓮星雨・アストラルメテオ",
        "support_skill": "星辰覚醒・アルカナブースト",
        "skill_emoji": "🔮",
    },
    "star_slime": {
        "hp_mult": 1.28,
        "atk_mult": 1.14,
        "def_mult": 1.24,
        "spd_mult": 1.06,
        "crit_bonus": 0.09,
        "job_name": "戦士",
        "skill_name": "蒼狼覇撃・フェンリルファング",
        "support_skill": "聖盾結界・イージスウォール",
        "skill_emoji": "🛡️",
    },
    # 幻のりすモン（ダンジョン・レイド限定ドロップ5種）
    "mewra": {
        "hp_mult": 1.26,
        "atk_mult": 1.28,
        "def_mult": 1.22,
        "spd_mult": 1.28,
        "crit_bonus": 0.16,
        "job_name": "僧侶",
        "skill_name": "星天幻光・セレスティアルノヴァ",
        "support_skill": "星霊の福音・エターナルヒール",
        "skill_emoji": "🌠",
    },
    "seraphia": {
        "hp_mult": 1.28,
        "atk_mult": 1.35,
        "def_mult": 1.20,
        "spd_mult": 1.24,
        "crit_bonus": 0.15,
        "job_name": "魔法使い",
        "skill_name": "終焉夢幻・アビスレクイエム",
        "support_skill": "深淵共鳴・ナイトメアオーラ",
        "skill_emoji": "🌌",
    },
    "ignis": {
        "hp_mult": 1.22,
        "atk_mult": 1.34,
        "def_mult": 1.16,
        "spd_mult": 1.30,
        "crit_bonus": 0.16,
        "job_name": "勇者",
        "skill_name": "陽神爆炎・ソーラープロミネンス",
        "support_skill": "不滅の陽炎・サンフレア",
        "skill_emoji": "🔥",
    },
    "luminas": {
        "hp_mult": 1.34,
        "atk_mult": 1.22,
        "def_mult": 1.32,
        "spd_mult": 1.20,
        "crit_bonus": 0.13,
        "job_name": "戦士",
        "skill_name": "蒼海星波・アビスタイダル",
        "support_skill": "星海の聖壁・アクアベール",
        "skill_emoji": "💧",
    },
    "sylphy": {
        "hp_mult": 1.32,
        "atk_mult": 1.24,
        "def_mult": 1.28,
        "spd_mult": 1.24,
        "crit_bonus": 0.14,
        "job_name": "僧侶",
        "skill_name": "世界樹の裁き・ユグドラシル",
        "support_skill": "永劫の癒やし・フォレストブレス",
        "skill_emoji": "🌿",
    },
    # オリジナル機甲リス「リスダム」（全8機・/risudam 限定）
    "rx_stella": {
        "hp_mult": 1.26,
        "atk_mult": 1.28,
        "def_mult": 1.26,
        "spd_mult": 1.24,
        "crit_bonus": 0.14,
        "job_name": "勇者",
        "skill_name": "スターライト・フルキャノン",
        "support_skill": "星核どんぐり緊急修復",
        "skill_emoji": "🤍",
    },
    "crimson_z": {
        "hp_mult": 1.18,
        "atk_mult": 1.30,
        "def_mult": 1.14,
        "spd_mult": 1.42,
        "crit_bonus": 0.17,
        "job_name": "戦士",
        "skill_name": "三倍速・メテオストライク",
        "support_skill": "紅蓮バーニア超加速",
        "skill_emoji": "❤️",
    },
    "freedom_wing": {
        "hp_mult": 1.24,
        "atk_mult": 1.34,
        "def_mult": 1.20,
        "spd_mult": 1.32,
        "crit_bonus": 0.16,
        "job_name": "魔法使い",
        "skill_name": "スカイバースト・オールファイア",
        "support_skill": "星光装甲フィールド展開",
        "skill_emoji": "🪽",
    },
    "psycho_unicorn": {
        "hp_mult": 1.28,
        "atk_mult": 1.35,
        "def_mult": 1.28,
        "spd_mult": 1.26,
        "crit_bonus": 0.16,
        "job_name": "勇者",
        "skill_name": "クリスタル・レゾナンス",
        "support_skill": "星晶シールド展開",
        "skill_emoji": "💜",
    },
    "zero_wing": {
        "hp_mult": 1.22,
        "atk_mult": 1.38,
        "def_mult": 1.18,
        "spd_mult": 1.30,
        "crit_bonus": 0.18,
        "job_name": "魔法使い",
        "skill_name": "ツイン・スターバスター最大出力",
        "support_skill": "スターシステム未来予測",
        "skill_emoji": "🕊️",
    },
    "double_x": {
        "hp_mult": 1.26,
        "atk_mult": 1.40,
        "def_mult": 1.22,
        "spd_mult": 1.22,
        "crit_bonus": 0.15,
        "job_name": "戦士",
        "skill_name": "ツイン・ムーンキャノン発射",
        "support_skill": "月光エネルギー受信チャージ",
        "skill_emoji": "🌙",
    },
    "aerial_gund": {
        "hp_mult": 1.30,
        "atk_mult": 1.28,
        "def_mult": 1.32,
        "spd_mult": 1.28,
        "crit_bonus": 0.15,
        "job_name": "僧侶",
        "skill_name": "アコーン・ビット一斉射撃",
        "support_skill": "星核ビット絶対防御",
        "skill_emoji": "💠",
    },
    "turn_butterfly": {
        "hp_mult": 1.34,
        "atk_mult": 1.36,
        "def_mult": 1.30,
        "spd_mult": 1.32,
        "crit_bonus": 0.17,
        "job_name": "勇者",
        "skill_name": "スターダスト・バタフライ！",
        "support_skill": "星塵ナノ自己修復",
        "skill_emoji": "🦋",
    },
}

# 素材・育成アイテム・限定装備の定義
ITEMS: dict[str, dict] = {
    # 育成アイテム（使用可能）
    "premium_food": {
        "name": "特選おやつ",
        "emoji": "🍖",
        "kind": "consumable",
        "desc": "成長+3・まんぷく+50・愛着度+10",
    },
    "energy_drink": {
        "name": "元気ドリンク",
        "emoji": "🧪",
        "kind": "consumable",
        "desc": "げんき全回復・きれいさ+30",
    },
    # 幻のりすモン召喚クリスタル（ダンジョン・レイド限定ドロップ）
    "crystal_mewra": {
        "name": "幻の召喚晶【星霊ミュウラ】",
        "emoji": "🌠",
        "kind": "pet_crystal",
        "species": "mewra",
        "desc": "使うと幻のりすモン「星霊ミュウラ（✨光）」を仲間に迎える（高個体値保証！）",
    },
    "crystal_seraphia": {
        "name": "幻の召喚晶【夢幻竜セラフィア】",
        "emoji": "🌌",
        "kind": "pet_crystal",
        "species": "seraphia",
        "desc": "使うと幻のりすモン「夢幻竜セラフィア（🌙闇）」を仲間に迎える（高個体値保証！）",
    },
    "crystal_ignis": {
        "name": "幻の召喚晶【熾炎鳥イグニス】",
        "emoji": "🔥",
        "kind": "pet_crystal",
        "species": "ignis",
        "desc": "使うと幻のりすモン「熾炎鳥イグニス（🔥火）」を仲間に迎える（高個体値保証！）",
    },
    "crystal_luminas": {
        "name": "幻の召喚晶【蒼海姫ルミナス】",
        "emoji": "💧",
        "kind": "pet_crystal",
        "species": "luminas",
        "desc": "使うと幻のりすモン「蒼海姫ルミナス（💧水）」を仲間に迎える（高個体値保証！）",
    },
    "crystal_sylphy": {
        "name": "幻の召喚晶【世界樹の精シルフィ】",
        "emoji": "🌿",
        "kind": "pet_crystal",
        "species": "sylphy",
        "desc": "使うと幻のりすモン「世界樹の精シルフィ（🌿草）」を仲間に迎える（高個体値保証！）",
    },
    # オリジナル機甲リス「リスダム」召喚コア（全8機）
    "crystal_rx_stella": {"name": "リスダムコア【蒼星リスダム・ステラ】", "emoji": "🤍", "kind": "pet_crystal", "species": "rx_stella", "desc": "使うと「蒼星リスダム・ステラ（✨光）」を仲間に迎える！"},
    "crystal_crimson_z": {"name": "リスダムコア【紅蓮の流星リス・クリムゾン】", "emoji": "❤️", "kind": "pet_crystal", "species": "crimson_z", "desc": "使うと「紅蓮の流星リス・クリムゾン（🔥火）」を仲間に迎える！"},
    "crystal_freedom_wing": {"name": "リスダムコア【蒼翼リスダム・アストラル】", "emoji": "🪽", "kind": "pet_crystal", "species": "freedom_wing", "desc": "使うと「蒼翼リスダム・アストラル（💧水）」を仲間に迎える！"},
    "crystal_psycho_unicorn": {"name": "リスダムコア【星晶リスダム・ルミナス角】", "emoji": "💜", "kind": "pet_crystal", "species": "psycho_unicorn", "desc": "使うと「星晶リスダム・ルミナス角（🌙闇）」を仲間に迎える！"},
    "crystal_zero_wing": {"name": "リスダムコア【白翼リスダム・セラフ】", "emoji": "🕊️", "kind": "pet_crystal", "species": "zero_wing", "desc": "使うと「白翼リスダム・セラフ（✨光）」を仲間に迎える！"},
    "crystal_double_x": {"name": "リスダムコア【月光リスダム・ルナキャノン】", "emoji": "🌙", "kind": "pet_crystal", "species": "double_x", "desc": "使うと「月光リスダム・ルナキャノン（💧水）」を仲間に迎える！"},
    "crystal_aerial_gund": {"name": "リスダムコア【翠星リスダム・エアリス】", "emoji": "💠", "kind": "pet_crystal", "species": "aerial_gund", "desc": "使うと「翠星リスダム・エアリス（🌿草）」を仲間に迎える！"},
    "crystal_turn_butterfly": {"name": "リスダムコア【虹翼リスダム・パピヨン】", "emoji": "🦋", "kind": "pet_crystal", "species": "turn_butterfly", "desc": "使うと究極機「虹翼リスダム・パピヨン（✨光）」を仲間に迎える！"},
    # リスダム専用素材＆機甲武装
    "gundarium_alloy": {"name": "星鋼アコーン合金", "emoji": "🔩", "kind": "material", "desc": "軌道要塞で回収される超高剛性レアメタル"},
    "psycho_shard": {"name": "星晶コア片", "emoji": "🔮", "kind": "material", "desc": "星感（スターセンス）を増幅する神秘の結晶片"},
    "solar_core": {"name": "太陽炉コア", "emoji": "☀️", "kind": "material", "desc": "半永久的に星光粒子を生み出す高出力動力炉"},
    "permet_crystal": {"name": "星核リンク鉱石", "emoji": "💠", "kind": "material", "desc": "リス・リンクのデータ同調に不可欠な希少鉱石"},
    "nanomachine_dust": {"name": "星塵ナノ粒子", "emoji": "🦋", "kind": "material", "desc": "虹翼を生み出す神秘の星塵ナノ粒子"},
    "beam_saber": {"name": "プラズマサーベル", "emoji": "⚔️", "kind": "equip", "hp": 80, "atk": 38, "defense": 16, "spd": 20, "crit": 0.08, "desc": "リスダム武装：HP+80 / 攻撃+38 / 防御+16 / 素早さ+20 / 会心+8%"},
    "all_range_funnel": {"name": "星翼ビットファンネル", "emoji": "🪽", "kind": "equip", "hp": 110, "atk": 44, "defense": 24, "spd": 26, "crit": 0.10, "desc": "リスダム武装：HP+110 / 攻撃+44 / 防御+24 / 素早さ+26 / 会心+10%"},
    "i_field_gen": {"name": "星光シールド発生器", "emoji": "🛡️", "kind": "equip", "hp": 190, "atk": 28, "defense": 48, "spd": 16, "crit": 0.06, "desc": "リスダム重装甲：HP+190 / 攻撃+28 / 防御+48 / 素早さ+16 / 会心+6%"},
    "twin_buster_rifle": {"name": "ツイン・スターバスター", "emoji": "💥", "kind": "equip", "hp": 130, "atk": 58, "defense": 26, "spd": 24, "crit": 0.12, "desc": "極大星砲：HP+130 / 攻撃+58 / 防御+26 / 素早さ+24 / 会心+12%"},
    "twin_satellite_cannon": {"name": "ツイン・ムーンキャノン", "emoji": "🌙", "kind": "equip", "hp": 160, "atk": 62, "defense": 30, "spd": 20, "crit": 0.11, "desc": "月光極大砲：HP+160 / 攻撃+62 / 防御+30 / 素早さ+20 / 会心+11%"},
    "photon_torpedo": {"name": "アストラル・トルピード", "emoji": "⚛️", "kind": "equip", "hp": 175, "atk": 60, "defense": 36, "spd": 28, "crit": 0.12, "desc": "星光魚雷：HP+175 / 攻撃+60 / 防御+36 / 素早さ+28 / 会心+12%"},
    "moonlight_butterfly_unit": {"name": "星塵の蝶翼ユニット", "emoji": "🦋", "kind": "equip", "hp": 195, "atk": 56, "defense": 42, "spd": 34, "crit": 0.13, "desc": "究極リスダム武装：HP+195 / 攻撃+56 / 防御+42 / 素早さ+34 / 会心+13%"},
    # 素材
    "forest_crystal": {
        "name": "森の結晶",
        "emoji": "💠",
        "kind": "material",
        "desc": "はじまりの森で採れる澄んだ結晶",
    },
    "ancient_gear": {
        "name": "古代の歯車",
        "emoji": "⚙️",
        "kind": "material",
        "desc": "古代の遺跡に眠る不思議な歯車",
    },
    "flame_stone": {
        "name": "紅蓮の炎石",
        "emoji": "♦️",
        "kind": "material",
        "desc": "紅蓮の火山で輝く熱い鉱石",
    },
    "star_shard": {
        "name": "星屑の欠片",
        "emoji": "🌟",
        "kind": "material",
        "desc": "星屑の深淵に舞う希少な欠片",
    },
    # 限定装備（装備するとステータス上昇）
    "forest_collar": {
        "name": "森の守護首輪",
        "emoji": "🌿",
        "kind": "equip",
        "hp": 45,
        "atk": 6,
        "defense": 8,
        "spd": 4,
        "crit": 0.02,
        "desc": "HP+45 / 攻撃+6 / 防御+8 / 素早さ+4",
    },
    "ancient_armor": {
        "name": "古代の守護鎧",
        "emoji": "🛡️",
        "kind": "equip",
        "hp": 90,
        "atk": 10,
        "defense": 22,
        "spd": 4,
        "crit": 0.03,
        "desc": "HP+90 / 攻撃+10 / 防御+22 / 素早さ+4",
    },
    "flame_claw": {
        "name": "紅蓮の爪",
        "emoji": "🔥",
        "kind": "equip",
        "hp": 70,
        "atk": 32,
        "defense": 10,
        "spd": 14,
        "crit": 0.07,
        "desc": "HP+70 / 攻撃+32 / 防御+10 / 素早さ+14 / 会心+7%",
    },
    "star_wings": {
        "name": "星屑の翼",
        "emoji": "🌌",
        "kind": "equip",
        "hp": 120,
        "atk": 34,
        "defense": 22,
        "spd": 18,
        "crit": 0.07,
        "desc": "HP+120 / 攻撃+34 / 防御+22 / 素早さ+18 / 会心+7%",
    },
    # 記念日限定ボス報酬装備
    "santa_hat": {
        "name": "聖夜のサンタ帽",
        "emoji": "🎅",
        "kind": "equip",
        "hp": 100,
        "atk": 24,
        "defense": 18,
        "spd": 12,
        "crit": 0.08,
        "desc": "クリスマス限定装備：HP+100 / 攻撃+24 / 防御+18 / 会心+8%",
    },
    "birthday_crown": {
        "name": "祝福の王冠",
        "emoji": "🎂",
        "kind": "equip",
        "hp": 120,
        "atk": 28,
        "defense": 20,
        "spd": 15,
        "crit": 0.08,
        "desc": "誕生日限定装備：HP+120 / 攻撃+28 / 防御+20 / 会心+8%",
    },
    "anniversary_crest": {
        "name": "星輝の周年紋章",
        "emoji": "👑",
        "kind": "equip",
        "hp": 130,
        "atk": 32,
        "defense": 24,
        "spd": 16,
        "crit": 0.07,
        "desc": "周年限定装備：HP+130 / 攻撃+32 / 防御+24 / 会心+7%",
    },
    # マイクラ連動限定アイテム・装備
    "mc_golden_apple": {
        "name": "金のリンゴ",
        "emoji": "🍎",
        "kind": "consumable",
        "desc": "マイクラ限定：成長+5・まんぷく全回復・げんき全回復",
    },
    "mc_iron_sword": {
        "name": "鉄の剣",
        "emoji": "⚔️",
        "kind": "equip",
        "hp": 60,
        "atk": 20,
        "defense": 12,
        "spd": 8,
        "crit": 0.04,
        "desc": "マイクラ限定装備：HP+60 / 攻撃+20 / 防御+12 / 素早さ+8",
    },
    "mc_diamond_sword": {
        "name": "ダイヤの剣",
        "emoji": "💎",
        "kind": "equip",
        "hp": 120,
        "atk": 40,
        "defense": 22,
        "spd": 16,
        "crit": 0.08,
        "desc": "マイクラ限定装備：HP+120 / 攻撃+40 / 防御+22 / 会心+8%",
    },
    "mc_netherite_armor": {
        "name": "ネザライトの鎧",
        "emoji": "🔥",
        "kind": "equip",
        "hp": 145,
        "atk": 36,
        "defense": 30,
        "spd": 14,
        "crit": 0.07,
        "desc": "マイクラ最強装備：HP+145 / 攻撃+36 / 防御+30 / 会心+7%",
    },
    # 追加ダンジョン素材
    "ice_crystal": {"name": "氷晶の欠片", "emoji": "❄️", "kind": "material", "desc": "氷晶の洞窟で採れる透き通る氷の結晶"},
    "sea_pearl": {"name": "深海の真珠", "emoji": "🫧", "kind": "material", "desc": "海底神殿に眠る蒼く光る真珠"},
    "sakura_petal": {"name": "夜桜の霊片", "emoji": "🌸", "kind": "material", "desc": "幽玄の桜迷宮で舞う霊力を宿した花びら"},
    "thunder_orb": {"name": "雷鳴の宝玉", "emoji": "⚡", "kind": "material", "desc": "天空城の雷を封じ込めた黄金の宝玉"},
    "moon_sand": {"name": "月光の時砂", "emoji": "🌙", "kind": "material", "desc": "月影の時計塔に降り積もる銀色の砂"},
    "celestial_core": {"name": "創世の星核", "emoji": "🌟", "kind": "material", "desc": "神殿アルカディアの最奥に輝く星々の核"},
    # 新規6ダンジョン素材
    "spore_cap": {"name": "光る胞子傘", "emoji": "🍄", "kind": "material", "desc": "きのこの胞子森で採れる不思議な光る傘"},
    "sun_ruby": {"name": "太陽の紅玉", "emoji": "♦️", "kind": "material", "desc": "灼熱の砂漠神殿に眠る太陽の宝石"},
    "phantom_silk": {"name": "幽冥の絹布", "emoji": "👻", "kind": "material", "desc": "霧の幽霊屋敷で織られた神秘の布"},
    "prism_gem": {"name": "虹晶の原石", "emoji": "💎", "kind": "material", "desc": "虹色の水晶鉱山で採掘される七色の原石"},
    "dragon_scale": {"name": "古竜の逆鱗", "emoji": "🐉", "kind": "material", "desc": "竜王の渓谷に伝わる強靭な古竜の鱗"},
    "astral_essence": {"name": "星海の神髄", "emoji": "🌌", "kind": "material", "desc": "終焉の星海・アストラルに漂う究極の星力"},
    # 追加ダンジョン＆レイド限定装備
    "frost_brooch": {
        "name": "氷晶のブローチ",
        "emoji": "❄️",
        "kind": "equip",
        "hp": 55,
        "atk": 14,
        "defense": 16,
        "spd": 10,
        "crit": 0.04,
        "desc": "HP+55 / 攻撃+14 / 防御+16 / 素早さ+10 / 会心+4%",
    },
    "ocean_trident": {
        "name": "蒼海の三叉槍",
        "emoji": "🔱",
        "kind": "equip",
        "hp": 90,
        "atk": 28,
        "defense": 18,
        "spd": 14,
        "crit": 0.06,
        "desc": "HP+90 / 攻撃+28 / 防御+18 / 素早さ+14 / 会心+6%",
    },
    "sakura_kimono": {
        "name": "夜桜の羽織",
        "emoji": "🌸",
        "kind": "equip",
        "hp": 105,
        "atk": 26,
        "defense": 22,
        "spd": 18,
        "crit": 0.06,
        "desc": "HP+105 / 攻撃+26 / 防御+22 / 素早さ+18 / 会心+6%",
    },
    "thunder_blade": {
        "name": "雷鳴の聖剣",
        "emoji": "⚡",
        "kind": "equip",
        "hp": 115,
        "atk": 34,
        "defense": 20,
        "spd": 20,
        "crit": 0.07,
        "desc": "HP+115 / 攻撃+34 / 防御+20 / 素早さ+20 / 会心+7%",
    },
    "chronos_cloak": {
        "name": "時空の外套",
        "emoji": "🌙",
        "kind": "equip",
        "hp": 135,
        "atk": 38,
        "defense": 26,
        "spd": 22,
        "crit": 0.08,
        "desc": "HP+135 / 攻撃+38 / 防御+26 / 素早さ+22 / 会心+8%",
    },
    "celestial_regalia": {
        "name": "創世の聖装",
        "emoji": "👑",
        "kind": "equip",
        "hp": 155,
        "atk": 42,
        "defense": 30,
        "spd": 24,
        "crit": 0.09,
        "desc": "最上級装備：HP+155 / 攻撃+42 / 防御+30 / 素早さ+24 / 会心+9%",
    },
    # 新規6ダンジョン限定装備（バランス調整済み）
    "spore_charm": {
        "name": "胞子の幸運お守り",
        "emoji": "🍄",
        "kind": "equip",
        "hp": 50,
        "atk": 10,
        "defense": 12,
        "spd": 8,
        "crit": 0.03,
        "desc": "HP+50 / 攻撃+10 / 防御+12 / 素早さ+8 / 会心+3%",
    },
    "sun_ankh": {
        "name": "太陽のアンク",
        "emoji": "🏜️",
        "kind": "equip",
        "hp": 80,
        "atk": 22,
        "defense": 16,
        "spd": 12,
        "crit": 0.05,
        "desc": "HP+80 / 攻撃+22 / 防御+16 / 素早さ+12 / 会心+5%",
    },
    "phantom_ring": {
        "name": "紅月の魔指輪",
        "emoji": "👻",
        "kind": "equip",
        "hp": 95,
        "atk": 28,
        "defense": 16,
        "spd": 18,
        "crit": 0.06,
        "desc": "HP+95 / 攻撃+28 / 防御+16 / 素早さ+18 / 会心+6%",
    },
    "prism_shield": {
        "name": "虹晶の光盾",
        "emoji": "💎",
        "kind": "equip",
        "hp": 120,
        "atk": 22,
        "defense": 28,
        "spd": 12,
        "crit": 0.05,
        "desc": "HP+120 / 攻撃+22 / 防御+28 / 素早さ+12 / 会心+5%",
    },
    "dragon_fang_blade": {
        "name": "古竜の牙剣",
        "emoji": "🐉",
        "kind": "equip",
        "hp": 125,
        "atk": 38,
        "defense": 22,
        "spd": 20,
        "crit": 0.08,
        "desc": "HP+125 / 攻撃+38 / 防御+22 / 素早さ+20 / 会心+8%",
    },
    "astral_crown": {
        "name": "星海神の冠",
        "emoji": "🌌",
        "kind": "equip",
        "hp": 160,
        "atk": 44,
        "defense": 32,
        "spd": 26,
        "crit": 0.09,
        "desc": "最上級装備：HP+160 / 攻撃+44 / 防御+32 / 素早さ+26 / 会心+9%",
    },
    "nightmare_crest": {
        "name": "悪夢の覇王紋章",
        "emoji": "😈",
        "kind": "equip",
        "hp": 165,
        "atk": 46,
        "defense": 34,
        "spd": 26,
        "crit": 0.10,
        "desc": "激強レイド討伐証：HP+165 / 攻撃+46 / 防御+34 / 素早さ+26 / 会心+10%",
    },
    "ultima_orb": {
        "name": "創世神のアルテマオーブ",
        "emoji": "👑",
        "kind": "equip",
        "hp": 180,
        "atk": 52,
        "defense": 38,
        "spd": 30,
        "crit": 0.11,
        "desc": "HP300万ワールドボス討伐証：HP+180 / 攻撃+52 / 防御+38 / 素早さ+30 / 会心+11%",
    },
    # 追加8ダンジョン素材
    "amber_stone": {"name": "琥珀の炎晶", "emoji": "🪨", "kind": "material", "desc": "琥珀の渓谷で採掘される熱い宝石"},
    "coral_gem": {"name": "深海珊瑚の宝珠", "emoji": "🪸", "kind": "material", "desc": "珊瑚の深海溝で輝く碧い宝珠"},
    "world_leaf": {"name": "古樹の翠葉", "emoji": "🍃", "kind": "material", "desc": "翠緑の古樹聖域に宿る生命の葉"},
    "storm_core": {"name": "雷嵐の核", "emoji": "🌩️", "kind": "material", "desc": "暴風の雷尖塔に封じられた稲妻の核"},
    "crimson_chalice": {"name": "紅月の聖杯", "emoji": "🩸", "kind": "material", "desc": "紅月の古城砦に眠る妖しい聖杯"},
    "star_ingot": {"name": "星火の神鉄", "emoji": "☄️", "kind": "material", "desc": "星火の鍛冶神殿で鍛えられた神鋼"},
    "zero_fragment": {"name": "零次元の断片", "emoji": "🌀", "kind": "material", "desc": "零次元の狭間に漂う時空の欠片"},
    "genesis_prism": {"name": "創世のプリズム", "emoji": "💎", "kind": "material", "desc": "創世神の玉座に輝く七色の結晶"},
    "halloween_cape": {
        "name": "仮装の魔法マント",
        "emoji": "🎃",
        "kind": "equip",
        "hp": 115,
        "atk": 30,
        "defense": 20,
        "spd": 16,
        "crit": 0.09,
        "desc": "ハロウィン限定装備：HP+115 / 攻撃+30 / 防御+20 / 会心+9%",
    },
    "newyear_amulet": {
        "name": "招福の黄金お守り",
        "emoji": "🎍",
        "kind": "equip",
        "hp": 135,
        "atk": 32,
        "defense": 26,
        "spd": 18,
        "crit": 0.10,
        "desc": "お正月限定装備：HP+135 / 攻撃+32 / 防御+26 / 会心+10%",
    },
    # ダンジョン限定「スキル書」（所持していると /pet skill で秘伝スキルを習得可能）
    "book_vampire": {
        "name": "吸血の秘伝書",
        "emoji": "📖",
        "kind": "skill_book",
        "desc": "【秘伝スキル解放】🩸 紅月の吸血牙（与ダメのHP吸収）を /pet skill で習得可能",
    },
    "book_aegis": {
        "name": "絶対障壁の秘伝書",
        "emoji": "📖",
        "kind": "skill_book",
        "desc": "【秘伝スキル解放】🔰 古代の星盾バリア（開幕ダメージ吸収障壁）を /pet skill で習得可能",
    },
    "book_venom": {
        "name": "猛毒の秘伝書",
        "emoji": "📖",
        "kind": "skill_book",
        "desc": "【秘伝スキル解放】☠️ 紫煙の猛毒刃（猛毒付与＆毎T継続ダメ）を /pet skill で習得可能",
    },
    "book_paralysis": {
        "name": "雷霆麻痺の秘伝書",
        "emoji": "📖",
        "kind": "skill_book",
        "desc": "【秘伝スキル解放】⚡ 天罰の雷鎖（スタン付与＆会心UP）を /pet skill で習得可能",
    },
    "book_reflect": {
        "name": "反射結界の秘伝書",
        "emoji": "📖",
        "kind": "skill_book",
        "desc": "【秘伝スキル解放】🪞 月鏡の反射結界（被ダメ反射＆防御UP）を /pet skill で習得可能",
    },
    "book_genesis": {
        "name": "創世神域の秘伝書",
        "emoji": "📖",
        "kind": "skill_book",
        "desc": "【秘伝スキル解放】👑 創世の光輪・ジェネシスオーラ（全ステ+吸血+障壁+奥義）を習得可能",
    },
}

DUNGEONS: dict[str, dict] = {
    "forest": {
        "name": "🌲 はじまりの森",
        "rec_level": 1,
        "waves": [
            ("森スライム", "🟢", 70, 14, 6),
            ("いたずらゴブリン", "👺", 95, 18, 8),
        ],
        "boss": ("森の番人トレント", "🌳", 200, 29, 15),
        "reward_food": 2,
        "reward_xp": 2,
        "material": "forest_crystal",
        "equip": "forest_collar",
        "equip_chance": 0.25,
    },
    "ruins": {
        "name": "🏛️ 古代の遺跡",
        "rec_level": 15,
        "waves": [
            ("石像ゴーレム", "🪨", 180, 32, 18),
            ("遺跡の亡霊", "👻", 210, 38, 16),
        ],
        "boss": ("古代守護者ガーディアン", "🗿", 460, 58, 30),
        "reward_food": 3,
        "reward_xp": 4,
        "material": "ancient_gear",
        "equip": "ancient_armor",
        "equip_chance": 0.25,
    },
    "volcano": {
        "name": "🌋 紅蓮の火山",
        "rec_level": 35,
        "waves": [
            ("溶岩ハウンド", "🔥", 360, 62, 30),
            ("マグマドレイク", "🦎", 420, 72, 36),
        ],
        "boss": ("紅蓮竜イグニス", "🐉", 980, 114, 58),
        "reward_food": 4,
        "reward_xp": 6,
        "material": "flame_stone",
        "equip": "flame_claw",
        "equip_chance": 0.28,
    },
    "abyss": {
        "name": "🌌 星屑の深淵",
        "rec_level": 60,
        "waves": [
            ("虚空の騎士", "⚔️", 650, 108, 56),
            ("星喰らいの獣", "🐺", 760, 124, 64),
        ],
        "boss": ("深淵の覇王アビスロード", "👑", 1880, 195, 102),
        "reward_food": 6,
        "reward_xp": 10,
        "material": "star_shard",
        "equip": "star_wings",
        "equip_chance": 0.30,
    },
    "ice_cave": {
        "name": "❄️ 氷晶の洞窟",
        "rec_level": 8,
        "waves": [
            ("氷スライム", "🧊", 120, 22, 11),
            ("吹雪ウルフ", "🐺", 145, 27, 13),
        ],
        "boss": ("氷結の雪女帝ユキメ", "❄️", 310, 44, 22),
        "reward_food": 3,
        "reward_xp": 3,
        "material": "ice_crystal",
        "equip": "frost_brooch",
        "equip_chance": 0.25,
    },
    "sea_temple": {
        "name": "🌊 蒼海の海底神殿",
        "rec_level": 25,
        "waves": [
            ("珊瑚の守護兵", "🦀", 260, 46, 24),
            ("深海セイレーン", "🧜", 300, 54, 26),
        ],
        "boss": ("深海王クラーケン", "🐙", 710, 84, 43),
        "reward_food": 4,
        "reward_xp": 5,
        "material": "sea_pearl",
        "equip": "ocean_trident",
        "equip_chance": 0.26,
    },
    "sakura_maze": {
        "name": "🌸 幽玄の桜迷宮",
        "rec_level": 45,
        "waves": [
            ("桜吹雪の侍", "⚔️", 480, 82, 42),
            ("朧月の妖猫", "🐱", 540, 92, 46),
        ],
        "boss": ("夜桜の妖狐・九重", "🦊", 1280, 145, 74),
        "reward_food": 5,
        "reward_xp": 8,
        "material": "sakura_petal",
        "equip": "sakura_kimono",
        "equip_chance": 0.28,
    },
    "sky_castle": {
        "name": "⚡ 雷鳴の天空城",
        "rec_level": 55,
        "waves": [
            ("雷雲のワルキューレ", "⚡", 580, 98, 50),
            ("白銀の天馬騎士", "🦄", 660, 112, 56),
        ],
        "boss": ("雷帝グリフォン・ゼウス", "🦅", 1560, 174, 88),
        "reward_food": 5,
        "reward_xp": 9,
        "material": "thunder_orb",
        "equip": "thunder_blade",
        "equip_chance": 0.28,
    },
    "clock_tower": {
        "name": "🌙 月影の時計塔",
        "rec_level": 75,
        "waves": [
            ("歯車の魔導人形", "⚙️", 840, 136, 70),
            ("月蝕の暗殺者", "🗡️", 940, 154, 76),
        ],
        "boss": ("時空の番人クロノス", "⏳", 2480, 242, 120),
        "reward_food": 7,
        "reward_xp": 13,
        "material": "moon_sand",
        "equip": "chronos_cloak",
        "equip_chance": 0.32,
    },
    "arcadia": {
        "name": "👑 創世の神殿・アルカディア",
        "rec_level": 90,
        "waves": [
            ("熾天使の近衛兵", "👼", 1120, 174, 88),
            ("星界の双龍", "🐉", 1280, 196, 98),
        ],
        "boss": ("創世の聖龍セラフィム", "🌟", 3360, 305, 154),
        "reward_food": 9,
        "reward_xp": 18,
        "material": "celestial_core",
        "equip": "celestial_regalia",
        "equip_chance": 0.35,
    },
    # 追加6ダンジョン（全16種）
    "mushroom_grove": {
        "name": "🍄 きのこの胞子森",
        "rec_level": 5,
        "waves": [
            ("ぴょんこキノコ", "🍄", 95, 18, 8),
            ("ねむり胞子鳥", "🦉", 120, 22, 10),
        ],
        "boss": ("胞子王マッシュキング", "👑", 255, 36, 18),
        "reward_food": 2,
        "reward_xp": 3,
        "material": "spore_cap",
        "equip": "spore_charm",
        "equip_chance": 0.25,
    },
    "desert_pyramid": {
        "name": "🏜️ 灼熱の砂漠神殿",
        "rec_level": 20,
        "waves": [
            ("砂塵スカラベ", "🪲", 220, 38, 20),
            ("ファラオの番兵", "⚔️", 255, 44, 22),
        ],
        "boss": ("太陽の守護者スフィンクス", "🦁", 590, 72, 36),
        "reward_food": 3,
        "reward_xp": 5,
        "material": "sun_ruby",
        "equip": "sun_ankh",
        "equip_chance": 0.26,
    },
    "haunted_manor": {
        "name": "👻 霧の幽霊屋敷",
        "rec_level": 30,
        "waves": [
            ("ランタンゴースト", "🎃", 310, 54, 26),
            ("銀鎧のデュラハン", "🛡️", 360, 62, 30),
        ],
        "boss": ("紅月の伯爵ドラキュラ", "🦇", 840, 100, 48),
        "reward_food": 4,
        "reward_xp": 6,
        "material": "phantom_silk",
        "equip": "phantom_ring",
        "equip_chance": 0.27,
    },
    "crystal_mine": {
        "name": "💎 虹色の水晶鉱山",
        "rec_level": 40,
        "waves": [
            ("クリスタルゴーレム", "💎", 430, 72, 40),
            ("閃光の宝石獣", "✨", 490, 82, 44),
        ],
        "boss": ("輝晶竜プリズムドラゴン", "🐉", 1150, 130, 68),
        "reward_food": 5,
        "reward_xp": 7,
        "material": "prism_gem",
        "equip": "prism_shield",
        "equip_chance": 0.28,
    },
    "dragon_valley": {
        "name": "🐉 竜王の渓谷",
        "rec_level": 65,
        "waves": [
            ("紅翼のワイバーン", "🔥", 720, 120, 62),
            ("嵐纏う古竜騎士", "⚔️", 820, 136, 68),
        ],
        "boss": ("覇炎の古竜ヴリトラ", "🐉", 2160, 218, 110),
        "reward_food": 6,
        "reward_xp": 11,
        "material": "dragon_scale",
        "equip": "dragon_fang_blade",
        "equip_chance": 0.30,
    },
    "astral_sea": {
        "name": "🌌 終焉の星海・アストラル",
        "rec_level": 100,
        "waves": [
            ("星界の審判者", "✨", 1300, 195, 98),
            ("銀河喰らいの巨獣", "🐺", 1480, 215, 108),
        ],
        "boss": ("星界神オメガ・アストレア", "🌌", 3850, 335, 165),
        "reward_food": 10,
        "reward_xp": 20,
        "material": "astral_essence",
        "equip": "astral_crown",
        "equip_chance": 0.35,
    },
    # 追加8ダンジョン（全24種）
    "amber_canyon": {
        "name": "🏜️ 琥珀の渓谷",
        "rec_level": 22,
        "waves": [
            ("琥珀の岩トカゲ", "🦎", 240, 44, 24),
            ("炎塵のワイバーン", "🐉", 280, 50, 26),
        ],
        "boss": ("渓谷の覇王・アンバーレックス", "🦖", 760, 82, 42),
        "reward_food": 5,
        "reward_xp": 6,
        "material": "amber_stone",
        "equip": "flame_claw",
        "equip_chance": 0.22,
    },
    "coral_abyss": {
        "name": "🪸 珊瑚の深海溝",
        "rec_level": 32,
        "waves": [
            ("深海の蒼クラゲ", "🪼", 350, 60, 34),
            ("珊瑚鎧の海竜", "🐉", 400, 68, 38),
        ],
        "boss": ("海溝の女王・コーラルセイレーン", "🧜", 1080, 112, 58),
        "reward_food": 6,
        "reward_xp": 8,
        "material": "coral_gem",
        "equip": "ocean_trident",
        "equip_chance": 0.24,
    },
    "emerald_sanctum": {
        "name": "🌳 翠緑の古樹聖域",
        "rec_level": 48,
        "waves": [
            ("聖域の古樹兵", "🪵", 560, 92, 52),
            ("翠翼の精霊獣", "🦌", 640, 102, 56),
        ],
        "boss": ("大樹神・エメラルドトレント", "🌳", 1680, 160, 84),
        "reward_food": 7,
        "reward_xp": 11,
        "material": "world_leaf",
        "equip": "sakura_blade",
        "equip_chance": 0.26,
    },
    "storm_spire": {
        "name": "🌩️ 暴風の雷尖塔",
        "rec_level": 58,
        "waves": [
            ("雷雲のグリフォン", "🦅", 700, 114, 60),
            ("蒼雷の魔導鎧", "⚡", 790, 126, 66),
        ],
        "boss": ("嵐帝・テンペストヴァルキリー", "🌩️", 2150, 198, 98),
        "reward_food": 8,
        "reward_xp": 13,
        "material": "storm_core",
        "equip": "thunder_blade",
        "equip_chance": 0.28,
    },
    "blood_citadel": {
        "name": "🩸 紅月の古城砦",
        "rec_level": 68,
        "waves": [
            ("紅月の血騎士", "🦇", 860, 138, 70),
            ("真紅の魔公爵", "🧛", 960, 150, 76),
        ],
        "boss": ("紅月皇帝・ブラッドノスフェラトゥ", "🩸", 2650, 238, 118),
        "reward_food": 9,
        "reward_xp": 15,
        "material": "crimson_chalice",
        "equip": "chronos_cloak",
        "equip_chance": 0.30,
    },
    "starlight_forge": {
        "name": "☄️ 星火の鍛冶神殿",
        "rec_level": 78,
        "waves": [
            ("星鉄の自動人形", "🤖", 1020, 160, 84),
            ("紅蓮炉の炎神官", "🔥", 1140, 174, 90),
        ],
        "boss": ("鍛冶神・ヘファイストスΩ", "☄️", 3100, 275, 136),
        "reward_food": 9,
        "reward_xp": 17,
        "material": "star_ingot",
        "equip": "dragon_fang_blade",
        "equip_chance": 0.32,
    },
    "zero_dimension": {
        "name": "🌀 零次元の狭間",
        "rec_level": 92,
        "waves": [
            ("虚空の監視者", "👁️", 1220, 186, 94),
            ("次元喰らいの黒竜", "🐉", 1380, 206, 104),
        ],
        "boss": ("零次元の支配者・ゼロアビス", "🌀", 3650, 320, 158),
        "reward_food": 10,
        "reward_xp": 19,
        "material": "zero_fragment",
        "equip": "nightmare_crest",
        "equip_chance": 0.34,
    },
    "genesis_throne": {
        "name": "👑 創世神の玉座",
        "rec_level": 100,
        "waves": [
            ("創世の熾天使", "👼", 1420, 212, 106),
            ("星界守護の双龍", "🐉", 1600, 232, 118),
        ],
        "boss": ("創世神・アルテマエデン", "👑", 4400, 365, 182),
        "reward_food": 12,
        "reward_xp": 24,
        "material": "genesis_prism",
        "equip": "ultima_orb",
        "equip_chance": 0.38,
    },
}

# リスダム宇宙要塞ダンジョン（全6ステージ：/risudam dungeon 専用）
GUNDAM_DUNGEONS: dict[str, dict] = {
    "space_solomon": {
        "name": "🛰️ どんぐり軌道要塞・攻略戦",
        "rec_level": 35,
        "waves": [
            ("量産型ナッツドローン隊", "🟢", 420, 74, 40),
            ("三連星ジェットリス部隊", "🟣", 520, 88, 46),
        ],
        "boss": ("巨大機甲要塞・アコーン試作型", "🛰️", 1480, 142, 74),
        "reward_food": 7,
        "reward_xp": 10,
        "material": "gundarium_alloy",
        "equip": "beam_saber",
        "equip_chance": 0.30,
    },
    "space_abaoaqu": {
        "name": "🔴 紅蓮の星間防衛線",
        "rec_level": 55,
        "waves": [
            ("真紅の親衛リス隊", "🔴", 680, 112, 58),
            ("星晶ビット試験機", "🔮", 790, 128, 66),
        ],
        "boss": ("紅蓮の星間司令機・クリムゾンコア", "🔴", 2300, 210, 104),
        "reward_food": 8,
        "reward_xp": 14,
        "material": "psycho_shard",
        "equip": "all_range_funnel",
        "equip_chance": 0.32,
    },
    "space_axis": {
        "name": "☄️ 流星群・巨大隕石阻止戦",
        "rec_level": 72,
        "waves": [
            ("流星迎撃ドローン隊", "⚡", 920, 148, 76),
            ("星晶共鳴実験機", "💜", 1060, 166, 84),
        ],
        "boss": ("紅炎の隕石機甲・メテオロードΩ", "☄️", 3050, 268, 134),
        "reward_food": 9,
        "reward_xp": 17,
        "material": "psycho_shard",
        "equip": "i_field_gen",
        "equip_chance": 0.32,
    },
    "space_angel_halo": {
        "name": "🕊️ 天空要塞セラフィム",
        "rec_level": 82,
        "waves": [
            ("自律型スタードール軍団", "🤖", 1120, 176, 88),
            ("白翼システム迎撃機", "🕊️", 1260, 194, 96),
        ],
        "boss": ("白翼の星天使・セラフコアΩ", "💥", 3550, 312, 150),
        "reward_food": 10,
        "reward_xp": 19,
        "material": "solar_core",
        "equip": "twin_buster_rifle",
        "equip_chance": 0.34,
    },
    "space_messiah": {
        "name": "🌙 月面エネルギー基地・決戦",
        "rec_level": 90,
        "waves": [
            ("月光ビット防衛隊", "🪽", 1280, 198, 98),
            ("星核リンク防衛ドローン", "💠", 1420, 216, 108),
        ],
        "boss": ("月光殲滅要塞・ルナキャノンコア", "🌙", 4100, 348, 168),
        "reward_food": 11,
        "reward_xp": 22,
        "material": "permet_crystal",
        "equip": "twin_satellite_cannon",
        "equip_chance": 0.35,
    },
    "space_laplace": {
        "name": "🦋 最終宙域・星塵の繭",
        "rec_level": 100,
        "waves": [
            ("星光魚雷・自律艦隊", "⚛️", 1480, 224, 112),
            ("古代星域の守護機・パピヨンX", "🦋", 1680, 246, 124),
        ],
        "boss": ("創世虹翼機・パピヨンアルテマ", "🦋", 4800, 385, 192),
        "reward_food": 12,
        "reward_xp": 26,
        "material": "nanomachine_dust",
        "equip": "moonlight_butterfly_unit",
        "equip_chance": 0.38,
    },
}

RISUDAM_DUNGEONS = GUNDAM_DUNGEONS

ALL_DUNGEONS: dict[str, dict] = {**DUNGEONS, **GUNDAM_DUNGEONS}

RAID_TIERS: dict[str, dict] = {
    "normal": {
        "name": "🐉 暴走した森竜",
        "subtitle": "中級レイド（推奨 Lv.10〜 / みんなで協力）",
        "max_hp": 1800,
        "defense": 18,
        "duration_sec": 300,
        "reward_food": 4,
        "reward_xp": 4,
        "mvp_food": 2,
        "mvp_xp": 2,
        "drop_item": "premium_food",
        "color": 0x2ECC71,
    },
    "hard": {
        "name": "🔥 煉獄の魔獣フェンリル",
        "subtitle": "上級レイド（推奨 Lv.30〜 / みんなで協力）",
        "max_hp": 4500,
        "defense": 36,
        "duration_sec": 300,
        "reward_food": 6,
        "reward_xp": 7,
        "mvp_food": 3,
        "mvp_xp": 3,
        "drop_item": "premium_food",
        "color": 0xE67E22,
    },
    "ex": {
        "name": "🌌 星界の古龍アストラル",
        "subtitle": "EXレイド（推奨 Lv.50〜 / 総力戦）",
        "max_hp": 10000,
        "defense": 60,
        "duration_sec": 300,
        "reward_food": 8,
        "reward_xp": 12,
        "mvp_food": 4,
        "mvp_xp": 5,
        "drop_item": "star_wings",
        "color": 0x9B59B6,
    },
    # 記念日限定ボス
    "christmas": {
        "name": "🎅 聖夜の大雪だるまサンタ",
        "subtitle": "🎄 クリスマス限定ボス（特別装備『聖夜のサンタ帽』ドロップ！）",
        "max_hp": 3200,
        "defense": 24,
        "duration_sec": 300,
        "reward_food": 6,
        "reward_xp": 8,
        "mvp_food": 3,
        "mvp_xp": 4,
        "drop_item": "santa_hat",
        "color": 0xE74C3C,
    },
    "birthday": {
        "name": "🎂 祝福のバースデーケーキ竜",
        "subtitle": "🎉 誕生日限定ボス（特別装備『祝福の王冠』ドロップ！）",
        "max_hp": 3200,
        "defense": 24,
        "duration_sec": 300,
        "reward_food": 6,
        "reward_xp": 8,
        "mvp_food": 3,
        "mvp_xp": 4,
        "drop_item": "birthday_crown",
        "color": 0xF39C12,
    },
    "anniversary": {
        "name": "👑 周年記念・星輝の守護神",
        "subtitle": "✨ 周年限定ボス（特別装備『星輝の周年紋章』ドロップ！）",
        "max_hp": 6000,
        "defense": 40,
        "duration_sec": 300,
        "reward_food": 8,
        "reward_xp": 12,
        "mvp_food": 4,
        "mvp_xp": 5,
        "drop_item": "anniversary_crest",
        "color": 0xD4AF37,
    },
    "leviathan": {
        "name": "🌊 深淵の大海蛇リヴァイアサン",
        "subtitle": "中上級レイド（推奨 Lv.18〜 / 蒼海の三叉槍ドロップ！）",
        "max_hp": 3000,
        "defense": 26,
        "duration_sec": 300,
        "reward_food": 5,
        "reward_xp": 6,
        "mvp_food": 2,
        "mvp_xp": 3,
        "drop_item": "ocean_trident",
        "color": 0x2980B9,
    },
    "valhalla": {
        "name": "⚡ 蒼穹の雷龍ヴァルハリア",
        "subtitle": "超級レイド（推奨 Lv.40〜 / 雷鳴の聖剣ドロップ！）",
        "max_hp": 6800,
        "defense": 46,
        "duration_sec": 300,
        "reward_food": 7,
        "reward_xp": 9,
        "mvp_food": 3,
        "mvp_xp": 4,
        "drop_item": "thunder_blade",
        "color": 0xF1C40F,
    },
    "noctis": {
        "name": "🌙 蝕月の魔王ノクティス",
        "subtitle": "極級レイド（推奨 Lv.65〜 / 時空の外套ドロップ！）",
        "max_hp": 14000,
        "defense": 74,
        "duration_sec": 360,
        "reward_food": 9,
        "reward_xp": 15,
        "mvp_food": 4,
        "mvp_xp": 6,
        "drop_item": "chronos_cloak",
        "color": 0x5B2C6F,
    },
    "omega": {
        "name": "🌟 終焉を告げる星神オメガ",
        "subtitle": "神域レイド（推奨 Lv.85〜 / 最強『創世の聖装』ドロップ！）",
        "max_hp": 22000,
        "defense": 96,
        "duration_sec": 420,
        "reward_food": 12,
        "reward_xp": 22,
        "mvp_food": 5,
        "mvp_xp": 8,
        "drop_item": "celestial_regalia",
        "color": 0xF4D03F,
    },
    "halloween": {
        "name": "🎃 ハロウィン・パンプキンロード",
        "subtitle": "🎃 季節限定ボス（特別装備『仮装の魔法マント』ドロップ！）",
        "max_hp": 3500,
        "defense": 26,
        "duration_sec": 300,
        "reward_food": 6,
        "reward_xp": 8,
        "mvp_food": 3,
        "mvp_xp": 4,
        "drop_item": "halloween_cape",
        "color": 0xD35400,
    },
    "newyear": {
        "name": "🎍 お正月・招福の黄金獅子",
        "subtitle": "🎍 新春限定ボス（特別装備『招福の黄金お守り』ドロップ！）",
        "max_hp": 4000,
        "defense": 30,
        "duration_sec": 300,
        "reward_food": 7,
        "reward_xp": 9,
        "mvp_food": 3,
        "mvp_xp": 4,
        "drop_item": "newyear_amulet",
        "color": 0xC0392B,
    },
    # 激強エンドコンテンツレイドボス（3種）
    "nightmare": {
        "name": "😈 悪夢の深淵帝・ナイトメア",
        "subtitle": "【激強・悪夢級】推奨 Lv.90〜・総力戦（📖 創世神域の秘伝書ドロップ！）",
        "max_hp": 55000,
        "defense": 140,
        "duration_sec": 600,
        "reward_food": 14,
        "reward_xp": 26,
        "mvp_food": 6,
        "mvp_xp": 10,
        "drop_item": "book_genesis",
        "color": 0x4A235A,
    },
    "catastrophe": {
        "name": "🔥 滅界の終焉竜・カタストロフィ",
        "subtitle": "【激強・滅界級】推奨 Lv.95〜・総力戦（😈 悪夢の覇王紋章ドロップ！）",
        "max_hp": 85000,
        "defense": 165,
        "duration_sec": 720,
        "reward_food": 16,
        "reward_xp": 30,
        "mvp_food": 7,
        "mvp_xp": 12,
        "drop_item": "nightmare_crest",
        "color": 0x922B21,
    },
    "apocalypse": {
        "name": "🌌 虚無の絶対神・アポカリプス",
        "subtitle": "【超絶・終末級】推奨 Lv.100・サーバー総力戦（🌌 星海神の冠ドロップ！）",
        "max_hp": 130000,
        "defense": 190,
        "duration_sec": 900,
        "reward_food": 20,
        "reward_xp": 38,
        "mvp_food": 10,
        "mvp_xp": 15,
        "drop_item": "astral_crown",
        "color": 0x17202A,
    },
    # 追加レイドボス9種（全24種・最大HP300万ワールドボス！）
    "inferno_titan": {
        "name": "🔥 煉獄の炎巨人・スルト",
        "subtitle": "【上級・炎帝級】推奨 Lv.55〜（🔥 紅蓮の爪ドロップ！）",
        "max_hp": 32000,
        "defense": 105,
        "duration_sec": 480,
        "reward_food": 12,
        "reward_xp": 20,
        "mvp_food": 5,
        "mvp_xp": 8,
        "drop_item": "flame_claw",
        "color": 0xE74C3C,
    },
    "glacier_dragon": {
        "name": "❄️ 永久凍土の氷龍・ファフニール",
        "subtitle": "【超級・氷帝級】推奨 Lv.70〜（🫧 蒼海の三叉槍ドロップ！）",
        "max_hp": 42000,
        "defense": 120,
        "duration_sec": 540,
        "reward_food": 13,
        "reward_xp": 23,
        "mvp_food": 5,
        "mvp_xp": 9,
        "drop_item": "ocean_trident",
        "color": 0x3498DB,
    },
    "eclipse_valkyrie": {
        "name": "🌙 黒蝕の戦乙女・エクリプス",
        "subtitle": "【極級・星蝕級】推奨 Lv.92〜（🌙 時空の外套ドロップ！）",
        "max_hp": 110000,
        "defense": 175,
        "duration_sec": 780,
        "reward_food": 18,
        "reward_xp": 34,
        "mvp_food": 8,
        "mvp_xp": 13,
        "drop_item": "chronos_cloak",
        "color": 0x6C3483,
    },
    "chronos_emperor": {
        "name": "⏳ 時空皇帝・クロノスΩ",
        "subtitle": "【神域・時空級】HP22万・合体技＆連携必須！（📖 創世神域の秘伝書ドロップ！）",
        "max_hp": 220000,
        "defense": 195,
        "duration_sec": 900,
        "reward_food": 20,
        "reward_xp": 42,
        "mvp_food": 10,
        "mvp_xp": 16,
        "drop_item": "book_genesis",
        "color": 0x7D3C98,
    },
    "abyss_leviathan": {
        "name": "🌊 星海災厄・アビスリヴァイア",
        "subtitle": "【神域・災厄級】HP40万・オーバードライブ発動！（😈 悪夢の覇王紋章ドロップ！）",
        "max_hp": 400000,
        "defense": 205,
        "duration_sec": 1080,
        "reward_food": 20,
        "reward_xp": 48,
        "mvp_food": 10,
        "mvp_xp": 18,
        "drop_item": "nightmare_crest",
        "color": 0x1B4F72,
    },
    "radiant_seraph": {
        "name": "✨ 天界熾天使・メタトロン",
        "subtitle": "【天界・審判級】HP65万・サーバー総力戦！（🌌 星海神の冠ドロップ！）",
        "max_hp": 650000,
        "defense": 215,
        "duration_sec": 1200,
        "reward_food": 20,
        "reward_xp": 55,
        "mvp_food": 12,
        "mvp_xp": 20,
        "drop_item": "astral_crown",
        "color": 0xF1C40F,
    },
    "chaos_bahamut": {
        "name": "🐉 混沌覇竜・カオスバハムート",
        "subtitle": "【超絶・100万HP級】連携チェイン＆合体技で撃破せよ！（👑 創世神のアルテマオーブ！）",
        "max_hp": 1000000,
        "defense": 225,
        "duration_sec": 1350,
        "reward_food": 20,
        "reward_xp": 65,
        "mvp_food": 12,
        "mvp_xp": 24,
        "drop_item": "ultima_orb",
        "color": 0x922B21,
    },
    "eternity_void": {
        "name": "🌌 永劫虚無・エターニティゼロ",
        "subtitle": "【超絶・180万HP級】星界最深部の絶対虚無！（👑 創世神のアルテマオーブ！）",
        "max_hp": 1800000,
        "defense": 235,
        "duration_sec": 1500,
        "reward_food": 20,
        "reward_xp": 80,
        "mvp_food": 15,
        "mvp_xp": 28,
        "drop_item": "ultima_orb",
        "color": 0x212F3D,
    },
    "genesis_god": {
        "name": "👑 創世破壊神・アルテマゼウス",
        "subtitle": "【究極ワールドボス・HP300万！】制限30分・全員の連携＆合体技で奇跡を起こせ！",
        "max_hp": 3000000,
        "defense": 250,
        "duration_sec": 1800,
        "reward_food": 20,
        "reward_xp": 120,
        "mvp_food": 20,
        "mvp_xp": 40,
        "drop_item": "ultima_orb",
        "color": 0xFFD700,
    },
}

# 巨大機甲要塞＆エース機レイドボス（全6体：/risudam raid 専用）
GUNDAM_RAIDS: dict[str, dict] = {
    "ma_big_arc": {
        "name": "🛰️ 巨大機甲要塞・アコーンフォートレス",
        "subtitle": "【軌道要塞・HP8万】星光シールド搭載の重装甲要塞（🛡️ 星光シールド発生器ドロップ！）",
        "max_hp": 80000,
        "defense": 150,
        "duration_sec": 600,
        "reward_food": 15,
        "reward_xp": 28,
        "mvp_food": 6,
        "mvp_xp": 10,
        "drop_item": "i_field_gen",
        "color": 0x27AE60,
    },
    "ma_red_comet": {
        "name": "🔴 紅の流星エース機・クリムゾンΩ",
        "subtitle": "【エース機決戦・HP15万】通常の3倍の機動戦！（🪽 星翼ビットファンネルドロップ！）",
        "max_hp": 150000,
        "defense": 175,
        "duration_sec": 780,
        "reward_food": 18,
        "reward_xp": 36,
        "mvp_food": 8,
        "mvp_xp": 14,
        "drop_item": "all_range_funnel",
        "color": 0xE74C3C,
    },
    "ma_psycho_destroyer": {
        "name": "💜 暴走星晶機・クリスタルデストロイ",
        "subtitle": "【星晶暴走・HP35万】星感共鳴バトル！（💥 ツイン・スターバスタードロップ！）",
        "max_hp": 350000,
        "defense": 195,
        "duration_sec": 960,
        "reward_food": 20,
        "reward_xp": 46,
        "mvp_food": 10,
        "mvp_xp": 18,
        "drop_item": "twin_buster_rifle",
        "color": 0x8E44AD,
    },
    "ma_neo_astral": {
        "name": "🌙 月光砲台・ルナアストラルコア",
        "subtitle": "【月光砲決戦・HP80万】オーバードライブ発動！（🌙 ツイン・ムーンキャノンドロップ！）",
        "max_hp": 800000,
        "defense": 215,
        "duration_sec": 1200,
        "reward_food": 20,
        "reward_xp": 60,
        "mvp_food": 12,
        "mvp_xp": 22,
        "drop_item": "twin_satellite_cannon",
        "color": 0x2980B9,
    },
    "ma_devil_colony": {
        "name": "⚛️ 超巨大機動コロニー・アルテマゼロ",
        "subtitle": "【超絶機甲・HP180万】星光魚雷決戦！（⚛️ アストラル・トルピードドロップ！）",
        "max_hp": 1800000,
        "defense": 235,
        "duration_sec": 1500,
        "reward_food": 20,
        "reward_xp": 85,
        "mvp_food": 15,
        "mvp_xp": 30,
        "drop_item": "photon_torpedo",
        "color": 0x34495E,
    },
    "ma_neo_zeon_omega": {
        "name": "🦋 最終決戦機甲神・リスダムΩ",
        "subtitle": "【星界最終決戦・HP350万！】連携＆星塵の蝶翼合体技で撃破せよ！（🦋 星塵の蝶翼ユニット！）",
        "max_hp": 3500000,
        "defense": 255,
        "duration_sec": 1800,
        "reward_food": 20,
        "reward_xp": 135,
        "mvp_food": 20,
        "mvp_xp": 45,
        "drop_item": "moonlight_butterfly_unit",
        "color": 0xFFD700,
    },
}

RISUDAM_RAIDS = GUNDAM_RAIDS

ALL_RAIDS: dict[str, dict] = {**RAID_TIERS, **GUNDAM_RAIDS}


def is_battle_time(settings: PetGuildSettings, now: datetime | None = None) -> bool:
    """現在時刻（日本時間）が設定されたバトルタイム内かどうかを返す。"""
    if settings.battle_start_hour is None or settings.battle_end_hour is None:
        return False
    current = now.astimezone(JST) if now is not None else datetime.now(JST)
    hour = current.hour
    start = int(settings.battle_start_hour)
    end = int(settings.battle_end_hour)
    if start == end:
        return True
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


@dataclass(frozen=True)
class CombatStats:
    max_hp: int
    atk: int
    defense: int
    spd: int
    crit_rate: float
    skill_name: str
    skill_emoji: str
    stage_name: str
    equip_label: str = "なし"
    support_skill_name: str = "聖光の癒やし・ルミエール"
    job_name: str = "勇者"
    equipped_skill_labels: str = "なし"
    # 特殊効果スキル合算値
    lifesteal_rate: float = 0.0
    barrier_ratio: float = 0.0
    regen_ratio: float = 0.0
    reflect_rate: float = 0.0
    poison_chance: float = 0.0
    burn_chance: float = 0.0
    stun_chance: float = 0.0
    status_resist: float = 0.0
    element: str = "fire"
    sphere_unlocked: int = 1
    sphere_completed: bool = False


def compute_combat_stats(
    pet: Pet,
    equipped_key: str | None = None,
    *,
    job_key: str | None = None,
    job_level: int = 1,
    equipped_skills: dict[str, int] | list[str] | tuple[str, ...] | None = None,
    sphere_nodes: list[str] | set[str] | tuple[str, ...] | None = None,
) -> CombatStats:
    """ペットのレベル・進化段階・種族・ジョブ・愛着度・装備・装備スキル・スフィア盤から戦闘ステータスを算出する。"""
    from utils.pet_jobs import ALL_JOBS, get_job_info
    from utils.pet_skills import PET_SKILLS, is_skill_usable_for_job, skill_level_mult
    from utils.pet_sphere import lookup_pet_sphere_nodes, summarize_sphere_bonuses
    from utils.pet_traits import get_nature

    spec = SPECIES_COMBAT.get(pet.species, SPECIES_COMBAT["dog"])
    lv = pet.level
    stage = evolution_stage(lv)
    stage_mult = {1: 1.0, 2: 1.15, 3: 1.35}[stage]
    bond_mult = 1.0 + (max(0.0, min(100.0, pet.happiness)) / 100.0) * 0.15
    cond_mult = 0.88 if (pet.hunger < 15 or pet.energy < 15) else 1.0

    jlv = max(1, int(job_level))
    job_lv_mult = 1.0 + (jlv - 1) * 0.015
    jinfo = get_job_info(job_key) if (job_key and job_key in ALL_JOBS) else None

    nat = get_nature(getattr(pet, "nature", "serious"))
    shiny_mult = 1.04 if getattr(pet, "is_shiny", False) else 1.0
    iv_mult = 1.0 + max(0, min(10, int(getattr(pet, "iv_bonus", 0)))) * 0.01
    awakening_mult = 1.0 + max(0, min(5, int(getattr(pet, "awakening", 0)))) * 0.04

    total_mult = stage_mult * bond_mult * cond_mult * job_lv_mult * shiny_mult * iv_mult * awakening_mult
    hp_m = spec["hp_mult"] * (float(jinfo["hp_mult"]) if jinfo else 1.0) * nat.hp_mult
    atk_m = spec["atk_mult"] * (float(jinfo["atk_mult"]) if jinfo else 1.0) * nat.atk_mult
    def_m = spec["def_mult"] * (float(jinfo["def_mult"]) if jinfo else 1.0) * nat.def_mult
    spd_m = spec["spd_mult"] * (float(jinfo["spd_mult"]) if jinfo else 1.0) * nat.spd_mult

    max_hp = int(round((110 + lv * 14) * hp_m * total_mult))
    atk = int(round((22 + lv * 3.4) * atk_m * total_mult))
    defense = int(round((10 + lv * 1.8) * def_m * total_mult))
    spd = int(round((16 + lv * 1.4) * spd_m * stage_mult * awakening_mult))
    crit_rate = 0.08 + spec["crit_bonus"] + (float(jinfo["crit_bonus"]) if jinfo else 0.0) + (pet.happiness / 100.0) * 0.08

    equip_label = "なし"
    if equipped_key and equipped_key in ITEMS and ITEMS[equipped_key]["kind"] == "equip":
        eq = ITEMS[equipped_key]
        max_hp += int(eq.get("hp", 0))
        atk += int(eq.get("atk", 0))
        defense += int(eq.get("defense", 0))
        spd += int(eq.get("spd", 0))
        crit_rate += float(eq.get("crit", 0.0))
        equip_label = f"{eq['emoji']} {eq['name']}"

    skill_name = str(jinfo["skill_name"]) if jinfo else str(spec["skill_name"])
    skill_emoji = str(jinfo["emoji"]) if jinfo else str(spec["skill_emoji"])
    eq_skill_names: list[str] = []
    lifesteal_rate = 0.0
    barrier_ratio = 0.0
    regen_ratio = 0.0
    reflect_rate = 0.0
    poison_chance = 0.0
    burn_chance = 0.0
    stun_chance = 0.0
    status_resist = 0.0

    if equipped_skills:
        skill_items = (
            list(equipped_skills.items())
            if isinstance(equipped_skills, dict)
            else [(k, 1) for k in equipped_skills]
        )
        hp_s, atk_s, def_s, spd_s = 1.0, 1.0, 1.0, 1.0
        for sk_key, sk_lv in skill_items:
            sk = PET_SKILLS.get(sk_key)
            if sk is None:
                continue
            if sk.job_family and job_key and not is_skill_usable_for_job(sk, job_key):
                continue
            lm = skill_level_mult(sk_lv)
            hp_s += sk.hp_mult * lm
            atk_s += sk.atk_mult * lm
            def_s += sk.def_mult * lm
            spd_s += sk.spd_mult * lm
            crit_rate += sk.crit_bonus * lm
            lifesteal_rate += sk.lifesteal_rate * lm
            barrier_ratio += sk.barrier_ratio * lm
            regen_ratio += sk.regen_ratio * lm
            reflect_rate += sk.reflect_rate * lm
            poison_chance += sk.poison_chance * lm
            burn_chance += sk.burn_chance * lm
            stun_chance += sk.stun_chance * lm
            status_resist += sk.status_resist * lm
            if sk.override_skill_name:
                skill_name = sk.override_skill_name
            if sk.override_skill_emoji:
                skill_emoji = sk.override_skill_emoji
            lv_tag = f"Lv.{sk_lv}" if int(sk_lv) > 1 else ""
            eq_skill_names.append(f"{sk.emoji}{sk.name}{lv_tag}")
        max_hp = int(round(max_hp * hp_s))
        atk = int(round(atk * atk_s))
        defense = int(round(defense * def_s))
        spd = int(round(spd * spd_s))

    # 星界スフィア盤ボーナス反映
    s_nodes = sphere_nodes if sphere_nodes is not None else lookup_pet_sphere_nodes(pet.guild_id, pet.user_id, pet.slot)
    sb = summarize_sphere_bonuses(s_nodes)
    max_hp = int(round((max_hp + sb.hp) * (1.0 + sb.all_pct + sb.hp_pct)))
    atk = int(round((atk + sb.atk) * (1.0 + sb.all_pct + sb.atk_pct)))
    defense = int(round((defense + sb.defense) * (1.0 + sb.all_pct + sb.def_pct)))
    spd = int(round((spd + sb.spd) * (1.0 + sb.all_pct + sb.spd_pct)))
    crit_rate += sb.crit
    lifesteal_rate += sb.lifesteal
    barrier_ratio += sb.barrier
    regen_ratio += sb.regen
    status_resist += sb.status_resist

    return CombatStats(
        max_hp=max(50, max_hp),
        atk=max(10, atk),
        defense=max(5, defense),
        spd=max(8, spd),
        crit_rate=min(0.55, crit_rate),
        skill_name=skill_name,
        skill_emoji=skill_emoji,
        stage_name=growth_stage(lv, pet.species),
        equip_label=equip_label,
        support_skill_name=str(jinfo["support_skill"]) if jinfo else str(spec.get("support_skill", "聖光の癒やし・ルミエール")),
        job_name=str(jinfo["name"]) if jinfo else str(spec.get("job_name", "勇者")),
        equipped_skill_labels=" / ".join(eq_skill_names) if eq_skill_names else "なし",
        lifesteal_rate=min(0.35, lifesteal_rate),
        barrier_ratio=min(0.40, barrier_ratio),
        regen_ratio=min(0.18, regen_ratio),
        reflect_rate=min(0.30, reflect_rate),
        poison_chance=min(0.60, poison_chance),
        burn_chance=min(0.60, burn_chance),
        stun_chance=min(0.30, stun_chance),
        status_resist=min(0.80, status_resist),
        element=pet.element,
        sphere_unlocked=sb.unlocked_count,
        sphere_completed=sb.completed,
    )


# ダンジョン限定 幻のりすモン召喚晶ドロップテーブル: (crystal_item_key, base_rate)
DUNGEON_PET_DROPS: dict[str, tuple[str, float]] = {
    "forest": ("crystal_sylphy", 0.03),
    "mushroom_grove": ("crystal_sylphy", 0.04),
    "sakura_maze": ("crystal_sylphy", 0.06),
    "ice_cave": ("crystal_luminas", 0.04),
    "sea_temple": ("crystal_luminas", 0.05),
    "volcano": ("crystal_ignis", 0.05),
    "desert_pyramid": ("crystal_ignis", 0.05),
    "dragon_valley": ("crystal_ignis", 0.07),
    "ruins": ("crystal_seraphia", 0.04),
    "haunted_manor": ("crystal_seraphia", 0.05),
    "abyss": ("crystal_seraphia", 0.07),
    "clock_tower": ("crystal_seraphia", 0.07),
    "sky_castle": ("crystal_mewra", 0.06),
    "crystal_mine": ("crystal_mewra", 0.06),
    "arcadia": ("crystal_mewra", 0.08),
    "astral_sea": ("crystal_mewra", 0.08),
    # 追加8ダンジョン
    "amber_canyon": ("crystal_ignis", 0.04),
    "coral_abyss": ("crystal_luminas", 0.05),
    "emerald_sanctum": ("crystal_sylphy", 0.06),
    "storm_spire": ("crystal_mewra", 0.06),
    "blood_citadel": ("crystal_seraphia", 0.07),
    "starlight_forge": ("crystal_ignis", 0.07),
    "zero_dimension": ("crystal_seraphia", 0.08),
    "genesis_throne": ("crystal_mewra", 0.10),
    # 宇宙要塞ダンジョン6種（SD機体コアドロップ！）
    "space_solomon": ("crystal_rx_stella", 0.12),
    "space_abaoaqu": ("crystal_crimson_z", 0.12),
    "space_axis": ("crystal_psycho_unicorn", 0.14),
    "space_angel_halo": ("crystal_zero_wing", 0.14),
    "space_messiah": ("crystal_freedom_wing", 0.15),
    "space_laplace": ("crystal_turn_butterfly", 0.16),
}

# レイドボス限定 幻のりすモン召喚晶ドロップテーブル: (crystal_item_key, base_rate)
RAID_PET_DROPS: dict[str, tuple[str, float]] = {
    "normal": ("crystal_sylphy", 0.06),
    "hard": ("crystal_ignis", 0.07),
    "ex": ("crystal_mewra", 0.10),
    "legend": ("crystal_seraphia", 0.09),
    "leviathan": ("crystal_luminas", 0.08),
    "valhalla": ("crystal_mewra", 0.09),
    "noctis": ("crystal_seraphia", 0.11),
    "omega": ("crystal_mewra", 0.12),
    "christmas": ("crystal_mewra", 0.08),
    "birthday": ("crystal_mewra", 0.08),
    "anniversary": ("crystal_mewra", 0.10),
    "halloween": ("crystal_seraphia", 0.08),
    "newyear": ("crystal_ignis", 0.08),
    # 激強レイドボスは高確率
    "nightmare": ("crystal_seraphia", 0.14),
    "catastrophe": ("crystal_ignis", 0.16),
    "apocalypse": ("crystal_mewra", 0.18),
    # 追加9レイドボス
    "inferno_titan": ("crystal_ignis", 0.10),
    "glacier_dragon": ("crystal_luminas", 0.11),
    "eclipse_valkyrie": ("crystal_seraphia", 0.15),
    "chronos_emperor": ("crystal_seraphia", 0.17),
    "abyss_leviathan": ("crystal_luminas", 0.19),
    "radiant_seraph": ("crystal_mewra", 0.20),
    "chaos_bahamut": ("crystal_ignis", 0.22),
    "eternity_void": ("crystal_seraphia", 0.24),
    "genesis_god": ("crystal_mewra", 0.25),
    # 巨大MAレイドボス6種（SD機体コアドロップ！）
    "ma_big_arc": ("crystal_rx_stella", 0.18),
    "ma_red_comet": ("crystal_crimson_z", 0.20),
    "ma_psycho_destroyer": ("crystal_aerial_gund", 0.22),
    "ma_neo_astral": ("crystal_double_x", 0.24),
    "ma_devil_colony": ("crystal_zero_wing", 0.26),
    "ma_neo_zeon_omega": ("crystal_turn_butterfly", 0.28),
}


def roll_dungeon_pet_drop(difficulty_key: str, *, battle_time: bool = False) -> str | None:
    """ダンジョンクリア時に幻のりすモン召喚晶のドロップを抽選する。"""
    entry = DUNGEON_PET_DROPS.get(difficulty_key)
    if entry is None:
        return None
    item_key, base_rate = entry
    rate = min(0.25, base_rate * (1.5 if battle_time else 1.0))
    return item_key if random.random() < rate else None


def roll_raid_pet_drop(tier_key: str, *, is_mvp: bool = False) -> str | None:
    """レイドボス討伐時に幻のりすモン召喚晶のドロップを抽選する（MVPは+5%）。"""
    entry = RAID_PET_DROPS.get(tier_key)
    if entry is None:
        return None
    item_key, base_rate = entry
    rate = min(0.30, base_rate + (0.05 if is_mvp else 0.0))
    return item_key if random.random() < rate else None


def combat_power(stats: CombatStats) -> int:
    """ペットの総合戦闘力（CP）を算出する。"""
    return int(
        round(
            stats.max_hp * 0.35
            + stats.atk * 2.4
            + stats.defense * 1.8
            + stats.spd * 1.6
            + stats.crit_rate * 400
        )
    )


def hp_bar(current: int, maximum: int, width: int = 12) -> str:
    ratio = max(0.0, min(1.0, current / max(1, maximum)))
    filled = int(round(ratio * width))
    return "█" * filled + "░" * (width - filled)


def _calc_damage(
    atk: int,
    target_def: int,
    crit_rate: float,
    *,
    multiplier: float = 1.0,
) -> tuple[int, bool]:
    base = max(6.0, atk * multiplier - target_def * 0.45)
    variance = random.uniform(0.88, 1.14)
    is_crit = random.random() < crit_rate
    dmg = base * variance * (1.5 if is_crit else 1.0)
    return max(5, int(round(dmg))), is_crit


@dataclass(frozen=True)
class PvpBattleResult:
    winner_id: int
    loser_id: int
    turns: int
    hp_a: int
    hp_b: int
    stats_a: CombatStats
    stats_b: CombatStats
    logs: list[str]


def simulate_pvp_battle(
    pet_a: Pet,
    pet_b: Pet,
    *,
    equip_a: str | None = None,
    equip_b: str | None = None,
    job_a: str | None = None,
    job_lv_a: int = 1,
    job_b: str | None = None,
    job_lv_b: int = 1,
    equipped_skills_a: dict[str, int] | list[str] | None = None,
    equipped_skills_b: dict[str, int] | list[str] | None = None,
) -> PvpBattleResult:
    """2匹のペットによるターン制オートバトルを実行する（吸血・バリア・状態異常・反射・リジェネ対応）。"""
    sa = compute_combat_stats(pet_a, equip_a, job_key=job_a, job_level=job_lv_a, equipped_skills=equipped_skills_a)
    sb = compute_combat_stats(pet_b, equip_b, job_key=job_b, job_level=job_lv_b, equipped_skills=equipped_skills_b)
    hp = {"a": sa.max_hp, "b": sb.max_hp}
    barrier = {
        "a": int(round(sa.max_hp * sa.barrier_ratio)),
        "b": int(round(sb.max_hp * sb.barrier_ratio)),
    }
    poison = {"a": 0, "b": 0}
    burn = {"a": 0, "b": 0}
    stun = {"a": False, "b": False}
    stun_cd = {"a": 0, "b": 0}
    logs: list[str] = []

    if barrier["a"] > 0:
        logs.append(f"🔰 **{pet_a.name}** は開幕バリア（耐久 {barrier['a']}）を展開！")
    if barrier["b"] > 0:
        logs.append(f"🔰 **{pet_b.name}** は開幕バリア（耐久 {barrier['b']}）を展開！")

    from utils.pet_elements import element_effectiveness_tag, element_multiplier

    turn = 0
    for turn in range(1, 16):
        # すばやさが速い順から行動（同値のみ50%ランダム）
        if sa.spd > sb.spd or (sa.spd == sb.spd and random.random() < 0.5):
            order = [("a", "b", pet_a, pet_b, sa, sb), ("b", "a", pet_b, pet_a, sb, sa)]
        else:
            order = [("b", "a", pet_b, pet_a, sb, sa), ("a", "b", pet_a, pet_b, sa, sb)]

        for side, opp, attacker, defender, s_atk, s_def in order:
            if hp["a"] <= 0 or hp["b"] <= 0:
                break
            if stun[side]:
                stun[side] = False
                logs.append(f"T{turn}: ⚡ **{attacker.name}** はスタンして動けない！")
                continue

            use_skill = (turn % 3 == 0) or (random.random() < 0.20)
            el_mult = element_multiplier(s_atk.element, s_def.element)
            mult = (1.55 if use_skill else 1.0) * el_mult
            eff_atk = int(round(s_atk.atk * (0.82 if burn[side] > 0 else 1.0)))
            dmg, is_crit = _calc_damage(eff_atk, s_def.defense, s_atk.crit_rate, multiplier=mult)

            notes: list[str] = []
            el_tag = element_effectiveness_tag(el_mult)
            if el_tag:
                notes.append(el_tag)
            if use_skill and s_atk.job_name in ("僧侶", "天界の大司教", "星詠みの賢者", "月光の騎士王"):
                heal = max(12, int(round(s_atk.max_hp * 0.07)))
                hp[side] = min(s_atk.max_hp, hp[side] + heal)
                notes.append(f"聖光回復+{heal}")

            # バリア吸収
            hp_dmg = dmg
            if barrier[opp] > 0:
                absorbed = min(barrier[opp], hp_dmg)
                barrier[opp] -= absorbed
                hp_dmg -= absorbed
                notes.append(f"🔰障壁吸収-{absorbed}")
            hp[opp] = max(0, hp[opp] - hp_dmg)

            # 吸血
            if s_atk.lifesteal_rate > 0 and dmg > 0:
                drain = max(6, int(round(dmg * s_atk.lifesteal_rate)))
                hp[side] = min(s_atk.max_hp, hp[side] + drain)
                notes.append(f"🩸吸血+{drain}")

            # 反射
            if s_def.reflect_rate > 0 and dmg > 0 and hp[opp] > 0:
                ref = max(5, int(round(dmg * s_def.reflect_rate)))
                hp[side] = max(0, hp[side] - ref)
                notes.append(f"🪞反射-{ref}")

            # 状態異常付与（耐性考慮）
            if hp[opp] > 0:
                res = s_def.status_resist
                if s_atk.poison_chance > 0 and poison[opp] <= 0 and random.random() < s_atk.poison_chance * (1.0 - res):
                    poison[opp] = 3
                    notes.append("☠️猛毒付与")
                if s_atk.burn_chance > 0 and burn[opp] <= 0 and random.random() < s_atk.burn_chance * (1.0 - res):
                    burn[opp] = 3
                    notes.append("🔥火傷付与")
                if s_atk.stun_chance > 0 and not stun[opp] and stun_cd[opp] <= 0 and random.random() < s_atk.stun_chance * (1.0 - res):
                    stun[opp] = True
                    stun_cd[opp] = 2
                    notes.append("⚡スタン付与")

            crit_tag = " 💥**会心！**" if is_crit else ""
            note_txt = f"（{' / '.join(notes)}）" if notes else ""
            if use_skill:
                logs.append(
                    f"T{turn}: {s_atk.skill_emoji} **{attacker.name}** の『{s_atk.skill_name}』！"
                    f" **{defender.name}** に **{dmg}** ダメージ{crit_tag}{note_txt}（残HP {hp[opp]}）"
                )
            else:
                logs.append(
                    f"T{turn}: ⚔️ **{attacker.name}** の攻撃！"
                    f" **{defender.name}** に **{dmg}** ダメージ{crit_tag}{note_txt}（残HP {hp[opp]}）"
                )

        if hp["a"] <= 0 or hp["b"] <= 0:
            break

        # ターン終了時：リジェネ＆継続ダメージ
        for side, p, st in (("a", pet_a, sa), ("b", pet_b, sb)):
            if hp[side] <= 0:
                continue
            if stun_cd[side] > 0:
                stun_cd[side] -= 1
            if st.regen_ratio > 0 and hp[side] < st.max_hp:
                rh = max(6, int(round(st.max_hp * st.regen_ratio)))
                hp[side] = min(st.max_hp, hp[side] + rh)
                logs.append(f"　💚 **{p.name}** の自動回復（HP+{rh}）")
            if poison[side] > 0:
                poison[side] -= 1
                pd = max(8, int(round(st.max_hp * 0.06)))
                hp[side] = max(0, hp[side] - pd)
                logs.append(f"　☠️ **{p.name}** は猛毒で **{pd}** ダメージ！（残HP {hp[side]}）")
            if burn[side] > 0 and hp[side] > 0:
                burn[side] -= 1
                bd = max(6, int(round(st.max_hp * 0.05)))
                hp[side] = max(0, hp[side] - bd)
                logs.append(f"　🔥 **{p.name}** は火傷で **{bd}** ダメージ！（残HP {hp[side]}）")

        if hp["a"] <= 0 or hp["b"] <= 0:
            break

    hp_a, hp_b = hp["a"], hp["b"]
    if hp_a > hp_b:
        winner_id, loser_id = pet_a.user_id, pet_b.user_id
    elif hp_b > hp_a:
        winner_id, loser_id = pet_b.user_id, pet_a.user_id
    else:
        ratio_a = hp_a / max(1, sa.max_hp)
        ratio_b = hp_b / max(1, sb.max_hp)
        if ratio_a > ratio_b or (ratio_a == ratio_b and random.random() < 0.5):
            winner_id, loser_id = pet_a.user_id, pet_b.user_id
        else:
            winner_id, loser_id = pet_b.user_id, pet_a.user_id

    return PvpBattleResult(
        winner_id=winner_id,
        loser_id=loser_id,
        turns=turn,
        hp_a=hp_a,
        hp_b=hp_b,
        stats_a=sa,
        stats_b=sb,
        logs=logs,
    )


@dataclass
class _TeamUnit:
    owner_id: int
    owner_name: str
    pet: Pet
    stats: CombatStats
    hp: int
    max_hp: int
    barrier: int = 0
    poison: int = 0
    burn: int = 0
    stun: bool = False
    stun_cd: int = 0


@dataclass(frozen=True)
class TeamPvpResult:
    winner_id: int
    loser_id: int
    turns: int
    remaining_a: int
    total_a: int
    remaining_b: int
    total_b: int
    logs: list[str]


def simulate_team_pvp_battle(
    owner_a_id: int,
    owner_a_name: str,
    pets_a: list[Pet],
    owner_b_id: int,
    owner_b_name: str,
    pets_b: list[Pet],
    *,
    equip_a: str | None = None,
    equip_b: str | None = None,
    job_a: str | None = None,
    job_lv_a: int = 1,
    job_b: str | None = None,
    job_lv_b: int = 1,
    equipped_skills_a: dict[str, int] | list[str] | None = None,
    equipped_skills_b: dict[str, int] | list[str] | None = None,
) -> TeamPvpResult:
    """ソロ3vs3チームバトル：先に相手の選出ペットをすべて倒したプレイヤーの勝利（属性相性＆すばやさ順）。"""
    from utils.pet_elements import element_effectiveness_tag, element_label, element_multiplier

    def _build_team(oid: int, oname: str, plist: list[Pet], eq, jk, jlv, sks) -> list[_TeamUnit]:
        units: list[_TeamUnit] = []
        for p in plist[:3]:
            st = compute_combat_stats(p, eq, job_key=jk, job_level=jlv, equipped_skills=sks)
            units.append(_TeamUnit(oid, oname, p, st, st.max_hp, st.max_hp, barrier=int(round(st.max_hp * st.barrier_ratio))))
        return units

    ta = _build_team(owner_a_id, owner_a_name, pets_a, equip_a, job_a, job_lv_a, equipped_skills_a)
    tb = _build_team(owner_b_id, owner_b_name, pets_b, equip_b, job_b, job_lv_b, equipped_skills_b)
    ia, ib = 0, 0
    logs: list[str] = [
        f"⚔️ **3vs3 ソロチーム戦開始！** {ta[0].pet.name}（{element_label(ta[0].stats.element)}） vs {tb[0].pet.name}（{element_label(tb[0].stats.element)}）"
    ]

    turn = 0
    for turn in range(1, 41):
        if ia >= len(ta) or ib >= len(tb):
            break
        ua, ub = ta[ia], tb[ib]
        # すばやさ順（完全同値のみ50%ランダム）
        if ua.stats.spd > ub.stats.spd or (ua.stats.spd == ub.stats.spd and random.random() < 0.5):
            order = [(ua, ub), (ub, ua)]
        else:
            order = [(ub, ua), (ua, ub)]

        for atk_u, def_u in order:
            if atk_u.hp <= 0 or def_u.hp <= 0:
                continue
            if atk_u.stun:
                atk_u.stun = False
                logs.append(f"T{turn}: ⚡ **{atk_u.pet.name}** はスタンして動けない！")
                continue
            # 味方が2匹生存中なら一定確率で「🌟合体技（ユニゾン奥義）」発動！
            ally_active = _active_units(qa, idx_a) if side == "A" else _active_units(qb, idx_b)
            partners = [u for _, u in ally_active if u is not atk_u and u.hp > 0]
            do_unison = bool(partners) and ((turn % 3 == 0 and random.random() < 0.55) or random.random() < 0.22)
            unison_art = None
            use_skill = False
            partner_u = partners[0] if partners else None

            if do_unison and partner_u is not None:
                from utils.pet_combos import resolve_unison_art

                unison_art = resolve_unison_art(
                    atk_u.stats.element,
                    partner_u.stats.element,
                    mythical_a=atk_u.pet.is_mythical,
                    mythical_b=partner_u.pet.is_mythical,
                )
                el_m = max(
                    element_multiplier(atk_u.stats.element, def_u.stats.element),
                    element_multiplier(partner_u.stats.element, def_u.stats.element),
                )
                combined_atk = int(round((atk_u.stats.atk + partner_u.stats.atk * 0.55) * (0.82 if atk_u.burn > 0 else 1.0)))
                def_eff = int(round(def_u.stats.defense * (0.65 if unison_art.bonus_effect == "pierce" else 1.0)))
                crit_r = min(0.85, atk_u.stats.crit_rate + (0.25 if unison_art.bonus_effect == "crit" else 0.08))
                dmg, is_crit = _calc_damage(combined_atk, def_eff, crit_r, multiplier=unison_art.mult * 0.72 * el_m)
            else:
                use_skill = (turn % 3 == 0) or (random.random() < 0.22)
                el_m = element_multiplier(atk_u.stats.element, def_u.stats.element)
                mult = (1.55 if use_skill else 1.0) * el_m
                eff_atk = int(round(atk_u.stats.atk * (0.82 if atk_u.burn > 0 else 1.0)))
                dmg, is_crit = _calc_damage(eff_atk, def_u.stats.defense, atk_u.stats.crit_rate, multiplier=mult)

            notes: list[str] = []
            el_tag = element_effectiveness_tag(el_m)
            if el_tag:
                notes.append(el_tag)
            hp_dmg = dmg
            if def_u.barrier > 0:
                ab = min(def_u.barrier, hp_dmg)
                def_u.barrier -= ab
                hp_dmg -= ab
                notes.append(f"🔰障壁-{ab}")
            def_u.hp = max(0, def_u.hp - hp_dmg)
            if unison_art is not None and partner_u is not None:
                if unison_art.bonus_effect in ("heal", "genesis"):
                    for _, au in ally_active:
                        hl = max(12, int(round(au.max_hp * 0.14)))
                        au.hp = min(au.max_hp, au.hp + hl)
                    notes.append("💚合体回復")
                if unison_art.bonus_effect == "genesis":
                    atk_u.barrier += max(20, int(round(atk_u.max_hp * 0.12)))
                    notes.append("🔰星界障壁")
                elif unison_art.bonus_effect == "lifesteal":
                    dr = max(12, int(round(dmg * 0.18)))
                    atk_u.hp = min(atk_u.max_hp, atk_u.hp + dr)
                    notes.append(f"🩸吸血+{dr}")
                elif unison_art.bonus_effect == "burn" and def_u.hp > 0:
                    def_u.burn = 3
                    notes.append("🔥火傷")
                logs.append(
                    f"T{turn}: {unison_art.emoji}**【合体技】{atk_u.pet.name}×{partner_u.pet.name}** の『**{unison_art.name}**』！"
                    f" → **{def_u.pet.name}** に **{dmg}**{'💥' if is_crit else ''}（残{def_u.hp}）{' '.join(notes)}"
                )
            if atk_u.stats.lifesteal_rate > 0 and dmg > 0:
                dr = max(6, int(round(dmg * atk_u.stats.lifesteal_rate)))
                atk_u.hp = min(atk_u.max_hp, atk_u.hp + dr)
                notes.append(f"🩸吸血+{dr}")
            if def_u.stats.reflect_rate > 0 and dmg > 0 and def_u.hp > 0:
                rf = max(5, int(round(dmg * def_u.stats.reflect_rate)))
                atk_u.hp = max(0, atk_u.hp - rf)
                notes.append(f"🪞反射-{rf}")
            if def_u.hp > 0:
                res = def_u.stats.status_resist
                if atk_u.stats.poison_chance > 0 and def_u.poison <= 0 and random.random() < atk_u.stats.poison_chance * (1.0 - res):
                    def_u.poison = 3
                    notes.append("☠️猛毒")
                if atk_u.stats.burn_chance > 0 and def_u.burn <= 0 and random.random() < atk_u.stats.burn_chance * (1.0 - res):
                    def_u.burn = 3
                    notes.append("🔥火傷")
                if atk_u.stats.stun_chance > 0 and not def_u.stun and def_u.stun_cd <= 0 and random.random() < atk_u.stats.stun_chance * (1.0 - res):
                    def_u.stun = True
                    def_u.stun_cd = 2
                    notes.append("⚡スタン")

            crit_tag = " 💥会心!" if is_crit else ""
            ntxt = f"（{' / '.join(notes)}）" if notes else ""
            act = f"{atk_u.stats.skill_emoji}『{atk_u.stats.skill_name}』" if use_skill else "⚔️攻撃"
            logs.append(f"T{turn}: **{atk_u.pet.name}** の{act}！ **{def_u.pet.name}** に **{dmg}**{crit_tag}{ntxt}（残HP {def_u.hp}）")

        # ターン終了時：リジェネ＆毒・火傷
        for u in (ua, ub):
            if u.hp <= 0:
                continue
            if u.stun_cd > 0:
                u.stun_cd -= 1
            if u.stats.regen_ratio > 0 and u.hp < u.max_hp:
                u.hp = min(u.max_hp, u.hp + max(6, int(round(u.max_hp * u.stats.regen_ratio))))
            if u.poison > 0:
                u.poison -= 1
                u.hp = max(0, u.hp - max(8, int(round(u.max_hp * 0.06))))
            if u.burn > 0 and u.hp > 0:
                u.burn -= 1
                u.hp = max(0, u.hp - max(6, int(round(u.max_hp * 0.05))))

        # 撃破＆次の控え繰り出し
        if ua.hp <= 0:
            logs.append(f"💥 **{ua.pet.name}** が倒れた！")
            ia += 1
            if ia < len(ta):
                nxt = ta[ia]
                logs.append(f"🔄 {owner_a_name} は **{nxt.pet.name}**（{element_label(nxt.stats.element)}）を繰り出した！（残り {len(ta) - ia}匹）")
        if ub.hp <= 0:
            logs.append(f"💥 **{ub.pet.name}** が倒れた！")
            ib += 1
            if ib < len(tb):
                nxt = tb[ib]
                logs.append(f"🔄 {owner_b_name} は **{nxt.pet.name}**（{element_label(nxt.stats.element)}）を繰り出した！（残り {len(tb) - ib}匹）")

    rem_a = sum(1 for u in ta if u.hp > 0)
    rem_b = sum(1 for u in tb if u.hp > 0)
    if rem_a > rem_b:
        w, l = owner_a_id, owner_b_id
    elif rem_b > rem_a:
        w, l = owner_b_id, owner_a_id
    else:
        hp_a = sum(u.hp for u in ta)
        hp_b = sum(u.hp for u in tb)
        w, l = (owner_a_id, owner_b_id) if hp_a >= hp_b else (owner_b_id, owner_a_id)

    return TeamPvpResult(
        winner_id=w, loser_id=l, turns=turn,
        remaining_a=rem_a, total_a=len(ta),
        remaining_b=rem_b, total_b=len(tb),
        logs=logs,
    )


@dataclass(frozen=True)
class TagPvpResult:
    winning_team: str  # "A" | "B"
    turns: int
    remaining_a: int
    total_a: int
    remaining_b: int
    total_b: int
    logs: list[str]


def simulate_tag_pvp_battle(
    team_a_entries: list[tuple[int, str, list[Pet], str | None, str | None, int, dict[str, int] | None]],
    team_b_entries: list[tuple[int, str, list[Pet], str | None, str | None, int, dict[str, int] | None]],
) -> TagPvpResult:
    """2on2 タッグバトル：チームA（2人）vs チームB（2人）。場に出ている全ペットがすばやさ順に行動し、
    倒れたら各プレイヤーの控えを自動繰り出し。先に相手チームのペットを全滅させたチームの勝利！
    """
    from utils.pet_elements import element_effectiveness_tag, element_label, element_multiplier

    def _init_side(entries) -> list[list[_TeamUnit]]:
        queues: list[list[_TeamUnit]] = []
        for oid, oname, plist, eq, jk, jlv, sks in entries:
            q: list[_TeamUnit] = []
            for p in plist[:2]:
                st = compute_combat_stats(p, eq, job_key=jk, job_level=jlv, equipped_skills=sks)
                q.append(_TeamUnit(oid, oname, p, st, st.max_hp, st.max_hp, barrier=int(round(st.max_hp * st.barrier_ratio))))
            if q:
                queues.append(q)
        return queues

    qa = _init_side(team_a_entries)
    qb = _init_side(team_b_entries)
    idx_a = [0] * len(qa)
    idx_b = [0] * len(qb)

    def _active_units(queues, idxs) -> list[tuple[int, _TeamUnit]]:
        return [(pi, queues[pi][idxs[pi]]) for pi in range(len(queues)) if idxs[pi] < len(queues[pi]) and queues[pi][idxs[pi]].hp > 0]

    logs: list[str] = ["⚔️ **2on2 タッグバトル開始！**（すばやさ順・5属性相性適用）"]
    turn = 0
    for turn in range(1, 36):
        act_a = _active_units(qa, idx_a)
        act_b = _active_units(qb, idx_b)
        if not act_a or not act_b:
            break

        # 全アクティブペットをすばやさ降順（同値ランダム）で並べる
        all_actors: list[tuple[str, int, _TeamUnit]] = (
            [("A", pi, u) for pi, u in act_a] + [("B", pi, u) for pi, u in act_b]
        )
        all_actors.sort(key=lambda item: (item[2].stats.spd, random.random()), reverse=True)

        for side, _pi, atk_u in all_actors:
            if atk_u.hp <= 0:
                continue
            opp_active = _active_units(qb, idx_b) if side == "A" else _active_units(qa, idx_a)
            if not opp_active:
                break
            if atk_u.stun:
                atk_u.stun = False
                logs.append(f"T{turn}: ⚡ **{atk_u.pet.name}** はスタンして動けない！")
                continue

            # 有利属性を優先してターゲット選択
            opp_units = [u for _, u in opp_active]
            opp_units.sort(key=lambda t: (element_multiplier(atk_u.stats.element, t.stats.element), -t.hp), reverse=True)
            def_u = opp_units[0] if random.random() < 0.75 else random.choice(opp_units)

            # 味方が2匹生存中なら一定確率で「🌟合体技（ユニゾン奥義）」発動！
            ally_active = _active_units(qa, idx_a) if side == "A" else _active_units(qb, idx_b)
            partners = [u for _, u in ally_active if u is not atk_u and u.hp > 0]
            do_unison = bool(partners) and ((turn % 3 == 0 and random.random() < 0.55) or random.random() < 0.22)
            unison_art = None
            use_skill = False
            partner_u = partners[0] if partners else None

            if do_unison and partner_u is not None:
                from utils.pet_combos import resolve_unison_art

                unison_art = resolve_unison_art(
                    atk_u.stats.element,
                    partner_u.stats.element,
                    mythical_a=atk_u.pet.is_mythical,
                    mythical_b=partner_u.pet.is_mythical,
                )
                el_m = max(
                    element_multiplier(atk_u.stats.element, def_u.stats.element),
                    element_multiplier(partner_u.stats.element, def_u.stats.element),
                )
                combined_atk = int(round((atk_u.stats.atk + partner_u.stats.atk * 0.55) * (0.82 if atk_u.burn > 0 else 1.0)))
                def_eff = int(round(def_u.stats.defense * (0.65 if unison_art.bonus_effect == "pierce" else 1.0)))
                crit_r = min(0.85, atk_u.stats.crit_rate + (0.25 if unison_art.bonus_effect == "crit" else 0.08))
                dmg, is_crit = _calc_damage(combined_atk, def_eff, crit_r, multiplier=unison_art.mult * 0.72 * el_m)
            else:
                use_skill = (turn % 3 == 0) or (random.random() < 0.22)
                el_m = element_multiplier(atk_u.stats.element, def_u.stats.element)
                mult = (1.55 if use_skill else 1.0) * el_m
                eff_atk = int(round(atk_u.stats.atk * (0.82 if atk_u.burn > 0 else 1.0)))
                dmg, is_crit = _calc_damage(eff_atk, def_u.stats.defense, atk_u.stats.crit_rate, multiplier=mult)

            notes: list[str] = []
            el_tag = element_effectiveness_tag(el_m)
            if el_tag:
                notes.append(el_tag)
            hp_dmg = dmg
            if def_u.barrier > 0:
                ab = min(def_u.barrier, hp_dmg)
                def_u.barrier -= ab
                hp_dmg -= ab
                notes.append(f"🔰障壁-{ab}")
            def_u.hp = max(0, def_u.hp - hp_dmg)
            if unison_art is not None and partner_u is not None:
                if unison_art.bonus_effect in ("heal", "genesis"):
                    for _, au in ally_active:
                        hl = max(12, int(round(au.max_hp * 0.14)))
                        au.hp = min(au.max_hp, au.hp + hl)
                    notes.append("💚合体回復")
                if unison_art.bonus_effect == "genesis":
                    atk_u.barrier += max(20, int(round(atk_u.max_hp * 0.12)))
                    notes.append("🔰星界障壁")
                elif unison_art.bonus_effect == "lifesteal":
                    dr = max(12, int(round(dmg * 0.18)))
                    atk_u.hp = min(atk_u.max_hp, atk_u.hp + dr)
                    notes.append(f"🩸吸血+{dr}")
                elif unison_art.bonus_effect == "burn" and def_u.hp > 0:
                    def_u.burn = 3
                    notes.append("🔥火傷")
                logs.append(
                    f"T{turn}: {unison_art.emoji}**【合体技】{atk_u.pet.name}×{partner_u.pet.name}** の『**{unison_art.name}**』！"
                    f" → **{def_u.pet.name}** に **{dmg}**{'💥' if is_crit else ''}（残{def_u.hp}）{' '.join(notes)}"
                )
            if atk_u.stats.lifesteal_rate > 0 and dmg > 0:
                dr = max(6, int(round(dmg * atk_u.stats.lifesteal_rate)))
                atk_u.hp = min(atk_u.max_hp, atk_u.hp + dr)
                notes.append(f"🩸吸血+{dr}")
            if def_u.stats.reflect_rate > 0 and dmg > 0 and def_u.hp > 0:
                rf = max(5, int(round(dmg * def_u.stats.reflect_rate)))
                atk_u.hp = max(0, atk_u.hp - rf)
                notes.append(f"🪞反射-{rf}")
            if def_u.hp > 0:
                res = def_u.stats.status_resist
                if atk_u.stats.poison_chance > 0 and def_u.poison <= 0 and random.random() < atk_u.stats.poison_chance * (1.0 - res):
                    def_u.poison = 3
                    notes.append("☠️猛毒")
                if atk_u.stats.burn_chance > 0 and def_u.burn <= 0 and random.random() < atk_u.stats.burn_chance * (1.0 - res):
                    def_u.burn = 3
                    notes.append("🔥火傷")
                if atk_u.stats.stun_chance > 0 and not def_u.stun and def_u.stun_cd <= 0 and random.random() < atk_u.stats.stun_chance * (1.0 - res):
                    def_u.stun = True
                    def_u.stun_cd = 2
                    notes.append("⚡スタン")

            if unison_art is None:
                tag = "🅰️" if side == "A" else "🅱️"
                crit_tag = " 💥会心!" if is_crit else ""
                ntxt = f"（{' / '.join(notes)}）" if notes else ""
                act = f"{atk_u.stats.skill_emoji}『{atk_u.stats.skill_name}』" if use_skill else "⚔️攻撃"
                logs.append(f"T{turn}: {tag}**{atk_u.pet.name}** の{act} → **{def_u.pet.name}** に **{dmg}**{crit_tag}{ntxt}（残HP {def_u.hp}）")

        # ターン終了時：リジェネ＆毒・火傷＆控え交代
        for side_lbl, queues, idxs in (("🅰️", qa, idx_a), ("🅱️", qb, idx_b)):
            for pi in range(len(queues)):
                if idxs[pi] >= len(queues[pi]):
                    continue
                u = queues[pi][idxs[pi]]
                if u.hp > 0:
                    if u.stun_cd > 0:
                        u.stun_cd -= 1
                    if u.stats.regen_ratio > 0 and u.hp < u.max_hp:
                        u.hp = min(u.max_hp, u.hp + max(6, int(round(u.max_hp * u.stats.regen_ratio))))
                    if u.poison > 0:
                        u.poison -= 1
                        u.hp = max(0, u.hp - max(8, int(round(u.max_hp * 0.06))))
                    if u.burn > 0 and u.hp > 0:
                        u.burn -= 1
                        u.hp = max(0, u.hp - max(6, int(round(u.max_hp * 0.05))))
                if u.hp <= 0:
                    logs.append(f"💥 {side_lbl}**{u.pet.name}** が倒れた！")
                    idxs[pi] += 1
                    if idxs[pi] < len(queues[pi]):
                        nxt = queues[pi][idxs[pi]]
                        logs.append(f"🔄 {side_lbl}{nxt.owner_name} は **{nxt.pet.name}**（{element_label(nxt.stats.element)}）を繰り出した！")

    tot_a = sum(len(q) for q in qa)
    tot_b = sum(len(q) for q in qb)
    rem_a = sum(1 for q in qa for u in q if u.hp > 0)
    rem_b = sum(1 for q in qb for u in q if u.hp > 0)
    if rem_a > rem_b:
        win = "A"
    elif rem_b > rem_a:
        win = "B"
    else:
        win = "A" if sum(u.hp for q in qa for u in q) >= sum(u.hp for q in qb for u in q) else "B"
    return TagPvpResult(winning_team=win, turns=turn, remaining_a=rem_a, total_a=tot_a, remaining_b=rem_b, total_b=tot_b, logs=logs)


@dataclass(frozen=True)
class DungeonResult:
    tier_key: str
    dungeon_name: str
    cleared: bool
    waves_cleared: int
    total_waves: int
    remaining_hp: int
    max_hp: int
    boss_name: str
    xp_gain: int
    food_gain: int
    dropped_items: list[tuple[str, int]]
    logs: list[str]


def simulate_dungeon(
    pet: Pet,
    tier_key: str,
    *,
    equipped_key: str | None = None,
    battle_time: bool = False,
    job_key: str | None = None,
    job_level: int = 1,
    equipped_skills: dict[str, int] | list[str] | None = None,
) -> DungeonResult:
    """3ウェーブ（雑魚2戦＋ボス1戦）のソロダンジョン探索（素材・育成アイテム・限定装備・スキル書ドロップ付き）。"""
    from utils.pet_skills import DUNGEON_SKILL_BOOKS

    dungeon = DUNGEONS[tier_key]
    stats = compute_combat_stats(
        pet, equipped_key, job_key=job_key, job_level=job_level, equipped_skills=equipped_skills
    )
    hp = stats.max_hp
    barrier = int(round(stats.max_hp * stats.barrier_ratio))
    logs: list[str] = []
    if barrier > 0:
        logs.append(f"🔰 **{pet.name}** は障壁バリア（耐久 {barrier}）を展開して突入！")

    encounters = [*dungeon["waves"], dungeon["boss"]]
    waves_cleared = 0

    for idx, (enemy_name, enemy_emoji, enemy_max_hp, enemy_atk, enemy_def) in enumerate(
        encounters, start=1
    ):
        is_boss = idx == len(encounters)
        e_hp = enemy_max_hp
        e_poison = 0
        e_burn = 0
        e_stun = False
        e_stun_cd = 0
        stage_tag = "【BOSS】" if is_boss else f"【第{idx}層】"
        logs.append(f"{stage_tag} {enemy_emoji} **{enemy_name}**（HP {e_hp}）が現れた！")

        turn = 0
        while hp > 0 and e_hp > 0 and turn < 12:
            turn += 1
            use_skill = (turn % 3 == 0) or (random.random() < 0.22)
            dmg, is_crit = _calc_damage(
                stats.atk, enemy_def, stats.crit_rate, multiplier=1.6 if use_skill else 1.0
            )
            e_hp = max(0, e_hp - dmg)
            if stats.lifesteal_rate > 0 and dmg > 0:
                hp = min(stats.max_hp, hp + max(5, int(round(dmg * stats.lifesteal_rate))))
            if e_hp > 0:
                if stats.poison_chance > 0 and e_poison <= 0 and random.random() < stats.poison_chance:
                    e_poison = 3
                if stats.burn_chance > 0 and e_burn <= 0 and random.random() < stats.burn_chance:
                    e_burn = 3
                if stats.stun_chance > 0 and not e_stun and e_stun_cd <= 0 and random.random() < stats.stun_chance:
                    e_stun = True
                    e_stun_cd = 2

            if e_hp <= 0:
                crit_tag = "💥" if is_crit else ""
                if use_skill:
                    logs.append(
                        f"　{stats.skill_emoji} **{pet.name}** の『{stats.skill_name}』で **{dmg}**{crit_tag} ダメージ！ **{enemy_name}** を撃破！"
                    )
                else:
                    logs.append(
                        f"　⚔️ **{pet.name}** の攻撃で **{dmg}**{crit_tag} ダメージ！ **{enemy_name}** を撃破！"
                    )
                break

            if e_stun:
                e_stun = False
                logs.append(f"　⚡ **{enemy_name}** はスタンして動けない！")
            else:
                eff_eatk = int(round(enemy_atk * (0.82 if e_burn > 0 else 1.0)))
                e_dmg, _ = _calc_damage(eff_eatk, stats.defense, 0.06)
                hp_dmg = e_dmg
                if barrier > 0:
                    ab = min(barrier, hp_dmg)
                    barrier -= ab
                    hp_dmg -= ab
                hp = max(0, hp - hp_dmg)
                if stats.reflect_rate > 0 and e_dmg > 0:
                    e_hp = max(0, e_hp - max(5, int(round(e_dmg * stats.reflect_rate))))

            if e_stun_cd > 0:
                e_stun_cd -= 1
            if stats.regen_ratio > 0 and hp > 0:
                hp = min(stats.max_hp, hp + max(5, int(round(stats.max_hp * stats.regen_ratio))))
            if e_poison > 0 and e_hp > 0:
                e_poison -= 1
                e_hp = max(0, e_hp - max(8, int(round(enemy_max_hp * 0.06))))
            if e_burn > 0 and e_hp > 0:
                e_burn -= 1
                e_hp = max(0, e_hp - max(6, int(round(enemy_max_hp * 0.05))))
            if e_hp <= 0:
                logs.append(f"　☠️ 継続ダメージで **{enemy_name}** を撃破！")
                break

        if e_hp > 0:
            logs.append(f"　💨 **{pet.name}** は力尽きて撤退した…（敵残HP {e_hp}）")
            break

        waves_cleared += 1
        if not is_boss and hp > 0:
            heal = int(stats.max_hp * 0.25)
            hp = min(stats.max_hp, hp + heal)
            logs.append(f"　✨ 泉を見つけて HP を **{heal}** 回復！（残HP {hp}/{stats.max_hp}）")

    cleared = waves_cleared == len(encounters)
    dropped_items: list[tuple[str, int]] = []
    mult = 1.5 if battle_time else 1.0

    if cleared:
        xp_gain = int(round(int(dungeon["reward_xp"]) * mult))
        food_gain = int(round(int(dungeon["reward_food"]) * mult))
        # 素材ドロップ（確定1〜2個）
        mat_qty = 2 if battle_time or random.random() < 0.35 else 1
        dropped_items.append((str(dungeon["material"]), mat_qty))
        # 育成アイテムドロップ（45%確率）
        if random.random() < (0.60 if battle_time else 0.45):
            dropped_items.append((random.choice(["premium_food", "energy_drink"]), 1))
        # 限定装備ドロップ
        eq_chance = float(dungeon["equip_chance"]) * (1.35 if battle_time else 1.0)
        if random.random() < eq_chance:
            dropped_items.append((str(dungeon["equip"]), 1))
        # ダンジョン限定「スキル書」ドロップ
        sb_entry = DUNGEON_SKILL_BOOKS.get(tier_key)
        if sb_entry:
            book_key, base_chance = sb_entry
            if random.random() < base_chance * (1.5 if battle_time else 1.0):
                dropped_items.append((book_key, 1))
    else:
        xp_gain = 1 if waves_cleared >= 1 else 0
        food_gain = 1 if waves_cleared >= 2 else 0
        if waves_cleared >= 1 and random.random() < 0.5:
            dropped_items.append((str(dungeon["material"]), 1))

    return DungeonResult(
        tier_key=tier_key,
        dungeon_name=str(dungeon["name"]),
        cleared=cleared,
        waves_cleared=waves_cleared,
        total_waves=len(encounters),
        remaining_hp=hp,
        max_hp=stats.max_hp,
        boss_name=str(dungeon["boss"][0]),
        xp_gain=xp_gain,
        food_gain=food_gain,
        dropped_items=dropped_items,
        logs=logs,
    )


@dataclass(frozen=True)
class ScoutResult:
    found_species: str | None
    bonus_item: str | None
    bonus_food: int
    message: str


def roll_scout(*, battle_time: bool = False) -> ScoutResult:
    """スカウト探索の結果を抽選する。運とタイミングで特別なりすモンに出会える！"""
    special_chance = 0.35 if battle_time else 0.22
    if random.random() < special_chance:
        sp = random.choice(list(SPECIAL_SPECIES.keys()))
        info = SPECIAL_SPECIES[sp]
        return ScoutResult(
            found_species=sp,
            bonus_item=None,
            bonus_food=0,
            message=(
                f"✨ 奇跡の出会い！ 特別な **りすモン** {info['emoji']} **{info['name']}** が現れました！\n"
                f"*{info['flavor']}*\n"
                "下のボタンからスカウトして仲間に迎えられます（現在のレベル・成長はそのまま引き継がれます）。"
            ),
        )

    item = random.choice(["premium_food", "energy_drink", "forest_crystal", "star_shard"])
    item_info = ITEMS[item]
    return ScoutResult(
        found_species=None,
        bonus_item=item,
        bonus_food=1,
        message=(
            "🔍 森の奥を探索しましたが、特別な りすモン には出会えませんでした…\n"
            f"代わりに エサ **+1** と {item_info['emoji']} **{item_info['name']}** を見つけました！"
        ),
    )


@dataclass
class RaidSession:
    guild_id: int
    channel_id: int
    tier_key: str
    boss_name: str
    subtitle: str
    max_hp: int
    current_hp: int
    defense: int
    color: int
    started_at: float
    ends_at: float
    reward_food: int
    reward_xp: int
    mvp_food: int
    mvp_xp: int
    drop_item: str | None = None
    damages: dict[int, int] = field(default_factory=dict)
    pet_names: dict[int, str] = field(default_factory=dict)
    last_attack: dict[int, float] = field(default_factory=dict)
    last_skill: dict[int, float] = field(default_factory=dict)
    last_cheer: dict[int, float] = field(default_factory=dict)
    buff_next: bool = False
    chain_count: int = 0
    last_chain_at: float = 0.0
    last_actor_uid: int = 0
    last_actor_name: str = ""
    last_actor_el: str = "fire"
    last_actor_mythical: bool = False
    unison_gauge: int = 0
    logs: list[str] = field(default_factory=list)
    finished: bool = False
    victory: bool = False

    @classmethod
    def create(cls, guild_id: int, channel_id: int, tier_key: str) -> "RaidSession":
        spec = ALL_RAIDS[tier_key]
        now = time.time()
        return cls(
            guild_id=guild_id,
            channel_id=channel_id,
            tier_key=tier_key,
            boss_name=str(spec["name"]),
            subtitle=str(spec["subtitle"]),
            max_hp=int(spec["max_hp"]),
            current_hp=int(spec["max_hp"]),
            defense=int(spec["defense"]),
            color=int(spec["color"]),
            started_at=now,
            ends_at=now + int(spec["duration_sec"]),
            reward_food=int(spec["reward_food"]),
            reward_xp=int(spec["reward_xp"]),
            mvp_food=int(spec["mvp_food"]),
            mvp_xp=int(spec["mvp_xp"]),
            drop_item=spec.get("drop_item"),
        )

    def perform_action(
        self,
        pet: Pet,
        action: str,
        *,
        equipped_key: str | None = None,
        job_key: str | None = None,
        job_level: int = 1,
        equipped_skills: dict[str, int] | list[str] | None = None,
        now: float | None = None,
    ) -> tuple[bool, str]:
        """レイドボスへの行動を処理し、(成功, 結果メッセージ) を返す（5属性相性対応）。"""
        from utils.pet_elements import BOSS_ELEMENTS, element_effectiveness_tag, element_multiplier

        now = time.time() if now is None else now
        if self.finished:
            return False, "このレイドはすでに終了しています。"
        if now >= self.ends_at:
            self.finished = True
            self.victory = False
            return False, "時間切れでレイドボスは逃げてしまいました…"

        uid = pet.user_id
        stats = compute_combat_stats(
            pet, equipped_key, job_key=job_key, job_level=job_level, equipped_skills=equipped_skills
        )

        from utils.pet_combos import chain_multiplier, resolve_unison_art, world_boss_overdrive_mult

        is_ultra = self.max_hp >= 400_000
        atk_cd = 4.0 if is_ultra else 8.0
        sk_cd = 12.0 if is_ultra else 25.0
        ch_cd = 10.0 if is_ultra else 20.0

        unison_art = None
        partner_name = ""

        if action == "unison":
            if self.unison_gauge < 100:
                return False, f"🌟 合体ゲージが足りません（現在 **{self.unison_gauge}% / 100%**）。攻撃・必殺技・応援でゲージを貯めてください！"
            self.unison_gauge = 0
            partner_name = self.last_actor_name if (self.last_actor_name and self.last_actor_uid != uid) else f"{pet.name}の星霊共鳴"
            partner_el = self.last_actor_el if self.last_actor_name else stats.element
            partner_myth = self.last_actor_mythical if self.last_actor_name else pet.is_mythical
            partner_mech = getattr(self, "last_actor_mecha", False) if self.last_actor_name else pet.is_mecha
            partner_sp = getattr(self, "last_actor_species", "") if self.last_actor_name else pet.species
            unison_art = resolve_unison_art(
                stats.element,
                partner_el,
                mythical_a=pet.is_mythical,
                mythical_b=partner_myth,
                mecha_a=pet.is_mecha,
                mecha_b=partner_mech,
                species_a=pet.species,
                species_b=partner_sp,
            )
            mult = unison_art.mult * world_boss_overdrive_mult(self.max_hp, is_unison=True)
        elif action == "attack":
            left = atk_cd - (now - self.last_attack.get(uid, 0.0))
            if left > 0:
                return False, f"次の通常攻撃まであと **{int(left + 0.99)}秒** 待ってください。"
            self.last_attack[uid] = now
            self.unison_gauge = min(100, self.unison_gauge + 18)
            mult = 1.0 * world_boss_overdrive_mult(self.max_hp, is_unison=False)
        elif action == "skill":
            left = sk_cd - (now - self.last_skill.get(uid, 0.0))
            if left > 0:
                return False, f"次の必殺技まであと **{int(left + 0.99)}秒** 待ってください。"
            self.last_skill[uid] = now
            self.unison_gauge = min(100, self.unison_gauge + 28)
            mult = 2.0 * world_boss_overdrive_mult(self.max_hp, is_unison=False)
        else:
            left = ch_cd - (now - self.last_cheer.get(uid, 0.0))
            if left > 0:
                return False, f"次の応援まであと **{int(left + 0.99)}秒** 待ってください。"
            self.last_cheer[uid] = now
            self.unison_gauge = min(100, self.unison_gauge + 35)
            mult = 0.65 * world_boss_overdrive_mult(self.max_hp, is_unison=False)

        # 連携チェイン判定（20秒以内に攻撃を繋ぐとチェイン増加・最大20Chain=2.52倍！）
        if self.last_chain_at > 0 and (now - self.last_chain_at) <= 20.0:
            self.chain_count = min(20, self.chain_count + 1)
        else:
            self.chain_count = 1
        self.last_chain_at = now
        ch_mult = chain_multiplier(self.chain_count)
        mult *= ch_mult

        boss_el = BOSS_ELEMENTS.get(self.tier_key, "dark")
        el_m = element_multiplier(stats.element, boss_el)
        el_tag = element_effectiveness_tag(el_m)
        mult *= el_m

        boost_tag = ""
        if self.buff_next and action in ("attack", "skill", "unison"):
            mult *= 1.35
            self.buff_next = False
            boost_tag = "（応援強化！）"
        if self.chain_count >= 2:
            boost_tag = f"{boost_tag} 🔗{self.chain_count}Chain(×{ch_mult:.2f})".strip()
        if el_tag:
            boost_tag = f"{boost_tag} {el_tag}".strip()

        from utils.pet_combos import roll_newtype_awakening
        nt_hit, nt_mult, nt_tag = roll_newtype_awakening(1.0, is_mecha=pet.is_mecha)
        if nt_hit:
            mult *= nt_mult
            boost_tag = f"{boost_tag} {nt_tag}".strip()

        eff_def = int(round(self.defense * (0.65 if (unison_art and unison_art.bonus_effect == "pierce") else 1.0)))
        eff_crit = min(0.85, stats.crit_rate + (0.25 if (unison_art and unison_art.bonus_effect == "crit") else 0.0))
        dmg, is_crit = _calc_damage(stats.atk, eff_def, eff_crit, multiplier=mult)
        dealt = min(self.current_hp, dmg)
        self.current_hp = max(0, self.current_hp - dealt)
        self.damages[uid] = self.damages.get(uid, 0) + dealt
        self.pet_names[uid] = f"{pet.species_info['emoji']} {pet.name}"

        crit_tag = " 💥**会心！**" if is_crit else ""
        if action == "unison" and unison_art is not None:
            entry = (
                f"{unison_art.emoji} **【合体技】{pet.name} × {partner_name}** の『**{unison_art.name}**』！"
                f" **{dealt:,}** 超ダメージ{crit_tag} {boost_tag}"
            )
        elif action == "skill":
            entry = (
                f"{stats.skill_emoji} **{pet.name}** の『{stats.skill_name}』！"
                f" **{dealt:,}** ダメージ{crit_tag} {boost_tag}"
            )
        elif action == "cheer":
            self.buff_next = True
            entry = (
                f"🛡️ **{pet.name}** の応援！ **{dealt:,}** ダメージ＆次の仲間の攻撃を強化＋合体ゲージ+35%！ {boost_tag}"
            )
        else:
            entry = f"⚔️ **{pet.name}** の攻撃！ **{dealt:,}** ダメージ{crit_tag} {boost_tag}"

        self.last_actor_uid = uid
        self.last_actor_name = pet.name
        self.last_actor_el = stats.element
        self.last_actor_mythical = pet.is_mythical
        self.last_actor_mecha = pet.is_mecha
        self.last_actor_species = pet.species

        self.logs.append(entry)
        self.logs = self.logs[-6:]

        if self.current_hp <= 0:
            self.finished = True
            self.victory = True

        return True, entry

    def top_contributors(self, limit: int = 5) -> list[tuple[int, int]]:
        return sorted(self.damages.items(), key=lambda x: (-x[1], x[0]))[:limit]
