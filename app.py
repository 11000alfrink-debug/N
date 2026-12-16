import ssl

# Voorkomt SSL-fouten op macOS en Linux bij HTTPS-verzoeken
ssl._create_default_https_context = ssl._create_unverified_context

import collections
import csv
import datetime
import hashlib
import hmac
import html
import json
import os
import random
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import parse_qs, urlparse

import requests
import streamlit as st

# ----------------------------------------------------------------------------
# Pagina-instellingen
# ----------------------------------------------------------------------------
LOGO_PAD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.png")
try:
    from PIL import Image

    _icoon = Image.open(LOGO_PAD)
except Exception:
    _icoon = None

st.set_page_config(page_title="NEXUS AI", page_icon=_icoon, layout="wide", initial_sidebar_state="expanded")

KENNISBANK_PAD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kennisbank.json")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 NEXUS-AI"
}
# Vul hier je eigen gegevens in. Ze verschijnen op de privacypagina (verplicht voor een openbare dienst).
EXPLOITANT_NAAM = "Zestra Studios"   # naam van jou of je bedrijf
EXPLOITANT_ADRES = ""     # postadres
KVK_NUMMER = ""           # alleen invullen als je een bedrijf hebt
CONTACT_EMAIL = ""        # e-mailadres voor vragen en privacyverzoeken

DAGLIMIET = 10            # gratis vragen per dag
PRO_PRIJS = "€ 7,99"      # prijs NEXUS Pro per maand
PRO_GEBRUIKERS = []       # gebruikersnamen die Pro hebben, bijv. ["jan", "piet"]
BEHEERDERS = []           # gebruikersnamen met toegang tot de beheerpagina
AUDIT_BEWAARDAGEN = 90    # na zoveel dagen worden logboekregels gewist


@st.cache_resource
def maak_avatars():
    """Maakt rustige, ronde avatars in het kleurthema (zonder extra bestanden)."""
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

POLLINATIONS_GRATIS = "https://text.pollinations.ai/openai"
POLLINATIONS_MET_SLEUTEL = "https://gen.pollinations.ai/v1/chat/completions"
def _geheim(naam, standaard=""):
    try:
        waarde = st.secrets.get(naam, "")
    except Exception:
        waarde = ""
    return str(waarde or os.environ.get(naam, standaard) or "")


# Eigen model: vul deze drie waarden in bij Streamlit Secrets om NEXUS AI op je eigen AI-server te laten draaien.
EIGEN_MODEL_URL = _geheim("EIGEN_MODEL_URL")        # bijv. https://jouw-server/v1/chat/completions
EIGEN_MODEL_NAAM = _geheim("EIGEN_MODEL_NAAM", "nexus-1")
EIGEN_MODEL_SLEUTEL = _geheim("EIGEN_MODEL_SLEUTEL")
EIGEN_ACTIEF = bool(EIGEN_MODEL_URL)

MODELLEN_STANDAARD = ["openai", "mistral", "deepseek", "qwen-coder"]


@st.cache_data(ttl=3600, show_spinner=False)
def laad_modellen(met_sleutel=False):
    """Haalt de actuele lijst met AI-modellen op bij Pollinations (zonder sleutel: alleen vrij toegankelijke)."""
    if EIGEN_ACTIEF:
        return [EIGEN_MODEL_NAAM]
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

TALEN = {"nl": "Nederlands", "en": "English", "fr": "Français", "de": "Deutsch", "es": "Español"}
TAALNAMEN = {"nl": "Dutch", "en": "English", "fr": "French", "de": "German", "es": "Spanish"}

BASIS_PROMPT = (
    "You are NEXUS AI, a smart and friendly assistant created by Zestra Studios. If asked who made you, say that Zestra Studios created NEXUS AI and that it answers with a third-party language model; never present yourself as ChatGPT or as a product of OpenAI or any other AI lab, and never deny that a third-party model is used. By default, answer in fluent, natural, error-free {taal} "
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

# Vertalingen in de volgorde: nl, en, fr, de, es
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
    "hero_tekst": ("Een AI-assistent die eerst het internet raadpleegt en daarna antwoordt. Je krijgt het antwoord met de bronnen erbij, zodat je alles zelf kunt nalezen.",
                   "An AI assistant that checks the internet first and then answers. You get the answer with its sources, so you can verify everything yourself.",
                   "Un assistant IA qui consulte d'abord internet, puis répond. Vous obtenez la réponse avec ses sources pour tout vérifier vous-même.",
                   "Ein KI-Assistent, der zuerst das Internet befragt und dann antwortet. Du bekommst die Antwort samt Quellen und kannst alles selbst nachprüfen.",
                   "Un asistente de IA que primero consulta internet y después responde. Recibes la respuesta con sus fuentes para que lo compruebes tú mismo."),
    "cta_chat": ("Start met chatten", "Start chatting", "Commencer à discuter", "Jetzt chatten", "Empezar a chatear"),
    "cta_login": ("Inloggen of account maken", "Log in or sign up", "Connexion ou inscription", "Anmelden oder registrieren", "Iniciar sesión o registrarse"),
    "cta_over": ("Over ons", "About us", "À propos", "Über uns", "Sobre nosotros"),
    "cta_onder": ("Probeer NEXUS AI nu", "Try NEXUS AI now", "Essayez NEXUS AI", "Teste NEXUS AI jetzt", "Prueba NEXUS AI ahora"),
    "st1": ("live bronnen per vraag", "live sources per question", "sources en direct par question", "Live-Quellen pro Frage", "fuentes en vivo por pregunta"),
    "st2": ("AI-modellen om uit te kiezen", "AI models to choose from", "modèles d'IA au choix", "KI-Modelle zur Auswahl", "modelos de IA para elegir"),
    "st3": ("persoonlijkheden: allesweter, programmeur, taalleraar", "personalities: all-rounder, programmer, language tutor", "personnalités : touche-à-tout, programmeur, professeur de langues", "Persönlichkeiten: Allrounder, Programmierer, Sprachlehrer", "personalidades: sabelotodo, programador, profesor de idiomas"),
    "h_alles": ("Alles wat je nodig hebt in één app", "Everything you need in one app", "Tout ce qu'il vous faut dans une seule app", "Alles, was du brauchst, in einer App", "Todo lo que necesitas en una sola app"),
    "h_zo": ("Zo werkt het", "How it works", "Comment ça marche", "So funktioniert's", "Cómo funciona"),
    "f1t": ("Live internet", "Live internet", "Internet en direct", "Live-Internet", "Internet en vivo"),
    "f1d": ("Elke inhoudelijke vraag wordt direct gecheckt bij nieuws, het web, Wikipedia en wetenschappelijke bronnen.",
            "Every real question is instantly checked against news, the web, Wikipedia and scientific sources.",
            "Chaque vraie question est vérifiée aussitôt auprès de l'actualité, du web, de Wikipédia et de sources scientifiques.",
            "Jede inhaltliche Frage wird sofort mit Nachrichten, Web, Wikipedia und wissenschaftlichen Quellen abgeglichen.",
            "Cada pregunta de fondo se contrasta al instante con noticias, la web, Wikipedia y fuentes científicas."),
    "f2t": ("Jouw taal", "Your language", "Votre langue", "Deine Sprache", "Tu idioma"),
    "f2d": ("NEXUS AI antwoordt natuurlijk in Nederlands, Engels, Frans, Duits of Spaans, zonder letterlijke vertalingen.",
            "NEXUS AI answers naturally in Dutch, English, French, German or Spanish, without literal translations.",
            "NEXUS AI répond naturellement en néerlandais, anglais, français, allemand ou espagnol, sans traductions littérales.",
            "NEXUS AI antwortet natürlich auf Niederländisch, Englisch, Französisch, Deutsch oder Spanisch, ohne wörtliche Übersetzungen.",
            "NEXUS AI responde con naturalidad en neerlandés, inglés, francés, alemán o español, sin traducciones literales."),
    "kb_naam": ("Kennisbank", "Knowledge base", "Base de connaissances", "Wissensdatenbank", "Base de conocimiento"),
    "f3d": ("Laat een onderwerp onderzoeken en bewaar het. NEXUS AI gebruikt het automatisch bij je volgende vragen.",
            "Have a topic researched and save it. NEXUS AI uses it automatically for your next questions.",
            "Faites rechercher un sujet et enregistrez-le. NEXUS AI l'utilise automatiquement pour vos prochaines questions.",
            "Lass ein Thema recherchieren und speichere es. NEXUS AI nutzt es automatisch bei deinen nächsten Fragen.",
            "Pide que investiguen un tema y guárdalo. NEXUS AI lo usa automáticamente en tus próximas preguntas."),
    "f4t": ("Drie persoonlijkheden", "Three personalities", "Trois personnalités", "Drei Persönlichkeiten", "Tres personalidades"),
    "pers_allesweter": ("Slimme Allesweter", "Smart All-Rounder", "Touche-à-tout futé", "Schlauer Allrounder", "Sabelotodo"),
    "pers_programmeur": ("Meester-Programmeur", "Master Programmer", "Maître programmeur", "Meister-Programmierer", "Maestro programador"),
    "pers_taalleraar": ("Polyglot Taalleraar", "Polyglot Language Tutor", "Professeur polyglotte", "Polyglotter Sprachlehrer", "Profesor políglota"),
    "f4d": ("Allesweter, programmeur of taalleraar: kies met wie je praat.",
            "All-rounder, programmer or language tutor: choose who you talk to.",
            "Touche-à-tout, programmeur ou professeur de langues : choisissez votre interlocuteur.",
            "Allrounder, Programmierer oder Sprachlehrer: Du wählst, mit wem du sprichst.",
            "Sabelotodo, programador o profesor de idiomas: elige con quién hablas."),
    "f5t": ("Bronnen bij elk antwoord", "Sources with every answer", "Des sources pour chaque réponse", "Quellen zu jeder Antwort", "Fuentes en cada respuesta"),
    "f5d": ("Onder elk antwoord staat een uitklapblok met de geraadpleegde bronnen en links.",
            "Below every answer is an expandable block with the consulted sources and links.",
            "Sous chaque réponse, un bloc déroulant affiche les sources consultées et leurs liens.",
            "Unter jeder Antwort findest du einen aufklappbaren Block mit den genutzten Quellen und Links.",
            "Bajo cada respuesta hay un bloque desplegable con las fuentes consultadas y sus enlaces."),
    "f6t": ("Valt de AI uit? Geen paniek", "AI down? Don't panic", "L'IA est en panne ? Pas de panique", "KI ausgefallen? Keine Panik", "¿Falla la IA? Sin pánico"),
    "f6d": ("Is de AI-server even niet bereikbaar, dan toont NEXUS AI direct de gevonden bronnen.",
            "If the AI server is briefly unreachable, NEXUS AI shows the sources it found right away.",
            "Si le serveur d'IA est momentanément injoignable, NEXUS AI affiche directement les sources trouvées.",
            "Ist der KI-Server kurz nicht erreichbar, zeigt NEXUS AI sofort die gefundenen Quellen an.",
            "Si el servidor de IA no responde un momento, NEXUS AI muestra directamente las fuentes encontradas."),
    "s1t": ("Je stelt een vraag", "You ask a question", "Vous posez une question", "Du stellst eine Frage", "Haces una pregunta"),
    "s1d": ("Typ in je eigen taal, of kies een snelstart-knop.", "Type in your own language, or pick a quick-start button.",
            "Écrivez dans votre langue ou choisissez un bouton de démarrage rapide.", "Tippe in deiner Sprache oder wähle einen Schnellstart-Button.",
            "Escribe en tu idioma o elige un botón de inicio rápido."),
    "s2t": ("Vijf bronnen tegelijk", "Five sources at once", "Cinq sources à la fois", "Fünf Quellen gleichzeitig", "Cinco fuentes a la vez"),
    "s2d": ("Google Nieuws, DuckDuckGo, twee keer Wikipedia en OpenAlex worden parallel doorzocht, plus je eigen kennisbank.",
            "Google News, DuckDuckGo, Wikipedia twice and OpenAlex are searched in parallel, plus your own knowledge base.",
            "Google Actualités, DuckDuckGo, Wikipédia (deux fois) et OpenAlex sont interrogés en parallèle, ainsi que votre base de connaissances.",
            "Google News, DuckDuckGo, Wikipedia (zweimal) und OpenAlex werden parallel durchsucht, dazu deine Wissensdatenbank.",
            "Google Noticias, DuckDuckGo, Wikipedia (dos veces) y OpenAlex se consultan en paralelo, además de tu base de conocimiento."),
    "s3t": ("De AI schrijft je antwoord", "The AI writes your answer", "L'IA rédige votre réponse", "Die KI schreibt deine Antwort", "La IA escribe tu respuesta"),
    "s3d": ("Het taalmodel gebruikt de gevonden informatie en antwoordt in jouw taal, in de stijl van je gekozen persoonlijkheid.",
            "The language model uses what was found and answers in your language, in the style of your chosen personality.",
            "Le modèle de langage s'appuie sur les informations trouvées et répond dans votre langue, dans le style de la personnalité choisie.",
            "Das Sprachmodell nutzt die gefundenen Informationen und antwortet in deiner Sprache im Stil der gewählten Persönlichkeit.",
            "El modelo de lenguaje usa lo encontrado y responde en tu idioma, con el estilo de la personalidad elegida."),
    "s4t": ("Jij controleert en bewaart", "You check and save", "Vous vérifiez et enregistrez", "Du prüfst und speicherst", "Compruebas y guardas"),
    "s4d": ("Open het bronnenblok om alles na te lezen. Wil je een onderwerp houden? Sla het op in je kennisbank.",
            "Open the sources block to read everything. Want to keep a topic? Save it in your knowledge base.",
            "Ouvrez le bloc de sources pour tout relire. Un sujet à garder ? Enregistrez-le dans votre base de connaissances.",
            "Öffne den Quellenblock, um alles nachzulesen. Ein Thema behalten? Speichere es in deiner Wissensdatenbank.",
            "Abre el bloque de fuentes para leerlo todo. ¿Quieres conservar un tema? Guárdalo en tu base de conocimiento."),
    "o_titel": ("Over NEXUS AI", "About NEXUS AI", "À propos de NEXUS AI", "Über NEXUS AI", "Sobre NEXUS AI"),
    "o_sub": ("Antwoorden die je kunt controleren", "Answers you can verify", "Des réponses que vous pouvez vérifier", "Antworten, die du prüfen kannst", "Respuestas que puedes comprobar"),
    "o_h1": ("Waarom NEXUS AI?", "Why NEXUS AI?", "Pourquoi NEXUS AI ?", "Warum NEXUS AI?", "¿Por qué NEXUS AI?"),
    "o_t1": ("Een taalmodel op zichzelf kan fouten maken of verouderde kennis hebben. NEXUS AI zoekt daarom eerst live informatie op en laat het model daarmee werken, met links om alles zelf na te lezen.",
             "A language model on its own can make mistakes or rely on outdated knowledge. NEXUS AI therefore looks up live information first and lets the model work with it, with links so you can read everything yourself.",
             "Un modèle de langage seul peut se tromper ou s'appuyer sur des connaissances dépassées. NEXUS AI cherche donc d'abord des informations en direct et les confie au modèle, avec des liens pour tout relire vous-même.",
             "Ein Sprachmodell allein kann Fehler machen oder veraltetes Wissen nutzen. NEXUS AI sucht deshalb zuerst Live-Informationen und lässt das Modell damit arbeiten, mit Links zum Nachlesen.",
             "Un modelo de lenguaje por sí solo puede equivocarse o usar conocimientos desfasados. Por eso NEXUS AI busca primero información en directo y deja que el modelo trabaje con ella, con enlaces para leerlo todo tú mismo."),
    "o_h2": ("Wat we doorzoeken", "What we search", "Ce que nous consultons", "Was wir durchsuchen", "Qué consultamos"),
    "b1d": ("Actuele Nederlandse nieuwskoppen, met uitgever en datum.", "Current Dutch news headlines, with publisher and date.", "Les titres de l'actualité néerlandaise, avec éditeur et date.", "Aktuelle niederländische Schlagzeilen mit Verlag und Datum.", "Titulares de actualidad neerlandeses, con editor y fecha."),
    "b2d": ("De beste webresultaten met een korte samenvatting.", "The best web results with a short summary.", "Les meilleurs résultats web avec un court résumé.", "Die besten Webergebnisse mit kurzer Zusammenfassung.", "Los mejores resultados web con un breve resumen."),
    "b3d": ("Achtergrondkennis in het Nederlands uit de inleiding van het beste artikel.", "Background knowledge in Dutch from the intro of the best article.", "Des connaissances de fond en néerlandais, tirées de l'introduction du meilleur article.", "Hintergrundwissen auf Niederländisch aus der Einleitung des besten Artikels.", "Conocimiento de fondo en neerlandés, tomado de la introducción del mejor artículo."),
    "b4d": ("Internationale kennis uit de Engelse Wikipedia.", "International knowledge from the English Wikipedia.", "Des connaissances internationales issues de Wikipédia en anglais.", "Internationales Wissen aus der englischen Wikipedia.", "Conocimiento internacional de la Wikipedia en inglés."),
    "b5d": ("Wetenschappelijke artikelen met auteurs en jaartal.", "Scientific articles with authors and year.", "Des articles scientifiques avec auteurs et année.", "Wissenschaftliche Artikel mit Autoren und Jahr.", "Artículos científicos con autores y año."),
    "b6d": ("Onderwerpen die jij zelf liet onderzoeken en bewaarde.", "Topics you had researched and saved yourself.", "Les sujets que vous avez fait rechercher et enregistrés.", "Themen, die du selbst recherchieren und speichern ließest.", "Temas que tú mismo investigaste y guardaste."),
    "b7d": ("Bij vragen over AI: populaire openbare modellen met downloads en links.", "For AI questions: popular public models with downloads and links.", "Pour les questions sur l'IA : modèles publics populaires avec téléchargements et liens.", "Bei KI-Fragen: beliebte öffentliche Modelle mit Downloads und Links.", "En preguntas sobre IA: modelos públicos populares con descargas y enlaces."),
    "b8d": ("Ingebouwde kennis over bekende AI-modellen en -bedrijven, aangevuld met live bronnen.", "Built-in knowledge about well-known AI models and companies, supplemented by live sources.", "Connaissances intégrées sur les modèles et entreprises d'IA connus, complétées par des sources en direct.", "Eingebautes Wissen über bekannte KI-Modelle und -Unternehmen, ergänzt durch Live-Quellen.", "Conocimiento integrado sobre modelos y empresas de IA conocidos, complementado con fuentes en directo."),
    "o_h3": ("Van vraag naar antwoord", "From question to answer", "De la question à la réponse", "Von der Frage zur Antwort", "De la pregunta a la respuesta"),
    "o_h4": ("Privacy en veiligheid", "Privacy and security", "Confidentialité et sécurité", "Datenschutz und Sicherheit", "Privacidad y seguridad"),
    "o_t4": ("Eerlijk over wat er met je gegevens gebeurt:", "Honest about what happens to your data:", "En toute transparence sur l'usage de vos données :", "Ehrlich darüber, was mit deinen Daten passiert:", "Con total transparencia sobre lo que pasa con tus datos:"),
    "p1t": ("Wat wordt verstuurd", "What is sent", "Ce qui est envoyé", "Was gesendet wird", "Qué se envía"),
    "p1d": ("De kernwoorden van je vraag gaan naar de zoekbronnen; je vraag en korte chatgeschiedenis naar de AI-server van Pollinations. Vul geen wachtwoorden of gevoelige gegevens in. Afbeeldingen die je toevoegt worden ook meegestuurd.",
            "The keywords of your question go to the search sources; your question and a short chat history go to the Pollinations AI server. Don't enter passwords or sensitive data. Images you add are sent along too.",
            "Les mots-clés de votre question vont aux sources de recherche ; votre question et un court historique vont au serveur d'IA de Pollinations. Ne saisissez ni mots de passe ni données sensibles. Les images que vous ajoutez sont également transmises.",
            "Die Stichwörter deiner Frage gehen an die Suchquellen; deine Frage und ein kurzer Chatverlauf an den KI-Server von Pollinations. Gib keine Passwörter oder sensiblen Daten ein. Bilder, die du hinzufügst, werden ebenfalls mitgesendet.",
            "Las palabras clave de tu pregunta van a las fuentes de búsqueda; tu pregunta y un breve historial, al servidor de IA de Pollinations. No introduzcas contraseñas ni datos sensibles. Las imágenes que añades también se envían."),
    "p2t": ("Je account", "Your account", "Votre compte", "Dein Konto", "Tu cuenta"),
    "p2d": ("Wachtwoorden worden nooit leesbaar bewaard, maar als PBKDF2-SHA256-hash met een uniek zout.",
            "Passwords are never stored readably, only as a PBKDF2-SHA256 hash with a unique salt.",
            "Les mots de passe ne sont jamais stockés en clair, mais sous forme de hash PBKDF2-SHA256 avec un sel unique.",
            "Passwörter werden nie lesbar gespeichert, sondern als PBKDF2-SHA256-Hash mit eindeutigem Salt.",
            "Las contraseñas nunca se guardan en claro, solo como hash PBKDF2-SHA256 con una sal única."),
    "p3t": ("Je gesprekken", "Your conversations", "Vos conversations", "Deine Gespräche", "Tus conversaciones"),
    "p3d": ("Je chat blijft in je browsersessie. Vernieuw je de pagina of wis je de chat, dan is hij weg.",
            "Your chat stays in your browser session. Refresh the page or clear the chat and it is gone.",
            "Votre chat reste dans la session du navigateur. Si vous actualisez la page ou effacez le chat, il disparaît.",
            "Dein Chat bleibt in der Browsersitzung. Aktualisierst du die Seite oder löschst den Chat, ist er weg.",
            "Tu chat permanece en la sesión del navegador. Si recargas la página o lo borras, desaparece."),
    "p4d": ("Ingelogde gebruikers krijgen een eigen kennisbank-bestand; gasten delen één kennisbank.",
            "Logged-in users get their own knowledge base file; guests share one.",
            "Les utilisateurs connectés ont leur propre fichier ; les invités en partagent un seul.",
            "Angemeldete Nutzer erhalten eine eigene Datei; Gäste teilen sich eine.",
            "Los usuarios con sesión tienen su propio archivo; los invitados comparten uno."),
    "o_h5": ("Eerlijk over de grenzen", "Honest about the limits", "Franchise sur les limites", "Ehrlich über die Grenzen", "Sinceridad sobre los límites"),
    "o_t5": ("De AI kan zich vergissen: controleer belangrijke feiten via de bronnen. De gratis AI-server kan traag zijn of tijdelijk niet reageren. Op Streamlit Cloud kunnen accounts en kennisbank na een herstart verdwijnen. Het inlogsysteem is voor persoonlijk gebruik, niet voor gevoelige gegevens.",
             "The AI can be wrong: verify important facts via the sources. The free AI server can be slow or temporarily unresponsive. On Streamlit Cloud, accounts and knowledge bases may disappear after a restart. The login system is for personal use, not for sensitive data.",
             "L'IA peut se tromper : vérifiez les faits importants grâce aux sources. Le serveur d'IA gratuit peut être lent ou temporairement indisponible. Sur Streamlit Cloud, comptes et bases de connaissances peuvent disparaître après un redémarrage. La connexion est prévue pour un usage personnel, pas pour des données sensibles.",
             "Die KI kann sich irren: Prüfe wichtige Fakten über die Quellen. Der kostenlose KI-Server kann langsam sein oder zeitweise nicht antworten. Auf Streamlit Cloud können Konten und Wissensdatenbanken nach einem Neustart verschwinden. Die Anmeldung ist für den persönlichen Gebrauch gedacht, nicht für sensible Daten.",
             "La IA puede equivocarse: comprueba los datos importantes en las fuentes. El servidor de IA gratuito puede ser lento o no responder temporalmente. En Streamlit Cloud, las cuentas y bases de conocimiento pueden desaparecer tras un reinicio. El inicio de sesión es para uso personal, no para datos sensibles."),
    "faq_h": ("Veelgestelde vragen", "Frequently asked questions", "Questions fréquentes", "Häufige Fragen", "Preguntas frecuentes"),
    "q1": ("Kost NEXUS AI geld?", "Does NEXUS AI cost money?", "NEXUS AI est-il payant ?", "Kostet NEXUS AI Geld?", "¿NEXUS AI cuesta dinero?"),
    "a1": ("De app is gratis. De AI-motor draait op Pollinations: zonder sleutel gebruik je hun gratis server, die beperkingen kan hebben. Met een eigen sleutel van enter.pollinations.ai loopt het doorgaans stabieler; kijk daar voor de actuele voorwaarden.",
           "The app is free. The AI engine runs on Pollinations: without a key you use their free server, which may have limits. With your own key from enter.pollinations.ai it usually runs more reliably; check there for current terms.",
           "L'application est gratuite. Le moteur d'IA tourne sur Pollinations : sans clé, vous utilisez leur serveur gratuit, qui peut avoir des limites. Avec votre propre clé d'enter.pollinations.ai, c'est généralement plus stable ; consultez leur site pour les conditions actuelles.",
           "Die App ist kostenlos. Die KI läuft über Pollinations: Ohne Schlüssel nutzt du deren kostenlosen Server, der Einschränkungen haben kann. Mit eigenem Schlüssel von enter.pollinations.ai läuft es meist stabiler; die aktuellen Bedingungen findest du dort.",
           "La app es gratuita. El motor de IA funciona con Pollinations: sin clave usas su servidor gratuito, que puede tener límites. Con tu propia clave de enter.pollinations.ai suele ir más estable; consulta allí las condiciones actuales."),
    "q2": ("Moet ik inloggen om te chatten?", "Do I have to log in to chat?", "Faut-il se connecter pour discuter ?", "Muss ich mich anmelden, um zu chatten?", "¿Tengo que iniciar sesión para chatear?"),
    "a2": ("Nee, je kunt als gast chatten. Met een account krijg je een eigen kennisbank.", "No, you can chat as a guest. With an account you get your own knowledge base.",
           "Non, vous pouvez discuter en tant qu'invité. Avec un compte, vous avez votre propre base de connaissances.", "Nein, du kannst als Gast chatten. Mit einem Konto bekommst du eine eigene Wissensdatenbank.",
           "No, puedes chatear como invitado. Con una cuenta tienes tu propia base de conocimiento."),
    "q3": ("Waarom zie ik soms een melding over de AI-server?", "Why do I sometimes see a message about the AI server?", "Pourquoi vois-je parfois un message sur le serveur d'IA ?", "Warum sehe ich manchmal eine Meldung zum KI-Server?", "¿Por qué veo a veces un aviso sobre el servidor de IA?"),
    "a3": ("Dan reageert de gratis AI-server niet. NEXUS AI toont dan de gevonden bronnen. Probeer het later opnieuw of vul een eigen sleutel in de zijbalk in.",
           "Then the free AI server isn't responding. NEXUS AI shows the sources it found instead. Try again later or enter your own key in the sidebar.",
           "Le serveur d'IA gratuit ne répond pas. NEXUS AI affiche alors les sources trouvées. Réessayez plus tard ou saisissez votre propre clé dans la barre latérale.",
           "Dann antwortet der kostenlose KI-Server nicht. NEXUS AI zeigt stattdessen die gefundenen Quellen. Versuche es später erneut oder gib in der Seitenleiste einen eigenen Schlüssel ein.",
           "Entonces el servidor de IA gratuito no responde. NEXUS AI muestra las fuentes encontradas. Inténtalo más tarde o introduce tu propia clave en la barra lateral."),
    "q4": ("Welke talen worden ondersteund?", "Which languages are supported?", "Quelles langues sont prises en charge ?", "Welche Sprachen werden unterstützt?", "¿Qué idiomas son compatibles?"),
    "a4": ("Nederlands, Engels, Frans, Duits en Spaans. Kies je taal rechtsboven; de hele app en de AI schakelen mee.",
           "Dutch, English, French, German and Spanish. Choose your language at the top right; the whole app and the AI switch with it.",
           "Néerlandais, anglais, français, allemand et espagnol. Choisissez votre langue en haut à droite ; toute l'app et l'IA suivent.",
           "Niederländisch, Englisch, Französisch, Deutsch und Spanisch. Wähle deine Sprache oben rechts; die ganze App und die KI wechseln mit.",
           "Neerlandés, inglés, francés, alemán y español. Elige tu idioma arriba a la derecha; toda la app y la IA cambian con él."),
    "l_titel": ("Welkom bij NEXUS AI", "Welcome to NEXUS AI", "Bienvenue sur NEXUS AI", "Willkommen bei NEXUS AI", "Bienvenido a NEXUS AI"),
    "l_sub": ("Log in voor je eigen kennisbank, of ga als gast verder.", "Log in for your own knowledge base, or continue as a guest.",
              "Connectez-vous pour votre propre base de connaissances, ou continuez en invité.", "Melde dich für deine eigene Wissensdatenbank an oder mach als Gast weiter.",
              "Inicia sesión para tener tu propia base de conocimiento o continúa como invitado."),
    "l_ingelogd": ("Je bent ingelogd als {naam}.", "You are logged in as {naam}.", "Vous êtes connecté en tant que {naam}.", "Du bist angemeldet als {naam}.", "Has iniciado sesión como {naam}."),
    "l_naar_chat": ("Naar de chat", "Go to chat", "Aller au chat", "Zum Chat", "Ir al chat"),
    "tab_in": ("Inloggen", "Log in", "Connexion", "Anmelden", "Iniciar sesión"),
    "tab_nieuw": ("Account maken", "Sign up", "Créer un compte", "Konto erstellen", "Crear cuenta"),
    "f_naam": ("Gebruikersnaam", "Username", "Nom d'utilisateur", "Benutzername", "Usuario"),
    "f_ww": ("Wachtwoord", "Password", "Mot de passe", "Passwort", "Contraseña"),
    "f_fout": ("Onjuiste gebruikersnaam of wachtwoord.", "Incorrect username or password.", "Nom d'utilisateur ou mot de passe incorrect.", "Benutzername oder Passwort falsch.", "Usuario o contraseña incorrectos."),
    "f_kies_naam": ("Kies een gebruikersnaam", "Choose a username", "Choisissez un nom d'utilisateur", "Wähle einen Benutzernamen", "Elige un usuario"),
    "f_kies_ww": ("Kies een wachtwoord (minstens 6 tekens)", "Choose a password (at least 6 characters)", "Choisissez un mot de passe (6 caractères minimum)", "Wähle ein Passwort (mindestens 6 Zeichen)", "Elige una contraseña (mínimo 6 caracteres)"),
    "f_herhaal": ("Herhaal je wachtwoord", "Repeat your password", "Répétez votre mot de passe", "Passwort wiederholen", "Repite tu contraseña"),
    "f_ongelijk": ("De wachtwoorden komen niet overeen.", "The passwords don't match.", "Les mots de passe ne correspondent pas.", "Die Passwörter stimmen nicht überein.", "Las contraseñas no coinciden."),
    "gast": ("Doorgaan als gast", "Continue as guest", "Continuer en tant qu'invité", "Als Gast fortfahren", "Continuar como invitado"),
    "err_naam": ("Kies een gebruikersnaam van 3 tot 24 tekens (letters, cijfers, _ . -).", "Choose a username of 3 to 24 characters (letters, digits, _ . -).", "Choisissez un nom de 3 à 24 caractères (lettres, chiffres, _ . -).", "Wähle einen Benutzernamen mit 3 bis 24 Zeichen (Buchstaben, Ziffern, _ . -).", "Elige un usuario de 3 a 24 caracteres (letras, números, _ . -)."),
    "err_ww": ("Je wachtwoord moet minstens 6 tekens hebben.", "Your password must have at least 6 characters.", "Votre mot de passe doit comporter au moins 6 caractères.", "Dein Passwort muss mindestens 6 Zeichen haben.", "Tu contraseña debe tener al menos 6 caracteres."),
    "err_bezet": ("Deze gebruikersnaam is al in gebruik.", "This username is already taken.", "Ce nom d'utilisateur est déjà pris.", "Dieser Benutzername ist bereits vergeben.", "Este usuario ya está en uso."),
    "err_opslag": ("Het account kon niet worden opgeslagen.", "The account could not be saved.", "Le compte n'a pas pu être enregistré.", "Das Konto konnte nicht gespeichert werden.", "No se pudo guardar la cuenta."),
    "chat_hero": ("Stel je vraag in je eigen taal. NEXUS AI zoekt live op het internet, raadpleegt je kennisbank en antwoordt direct.",
                  "Ask your question in your own language. NEXUS AI searches the internet live, consults your knowledge base and answers right away.",
                  "Posez votre question dans votre langue. NEXUS AI cherche en direct sur internet, consulte votre base de connaissances et répond aussitôt.",
                  "Stell deine Frage in deiner Sprache. NEXUS AI sucht live im Internet, befragt deine Wissensdatenbank und antwortet sofort.",
                  "Haz tu pregunta en tu idioma. NEXUS AI busca en internet en directo, consulta tu base de conocimiento y responde al instante."),
    "sb_caption": ("Instellingen en geheugen", "Settings and memory", "Réglages et mémoire", "Einstellungen und Gedächtnis", "Ajustes y memoria"),
    "sb_ingelogd": ("Ingelogd als {naam}", "Logged in as {naam}", "Connecté en tant que {naam}", "Angemeldet als {naam}", "Sesión iniciada como {naam}"),
    "sb_gast": ("Je chat als gast.", "You are chatting as a guest.", "Vous discutez en tant qu'invité.", "Du chattest als Gast.", "Chateas como invitado."),
    "sb_pers": ("AI-persoonlijkheid", "AI personality", "Personnalité de l'IA", "KI-Persönlichkeit", "Personalidad de la IA"),
    "sb_model": ("Model", "Model", "Modèle", "Modell", "Modelo"),
    "sb_sleutel": ("Eigen sleutel (optioneel)", "Your own key (optional)", "Votre propre clé (facultatif)", "Eigener Schlüssel (optional)", "Tu propia clave (opcional)"),
    "sb_sleutel_help": ("Zonder sleutel gebruikt NEXUS AI de gratis server. Een sleutel maak je aan op enter.pollinations.ai.", "Without a key NEXUS AI uses the free server. You create a key at enter.pollinations.ai.", "Sans clé, NEXUS AI utilise le serveur gratuit. Vous créez une clé sur enter.pollinations.ai.", "Ohne Schlüssel nutzt NEXUS AI den kostenlosen Server. Einen Schlüssel erstellst du auf enter.pollinations.ai.", "Sin clave, NEXUS AI usa el servidor gratuito. Puedes crear una clave en enter.pollinations.ai."),
    "sb_geheugen": ("Permanent geheugen", "Permanent memory", "Mémoire permanente", "Dauerhaftes Gedächtnis", "Memoria permanente"),
    "sb_onderwerp": ("Onderwerp om te onderzoeken", "Topic to research", "Sujet à rechercher", "Thema zum Recherchieren", "Tema a investigar"),
    "sb_ph": ("bijv. Zwarte gaten", "e.g. Black holes", "p. ex. Trous noirs", "z. B. Schwarze Löcher", "p. ej. Agujeros negros"),
    "sb_opslaan": ("Onderzoek & Sla Op", "Research & Save", "Rechercher et enregistrer", "Recherchieren & speichern", "Investigar y guardar"),
    "sb_spin": ("Onderzoeken en opslaan...", "Researching and saving...", "Recherche et enregistrement...", "Recherchiere und speichere...", "Investigando y guardando..."),
    "sb_gelukt": ("'{onderwerp}' is opgeslagen in de kennisbank.", "'{onderwerp}' was saved to the knowledge base.", "« {onderwerp} » a été enregistré dans la base de connaissances.", "„{onderwerp}“ wurde in der Wissensdatenbank gespeichert.", "«{onderwerp}» se guardó en la base de conocimiento."),
    "sb_mislukt": ("Er kon niets worden gevonden of opgeslagen. Probeer een ander onderwerp.", "Nothing could be found or saved. Try another topic.", "Rien n'a pu être trouvé ou enregistré. Essayez un autre sujet.", "Es konnte nichts gefunden oder gespeichert werden. Versuche ein anderes Thema.", "No se pudo encontrar ni guardar nada. Prueba con otro tema."),
    "sb_leeg": ("Vul eerst een onderwerp in.", "Enter a topic first.", "Saisissez d'abord un sujet.", "Gib zuerst ein Thema ein.", "Primero escribe un tema."),
    "sb_lijst": ("Opgeslagen onderwerpen ({n})", "Saved topics ({n})", "Sujets enregistrés ({n})", "Gespeicherte Themen ({n})", "Temas guardados ({n})"),
    "sb_niets": ("Nog niets opgeslagen.", "Nothing saved yet.", "Rien d'enregistré pour l'instant.", "Noch nichts gespeichert.", "Aún no hay nada guardado."),
    "sb_wis": ("Chatgeschiedenis wissen", "Clear chat history", "Effacer l'historique", "Chatverlauf löschen", "Borrar el historial"),
    "ai_enc": ("AI-encyclopedie", "AI encyclopedia", "Encyclopédie de l'IA", "KI-Enzyklopädie", "Enciclopedia de IA"),
    "zelf_antwoord": (
        "Ik ben **NEXUS AI**, gemaakt door **Zestra Studios**: een assistent die eerst het internet raadpleegt voordat hij antwoordt. Ik doorzoek tegelijk Google Nieuws, DuckDuckGo, Wikipedia (NL en EN) en OpenAlex, en gebruik ook je eigen kennisbank. Mijn antwoorden schrijf ik met het taalmodel **{model}** via Pollinations; dat model kun je in de zijbalk wisselen. Ik ben zelf geen taalmodel, maar een app die live zoeken en AI combineert. Ik kan nieuws en feiten opzoeken, code schrijven, je helpen talen te oefenen en onderwerpen voor je onthouden. Ik kan me vergissen, dus controleer belangrijke feiten via de bronnen onder mijn antwoord.",
        "I'm **NEXUS AI**, made by **Zestra Studios**: an assistant that checks the internet before it answers. I search Google News, DuckDuckGo, Wikipedia (NL and EN) and OpenAlex at the same time, and I also use your own knowledge base. I write my answers with the language model **{model}** via Pollinations; you can switch that model in the sidebar. I'm not a language model myself, but an app that combines live search with AI. I can look up news and facts, write code, help you practise languages and remember topics for you. I can make mistakes, so check important facts with the sources under my answer.",
        "Je suis **NEXUS AI**, créé par **Zestra Studios** : un assistant qui consulte internet avant de répondre. Je cherche en même temps dans Google Actualités, DuckDuckGo, Wikipédia (NL et EN) et OpenAlex, et j'utilise aussi votre base de connaissances. Je rédige mes réponses avec le modèle de langage **{model}** via Pollinations ; vous pouvez en changer dans la barre latérale. Je ne suis pas moi-même un modèle de langage, mais une application qui combine recherche en direct et IA. Je peux chercher des actualités et des faits, écrire du code, vous aider à pratiquer des langues et mémoriser des sujets. Je peux me tromper : vérifiez les faits importants grâce aux sources sous ma réponse.",
        "Ich bin **NEXUS AI**, entwickelt von **Zestra Studios**: ein Assistent, der das Internet prüft, bevor er antwortet. Ich durchsuche gleichzeitig Google News, DuckDuckGo, Wikipedia (NL und EN) und OpenAlex und nutze außerdem deine eigene Wissensdatenbank. Meine Antworten schreibe ich mit dem Sprachmodell **{model}** über Pollinations; das Modell kannst du in der Seitenleiste wechseln. Ich bin selbst kein Sprachmodell, sondern eine App, die Live-Suche und KI kombiniert. Ich kann Nachrichten und Fakten recherchieren, Code schreiben, beim Sprachenlernen helfen und Themen für dich speichern. Ich kann mich irren, prüfe wichtige Fakten daher anhand der Quellen unter meiner Antwort.",
        "Soy **NEXUS AI**, creado por **Zestra Studios**: un asistente que consulta internet antes de responder. Busco a la vez en Google Noticias, DuckDuckGo, Wikipedia (NL y EN) y OpenAlex, y también uso tu base de conocimiento. Redacto mis respuestas con el modelo de lenguaje **{model}** a través de Pollinations; puedes cambiarlo en la barra lateral. Yo no soy un modelo de lenguaje, sino una app que combina búsqueda en directo con IA. Puedo buscar noticias y datos, escribir código, ayudarte a practicar idiomas y recordar temas. Puedo equivocarme, así que comprueba los datos importantes en las fuentes bajo mi respuesta."),
    "st4": ("openbare AI-modellen op Hugging Face, doorzoekbaar bij AI-vragen", "public AI models on Hugging Face, searchable for AI questions", "modèles d'IA publics sur Hugging Face, consultables pour les questions sur l'IA", "öffentliche KI-Modelle auf Hugging Face, bei KI-Fragen durchsuchbar", "modelos de IA públicos en Hugging Face, consultables en preguntas sobre IA"),
    "voet_privacy": ("Privacyverklaring", "Privacy policy", "Politique de confidentialité", "Datenschutzerklärung", "Política de privacidad"),
    "voet_terms": ("Gebruiksvoorwaarden", "Terms of use", "Conditions d'utilisation", "Nutzungsbedingungen", "Condiciones de uso"),
    "jur_noot": ("Deze tekst is beschikbaar in het Nederlands en Engels.", "This text is available in Dutch and English.", "Ce texte est disponible en néerlandais et en anglais.", "Dieser Text ist auf Niederländisch und Englisch verfügbar.", "Este texto está disponible en neerlandés e inglés."),
    "ai_noot": ("Antwoorden worden door AI gegenereerd en kunnen fouten bevatten. Controleer belangrijke informatie via de bronnen.", "Answers are generated by AI and may contain mistakes. Check important information with the sources.", "Les réponses sont générées par une IA et peuvent contenir des erreurs. Vérifiez les informations importantes avec les sources.", "Antworten werden von einer KI erzeugt und können Fehler enthalten. Prüfe wichtige Informationen anhand der Quellen.", "Las respuestas las genera una IA y pueden contener errores. Comprueba la información importante en las fuentes."),
    "acc_titel": ("Account", "Account", "Compte", "Konto", "Cuenta"),
    "acc_bevestig": ("Ja, verwijder mijn account en kennisbank", "Yes, delete my account and knowledge base", "Oui, supprimer mon compte et ma base de connaissances", "Ja, mein Konto und meine Wissensdatenbank löschen", "Sí, eliminar mi cuenta y mi base de conocimiento"),
    "acc_verwijder": ("Account verwijderen", "Delete account", "Supprimer le compte", "Konto löschen", "Eliminar cuenta"),
    "nav_pro": ("NEXUS Pro", "NEXUS Pro", "NEXUS Pro", "NEXUS Pro", "NEXUS Pro"),
    "st2_een": ("AI-model om mee te chatten", "AI model to chat with", "modèle d'IA pour discuter", "KI-Modell zum Chatten", "modelo de IA para chatear"),
    "pro_titel": ("NEXUS Pro", "NEXUS Pro", "NEXUS Pro", "NEXUS Pro", "NEXUS Pro"),
    "pro_sub": ("Haal meer uit NEXUS AI.", "Get more out of NEXUS AI.", "Tirez plus de NEXUS AI.", "Hol mehr aus NEXUS AI heraus.", "Saca más partido a NEXUS AI."),
    "plan_gratis": ("Gratis", "Free", "Gratuit", "Kostenlos", "Gratis"),
    "per_maand": ("per maand", "per month", "par mois", "pro Monat", "al mes"),
    "pf1": ("{n} vragen per dag", "{n} questions per day", "{n} questions par jour", "{n} Fragen pro Tag", "{n} preguntas al día"),
    "pf2": ("3 modellen om uit te kiezen", "3 models to choose from", "3 modèles au choix", "3 Modelle zur Auswahl", "3 modelos para elegir"),
    "pf3": ("Alle bronnen met bronvermelding", "All sources with citations", "Toutes les sources avec références", "Alle Quellen mit Quellenangabe", "Todas las fuentes con citas"),
    "pf4": ("Eigen kennisbank met account", "Your own knowledge base with an account", "Votre base de connaissances avec un compte", "Eigene Wissensdatenbank mit Konto", "Tu base de conocimiento con una cuenta"),
    "pp1": ("Onbeperkt vragen", "Unlimited questions", "Questions illimitées", "Unbegrenzt Fragen", "Preguntas ilimitadas"),
    "pp2": ("Alle beschikbare modellen", "All available models", "Tous les modèles disponibles", "Alle verfügbaren Modelle", "Todos los modelos disponibles"),
    "pp3": ("Documenten uploaden (TXT, MD, PDF) en laten samenvatten", "Upload documents (TXT, MD, PDF) and have them summarised", "Importer des documents (TXT, MD, PDF) et les faire résumer", "Dokumente hochladen (TXT, MD, PDF) und zusammenfassen lassen", "Subir documentos (TXT, MD, PDF) y pedir un resumen"),
    "pp4": ("Antwoorden downloaden als bestand", "Download answers as a file", "Télécharger les réponses en fichier", "Antworten als Datei herunterladen", "Descargar las respuestas como archivo"),
    "pro_cta": ("Pro aanvragen", "Request Pro", "Demander Pro", "Pro anfragen", "Solicitar Pro"),
    "pro_geen_betaling": ("Online betalen is in deze versie nog niet beschikbaar.", "Online payment is not available in this version yet.", "Le paiement en ligne n'est pas encore disponible dans cette version.", "Online-Zahlung ist in dieser Version noch nicht verfügbar.", "El pago en línea aún no está disponible en esta versión."),
    "pro_actief": ("Je gebruikt NEXUS Pro.", "You are using NEXUS Pro.", "Vous utilisez NEXUS Pro.", "Du nutzt NEXUS Pro.", "Estás usando NEXUS Pro."),
    "limiet_stand": ("Vandaag nog {n} vragen over.", "{n} questions left today.", "Encore {n} questions aujourd'hui.", "Heute noch {n} Fragen übrig.", "Hoy te quedan {n} preguntas."),
    "limiet_bereikt": ("Je hebt je {n} gratis vragen van vandaag gebruikt. Met NEXUS Pro stel je onbeperkt vragen; morgen kun je weer gratis verder.", "You have used your {n} free questions for today. With NEXUS Pro you can ask without limit; tomorrow you can continue for free.", "Vous avez utilisé vos {n} questions gratuites du jour. Avec NEXUS Pro, les questions sont illimitées ; demain, vous pourrez continuer gratuitement.", "Du hast deine {n} kostenlosen Fragen für heute verbraucht. Mit NEXUS Pro fragst du unbegrenzt; morgen geht es kostenlos weiter.", "Has usado tus {n} preguntas gratuitas de hoy. Con NEXUS Pro preguntas sin límite; mañana puedes seguir gratis."),
    "pro_upload": ("Document (Pro)", "Document (Pro)", "Document (Pro)", "Dokument (Pro)", "Documento (Pro)"),
    "pro_doc_bron": ("Geüpload document", "Uploaded document", "Document importé", "Hochgeladenes Dokument", "Documento subido"),
    "pro_download": ("Laatste antwoord downloaden", "Download last answer", "Télécharger la dernière réponse", "Letzte Antwort herunterladen", "Descargar la última respuesta"),
    "pro_pdf_mis": ("PDF lezen is niet beschikbaar: voeg pypdf toe aan requirements.txt.", "Reading PDFs is unavailable: add pypdf to requirements.txt.", "La lecture des PDF est indisponible : ajoutez pypdf à requirements.txt.", "PDF-Lesen ist nicht verfügbar: füge pypdf zu requirements.txt hinzu.", "La lectura de PDF no está disponible: añade pypdf a requirements.txt."),
    "img_standaard": ("Beschrijf deze afbeelding en leg uit wat erop te zien is.", "Describe this image and explain what it shows.", "Décris cette image et explique ce qu'elle montre.", "Beschreibe dieses Bild und erkläre, was darauf zu sehen ist.", "Describe esta imagen y explica qué se ve en ella."),
    "img_tip": ("Tip: voeg met de knop in de chatbalk een afbeelding toe.", "Tip: add an image with the button in the chat bar.", "Astuce : ajoutez une image avec le bouton de la barre de discussion.", "Tipp: Füge über die Schaltfläche in der Chatleiste ein Bild hinzu.", "Consejo: añade una imagen con el botón de la barra de chat."),
    "van_zestra": ("Een product van Zestra Studios", "A product by Zestra Studios", "Un produit de Zestra Studios", "Ein Produkt von Zestra Studios", "Un producto de Zestra Studios"),
    "o_h0": ("Wie maakt NEXUS AI?", "Who makes NEXUS AI?", "Qui est derrière NEXUS AI ?", "Wer steckt hinter NEXUS AI?", "¿Quién hace NEXUS AI?"),
    "o_t0": ("NEXUS AI is ontwikkeld en wordt beheerd door Zestra Studios. De app, het ontwerp en de manier waarop de bronnen worden gecombineerd zijn van Zestra Studios. De antwoorden schrijft een taalmodel van een externe partij, dat je in de zijbalk kunt kiezen.",
             "NEXUS AI is developed and operated by Zestra Studios. The app, its design and the way sources are combined are by Zestra Studios. The answers are written by a language model from a third party, which you can choose in the sidebar.",
             "NEXUS AI est développé et exploité par Zestra Studios. L'application, son design et la manière de combiner les sources sont l'œuvre de Zestra Studios. Les réponses sont rédigées par un modèle de langage d'un tiers, que vous pouvez choisir dans la barre latérale.",
             "NEXUS AI wird von Zestra Studios entwickelt und betrieben. Die App, ihr Design und die Kombination der Quellen stammen von Zestra Studios. Die Antworten schreibt ein Sprachmodell eines Drittanbieters, das du in der Seitenleiste auswählen kannst.",
             "NEXUS AI es desarrollado y gestionado por Zestra Studios. La app, su diseño y la forma de combinar las fuentes son de Zestra Studios. Las respuestas las escribe un modelo de lenguaje de un tercero, que puedes elegir en la barra lateral."),
    "f_geblokkeerd": ("Te veel mislukte pogingen. Probeer het over 15 minuten opnieuw.", "Too many failed attempts. Please try again in 15 minutes.", "Trop de tentatives échouées. Réessayez dans 15 minutes.", "Zu viele fehlgeschlagene Versuche. Versuche es in 15 Minuten erneut.", "Demasiados intentos fallidos. Inténtalo de nuevo en 15 minutos."),
    "chat_input": ("Vraag het NEXUS AI...", "Ask NEXUS AI...", "Demandez à NEXUS AI...", "Frag NEXUS AI...", "Pregunta a NEXUS AI..."),
    "spin": ("NEXUS AI zoekt en denkt na...", "NEXUS AI is searching and thinking...", "NEXUS AI cherche et réfléchit...", "NEXUS AI sucht und denkt nach...", "NEXUS AI busca y piensa..."),
    "bronnen_exp": ("Geraadpleegde internetbronnen", "Consulted internet sources", "Sources internet consultées", "Genutzte Internetquellen", "Fuentes de internet consultadas"),
    "geen_bronnen": ("_Geen bronnen gevonden._", "_No sources found._", "_Aucune source trouvée._", "_Keine Quellen gefunden._", "_No se encontraron fuentes._"),
    "fb_met": ("De AI-server reageert op dit moment niet. Dit zijn de internetbronnen die ik wel heb gevonden:", "The AI server isn't responding right now. These are the sources I did find:", "Le serveur d'IA ne répond pas pour le moment. Voici les sources que j'ai quand même trouvées :", "Der KI-Server antwortet gerade nicht. Diese Quellen habe ich trotzdem gefunden:", "El servidor de IA no responde ahora mismo. Estas son las fuentes que sí encontré:"),
    "fb_zonder": ("De AI-server reageert op dit moment niet en er zijn geen bronnen gevonden. Probeer het over een paar seconden opnieuw.", "The AI server isn't responding and no sources were found. Please try again in a few seconds.", "Le serveur d'IA ne répond pas et aucune source n'a été trouvée. Réessayez dans quelques secondes.", "Der KI-Server antwortet nicht und es wurden keine Quellen gefunden. Versuche es in ein paar Sekunden erneut.", "El servidor de IA no responde y no se encontraron fuentes. Inténtalo de nuevo en unos segundos."),
    "q_news_l": ("Laatste Nieuws", "Latest News", "Dernières infos", "Neueste Nachrichten", "Últimas noticias"),
    "q_news_p": ("Wat is het laatste nieuws van vandaag in Nederland en de wereld?", "What is today's latest news in the Netherlands and the world?", "Quelles sont les dernières actualités du jour aux Pays-Bas et dans le monde ?", "Was sind die neuesten Nachrichten von heute in den Niederlanden und der Welt?", "¿Cuáles son las últimas noticias de hoy en los Países Bajos y en el mundo?"),
    "q_game_l": ("Python Game", "Python Game", "Jeu Python", "Python-Spiel", "Juego Python"),
    "q_game_p": ("Schrijf een leuke, kleine Python-game (zoals galgje of raad-het-getal) die ik direct in de terminal kan draaien, met korte uitleg.", "Write a fun little Python game (like hangman or guess-the-number) that I can run straight in the terminal, with a short explanation.", "Écris un petit jeu Python amusant (comme le pendu ou devine-le-nombre) que je peux lancer directement dans le terminal, avec une courte explication.", "Schreibe ein kleines, lustiges Python-Spiel (z. B. Galgenraten oder Zahlenraten), das ich direkt im Terminal starten kann, mit kurzer Erklärung.", "Escribe un pequeño juego divertido en Python (como el ahorcado o adivina el número) que pueda ejecutar directamente en la terminal, con una breve explicación."),
    "q_ruimte_l": ("Ruimtevaart Feit", "Space Fact", "Fait spatial", "Weltraum-Fakt", "Dato espacial"),
    "q_ruimte_p": ("Vertel me een verrassend feit over ruimtevaart, met recente ontwikkelingen.", "Tell me a surprising fact about space travel, with recent developments.", "Dis-moi un fait surprenant sur l'astronautique, avec les évolutions récentes.", "Erzähl mir einen überraschenden Fakt über die Raumfahrt, mit aktuellen Entwicklungen.", "Cuéntame un dato sorprendente sobre la exploración espacial, con novedades recientes."),
    "q_taal_l": ("Spaans Leren", "Learn Spanish", "Apprendre l'espagnol", "Spanisch lernen", "Aprender inglés"),
    "q_taal_p": ("Leer me de 10 handigste Spaanse zinnen voor op vakantie, met uitspraak en vertaling naar het Nederlands.", "Teach me the 10 most useful Spanish phrases for a holiday, with pronunciation and English translation.", "Apprends-moi les 10 phrases espagnoles les plus utiles en vacances, avec la prononciation et la traduction en français.", "Bring mir die 10 nützlichsten spanischen Sätze für den Urlaub bei, mit Aussprache und deutscher Übersetzung.", "Enséñame las 10 frases en inglés más útiles para viajar, con pronunciación y traducción al español."),
}


T_EIGEN = {
    "zelf_antwoord": (
        "Ik ben **NEXUS AI**, gemaakt door **Zestra Studios**: een assistent die eerst het internet raadpleegt voordat hij antwoordt. Ik doorzoek tegelijk Google Nieuws, DuckDuckGo, Wikipedia (NL en EN) en OpenAlex, en gebruik ook je eigen kennisbank. Mijn antwoorden schrijf ik met het taalmodel **{model}**, dat Zestra Studios zelf host. Ik kan nieuws en feiten opzoeken, code schrijven, je helpen talen te oefenen en onderwerpen voor je onthouden. Ik kan me vergissen, dus controleer belangrijke feiten via de bronnen onder mijn antwoord.",
        "I'm **NEXUS AI**, made by **Zestra Studios**: an assistant that checks the internet before it answers. I search Google News, DuckDuckGo, Wikipedia (NL and EN) and OpenAlex at the same time, and I also use your own knowledge base. I write my answers with the language model **{model}**, which Zestra Studios hosts itself. I can look up news and facts, write code, help you practise languages and remember topics for you. I can make mistakes, so check important facts with the sources under my answer.",
        "Je suis **NEXUS AI**, créé par **Zestra Studios** : un assistant qui consulte internet avant de répondre. Je cherche en même temps dans Google Actualités, DuckDuckGo, Wikipédia (NL et EN) et OpenAlex, et j'utilise aussi votre base de connaissances. Je rédige mes réponses avec le modèle de langage **{model}**, que Zestra Studios héberge lui-même. Je peux chercher des actualités et des faits, écrire du code, vous aider à pratiquer des langues et mémoriser des sujets. Je peux me tromper : vérifiez les faits importants grâce aux sources sous ma réponse.",
        "Ich bin **NEXUS AI**, entwickelt von **Zestra Studios**: ein Assistent, der das Internet prüft, bevor er antwortet. Ich durchsuche gleichzeitig Google News, DuckDuckGo, Wikipedia (NL und EN) und OpenAlex und nutze außerdem deine eigene Wissensdatenbank. Meine Antworten schreibe ich mit dem Sprachmodell **{model}**, das Zestra Studios selbst betreibt. Ich kann Nachrichten und Fakten recherchieren, Code schreiben, beim Sprachenlernen helfen und Themen für dich speichern. Ich kann mich irren, prüfe wichtige Fakten daher anhand der Quellen unter meiner Antwort.",
        "Soy **NEXUS AI**, creado por **Zestra Studios**: un asistente que consulta internet antes de responder. Busco a la vez en Google Noticias, DuckDuckGo, Wikipedia (NL y EN) y OpenAlex, y también uso tu base de conocimiento. Redacto mis respuestas con el modelo de lenguaje **{model}**, que Zestra Studios aloja por su cuenta. Puedo buscar noticias y datos, escribir código, ayudarte a practicar idiomas y recordar temas. Puedo equivocarme, así que comprueba los datos importantes en las fuentes bajo mi respuesta."),
    "o_t0": (
        "NEXUS AI is ontwikkeld en wordt beheerd door Zestra Studios. De app, het ontwerp en de manier waarop de bronnen worden gecombineerd zijn van Zestra Studios. De antwoorden schrijft een taalmodel dat Zestra Studios zelf host.",
        "NEXUS AI is developed and operated by Zestra Studios. The app, its design and the way sources are combined are by Zestra Studios. The answers are written by a language model that Zestra Studios hosts itself.",
        "NEXUS AI est développé et exploité par Zestra Studios. L'application, son design et la manière de combiner les sources sont l'œuvre de Zestra Studios. Les réponses sont rédigées par un modèle de langage que Zestra Studios héberge lui-même.",
        "NEXUS AI wird von Zestra Studios entwickelt und betrieben. Die App, ihr Design und die Kombination der Quellen stammen von Zestra Studios. Die Antworten schreibt ein Sprachmodell, das Zestra Studios selbst betreibt.",
        "NEXUS AI es desarrollado y gestionado por Zestra Studios. La app, su diseño y la forma de combinar las fuentes son de Zestra Studios. Las respuestas las escribe un modelo de lenguaje que Zestra Studios aloja por su cuenta."),
    "a1": (
        "De app heeft een gratis versie met een dagelijkse limiet en een betaald abonnement, NEXUS Pro. Op de pagina NEXUS Pro staan de verschillen.",
        "The app has a free version with a daily limit and a paid plan, NEXUS Pro. The NEXUS Pro page lists the differences.",
        "L'application propose une version gratuite avec une limite quotidienne et un abonnement payant, NEXUS Pro. La page NEXUS Pro détaille les différences.",
        "Die App hat eine kostenlose Version mit Tageslimit und ein kostenpflichtiges Abo, NEXUS Pro. Die Unterschiede findest du auf der Seite NEXUS Pro.",
        "La app tiene una versión gratuita con límite diario y un plan de pago, NEXUS Pro. La página NEXUS Pro detalla las diferencias."),
    "a3": (
        "Dan reageert de AI-server tijdelijk niet. NEXUS AI toont dan de gevonden bronnen. Probeer het later opnieuw.",
        "Then the AI server is temporarily not responding. NEXUS AI shows the sources it found instead. Try again later.",
        "Le serveur d'IA ne répond pas momentanément. NEXUS AI affiche alors les sources trouvées. Réessayez plus tard.",
        "Dann antwortet der KI-Server vorübergehend nicht. NEXUS AI zeigt stattdessen die gefundenen Quellen. Versuche es später erneut.",
        "Entonces el servidor de IA no responde por un momento. NEXUS AI muestra las fuentes encontradas. Inténtalo más tarde."),
}


def t(sleutel, **kw):
    """Geeft de tekst in de gekozen taal terug."""
    i = list(TALEN).index(st.session_state.get("taal", "nl"))
    tekst = (T_EIGEN if EIGEN_ACTIEF and sleutel in T_EIGEN else T)[sleutel][i]
    if EIGEN_ACTIEF:
        tekst = tekst.replace("Pollinations", "Zestra Studios")
    return tekst.format(**kw) if kw else tekst


def snelstart():
    return [(t(f"q_{k}_l"), t(f"q_{k}_p")) for k in ("news", "game", "ruimte", "taal")]


@st.cache_resource
def logo_b64():
    try:
        import base64
        import io

        img = Image.open(LOGO_PAD).convert("RGBA").resize((96, 96))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return ""


def logo_img():
    b = logo_b64()
    return f'<img class="logo" alt="NEXUS AI" src="data:image/png;base64,{b}">' if b else ""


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
  background: transparent; border: none; border-radius: 0; box-shadow: none;
  backdrop-filter: none; -webkit-backdrop-filter: none;
  padding: .6rem 0; margin-bottom: .4rem;
}
div[data-testid="stChatMessage"] pre { border-radius: 12px; border: 1px solid var(--rand); }

/* Invoer */
div[data-testid="stBottom"], div[data-testid="stBottom"] > div { background: transparent; }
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

.logo { height: 2.2rem; width: 2.2rem; border-radius: 10px; vertical-align: middle; margin-right: .55rem;
  box-shadow: 0 0 18px rgba(56,189,248,.45); animation: knip 2.6s ease-in-out infinite; }

/* Schone zijbalk, nergens wit */
section[data-testid="stSidebar"] {
  background: linear-gradient(180deg, #12153d 0%, #0a0e1d 100%) !important;
  border-right: 1px solid rgba(255,255,255,.07); backdrop-filter: none; -webkit-backdrop-filter: none;
}
section[data-testid="stSidebar"] > div, [data-testid="stSidebarContent"], [data-testid="stSidebarHeader"] { background: transparent !important; }
section[data-testid="stSidebar"] hr { border-color: rgba(255,255,255,.08); margin: 1rem 0; }
section[data-testid="stSidebar"] h4 { font-size: .9rem; font-weight: 600; color: var(--dim); margin: 0 0 .5rem; }
section[data-testid="stSidebar"] label p { color: var(--dim) !important; font-size: .82rem; }
section[data-testid="stSidebar"] .stButton > button { min-height: 2.6rem; background: rgba(255,255,255,.04); box-shadow: none; }
section[data-testid="stSidebar"] .stButton > button:hover { box-shadow: 0 6px 18px rgba(56,189,248,.18); }
section[data-testid="stSidebar"] div[data-testid="stExpander"] { background: transparent; border: 1px solid rgba(255,255,255,.08) !important; box-shadow: none; }
div[data-baseweb="input"], div[data-baseweb="base-input"], div[data-baseweb="select"] > div {
  background: rgba(255,255,255,.05) !important; color: var(--tekst) !important; }
div[data-baseweb="input"] { border: 1px solid rgba(255,255,255,.10) !important; border-radius: 12px !important; }
div[data-baseweb="input"] input { background: transparent !important; color: var(--tekst) !important; -webkit-text-fill-color: var(--tekst) !important; }
div[data-baseweb="input"] button { background: transparent !important; color: var(--dim) !important; }
div[data-baseweb="select"] svg, div[data-baseweb="input"] svg { fill: var(--dim) !important; }
div[data-baseweb="popover"] > div, ul[role="listbox"], div[data-baseweb="menu"], div[data-testid="stTooltipContent"] {
  background: #12153d !important; color: var(--tekst) !important; border: 1px solid rgba(255,255,255,.10); border-radius: 12px; }
li[role="option"] { background: transparent !important; color: var(--tekst) !important; }
li[role="option"]:hover, li[aria-selected="true"] { background: rgba(56,189,248,.16) !important; }
div[data-testid="stAlert"] { background: rgba(56,189,248,.08) !important; border: 1px solid rgba(56,189,248,.25); border-radius: 12px; }
div[data-testid="stAlert"] * { color: var(--tekst) !important; }

.accent { display: block; width: 34px; height: 4px; border-radius: 4px; margin-bottom: .9rem;
  background: linear-gradient(90deg, #38bdf8, #818cf8); transition: width .35s ease; }
.kaart:hover .accent { width: 64px; }

/* Zijbalk: zeker geen wit */
html { color-scheme: dark; }
[data-testid="stSidebar"], [data-testid="stSidebar"] > div { background: linear-gradient(180deg, #12153d 0%, #0a0e1d 100%) !important; }
[data-testid="stSidebar"] [data-baseweb], [data-testid="stSidebar"] [data-testid="stSidebarContent"],
[data-testid="stSidebar"] [data-testid="stSidebarUserContent"], [data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
  background-color: transparent !important; }
[data-testid="stSidebar"] [style*="background-color: rgb(255, 255, 255)"], [data-testid="stSidebar"] [style*="background: rgb(255, 255, 255)"] {
  background: transparent !important; }
[data-testid="stSidebar"] input, [data-testid="stSidebar"] textarea, [data-testid="stSidebar"] select {
  background: rgba(255,255,255,.05) !important; color: #e2e8f0 !important; -webkit-text-fill-color: #e2e8f0 !important; }
[data-testid="stSidebar"] button { color: #e2e8f0 !important; }
[data-testid="stSidebar"] p, [data-testid="stSidebar"] span, [data-testid="stSidebar"] label, [data-testid="stSidebar"] small { color: #cbd5e1; }
[data-testid="stSidebar"] [data-testid="stBaseButton-secondary"], [data-testid="stSidebar"] [data-testid="stBaseButton-primary"] { background-color: rgba(255,255,255,.05) !important; }
[data-testid="stSidebar"] [data-testid="stBaseButton-primary"] { background: linear-gradient(135deg, #38bdf8, #818cf8) !important; color: #07101f !important; }

.getal-vast { font-family: 'Sora', sans-serif; font-weight: 800; font-size: 2.7rem; line-height: 1; color: #fff; }

/* Selectboxen: donker en goed leesbaar */
div[data-baseweb="select"] > div { background: #162033 !important; border: 1px solid rgba(148,163,184,.35) !important; border-radius: 12px !important; }
div[data-baseweb="select"] > div:hover { border-color: #38bdf8 !important; }
div[data-baseweb="select"] * { color: #f8fafc !important; -webkit-text-fill-color: #f8fafc !important; }
div[data-baseweb="select"] svg { fill: #cbd5e1 !important; }

/* Chatinvoer: wit met donkere tekst */
div[data-testid="stChatInput"], div[data-testid="stChatInput"] > div { background: #ffffff !important; border-radius: 18px; }
div[data-testid="stChatInput"] { border: 1px solid rgba(56,189,248,.7); box-shadow: 0 10px 30px rgba(0,0,0,.35); }
div[data-testid="stChatInput"]:focus-within { border-color: #38bdf8; box-shadow: 0 0 0 3px rgba(56,189,248,.28); }
div[data-testid="stChatInput"] textarea { background: transparent !important; color: #0f172a !important; -webkit-text-fill-color: #0f172a !important; caret-color: #0284c7; }
div[data-testid="stChatInput"] p, div[data-testid="stChatInput"] span { color: #0f172a; }
div[data-testid="stChatInput"] textarea::placeholder { color: #64748b !important; -webkit-text-fill-color: #64748b !important; opacity: 1; }
[data-testid="stChatInputSubmitButton"] { color: #0284c7 !important; background: transparent !important; }
[data-testid="stBottom"], [data-testid="stBottom"] > div, [data-testid="stBottomBlockContainer"] { background: transparent !important; }
.block-container { padding-bottom: 7rem; }

/* Compacte chatkop */
.hero-slank { display: flex; align-items: center; justify-content: space-between; gap: 1rem; padding: .55rem 1rem; margin-bottom: .6rem;
  border-radius: 16px; background: var(--glas); border: 1px solid var(--rand); backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px); }
.hero-slank-titel { font-family: 'Sora', sans-serif; font-weight: 700; font-size: 1.05rem; color: #f8fafc; }
.hero-slank .logo { height: 1.6rem; width: 1.6rem; border-radius: 8px; }
.hero-slank-tekst { color: var(--dim); font-size: .85rem; }

/* Abonnementen */
.plannen { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 1rem; margin: 1rem 0; }
.plan { padding: 1.6rem; border-radius: 22px; background: var(--glas); border: 1px solid var(--rand); backdrop-filter: blur(16px); }
.plan-pro { border-color: rgba(56,189,248,.55); box-shadow: 0 20px 50px rgba(56,189,248,.18); }
.plan h3 { margin: 0 0 .4rem; }
.prijs { font-family: 'Sora', sans-serif; font-weight: 800; font-size: 2.3rem; color: #fff; margin-bottom: .8rem; }
.prijs small { font-size: .95rem; font-weight: 500; color: var(--dim); }
.plan ul { list-style: none; margin: 0; padding: 0; }
.plan li { position: relative; padding: .35rem 0 .35rem 1.4rem; color: #cbd5e1; line-height: 1.5; }
.plan li::before { content: ""; position: absolute; left: 0; top: .85rem; width: 8px; height: 8px; border-radius: 2px; background: linear-gradient(135deg, #38bdf8, #818cf8); }

/* Tabellen, schema's en code in antwoorden: duidelijk leesbaar */
[data-testid="stMarkdownContainer"] table { display: block; max-width: 100%; overflow-x: auto; border-collapse: separate; border-spacing: 0;
  margin: .7rem 0; background: #0f172a; border: 1px solid rgba(148,163,184,.35); border-radius: 12px; }
[data-testid="stMarkdownContainer"] th { background: #162033; color: #f8fafc; font-weight: 600; text-align: left; padding: .6rem .9rem;
  border-bottom: 1px solid rgba(148,163,184,.35); white-space: nowrap; }
[data-testid="stMarkdownContainer"] td { color: #e2e8f0; padding: .55rem .9rem; border-bottom: 1px solid rgba(148,163,184,.16); }
[data-testid="stMarkdownContainer"] tr:last-child td { border-bottom: none; }
[data-testid="stMarkdownContainer"] tbody tr:nth-child(even) td { background: rgba(255,255,255,.025); }
div[data-testid="stChatMessage"] pre, [data-testid="stMarkdownContainer"] pre { background: #0b1220 !important; border: 1px solid rgba(148,163,184,.35);
  border-radius: 12px; padding: 1rem; overflow: auto; }
[data-testid="stMarkdownContainer"] pre code { color: #e2e8f0; background: transparent !important; font-size: .9rem; line-height: 1.55; }
[data-testid="stMarkdownContainer"] :not(pre) > code { background: rgba(56,189,248,.14) !important; color: #7dd3fc !important;
  padding: .12rem .42rem; border-radius: 6px; font-size: .88em; }
[data-testid="stMarkdownContainer"] blockquote { border-left: 3px solid #38bdf8; background: rgba(56,189,248,.07); color: #cbd5e1;
  margin: .6rem 0; padding: .5rem 1rem; border-radius: 0 10px 10px 0; }
[data-testid="stMarkdownContainer"] strong { color: #f8fafc; }
[data-testid="stChatInput"] button { color: #0284c7 !important; background: transparent !important; }

/* Rustiger en netter */
.o1 { opacity: .16; } .o2 { opacity: .18; } .o3 { opacity: .10; } .aurora { opacity: .6; }
.hero-titel { filter: none; }
.kaart:hover { transform: translateY(-4px); }
.stButton > button { min-height: 2.7rem; font-size: .95rem; }
div[data-baseweb="select"] > div { min-height: 2.7rem; }
.nav-merk { padding-top: .35rem; }
.chip { font-size: .78rem; }
.sectiekop { font-size: 1.5rem; }
.stApp p, .stApp li { line-height: 1.65; }
div[data-testid="stChatMessage"] { gap: .9rem; }
[data-testid="stSpinner"] * { color: #94a3b8 !important; }
[data-testid="stDeployButton"], [data-testid="stAppDeployButton"], [data-testid="stMainMenu"] { display: none; }
* { scrollbar-width: thin; scrollbar-color: rgba(148,163,184,.35) transparent; }
::selection { background: rgba(56,189,248,.35); color: #ffffff; }

/* Denk-indicator: drie golvende puntjes */
.denken { display: flex; align-items: center; gap: 7px; height: 28px; padding: 4px 2px; }
.denken span { width: 10px; height: 10px; border-radius: 50%; background: linear-gradient(135deg, #38bdf8, #818cf8);
  animation: golf 1.2s ease-in-out infinite; }
.denken span:nth-child(2) { animation-delay: .15s; }
.denken span:nth-child(3) { animation-delay: .30s; }
@keyframes golf { 0%, 60%, 100% { transform: translateY(0); opacity: .5; } 30% { transform: translateY(-9px); opacity: 1; } }

.hero-merk { margin-top: .35rem; color: var(--dim); font-size: .95rem; font-weight: 500; }

[data-testid="stFeedback"] button { color: #94a3b8 !important; background: transparent !important; border: none !important; }
[data-testid="stFeedback"] button:hover { color: #38bdf8 !important; }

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
def _get(url, params=None, timeout=5):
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
        r = requests.post("https://html.duckduckgo.com/html/", data={"q": q}, headers=HEADERS, timeout=5)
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


def zoek_huggingface(q):
    try:
        r = _get("https://huggingface.co/api/models",
                 params={"search": q, "sort": "downloads", "direction": -1, "limit": 3})
        r.raise_for_status()
        resultaten = []
        for m in r.json():
            mid = m.get("id") or m.get("modelId")
            if not mid:
                continue
            tekst = f"{m.get('pipeline_tag') or 'model'}, {m.get('downloads', 0):,} downloads, {m.get('likes', 0)} likes"
            resultaten.append({"bron": "Hugging Face", "titel": mid, "tekst": tekst, "url": f"https://huggingface.co/{mid}"})
        return resultaten
    except Exception:
        return []


@st.cache_data(ttl=600, show_spinner=False)
def verzamel_bronnen(vraag):
    """Doorzoekt de 5 bronnen tegelijk; wacht maximaal 5 seconden en gebruikt wat er dan is."""
    q = zoekwoorden(vraag)
    taken = [
        lambda: zoek_google_nieuws(q),
        lambda: zoek_duckduckgo(q),
        lambda: zoek_wikipedia("nl", q),
        lambda: zoek_wikipedia("en", q),
        lambda: zoek_openalex(q),
    ]
    if ai_gerelateerd(vraag):
        taken.append(lambda: zoek_huggingface(q))
    pool = ThreadPoolExecutor(max_workers=6)
    futures = [pool.submit(taak) for taak in taken]
    klaar = {}
    try:
        for f in as_completed(futures, timeout=5):
            try:
                klaar[futures.index(f)] = f.result()
            except Exception:
                pass
    except Exception:
        pass
    pool.shutdown(wait=False)
    return [x for i in range(len(futures)) for x in klaar.get(i, [])]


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
            "bron": t("kb_naam"),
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
def bouw_berichten(prompt, historie, persoonlijkheid, bronnen, afbeeldingen=None):
    systeem = BASIS_PROMPT.format(taal=TAALNAMEN[st.session_state.get("taal", "nl")],
                                  datum=datetime.date.today().strftime("%d-%m-%Y"))
    systeem += "\n\n" + PERSOONLIJKHEDEN[persoonlijkheid]
    if bronnen:
        context = "\n".join(f"[{b['bron']}] {b['titel']}: {b['tekst']}" for b in bronnen)[:10000]
        systeem += "\n\nCurrent information from internet sources and the knowledge base (may be incomplete):\n" + context
    berichten = [{"role": "system", "content": systeem}]
    for m in historie[-8:]:
        berichten.append({"role": m["rol"], "content": m["tekst"]})
    if afbeeldingen:
        import base64

        inhoud = [{"type": "text", "text": prompt}] + [
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(b).decode()}}
            for b in afbeeldingen
        ]
        berichten.append({"role": "user", "content": inhoud})
    else:
        berichten.append({"role": "user", "content": prompt})
    return berichten


def _modellen_proberen(model):
    return [EIGEN_MODEL_NAAM] if EIGEN_ACTIEF else list(dict.fromkeys([model, "openai"]))


def _ai_verbinding(api_key):
    if EIGEN_ACTIEF:
        headers = {"Content-Type": "application/json"}
        if EIGEN_MODEL_SLEUTEL:
            headers["Authorization"] = f"Bearer {EIGEN_MODEL_SLEUTEL}"
        return EIGEN_MODEL_URL, headers
    if api_key:
        return POLLINATIONS_MET_SLEUTEL, {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}
    return POLLINATIONS_GRATIS, {"Content-Type": "application/json"}


def vraag_ai(berichten, model, api_key):
    url, headers = _ai_verbinding(api_key)
    fout = None
    for m in _modellen_proberen(model):
        try:
            r = requests.post(url, headers=headers, timeout=60,
                              json={"model": m, "messages": berichten, "temperature": 0.2})
            r.raise_for_status()
            tekst = r.json()["choices"][0]["message"]["content"]
            if tekst and tekst.strip():
                return tekst.strip()
            fout = RuntimeError("Leeg antwoord")
        except Exception as e:
            fout = e
    raise RuntimeError(f"AI-server niet bereikbaar: {fout}")


def vraag_ai_stream(berichten, model, api_key):
    """Geeft het antwoord woord voor woord terug zodra het binnenkomt."""
    url, headers = _ai_verbinding(api_key)
    for m in _modellen_proberen(model):
        gestart = False
        try:
            with requests.post(url, headers=headers, stream=True, timeout=(5, 60),
                               json={"model": m, "messages": berichten, "temperature": 0.2, "stream": True}) as r:
                r.raise_for_status()
                r.encoding = "utf-8"
                for regel in r.iter_lines(decode_unicode=True):
                    if not regel or not regel.startswith("data:"):
                        continue
                    data = regel[5:].strip()
                    if data == "[DONE]":
                        return
                    try:
                        delta = json.loads(data)["choices"][0].get("delta", {}).get("content")
                    except Exception:
                        continue
                    if delta:
                        gestart = True
                        yield delta
                if gestart:
                    return
        except Exception:
            if gestart:
                return
    raise RuntimeError("AI-server niet bereikbaar")


# ----------------------------------------------------------------------------
# AI-encyclopedie en vragen over NEXUS AI zelf
# ----------------------------------------------------------------------------
AI_KENNIS = [
    (["chatgpt", "gpt", "openai", "sora", "whisper", "dall"], "OpenAI (USA): makes ChatGPT and the GPT model family; also Sora (text-to-video), Whisper (open-source speech recognition) and DALL·E (image generation). Mostly closed models offered through apps and an API."),
    (["claude", "anthropic"], "Anthropic (USA): makes the Claude family of assistants and models, with a strong focus on AI safety. Closed models offered through apps and an API."),
    (["gemini", "gemma", "deepmind", "veo", "alphafold", "alphago", "google"], "Google / Google DeepMind (USA/UK): Gemini multimodal model family (closed), Gemma (smaller open-weights models), Veo (video generation), AlphaFold (protein structure prediction; Demis Hassabis and John Jumper shared the 2024 Nobel Prize in Chemistry for it with David Baker) and AlphaGo (beat Go champion Lee Sedol in 2016)."),
    (["llama", "meta"], "Meta (USA): the Llama family of open-weights language models, and the Meta AI assistant."),
    (["mistral", "mixtral", "le chat"], "Mistral AI (France): Mistral and Mixtral models (a mix of open-weight and commercial models) and the Le Chat assistant."),
    (["deepseek"], "DeepSeek (China): language models with open weights; its R1 reasoning model drew worldwide attention in January 2025."),
    (["qwen", "alibaba"], "Alibaba Cloud (China): the Qwen model family, many with open weights, including the coding-focused Qwen-Coder."),
    (["grok", "xai"], "xAI (USA): the Grok chatbot, integrated with the X platform."),
    (["copilot", "microsoft", "phi"], "Microsoft (USA): the Copilot assistant (built on models from OpenAI and others) and the small Phi language models."),
    (["perplexity"], "Perplexity (USA): an AI answer engine that searches the web and cites its sources."),
    (["kimi", "moonshot", "ernie", "baidu", "glm", "zhipu"], "Other Chinese AI labs: Moonshot AI (Kimi assistant), Baidu (ERNIE models and Ernie Bot) and Zhipu AI (GLM models)."),
    (["cohere", "command r"], "Cohere (Canada): Command language models aimed at business use."),
    (["stable diffusion", "stability", "midjourney"], "Stability AI (UK): Stable Diffusion, open image-generation models. Midjourney (USA): a closed image generator offered through its own service."),
    (["hugging face", "huggingface"], "Hugging Face (France/USA): a hub and community platform that hosts a very large number of open models and datasets."),
    (["falcon", "tii"], "Technology Innovation Institute (UAE): the Falcon family of open-weights language models."),
    (["nvidia", "nemotron"], "NVIDIA (USA): makes the GPUs and CUDA software that most large AI models are trained on, and also releases its own Nemotron models."),
    (["ibm", "granite", "watson"], "IBM (USA): Granite open models aimed at business use; earlier known for Watson."),
    (["apple intelligence", "apple", "siri"], "Apple (USA): Apple Intelligence, AI features built into its devices, plus the Siri voice assistant."),
    (["amazon", "nova", "bedrock", "alexa"], "Amazon (USA): Nova models, the Bedrock platform for building with many models, and the Alexa voice assistant."),
    (["yandex", "yandexgpt", "gigachat", "sber"], "Russia: Yandex (YandexGPT) and Sber (GigaChat) build Russian-language assistants and models."),
    (["naver", "hyperclova"], "Naver (South Korea): HyperCLOVA X language models."),
    (["databricks", "dbrx"], "Databricks (USA): the open DBRX language model and a data platform for building AI."),
    (["ai2", "allen institute", "olmo"], "Allen Institute for AI, Ai2 (USA): OLMo, fully open language models with open data and training code."),
    (["eleutherai", "pythia", "gpt-neo", "gpt-j"], "EleutherAI: a non-profit research collective behind open models such as GPT-Neo, GPT-J and Pythia."),
    (["runway", "pika", "luma", "kling", "kuaishou"], "AI video generators: Runway (USA), Pika (USA), Luma Dream Machine (USA) and Kling by Kuaishou (China)."),
    (["elevenlabs", "suno", "udio", "mureka"], "AI audio: ElevenLabs (realistic synthetic voices), and the music-generation services Suno, Udio and Mureka."),
    (["cursor", "anysphere", "replit", "tabnine"], "AI coding tools: Cursor by Anysphere (AI code editor), Replit (online coding with AI) and Tabnine (code completion)."),
    (["deepl"], "DeepL (Germany): AI-powered translation service."),
    (["waymo", "tesla", "autopilot"], "Self-driving: Waymo (Alphabet) operates robotaxi services; Tesla offers Autopilot and Full Self-Driving driver-assistance software."),
    (["pollinations"], "Pollinations: an open-source platform that gives access to several AI models through one API; it is the engine NEXUS AI uses."),
]
AI_ALGEMEEN = re.compile(
    r"\b(ai|ia|ki|llm|llms|chatbot|chatbots)\b|artificial intelligence|kunstmatige intelligentie|intelligence artificielle|"
    r"k\u00fcnstliche intelligenz|inteligencia artificial|taalmodel|language model|sprachmodell|mod\u00e8le de langage|modelo de lenguaje"
)


def ai_kennis(vraag):
    """Levert encyclopedie-informatie over AI-modellen en -bedrijven die bij de vraag passen."""
    v = vraag.lower()
    alles = bool(AI_ALGEMEEN.search(v))
    gevonden = [
        tekst for sleutels, tekst in AI_KENNIS
        if alles or any(re.search(r"\b" + re.escape(k) + r"\b", v) for k in sleutels)
    ]
    if gevonden:
        gevonden.append("Version numbers and releases change quickly; rely on the live sources for the newest versions.")
    return [{"bron": t("ai_enc"), "titel": t("ai_enc"), "tekst": x, "url": ""} for x in gevonden]


AI_NAMEN = ["chatgpt", "gpt", "claude", "gemini", "llama", "mistral", "deepseek", "qwen", "grok", "copilot",
            "openai", "anthropic", "midjourney", "stable diffusion", "hugging face", "huggingface"]


def ai_gerelateerd(vraag):
    v = vraag.lower()
    return bool(AI_ALGEMEEN.search(v)) or any(re.search(r"\b" + re.escape(k) + r"\b", v) for k in AI_NAMEN)


ZELFVRAGEN = re.compile(
    r"wie ben (je|jij|u)\b|wat ben (je|jij|u)\b|wat kun(t)? (je|jij|u)\b|wat kan (je|jij)\b|wie heeft (je|jou) gemaakt|"
    r"hoe heet (je|jij)|welk model ben|welke ai ben|"
    r"who are you|what are you|what can you do|who (made|created|built) you|what is your name|what model are you|which model are you|"
    r"qui (es|êtes)[- ](tu|vous)|qu.es-tu|que peux-tu faire|qui t.a (créé|cree)|comment t.appelles-tu|"
    r"wer bist du|wer sind sie|was bist du|was kannst du|wer hat dich|wie hei\u00dft du|welches modell bist du|"
    r"qui\u00e9n eres|quien eres|qu\u00e9 eres|que eres|qu\u00e9 puedes hacer|que puedes hacer|qui\u00e9n te cre|quien te cre|c\u00f3mo te llamas"
)


def is_zelfvraag(prompt):
    p = prompt.lower().strip()
    return len(p.split()) <= 9 and bool(ZELFVRAGEN.search(p))


def lees_invoer(invoer):
    """Haalt tekst en bijgevoegde bestanden uit de waarde van de chatbalk."""
    if invoer is None:
        return "", []
    if isinstance(invoer, str):
        return invoer.strip(), []
    tekst = getattr(invoer, "text", None)
    bestanden = getattr(invoer, "files", None)
    if isinstance(invoer, dict):
        tekst = invoer.get("text", tekst)
        bestanden = invoer.get("files", bestanden)
    return (tekst or "").strip(), list(bestanden or [])[:3]


def verwerk_afbeeldingen(bestanden):
    """Verkleint afbeeldingen (max. 1024 px) en zet ze om naar JPEG-bytes."""
    import io

    uit = []
    for f in bestanden[:3]:
        try:
            from PIL import Image as _Img

            img = _Img.open(io.BytesIO(f.getvalue())).convert("RGB")
            img.thumbnail((1024, 1024))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=85)
            uit.append(buf.getvalue())
        except Exception:
            continue
    return uit


def met_denk(generator, plek):
    """Laat de denk-puntjes staan tot het eerste stukje antwoord binnenkomt."""
    eerste = True
    for stuk in generator:
        if eerste:
            plek.empty()
            eerste = False
        yield stuk


def bronnen_markdown(bronnen):
    if not bronnen:
        return t("geen_bronnen")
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
        return False, t("err_naam")
    if len(wachtwoord) < 6:
        return False, t("err_ww")
    gebruikers = laad_gebruikers()
    if naam in gebruikers:
        return False, t("err_bezet")
    zout = os.urandom(16).hex()
    gebruikers[naam] = {"zout": zout, "hash": _hash(wachtwoord, zout), "aangemaakt": datetime.date.today().isoformat()}
    try:
        with open(GEBRUIKERS_PAD, "w", encoding="utf-8") as f:
            json.dump(gebruikers, f, indent=2)
    except Exception:
        return False, t("err_opslag")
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


def verwijder_account(naam):
    gebruikers = laad_gebruikers()
    gebruikers.pop(naam, None)
    try:
        with open(GEBRUIKERS_PAD, "w", encoding="utf-8") as f:
            json.dump(gebruikers, f, indent=2)
    except Exception:
        return False
    try:
        os.remove(kennisbank_pad())
    except Exception:
        pass
    return True


# ----------------------------------------------------------------------------
# Navigatie en taalkeuze
# ----------------------------------------------------------------------------
if "pagina" not in st.session_state:
    st.session_state.pagina = "home"
if "gebruiker" not in st.session_state:
    st.session_state.gebruiker = None
if "taal" not in st.session_state:
    st.session_state.taal = "nl"


def ga_naar(pagina):
    st.session_state.pagina = pagina


def uitloggen():
    st.session_state.gebruiker = None
    st.session_state.berichten = []
    st.session_state.pagina = "home"


huidig = st.session_state.pagina
nav = st.columns([2.2, 1, 1, 1, 1.1, 1.9, 1.5])
with nav[0]:
    st.markdown(f'<div class="nav-merk">{logo_img()} NEXUS AI</div>', unsafe_allow_html=True)
for kol, sleutel in zip(nav[1:4], ["home", "over", "chat"]):
    with kol:
        st.button(t("nav_" + sleutel), key=f"nav_{sleutel}", on_click=ga_naar, args=(sleutel,),
                  type="primary" if huidig == sleutel else "secondary")
with nav[4]:
    st.button(t("nav_pro"), key="nav_pro", on_click=ga_naar, args=("pro",),
              type="primary" if huidig == "pro" else "secondary")
with nav[5]:
    if st.session_state.gebruiker:
        st.button(f"{st.session_state.gebruiker} · {t('nav_uit')}", key="nav_uit", on_click=uitloggen)
    else:
        st.button(t("nav_login"), key="nav_in", on_click=ga_naar, args=("login",),
                  type="primary" if huidig == "login" else "secondary")
with nav[6]:
    st.selectbox("Language", list(TALEN), format_func=lambda c: TALEN[c],
                 key="taal", label_visibility="collapsed")


# ----------------------------------------------------------------------------
# Pagina's: Home, Over ons, Inloggen
# ----------------------------------------------------------------------------
def kaarten(items):
    return '<div class="raster">' + "".join(
        f'<div class="kaart" style="--i:{i}"><span class="accent"></span><h3>{ti}</h3><p>{p}</p></div>'
        for i, (ic, ti, p) in enumerate(items)
    ) + "</div>"


def stappen():
    return '<div class="stappen">' + "".join(
        f'<div class="stap" style="--i:{i}" data-nr="{i + 1}"><h4>{t(f"s{i + 1}t")}</h4><p>{t(f"s{i + 1}d")}</p></div>'
        for i in range(4)
    ) + "</div>"


def kop(titel, tekst=""):
    return f'<h2 class="sectiekop">{titel}</h2>' + (f'<p class="sectietekst">{tekst}</p>' if tekst else "")


BRONNEN = ["Google News", "DuckDuckGo", "Wikipedia NL", "Wikipedia EN", "OpenAlex"]


def pagina_home():
    st.markdown(
        '<div class="hero-card"><div class="hero-inhoud"><h1 class="hero-titel">NEXUS AI</h1>'
        f'<div class="hero-merk">{t("van_zestra")}</div>'
        '<div class="wissel">' + "".join(f"<span>{t(k)}</span>" for k in ("w1", "w2", "w3", "w4")) + "</div>"
        f'<p class="hero-tekst">{t("hero_tekst")}</p></div></div>',
        unsafe_allow_html=True,
    )
    c1, c2, c3 = st.columns(3)
    c1.button(t("cta_chat"), key="cta_chat", on_click=ga_naar, args=("chat",), type="primary")
    if st.session_state.gebruiker:
        c2.button(t("cta_over"), key="cta_over", on_click=ga_naar, args=("over",))
    else:
        c2.button(t("cta_login"), key="cta_login", on_click=ga_naar, args=("login",))
        c3.button(t("cta_over"), key="cta_over", on_click=ga_naar, args=("over",))
    n_modellen = len(laad_modellen(False))
    st.markdown(
        f"<style>.tm{{--n:{n_modellen}}} .tm::before{{animation-name:telmodel}} "
        f"@keyframes telmodel{{from{{--n:0}}to{{--n:{n_modellen}}}}}</style>"
        '<div class="stats">'
        f'<div class="stat"><div class="getal t5"></div><small>{t("st1")}</small></div>'
        f'<div class="stat"><div class="getal tm"></div><small>{t("st2_een") if n_modellen == 1 else t("st2")}</small></div>'
        f'<div class="stat"><div class="getal t3"></div><small>{t("st3")}</small></div>'
        f'<div class="stat"><div class="getal-vast">1M+</div><small>{t("st4")}</small></div>'
        "</div>"
        '<div class="band"><div class="spoor">'
        + "".join(f'<span class="chip">{x}</span>' for x in BRONNEN * 4)
        + "</div></div>"
        + kop(t("h_alles"))
        + kaarten([
            ("", t("f1t"), t("f1d")), ("", t("f2t"), t("f2d")), ("", t("kb_naam"), t("f3d")),
            ("", t("f4t"), t("f4d")), ("", t("f5t"), t("f5d")), ("", t("f6t"), t("f6d")),
        ])
        + kop(t("h_zo"))
        + stappen(),
        unsafe_allow_html=True,
    )
    st.button(t("cta_onder"), key="cta_onder", on_click=ga_naar, args=("chat",), type="primary")


def pagina_over():
    st.markdown(
        f'<div class="hero-card"><div class="hero-inhoud"><h1 class="hero-titel">{t("o_titel")}</h1>'
        f'<p class="hero-tekst">{t("o_sub")}</p></div></div>'
        + kop(t("o_h0"), t("o_t0"))
        + kop(t("o_h1"), t("o_t1"))
        + kop(t("o_h2"))
        + kaarten([
            ("", "Google News", t("b1d")), ("", "DuckDuckGo", t("b2d")), ("", "Wikipedia NL", t("b3d")),
            ("", "Wikipedia EN", t("b4d")), ("", "OpenAlex", t("b5d")), ("", t("kb_naam"), t("b6d")),
            ("", "Hugging Face", t("b7d")), ("", t("ai_enc"), t("b8d")),
        ])
        + kop(t("o_h3"))
        + stappen()
        + kop(t("o_h4"), t("o_t4"))
        + kaarten([
            ("", t("p1t"), t("p1d")), ("", t("p2t"), t("p2d")),
            ("", t("p3t"), t("p3d")), ("", t("kb_naam"), t("p4d")),
        ])
        + kop(t("o_h5"), t("o_t5")),
        unsafe_allow_html=True,
    )
    st.markdown("### " + t("faq_h"))
    for i in range(1, 5):
        with st.expander(t(f"q{i}")):
            st.write(t(f"a{i}"))
    c1, c2 = st.columns(2)
    c1.button(t("cta_chat"), key="over_chat", on_click=ga_naar, args=("chat",), type="primary")
    if not st.session_state.gebruiker:
        c2.button(t("nav_login"), key="over_login", on_click=ga_naar, args=("login",))


def pagina_login():
    if st.session_state.gebruiker:
        st.success(t("l_ingelogd", naam=st.session_state.gebruiker))
        st.button(t("l_naar_chat"), key="login_chat", on_click=ga_naar, args=("chat",), type="primary")
        return
    _, midden, _ = st.columns([1, 1.6, 1])
    with midden:
        st.markdown(kop(t("l_titel"), t("l_sub")), unsafe_allow_html=True)
        tab_in, tab_nieuw = st.tabs([t("tab_in"), t("tab_nieuw")])
        with tab_in:
            with st.form("login_form"):
                naam = st.text_input(t("f_naam"))
                ww = st.text_input(t("f_ww"), type="password")
                if st.form_submit_button(t("tab_in")):
                    if login_geblokkeerd(naam):
                        st.error(t("f_geblokkeerd"))
                    elif controleer_login(naam, ww):
                        login_geslaagd(naam)
                        log_in(naam.strip().lower())
                        st.rerun()
                    else:
                        login_mislukt(naam)
                        st.error(t("f_fout"))
        with tab_nieuw:
            with st.form("registreer_form"):
                nieuwe_naam = st.text_input(t("f_kies_naam"))
                ww1 = st.text_input(t("f_kies_ww"), type="password")
                ww2 = st.text_input(t("f_herhaal"), type="password")
                if st.form_submit_button(t("tab_nieuw")):
                    if ww1 != ww2:
                        st.error(t("f_ongelijk"))
                    else:
                        gelukt, resultaat = maak_account(nieuwe_naam, ww1)
                        if gelukt:
                            log_in(resultaat)
                            st.rerun()
                        else:
                            st.error(resultaat)
        st.button(t("gast"), key="gast", on_click=ga_naar, args=("chat",))


JURIDISCH = {
    "privacy": {
        "nl": ("Privacyverklaring", [
            ("Welke gegevens verwerken we", "Je vragen en je recente chatgeschiedenis, om een antwoord te kunnen geven. Geüploade afbeeldingen en documenten (NEXUS Pro) worden alleen tijdelijk in het geheugen gebruikt om te antwoorden en door ons niet bewaard. Je chat blijft in je browsersessie en wordt niet in een database van ons bewaard. Bij een account bewaren we je gebruikersnaam en een versleutelde hash van je wachtwoord (nooit het wachtwoord zelf), plus de onderwerpen die je in je kennisbank opslaat. Technische gegevens zoals je IP-adres worden verwerkt door de hostingdienst en door de diensten hieronder."),
            ("Met wie delen we gegevens", "Om te kunnen antwoorden deelt NEXUS AI gegevens met derde partijen: de AI-dienst Pollinations (je vraag, recente chatgeschiedenis, geüploade afbeeldingen en documenten) en de zoekbronnen Google Nieuws, DuckDuckGo, Wikipedia (Wikimedia), OpenAlex en Hugging Face (kernwoorden uit je vraag). Sommige van deze partijen zitten buiten de Europese Unie. Voer daarom geen gevoelige of vertrouwelijke gegevens in."),
            ("Waarom en hoe lang", "We gebruiken je gegevens alleen om de dienst te leveren. Een chat verdwijnt zodra je de pagina vernieuwt of de chat wist. Je account en kennisbank blijven bewaard tot je je account verwijdert; dat kun je zelf doen in de zijbalk. Voor veiligheid en kwaliteit houden we een logboek bij met tijdstip, gebruikersnaam (of gast), gebruikt model, de getoonde bronnen, de lengte van vraag en antwoord en een afgeleide code (hash) van beide. De tekst zelf staat daar niet in. Het logboek wordt na {dagen} dagen gewist."),
            ("Je rechten", "Je hebt recht op inzage, correctie en verwijdering van je gegevens, op beperking van de verwerking en bezwaar, en je mag een klacht indienen bij de Autoriteit Persoonsgegevens. Neem hiervoor contact op met de beheerder van deze dienst."),
            ("Cookies", "NEXUS AI zelf plaatst geen advertentie- of trackingcookies. De hostingdienst kan technisch noodzakelijke cookies of opslag gebruiken om de pagina te laten werken."),
        ]),
        "en": ("Privacy policy", [
            ("What data we process", "Your questions and recent chat history, in order to give an answer. Uploaded images and documents (NEXUS Pro) are only held temporarily in memory to answer and are not stored by us. Your chat stays in your browser session and is not stored in a database of ours. With an account we store your username and an encrypted hash of your password (never the password itself), plus the topics you save to your knowledge base. Technical data such as your IP address is processed by the hosting provider and by the services listed below."),
            ("Who we share data with", "To answer, NEXUS AI shares data with third parties: the AI service Pollinations (your question, recent chat history, uploaded images and documents) and the search sources Google News, DuckDuckGo, Wikipedia (Wikimedia), OpenAlex and Hugging Face (keywords from your question). Some of these parties are located outside the European Union. Do not enter sensitive or confidential information."),
            ("Why and how long", "We use your data only to provide the service. A chat disappears as soon as you refresh the page or clear the chat. Your account and knowledge base are kept until you delete your account, which you can do yourself in the sidebar. For security and quality we keep a log with the time, username (or guest), model used, the sources shown, the length of question and answer, and a derived code (hash) of both. The text itself is not in it. The log is deleted after {dagen} days."),
            ("Your rights", "You have the right to access, correct and delete your data, to restrict processing and to object, and you may lodge a complaint with your data protection authority. Contact the operator of this service for any request."),
            ("Cookies", "NEXUS AI itself places no advertising or tracking cookies. The hosting provider may use technically necessary cookies or storage to make the page work."),
        ]),
    },
    "voorwaarden": {
        "nl": ("Gebruiksvoorwaarden", [
            ("De dienst", "NEXUS AI is een AI-assistent die informatie opzoekt en antwoorden schrijft. De dienst is bedoeld als hulpmiddel en informatiebron."),
            ("Geen professioneel advies", "Antwoorden zijn geen medisch, juridisch, financieel of ander professioneel advies. Raadpleeg bij belangrijke beslissingen een deskundige."),
            ("AI kan fouten maken", "Antwoorden worden door AI gegenereerd en kunnen onjuist of onvolledig zijn. Controleer belangrijke informatie via de getoonde bronnen."),
            ("Toegestaan gebruik", "Gebruik de dienst niet voor onwettige doeleinden, niet om anderen te schaden en niet op een manier die de dienst overbelast of verstoort."),
            ("Bronnen van derden", "Zoekresultaten komen van derden en blijven eigendom van de bronhouders. Wikipedia-teksten vallen onder hun eigen licentie (CC BY-SA); de bijbehorende links staan onder elk antwoord."),
            ("Beschikbaarheid en aansprakelijkheid", "De dienst wordt geleverd zoals hij is, zonder garantie op beschikbaarheid of juistheid. Voor zover de wet het toestaat is de beheerder niet aansprakelijk voor schade door het gebruik van de dienst."),
            ("Wijzigingen", "Deze voorwaarden kunnen worden aangepast. De actuele versie staat op deze pagina."),
        ]),
        "en": ("Terms of use", [
            ("The service", "NEXUS AI is an AI assistant that looks up information and writes answers. The service is intended as a tool and a source of information."),
            ("No professional advice", "Answers are not medical, legal, financial or other professional advice. Consult an expert for important decisions."),
            ("AI can make mistakes", "Answers are generated by AI and may be incorrect or incomplete. Check important information with the sources shown."),
            ("Acceptable use", "Do not use the service for unlawful purposes, to harm others, or in a way that overloads or disrupts the service."),
            ("Third-party sources", "Search results come from third parties and remain the property of their owners. Wikipedia text is covered by its own license (CC BY-SA); the related links appear under each answer."),
            ("Availability and liability", "The service is provided as is, without any guarantee of availability or accuracy. To the extent permitted by law, the operator is not liable for damage resulting from use of the service."),
            ("Changes", "These terms may be updated. The current version is on this page."),
        ]),
    },
}


def voet():
    st.divider()
    c1, c2, c3 = st.columns([1.2, 1.2, 3])
    c1.button(t("voet_privacy"), key="vt_privacy", on_click=ga_naar, args=("privacy",))
    c2.button(t("voet_terms"), key="vt_terms", on_click=ga_naar, args=("voorwaarden",))
    if is_beheerder():
        c3.button("Beheer", key="vt_beheer", on_click=ga_naar, args=("beheer",))
    st.caption(f"© {datetime.date.today().year} Zestra Studios")


def pagina_juridisch(soort):
    taal = st.session_state.taal
    versies = JURIDISCH[soort]
    if taal not in versies:
        st.info(t("jur_noot"))
    titel, secties = versies.get(taal, versies["en"])
    st.markdown(
        f'<div class="hero-card"><div class="hero-inhoud"><h1 class="hero-titel" '
        f'style="font-size:clamp(2rem,5vw,3rem)">{titel}</h1></div></div>',
        unsafe_allow_html=True,
    )
    gegevens = [x for x in (EXPLOITANT_NAAM, EXPLOITANT_ADRES, f"KvK {KVK_NUMMER}" if KVK_NUMMER else "", CONTACT_EMAIL) if x]
    if gegevens:
        st.markdown("### " + ("Wie wij zijn" if taal == "nl" else "Who we are"))
        st.write("  \n".join(gegevens))
    for kop_, tekst in secties:
        st.markdown(f"### {kop_}")
        tekst = tekst.replace("{dagen}", str(AUDIT_BEWAARDAGEN))
        st.write(tekst.replace("Pollinations", "Zestra Studios") if EIGEN_ACTIEF else tekst)
    st.button(t("nav_home"), key="jur_terug", on_click=ga_naar, args=("home",))


GEBRUIK_PAD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gebruik.json")


def is_pro():
    return st.session_state.get("gebruiker") in PRO_GEBRUIKERS


def _gebruik_laden():
    try:
        with open(GEBRUIK_PAD, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def gebruikt_vandaag():
    vandaag = datetime.date.today().isoformat()
    naam = st.session_state.get("gebruiker")
    gegevens = _gebruik_laden().get(naam, {}) if naam else st.session_state.get("gast_gebruik", {})
    return gegevens.get("n", 0) if gegevens.get("datum") == vandaag else 0


def tel_gebruik():
    vandaag = datetime.date.today().isoformat()
    nieuw = {"datum": vandaag, "n": gebruikt_vandaag() + 1}
    naam = st.session_state.get("gebruiker")
    if naam:
        data = _gebruik_laden()
        data[naam] = nieuw
        try:
            with open(GEBRUIK_PAD, "w", encoding="utf-8") as f:
                json.dump(data, f)
        except Exception:
            pass
    else:
        st.session_state["gast_gebruik"] = nieuw


def lees_document(doc):
    try:
        if doc.name.lower().endswith(".pdf"):
            try:
                from pypdf import PdfReader
            except Exception:
                st.warning(t("pro_pdf_mis"))
                return ""
            tekst = "\n".join((p.extract_text() or "") for p in PdfReader(doc).pages)
        else:
            tekst = doc.getvalue().decode("utf-8", errors="ignore")
        return tekst.strip()[:20000]
    except Exception:
        return ""


AUDIT_PAD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "auditlog.jsonl")
LOGIN_PAD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "login_pogingen.json")
LOGIN_MAX = 5
LOGIN_BLOKKADE_SEC = 15 * 60


def _hash_tekst(tekst):
    return hashlib.sha256((tekst or "").encode("utf-8")).hexdigest()[:16]


def audit_opschonen():
    grens = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=AUDIT_BEWAARDAGEN)
    try:
        with open(AUDIT_PAD, "r", encoding="utf-8") as f:
            regels = f.read().splitlines()
        behouden = []
        for r in regels:
            try:
                if datetime.datetime.fromisoformat(json.loads(r)["tijd"]) >= grens:
                    behouden.append(r)
            except Exception:
                continue
        with open(AUDIT_PAD, "w", encoding="utf-8") as f:
            f.write("\n".join(behouden) + ("\n" if behouden else ""))
    except Exception:
        pass


def audit_schrijf(gebeurtenis, **velden):
    """Schrijft een regel in het logboek (zonder de tekst van vraag of antwoord)."""
    regel = {
        "tijd": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "gebeurtenis": gebeurtenis,
        "gebruiker": st.session_state.get("gebruiker") or "gast",
        **velden,
    }
    try:
        with open(AUDIT_PAD, "a", encoding="utf-8") as f:
            f.write(json.dumps(regel, ensure_ascii=False) + "\n")
        if random.random() < 0.02:
            audit_opschonen()
    except Exception:
        pass


def audit_antwoord(prompt, nieuw, model, img_data, limiet_nu):
    if limiet_nu:
        soort = "limiet"
    elif is_zelfvraag(prompt):
        soort = "zelf"
    elif nieuw["tekst"].startswith((t("fb_met"), t("fb_zonder"))):
        soort = "fallback"
    else:
        soort = "ai"
    audit_schrijf(
        "antwoord", soort=soort, model=model, taal=st.session_state.get("taal", "nl"),
        bronnen=[{"bron": b.get("bron", ""), "titel": b.get("titel", "")[:120], "url": b.get("url", "")}
                 for b in nieuw.get("bronnen", [])],
        vraag_tekens=len(prompt), antwoord_tekens=len(nieuw["tekst"]), afbeeldingen=len(img_data),
        vraag_hash=_hash_tekst(prompt), antwoord_hash=_hash_tekst(nieuw["tekst"]),
    )


def log_feedback(idx):
    waarde = st.session_state.get(f"fb_{idx}")
    try:
        tekst = st.session_state.berichten[idx]["tekst"]
    except Exception:
        return
    if waarde in (0, 1):
        audit_schrijf("feedback", waardering="positief" if waarde == 1 else "negatief", antwoord_hash=_hash_tekst(tekst))


def audit_lezen():
    uit = []
    try:
        with open(AUDIT_PAD, "r", encoding="utf-8") as f:
            for r in f:
                try:
                    uit.append(json.loads(r))
                except Exception:
                    continue
    except Exception:
        pass
    return uit


def gemarkeerd(tekst, model):
    """Voegt een machineleesbare AI-markering toe aan een gedownload antwoord."""
    nu = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    return (f"---\nai_gegenereerd: true\ngenerator: NEXUS AI (Zestra Studios)\nmodel: {model}\n"
            f"gegenereerd_op: {nu}\n---\n\n{tekst}\n\n*Deze tekst is door AI gegenereerd.*\n")


def _login_data():
    try:
        with open(LOGIN_PAD, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _login_opslaan(data):
    try:
        with open(LOGIN_PAD, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception:
        pass


def login_geblokkeerd(naam):
    nu = time.time()
    recent = [x for x in _login_data().get(naam.strip().lower(), []) if x > nu - LOGIN_BLOKKADE_SEC]
    return len(recent) >= LOGIN_MAX


def login_mislukt(naam):
    nu = time.time()
    data = _login_data()
    sleutel = naam.strip().lower()
    data[sleutel] = [x for x in data.get(sleutel, []) if x > nu - LOGIN_BLOKKADE_SEC] + [nu]
    _login_opslaan(data)


def login_geslaagd(naam):
    data = _login_data()
    if data.pop(naam.strip().lower(), None) is not None:
        _login_opslaan(data)


def is_beheerder():
    return st.session_state.get("gebruiker") in BEHEERDERS


def pagina_beheer():
    if not is_beheerder():
        st.error("Geen toegang.")
        return
    regels = audit_lezen()
    antwoorden = [r for r in regels if r.get("gebeurtenis") == "antwoord"]
    waarderingen = [r for r in regels if r.get("gebeurtenis") == "feedback"]
    nu = datetime.datetime.now(datetime.timezone.utc)

    def sinds(dagen):
        return [r for r in antwoorden if datetime.datetime.fromisoformat(r["tijd"]) >= nu - datetime.timedelta(days=dagen)]

    st.markdown('<div class="hero-card"><div class="hero-inhoud"><h1 class="hero-titel" '
                'style="font-size:clamp(2rem,5vw,3rem)">Beheer</h1></div></div>', unsafe_allow_html=True)
    k = st.columns(4)
    k[0].metric("Antwoorden, 24 uur", len(sinds(1)))
    k[1].metric("Antwoorden, 7 dagen", len(sinds(7)))
    k[2].metric("Terugval op bronnen", sum(1 for r in antwoorden if r.get("soort") == "fallback"))
    pos = sum(1 for r in waarderingen if r.get("waardering") == "positief")
    k[3].metric("Waardering (goed / slecht)", f"{pos} / {len(waarderingen) - pos}")

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("### Per soort antwoord")
        st.dataframe(collections.Counter(r.get("soort", "?") for r in antwoorden), width="stretch")
        st.markdown("### Per model")
        st.dataframe(collections.Counter(r.get("model", "?") for r in antwoorden), width="stretch")
    with c2:
        st.markdown("### Meest actieve gebruikers")
        st.dataframe(dict(collections.Counter(r.get("gebruiker", "?") for r in antwoorden).most_common(10)), width="stretch")
        st.markdown("### Per taal")
        st.dataframe(collections.Counter(r.get("taal", "?") for r in antwoorden), width="stretch")

    st.markdown("### Laatste 50 antwoorden")
    laatste = [
        {"tijd": r.get("tijd"), "gebruiker": r.get("gebruiker"), "soort": r.get("soort"), "model": r.get("model"),
         "bronnen": len(r.get("bronnen", [])), "vraag_tekens": r.get("vraag_tekens"), "antwoord_tekens": r.get("antwoord_tekens")}
        for r in antwoorden[-50:][::-1]
    ]
    st.dataframe(laatste, width="stretch")

    import io

    buf = io.StringIO()
    schrijver = csv.writer(buf)
    schrijver.writerow(["tijd", "gebeurtenis", "gebruiker", "soort", "model", "taal", "bronnen", "vraag_tekens", "antwoord_tekens", "vraag_hash", "antwoord_hash"])
    for r in regels:
        schrijver.writerow([r.get("tijd"), r.get("gebeurtenis"), r.get("gebruiker"), r.get("soort", ""), r.get("model", ""), r.get("taal", ""),
                            len(r.get("bronnen", [])), r.get("vraag_tekens", ""), r.get("antwoord_tekens", ""), r.get("vraag_hash", ""), r.get("antwoord_hash", "")])
    d1, d2 = st.columns(2)
    d1.download_button("Logboek downloaden (CSV)", buf.getvalue(), file_name="nexus-ai-logboek.csv", mime="text/csv")
    d2.download_button("Logboek downloaden (JSONL)", "\n".join(json.dumps(r, ensure_ascii=False) for r in regels),
                       file_name="nexus-ai-logboek.jsonl", mime="application/jsonl")
    st.caption(f"Het logboek bevat geen tekst van vragen of antwoorden en wordt na {AUDIT_BEWAARDAGEN} dagen gewist. "
               "Op Streamlit Cloud kan het bij een herstart verdwijnen.")


def pagina_pro():
    def lijst(sleutels):
        return "<ul>" + "".join(f"<li>{t(k, n=DAGLIMIET)}</li>" for k in sleutels) + "</ul>"

    st.markdown(
        f'<div class="hero-card"><div class="hero-inhoud"><h1 class="hero-titel">{t("pro_titel")}</h1>'
        f'<p class="hero-tekst">{t("pro_sub")}</p></div></div>'
        '<div class="plannen">'
        f'<div class="plan"><h3>{t("plan_gratis")}</h3><div class="prijs">€ 0</div>'
        + lijst(["pf1", "pf2", "pf3", "pf4"])
        + '</div><div class="plan plan-pro">'
        f'<h3>NEXUS Pro</h3><div class="prijs">{PRO_PRIJS} <small>{t("per_maand")}</small></div>'
        + lijst(["pp1", "pp2", "pp3", "pp4"])
        + "</div></div>",
        unsafe_allow_html=True,
    )
    if is_pro():
        st.success(t("pro_actief"))
    elif CONTACT_EMAIL:
        st.link_button(t("pro_cta"), f"mailto:{CONTACT_EMAIL}?subject=NEXUS%20Pro")
    st.caption(t("pro_geen_betaling"))
    st.button(t("nav_chat"), key="pro_chat", on_click=ga_naar, args=("chat",), type="primary")


if huidig == "home":
    pagina_home()
    voet()
    st.stop()
elif huidig == "over":
    pagina_over()
    voet()
    st.stop()
elif huidig == "login":
    pagina_login()
    voet()
    st.stop()
elif huidig == "beheer":
    pagina_beheer()
    voet()
    st.stop()
elif huidig == "pro":
    pagina_pro()
    voet()
    st.stop()
elif huidig in ("privacy", "voorwaarden"):
    pagina_juridisch(huidig)
    st.stop()

if "berichten" not in st.session_state:
    st.session_state.berichten = []

# ----------------------------------------------------------------------------
# Zijbalk
# ----------------------------------------------------------------------------
with st.sidebar:
    st.markdown(f'<div class="zijbalk-titel">{logo_img()} NEXUS AI</div>', unsafe_allow_html=True)
    st.caption(t("sb_caption"))
    if st.session_state.gebruiker:
        st.success(t("sb_ingelogd", naam=st.session_state.gebruiker))
    else:
        st.caption(t("sb_gast"))
        st.button(t("nav_login"), key="zijbalk_login", on_click=ga_naar, args=("login",))

    if not is_pro():
        st.caption(t("limiet_stand", n=max(0, DAGLIMIET - gebruikt_vandaag())))
        st.button(t("nav_pro"), key="zb_pro", on_click=ga_naar, args=("pro",))

    if is_beheerder():
        st.button("Beheer", key="zb_beheer", on_click=ga_naar, args=("beheer",))

    persoonlijkheid = st.selectbox(t("sb_pers"), list(PERSOONLIJKHEDEN.keys()),
                                   format_func=lambda k: t("pers_" + k), key="sel_pers")
    modellen = laad_modellen(bool(st.session_state.get("sel_sleutel", "").strip()))
    if not is_pro():
        modellen = modellen[:3]
    model = st.selectbox(t("sb_model"), modellen, key="sel_model")
    api_key = "" if EIGEN_ACTIEF else st.text_input(t("sb_sleutel"), type="password", placeholder="sk_...",
                            help=t("sb_sleutel_help"), key="sel_sleutel").strip()
    doc_tekst, doc_naam = "", ""
    if is_pro():
        doc = st.file_uploader(t("pro_upload"), type=["txt", "md", "pdf"], key="sel_doc")
        if doc is not None:
            doc_naam, doc_tekst = doc.name, lees_document(doc)

    st.divider()
    st.markdown("#### " + t("sb_geheugen"))
    onderwerp = st.text_input(t("sb_onderwerp"), placeholder=t("sb_ph"), key="sel_onderwerp")
    if st.button(t("sb_opslaan")):
        if onderwerp.strip():
            with st.spinner(t("sb_spin")):
                gelukt = onderzoek_en_bewaar(onderwerp)
            if gelukt:
                st.success(t("sb_gelukt", onderwerp=onderwerp.strip()))
            else:
                st.warning(t("sb_mislukt"))
        else:
            st.info(t("sb_leeg"))

    kennisbank = laad_kennisbank()
    with st.expander(t("sb_lijst", n=len(kennisbank))):
        if not kennisbank:
            st.caption(t("sb_niets"))
        for item in kennisbank:
            st.markdown(f"**{item.get('onderwerp', '?')}**")
            st.caption(f"{item.get('datum', '')} — {_kort(item.get('samenvatting', ''), 160)}")

    st.divider()
    if st.button(t("sb_wis")):
        st.session_state.berichten = []
        st.rerun()
    if is_pro():
        laatste = next((m["tekst"] for m in reversed(st.session_state.berichten) if m["rol"] == "assistant"), "")
        if laatste:
            st.download_button(t("pro_download"), data=gemarkeerd(laatste, model), file_name="nexus-ai-antwoord.md", mime="text/markdown")
    if st.session_state.gebruiker:
        with st.expander(t("acc_titel")):
            akkoord = st.checkbox(t("acc_bevestig"), key="acc_ok")
            if st.button(t("acc_verwijder"), key="acc_del") and akkoord:
                if verwijder_account(st.session_state.gebruiker):
                    uitloggen()
                    st.rerun()
    st.button(t("voet_privacy"), key="zb_privacy", on_click=ga_naar, args=("privacy",))
    st.button(t("voet_terms"), key="zb_terms", on_click=ga_naar, args=("voorwaarden",))

# ----------------------------------------------------------------------------
# Chatscherm: welkomstkaart + snelstart
# ----------------------------------------------------------------------------
try:
    invoer_ruw = st.chat_input(t("chat_input"), accept_file="multiple", file_type=["png", "jpg", "jpeg", "webp"])
except TypeError:  # oudere Streamlit-versie zonder bestandsupload in de chatbalk
    invoer_ruw = st.chat_input(t("chat_input"))
invoer, afbeeldingen = lees_invoer(invoer_ruw)
if afbeeldingen and not invoer:
    invoer = t("img_standaard")
prompt = invoer or st.session_state.pop("snelstart", None)
begonnen = bool(st.session_state.berichten) or bool(prompt)

if begonnen:
    st.markdown(
        f'<div class="hero-slank"><span class="hero-slank-titel">{logo_img()} NEXUS AI</span>'
        f'<span class="hero-slank-tekst">{t("pers_" + persoonlijkheid)} · {html.escape(str(model))}</span></div>',
        unsafe_allow_html=True,
    )
else:
    st.markdown(
        '<div class="hero-card"><div class="hero-inhoud"><h1 class="hero-titel">NEXUS AI</h1>'
        f'<p class="hero-tekst">{t("chat_hero")}</p>'
        + "".join(f'<span class="chip">{x}</span>' for x in BRONNEN)
        + "</div></div>",
        unsafe_allow_html=True,
    )
    for i, (kolom, (label, vraag)) in enumerate(zip(st.columns(4), snelstart())):
        with kolom:
            if st.button(label, key=f"snel_{i}"):
                st.session_state.snelstart = vraag
                st.rerun()


st.caption(t("ai_noot") + ("" if begonnen else " " + t("img_tip")))


def toon_bericht(m, idx=None):
    with st.chat_message(m["rol"], avatar=AVATARS[m["rol"]]):
        for img in m.get("afbeeldingen", []):
            st.image(img, width=260)
        st.markdown(m["tekst"])
        if m["rol"] == "assistant" and m.get("bronnen"):
            with st.expander(t("bronnen_exp")):
                st.markdown(bronnen_markdown(m["bronnen"]))
        if idx is not None and m["rol"] == "assistant" and hasattr(st, "feedback"):
            st.feedback("thumbs", key=f"fb_{idx}", on_change=log_feedback, args=(idx,))


for idx, bericht in enumerate(st.session_state.berichten):
    toon_bericht(bericht, idx)

# ----------------------------------------------------------------------------
# Nieuwe vraag verwerken
# ----------------------------------------------------------------------------
if prompt:
    img_data = verwerk_afbeeldingen(afbeeldingen)
    gebruiker = {"rol": "user", "tekst": prompt, "afbeeldingen": img_data}
    toon_bericht(gebruiker)

    with st.chat_message("assistant", avatar=AVATARS["assistant"]):
        nieuw = None
        limiet_nu = (not is_pro()) and gebruikt_vandaag() >= DAGLIMIET and not is_zelfvraag(prompt)
        if limiet_nu:
            tekst = t("limiet_bereikt", n=DAGLIMIET)
            st.markdown(tekst)
            st.button(t("nav_pro"), key="limiet_pro", on_click=ga_naar, args=("pro",))
            nieuw = {"rol": "assistant", "tekst": tekst, "bronnen": []}
        elif is_zelfvraag(prompt):
            tekst = t("zelf_antwoord", model=model)
            st.markdown(tekst)
            nieuw = {"rol": "assistant", "tekst": tekst, "bronnen": []}
        else:
            tel_gebruik()
            denk = st.empty()
            denk.markdown(
                f'<div class="denken" role="status" aria-label="{t("spin")}"><span></span><span></span><span></span></div>',
                unsafe_allow_html=True,
            )
            bronnen = ai_kennis(prompt) + zoek_kennisbank(prompt)
            if doc_tekst:
                bronnen.insert(0, {"bron": t("pro_doc_bron"), "titel": doc_naam, "tekst": doc_tekst[:8000], "url": ""})
            if len(prompt.split()) > 2:
                bronnen += verzamel_bronnen(prompt)
            berichten = bouw_berichten(prompt, list(st.session_state.berichten), persoonlijkheid, bronnen, img_data)
            antwoord = None
            try:
                antwoord = st.write_stream(met_denk(vraag_ai_stream(berichten, model, api_key), denk))
            except Exception:
                antwoord = None
            if not antwoord or not str(antwoord).strip():
                try:
                    antwoord = vraag_ai(berichten, model, api_key)
                    denk.empty()
                    st.markdown(antwoord)
                except Exception:
                    antwoord = None
            denk.empty()
            if antwoord:
                nieuw = {"rol": "assistant", "tekst": antwoord, "bronnen": bronnen}
                if bronnen:
                    with st.expander(t("bronnen_exp")):
                        st.markdown(bronnen_markdown(bronnen))
            else:
                tekst = (t("fb_met") + "\n\n" + bronnen_markdown(bronnen)) if bronnen else t("fb_zonder")
                st.markdown(tekst)
                nieuw = {"rol": "assistant", "tekst": tekst, "bronnen": []}

    audit_antwoord(prompt, nieuw, model, img_data, limiet_nu)
    st.session_state.berichten.append(gebruiker)
    st.session_state.berichten.append(nieuw)
