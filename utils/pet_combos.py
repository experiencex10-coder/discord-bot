"""りすモン：合体技（ユニゾン奥義）＆連携技（チェインコンボ）エンジン。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class UnisonArt:
    key: str
    name: str
    emoji: str
    mult: float
    desc: str
    bonus_effect: str  # "genesis" | "lifesteal" | "pierce" | "burn" | "heal" | "crit"


UNISON_ARTS: dict[str, UnisonArt] = {
    "astral_genesis": UnisonArt(
        key="astral_genesis",
        name="星界創世合体・アストラルジェネシス",
        emoji="🌠",
        mult=3.2,
        desc="幻のりすモンの星力を解放する超合体奥義（超絶威力＋回復＆障壁）",
        bonus_effect="genesis",
    ),
    "eclipse_burst": UnisonArt(
        key="eclipse_burst",
        name="白黒の星蝕・エクリプスバースト",
        emoji="🌗",
        mult=2.8,
        desc="光と闇が交錯する禁断の合体技（高威力＋吸血）",
        bonus_effect="lifesteal",
    ),
    "steam_nova": UnisonArt(
        key="steam_nova",
        name="蒸発爆砕・スチームノヴァ",
        emoji="🌋",
        mult=2.55,
        desc="灼熱と蒼海が衝突する爆裂合体技（防御貫通）",
        bonus_effect="pierce",
    ),
    "blaze_bloom": UnisonArt(
        key="blaze_bloom",
        name="紅蓮花吹雪・ブレイズブルーム",
        emoji="🌸",
        mult=2.45,
        desc="炎と草花が舞い踊る連携奥義（高火力＋火傷）",
        bonus_effect="burn",
    ),
    "aqua_bloom": UnisonArt(
        key="aqua_bloom",
        name="生命の大樹海・アクアブルーム",
        emoji="🌊",
        mult=2.35,
        desc="恵みの水と大樹が共鳴する癒やしの合体技（味方HP回復）",
        bonus_effect="heal",
    ),
    "elemental_drive": UnisonArt(
        key="elemental_drive",
        name="極限属性共鳴・エレメンタルドライブ",
        emoji="⚡",
        mult=2.45,
        desc="同じ属性同士が極限共鳴する一撃（会心率大幅UP）",
        bonus_effect="crit",
    ),
    "radiant_flare": UnisonArt(
        key="radiant_flare",
        name="聖陽閃光・ラディアントフレア",
        emoji="☀️",
        mult=2.40,
        desc="光と自然の力を重ねる閃光連携技（会心UP）",
        bonus_effect="crit",
    ),
    "abyss_vortex": UnisonArt(
        key="abyss_vortex",
        name="深淵渦流・アビスヴォルテクス",
        emoji="🌀",
        mult=2.50,
        desc="闇の渦へ属性の力を注ぐ暗黒連携技（防御貫通）",
        bonus_effect="pierce",
    ),
    # ガンダム系合体技（全5種）
    "jet_stream_attack": UnisonArt(
        key="jet_stream_attack",
        name="ジェットストリームアタック",
        emoji="⚡",
        mult=2.90,
        desc="三位一体の超高速連撃を叩き込む伝統の連携奥義（防御貫通）",
        bonus_effect="pierce",
    ),
    "twin_buster_fullburst": UnisonArt(
        key="twin_buster_fullburst",
        name="ツインバスター・フルバースト",
        emoji="💥",
        mult=3.15,
        desc="2機の極太ビーム砲を同時最大出力で放つ殲滅合体技（会心大幅UP）",
        bonus_effect="crit",
    ),
    "satellite_photon_burst": UnisonArt(
        key="satellite_photon_burst",
        name="サテライト・フォトンバースト",
        emoji="🌙",
        mult=3.25,
        desc="月光砲とフォトン・トルピードを重ね撃つ破壊合体技（吸血＋火傷）",
        bonus_effect="lifesteal",
    ),
    "quiet_zero_resonance": UnisonArt(
        key="quiet_zero_resonance",
        name="クワイエット・ゼロ共鳴（パーメット8）",
        emoji="💠",
        mult=3.10,
        desc="GUND-ARMのデータストームを共有する奇跡の合体技（味方回復＋極大障壁）",
        bonus_effect="genesis",
    ),
    "moonlight_butterfly_wings": UnisonArt(
        key="moonlight_butterfly_wings",
        name="月光蝶・創世の翼",
        emoji="🦋",
        mult=3.50,
        desc="ナノマシンの虹翼が星域を覆い尽くす最強の合体奥義（超絶威力＋回復＆障壁）",
        bonus_effect="genesis",
    ),
}


def resolve_unison_art(
    el_a: str | None,
    el_b: str | None,
    *,
    mythical_a: bool = False,
    mythical_b: bool = False,
    mecha_a: bool = False,
    mecha_b: bool = False,
    species_a: str = "",
    species_b: str = "",
) -> UnisonArt:
    """2匹の属性・幻フラグ・メカ機体から発動する合体技を決定する。"""
    sps = {species_a, species_b}
    if "turn_butterfly" in sps:
        return UNISON_ARTS["moonlight_butterfly_wings"]
    if "aerial_gund" in sps:
        return UNISON_ARTS["quiet_zero_resonance"]
    if "double_x" in sps:
        return UNISON_ARTS["satellite_photon_burst"]
    if sps & {"zero_wing", "freedom_wing"}:
        return UNISON_ARTS["twin_buster_fullburst"]
    if mecha_a or mecha_b:
        return UNISON_ARTS["jet_stream_attack"]
    if mythical_a or mythical_b:
        return UNISON_ARTS["astral_genesis"]
    a = el_a or "fire"
    b = el_b or "fire"
    pair = {a, b}
    if pair == {"light", "dark"}:
        return UNISON_ARTS["eclipse_burst"]
    if pair == {"fire", "water"}:
        return UNISON_ARTS["steam_nova"]
    if pair == {"fire", "grass"}:
        return UNISON_ARTS["blaze_bloom"]
    if pair == {"water", "grass"}:
        return UNISON_ARTS["aqua_bloom"]
    if a == b:
        return UNISON_ARTS["elemental_drive"]
    if "light" in pair:
        return UNISON_ARTS["radiant_flare"]
    return UNISON_ARTS["abyss_vortex"]


def roll_newtype_awakening(hp_ratio: float = 1.0, *, is_mecha: bool = False) -> tuple[bool, float, str]:
    """ニュータイプ覚醒（⚡ピキーン！）判定。(発動したか, ダメージ倍率, 演出タグ)"""
    import random

    chance = 0.24 if hp_ratio <= 0.35 else 0.11
    if is_mecha:
        chance += 0.07
    if random.random() < chance:
        return True, 1.35, "⚡**ピキーン！ニュータイプ覚醒！**"
    return False, 1.0, ""


def chain_multiplier(chain_count: int) -> float:
    """連携チェイン数に応じたダメージ倍率（1Chain=1.0x、最大20Chain=2.52x）。"""
    c = max(1, min(20, int(chain_count)))
    return 1.0 + (c - 1) * 0.08


def world_boss_overdrive_mult(boss_max_hp: int, *, is_unison: bool = False) -> float:
    """超巨大レイドボス（50万〜300万HP）戦での爽快バースト補正。"""
    if boss_max_hp >= 2_500_000:
        return 16.0 if is_unison else 5.5
    if boss_max_hp >= 1_000_000:
        return 10.0 if is_unison else 3.5
    if boss_max_hp >= 400_000:
        return 6.0 if is_unison else 2.2
    if boss_max_hp >= 100_000:
        return 3.2 if is_unison else 1.4
    return 1.8 if is_unison else 1.0
