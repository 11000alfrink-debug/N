import ssl

# Voorkomt SSL-fouten op macOS en Linux bij HTTPS-verzoeken
ssl._create_default_https_context = ssl._create_unverified_context

import datetime
import html
import json
import os
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlparse

import requests
import streamlit as st

# ----------------------------------------------------------------------------
# Pagina-instellingen
# ----------------------------------------------------------------------------
st.set_page_config(page_title="NEXUS AI", page_icon="⚡", layout="wide")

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
def laad_kennisbank():
    try:
        with open(KENNISBANK_PAD, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def bewaar_kennisbank(lijst):
    try:
        with open(KENNISBANK_PAD, "w", encoding="utf-8") as f:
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
if "berichten" not in st.session_state:
    st.session_state.berichten = []

# ----------------------------------------------------------------------------
# Zijbalk
# ----------------------------------------------------------------------------
with st.sidebar:
    st.markdown('<div class="zijbalk-titel">⚡ NEXUS AI</div>', unsafe_allow_html=True)
    st.caption("Instellingen en geheugen")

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
