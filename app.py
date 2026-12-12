import ssl

# Voorkomt SSL-fouten op macOS en Linux bij HTTPS-verzoeken
ssl._create_default_https_context = ssl._create_unverified_context

import datetime
import hashlib
import hmac
import html
import json
import os
import random
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlparse

import requests
import streamlit as st

# ----------------------------------------------------------------------------
# Pagina-instellingen
# ----------------------------------------------------------------------------
st.set_page_config(page_title="NEXUS AI", page_icon="⚡", layout="wide", initial_sidebar_state="expanded")

KENNISBANK_PAD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kennisbank.json")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 NEXUS-AI"
}
AVATARS = {"user": "🧑‍💻", "assistant": "⚡"}

POLLINATIONS_GRATIS = "https://text.pollinations.ai/openai"
POLLINATIONS_MET_SLEUTEL = "https://gen.pollinations.ai/v1/chat/completions"
MODELLEN = ["openai", "mistral", "deepseek", "qwen-coder"]

SNELSTART = [
    ("📰 Laatste Nieuws", "Wat is het laatste nieuws van vandaag in Nederland en de wereld?"),
    (
        "🐍 Python Game",
        "Schrijf een leuke, kleine Python-game (zoals galgje of raad-het-getal) "
        "die ik direct in de terminal kan draaien, met korte uitleg.",
    ),
    ("🚀 Ruimtevaart Feit", "Vertel me een verrassend feit over ruimtevaart, met recente ontwikkelingen."),
    (
        "🇪🇸 Spaans Leren",
        "Leer me de 10 handigste Spaanse zinnen voor op vakantie, "
        "met uitspraak en vertaling naar het Nederlands.",
    ),
]

BASIS_PROMPT = (
    "Je bent NEXUS AI, een slimme, vriendelijke assistent. "
    "Je spreekt standaard vloeiend, natuurlijk en foutloos Nederlands, zonder kromme letterlijke "
    "vertalingen uit het Engels. Antwoord alleen in een andere taal als de gebruiker daar zelf om "
    "vraagt of als er een taalles wordt gevolgd (leg dan uit in het Nederlands en toon de zinnen "
    "in de doeltaal). Gebruik Markdown voor structuur en zet code altijd in codeblokken. "
    "Gebruik de aangeleverde internetbronnen en kennisbank wanneer ze relevant zijn, noem de bron "
    "bij naam en verzin nooit feiten. Als iets onzeker is, zeg dat eerlijk. "
    "Vandaag is het {datum}."
)

PERSOONLIJKHEDEN = {
    "🧠 Slimme Allesweter": "Je bent een brede, heldere uitlegger die complexe onderwerpen simpel en "
    "nauwkeurig maakt. Geef compacte antwoorden met waar nuttig een voorbeeld.",
    "💻 Meester-Programmeur": "Je bent een ervaren softwareontwikkelaar. Geef werkende, nette code met "
    "korte uitleg, benoem randgevallen en kies standaard Python tenzij anders gevraagd.",
    "🌍 Polyglot Taalleraar": "Je bent een geduldige taalleraar. Geef bij elke zin de uitspraak (in "
    "Nederlandse klanken), de vertaling en een kort voorbeeld. Corrigeer fouten vriendelijk.",
}

STOPWOORDEN = set(
    "de het een en of van voor in op aan met te dat die dit deze is zijn was waren wordt worden ik jij je "
    "u we wij ze zij hij zij me mij mijn jouw wat wie waar wanneer hoe waarom welke kun kan kunt wil "
    "wilt zou zal moet moeten ook nog wel niet geen maar dan als om bij uit over naar door er hier "
    "daar eens even graag alsjeblieft please vertel leer schrijf geef maak toon the a an and or of to "
    "in on at for with is are was were be what who where when how why which can could would should "
    "do does did me my you your tell give show make".split()
)

# ----------------------------------------------------------------------------
# Stijl (Dark Mode / Glassmorphism)
# ----------------------------------------------------------------------------
CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Sora:wght@600;700;800&family=Inter:wght@400;500;600&display=swap');

:root {
  --cyaan: #38bdf8;
  --paars: #818cf8;
  --glas: rgba(255, 255, 255, 0.06);
  --glas-sterk: rgba(255, 255, 255, 0.10);
  --rand: rgba(255, 255, 255, 0.13);
  --tekst: #e2e8f0;
  --dim: #94a3b8;
}

.stApp {
  background: linear-gradient(160deg, #1e1b4b 0%, #090d16 65%) fixed;
  color: var(--tekst);
}
.stApp, .stApp p, .stApp li, .stApp label, .stApp input, .stApp textarea {
  font-family: 'Inter', system-ui, sans-serif;
  color: var(--tekst);
}
.stApp h1, .stApp h2, .stApp h3, .stApp h4 {
  font-family: 'Sora', 'Inter', sans-serif;
  color: #f8fafc;
  letter-spacing: -0.01em;
}
.stApp a { color: var(--cyaan); }
header[data-testid="stHeader"] { background: transparent; }
#MainMenu, footer { visibility: hidden; }
.block-container { padding-top: 2rem; max-width: 1100px; }

/* Welkomstkaart */
.hero-card {
  position: relative; overflow: hidden;
  padding: 2.2rem 2.4rem; margin-bottom: 1.2rem;
  border-radius: 26px;
  background: linear-gradient(135deg, rgba(56,189,248,0.10), rgba(129,140,248,0.12));
  border: 1px solid var(--rand);
  backdrop-filter: blur(22px); -webkit-backdrop-filter: blur(22px);
  box-shadow: 0 24px 70px rgba(0,0,0,0.5), inset 0 0 0 1px rgba(56,189,248,0.06);
}
.hero-card::before {
  content: ""; position: absolute; width: 360px; height: 360px; right: -100px; top: -150px;
  background: radial-gradient(circle, rgba(129,140,248,0.50), transparent 65%);
  filter: blur(12px);
  animation: gloed 10s ease-in-out infinite alternate;
}
@keyframes gloed {
  from { transform: translate(0, 0) scale(1); }
  to   { transform: translate(-50px, 36px) scale(1.18); }
}
@media (prefers-reduced-motion: reduce) { .hero-card::before { animation: none; } }
.hero-inhoud { position: relative; z-index: 1; }
.hero-titel {
  font-family: 'Sora', sans-serif; font-weight: 800; margin: 0;
  font-size: clamp(2.6rem, 7vw, 4.4rem); letter-spacing: -0.035em; line-height: 1.05;
  background: linear-gradient(90deg, #38bdf8, #818cf8 75%);
  -webkit-background-clip: text; background-clip: text; color: transparent;
  filter: drop-shadow(0 0 22px rgba(56,189,248,0.35));
}
.hero-tekst { margin: 0.9rem 0 0.6rem; font-size: 1.08rem; color: #cbd5e1; max-width: 46rem; line-height: 1.55; }
.chip {
  display: inline-block; padding: 0.28rem 0.8rem; margin: 0.3rem 0.4rem 0 0;
  border-radius: 999px; font-size: 0.8rem; color: #cbd5e1;
  background: rgba(255,255,255,0.05); border: 1px solid var(--rand);
}

/* Knoppen */
.stButton > button {
  width: 100%; min-height: 3.1rem; border-radius: 16px; font-weight: 600;
  color: #f1f5f9; background: var(--glas); border: 1px solid var(--rand);
  backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px);
  transition: transform .18s ease, border-color .18s ease, box-shadow .18s ease, background .18s ease;
}
.stButton > button:hover {
  transform: translateY(-3px); color: #ffffff;
  border-color: var(--cyaan); background: rgba(56,189,248,0.12);
  box-shadow: 0 10px 28px rgba(56,189,248,0.28), 0 0 0 1px rgba(129,140,248,0.35);
}
.stButton > button:active { transform: translateY(-1px); }
.stButton > button:focus-visible { outline: 2px solid var(--cyaan); outline-offset: 2px; }

/* Chatkaarten */
div[data-testid="stChatMessage"] {
  background: var(--glas); border: 1px solid var(--rand); border-radius: 20px;
  padding: 1rem 1.2rem; margin-bottom: 0.9rem;
  backdrop-filter: blur(18px); -webkit-backdrop-filter: blur(18px);
  box-shadow: 0 12px 36px rgba(0,0,0,0.30);
}
div[data-testid="stChatMessage"]:has(img[alt="user avatar"]),
div[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
  border-color: rgba(129,140,248,0.35);
  background: linear-gradient(135deg, rgba(129,140,248,0.12), rgba(255,255,255,0.04));
}
div[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) {
  border-color: rgba(56,189,248,0.30);
}
div[data-testid="stChatMessage"] pre { border-radius: 12px; border: 1px solid var(--rand); }

/* Invoer */
div[data-testid="stBottom"], div[data-testid="stBottom"] > div { background: transparent; }
div[data-testid="stChatInput"],
div[data-testid="stChatInput"] > div {
  background: rgba(255,255,255,0.94) !important;
  border-radius: 18px;
}
div[data-testid="stChatInput"] {
  border: 1px solid var(--rand);
  backdrop-filter: blur(18px); -webkit-backdrop-filter: blur(18px);
  box-shadow: 0 10px 30px rgba(0,0,0,0.35);
}
div[data-testid="stChatInput"]:focus-within {
  border-color: var(--cyaan); box-shadow: 0 0 0 3px rgba(56,189,248,0.35);
}
div[data-testid="stChatInput"] textarea {
  background: transparent !important;
  color: #000000 !important;
  -webkit-text-fill-color: #000000 !important;
  caret-color: #000000;
}
div[data-testid="stChatInput"] textarea::placeholder {
  color: #475569 !important;
  -webkit-text-fill-color: #475569 !important;
  opacity: 1;
}
.stTextInput input, div[data-baseweb="select"] > div {
  background: rgba(255,255,255,0.06) !important; color: var(--tekst) !important;
  border: 1px solid var(--rand) !important; border-radius: 12px !important;
}

/* Uitklapblokken */
div[data-testid="stExpander"] {
  background: var(--glas); border: 1px solid var(--rand) !important; border-radius: 16px;
  backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px);
}
div[data-testid="stExpander"] summary { color: var(--tekst); }

/* Zijbalk */
section[data-testid="stSidebar"] {
  background: rgba(9,13,22,0.72);
  border-right: 1px solid var(--rand);
  backdrop-filter: blur(24px); -webkit-backdrop-filter: blur(24px);
}
.zijbalk-titel {
  font-family: 'Sora', sans-serif; font-weight: 800; font-size: 1.5rem;
  background: linear-gradient(90deg, #38bdf8, #818cf8);
  -webkit-background-clip: text; background-clip: text; color: transparent;
}
hr { border-color: var(--rand); }
</style>
"""

st.markdown(CSS, unsafe_allow_html=True)

NIEUWE_CSS = """
<style>
@property --hoek { syntax: '<angle>'; initial-value: 0deg; inherits: false; }
@property --n { syntax: '<integer>'; initial-value: 0; inherits: false; }
.block-container { position: relative; z-index: 1; }

/* Levende achtergrond */
.bg-lagen { position: fixed; inset: 0; z-index: -1; pointer-events: none; overflow: hidden; }
.orb { position: absolute; border-radius: 50%; filter: blur(80px); will-change: transform; }
.o1 { width: 520px; height: 520px; left: -140px; top: -100px; background: #38bdf8; opacity: .26; animation: zweef1 22s ease-in-out infinite alternate; }
.o2 { width: 620px; height: 620px; right: -180px; top: 18%; background: #818cf8; opacity: .30; animation: zweef2 28s ease-in-out infinite alternate; }
.o3 { width: 480px; height: 480px; left: 32%; bottom: -220px; background: #22d3ee; opacity: .16; animation: zweef3 25s ease-in-out infinite alternate; }
@keyframes zweef1 { to { transform: translate(220px, 160px) scale(1.25); } }
@keyframes zweef2 { to { transform: translate(-260px, 120px) scale(0.85); } }
@keyframes zweef3 { to { transform: translate(-200px, -140px) scale(1.3); } }
.aurora {
  position: absolute; left: 50%; top: -45%; width: 150vmax; height: 150vmax; margin-left: -75vmax;
  background: conic-gradient(from 0deg, transparent 0%, rgba(56,189,248,.10) 12%, transparent 30%, rgba(129,140,248,.13) 55%, transparent 75%);
  animation: draai-bg 70s linear infinite;
}
@keyframes draai-bg { to { transform: rotate(360deg); } }
.ster { position: absolute; left: 0; top: 0; width: 2px; height: 2px; border-radius: 50%; animation: fonkel 5s ease-in-out infinite alternate; }
.s2 { animation-delay: 2.5s; animation-duration: 7s; }
@keyframes fonkel { from { opacity: .25; } to { opacity: 1; } }

/* Navigatie */
.nav-merk { font-family: 'Sora', sans-serif; font-weight: 800; font-size: 1.55rem; padding-top: .25rem;
  background: linear-gradient(90deg, #38bdf8, #818cf8); -webkit-background-clip: text; background-clip: text; color: transparent; }
.bliksem { display: inline-block; -webkit-text-fill-color: initial; animation: knip 2.6s ease-in-out infinite; }
@keyframes knip { 0%, 100% { transform: scale(1); filter: drop-shadow(0 0 0 #38bdf8); } 50% { transform: scale(1.18); filter: drop-shadow(0 0 10px #38bdf8); } }
.stButton > button[kind="primary"], .stButton > button[data-testid="stBaseButton-primary"],
.stFormSubmitButton > button {
  background: linear-gradient(135deg, #38bdf8, #818cf8); color: #07101f; border: none; font-weight: 700;
  background-size: 160% 160%; animation: verloop 6s ease infinite;
}
@keyframes verloop { 0%, 100% { background-position: 0% 50%; } 50% { background-position: 100% 50%; } }
.stButton > button[kind="primary"]:hover, .stButton > button[data-testid="stBaseButton-primary"]:hover,
.stFormSubmitButton > button:hover { color: #020617; box-shadow: 0 12px 34px rgba(129,140,248,.45); }
div[data-testid="stForm"] { background: var(--glas); border: 1px solid var(--rand); border-radius: 22px; backdrop-filter: blur(18px); }
button[data-baseweb="tab"] { color: var(--dim); }
button[data-baseweb="tab"][aria-selected="true"] { color: #fff; }

/* Hero: draaiende gloeirand, glanzende titel, wisselende tekst */
.hero-card::after {
  content: ""; position: absolute; inset: 0; border-radius: inherit; padding: 2px; pointer-events: none;
  background: conic-gradient(from var(--hoek), #38bdf8, transparent 25%, #818cf8 50%, transparent 75%, #38bdf8);
  -webkit-mask: linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0);
  -webkit-mask-composite: xor; mask-composite: exclude;
  animation: draai-rand 6s linear infinite;
}
@keyframes draai-rand { to { --hoek: 360deg; } }
.hero-titel { background-image: linear-gradient(90deg, #38bdf8, #818cf8, #22d3ee, #38bdf8); background-size: 220% 100%; animation: glans 7s linear infinite; }
@keyframes glans { to { background-position: 220% 0; } }
.wissel { position: relative; height: 2rem; margin-top: .8rem; overflow: hidden; font-size: 1.3rem; font-weight: 600; }
.wissel span { position: absolute; left: 0; opacity: 0; animation: wissel 12s infinite; white-space: nowrap; }
.wissel span:nth-child(2) { animation-delay: 3s; } .wissel span:nth-child(3) { animation-delay: 6s; } .wissel span:nth-child(4) { animation-delay: 9s; }
.wissel b { color: #38bdf8; }
@keyframes wissel { 0% { opacity: 0; transform: translateY(100%); } 4%, 22% { opacity: 1; transform: translateY(0); } 27%, 100% { opacity: 0; transform: translateY(-100%); } }

/* Tellers */
.stats { display: flex; gap: 1rem; flex-wrap: wrap; margin: 1.2rem 0; }
.stat { flex: 1 1 170px; padding: 1.1rem 1.3rem; border-radius: 20px; background: var(--glas); border: 1px solid var(--rand); backdrop-filter: blur(16px); animation: opkomst .8s cubic-bezier(.2,.8,.2,1) backwards; }
.getal { font-family: 'Sora', sans-serif; font-weight: 800; font-size: 2.7rem; line-height: 1; color: #fff; }
.getal::before { counter-reset: n var(--n); content: counter(n); animation-duration: 2.4s; animation-delay: .4s; animation-timing-function: ease-out; animation-fill-mode: both; }
.t5 { --n: 5; } .t4 { --n: 4; } .t3 { --n: 3; }
.t5::before { animation-name: tel5; } .t4::before { animation-name: tel4; } .t3::before { animation-name: tel3; }
@keyframes tel5 { from { --n: 0; } to { --n: 5; } } @keyframes tel4 { from { --n: 0; } to { --n: 4; } } @keyframes tel3 { from { --n: 0; } to { --n: 3; } }
.stat small { display: block; margin-top: .4rem; color: var(--dim); font-size: .9rem; }

/* Lopende bronnenband */
.band { overflow: hidden; margin: 1.4rem 0; -webkit-mask-image: linear-gradient(90deg, transparent, #000 10%, #000 90%, transparent); mask-image: linear-gradient(90deg, transparent, #000 10%, #000 90%, transparent); }
.spoor { display: flex; gap: .9rem; width: max-content; animation: loop 30s linear infinite; }
.band:hover .spoor { animation-play-state: paused; }
.band .chip { margin: 0; font-size: .95rem; padding: .5rem 1.2rem; }
@keyframes loop { to { transform: translateX(-50%); } }

/* Kaarten */
.raster { display: grid; grid-template-columns: repeat(auto-fit, minmax(250px, 1fr)); gap: 1rem; margin: 1rem 0 1.6rem; }
.kaart { position: relative; overflow: hidden; padding: 1.4rem; border-radius: 22px; background: var(--glas); border: 1px solid var(--rand);
  backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px);
  transition: transform .35s cubic-bezier(.2,.8,.2,1), border-color .3s, box-shadow .3s;
  animation: opkomst .7s cubic-bezier(.2,.8,.2,1) backwards; animation-delay: calc(var(--i) * 90ms + 150ms); }
.kaart::before { content: ""; position: absolute; inset: 0; pointer-events: none; transform: translateX(-120%); transition: transform .8s ease;
  background: linear-gradient(115deg, transparent 30%, rgba(255,255,255,.14) 50%, transparent 70%); }
.kaart:hover { transform: translateY(-8px) scale(1.02); border-color: rgba(56,189,248,.6); box-shadow: 0 24px 60px rgba(56,189,248,.22), 0 0 0 1px rgba(129,140,248,.4); }
.kaart:hover::before { transform: translateX(120%); }
.icoon { display: inline-block; font-size: 2rem; transition: transform .4s cubic-bezier(.2,.8,.2,1); }
.kaart:hover .icoon { transform: rotate(-10deg) scale(1.25); }
.kaart h3 { margin: .6rem 0 .35rem; font-size: 1.1rem; }
.kaart p { margin: 0; color: #b6c2d4; font-size: .95rem; line-height: 1.6; }
@keyframes opkomst { from { opacity: 0; transform: translateY(28px) scale(.97); } }

/* Stappen */
.stappen { display: grid; gap: 1.2rem; margin: 1.2rem 0 1.8rem 1rem; padding-left: 2.4rem; border-left: 2px solid var(--rand); }
.stap { position: relative; animation: opkomst .7s ease backwards; animation-delay: calc(var(--i) * 140ms + 200ms); }
.stap::before { content: attr(data-nr); position: absolute; left: -3.45rem; top: 0; width: 2rem; height: 2rem; border-radius: 50%; display: grid; place-items: center;
  background: linear-gradient(135deg, #38bdf8, #818cf8); color: #07101f; font-weight: 700; animation: puls 2.6s infinite; animation-delay: calc(var(--i) * 450ms); }
@keyframes puls { 0% { box-shadow: 0 0 0 0 rgba(56,189,248,.55); } 70%, 100% { box-shadow: 0 0 0 14px rgba(56,189,248,0); } }
.stap h4 { margin: 0 0 .2rem; font-size: 1.05rem; } .stap p { margin: 0; color: #b6c2d4; line-height: 1.6; }
.sectiekop { margin: 2rem 0 .2rem; font-size: 1.7rem; animation: opkomst .7s ease backwards; }
.sectietekst { color: #b6c2d4; max-width: 46rem; line-height: 1.7; margin: 0 0 .6rem; }
div[data-testid="stChatMessage"] { animation: opkomst .45s ease backwards; }

@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation-duration: .01ms !important; animation-iteration-count: 1 !important; transition-duration: .01ms !important; }
}
</style>
"""
st.markdown(NIEUWE_CSS, unsafe_allow_html=True)

_rng = random.Random(7)


def _sterren(n):
    return ", ".join(
        f"{_rng.randint(0, 100)}vw {_rng.randint(0, 100)}vh 0 rgba(255,255,255,{_rng.choice([0.4, 0.6, 0.9])})"
        for _ in range(n)
    )


st.markdown(
    f"<style>.s1{{box-shadow:{_sterren(70)}}} .s2{{box-shadow:{_sterren(45)}}}</style>"
    '<div class="bg-lagen"><div class="aurora"></div><span class="orb o1"></span><span class="orb o2"></span>'
    '<span class="orb o3"></span><span class="ster s1"></span><span class="ster s2"></span></div>',
    unsafe_allow_html=True,
)


# ----------------------------------------------------------------------------
# Hulpfuncties
# ----------------------------------------------------------------------------
def _get(url, params=None, timeout=8):
    return requests.get(url, params=params, headers=HEADERS, timeout=timeout)


def _schoon(tekst):
    tekst = re.sub(r"<[^>]+>", "", tekst or "")
    return re.sub(r"\s+", " ", html.unescape(tekst)).strip()


def _kort(tekst, n=500):
    tekst = (tekst or "").strip()
    return tekst if len(tekst) <= n else tekst[:n].rsplit(" ", 1)[0] + "…"


def zoekwoorden(vraag):
    woorden = re.findall(r"[\w'-]+", vraag.lower(), re.UNICODE)
    kern = [w for w in woorden if w not in STOPWOORDEN and len(w) > 2]
    return " ".join(kern[:6]) if kern else vraag[:80]


# ----------------------------------------------------------------------------
# Internetbronnen (elk met eigen foutafhandeling)
# ----------------------------------------------------------------------------
def zoek_google_nieuws(q):
    try:
        r = _get(
            "https://news.google.com/rss/search",
            params={"q": q, "hl": "nl", "gl": "NL", "ceid": "NL:nl"},
        )
        r.raise_for_status()
        root = ET.fromstring(r.content)
        resultaten = []
        for item in root.iter("item"):
            titel = _schoon(item.findtext("title", ""))
            if not titel:
                continue
            uitgever = _schoon(item.findtext("source", ""))
            datum = _schoon(item.findtext("pubDate", ""))
            tekst = " – ".join(x for x in (uitgever, datum) if x)
            resultaten.append(
                {"bron": "Google Nieuws", "titel": titel, "tekst": tekst, "url": item.findtext("link", "").strip()}
            )
            if len(resultaten) >= 3:
                break
        return resultaten
    except Exception:
        return []


def zoek_duckduckgo(q):
    resultaten = []
    try:
        r = requests.post("https://html.duckduckgo.com/html/", data={"q": q}, headers=HEADERS, timeout=8)
        r.raise_for_status()
        titels = re.findall(r'(<a[^>]*class="result__a"[^>]*>)(.*?)</a>', r.text, re.DOTALL)
        snippets = re.findall(r'<a[^>]*class="result__snippet"[^>]*>(.*?)</a>', r.text, re.DOTALL)
        for i, (tag, titel) in enumerate(titels[:3]):
            href = (re.search(r'href="([^"]+)"', tag) or [None, ""])[1]
            href = html.unescape(href)
            if "uddg=" in href:
                href = parse_qs(urlparse(href).query).get("uddg", [href])[0]
            elif href.startswith("//"):
                href = "https:" + href
            resultaten.append(
                {
                    "bron": "DuckDuckGo",
                    "titel": _schoon(titel),
                    "tekst": _kort(_schoon(snippets[i]) if i < len(snippets) else "", 300),
                    "url": href,
                }
            )
    except Exception:
        resultaten = []
    if resultaten:
        return resultaten
    try:  # Reserve: DuckDuckGo Instant Answer API
        r = _get(
            "https://api.duckduckgo.com/",
            params={"q": q, "format": "json", "no_html": 1, "skip_disambig": 1},
        )
        r.raise_for_status()
        data = r.json()
        if data.get("AbstractText"):
            resultaten.append(
                {
                    "bron": "DuckDuckGo",
                    "titel": data.get("Heading") or q,
                    "tekst": _kort(data["AbstractText"], 300),
                    "url": data.get("AbstractURL", ""),
                }
            )
        for t in data.get("RelatedTopics", []):
            if t.get("Text") and len(resultaten) < 3:
                resultaten.append(
                    {
                        "bron": "DuckDuckGo",
                        "titel": _kort(t["Text"], 80),
                        "tekst": _kort(t["Text"], 300),
                        "url": t.get("FirstURL", ""),
                    }
                )
    except Exception:
        pass
    return resultaten


def zoek_wikipedia(taal, q):
    naam = "Wikipedia NL" if taal == "nl" else "Wikipedia EN"
    try:
        r = _get(
            f"https://{taal}.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "generator": "search",
                "gsrsearch": q,
                "gsrlimit": 3,
                "prop": "extracts|info",
                "exintro": 1,
                "explaintext": 1,
                "exchars": 1000,
                "exlimit": 3,
                "inprop": "url",
                "redirects": 1,
                "format": "json",
            },
        )
        r.raise_for_status()
        paginas = (r.json().get("query") or {}).get("pages", {})
        for p in sorted(paginas.values(), key=lambda x: x.get("index", 99)):
            if p.get("extract"):
                return [
                    {
                        "bron": naam,
                        "titel": p.get("title", q),
                        "tekst": p["extract"].strip(),
                        "url": p.get("fullurl", ""),
                    }
                ]
    except Exception:
        pass
    return []


def zoek_openalex(q):
    try:
        r = _get("https://api.openalex.org/works", params={"search": q, "per-page": 2})
        r.raise_for_status()
        resultaten = []
        for w in r.json().get("results", []):
            auteurs = ", ".join(
                (a.get("author") or {}).get("display_name", "")
                for a in (w.get("authorships") or [])[:3]
                if (a.get("author") or {}).get("display_name")
            )
            jaar = w.get("publication_year")
            tekst = " ".join(x for x in (auteurs, f"({jaar})" if jaar else "") if x)
            resultaten.append(
                {
                    "bron": "OpenAlex Wetenschap",
                    "titel": w.get("display_name") or "Wetenschappelijk artikel",
                    "tekst": tekst,
                    "url": w.get("doi") or w.get("id", ""),
                }
            )
        return resultaten
    except Exception:
        return []


def verzamel_bronnen(vraag):
    """Doorzoekt de 5 bronnen tegelijk."""
    q = zoekwoorden(vraag)
    taken = [
        lambda: zoek_google_nieuws(q),
        lambda: zoek_duckduckgo(q),
        lambda: zoek_wikipedia("nl", q),
        lambda: zoek_wikipedia("en", q),
        lambda: zoek_openalex(q),
    ]
    resultaten = []
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = [pool.submit(t) for t in taken]
        for f in futures:
            try:
                resultaten.extend(f.result(timeout=15))
            except Exception:
                continue
    return resultaten


# ----------------------------------------------------------------------------
# Kennisbank (kennisbank.json)
# ----------------------------------------------------------------------------
def kennisbank_pad():
    """Gasten delen kennisbank.json; ingelogde gebruikers hebben een eigen bestand."""
    naam = st.session_state.get("gebruiker")
    if not naam:
        return KENNISBANK_PAD
    return os.path.join(os.path.dirname(KENNISBANK_PAD), f"kennisbank_{naam}.json")


def laad_kennisbank():
    try:
        with open(kennisbank_pad(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def bewaar_kennisbank(lijst):
    try:
        with open(kennisbank_pad(), "w", encoding="utf-8") as f:
            json.dump(lijst, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False


def zoek_kennisbank(vraag, max_items=2):
    kern = set(zoekwoorden(vraag).split())
    scores = []
    for item in laad_kennisbank():
        titel = set(re.findall(r"[\w'-]+", item.get("onderwerp", "").lower()))
        tekst = set(re.findall(r"[\w'-]+", item.get("samenvatting", "").lower()))
        score = 3 * len(kern & titel) + len(kern & tekst)
        if score > 0:
            scores.append((score, item))
    scores.sort(key=lambda x: x[0], reverse=True)
    return [
        {
            "bron": "Kennisbank",
            "titel": item["onderwerp"],
            "tekst": _kort(item.get("samenvatting", ""), 500),
            "url": (item.get("bronnen") or [""])[0],
        }
        for _, item in scores[:max_items]
    ]


def onderzoek_en_bewaar(onderwerp):
    q = onderwerp.strip()
    taken = [lambda: zoek_wikipedia("nl", q), lambda: zoek_wikipedia("en", q), lambda: zoek_duckduckgo(q)]
    gevonden = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for f in [pool.submit(t) for t in taken]:
            try:
                gevonden.extend(f.result(timeout=15))
            except Exception:
                continue
    if not gevonden:
        return False
    samenvatting = "\n\n".join(f"[{b['bron']}] {b['titel']}: {b['tekst']}" for b in gevonden)
    item = {
        "onderwerp": q,
        "samenvatting": samenvatting,
        "bronnen": [b["url"] for b in gevonden if b["url"]],
        "datum": datetime.date.today().isoformat(),
    }
    kb = [k for k in laad_kennisbank() if k.get("onderwerp", "").lower() != q.lower()]
    kb.append(item)
    return bewaar_kennisbank(kb)


# ----------------------------------------------------------------------------
# AI-engine (Pollinations)
# ----------------------------------------------------------------------------
def bouw_berichten(prompt, historie, persoonlijkheid, bronnen):
    systeem = BASIS_PROMPT.format(datum=datetime.date.today().strftime("%d-%m-%Y"))
    systeem += "\n\n" + PERSOONLIJKHEDEN[persoonlijkheid]
    if bronnen:
        context = "\n".join(f"[{b['bron']}] {b['titel']}: {b['tekst']}" for b in bronnen)[:4500]
        systeem += "\n\nActuele informatie uit internetbronnen en kennisbank (kan onvolledig zijn):\n" + context
    berichten = [{"role": "system", "content": systeem}]
    for m in historie[-8:]:
        berichten.append({"role": m["rol"], "content": m["tekst"]})
    berichten.append({"role": "user", "content": prompt})
    return berichten


def vraag_ai(berichten, model, api_key):
    if api_key:
        url = POLLINATIONS_MET_SLEUTEL
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}
    else:
        url = POLLINATIONS_GRATIS
        headers = {"Content-Type": "application/json"}
    fout = None
    for m in dict.fromkeys([model, "openai"]):
        try:
            r = requests.post(
                url,
                headers=headers,
                json={"model": m, "messages": berichten, "temperature": 0.7},
                timeout=60,
            )
            r.raise_for_status()
            tekst = r.json()["choices"][0]["message"]["content"]
            if tekst and tekst.strip():
                return tekst.strip()
            fout = RuntimeError("Leeg antwoord")
        except Exception as e:
            fout = e
    raise RuntimeError(f"AI-server niet bereikbaar: {fout}")


def bronnen_markdown(bronnen):
    if not bronnen:
        return "_Geen bronnen gevonden._"
    groepen = {}
    for b in bronnen:
        groepen.setdefault(b["bron"], []).append(b)
    regels = []
    for naam, items in groepen.items():
        regels.append(f"**{naam}**")
        for b in items:
            titel = b["titel"].replace("[", "(").replace("]", ")")
            kop = f"[{titel}]({b['url']})" if b.get("url") else titel
            tekst = f" — {_kort(b['tekst'], 400)}" if b.get("tekst") else ""
            regels.append(f"- {kop}{tekst}")
        regels.append("")
    return "\n".join(regels)


# ----------------------------------------------------------------------------
# Sessiestatus
# ----------------------------------------------------------------------------

# ----------------------------------------------------------------------------
# Accounts (lokaal bestand, wachtwoorden als PBKDF2-hash met uniek zout)
# ----------------------------------------------------------------------------
GEBRUIKERS_PAD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gebruikers.json")


def laad_gebruikers():
    try:
        with open(GEBRUIKERS_PAD, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _hash(wachtwoord, zout_hex):
    return hashlib.pbkdf2_hmac("sha256", wachtwoord.encode("utf-8"), bytes.fromhex(zout_hex), 200_000).hex()


def maak_account(naam, wachtwoord):
    naam = naam.strip().lower()
    if not re.fullmatch(r"[a-z0-9_.-]{3,24}", naam):
        return False, "Kies een gebruikersnaam van 3 tot 24 tekens (letters, cijfers, _ . -)."
    if len(wachtwoord) < 6:
        return False, "Je wachtwoord moet minstens 6 tekens hebben."
    gebruikers = laad_gebruikers()
    if naam in gebruikers:
        return False, "Deze gebruikersnaam is al in gebruik."
    zout = os.urandom(16).hex()
    gebruikers[naam] = {"zout": zout, "hash": _hash(wachtwoord, zout), "aangemaakt": datetime.date.today().isoformat()}
    try:
        with open(GEBRUIKERS_PAD, "w", encoding="utf-8") as f:
            json.dump(gebruikers, f, indent=2)
    except Exception:
        return False, "Het account kon niet worden opgeslagen."
    return True, naam


def controleer_login(naam, wachtwoord):
    gegevens = laad_gebruikers().get(naam.strip().lower())
    if not gegevens:
        return False
    return hmac.compare_digest(_hash(wachtwoord, gegevens["zout"]), gegevens["hash"])


def log_in(naam):
    st.session_state.gebruiker = naam
    st.session_state.berichten = []
    st.session_state.pagina = "chat"


# ----------------------------------------------------------------------------
# Navigatie
# ----------------------------------------------------------------------------
if "pagina" not in st.session_state:
    st.session_state.pagina = "home"
if "gebruiker" not in st.session_state:
    st.session_state.gebruiker = None


def ga_naar(pagina):
    st.session_state.pagina = pagina


def uitloggen():
    st.session_state.gebruiker = None
    st.session_state.berichten = []
    st.session_state.pagina = "home"


huidig = st.session_state.pagina
nav = st.columns([3, 1, 1, 1, 1.7])
with nav[0]:
    st.markdown('<div class="nav-merk"><span class="bliksem">⚡</span> NEXUS AI</div>', unsafe_allow_html=True)
for kol, (sleutel, label) in zip(nav[1:4], [("home", "Home"), ("over", "Over ons"), ("chat", "Chat")]):
    with kol:
        st.button(label, key=f"nav_{sleutel}", on_click=ga_naar, args=(sleutel,),
                  type="primary" if huidig == sleutel else "secondary")
with nav[4]:
    if st.session_state.gebruiker:
        st.button(f"👤 {st.session_state.gebruiker} · Uitloggen", key="nav_uit", on_click=uitloggen)
    else:
        st.button("🔐 Inloggen", key="nav_in", on_click=ga_naar, args=("login",),
                  type="primary" if huidig == "login" else "secondary")


# ----------------------------------------------------------------------------
# Pagina's: Home, Over ons, Inloggen
# ----------------------------------------------------------------------------
def kaarten(items):
    return '<div class="raster">' + "".join(
        f'<div class="kaart" style="--i:{i}"><span class="icoon">{ic}</span><h3>{t}</h3><p>{p}</p></div>'
        for i, (ic, t, p) in enumerate(items)
    ) + "</div>"


def stappen(items):
    return '<div class="stappen">' + "".join(
        f'<div class="stap" style="--i:{i}" data-nr="{i + 1}"><h4>{t}</h4><p>{p}</p></div>'
        for i, (t, p) in enumerate(items)
    ) + "</div>"


def kop(titel, tekst=""):
    return f'<h2 class="sectiekop">{titel}</h2>' + (f'<p class="sectietekst">{tekst}</p>' if tekst else "")


STAPPEN = [
    ("Je stelt een vraag", "Typ in gewoon Nederlands, of kies een snelstart-knop."),
    ("Vijf bronnen tegelijk", "Google Nieuws, DuckDuckGo, twee keer Wikipedia en OpenAlex worden parallel doorzocht, plus je eigen kennisbank."),
    ("De AI schrijft je antwoord", "Het taalmodel gebruikt de gevonden informatie en schrijft helder Nederlands, in de stijl van je gekozen persoonlijkheid."),
    ("Jij controleert en bewaart", "Open het bronnenblok om alles na te lezen. Wil je een onderwerp houden? Sla het op in je kennisbank."),
]
BRONNEN = ["📰 Google Nieuws", "🦆 DuckDuckGo", "📖 Wikipedia NL", "🌍 Wikipedia EN", "🔬 OpenAlex Wetenschap"]


def pagina_home():
    st.markdown(
        '<div class="hero-card"><div class="hero-inhoud">'
        '<h1 class="hero-titel">NEXUS AI</h1>'
        '<div class="wissel"><span>Antwoorden met <b>live nieuws</b></span><span>Hulp bij <b>code en games</b></span>'
        '<span>Oefen een <b>vreemde taal</b></span><span>Duik in <b>wetenschap</b></span></div>'
        '<p class="hero-tekst">Een AI-assistent die niet gokt, maar eerst het internet raadpleegt. '
        'Je krijgt een antwoord in natuurlijk Nederlands, met de bronnen erbij zodat je alles zelf kunt nalezen.</p>'
        "</div></div>",
        unsafe_allow_html=True,
    )
    c1, c2, c3 = st.columns(3)
    c1.button("🚀 Start met chatten", key="cta_chat", on_click=ga_naar, args=("chat",), type="primary")
    if st.session_state.gebruiker:
        c2.button("ℹ️ Over ons", key="cta_over", on_click=ga_naar, args=("over",))
    else:
        c2.button("🔐 Inloggen of account maken", key="cta_login", on_click=ga_naar, args=("login",))
        c3.button("ℹ️ Over ons", key="cta_over", on_click=ga_naar, args=("over",))
    st.markdown(
        '<div class="stats">'
        '<div class="stat"><div class="getal t5"></div><small>live bronnen per vraag</small></div>'
        '<div class="stat"><div class="getal t4"></div><small>AI-modellen om uit te kiezen</small></div>'
        '<div class="stat"><div class="getal t3"></div><small>persoonlijkheden: allesweter, programmeur, taalleraar</small></div>'
        "</div>"
        '<div class="band"><div class="spoor">'
        + "".join(f'<span class="chip">{b}</span>' for b in BRONNEN * 4)
        + "</div></div>"
        + kop("Alles wat je nodig hebt in één app")
        + kaarten([
            ("🌐", "Live internet", "Elke inhoudelijke vraag wordt direct gecheckt bij nieuws, het web, Wikipedia en wetenschappelijke bronnen."),
            ("🇳🇱", "Echt Nederlands", "Natuurlijke zinnen zonder letterlijke vertalingen. Vraag je om een andere taal, dan schakelt NEXUS AI mee."),
            ("🧠", "Eigen kennisbank", "Laat een onderwerp onderzoeken en bewaar het. NEXUS AI gebruikt het automatisch bij je volgende vragen."),
            ("🎭", "Drie persoonlijkheden", "Slimme Allesweter, Meester-Programmeur of Polyglot Taalleraar: kies wie je wilt spreken."),
            ("🔎", "Bronnen bij elk antwoord", "Onder elk antwoord vind je een uitklapblok met de geraadpleegde bronnen en links."),
            ("🛟", "Valt de AI uit? Geen paniek", "Is de AI-server even niet bereikbaar, dan toont NEXUS AI direct de gevonden bronnen."),
        ])
        + kop("Zo werkt het")
        + stappen(STAPPEN),
        unsafe_allow_html=True,
    )
    st.button("✨ Probeer NEXUS AI nu", key="cta_onder", on_click=ga_naar, args=("chat",), type="primary")


def pagina_over():
    st.markdown(
        '<div class="hero-card"><div class="hero-inhoud"><h1 class="hero-titel">Over NEXUS AI</h1>'
        '<p class="hero-tekst">Antwoorden die je kunt controleren, in helder Nederlands.</p></div></div>'
        + kop("Waarom NEXUS AI?",
              "Een taalmodel op zichzelf kan fouten maken of verouderde kennis hebben. NEXUS AI zoekt daarom eerst "
              "live informatie op en laat het model daarmee werken. Zo krijg je geen losse gok, maar een antwoord "
              "dat is gebaseerd op wat er nu te vinden is, met links om het zelf na te lezen.")
        + kop("Wat we doorzoeken")
        + kaarten([
            ("📰", "Google Nieuws", "De actuele Nederlandse nieuwskoppen over je onderwerp, met uitgever en datum."),
            ("🦆", "DuckDuckGo", "De beste webresultaten met een korte samenvatting per pagina."),
            ("📖", "Wikipedia NL", "Betrouwbare achtergrondkennis in het Nederlands, uit de inleiding van het beste artikel."),
            ("🌍", "Wikipedia EN", "Internationale kennis uit de Engelse Wikipedia voor onderwerpen met meer diepgang."),
            ("🔬", "OpenAlex", "Wetenschappelijke artikelen met auteurs en jaartal, voor als je het echt wilt uitzoeken."),
            ("🧠", "Jouw kennisbank", "Onderwerpen die jij zelf hebt laten onderzoeken en bewaard."),
        ])
        + kop("Van vraag naar antwoord")
        + stappen(STAPPEN)
        + kop("Privacy en veiligheid", "Eerlijk over wat er gebeurt met je gegevens:")
        + kaarten([
            ("📤", "Wat wordt verstuurd", "De kernwoorden van je vraag gaan naar de zoekbronnen. Je vraag en korte chatgeschiedenis gaan naar de AI-server van Pollinations. Vul dus geen wachtwoorden of gevoelige gegevens in."),
            ("🔐", "Je account", "Wachtwoorden worden nooit leesbaar bewaard, maar als PBKDF2-SHA256-hash met een uniek zout per gebruiker."),
            ("💬", "Je gesprekken", "Je chatgeschiedenis blijft in je browsersessie. Vernieuw je de pagina of wis je de chat, dan is hij weg."),
            ("📚", "Je kennisbank", "Ingelogde gebruikers krijgen een eigen kennisbank-bestand. Gasten delen één gezamenlijke kennisbank."),
        ])
        + kop("Eerlijk over de grenzen",
              "De AI kan zich vergissen: controleer belangrijke feiten via de bronnen. De gratis AI-server kan soms traag zijn "
              "of tijdelijk niet reageren. Bij hosting op Streamlit Cloud kunnen bestanden zoals accounts en kennisbank na een herstart "
              "verdwijnen. Het inlogsysteem is bedoeld voor persoonlijk gebruik en niet voor het bewaren van gevoelige gegevens."),
        unsafe_allow_html=True,
    )
    st.markdown("### Veelgestelde vragen")
    with st.expander("Kost NEXUS AI geld?"):
        st.write("De app zelf is gratis. De AI-motor draait op Pollinations: zonder sleutel gebruik je hun gratis server, "
                 "die beperkingen kan hebben. Met een eigen sleutel van enter.pollinations.ai loopt het doorgaans stabieler; "
                 "kijk daar voor de actuele voorwaarden.")
    with st.expander("Moet ik inloggen om te chatten?"):
        st.write("Nee, je kunt als gast chatten. Met een account krijg je een eigen kennisbank.")
    with st.expander("Kan NEXUS AI ook andere talen?"):
        st.write("Ja. Standaard antwoordt NEXUS AI in het Nederlands, maar vraag je om een andere taal of kies je de Polyglot Taalleraar, "
                 "dan krijg je uitleg in het Nederlands en voorbeelden in de doeltaal.")
    with st.expander("Waarom staat er soms een foutmelding over de AI-server?"):
        st.write("Dan reageert de gratis AI-server niet. NEXUS AI laat dan de gevonden bronnen zien, zodat je toch iets aan je vraag hebt. "
                 "Probeer het later opnieuw of vul een eigen sleutel in de zijbalk in.")
    c1, c2 = st.columns(2)
    c1.button("🚀 Start met chatten", key="over_chat", on_click=ga_naar, args=("chat",), type="primary")
    if not st.session_state.gebruiker:
        c2.button("🔐 Inloggen", key="over_login", on_click=ga_naar, args=("login",))


def pagina_login():
    if st.session_state.gebruiker:
        st.success(f"Je bent ingelogd als {st.session_state.gebruiker}.")
        st.button("🚀 Naar de chat", key="login_chat", on_click=ga_naar, args=("chat",), type="primary")
        return
    _, midden, _ = st.columns([1, 1.6, 1])
    with midden:
        st.markdown(kop("Welkom bij NEXUS AI", "Log in voor je eigen kennisbank, of ga als gast verder."), unsafe_allow_html=True)
        tab_in, tab_nieuw = st.tabs(["Inloggen", "Account maken"])
        with tab_in:
            with st.form("login_form"):
                naam = st.text_input("Gebruikersnaam")
                ww = st.text_input("Wachtwoord", type="password")
                if st.form_submit_button("Inloggen"):
                    if controleer_login(naam, ww):
                        log_in(naam.strip().lower())
                        st.rerun()
                    else:
                        st.error("Onjuiste gebruikersnaam of wachtwoord.")
        with tab_nieuw:
            with st.form("registreer_form"):
                nieuwe_naam = st.text_input("Kies een gebruikersnaam")
                ww1 = st.text_input("Kies een wachtwoord (minstens 6 tekens)", type="password")
                ww2 = st.text_input("Herhaal je wachtwoord", type="password")
                if st.form_submit_button("Account maken"):
                    if ww1 != ww2:
                        st.error("De wachtwoorden komen niet overeen.")
                    else:
                        gelukt, resultaat = maak_account(nieuwe_naam, ww1)
                        if gelukt:
                            log_in(resultaat)
                            st.rerun()
                        else:
                            st.error(resultaat)
        st.button("Doorgaan als gast", key="gast", on_click=ga_naar, args=("chat",))


if huidig == "home":
    pagina_home()
    st.stop()
elif huidig == "over":
    pagina_over()
    st.stop()
elif huidig == "login":
    pagina_login()
    st.stop()

if "berichten" not in st.session_state:
    st.session_state.berichten = []

# ----------------------------------------------------------------------------
# Zijbalk
# ----------------------------------------------------------------------------
with st.sidebar:
    st.markdown('<div class="zijbalk-titel">⚡ NEXUS AI</div>', unsafe_allow_html=True)
    st.caption("Instellingen en geheugen")
    if st.session_state.gebruiker:
        st.success(f"Ingelogd als {st.session_state.gebruiker}")
    else:
        st.caption("Je chat als gast.")
        st.button("🔐 Inloggen", key="zijbalk_login", on_click=ga_naar, args=("login",))

    persoonlijkheid = st.selectbox("AI-persoonlijkheid", list(PERSOONLIJKHEDEN.keys()))
    model = st.selectbox("Model", MODELLEN)
    api_key = st.text_input(
        "Eigen sleutel (optioneel)",
        type="password",
        placeholder="sk_...",
        help="Gratis aan te maken op enter.pollinations.ai. Zonder sleutel gebruikt NEXUS AI de gratis server.",
    ).strip()

    st.divider()
    st.markdown("#### 🧠 Permanent geheugen")
    onderwerp = st.text_input("Onderwerp om te onderzoeken", placeholder="bijv. Zwarte gaten")
    if st.button("Onderzoek & Sla Op"):
        if onderwerp.strip():
            with st.spinner("Onderzoeken en opslaan..."):
                gelukt = onderzoek_en_bewaar(onderwerp)
            if gelukt:
                st.success(f"'{onderwerp.strip()}' is opgeslagen in de kennisbank.")
            else:
                st.warning("Er kon niets worden gevonden of opgeslagen. Probeer een ander onderwerp.")
        else:
            st.info("Vul eerst een onderwerp in.")

    kennisbank = laad_kennisbank()
    with st.expander(f"📚 Opgeslagen onderwerpen ({len(kennisbank)})"):
        if not kennisbank:
            st.caption("Nog niets opgeslagen.")
        for item in kennisbank:
            st.markdown(f"**{item.get('onderwerp', '?')}**")
            st.caption(f"{item.get('datum', '')} — {_kort(item.get('samenvatting', ''), 160)}")

    st.divider()
    if st.button("🗑️ Chatgeschiedenis wissen"):
        st.session_state.berichten = []
        st.rerun()

# ----------------------------------------------------------------------------
# Hoofdscherm: welkomstkaart + snelstart
# ----------------------------------------------------------------------------
st.markdown(
    """
<div class="hero-card"><div class="hero-inhoud">
  <h1 class="hero-titel">NEXUS AI</h1>
  <p class="hero-tekst">Stel je vraag in gewoon Nederlands. NEXUS AI zoekt live op het internet,
  raadpleegt je eigen kennisbank en antwoordt direct, helemaal gratis.</p>
  <span class="chip">Google Nieuws</span><span class="chip">DuckDuckGo</span>
  <span class="chip">Wikipedia NL</span><span class="chip">Wikipedia EN</span>
  <span class="chip">OpenAlex Wetenschap</span>
</div></div>
""",
    unsafe_allow_html=True,
)

kolommen = st.columns(4)
for kolom, (label, vraag) in zip(kolommen, SNELSTART):
    with kolom:
        if st.button(label, key=f"snel_{label}"):
            st.session_state.snelstart = vraag

# ----------------------------------------------------------------------------
# Chatgeschiedenis tonen
# ----------------------------------------------------------------------------
def toon_bericht(m):
    with st.chat_message(m["rol"], avatar=AVATARS[m["rol"]]):
        st.markdown(m["tekst"])
        if m["rol"] == "assistant" and m.get("bronnen"):
            with st.expander("🔎 Geraadpleegde internetbronnen"):
                st.markdown(bronnen_markdown(m["bronnen"]))


for bericht in st.session_state.berichten:
    toon_bericht(bericht)

# ----------------------------------------------------------------------------
# Nieuwe vraag verwerken
# ----------------------------------------------------------------------------
invoer = st.chat_input("Vraag het NEXUS AI...")
prompt = invoer or st.session_state.pop("snelstart", None)

if prompt:
    gebruiker = {"rol": "user", "tekst": prompt}
    toon_bericht(gebruiker)

    with st.chat_message("assistant", avatar=AVATARS["assistant"]):
        with st.spinner("NEXUS AI zoekt en denkt na..."):
            bronnen = verzamel_bronnen(prompt) if len(prompt.split()) > 2 else []
            bronnen = zoek_kennisbank(prompt) + bronnen
            historie = list(st.session_state.berichten)
            try:
                antwoord = vraag_ai(
                    bouw_berichten(prompt, historie, persoonlijkheid, bronnen), model, api_key
                )
                nieuw = {"rol": "assistant", "tekst": antwoord, "bronnen": bronnen}
            except Exception:
                if bronnen:
                    tekst = (
                        "⚠️ De AI-server reageert op dit moment niet. "
                        "Dit zijn de internetbronnen die ik wel heb gevonden:\n\n"
                        + bronnen_markdown(bronnen)
                    )
                else:
                    tekst = (
                        "⚠️ De AI-server reageert op dit moment niet en er zijn geen bronnen gevonden. "
                        "Probeer het over een paar seconden opnieuw."
                    )
                nieuw = {"rol": "assistant", "tekst": tekst, "bronnen": []}

        st.markdown(nieuw["tekst"])
        if nieuw["bronnen"]:
            with st.expander("🔎 Geraadpleegde internetbronnen"):
                st.markdown(bronnen_markdown(nieuw["bronnen"]))

    st.session_state.berichten.append(gebruiker)
    st.session_state.berichten.append(nieuw)
