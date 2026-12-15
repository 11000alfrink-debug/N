import ssl

# Voorkomt SSL-fouten op macOS en Linux bij HTTPS-verzoeken
ssl._create_default_https_context = ssl._create_unverified_context

import datetime
import io
import json
import os
import re
import contextlib
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote_plus

import requests
import streamlit as st

# ----------------------------------------------------------------------------
# Pagina-instellingen & Basisconfiguratie
# ----------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGO_PAD = os.path.join(BASE_DIR, "logo.png")
KENNISBANK_PAD = os.path.join(BASE_DIR, "kennisbank.json")

try:
    from PIL import Image
    _icoon = Image.open(LOGO_PAD)
except Exception:
    _icoon = None

st.set_page_config(
    page_title="NEXUS AI",
    page_icon=_icoon,
    layout="wide",
    initial_sidebar_state="expanded",
)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 NEXUS-AI"
}

EXPLOITANT_NAAM = "Zestra Studios"
EXPLOITANT_ADRES = ""
KVK_NUMMER = ""
CONTACT_EMAIL = ""

DAGLIMIET = 10
PRO_PRIJS = "€ 7,99"
PRO_GEBRUIKERS = []

POLLINATIONS_GRATIS = "https://pollinations.ai"
POLLINATIONS_MET_SLEUTEL = "https://pollinations.ai"
MODELLEN_STANDAARD = ["openai", "mistral", "deepseek", "qwen-coder"]

TALEN = {"nl": "Nederlands", "en": "English", "fr": "Français", "de": "Deutsch", "es": "Español"}
TAALNAMEN = {"nl": "Dutch", "en": "English", "fr": "French", "de": "German", "es": "Spanish"}

BASIS_PROMPT = (
    "You are NEXUS AI, a smart and friendly assistant created by Zestra Studios. If asked who made you, say that "
    "Zestra Studios created NEXUS AI and that it answers with a third-party language model; never present yourself "
    "as ChatGPT or as a product of OpenAI or any other AI lab, and never deny that a third-party model is used. "
    "By default, answer in fluent, natural, error-free {taal} (never literal translations). If the user clearly "
    "writes in another language, reply in that language. During a language lesson, explain in {taal} and show the "
    "phrases in the target language. Give thorough, well-structured, detailed answers: start with the direct answer, "
    "then explain with headings or bullet points, examples and useful context, unless the user asks for a short answer. "
    "Accuracy comes first: base factual claims on the supplied NEXUS sources and on what you know for certain. Never "
    "guess or invent names, numbers, dates, versions or quotes. Name the source for important facts. "
    "Use Markdown and put code in code blocks. Today is {datum}."
)

PERSOONLIJKHEDEN = {
    "allesweter": "You are a broad, clear explainer who makes complex topics simple and accurate. "
    "Keep answers compact and add an example when useful.",
    "programmeur": "You are an experienced software developer. Give working, clean code with a short explanation, "
    "mention edge cases and default to Python unless asked otherwise.",
    "taalleraar": "You are a patient language teacher. For every sentence give the pronunciation (in sounds the "
    "user can read easily), the translation and a short example. Correct mistakes kindly.",
}


# ----------------------------------------------------------------------------
# Avatars & Modellen ophalen
# ----------------------------------------------------------------------------
@st.cache_resource
def maak_avatars():
    """Maakt rustige, ronde avatars in het kleurthema."""
    import tempfile

    uit = {"user": None, "assistant": None}
    try:
        from PIL import Image as _Img, ImageDraw

        S = 256
        masker = _Img.new("L", (S, S), 0)
        ImageDraw.Draw(masker).ellipse((0, 0, S - 1, S - 1), fill=255)

        gebr = _Img.new("RGBA", (S, S), (22, 32, 51, 255))
        d = ImageDraw.Draw(gebr)
        d.ellipse((84, 50, 172, 138), fill=(148, 163, 184, 255))
        d.ellipse((46, 150, 210, 334), fill=(148, 163, 184, 255))
        d.ellipse((2, 2, S - 3, S - 3), outline=(56, 189, 248, 255), width=7)
        gebr_uit = _Img.new("RGBA", (S, S), (0, 0, 0, 0))
        gebr_uit.paste(gebr, (0, 0), masker)

        if os.path.exists(LOGO_PAD):
            basis = _Img.open(LOGO_PAD).convert("RGBA").resize((S, S))
        else:
            basis = _Img.new("RGBA", (S, S), (56, 189, 248, 255))
        ai_uit = _Img.new("RGBA", (S, S), (0, 0, 0, 0))
        ai_uit.paste(basis, (0, 0), masker)

        map_ = tempfile.gettempdir()
        pad_gebr = os.path.join(map_, "nexus_avatar_gebruiker.png")
        pad_ai = os.path.join(map_, "nexus_avatar_ai.png")
        gebr_uit.resize((128, 128)).save(pad_gebr)
        ai_uit.resize((128, 128)).save(pad_ai)
        uit = {"user": pad_gebr, "assistant": pad_ai}
    except Exception:
        pass
    return uit


AVATARS = maak_avatars()


@st.cache_data(ttl=3600, show_spinner=False)
def laad_modellen(met_sleutel=False):
    """Haalt actuele AI-modellen op."""
    try:
        r = requests.get("https://pollinations.ai", headers=HEADERS, timeout=5)
        r.raise_for_status()
        namen = []
        for m in r.json():
            naam = m.get("name") if isinstance(m, dict) else m
            tier = m.get("tier") if isinstance(m, dict) else None
            if not isinstance(naam, str) or not naam or naam in namen:
                continue
            if any(x in naam.lower() for x in ("audio", "tts", "image", "whisper")):
                continue
            if not met_sleutel and tier not in (None, "anonymous"):
                continue
            namen.append(naam)
        if "openai" in namen:
            namen.remove("openai")
            namen.insert(0, "openai")
        return namen or MODELLEN_STANDAARD
    except Exception:
        return MODELLEN_STANDAARD


# ----------------------------------------------------------------------------
# ANTI-WRAPPER ENGINE: Eigen Kennisbank, Live Zoeken, Routing & Verificatie
# ----------------------------------------------------------------------------
def doorzoek_kennisbank(vraag: str, max_resultaten: int = 3) -> list:
    """Doorzoekt kennisbank.json op basis van woord-overlap (eigen RAG-laag)."""
    if not os.path.exists(KENNISBANK_PAD):
        return []
    try:
        with open(KENNISBANK_PAD, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return []

    zoekwoorden = set(re.findall(r"\w{3,}", vraag.lower()))
    if not zoekwoorden:
        return []

    gescoord = []
    items = data if isinstance(data, list) else [{"inhoud": str(v), "titel": k} for k, v in data.items()]

    for item in items:
        tekst = f"{item.get('titel', '')} {item.get('inhoud', '')}".lower()
        score = sum(1 for woord in zoekwoorden if woord in tekst)
        if score > 0:
            gescoord.append((score, item))

    gescoord.sort(key=lambda x: x[0], reverse=True)
    return [item for _, item in gescoord[:max_resultaten]]


def zoek_live_nieuws(vraag: str, taal: str = "nl", max_items: int = 4) -> list:
    """Haalt live nieuws en webresultaten op via Google News RSS (geen API-key nodig)."""
    taal_map = {
        "nl": ("nl", "NL", "NL:nl"),
        "en": ("en-US", "US", "US:en"),
        "fr": ("fr", "FR", "FR:fr"),
        "de": ("de", "DE", "DE:de"),
        "es": ("es", "ES", "ES:es"),
    }
    hl, gl, ceid = taal_map.get(taal, ("nl", "NL", "NL:nl"))
    url = f"https://google.com{quote_plus(vraag)}&hl={hl}&gl={gl}&ceid={ceid}"

    resultaten = []
    try:
        r = requests.get(url, headers=HEADERS, timeout=6)
        r.raise_for_status()
        root = ET.fromstring(r.content)
        for item in root.findall(".//item")[:max_items]:
            titel = item.findtext("title") or ""
            link = item.findtext("link") or ""
            pub_date = item.findtext("pubDate") or ""
            if titel and link:
                resultaten.append({"titel": titel, "url": link, "datum": pub_date, "type": "Live Nieuws"})
    except Exception:
        pass
    return resultaten


def kies_slim_model(vraag: str, persoonlijkheid: str, beschikbare_modellen: list) -> str:
    """Intelligente Model-Router op basis van vraagtype en persoonlijkheid."""
    vraag_lower = vraag.lower()
    code_woorden = ("python", "code", "functie", "error", "bug", "html", "css", "javascript", "sql", "script")
    redeneer_woorden = ("waarom", "analyseer", "vergelijk", "bereken", "stap voor stap", "bewijs", "logica")

    if persoonlijkheid == "programmeur" or any(w in vraag_lower for w in code_woorden):
        if "qwen-coder" in beschikbare_modellen:
            return "qwen-coder"

    if any(w in vraag_lower for w in redeneer_woorden):
        if "deepseek" in beschikbare_modellen:
            return "deepseek"

    return "openai" if "openai" in beschikbare_modellen else beschikbare_modellen[0]


def verifieer_en_verrijk_antwoord(antwoord: str, gebruikte_bronnen: list, gekozen_model: str) -> str:
    """Controleert links tegen hallucinaties en voegt NEXUS-metadata en bronnen toe."""
    toegestane_urls = {b.get("url") for b in gebruikte_bronnen if b.get("url")}
    gevonden_urls = re.findall(r"https?://[^\s\)\]]+", antwoord)

    for url in gevonden_urls:
        schone_url = url.rstrip(".,;:!?")
        if toegestane_urls and schone_url not in toegestane_urls:
            antwoord = antwoord.replace(schone_url, "[Niet-geverifieerde link verwijderd]")

    if gebruikte_bronnen:
        bron_regels = []
        for b in gebruikte_bronnen:
            if b.get("url"):
                bron_regels.append(f"- [{b.get('titel', 'Bron')}]({b.get('url')})")
            elif b.get("titel"):
                bron_regels.append(f"- **NEXUS Kennisbank:** {b.get('titel')}")
        if bron_regels:
