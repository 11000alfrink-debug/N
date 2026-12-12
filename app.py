import os, json, urllib.request, urllib.parse, re, html, ssl
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
import streamlit as st

ssl._create_default_https_context = ssl._create_unverified_context
KB_FILE = "./kennisbank.json"

st.set_page_config(page_title="NEXUS AI", page_icon="⚡", layout="wide")

st.markdown("""
<style>
    .stApp { background: radial-gradient(circle at 15% 15%, #1e1b4b 0%, #090d16 50%, #030712 100%) !important; color: #f8fafc !important; }
    header[data-testid="stHeader"] { background: transparent !important; }
    [data-testid="stSidebar"] { background: rgba(15, 23, 42, 0.9) !important; border-right: 1px solid rgba(56, 189, 248, 0.2) !important; }
    h1 { background: linear-gradient(90deg, #38bdf8, #818cf8, #f472b6); -webkit-background-clip: text; -webkit-text-fill-color: transparent; font-weight: 800 !important; }
    h2, h3, label, p, span, div { color: #e2e8f0; }
    .stButton > button { background: linear-gradient(135deg, rgba(56, 189, 248, 0.15), rgba(129, 140, 248, 0.15)) !important; border: 1px solid rgba(56, 189, 248, 0.4) !important; color: #f8fafc !important; border-radius: 12px !important; font-weight: 600 !important; }
    .stButton > button:hover { background: linear-gradient(135deg, #38bdf8, #818cf8) !important; color: #090d16 !important; }
    [data-testid="stChatMessage"] { background: rgba(30, 41, 59, 0.6) !important; border: 1px solid rgba(148, 163, 184, 0.15) !important; border-radius: 16px !important; padding: 16px !important; }
    .hero-card { background: linear-gradient(135deg, rgba(56, 189, 248, 0.12), rgba(244, 114, 182, 0.12)); border: 1px solid rgba(56, 189, 248, 0.3); border-radius: 18px; padding: 22px; margin-bottom: 18px; }
</style>
""", unsafe_allow_html=True)

def laad_kb():
    return json.load(open(KB_FILE, encoding="utf-8")) if os.path.exists(KB_FILE) else {}

def sla_op(ond, txt):
    kb = laad_kb(); kb[ond.lower()] = txt
    json.dump(kb, open(KB_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

def zoek_nieuws(q):
    try:
        u = "https://google.com" + urllib.parse.quote(q) + "&hl=nl&gl=NL&ceid=NL:nl"
        root = ET.fromstring(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=5).read())
        return [f"- Google Nieuws: {i.findtext('title','').strip()}" for i in root.findall(".//item")[:3] if i.findtext("title")]
    except Exception: return []

def zoek_web(q):
    try:
        u = "https://duckduckgo.com"
        data = urllib.parse.urlencode({"q": q, "kl": "nl-nl"}).encode()
        pg = urllib.request.urlopen(urllib.request.Request(u, data=data, headers={"User-Agent": "Mozilla/5.0"}), timeout=5).read().decode("utf-8", "ignore")
        ts = re.findall(r'<a class="result__a"[^>]*>(.*?)</a>', pg, re.S)
        ss = re.findall(r'<a class="result__snippet"[^>]*>(.*?)</a>', pg, re.S)
        return [f"- Web ({html.unescape(re.sub('<[^<]+?>','',t)).strip()}): {html.unescape(re.sub('<[^<]+?>','',s)).strip()}" for t, s in zip(ts[:3], ss[:3]) if len(s) > 35]
    except Exception: return []

def zoek_wiki(q, taal="NL", lang=False):
    try:
        api = f"https://{taal.lower()}.wikipedia.org/w/api.php"
        u = f"{api}?action=query&list=search&srsearch={urllib.parse.quote(q)}&utf8=&format=json"
        res = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=5).read()).get("query", {}).get("search", [])
        if not res: return []
        t = urllib.parse.quote(res[0]["title"])
        au = f"{api}?action=query&prop=extracts{'' if lang else '&exintro'}&explaintext&titles={t}&format=json"
        pages = json.loads(urllib.request.urlopen(urllib.request.Request(au, headers={"User-Agent": "Mozilla/5.0"}), timeout=5).read()).get("query", {}).get("pages", {})
        return [f"- Wiki-{taal}: {p.get('extract','').strip()[:1100 if lang else 400]}" for p in pages.values() if p.get("extract")]
    except Exception: return []

def zoek_wetenschap(q):
    try:
        u = "https://openalex.org" + urllib.parse.quote(q) + "&per-page=2"
        data = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=5).read())
        return [f"- Wetenschap ({w.get('publication_year','')}): {w.get('title','')}" for w in data.get("results", []) if w.get("title")]
    except Exception: return []

def verzamel_kennis(v, lang=False):
    kb = laad_kb()
    eigen = [f"- Geheugen ({k}): {val[:450]}" for k, val in kb.items() if k in v.lower()][:2]
    with ThreadPoolExecutor(max_workers=5) as p:
        return eigen + p.submit(zoek_nieuws, v).result() + p.submit(zoek_web, v).result() + p.submit(zoek_wiki, v, "NL", lang).result() + p.submit(zoek_wiki, v, "EN", False).result() + p.submit(zoek_wetenschap, v).result()

def vraag_ai(berichten, key="", mod="openai"):
    urls = ["https://pollinations.ai"]
    if key.startswith("sk_"): urls.insert(0, "https://pollinations.ai")
    payload = json.dumps({"model": mod, "messages": berichten}).encode()
    headers = {"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"}
    if key.startswith("sk_"): headers["Authorization"] = f"Bearer {key}"
    for u in urls:
        try:
            with urllib.request.urlopen(urllib.request.Request(u, data=payload, headers=headers, method="POST"), timeout=15) as r:
                txt = json.loads(r.read().decode())["choices"][0]["message"]["content"].strip()
                if txt: return txt
        except Exception: continue
    return None

PERSONAS = {
    "⚡ Slimme Allesweter": "Je bent NEXUS, een superslimme Nederlandse AI-assistent. Geef heldere, feitelijke antwoorden in vloeiend Nederlands.",
    "💻 Meester-Programmeur": "Je bent een meester-programmeur. Schrijf schone, werkende code met duidelijke uitleg in vloeiend Nederlands.",
    "🌍 Polyglot Taalleraar": "Je bent een meertalige AI die meer dan 50 talen spreekt. Help met vertalen, grammatica en uitspraak in helder Nederlands."
}

with st.sidebar:
    st.markdown("## ⚡ NEXUS AI")
    st.caption("Web & Multi-Model Intelligence")
    st.divider()
    persona = st.selectbox("🎭 Persoonlijkheid", list(PERSONAS.keys()))
    mod = st.selectbox("🤖 AI-Engine", ["openai", "mistral", "deepseek", "qwen-coder"])
    key = st.text_input("🔑 API-Sleutel (Optioneel)", type="password", placeholder="sk_...")
    st.divider()
    ond = st.text_input("🍽️ Kennisbank Bijvoeden", placeholder="Bijv. Zwarte gaten")
    if st.button("📚 Onderzoek & Sla Op", use_container_width=True) and ond:
        res = verzamel_kennis(ond, True)
        if res: sla_op(ond, "\n".join(res)); st.success(f"'{ond}' opgeslagen!")
    kb = laad_kb()
    with st.expander(f"💾 Geheugen ({len(kb)} items)"):
        st.write(", ".join(k.capitalize() for k in kb.keys()) if kb else "Nog leeg!")
    if st.button("🗑️ Nieuw Gesprek", use_container_width=True):
        st.session_state.chat = []; st.rerun()

st.markdown("""
<div class="hero-card">
    <h1 style="margin:0; font-size: 2.3rem;">⚡ NEXUS AI</h1>
    <p style="margin:8px 0 0 0; opacity: 0.9;">Live verbonden met <b>Google Nieuws</b>, <b>DuckDuckGo</b>, <b>Wikipedia</b> en <b>Wetenschap</b>.</p>
</div>
""", unsafe_allow_html=True)

c1, c2, c3, c4 = st.columns(4)
snel = None
if c1.button("📰 Laatste Nieuws", use_container_width=True): snel = "Wat is het belangrijkste nieuws van vandaag in Nederland?"
if c2.button("🎮 Python Game", use_container_width=True): snel = "Schrijf een leuk raad-het-getal spel in Python met uitleg."
if c3.button("🌌 Ruimtevaart Feit", use_container_width=True): snel = "Vertel een bizar feit over zwarte gaten en het heelal."
if c4.button("🇪🇸 Spaans Leren", use_container_width=True): snel = "Geef mij 5 handige Spaanse zinnen met uitspraak."

if "chat" not in st.session_state: st.session_state.chat = []
for b in st.session_state.chat:
    with st.chat_message(b["rol"], avatar="🧑‍💻" if b["rol"] == "user" else "⚡"):
        st.markdown(b["tekst"])

invoer = st.chat_input("Vraag alles aan NEXUS AI...")
vraag = snel or invoer

if vraag:
    st.session_state.chat.append({"rol": "user", "tekst": vraag})
    with st.chat_message("user", avatar="🧑‍💻"): st.markdown(vraag)
    with st.chat_message("assistant", avatar="⚡"):
        bronnen = verzamel_kennis(vraag) if len(vraag.split()) > 2 else []
        inhoud = "Gebruik deze internetbronnen voor een helder antwoord in vloeiend Nederlands:\n" + "\n".join(bronnen[:6]) + f"\n\nVraag: {vraag}" if bronnen else vraag
        sys_msg = [{"role": "system", "content": PERSONAS[persona]}]
        hist = [{"role": m["rol"], "content": m["tekst"]} for m in st.session_state.chat[-5:-1]]
        with st.spinner("⚡ NEXUS denkt na & doorzoekt het web..."):
            antw = vraag_ai(sys_msg + hist + [{"role": "user", "content": inhoud}], key, mod)
        if not antw:
            antw = "Gevonden informatie op het web:\n\n" + "\n".join(bronnen[:5]) if bronnen else "⚠️ De cloud-server is even druk. Probeer het over een paar seconden opnieuw!"
        st.markdown(antw)
        if bronnen:
            with st.expander("🔎 Geraadpleegde internetbronnen"):
                for br in bronnen[:6]: st.write(br)
    st.session_state.chat.append({"rol": "assistant", "tekst": antw})
