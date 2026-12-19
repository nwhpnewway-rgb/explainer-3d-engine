#!/usr/bin/env python3
"""Tier-5 Post-Production Runner (2D HUD, Active-Word Subtitles & -14.1 LUFS TTS).

Designed to run identically on GitHub Actions runners and isolated cloud
sandboxes by attaching localized 2D HUD overlays, Active-Word Highlight
subtitles (Be Vietnam Pro, 0% '~' tilde in Vietnamese), and VieNeu-TTS v3 Turbo
voice tracks onto the 0%-text Clean Master video without re-rendering 3D.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

from tts_synth import (  # noqa: E402
    DEFAULT_TTS_ENGINE,
    assert_not_gtts,
    synthesize_bilingual_track,
)

TARGET_LUFS = -14.1
DEFAULT_FONT_FAMILY = "Be Vietnam Pro"

BRAND_PALETTE: dict[str, str] = {
    "navy_base": "#0A1628",
    "navy_gradient_top": "#13294B",
    "navy_gradient_bottom": "#050C18",
    "terrain_secondary_text": "#CBD5E1",
    "cyan_primary": "#06B6D4",
    "cyan_bright": "#38BDF8",
    "orange_accent": "#F97316",
}

DEFAULT_BRAND_PROFILE = "geo_facts"

BRAND_PROFILES: dict[str, dict[str, Any]] = {
    "EN": {
        "profile": "geo_facts",
        "lang": "en",
        "channel": "ZeroMeridian",
        "handle": "@zeromeridian3d",
        "watermark_filename": "watermark_zeromeridian_en_transparent.png",
        "watermark_default_enabled": True,
        "expected_png_size": (377, 100),
        "output_video": "FINAL_EN.mp4",
    },
    "VN": {
        "profile": "geo_facts",
        "lang": "vi",
        "channel": "Kinh Tuyến Số 0",
        "handle": "@kinhtuyenso0",
        "watermark_filename": "watermark_kinhtuyenso0_vn_transparent.png",
        "watermark_default_enabled": True,
        "expected_png_size": (417, 100),
        "output_video": "FINAL_VN.mp4",
    },
}

BRAND_PROFILE_PRESETS: dict[str, dict[str, dict[str, Any]]] = {
    "geo_facts": BRAND_PROFILES,
    "xray_civilian": {
        "EN": {
            "profile": "xray_civilian",
            "lang": "en",
            "channel": "X-Ray Engineering",
            "handle": "@xrayengineering3d",
            "watermark_filename": None,
            "watermark_default_enabled": False,
            "expected_png_size": None,
            "output_video": "FINAL_EN.mp4",
        },
        "VN": {
            "profile": "xray_civilian",
            "lang": "vi",
            "channel": "Giải Mã Kỹ Thuật 3D",
            "handle": "@giaimakythuat3d",
            "watermark_filename": None,
            "watermark_default_enabled": False,
            "expected_png_size": None,
            "output_video": "FINAL_VN.mp4",
        },
    },
    "nwl_tpl04": {
        "EN": {
            "profile": "nwl_tpl04",
            "lang": "en",
            "channel": "NWL TPL_04 Logistics",
            "handle": "@nwl_tpl04",
            "watermark_filename": None,
            "watermark_default_enabled": False,
            "expected_png_size": None,
            "output_video": "FINAL_EN.mp4",
        },
        "VN": {
            "profile": "nwl_tpl04",
            "lang": "vi",
            "channel": "Kỹ Thuật Logistics NWL",
            "handle": "@nwl_tpl04",
            "watermark_filename": None,
            "watermark_default_enabled": False,
            "expected_png_size": None,
            "output_video": "FINAL_VN.mp4",
        },
    },
    "clean": {
        "EN": {
            "profile": "clean",
            "lang": "en",
            "channel": "Clean Technical Cutaway",
            "handle": "@clean3d",
            "watermark_filename": None,
            "watermark_default_enabled": False,
            "expected_png_size": None,
            "output_video": "FINAL_EN.mp4",
        },
        "VN": {
            "profile": "clean",
            "lang": "vi",
            "channel": "Kỹ Thuật Cắt Lớp 3D",
            "handle": "@clean3d",
            "watermark_filename": None,
            "watermark_default_enabled": False,
            "expected_png_size": None,
            "output_video": "FINAL_VN.mp4",
        },
    },
}

BRAND_PROFILE_CHOICES = ("auto", *BRAND_PROFILE_PRESETS.keys())
GEO_FACTS_WATERMARK_FILENAMES = frozenset(
    {
        BRAND_PROFILES["EN"]["watermark_filename"],
        BRAND_PROFILES["VN"]["watermark_filename"],
    }
)

DEFAULT_WATERMARK_X = 48
DEFAULT_WATERMARK_Y = 110
DEFAULT_WATERMARK_WIDTH = 270
WATERMARK_WIDTH_MIN = 250
WATERMARK_WIDTH_MAX = 290
DEFAULT_WATERMARK_OPACITY = 0.80
WATERMARK_OPACITY_MIN = 0.78
WATERMARK_OPACITY_MAX = 0.85
DEFAULT_WATERMARK_POSITION = "top-left"
WATERMARK_POSITIONS = ("top-left", "top-right")
WATERMARK_MIN_X = 24
WATERMARK_MIN_Y = 90
WATERMARK_RIGHT_COLUMN_PX = 140
WATERMARK_SUBTITLE_ZONE_RATIO = 0.65
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

VN_SPOKEN_DIGIT_RE = re.compile(r"[0-9]")
VN_SPOKEN_FORBIDDEN_SYMBOL_RE = re.compile(r"[°~%$€£¥±×÷/\\#@&^*+=<>|]")
SPOKEN_UNIT_ABBREV_RE = re.compile(
    r"\b(?:km/h|m/s|km|mm|cm|ms|kg|ft|psi|kpa|lbs|lb|mph|usd|utc|akst|akdt)\b",
    re.IGNORECASE,
)
_EN_DIMENSION_RE = re.compile(r"\b(?:(?:2|2\.5|3)[Dd]|B2[BC]|4K)\b")
_EN_THOUSANDS_RE = re.compile(r"^[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?$")
_VN_THOUSANDS_RE = re.compile(r"^[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?$")

_VI_DIGITS = (
    "không",
    "một",
    "hai",
    "ba",
    "bốn",
    "năm",
    "sáu",
    "bảy",
    "tám",
    "chín",
)
_VI_SCALES = ("", "nghìn", "triệu", "tỷ")
_VI_UNIT_SPOKEN = {
    "km/h": "ki-lô-mét trên giờ",
    "m/s": "mét trên giây",
    "km": "ki-lô-mét",
    "mm": "mi-li-mét",
    "cm": "xen-ti-mét",
    "ms": "mi-li-giây",
    "kg": "ki-lô-gam",
    "ft": "phít",
    "psi": "pao trên in-chơ vuông",
    "kPa": "ki-lô-pát-xcan",
    "kpa": "ki-lô-pát-xcan",
    "lbs": "pao",
    "lb": "pao",
    "m": "mét",
    "h": "giờ",
    "s": "giây",
}

_EN_ONES = (
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
)
_EN_TENS = (
    "",
    "",
    "twenty",
    "thirty",
    "forty",
    "fifty",
    "sixty",
    "seventy",
    "eighty",
    "ninety",
)
_EN_SCALES = ("", "thousand", "million", "billion")
_EN_UNIT_SPOKEN = {
    "km/h": "kilometers per hour",
    "m/s": "meters per second",
    "km": "kilometers",
    "mm": "millimeters",
    "cm": "centimeters",
    "ms": "milliseconds",
    "kg": "kilograms",
    "ft": "feet",
    "psi": "pounds per square inch",
    "kPa": "kilopascals",
    "kpa": "kilopascals",
    "lbs": "pounds",
    "lb": "pounds",
    "m": "meters",
    "h": "hours",
    "s": "seconds",
}


def _vi_two_digits(n: int) -> str:
    if n < 10:
        return _VI_DIGITS[n]
    if n < 20:
        ones = n % 10
        if ones == 0:
            return "mười"
        if ones == 5:
            return "mười lăm"
        return f"mười {_VI_DIGITS[ones]}"
    tens, ones = divmod(n, 10)
    prefix = f"{_VI_DIGITS[tens]} mươi"
    if ones == 0:
        return prefix
    if ones == 1:
        return f"{prefix} mốt"
    if ones == 5:
        return f"{prefix} lăm"
    return f"{prefix} {_VI_DIGITS[ones]}"


def _vi_three_digits(n: int, full: bool = False) -> str:
    hundreds, rem = divmod(n, 100)
    parts: list[str] = []
    if hundreds > 0 or full:
        parts.append(f"{_VI_DIGITS[hundreds]} trăm")
        if rem == 0:
            return " ".join(parts)
        if rem < 10:
            parts.append(f"linh {_VI_DIGITS[rem]}")
            return " ".join(parts)
    parts.append(_vi_two_digits(rem))
    return " ".join(parts)


def vi_integer_to_words(n: int) -> str:
    """Convert an integer into pure Vietnamese words (0% digits)."""
    if n < 0:
        return f"âm {vi_integer_to_words(-n)}"
    if n == 0:
        return "không"
    groups: list[int] = []
    val = n
    while val > 0:
        groups.append(val % 1000)
        val //= 1000

    parts: list[str] = []
    top_idx = len(groups) - 1
    for idx in range(top_idx, -1, -1):
        grp = groups[idx]
        if grp == 0:
            continue
        chunk = _vi_three_digits(grp, full=(idx < top_idx))
        scale = _VI_SCALES[idx] if idx < len(_VI_SCALES) else ""
        parts.append(f"{chunk} {scale}".strip())
    return " ".join(parts)


def vi_number_to_words(raw: str) -> str:
    """Convert an Arabic numeric string (integer, thousands-grouped, or decimal) into Vietnamese words using 'phảy'."""
    text = raw.strip()
    negative = text.startswith("-")
    if negative:
        text = text[1:]

    if _VN_THOUSANDS_RE.fullmatch(text):
        text = text.replace(".", "")
    elif _EN_THOUSANDS_RE.fullmatch(text):
        text = text.replace(",", "")

    if "," in text or "." in text:
        sep = "," if "," in text else "."
        int_str, frac_str = text.split(sep, 1)
        int_words = vi_integer_to_words(int(int_str)) if int_str else "không"
        if frac_str.startswith("0") or len(frac_str) > 2:
            frac_words = " ".join(_VI_DIGITS[int(ch)] for ch in frac_str if ch.isdigit())
        else:
            frac_words = vi_integer_to_words(int(frac_str))
        spoken = f"{int_words} phảy {frac_words}".strip()
    else:
        spoken = vi_integer_to_words(int(text))
    return f"âm {spoken}" if negative else spoken


def _en_three_digits(n: int) -> str:
    hundreds, rem = divmod(n, 100)
    parts: list[str] = []
    if hundreds > 0:
        parts.append(f"{_EN_ONES[hundreds]} hundred")
    if rem > 0:
        if rem < 20:
            parts.append(_EN_ONES[rem])
        else:
            tens, ones = divmod(rem, 10)
            parts.append(f"{_EN_TENS[tens]}-{_EN_ONES[ones]}" if ones else _EN_TENS[tens])
    return " ".join(parts)


def en_integer_to_words(n: int) -> str:
    """Convert an integer into pure English words (0% digits)."""
    if n < 0:
        return f"minus {en_integer_to_words(-n)}"
    if n == 0:
        return "zero"
    groups: list[int] = []
    val = n
    while val > 0:
        groups.append(val % 1000)
        val //= 1000
    parts: list[str] = []
    for idx in range(len(groups) - 1, -1, -1):
        grp = groups[idx]
        if grp == 0:
            continue
        chunk = _en_three_digits(grp)
        scale = _EN_SCALES[idx] if idx < len(_EN_SCALES) else ""
        parts.append(f"{chunk} {scale}".strip())
    return " ".join(parts)


def en_number_to_words(raw: str) -> str:
    """Convert an Arabic numeric string into pure English words."""
    text = raw.strip()
    negative = text.startswith("-")
    if negative:
        text = text[1:]

    if _EN_THOUSANDS_RE.fullmatch(text):
        text = text.replace(",", "")
    elif _VN_THOUSANDS_RE.fullmatch(text):
        text = text.replace(".", "").replace(",", ".")
    else:
        text = text.replace(",", ".")

    if "." in text:
        int_str, frac_str = text.split(".", 1)
        int_words = en_integer_to_words(int(int_str)) if int_str else "zero"
        frac_words = " ".join(_EN_ONES[int(ch)] for ch in frac_str if ch.isdigit())
        spoken = f"{int_words} point {frac_words}".strip()
    else:
        spoken = en_integer_to_words(int(text))
    return f"minus {spoken}" if negative else spoken


def validate_vn_tts_spoken(text: str, context: str) -> None:
    """Ensure Vietnamese TTS text has 0% Arabic digits, 0% forbidden symbols, and 0% raw unit abbreviations."""
    if VN_SPOKEN_DIGIT_RE.search(text):
        raise ValueError(
            f"Strict VN TTS Guard violation: Arabic digit remaining in {context}: '{text}'"
        )
    sym = VN_SPOKEN_FORBIDDEN_SYMBOL_RE.search(text)
    if sym:
        raise ValueError(
            f"Strict VN TTS Guard violation: forbidden symbol '{sym.group(0)}' remaining in {context}: '{text}'"
        )
    abbr = SPOKEN_UNIT_ABBREV_RE.search(text)
    if abbr:
        raise ValueError(
            f"Strict VN TTS Guard violation: raw unit abbreviation '{abbr.group(0)}' remaining in {context}: '{text}'"
        )


def validate_tts_spoken(text: str, lang: str, context: str) -> None:
    """Validate pure-word spoken narration for both Vietnamese and English TTS."""
    if lang == "vi":
        validate_vn_tts_spoken(text, context)
        return
    cleaned = _EN_DIMENSION_RE.sub(" ", text)
    if VN_SPOKEN_DIGIT_RE.search(cleaned):
        raise ValueError(
            f"Strict EN TTS Guard violation: Arabic digit remaining in {context}: '{text}'"
        )
    sym = VN_SPOKEN_FORBIDDEN_SYMBOL_RE.search(cleaned)
    if sym:
        raise ValueError(
            f"Strict EN TTS Guard violation: forbidden symbol '{sym.group(0)}' remaining in {context}: '{text}'"
        )
    abbr = SPOKEN_UNIT_ABBREV_RE.search(cleaned)
    if abbr:
        raise ValueError(
            f"Strict EN TTS Guard violation: raw unit abbreviation '{abbr.group(0)}' remaining in {context}: '{text}'"
        )


def _compile_display_pattern(candidate: str) -> re.Pattern[str]:
    parts = [re.escape(tok) for tok in candidate.strip().split()]
    body = r"\s+".join(parts)
    prefix = r"(?<!\w)" if re.match(r"\w", candidate[0]) else ""
    suffix = r"(?!\w)" if re.match(r"\w", candidate[-1]) else ""
    return re.compile(prefix + body + suffix)


def _display_candidates(display_str: str, lang: str) -> list[str]:
    base = display_str.strip()
    candidates = [base]
    if "°" in base:
        deg_word = " độ " if lang == "vi" else " degrees "
        deg_variant = re.sub(r"\s*°\s*", deg_word, base).strip()
        if deg_variant not in candidates:
            candidates.append(deg_variant)
    if "%" in base:
        pct_word = " phần trăm" if lang == "vi" else " percent"
        pct_variant = re.sub(r"\s*%\s*", pct_word, base).strip()
        if pct_variant not in candidates:
            candidates.append(pct_variant)
    if lang == "vi" and re.search(r"\d,\d", base):
        dot_variant = re.sub(r"(\d),(\d)", r"\1.\2", base)
        if dot_variant not in candidates:
            candidates.append(dot_variant)
    if re.search(r"[1-9]\d{0,2}[.,]\d{3}", base):
        ungrouped = re.sub(r"([1-9]\d{0,2})[.,](\d{3})", r"\1\2", base)
        if ungrouped not in candidates:
            candidates.append(ungrouped)
    return candidates


_NUM_EXPR = r"\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?"


def _normalize_vi_unmapped(text: str) -> str:
    """Normalize remaining numeric/unit/symbol tokens into pure Vietnamese words."""
    out = re.sub(r"\b2[.,]5[Dd]\b", "hai phảy năm đê", text)
    out = re.sub(r"\b2[Dd]\b", "hai đê", out)
    out = re.sub(r"\b3[Dd]\b", "ba đê", out)
    out = re.sub(r"\bB2B\b", "bê hai bê", out)
    out = re.sub(r"\bB2C\b", "bê hai xê", out)
    out = re.sub(r"\b4K\b", "bốn ka", out)
    out = re.sub(r"\bUSD\b", "đô la Mỹ", out)

    out = re.sub(
        rf"(?<!\w)({_NUM_EXPR})\s*°\s*([A-Za-zÀ-ỹ]+)",
        lambda m: f"{vi_number_to_words(m.group(1))} độ {m.group(2)}",
        out,
    )
    out = re.sub(
        rf"(?<!\w)({_NUM_EXPR})\s*°",
        lambda m: f"{vi_number_to_words(m.group(1))} độ",
        out,
    )
    out = re.sub(
        rf"(?<!\w)({_NUM_EXPR})\s*%",
        lambda m: f"{vi_number_to_words(m.group(1))} phần trăm",
        out,
    )
    out = re.sub(
        rf"\$\s*({_NUM_EXPR})(?!\w)",
        lambda m: f"{vi_number_to_words(m.group(1))} đô la",
        out,
    )
    out = re.sub(
        rf"(?<!\w)({_NUM_EXPR})\s*\$",
        lambda m: f"{vi_number_to_words(m.group(1))} đô la",
        out,
    )
    out = re.sub(
        rf"(?<!\w)({_NUM_EXPR})\s*(km/h|m/s|km|mm|cm|ms|kg|ft|psi|kPa|kpa|lbs|lb|m|h|s)(?!\w)",
        lambda m: f"{vi_number_to_words(m.group(1))} {_VI_UNIT_SPOKEN[m.group(2)]}",
        out,
    )
    out = re.sub(
        rf"(?:(?<=^)|(?<=[\s(\[«\"']))-({_NUM_EXPR})(?!\w)",
        lambda m: f"âm {vi_number_to_words(m.group(1))}",
        out,
    )
    out = re.sub(
        rf"(?<!\w)({_NUM_EXPR})(?!\w)",
        lambda m: vi_number_to_words(m.group(1)),
        out,
    )
    out = out.replace("°", " độ ").replace("%", " phần trăm ").replace("$", " đô la ")
    return out


def _normalize_en_unmapped(text: str) -> str:
    """Normalize remaining numeric/unit/symbol tokens into pure English words while preserving 2D/2.5D/3D."""
    dim_tokens: dict[str, str] = {}

    def _protect_dim(match: re.Match[str]) -> str:
        tok = f"\x00DIM_{len(dim_tokens)}\x00"
        dim_tokens[tok] = match.group(0)
        return tok

    out = _EN_DIMENSION_RE.sub(_protect_dim, text)
    out = re.sub(
        rf"(?<!\w)({_NUM_EXPR})-(hour|day|minute|second|meter|kilometer|foot|stage|station|act|way|year)\b",
        lambda m: f"{en_number_to_words(m.group(1))}-{m.group(2)}",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(
        rf"(?<!\w)({_NUM_EXPR})\s*°\s*([A-Za-z]+)",
        lambda m: f"{en_number_to_words(m.group(1))} degrees {m.group(2)}",
        out,
    )
    out = re.sub(
        rf"(?<!\w)({_NUM_EXPR})\s*°",
        lambda m: f"{en_number_to_words(m.group(1))} degrees",
        out,
    )
    out = re.sub(
        rf"(?<!\w)({_NUM_EXPR})\s*%",
        lambda m: f"{en_number_to_words(m.group(1))} percent",
        out,
    )
    out = re.sub(
        rf"\$\s*({_NUM_EXPR})(?!\w)",
        lambda m: f"{en_number_to_words(m.group(1))} dollars",
        out,
    )
    out = re.sub(
        rf"(?<!\w)({_NUM_EXPR})\s*(km/h|m/s|km|mm|cm|ms|kg|ft|psi|kPa|kpa|lbs|lb|m|h|s)(?!\w)",
        lambda m: f"{en_number_to_words(m.group(1))} {_EN_UNIT_SPOKEN[m.group(2)]}",
        out,
    )
    out = re.sub(
        rf"(?<!\w)({_NUM_EXPR})(?!\w)",
        lambda m: en_number_to_words(m.group(1)),
        out,
    )
    out = out.replace("°", " degrees ").replace("%", " percent ").replace("$", " dollars ")
    for tok, orig in dim_tokens.items():
        out = out.replace(tok, orig)
    return out


def normalize_narration_for_tts(
    text: str,
    spec: dict[str, Any],
    act: dict[str, Any] | None,
    lang: str,
) -> str:
    """Deterministically map metrics_ssot display expressions to spoken forms and normalize for TTS."""
    metrics = spec.get("metrics_ssot") or {}
    act_refs = set((act or {}).get("metric_refs") or [])

    ordered_keys = [k for k in metrics if k in act_refs] + [
        k for k in metrics if k not in act_refs
    ]
    replacements: list[tuple[int, str, str]] = []
    for key in ordered_keys:
        entry = metrics.get(key)
        if not isinstance(entry, dict):
            continue
        display_str = str((entry.get("display") or {}).get(lang, "")).strip()
        spoken_str = str((entry.get("spoken") or {}).get(lang, "")).strip()
        if not display_str or not spoken_str:
            continue
        tier = 0 if key in act_refs else 1
        for cand in _display_candidates(display_str, lang):
            replacements.append((tier, cand, spoken_str))

    replacements.sort(key=lambda item: (item[0], -len(item[1])))

    placeholders: dict[str, str] = {}
    working = text
    for idx, (_tier, cand, spoken_str) in enumerate(replacements):
        pattern = _compile_display_pattern(cand)
        if pattern.search(working):
            token = f"\x00SSOT_{idx}\x00"
            placeholders[token] = spoken_str
            working = pattern.sub(token, working)

    if lang == "vi":
        working = _normalize_vi_unmapped(working)
    elif lang == "en":
        working = _normalize_en_unmapped(working)

    for token, spoken_str in placeholders.items():
        working = working.replace(token, spoken_str)

    if lang == "vi" and (
        VN_SPOKEN_DIGIT_RE.search(working)
        or VN_SPOKEN_FORBIDDEN_SYMBOL_RE.search(working)
    ):
        working = _normalize_vi_unmapped(working)
    elif lang == "en" and (
        VN_SPOKEN_DIGIT_RE.search(_EN_DIMENSION_RE.sub(" ", working))
        or VN_SPOKEN_FORBIDDEN_SYMBOL_RE.search(working)
    ):
        working = _normalize_en_unmapped(working)

    working = re.sub(r"\s{2,}", " ", working)
    working = re.sub(r"\s+([,.;:?!])", r"\1", working).strip()

    act_name = (act or {}).get("name", "unknown")
    validate_tts_spoken(working, lang, f"{act_name}.narration")
    return working


def _format_ass_time(seconds: float) -> str:
    total_cs = max(0, int(round(seconds * 100)))
    cs = total_cs % 100
    total_s = total_cs // 100
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def validate_localized_text(text: str, lang: str, context: str) -> None:
    if lang == "vi" and "~" in text:
        raise ValueError(
            f"Be Vietnam Pro compatibility error: '~' character found in Vietnamese text ({context})"
        )


def build_active_word_ass(
    spec: dict[str, Any],
    lang: str,
    canvas_width: int = 1080,
    canvas_height: int = 1920,
) -> str:
    """Generate ASS subtitle script with 65%-frame placement and Active-Word Highlight."""
    font_family = (spec.get("render_config") or {}).get("font_family") or DEFAULT_FONT_FAMILY
    # Vertical margin positioned near 65% canvas height from top (35% from bottom)
    margin_v = int(round(canvas_height * 0.35))
    font_size = 62 if canvas_width == 1080 else 54

    lines = [
        "[Script Info]",
        f"Title: {spec.get('spec_id', 'explainer')}_{lang}",
        "ScriptType: v4.00+",
        f"PlayResX: {canvas_width}",
        f"PlayResY: {canvas_height}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: ActiveWord,{font_family},{font_size},&H00FFFFFF,&H0000D4FF,&H000A1628,&H64000000,"
        f"-1,0,0,0,100,100,0,0,1,4,1,2,48,48,{margin_v},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    for act in spec.get("acts") or []:
        for cue in act.get("subtitles") or []:
            text = str((cue.get("text") or {}).get(lang, "")).strip()
            if not text:
                continue
            validate_localized_text(text, lang, f"{act.get('name')}.subtitles")
            start = float(cue["start_sec"])
            end = float(cue["end_sec"])
            highlights = set((cue.get("highlight_words") or {}).get(lang, []) or [])
            words = text.split()
            word_cs = max(5, int(round(((end - start) * 100.0) / max(1, len(words)))))
            styled_tokens = []
            for word in words:
                stripped = word.strip(",.?!:;\"'()[]")
                if stripped in highlights or word in highlights:
                    styled_tokens.append(
                        f"{{\\k{word_cs}\\c&H001673F9&}}{word}{{\\c&H00FFFFFF&}}"
                    )
                else:
                    styled_tokens.append(f"{{\\k{word_cs}}}{word}")
            ass_text = " ".join(styled_tokens)
            lines.append(
                f"Dialogue: 0,{_format_ass_time(start)},{_format_ass_time(end)},ActiveWord,,0,0,0,,{ass_text}"
            )

    return "\n".join(lines) + "\n"


def canonical_final_video_name(lang: str) -> str:
    """Return canonical bilingual final export filename (FINAL_VN.mp4 or FINAL_EN.mp4)."""
    if lang == "vi":
        return "FINAL_VN.mp4"
    if lang == "en":
        return "FINAL_EN.mp4"
    raise ValueError(f"Unsupported language '{lang}' (expected 'vi' or 'en')")


def resolve_brand_profile_name(
    spec: dict[str, Any] | None = None,
    brand_profile: str | None = None,
) -> str:
    """Resolve brand profile preset name from explicit override or director spec metadata."""
    if brand_profile is not None:
        norm_profile = brand_profile.strip().lower()
        if norm_profile and norm_profile != "auto":
            if norm_profile not in BRAND_PROFILE_PRESETS:
                allowed = ", ".join(sorted(BRAND_PROFILE_PRESETS))
                raise ValueError(
                    f"Unsupported brand_profile '{brand_profile}' (expected 'auto' or one of: {allowed})"
                )
            return norm_profile

    if not isinstance(spec, dict):
        return DEFAULT_BRAND_PROFILE

    art_override = (
        spec.get("art_direction_override")
        if isinstance(spec.get("art_direction_override"), dict)
        else {}
    )
    if art_override.get("disable_zeromeridian_watermark") is True:
        return "nwl_tpl04"

    raw_spec_profile = str(spec.get("brand_profile") or "").strip().lower()
    if raw_spec_profile in ("nwl_neutral_no_zeromeridian_wm", "nwl_tpl04"):
        return "nwl_tpl04"
    if raw_spec_profile in BRAND_PROFILE_PRESETS:
        return raw_spec_profile

    spec_branding = spec.get("branding") if isinstance(spec.get("branding"), dict) else {}
    channel_en = str(spec_branding.get("channel_en") or "").strip().lower()
    handle_en = str(spec_branding.get("handle_en") or "").strip().lower()
    if channel_en == "zeromeridian" or handle_en == "@zeromeridian3d":
        return "geo_facts"

    template_id = str(spec.get("template_id") or "").strip().lower()
    spec_id = str(spec.get("spec_id") or "").strip().lower()
    style = str(spec.get("style") or "").strip().upper()
    stage = str((spec.get("render_config") or {}).get("stage") or "").strip().lower()

    if (
        "nwl_tpl_04" in template_id
        or template_id.startswith("nwl_")
        or spec_id.startswith("nwl_")
        or style == "ENGINE_A_DARK_BLUEPRINT_XRAY"
    ):
        return "nwl_tpl04"
    if (
        style in ("CUTAWAY_XRAY", "XRAY_CUTAWAY_M4PRO")
        or stage == "xray_cutaway_studio"
        or spec_id.startswith(("xray_", "template_xray_"))
    ):
        return "xray_civilian"
    return DEFAULT_BRAND_PROFILE


def get_brand_profile(lang: str, profile: str = DEFAULT_BRAND_PROFILE) -> dict[str, Any]:
    """Return the brand profile for EN or VN/vi under the requested profile preset."""
    norm_profile = profile.strip().lower()
    if norm_profile not in BRAND_PROFILE_PRESETS:
        allowed = ", ".join(sorted(BRAND_PROFILE_PRESETS))
        raise ValueError(f"Unsupported brand profile '{profile}' (expected one of: {allowed})")
    preset = BRAND_PROFILE_PRESETS[norm_profile]
    norm = lang.strip().lower()
    if norm == "en":
        return dict(preset["EN"])
    if norm in ("vi", "vn"):
        return dict(preset["VN"])
    raise ValueError(f"Unsupported brand language '{lang}' (expected 'en' or 'vi'/'vn')")


def validate_png_file(path: str | Path) -> tuple[int, int]:
    """Verify file exists, is non-empty, has PNG magic header, and return IHDR (width, height)."""
    png_path = Path(path)
    if not png_path.exists() or not png_path.is_file():
        raise ValueError(f"Watermark PNG file not found: {png_path}")
    data = png_path.read_bytes()
    if not data:
        raise ValueError(f"Watermark PNG file is empty: {png_path}")
    if len(data) < 24 or data[:8] != PNG_MAGIC:
        raise ValueError(f"Invalid PNG magic header in watermark file: {png_path}")
    ihdr_len = struct.unpack(">I", data[8:12])[0]
    chunk_type = data[12:16]
    if chunk_type != b"IHDR" or ihdr_len != 13:
        raise ValueError(f"Invalid PNG IHDR chunk in watermark file: {png_path}")
    width, height = struct.unpack(">II", data[16:24])
    if width <= 0 or height <= 0:
        raise ValueError(
            f"Invalid PNG IHDR dimensions ({width}x{height}) in watermark file: {png_path}"
        )
    return int(width), int(height)


def validate_watermark_placement(
    x: int,
    y: int,
    display_width: int,
    opacity: float,
    src_w: int,
    src_h: int,
    frame_w: int = 1080,
    frame_h: int = 1920,
    position: str = DEFAULT_WATERMARK_POSITION,
) -> dict[str, Any]:
    """Fail-closed safe-zone validation for RGBA PNG watermark placement on 9:16 video."""
    if position not in WATERMARK_POSITIONS:
        raise ValueError(
            f"Invalid watermark position '{position}'; expected one of {WATERMARK_POSITIONS}"
        )
    for name, val in (
        ("x", x),
        ("y", y),
        ("display_width", display_width),
        ("src_w", src_w),
        ("src_h", src_h),
        ("frame_w", frame_w),
        ("frame_h", frame_h),
    ):
        if isinstance(val, bool) or not isinstance(val, int):
            raise ValueError(f"Watermark parameter '{name}' must be an integer, got {val!r}")
    if src_w <= 0 or src_h <= 0 or frame_w <= 0 or frame_h <= 0:
        raise ValueError("Source and frame dimensions must be positive integers")

    if isinstance(opacity, bool) or not isinstance(opacity, (int, float)):
        raise ValueError(f"Watermark opacity must be numeric, got {opacity!r}")
    op = float(opacity)
    if not (WATERMARK_OPACITY_MIN <= op <= WATERMARK_OPACITY_MAX):
        raise ValueError(
            f"Watermark opacity {op:.2f} out of allowed range "
            f"[{WATERMARK_OPACITY_MIN:.2f}, {WATERMARK_OPACITY_MAX:.2f}]"
        )

    if not (WATERMARK_WIDTH_MIN <= display_width <= WATERMARK_WIDTH_MAX):
        raise ValueError(
            f"Watermark display_width={display_width}px out of allowed range "
            f"[{WATERMARK_WIDTH_MIN}, {WATERMARK_WIDTH_MAX}]"
        )

    scaled_h = max(1, int(round(display_width * (src_h / src_w))))
    subtitle_zone_y = int(frame_h * WATERMARK_SUBTITLE_ZONE_RATIO)

    if y < WATERMARK_MIN_Y:
        raise ValueError(
            f"Watermark y={y} violates top safe margin (must be >= {WATERMARK_MIN_Y})"
        )
    if y >= subtitle_zone_y or (y + scaled_h) >= subtitle_zone_y:
        raise ValueError(
            f"Watermark overlaps bottom Active-Word subtitle zone (>= {subtitle_zone_y}px): "
            f"y={y}, scaled_h={scaled_h}, bottom={y + scaled_h}"
        )

    if position == "top-left":
        resolved_x = x
        if resolved_x < WATERMARK_MIN_X:
            raise ValueError(
                f"Watermark x={resolved_x} violates left safe margin (must be >= {WATERMARK_MIN_X})"
            )
        max_right = frame_w - WATERMARK_RIGHT_COLUMN_PX
        if resolved_x + display_width > max_right:
            raise ValueError(
                f"Watermark overlaps right interaction column ({WATERMARK_RIGHT_COLUMN_PX}px): "
                f"x+width={resolved_x + display_width} > {max_right}"
            )
    else:
        # top-right: x represents inset from the right edge (e.g., 48 -> W - w - 48)
        if x < WATERMARK_MIN_X:
            raise ValueError(
                f"Watermark top-right inset x={x} violates right safe margin (must be >= {WATERMARK_MIN_X})"
            )
        resolved_x = frame_w - display_width - x
        if resolved_x < WATERMARK_MIN_X or (resolved_x + display_width) > (frame_w - WATERMARK_MIN_X):
            raise ValueError(
                f"Watermark top-right placement out of horizontal frame bounds: "
                f"resolved_x={resolved_x}, width={display_width}, frame_w={frame_w}"
            )

    return {
        "position": position,
        "x": resolved_x,
        "margin_x": x,
        "y": y,
        "display_width": display_width,
        "scaled_height": scaled_h,
        "opacity": round(op, 2),
        "src_width": src_w,
        "src_height": src_h,
        "frame_width": frame_w,
        "frame_height": frame_h,
        "subtitle_zone_y": subtitle_zone_y,
    }


def build_watermark_filter_chain(
    x: int = DEFAULT_WATERMARK_X,
    y: int = DEFAULT_WATERMARK_Y,
    display_width: int = DEFAULT_WATERMARK_WIDTH,
    opacity: float = DEFAULT_WATERMARK_OPACITY,
    *,
    src_w: int = 377,
    src_h: int = 100,
    frame_w: int = 1080,
    frame_h: int = 1920,
    position: str = DEFAULT_WATERMARK_POSITION,
    base_stream: str = "[0:v]",
    watermark_stream: str = "[1:v]",
    output_stream: str = "[vout]",
) -> str:
    """Validate placement and build FFmpeg filter_complex string for RGBA PNG watermark overlay."""
    placement = validate_watermark_placement(
        x=x,
        y=y,
        display_width=display_width,
        opacity=opacity,
        src_w=src_w,
        src_h=src_h,
        frame_w=frame_w,
        frame_h=frame_h,
        position=position,
    )
    resolved_x = placement["x"]
    return (
        f"{watermark_stream}format=rgba,scale={display_width}:-1:flags=lanczos,"
        f"colorchannelmixer=aa={opacity:.2f}[wm];"
        f"{base_stream}[wm]overlay={resolved_x}:{y}:format=auto{output_stream}"
    )


def apply_watermark_overlay(
    input_video: str | Path,
    watermark_png: str | Path,
    output_video: str | Path,
    *,
    x: int = DEFAULT_WATERMARK_X,
    y: int = DEFAULT_WATERMARK_Y,
    display_width: int = DEFAULT_WATERMARK_WIDTH,
    opacity: float = DEFAULT_WATERMARK_OPACITY,
    position: str = DEFAULT_WATERMARK_POSITION,
    frame_w: int = 1080,
    frame_h: int = 1920,
) -> dict[str, Any]:
    """Validate RGBA PNG watermark and apply it onto input_video via ffmpeg."""
    in_path = Path(input_video)
    if not in_path.exists() or not in_path.is_file():
        raise ValueError(f"Input video not found: {in_path}")
    src_w, src_h = validate_png_file(watermark_png)
    placement = validate_watermark_placement(
        x=x,
        y=y,
        display_width=display_width,
        opacity=opacity,
        src_w=src_w,
        src_h=src_h,
        frame_w=frame_w,
        frame_h=frame_h,
        position=position,
    )
    filter_complex = build_watermark_filter_chain(
        x=x,
        y=y,
        display_width=display_width,
        opacity=opacity,
        src_w=src_w,
        src_h=src_h,
        frame_w=frame_w,
        frame_h=frame_h,
        position=position,
        base_stream="[0:v]",
        watermark_stream="[1:v]",
        output_stream="[vout]",
    )
    out_path = Path(output_video)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(in_path),
        "-i",
        str(watermark_png),
        "-filter_complex",
        filter_complex,
        "-map",
        "[vout]",
        "-map",
        "0:a?",
        "-c:v",
        "libx264",
        "-profile:v",
        "high",
        "-level:v",
        "4.2",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "copy",
        str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg watermark overlay failed: {proc.stderr.strip()}")
    return {
        "ok": True,
        "output_video": str(out_path),
        "placement": placement,
        "filter_complex": filter_complex,
    }


def _escape_ffmpeg_filter_path(path: str | Path) -> str:
    """Escape a filesystem path for FFmpeg libass filter arguments."""
    raw = Path(path).resolve().as_posix()
    return raw.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def measure_loudnorm_stats(
    media_path: str | Path,
    *,
    target_lufs: float = TARGET_LUFS,
    true_peak: float = -1.5,
    lra: float = 7.0,
) -> dict[str, Any]:
    """Run FFmpeg Pass-1 loudnorm analysis and parse measured_I / LRA / TP / thresh JSON."""
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-i",
        str(media_path),
        "-af",
        f"loudnorm=I={target_lufs}:TP={true_peak}:LRA={lra}:print_format=json",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg loudnorm pass-1 analysis failed: {proc.stderr.strip()}")
    stderr = proc.stderr or ""
    matches = re.findall(r"\{\s*\"input_i\"[\s\S]*?\}", stderr)
    if not matches:
        raise RuntimeError(
            f"Unable to parse loudnorm JSON stats from FFmpeg stderr for {media_path}"
        )
    stats = json.loads(matches[-1])
    return stats


def build_two_pass_loudnorm_filter(
    stats: dict[str, Any],
    *,
    target_lufs: float = TARGET_LUFS,
    true_peak: float = -1.5,
    lra: float = 7.0,
) -> str:
    """Construct exact FFmpeg Pass-2 linear loudnorm filter from Pass-1 measurements."""
    input_i = str(stats.get("input_i", "-inf")).strip().lower()
    if input_i in ("-inf", "inf", "nan", ""):
        return f"loudnorm=I={target_lufs}:TP={true_peak}:LRA={lra},aresample=48000"
    return (
        f"loudnorm=I={target_lufs}:TP={true_peak}:LRA={lra}:"
        f"measured_I={stats['input_i']}:"
        f"measured_LRA={stats['input_lra']}:"
        f"measured_TP={stats['input_tp']}:"
        f"measured_thresh={stats['input_thresh']}:"
        f"offset={stats['target_offset']}:"
        f"linear=true:print_format=summary,aresample=48000"
    )


def verify_rendered_video(
    video_path: str | Path,
    *,
    expected_width: int = 1080,
    expected_height: int = 1920,
    target_lufs: float = TARGET_LUFS,
) -> dict[str, Any]:
    """Verify final MP4 stream geometry, codec, duration, audio presence, and measured LUFS."""
    vpath = Path(video_path)
    if not vpath.is_file() or vpath.stat().st_size <= 0:
        raise RuntimeError(f"Rendered final video missing or empty: {vpath}")
    probe_proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(vpath),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if probe_proc.returncode != 0:
        raise RuntimeError(f"ffprobe verification failed on {vpath}: {probe_proc.stderr.strip()}")
    data = json.loads(probe_proc.stdout)
    streams = data.get("streams") or []
    vstreams = [s for s in streams if s.get("codec_type") == "video"]
    astreams = [s for s in streams if s.get("codec_type") == "audio"]
    if not vstreams:
        raise RuntimeError(f"No video stream in final video: {vpath}")
    if not astreams:
        raise RuntimeError(f"No audio stream in final video: {vpath}")
    v0 = vstreams[0]
    a0 = astreams[0]
    fmt = data.get("format") or {}
    width = int(v0.get("width", 0))
    height = int(v0.get("height", 0))
    pix_fmt = str(v0.get("pix_fmt", ""))
    duration_sec = float(fmt.get("duration") or v0.get("duration") or 0.0)

    if width != expected_width or height != expected_height:
        raise RuntimeError(
            f"Final video geometry mismatch: expected {expected_width}x{expected_height}, got {width}x{height}"
        )
    if pix_fmt != "yuv420p":
        raise RuntimeError(f"Final video pix_fmt must be yuv420p, got '{pix_fmt}'")
    if duration_sec <= 0.0:
        raise RuntimeError(f"Final video duration must be > 0, got {duration_sec}")

    loudness_stats = measure_loudnorm_stats(vpath, target_lufs=target_lufs)
    measured_i_str = str(loudness_stats.get("input_i", "-inf"))
    try:
        measured_lufs: float | None = float(measured_i_str)
    except ValueError:
        measured_lufs = None

    return {
        "ok": True,
        "path": str(vpath),
        "bytes": vpath.stat().st_size,
        "video": {
            "codec_name": v0.get("codec_name"),
            "pix_fmt": pix_fmt,
            "width": width,
            "height": height,
            "r_frame_rate": v0.get("r_frame_rate"),
        },
        "audio": {
            "codec_name": a0.get("codec_name"),
            "sample_rate": a0.get("sample_rate"),
            "channels": a0.get("channels"),
        },
        "duration_sec": round(duration_sec, 3),
        "measured_lufs": measured_lufs,
        "loudnorm_report": loudness_stats,
    }


def _load_sfx_kit_module():
    """Import sibling `sfx_kit.wyzowl_sfx` lazily for standalone or root execution."""
    if __package__ and __package__.startswith("engine_blueprint."):
        from engine_blueprint.sfx_kit import wyzowl_sfx

        return wyzowl_sfx
    bp_root = _THIS_DIR.parent
    if str(bp_root) not in sys.path:
        sys.path.append(str(bp_root))
    from sfx_kit import wyzowl_sfx

    return wyzowl_sfx


def extract_spec_sfx_kit_cues(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Collect optional `wyzowl/sfx-kit` cues from top-level spec and per-act definitions."""
    cues: list[dict[str, Any]] = []
    for raw in spec.get("sfx_kit_cues") or []:
        if not isinstance(raw, dict):
            raise ValueError("spec.sfx_kit_cues entries must be JSON objects")
        cues.append(dict(raw))

    for act in spec.get("acts") or []:
        if not isinstance(act, dict):
            continue
        act_start = float(act.get("start_sec", 0.0))
        for raw in act.get("sfx_kit_cues") or []:
            if not isinstance(raw, dict):
                raise ValueError(f"act '{act.get('name')}' sfx_kit_cues entries must be JSON objects")
            entry = dict(raw)
            if "t_event" not in entry and "offset_sec" in entry:
                entry["t_event"] = round(act_start + float(entry["offset_sec"]), 6)
            entry.setdefault("act", act.get("name"))
            cues.append(entry)
    return cues


def _resolve_sfx_kit_dir(sfx_kit_dir: str | Path | None) -> Path | None:
    if sfx_kit_dir is not None and str(sfx_kit_dir).strip():
        return Path(sfx_kit_dir)
    env_dir = os.environ.get("WYZOWL_SFX_KIT_DIR", "").strip()
    return Path(env_dir) if env_dir else None


def plan_post_sfx_kit_cues(
    cues: Sequence[dict[str, Any]],
    sfx_kit_dir: str | Path,
    *,
    start_input_index: int,
    verify_manifest_sha256: bool = True,
) -> tuple[list[Any], dict[str, Any]]:
    """Resolve, SHA-256 verify, and plan FFmpeg filter chains for wyzowl/sfx-kit cues."""
    sfx_mod = _load_sfx_kit_module()
    catalog = sfx_mod.SfxKitCatalog.from_dir(
        sfx_kit_dir,
        verify_manifest_sha256=verify_manifest_sha256,
    )
    planned: list[Any] = []
    warnings: list[str] = []
    for idx, cue in enumerate(cues):
        sound_id = cue.get("sound_id")
        if not isinstance(sound_id, str) or not sound_id.strip():
            raise ValueError(f"sfx_kit_cues[{idx}] missing valid 'sound_id'")
        if "t_event" not in cue:
            raise ValueError(f"sfx_kit_cues[{idx}] missing required 't_event'")
        planned_cue = catalog.plan_cue(
            sound_id,
            t_event=float(cue["t_event"]),
            input_index=start_input_index + idx,
            output_pad=f"[sfx_kit_{idx}]",
            rate=float(cue.get("rate", 1.0)),
            overlaps_voiceover=bool(cue.get("overlaps_voiceover", False)),
            extra_gain_db=float(cue.get("extra_gain_db", 0.0)),
            trim_end_sec=(
                float(cue["trim_end_sec"])
                if cue.get("trim_end_sec") is not None
                else None
            ),
            verify_sha256=True,
        )
        planned.append(planned_cue)
        warnings.extend(planned_cue.warnings)

    metadata = {
        "enabled": True,
        "kit": sfx_mod.get_pin_metadata(),
        "cache_dir": str(Path(sfx_kit_dir)),
        "cue_count": len(planned),
        "cues": [c.to_dict() for c in planned],
        "warnings": warnings,
    }
    return planned, metadata


def _mix_voice_and_bgm(
    voice_wav: Path,
    bgm_audio: Path,
    out_mix_wav: Path,
    bgm_volume: float = 0.12,
) -> Path:
    """Mix TTS voice track with ducked BGM/SFX audio before 2-pass -14.1 LUFS loudnorm."""
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(voice_wav),
        "-stream_loop",
        "-1",
        "-i",
        str(bgm_audio),
        "-filter_complex",
        f"[1:a]volume={bgm_volume:.3f}[bgm];[0:a][bgm]amix=inputs=2:duration=first:dropout_transition=2[mix]",
        "-map",
        "[mix]",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-c:a",
        "pcm_s16le",
        str(out_mix_wav),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg voice+BGM mix failed: {proc.stderr.strip()}")
    return out_mix_wav


def _mix_voice_bgm_and_sfx_kit(
    voice_wav: Path,
    out_mix_wav: Path,
    *,
    bgm_audio: Path | None = None,
    bgm_volume: float = 0.12,
    planned_sfx_cues: Sequence[Any] = (),
) -> Path:
    """Mix TTS voice, optional ducked BGM, and verified wyzowl/sfx-kit cues prior to 2-pass -14.1 LUFS."""
    if not planned_sfx_cues:
        if bgm_audio is not None:
            return _mix_voice_and_bgm(voice_wav, bgm_audio, out_mix_wav, bgm_volume=bgm_volume)
        return voice_wav

    cmd: list[str] = ["ffmpeg", "-y", "-i", str(voice_wav)]
    chains: list[str] = ["[0:a]aresample=48000[vo]"]
    mix_pads: list[str] = ["[vo]"]

    if bgm_audio is not None:
        cmd.extend(["-stream_loop", "-1", "-i", str(bgm_audio)])
        chains.append(f"[1:a]aresample=48000,volume={bgm_volume:.3f}[bgm]")
        mix_pads.append("[bgm]")

    for cue in planned_sfx_cues:
        if cue.wav_path is None:
            raise ValueError(f"Planned SFX cue '{cue.sound_id}' missing resolved wav_path")
        cmd.extend(["-i", str(cue.wav_path)])
        chains.append(cue.filter_chain)
        mix_pads.append(cue.output_pad)

    chains.append(
        f"{''.join(mix_pads)}amix=inputs={len(mix_pads)}:duration=first:dropout_transition=2:normalize=0[mix]"
    )
    cmd.extend(
        [
            "-filter_complex",
            ";".join(chains),
            "-map",
            "[mix]",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(out_mix_wav),
        ]
    )
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg voice+BGM+SFX mix failed: {proc.stderr.strip()}")
    return out_mix_wav


def probe_media_duration_sec(media_path: str | Path) -> float:
    """Probe media container duration in seconds via ffprobe."""
    mpath = Path(media_path)
    if not mpath.is_file() or mpath.stat().st_size <= 0:
        raise FileNotFoundError(f"Media file missing or empty: {mpath}")
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(mpath),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError(f"ffprobe duration probe failed on {mpath}: {proc.stderr.strip()}")
    return float(proc.stdout.strip())


def execute_live_post(
    *,
    spec: dict[str, Any],
    plan: dict[str, Any],
    lang: str,
    out_dir: Path,
    clean_master_path: Path,
    tts_engine: str = DEFAULT_TTS_ENGINE,
    voice: str | None = None,
    external_wav: Path | None = None,
    bgm_audio: Path | None = None,
    bgm_volume: float = 0.12,
    fonts_dir: Path | None = None,
    output_video_path: Path | None = None,
    sfx_kit_dir: str | Path | None = None,
    sfx_kit_cues: Sequence[dict[str, Any]] | None = None,
    verify_sfx_manifest_sha256: bool = True,
) -> dict[str, Any]:
    """Execute live bilingual post-production: neural TTS + WordBoundary ASS + Safe-Zone WM + 2-pass -14.1 LUFS."""
    assert_not_gtts(tts_engine, context="execute_live_post.tts_engine")
    if not clean_master_path.is_file() or clean_master_path.stat().st_size <= 0:
        raise FileNotFoundError(f"Clean Master MP4 not found or empty: {clean_master_path}")

    out_dir.mkdir(parents=True, exist_ok=True)
    canvas_w = int(plan["canvas"]["width"])
    canvas_h = int(plan["canvas"]["height"])

    # 1. Synthesize bilingual neural TTS (or consume external WAV) & synchronized Active-Word ASS
    tts_result = synthesize_bilingual_track(
        spec,
        lang=lang,
        out_dir=out_dir,
        engine=tts_engine,
        voice=voice,
        external_wav=external_wav,
        narration_segments=plan["narration_segments"],
        canvas_width=canvas_w,
        canvas_height=canvas_h,
    )
    voice_wav = Path(tts_result["wav_path"])
    ass_path = Path(tts_result["ass_path"])

    # Ensure Clean Master video is never shorter than neural TTS narration (prevent mid-sentence clipping)
    video_dur_sec = probe_media_duration_sec(clean_master_path)
    audio_dur_sec = float(tts_result["duration_ms"]) / 1000.0
    video_padded_sec = 0.0
    video_prefix = ""
    if audio_dur_sec > video_dur_sec:
        video_padded_sec = round((audio_dur_sec - video_dur_sec) + 0.35, 3)
        video_prefix = f"tpad=stop_mode=clone:stop_duration={video_padded_sec:.3f},"

    # 2. Optional voice + BGM + wyzowl/sfx-kit mix, followed by Pass-1 loudnorm analysis
    raw_sfx_cues = (
        list(sfx_kit_cues)
        if sfx_kit_cues is not None
        else extract_spec_sfx_kit_cues(spec)
    )
    resolved_sfx_dir = _resolve_sfx_kit_dir(sfx_kit_dir)
    live_sfx_meta: dict[str, Any] | None = None
    live_planned_sfx: list[Any] = []
    if raw_sfx_cues:
        if resolved_sfx_dir is None:
            raise ValueError(
                "sfx_kit_cues specified for live post-production but no --sfx-kit-dir "
                "or WYZOWL_SFX_KIT_DIR was provided"
            )
        mix_start_idx = 2 if bgm_audio is not None else 1
        live_planned_sfx, live_sfx_meta = plan_post_sfx_kit_cues(
            raw_sfx_cues,
            resolved_sfx_dir,
            start_input_index=mix_start_idx,
            verify_manifest_sha256=verify_sfx_manifest_sha256,
        )

    with tempfile.TemporaryDirectory(prefix=f"post_mix_{lang}_") as tmp:
        mix_wav = voice_wav
        if bgm_audio is not None and not bgm_audio.is_file():
            raise FileNotFoundError(f"BGM/SFX audio file not found: {bgm_audio}")
        if bgm_audio is not None or live_planned_sfx:
            mix_wav = _mix_voice_bgm_and_sfx_kit(
                voice_wav,
                Path(tmp) / f"mix_{lang}.wav",
                bgm_audio=bgm_audio,
                bgm_volume=bgm_volume,
                planned_sfx_cues=live_planned_sfx,
            )

        pass1_stats = measure_loudnorm_stats(mix_wav, target_lufs=TARGET_LUFS)
        two_pass_loudnorm = build_two_pass_loudnorm_filter(pass1_stats, target_lufs=TARGET_LUFS)

        # 3. Build FFmpeg filtergraph (optional tpad + Active-Word ASS + optional Safe-Zone RGBA PNG watermark + 2-pass loudnorm)
        escaped_ass = _escape_ffmpeg_filter_path(ass_path)
        ass_filter = f"ass=filename='{escaped_ass}'"
        if fonts_dir is not None and Path(fonts_dir).is_dir():
            escaped_fonts = _escape_ffmpeg_filter_path(fonts_dir)
            ass_filter = f"ass=filename='{escaped_ass}':fontsdir='{escaped_fonts}'"

        wm_info = plan.get("watermark") or {}
        final_out = output_video_path or (out_dir / plan["output_video"])
        final_out.parent.mkdir(parents=True, exist_ok=True)

        if wm_info.get("enabled"):
            wm_path = Path(str(wm_info["path"]))
            src_w, src_h = validate_png_file(wm_path)
            placement = wm_info["placement"]
            wm_chain = build_watermark_filter_chain(
                x=int(placement["margin_x"]),
                y=int(placement["y"]),
                display_width=int(placement["display_width"]),
                opacity=float(placement["opacity"]),
                src_w=src_w,
                src_h=src_h,
                frame_w=canvas_w,
                frame_h=canvas_h,
                position=str(placement["position"]),
                base_stream="[vsub]",
                watermark_stream="[2:v]",
                output_stream="[vout]",
            )
            filter_complex = (
                f"[0:v]{video_prefix}{ass_filter}[vsub];"
                f"{wm_chain};"
                f"[1:a]{two_pass_loudnorm}[aout]"
            )
            cmd = [
                "ffmpeg",
                "-y",
                "-i",
                str(clean_master_path),
                "-i",
                str(mix_wav),
                "-i",
                str(wm_path),
                "-filter_complex",
                filter_complex,
                "-map",
                "[vout]",
                "-map",
                "[aout]",
                "-c:v",
                "libx264",
                "-profile:v",
                "high",
                "-level:v",
                "4.2",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                "-shortest",
                str(final_out),
            ]
        else:
            filter_complex = (
                f"[0:v]{video_prefix}{ass_filter}[vout];"
                f"[1:a]{two_pass_loudnorm}[aout]"
            )
            cmd = [
                "ffmpeg",
                "-y",
                "-i",
                str(clean_master_path),
                "-i",
                str(mix_wav),
                "-filter_complex",
                filter_complex,
                "-map",
                "[vout]",
                "-map",
                "[aout]",
                "-c:v",
                "libx264",
                "-profile:v",
                "high",
                "-level:v",
                "4.2",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                "-shortest",
                str(final_out),
            ]

        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"Live FFmpeg post-production failed: {proc.stderr.strip()}")

    verification = verify_rendered_video(
        final_out,
        expected_width=canvas_w,
        expected_height=canvas_h,
        target_lufs=TARGET_LUFS,
    )
    verify_path = out_dir / f"post_verification_{lang}.json"
    verify_payload: dict[str, Any] = {
        "schema_version": "1.0.0",
        "spec_id": spec.get("spec_id"),
        "lang": lang,
        "output_video": str(final_out),
        "video_padded_sec": video_padded_sec,
        "tts": tts_result,
        "loudnorm_pass1": pass1_stats,
        "loudnorm_pass2_filter": two_pass_loudnorm,
        "verification": verification,
    }
    if live_sfx_meta is not None:
        verify_payload["sfx_kit"] = live_sfx_meta
    verify_path.write_text(json.dumps(verify_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return verify_payload


def build_post_plan(
    spec: dict[str, Any],
    anchors: dict[str, Any] | None,
    lang: str,
    clean_master_path: str | None = None,
    tts_engine: str = "VieNeu-TTS v3 Turbo",
    target_lufs: float = TARGET_LUFS,
    output_video_name: str | None = None,
    watermark_path: str | Path | None = None,
    watermark_x: int = DEFAULT_WATERMARK_X,
    watermark_y: int = DEFAULT_WATERMARK_Y,
    watermark_width: int = DEFAULT_WATERMARK_WIDTH,
    watermark_opacity: float = DEFAULT_WATERMARK_OPACITY,
    watermark_position: str = DEFAULT_WATERMARK_POSITION,
    require_watermark: bool = False,
    brand_profile: str | None = None,
    disable_watermark: bool = False,
    sfx_kit_dir: str | Path | None = None,
    sfx_kit_cues: Sequence[dict[str, Any]] | None = None,
    verify_sfx_manifest_sha256: bool = True,
) -> dict[str, Any]:
    assert_not_gtts(tts_engine, context="build_post_plan.tts_engine")
    if abs(float(target_lufs) - TARGET_LUFS) > 0.2:
        raise ValueError(f"target_lufs must be {TARGET_LUFS}, got {target_lufs}")
    if spec.get("storage_policy") != "0pct_vps_cloud_only":
        raise ValueError("storage_policy must be 0pct_vps_cloud_only")
    if disable_watermark and require_watermark:
        raise ValueError("Cannot combine disable_watermark=True with require_watermark=True")

    explicit_profile = (
        brand_profile is not None
        and brand_profile.strip().lower() not in ("", "auto")
    )
    resolved_profile_name = resolve_brand_profile_name(spec, brand_profile=brand_profile)
    brand = get_brand_profile(lang, profile=resolved_profile_name)
    spec_branding = spec.get("branding") if isinstance(spec.get("branding"), dict) else {}
    channel_key = "channel_en" if lang == "en" else "channel_vn"
    handle_key = "handle_en" if lang == "en" else "handle_vn"
    if explicit_profile:
        resolved_channel = str(brand["channel"])
        resolved_handle = str(brand["handle"])
    else:
        resolved_channel = str(spec_branding.get(channel_key) or brand["channel"])
        resolved_handle = str(spec_branding.get(handle_key) or brand["handle"])

    aspect = spec.get("aspect_ratio", "9:16")
    width, height = (1080, 1920) if aspect == "9:16" else (1920, 1080)
    anchor_lookup = {}
    if anchors:
        for item in anchors.get("anchors") or []:
            anchor_lookup[item["anchor_id"]] = item

    narration_segments = []
    hud_overlays = []
    for act in spec.get("acts") or []:
        narr = str((act.get("narration") or {}).get(lang, "")).strip()
        validate_localized_text(narr, lang, f"{act.get('name')}.narration")
        spoken_narr = normalize_narration_for_tts(narr, spec, act, lang)
        narration_segments.append(
            {
                "act": act["name"],
                "start_sec": act["start_sec"],
                "end_sec": act["end_sec"],
                "text": spoken_narr,
                "display_text": narr,
            }
        )
        for callout in act.get("hud_callouts") or []:
            label = str((callout.get("label") or {}).get(lang, "")).strip()
            validate_localized_text(label, lang, f"{act.get('name')}.hud_callouts")
            anchor_ref = anchor_lookup.get(callout.get("anchor_id"))
            hud_overlays.append(
                {
                    "id": callout["id"],
                    "act": act["name"],
                    "anchor_id": callout["anchor_id"],
                    "anchor_resolved": anchor_ref is not None,
                    "label": label,
                    "color": callout["color"],
                    "start_sec": act["start_sec"],
                    "end_sec": act["end_sec"],
                }
            )

    clean_master = clean_master_path or "clean_master_0pct_text.mp4"
    output_video = output_video_name or canonical_final_video_name(lang)
    loudnorm_filter = f"loudnorm=I={TARGET_LUFS}:TP=-1.5:LRA=7"

    effective_watermark_path = None if disable_watermark else watermark_path
    if (
        effective_watermark_path is not None
        and resolved_profile_name != "geo_facts"
        and Path(effective_watermark_path).name in GEO_FACTS_WATERMARK_FILENAMES
    ):
        raise ValueError(
            f"Cross-brand watermark guard: Geo Facts watermark '{Path(effective_watermark_path).name}' "
            f"cannot be applied to non-Geo profile '{resolved_profile_name}'. "
            "Pass --disable-watermark or provide a matching track watermark PNG."
        )

    if require_watermark and not effective_watermark_path:
        raise ValueError(
            f"--require-watermark enabled but no watermark PNG path provided for lang='{lang}'"
        )

    watermark_info: dict[str, Any] = {
        "enabled": False,
        "disabled_explicitly": bool(disable_watermark),
        "required": bool(require_watermark),
        "path": None,
        "filename": brand["watermark_filename"],
        "placement": None,
        "filter_complex": None,
    }
    raw_sfx_cues = (
        list(sfx_kit_cues)
        if sfx_kit_cues is not None
        else extract_spec_sfx_kit_cues(spec)
    )
    resolved_sfx_dir = _resolve_sfx_kit_dir(sfx_kit_dir)
    planned_sfx: list[Any] = []
    sfx_kit_meta: dict[str, Any] | None = None
    if raw_sfx_cues:
        if resolved_sfx_dir is None:
            raise ValueError(
                "sfx_kit_cues specified in spec but no --sfx-kit-dir or WYZOWL_SFX_KIT_DIR provided"
            )
        sfx_start_idx = 3 if effective_watermark_path else 2
        planned_sfx, sfx_kit_meta = plan_post_sfx_kit_cues(
            raw_sfx_cues,
            resolved_sfx_dir,
            start_input_index=sfx_start_idx,
            verify_manifest_sha256=verify_sfx_manifest_sha256,
        )

    def _build_audio_filter_and_inputs() -> tuple[str, list[str]]:
        if not planned_sfx:
            return f"[1:a]{loudnorm_filter}[aout]", []
        extra_inputs: list[str] = []
        audio_chains = ["[1:a]aresample=48000[vo]"]
        pads = ["[vo]"]
        for cue in planned_sfx:
            extra_inputs.extend(["-i", str(cue.wav_path)])
            audio_chains.append(cue.filter_chain)
            pads.append(cue.output_pad)
        audio_chains.append(
            f"{''.join(pads)}amix=inputs={len(pads)}:duration=first:dropout_transition=2:normalize=0[premaster]"
        )
        audio_chains.append(f"[premaster]{loudnorm_filter}[aout]")
        return ";".join(audio_chains), extra_inputs

    audio_graph, sfx_extra_inputs = _build_audio_filter_and_inputs()

    if effective_watermark_path:
        src_w, src_h = validate_png_file(effective_watermark_path)
        placement = validate_watermark_placement(
            x=watermark_x,
            y=watermark_y,
            display_width=watermark_width,
            opacity=watermark_opacity,
            src_w=src_w,
            src_h=src_h,
            frame_w=width,
            frame_h=height,
            position=watermark_position,
        )
        wm_filter = build_watermark_filter_chain(
            x=watermark_x,
            y=watermark_y,
            display_width=watermark_width,
            opacity=watermark_opacity,
            src_w=src_w,
            src_h=src_h,
            frame_w=width,
            frame_h=height,
            position=watermark_position,
            base_stream="[vsub]",
            watermark_stream="[2:v]",
            output_stream="[vout]",
        )
        watermark_info = {
            "enabled": True,
            "disabled_explicitly": False,
            "required": bool(require_watermark),
            "path": str(effective_watermark_path),
            "filename": Path(effective_watermark_path).name,
            "placement": placement,
            "filter_complex": wm_filter,
        }
        filter_complex = (
            f"[0:v]ass=subtitles_{lang}.ass[vsub];"
            f"{wm_filter};"
            f"{audio_graph}"
        )
        ffmpeg_cmd = [
            "ffmpeg",
            "-y",
            "-i",
            clean_master,
            "-i",
            f"tts_{lang}.wav",
            "-i",
            str(effective_watermark_path),
            *sfx_extra_inputs,
            "-filter_complex",
            filter_complex,
            "-map",
            "[vout]",
            "-map",
            "[aout]",
            "-c:v",
            "libx264",
            "-profile:v",
            "high",
            "-level:v",
            "4.2",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            output_video,
        ]
    else:
        ffmpeg_cmd = [
            "ffmpeg",
            "-y",
            "-i",
            clean_master,
            "-i",
            f"tts_{lang}.wav",
            *sfx_extra_inputs,
            "-filter_complex",
            f"[0:v]ass=subtitles_{lang}.ass[vout];{audio_graph}",
            "-map",
            "[vout]",
            "-map",
            "[aout]",
            "-c:v",
            "libx264",
            "-profile:v",
            "high",
            "-level:v",
            "4.2",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            output_video,
        ]

    font_family = (spec.get("render_config") or {}).get("font_family", DEFAULT_FONT_FAMILY)
    branding_info = {
        "profile": resolved_profile_name,
        "channel": resolved_channel,
        "handle": resolved_handle,
        "expected_watermark_filename": brand["watermark_filename"],
        "font_family": font_family,
        "palette": dict(BRAND_PALETTE),
    }

    plan_doc: dict[str, Any] = {
        "schema_version": "1.0.0",
        "spec_id": spec.get("spec_id"),
        "lang": lang,
        "clean_master_source": clean_master,
        "clean_master_zero_text": True,
        "clean_master_zero_watermark": True,
        "output_video": output_video,
        "tts_engine": tts_engine,
        "font_family": font_family,
        "branding": branding_info,
        "watermark": watermark_info,
        "audio_target_lufs": TARGET_LUFS,
        "loudnorm_filter": loudnorm_filter,
        "storage_policy": "0pct_vps_cloud_only",
        "canvas": {"width": width, "height": height},
        "narration_segments": narration_segments,
        "hud_overlays": hud_overlays,
        "ffmpeg_command": ffmpeg_cmd,
    }
    if sfx_kit_meta is not None:
        plan_doc["sfx_kit"] = sfx_kit_meta
    return plan_doc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Tier-5 Post-Production HUD, Active-Word Subtitles, Watermark & -14.1 LUFS TTS"
    )
    parser.add_argument("--spec", required=True, type=Path)
    parser.add_argument("--anchors", required=False, type=Path)
    parser.add_argument("--lang", required=True, choices=("vi", "en"))
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--clean-master", required=False, default=None)
    parser.add_argument("--output-name", required=False, default=None)
    parser.add_argument("--tts-engine", default="edge-tts")
    parser.add_argument("--voice", required=False, default=None)
    parser.add_argument("--external-wav", required=False, type=Path, default=None)
    parser.add_argument("--bgm-audio", required=False, type=Path, default=None)
    parser.add_argument("--bgm-volume", type=float, default=0.12)
    parser.add_argument("--sfx-kit-dir", required=False, type=Path, default=None)
    parser.add_argument("--fonts-dir", required=False, type=Path, default=None)
    parser.add_argument("--target-lufs", type=float, default=TARGET_LUFS)
    parser.add_argument("--watermark-en", required=False, type=Path, default=None)
    parser.add_argument("--watermark-vn", required=False, type=Path, default=None)
    parser.add_argument("--watermark-x", type=int, default=DEFAULT_WATERMARK_X)
    parser.add_argument("--watermark-y", type=int, default=DEFAULT_WATERMARK_Y)
    parser.add_argument("--watermark-width", type=int, default=DEFAULT_WATERMARK_WIDTH)
    parser.add_argument("--watermark-opacity", type=float, default=DEFAULT_WATERMARK_OPACITY)
    parser.add_argument(
        "--watermark-position",
        choices=WATERMARK_POSITIONS,
        default=DEFAULT_WATERMARK_POSITION,
    )
    parser.add_argument(
        "--brand-profile",
        choices=BRAND_PROFILE_CHOICES,
        default="auto",
    )
    parser.add_argument("--disable-watermark", action="store_true")
    parser.add_argument("--require-watermark", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    assert_not_gtts(args.tts_engine, context="--tts-engine")
    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    anchors = (
        json.loads(args.anchors.read_text(encoding="utf-8"))
        if args.anchors and args.anchors.exists()
        else None
    )

    selected_watermark = args.watermark_en if args.lang == "en" else args.watermark_vn

    plan = build_post_plan(
        spec=spec,
        anchors=anchors,
        lang=args.lang,
        clean_master_path=args.clean_master,
        tts_engine=args.tts_engine,
        target_lufs=args.target_lufs,
        output_video_name=args.output_name,
        watermark_path=selected_watermark,
        watermark_x=args.watermark_x,
        watermark_y=args.watermark_y,
        watermark_width=args.watermark_width,
        watermark_opacity=args.watermark_opacity,
        watermark_position=args.watermark_position,
        require_watermark=args.require_watermark,
        brand_profile=args.brand_profile,
        disable_watermark=args.disable_watermark,
        sfx_kit_dir=args.sfx_kit_dir,
    )
    ass_text = build_active_word_ass(
        spec=spec,
        lang=args.lang,
        canvas_width=plan["canvas"]["width"],
        canvas_height=plan["canvas"]["height"],
    )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    plan_path = args.out_dir / f"post_plan_{args.lang}.json"
    ass_path = args.out_dir / f"subtitles_{args.lang}.ass"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    ass_path.write_text(ass_text, encoding="utf-8")

    live_report: dict[str, Any] | None = None
    if not args.dry_run:
        if not args.clean_master:
            raise ValueError(
                "--clean-master is required when running live post-production (without --dry-run)."
            )
        live_report = execute_live_post(
            spec=spec,
            plan=plan,
            lang=args.lang,
            out_dir=args.out_dir,
            clean_master_path=Path(args.clean_master),
            tts_engine=args.tts_engine,
            voice=args.voice,
            external_wav=args.external_wav,
            bgm_audio=args.bgm_audio,
            bgm_volume=args.bgm_volume,
            fonts_dir=args.fonts_dir,
            sfx_kit_dir=args.sfx_kit_dir,
        )

    payload: dict[str, Any] = {
        "ok": True,
        "dry_run": args.dry_run,
        "lang": args.lang,
        "output_video": plan["output_video"],
        "plan_path": str(plan_path),
        "ass_path": str(ass_path),
        "audio_target_lufs": plan["audio_target_lufs"],
        "branding": plan["branding"],
        "watermark": plan["watermark"],
    }
    if live_report is not None:
        payload["live_post"] = live_report
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
