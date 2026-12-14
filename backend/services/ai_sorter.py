"""Deterministic-first OAU AI Auto-Sorter with 2.5s Gemini Flash JSON wrapper.

Always works with 0 latency failures:
1. Fast deterministic OAU keyword/synonym normalizer maps campus staples into canonical
   `(category, normalized_item_key, display_title)`.
2. If `GEMINI_API_KEY` is configured, attempts a structured JSON Gemini Flash call with
   a strict `AI_SORTER_TIMEOUT_SECONDS` (2.5s) timeout and validates output strictly
   against the 5 canonical categories — falling back silently to deterministic on any failure.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from typing import Literal

import httpx

from backend.config import Settings
from backend.schemas import CANONICAL_CATEGORIES

logger = logging.getLogger("backend.ai_sorter")

_STOPWORDS = frozenset(
    {
        "i",
        "want",
        "need",
        "buy",
        "bulk",
        "group",
        "pool",
        "split",
        "looking",
        "for",
        "a",
        "an",
        "the",
        "of",
        "in",
        "at",
        "on",
        "to",
        "around",
        "under",
        "max",
        "about",
        "oau",
        "campus",
        "hall",
        "awo",
        "faj",
        "fajuyi",
        "moremi",
        "angola",
        "mozambique",
        "maintenance",
        "asherifa",
        "mayfair",
        "gate",
        "please",
        "pls",
        "pack",
        "packs",
        "slot",
        "slots",
        "kg",
        "k",
        "ngn",
        "naira",
    }
)

# (keywords, canonical_key, canonical_category, display_title)
_OAU_CATALOG_RULES: tuple[tuple[tuple[str, ...], str, str, str], ...] = (
    (
        ("rice", "mama gold", "caprice", "ofada", "basmati", "royal stallion"),
        "rice_50kg_bag",
        "Foodstuffs & Groceries",
        "50kg Rice Bulk Split",
    ),
    (
        ("garri", "ijebu", "cassava"),
        "garri_25kg_bag",
        "Foodstuffs & Groceries",
        "Ijebu Garri Bulk Pack",
    ),
    (
        ("indomie", "noodle", "noodles", "minimie", "hungryman", "super pack"),
        "indomie_super_pack_carton",
        "Foodstuffs & Groceries",
        "Indomie Super Pack Cartons",
    ),
    (
        ("egg", "eggs", "crate", "crates"),
        "eggs_crate_jumbo",
        "Foodstuffs & Groceries",
        "Farm-Fresh Jumbo Egg Crates",
    ),
    (
        ("beans", "oloyin", "honey beans", "brown beans"),
        "beans_oloyin_bulk",
        "Foodstuffs & Groceries",
        "Oloyin Beans Bulk Split",
    ),
    (
        ("groundnut oil", "vegetable oil", "palm oil", "kings oil", "power oil", "cooking oil"),
        "cooking_oil_25l",
        "Foodstuffs & Groceries",
        "25L Cooking Oil Bulk Split",
    ),
    (
        ("spaghetti", "pasta", "macaroni", "golden penny"),
        "spaghetti_carton",
        "Foodstuffs & Groceries",
        "Spaghetti Bulk Carton",
    ),
    (
        ("semo", "semovita", "wheat", "poundo", "yam flour", "amala"),
        "swallow_flour_bulk",
        "Foodstuffs & Groceries",
        "Semovita / Flour Bulk Pack",
    ),
    (
        ("lab coat", "labcoat", "laboratory coat", "ward coat"),
        "lab_coat_white",
        "Academics & Lab Gear",
        "OAU White Cotton Lab Coats",
    ),
    (
        ("drawing board", "t-square", "tsquare", "mee 201", "drafting"),
        "engineering_drawing_board",
        "Academics & Lab Gear",
        "Engineering Drawing Board + T-Square",
    ),
    (
        ("past question", "past questions", "handout", "pq", "textbook", "textbooks", "manual"),
        "past_questions_pack",
        "Academics & Lab Gear",
        "OAU Textbooks & Past Questions Pack",
    ),
    (
        ("calculator", "casio", "fx-991", "scientific calculator"),
        "scientific_calculator_casio",
        "Academics & Lab Gear",
        "Casio Scientific Calculators (Bulk)",
    ),
    (
        ("stethoscope", "dissecting kit", "goggles", "safety boot", "coverall"),
        "clinical_lab_kit",
        "Academics & Lab Gear",
        "Clinical & Engineering Lab Kit",
    ),
    (
        ("gas", "cooking gas", "cylinder", "lpg", "refill"),
        "cooking_gas_refill",
        "Hostel & Utilities",
        "12.5kg Cooking Gas Bulk Refill",
    ),
    (
        ("mattress", "mouka", "vitafoam", "pillow", "bedsheet", "mosquito net"),
        "hostel_bedding_pack",
        "Hostel & Utilities",
        "Hostel Mattress & Bedding Bundle",
    ),
    (
        ("bucket", "kettle", "electric jug", "extension", "power strip", "hot plate", "lamp", "rechargeable"),
        "hostel_appliance_pack",
        "Hostel & Utilities",
        "Hostel Power & Appliance Bulk Deal",
    ),
    (
        ("lagos", "berger", "oshodi", "iyana ipaja", "lekki"),
        "bus_oau_lagos_berger",
        "Exam-Break Transport",
        "OAU -> Lagos Exam-Break Charter Bus",
    ),
    (
        ("ibadan", "iwo road", "challenge", "ui"),
        "bus_oau_ibadan",
        "Exam-Break Transport",
        "OAU -> Ibadan Exam-Break Charter Bus",
    ),
    (
        ("abuja", "abeokuta", "akure", "ilorin", "bus", "shuttle", "charter", "transport", "ride"),
        "bus_oau_interstate",
        "Exam-Break Transport",
        "OAU Interstate Exam-Break Charter",
    ),
    (
        ("power bank", "powerbank", "oraimo", "earbud", "charger", "flash drive", "usb"),
        "campus_powerbank_tech",
        "Essentials",
        "Oraimo Power Bank & Tech Bundle",
    ),
    (
        ("detergent", "soap", "toiletries", "toothpaste", "roll on", "perfume", "water", "dispenser"),
        "hostel_toiletries_pack",
        "Essentials",
        "Campus Toiletries & Essentials Pack",
    ),
)


@dataclass(frozen=True)
class SortResult:
    category: str
    normalized_item_key: str
    display_title: str
    ai_source: Literal["GEMINI", "FALLBACK"]


def _slugify_key(text: str) -> str:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    meaningful = [t for t in tokens if t not in _STOPWORDS and not t.isdigit()][:4]
    if not meaningful:
        meaningful = [t for t in tokens if len(t) >= 2][:3] or ["campus", "item"]
    return "_".join(meaningful)[:80]


def deterministic_sort(raw_text: str) -> SortResult:
    """Fast, zero-network OAU staple classifier & key normalizer."""
    cleaned = " ".join((raw_text or "").strip().split())
    lowered = cleaned.lower()

    for keywords, item_key, category, display_title in _OAU_CATALOG_RULES:
        for kw in keywords:
            if kw in lowered:
                return SortResult(
                    category=category,
                    normalized_item_key=item_key,
                    display_title=display_title,
                    ai_source="FALLBACK",
                )

    # Heuristic category fallback for unknown campus items
    if any(w in lowered for w in ("food", "milk", "milo", "sugar", "bread", "flour", "yam", "tomato", "oil")):
        cat = "Foodstuffs & Groceries"
    elif any(w in lowered for w in ("book", "course", "exam", "lab", "faculty", "dept", "print", "pen")):
        cat = "Academics & Lab Gear"
    elif any(w in lowered for w in ("room", "hostel", "fan", "light", "bulb", "solar", "inverter", "water")):
        cat = "Hostel & Utilities"
    elif any(w in lowered for w in ("trip", "travel", "park", "car", "sienna", "hiace", "ticket")):
        cat = "Exam-Break Transport"
    else:
        cat = "Essentials"

    key = _slugify_key(cleaned)
    title_clean = cleaned[:80].strip().capitalize() if cleaned else "OAU Campus Bulk Item"
    return SortResult(
        category=cat,
        normalized_item_key=key,
        display_title=title_clean,
        ai_source="FALLBACK",
    )


async def _call_gemini(raw_text: str, settings: Settings) -> SortResult | None:
    api_key = (settings.GEMINI_API_KEY or "").strip()
    if not api_key or "replace" in api_key.lower():
        return None

    prompt = (
        "Classify this Obafemi Awolowo University (OAU Nigeria) student bulk-buying item into strict JSON.\n"
        f"Allowed categories (exact string): {list(CANONICAL_CATEGORIES)}.\n"
        "Use canonical snake_case normalized_item_key values for common staples: "
        "rice_50kg_bag, garri_25kg_bag, indomie_super_pack_carton, eggs_crate_jumbo, "
        "lab_coat_white, engineering_drawing_board, cooking_gas_refill, bus_oau_lagos_berger, "
        "past_questions_pack, or a concise 2-4 word snake_case key.\n"
        f"Item text: {raw_text!r}\n"
        'Return ONLY JSON: {"category": "...", "normalized_item_key": "...", "display_title": "..."}'
    )
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.GEMINI_MODEL}:generateContent?key={api_key}"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }

    async with httpx.AsyncClient(timeout=settings.AI_SORTER_TIMEOUT_SECONDS) as client:
        resp = await client.post(url, json=payload)
        resp.raise_for_status()
        body = resp.json()

    candidates = body.get("candidates") or []
    if not candidates:
        return None
    parts = (candidates[0].get("content") or {}).get("parts") or []
    if not parts:
        return None
    text_out = str(parts[0].get("text") or "").strip()
    if text_out.startswith("```"):
        text_out = re.sub(r"^```(?:json)?\s*|\s*```$", "", text_out, flags=re.DOTALL).strip()

    parsed = json.loads(text_out)
    category = str(parsed.get("category") or "").strip()
    key = re.sub(r"[^a-z0-9_]+", "_", str(parsed.get("normalized_item_key") or "").strip().lower()).strip("_")
    display_title = str(parsed.get("display_title") or "").strip()[:120]

    if category not in CANONICAL_CATEGORIES or not key or not display_title:
        return None

    return SortResult(
        category=category,
        normalized_item_key=key[:80],
        display_title=display_title,
        ai_source="GEMINI",
    )


async def sort_campus_item(raw_text: str, settings: Settings) -> SortResult:
    """Sort an uploaded product/request via Gemini Flash (2.5s cap) with deterministic fallback."""
    fallback = deterministic_sort(raw_text)
    if not (settings.GEMINI_API_KEY or "").strip() or "replace" in settings.GEMINI_API_KEY.lower():
        return fallback

    try:
        gemini_result = await asyncio.wait_for(
            _call_gemini(raw_text, settings),
            timeout=settings.AI_SORTER_TIMEOUT_SECONDS,
        )
        if gemini_result is not None:
            return gemini_result
    except Exception as exc:
        logger.warning("Gemini AI sorter fell back to deterministic engine: %s", type(exc).__name__)

    return fallback
