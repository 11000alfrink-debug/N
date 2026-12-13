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
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import parse_qs, urlparse

import requests
import streamlit as st

# ----------------------------------------------------------------------------
# Pagina-instellingen (zonder emoji's)
# ----------------------------------------------------------------------------
LOGO_PAD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.png")
try:
    from PIL import Image
    _icoon = Image.open(LOGO_PAD)
except Exception:
    _icoon = None

st.set_page_config(page_title="NEXUS AI", page_icon=_icoon, layout="wide", initial_sidebar_state="expanded")

# Clean CSS: strakke zijbalk + leesbare donkere dropdowns, behoud van eigen kleuren
st.markdown("""
<style>
    /* Verberg standaard Streamlit decoratie voor een strakke app-look */
    #MainMenu, footer {visibility: hidden;}
    
    /* Zijbalk strak en rustig maken */
    [data-testid="stSidebar"] {
        background-color: #0b1120 !important;
        border-right: 1px solid rgba(56, 189, 248, 0.15) !important;
    }
    [data-testid="stSidebar"] .block-container {
        padding-top: 2rem !important;
        padding-left: 1.2rem !important;
        padding-right: 1.2rem !important;
    }
    
    /* Fix voor onleesbare witte selectboxen in de zijbalk */
    [data-testid="stSidebar"] div[data-baseweb="select"] > div {
        background-color: #162033 !important;
        border: 1px solid rgba(56, 189, 248, 0.25) !important;
        color: #f8fafc !important;
        border-radius: 8px !important;
    }
    [data-testid="stSidebar"] div[data-baseweb="select"] span {
        color: #f8fafc !important;
    }
    [data-testid="stSidebar"] input {
        background-color: #162033 !important;
        color: #f8fafc !important;
        border: 1px solid rgba(56, 189, 248, 0.25) !important;
        border-radius: 8px !important;
    }
    
    /* Strakke subtiele knoppen in de zijbalk */
    [data-testid="stSidebar"] .stButton > button {
        background-color: rgba(56, 189, 248, 0.1) !important;
        border: 1px solid rgba(56, 189, 248, 0.3) !important;
        color: #e2e8f0 !important;
        border-radius: 8px !important;
        font-weight: 500 !important;
        transition: all 0.2s ease !important;
    }
    [data-testid="stSidebar"] .stButton > button:hover {
        background-color: rgba(56, 189, 248, 0.25) !important;
        border-color: #38bdf8 !important;
        color: #ffffff !important;
    }
</style>
""", unsafe_allow_html=True)

KENNISBANK_PAD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kennisbank.json")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 NEXUS-AI"
}
# Gebruik None zodat Streamlit strakke minimalistische iconen gebruikt i.p.v. emoji's
AVATARS = {"user": None, "assistant": None}

POLLINATIONS_GRATIS = "https://text.pollinations.ai/openai"
POLLINATIONS_MET_SLEUTEL = "https://gen.pollinations.ai/v1/chat/completions"
MODELLEN_STANDAARD = ["openai", "mistral", "deepseek", "qwen-coder"]


@st.cache_data(ttl=3600, show_spinner=False)
def laad_modellen(met_sleutel=False):
    """Haalt de actuele lijst met AI-modellen op bij Pollinations."""
    try:
        r = requests.get("https://text.pollinations.ai/models", headers=HEADERS, timeout=5)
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

# Vlaggen vervangen door strakke taalcodes
TALEN = {
    "nl": ("NL", "Nederlands"),
    "en": ("EN", "English"),
    "fr": ("FR", "Français"),
    "de": ("DE", "Deutsch"),
    "es": ("ES", "Español"),
}
TAALNAMEN = {"nl": "Dutch", "en": "English", "fr": "French", "de": "German", "es": "Spanish"}

BASIS_PROMPT = (
    "You are NEXUS AI, a smart and professional assistant. By default, answer in fluent, natural, error-free {taal} "
    "(never literal translations). If the user clearly writes in another language, reply in that language. "
    "During a language lesson, explain in {taal} and show the phrases in the target language. "
    "Give thorough, well-structured, detailed answers: start with the direct answer, then explain with headings or "
    "bullet points, examples and useful context, unless the user asks for a short answer. "
    "Accuracy comes first: base factual claims on the supplied sources and on what you know for certain. Never guess "
    "or invent names, numbers, dates, versions or quotes. If the sources do not cover something and you are not sure, "
    "say so plainly and say what should be checked. Name the source for important facts. "
    "For questions about AI models and companies, use the supplied AI encyclopedia and the live sources, and mention "
    "that versions change quickly. Questions about yourself get a short, direct answer. "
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

# Alle emoji's verwijderd uit de interface-teksten
T = {
    "nav_home": ("Home", "Home", "Accueil", "Start", "Inicio"),
    "nav_over": ("Over ons", "About us", "À propos", "Über uns", "Sobre nosotros"),
    "nav_chat": ("Chat", "Chat", "Chat", "Chat", "Chat"),
    "nav_login": ("Inloggen", "Log in", "Connexion", "Anmelden", "Iniciar sesión"),
    "nav_uit": ("Uitloggen", "Log out", "Déconnexion", "Abmelden", "Cerrar sesión"),
    "w1": ("Antwoorden met <b>live nieuws</b>", "Answers with <b>live news</b>", "Des réponses avec <b>l'actualité en direct</b>", "Antworten mit <b>Live-Nachrichten</b>", "Respuestas con <b>noticias en directo</b>"),
    "w2": ("Hulp bij <b>code en games</b>", "Help with <b>code and games</b>", "De l'aide pour le <b>code et les jeux</b>", "Hilfe bei <b>Code und Spielen</b>", "Ayuda con <b>código y juegos</b>"),
    "w3": ("Oefen een <b>vreemde taal</b>", "Practise a <b>foreign language</b>", "Pratiquez une <b>langue étrangère</b>", "Übe eine <b>Fremdsprache</b>", "Practica un <b>idioma extranjero</b>"),
    "w4": ("Duik in <b>wetenschap</b>", "Dive into <b>science</b>", "Plongez dans la <b>science</b>", "Tauche in die <b>Wissenschaft</b> ein", "Sumérgete en la <b>ciencia</b>"),
    "hero_tekst": ("Een AI-assistent die niet gokt, maar eerst het internet raadpleegt. Je krijgt een antwoord met de bronnen erbij, zodat je alles zelf kunt nalezen.",
                   "An AI assistant that doesn't guess but checks the internet first. You get an answer with its sources, so you can verify everything yourself.",
                   "Un assistant IA qui ne devine pas, mais consulte d'abord internet. Vous obtenez une réponse avec ses sources pour tout vérifier vous-même.",
                   "Ein KI-Assistent, der nicht rät, sondern zuerst das Internet befragt. Du bekommst eine Antwort samt Quellen und kannst alles selbst nachprüfen.",
                   "Un asistente de IA que no adivina, sino que primero consulta internet. Recibes una respuesta con sus fuentes para que lo compruebes tú mismo."),
    "cta_chat": ("Start met chatten", "Start chatting", "Commencer à discuter", "Jetzt chatten", "Empezar a chatear"),
    "cta_login": ("Inloggen of account maken", "Log in or sign up", "Connexion ou inscription", "Anmelden oder registrieren", "Iniciar sesión o registrarse"),
    "cta_over": ("Over ons", "About us", "À propos", "Über uns", "Sobre nosotros"),
    "cta_onder": ("Probeer NEXUS AI nu", "Try NEXUS AI now", "Essayez NEXUS AI", "Teste NEXUS AI jetzt", "Prueba NEXUS AI ahora"),
    "st1": ("live bronnen per vraag", "live sources per question", "sources en direct par question", "Live-Quellen pro Frage", "fuentes en vivo por pregunta"),
    "st2": ("AI-modellen om uit te kiezen", "AI models to choose from", "modèles d'IA au choix", "KI-Modelle zur Auswahl", "modelos de IA para elegir"),
    "st3": ("persoonlijkheden: allesweter, programmeur, taalleraar", "personalities: all-rounder, programmer, language tutor", "personnalités : touche-à-tout, programmeur, professeur de langues", "Persönlichkeiten: Allrounder, Programmierer, Sprachlehrer", "personalidades: sabelotodo, programador, profesor de idiomas"),
    "h_alles": ("Alles wat je nodig hebt in één app", "Everything you need in one app", "Tout ce qu'il vous faut dans une seule app", "Alles, was du brauchst, in einer App", "Todo lo que necesitas en una sola app"),
    "h_zo": ("Zo werkt het", "How it", "Comment ça marche", "So funktioniert es", "Cómo funciona"),
}
