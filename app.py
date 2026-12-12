import os, json, urllib.request, urllib.parse, re, html, ssl
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
import streamlit as st

ssl._create_default_https_context = ssl._create_unverified_context
KB_FILE = "./kennisbank.json"

st.set_page_config(page_title="NEXUS AI // GitHub", page_icon="🐙", layout="wide")
st.markdown("""<style>.stApp{background-color:#0d1117;color:#c9d1d9}[data-testid="stSidebar"]{background-color:#161b22;border-right:1px solid #30363d}h1,h2,h3{color:#58a6ff!important}.stButton>button{background-color:#21262d;border:1px solid #30363d;color:#c9d1d9;border-radius:6px}.stButton>button:hover{background-color:#238636;color:#fff}[data-testid="stChatMessage"]{background-color:#161b22;border:1px solid #30363d;border-radius:8px;padding:12px}</style>""", unsafe_allow_html=True)

def laad_kb():
    return json.load(open(KB_FILE, encoding="utf-8")) if os.path.exists(KB_FILE) else {}

def sla_op(ond, txt):
    kb = laad_kb(); kb[ond.lower()] = txt
    json.dump(kb, open(KB_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

def zoek_nieuws(q):
    try:
        u = "https://" + "https://google.com" + urllib.parse.quote(q) + "&hl=nl&gl=NL&ceid=NL:nl"
        root = ET.fromstring(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=5).read())
        return [f"- Google Nieuws: {i.findtext('title','').strip()}" for i in root.findall(".//item")[:3] if i.findtext("title")]
    except Exception: return []

def zoek_web(q):
    try:
        u = "https://" + "https://duckduckgo.com"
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
        u = "https://" + "api.openalex.org/works?search=" + urllib.parse.quote(q) + "&per-page=2"
        data = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=5).read())
        return [f"- Wetenschap ({w.get('publication_year','')}): {w.get('title','')}" for w in data.get("results", []) if w.get("title")]
    except Exception: return []

def verzamel_kennis(v, lang=False):
    kb = laad_kb()
    eigen = [f"- Geheugen ({k}): {val[:450]}" for k, val in kb.items() if k in v.lower()][:2]
    with ThreadPoolExecutor(max_workers=5) as p:
        return eigen + p.submit(zoek_nieuws, v).result() + p.submit(zoek_web, v).result() + p.submit(zoek_wiki, v, "NL", lang).result() + p.submit(zoek_wiki, v, "EN", False).result() + p.submit(zoek_wetenschap, v).result()

def vraag_ai(berichten, key="", mod="openai"):
    urls = ["https://" + "text.pollinations.ai/openai"]
    if key.startswith("sk_"): urls.insert(0, "https://" + "gen.pollinations.ai/v1/chat/completions")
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

with st.sidebar:
    st.title("🐙 NEXUS AI // GitHub")
    mod = st.selectbox("🤖 Cloud Model:", ["openai", "mistral", "deepseek", "qwen-coder"])
    key = st.text_input("🔑 Optionele Sleutel:", type="password", placeholder="sk_...")
    st.divider()
    ond = st.text_input("🍽️ Voed kennisbank:", placeholder="Bijv. Zwarte gaten")
    if st.button("📚 Onderzoek & Sla Op", use_container_width=True) and ond:
        res = verzamel_kennis(ond, True)
        if res: sla_op(ond, "\n".join(res)); st.success(f"'{ond}' opgeslagen!")
    kb = laad_kb()
    with st.expander(f"💾 Geheugen ({len(kb)})"):
        st.write(", ".join(kb.keys()) if kb else "Nog leeg!")
    if st.button("🗑️ Wis Chat", use_container_width=True):
        st.session_state.chat = []; st.rerun()

st.title("🐙 NEXUS AI // Live Web & GitHub Edition")
if "chat" not in st.session_state: st.session_state.chat = []
for b in st.session_state.chat:
    with st.chat_message(b["rol"]): st.markdown(b["tekst"])

if vraag := st.chat_input("Stel een vraag aan het wereldwijde web..."):
    st.session_state.chat.append({"rol": "user", "tekst": vraag})
    with st.chat_message("user"): st.markdown(vraag)
    with st.chat_message("assistant"):
        bronnen = verzamel_kennis(vraag) if len(vraag.split()) > 2 else []
        inhoud = "Gebruik deze internetbronnen voor een helder antwoord in vloeiend Nederlands:\n" + "\n".join(bronnen[:6]) + f"\n\nVraag: {vraag}" if bronnen else vraag
        sys_msg = [{"role": "system", "content": "Je bent een slimme Nederlandse AI-assistent. Geef heldere, feitelijke antwoorden in vloeiend Nederlands."}]
        hist = [{"role": m["rol"], "content": m["tekst"]} for m in st.session_state.chat[-5:-1]]
        with st.spinner("🌐 Internet & AI raadplegen..."):
            antw = vraag_ai(sys_msg + hist + [{"role": "user", "content": inhoud}], key, mod)
        if not antw:
            antw = "Gevonden informatie op het web:\n\n" + "\n".join(bronnen[:5]) if bronnen else "⚠️ Server even druk, probeer opnieuw!"
        st.markdown(antw)
        if bronnen:
            with st.expander("🔎 Bekijk geraadpleegde internetbronnen"):
                for br in bronnen[:6]: st.write(br)
    st.session_state.chat.append({"rol": "assistant", "tekst": antw})

st.session_state.chat.append({"rol": "assistant", "tekst": antw})

import os, json, urllib.request, urllib.parse, re, html, ssl
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
import st.session_state.chat.append({"rol": "assistant", "tekst": antw})
as st

ssl._create_default_https_context = ssl._create_unverified_context
KB_FILE = "./kennisbank.json"

st.set_page_config(page_title="NEXUS AI", page_icon="⚡", layout="wide")
st.markdown("""<style>.stApp{background-color:#0d1117;color:#c9d1d9}[data-testid="stSidebar"]{background-color:#161b22;border-right:1px solid #30363d}h1,h2,h3{color:#58a6ff!important}.stButton>button{background-color:#21262d;border:1px solid #30363d;color:#c9d1d9;border-radius:6px}.stButton>button:hover{background-color:#238636;color:#fff}[data-testid="stChatMessage"]{background-color:#161b22;border:1px solid #30363d;border-radius:8px;padding:12px}</style>""", unsafe_allow_html=True)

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

with st.sidebar:
    st.title("⚡ NEXUS AI")
    mod = st.selectbox("🤖 Cloud Model:", ["openai", "mistral", "deepseek", "qwen-coder"])
    key = st.text_input("🔑 Optionele Sleutel:", type="password", placeholder="sk_...")
    st.divider()
    ond = st.text_input("🍽️ Voed kennisbank:", placeholder="Bijv. Zwarte gaten")
    if st.button("📚 Onderzoek & Sla Op", use_container_width=True) and ond:
        res = verzamel_kennis(ond, True)
        if res: sla_op(ond, "\n".join(res)); st.success(f"'{ond}' opgeslagen!")
    kb = laad_kb()
    with st.expander(f"💾 Geheugen ({len(kb)})"):
        st.write(", ".join(kb.keys()) if kb else "Nog leeg!")
    if st.button("🗑️ Wis Chat", use_container_width=True):
        st.session_state.chat = []; st.rerun()

st.title("⚡ NEXUS AI // Live Web Edition")
if "chat" not in st.session_state: st.session_state.chat = []
for b in st.session_state.chat:
    with st.chat_message(b["rol"]): st.markdown(b["tekst"])

if vraag := st.chat_input("Stel een vraag aan het wereldwijde web..."):
    st.session_state.chat.append({"rol": "user", "tekst": vraag})
    with st.chat_message("user"): st.markdown(vraag)
    with st.chat_message("assistant"):
        bronnen = verzamel_kennis(vraag) if len(vraag.split()) > 2 else []
        inhoud = "Gebruik deze internetbronnen voor een helder antwoord in vloeiend Nederlands:\n" + "\n".join(bronnen[:6]) + f"\n\nVraag: {vraag}" if bronnen else vraag
        sys_msg = [{"role": "system", "content": "Je bent een slimme Nederlandse AI-assistent. Geef heldere, feitelijke antwoorden in vloeiend Nederlands."}]
        hist = [{"role": m["rol"], "content": m["tekst"]} for m in st.session_state.chat[-5:-1]]
        with st.spinner("🌐 Internet & AI raadplegen..."):
            antw = vraag_ai(sys_msg + hist + [{"role": "user", "content": inhoud}], key, mod)
        if not antw:
            antw = "Gevonden informatie op het web:\n\n" + "\n".join(bronnen[:5]) if bronnen else "⚠️ Server even druk, probeer opnieuw!"
        st.markdown(antw)
        if bronnen:
            with st.expander("🔎 Bekijk geraadpleegde internetbronnen"):
                for br in bronnen[:6]: st.write(br)
    st.session_state.chat.append({"rol": "assistant", "tekst": antw})



