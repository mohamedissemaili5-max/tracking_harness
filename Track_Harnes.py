import streamlit as st
import sqlite3
import pandas as pd
from datetime import datetime
from pyzbar import pyzbar
from PIL import Image
import numpy as np
import easyocr
import time
import re
import cv2
from io import BytesIO

# ======================================================
#                    STYLES CSS
# ======================================================
def load_css():
    st.markdown("""
    <style>
    body {
        background-color: #F2F4F7;
        font-family: 'Segoe UI', sans-serif;
    }
    .title-alstom {
        font-size: 40px;
        font-weight: 900;
        color: #005AA7;
        text-align: center;
        margin-bottom: 10px;
    }
    .card-menu {
        background: linear-gradient(145deg, #2E8ECE, #005AA7);
        padding: 25px;
        border-radius: 18px;
        color: white;
        font-size: 24px;
        font-weight: bold;
        text-align: center;
        margin-bottom: 15px;
        box-shadow: 4px 4px 12px rgba(0,0,0,0.25);
        cursor: pointer;
    }
    .menu-icon {
        font-size: 50px;
        margin-bottom: 10px;
    }
    </style>
    """, unsafe_allow_html=True)

# ======================================================
#                THEME (DARK / LIGHT)
# ======================================================
if "theme" not in st.session_state:
    st.session_state.theme = "light"

def toggle_theme():
    st.session_state.theme = "dark" if st.session_state.theme == "light" else "light"

def apply_theme():
    if st.session_state.theme == "dark":
        st.markdown("""
        <style>
            body { background-color: #121212; color: white; }
            .title-alstom { color: #4DA8DA !important; }
        </style>
        """, unsafe_allow_html=True)
    else:
        load_css()

# ======================================================
#            DB SQLITE
# ======================================================
conn = sqlite3.connect("tracking.db", check_same_thread=False)
c = conn.cursor()

c.execute("""CREATE TABLE IF NOT EXISTS tracking(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_code TEXT,
    of_number TEXT,
    zone TEXT,
    project TEXT,
    operator_id TEXT,
    timestamp TEXT
)""")

c.execute("""CREATE TABLE IF NOT EXISTS transitions(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_code TEXT,
    previous_zone TEXT,
    new_zone TEXT,
    timestamp TEXT
)""")

c.execute("""CREATE TABLE IF NOT EXISTS projets(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT
)""")

conn.commit()

# ======================================================
#               AUTHENTIFICATION SIMPLE
# ======================================================
USERS = {
    "operateur1": "1234",
    "supervisor": "admin2025"
}

apply_theme()

st.markdown("""
<div style='text-align:center; margin-top:20px;'>
<img src='https://upload.wikimedia.org/wikipedia/commons/thumb/3/3c/Alstom_Logo.svg/512px-Alstom_Logo.svg.png' width='180'>
</div>
""", unsafe_allow_html=True)

st.markdown("<h1 class='title-alstom'>🔐 CONNEXION – ALSTOM</h1>", unsafe_allow_html=True)

if "auth" not in st.session_state or st.session_state.auth is False:
    
    user = st.text_input("Username")
    pwd = st.text_input("Password", type="password")

    if st.button("✅ Connexion"):
        if user in USERS and USERS[user] == pwd:
            st.session_state.auth = True
            st.session_state.user = user
            st.rerun()
        else:
            st.error("❌ Identifiants incorrects")

    st.stop()

# ======================================================
#              SIDEBAR UTILISATEUR
# ======================================================
st.sidebar.success(f"✅ Connecté : {st.session_state.user}")

if st.sidebar.button("🚪 Déconnexion"):
    st.session_state.auth = False
    st.rerun()

if st.sidebar.button("🌓 Mode sombre / clair"):
    toggle_theme()
    st.rerun()

# ======================================================
#               ACCUEIL / MENU
# ======================================================
st.markdown("<h1 class='title-alstom'>TRACKING HARNESS – ALSTOM</h1>", unsafe_allow_html=True)

if "page" not in st.session_state:
    st.session_state.page = "menu"

col1, col2 = st.columns(2)
col3, col4 = st.columns(2)

with col1:
    if st.button("📸 Scan Produit"): st.session_state.page = "scan"
    st.markdown("<div class='card-menu'><div class='menu-icon'>📸</div>Scan Produit</div>", unsafe_allow_html=True)

with col2:
    if st.button("🔍 Recherche"): st.session_state.page = "search"
    st.markdown("<div class='card-menu'><div class='menu-icon'>🔍</div>Recherche</div>", unsafe_allow_html=True)

with col3:
    if st.button("🔄 Transitions"): st.session_state.page = "transition"
    st.markdown("<div class='card-menu'><div class='menu-icon'>🔄</div>Transitions</div>", unsafe_allow_html=True)

with col4:
    if st.button("📁 Projets"): st.session_state.page = "projets"
    st.markdown("<div class='card-menu'><div class='menu-icon'>📁</div>Gestion Projets</div>", unsafe_allow_html=True)

# ======================================================
#       SONS LASER
# ======================================================
def play_success():
    st.markdown("""
    <audio autoplay>
    https://actions.google.com/sounds/v1/cartoon/clang_and_wobble.ogg
    </audio>""", unsafe_allow_html=True)

def play_error():
    st.markdown("""
    <audio autoplay>
    https://actions.google.com/sounds/v1/alarms/beep_short.ogg
    </audio>""", unsafe_allow_html=True)

# ======================================================
#    PRE-TRAITEMENT OPENCV POUR CODES DE MAUVAISE QUALITÉ
# ======================================================
def preprocess_barcode(pil_image):
    img = cv2.cvtColor(np.array(pil_image), cv2.COLOR_RGB2BGR)

    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    cl = cv2.createCLAHE(3.0,(8,8)).apply(l)
    img = cv2.cvtColor(cv2.merge((cl,a,b)), cv2.COLOR_LAB2BGR)

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray = cv2.bilateralFilter(gray, 11, 75, 75)

    sharp = cv2.filter2D(gray, -1, np.array([[0,-1,0],[-1,5,-1],[0,-1,0]]))

    thresh = cv2.adaptiveThreshold(sharp,255,cv2.ADAPTIVE_THRESH_MEAN_C,
                                   cv2.THRESH_BINARY,31,10)
    return thresh

# ======================================================
# PAGE SCAN – VERSION FINALE (Caméra = OCR fallback, Pistolet)
# ======================================================

# ✅ Sons laser
def play_success():
    st.markdown("""
    <audio autoplay>
    https://actions.google.com/sounds/v1/cartoon/clang_and_wobble.ogg
    </audio>""", unsafe_allow_html=True)

def play_error():
    st.markdown("""
    <audio autoplay>
    https://actions.google.com/sounds/v1/alarms/beep_short.ogg
    </audio>""", unsafe_allow_html=True)


# ✅ Charger OCR une fois
if "ocr_reader" not in st.session_state:
    st.session_state.ocr_reader = easyocr.Reader(["en"])
reader = st.session_state.ocr_reader


# ✅ Extraction OF (8 chiffres)
def extract_of(text):
    m = re.search(r"\b(\d{8})\b", text)
    return m.group(1) if m else None


# ✅ Prétraitement image barcode (améliorer la lecture)
import cv2
def preprocess_barcode(pil_img):
    img = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray = cv2.bilateralFilter(gray, 11, 75, 75)
    sharp = cv2.filter2D(gray, -1, np.array([[0,-1,0],[-1,5,-1],[0,-1,0]]))
    return sharp


# ======================================================
# PAGE SCAN – VERSION FINALE (Barcode OU OF imprimé + Pistolet)
# ======================================================

# ✅ Sons laser
def play_success():
    st.markdown("""
    <audio autoplay>
    https://actions.google.com/sounds/v1/cartoon/clang_and_wobble.ogg
    </audio>""", unsafe_allow_html=True)

def play_error():
    st.markdown("""
    <audio autoplay>
    https://actions.google.com/sounds/v1/alarms/beep_short.ogg
    </audio>""", unsafe_allow_html=True)

# ✅ OCR (chargé une seule fois)
if "ocr_reader" not in st.session_state:
    st.session_state.ocr_reader = easyocr.Reader(["en"])
reader = st.session_state.ocr_reader

# ✅ Extraction OF (8 chiffres)
def extract_of(text):
    m = re.search(r"\b(\d{8})\b", text)
    return m.group(1) if m else None

# ✅ Traitement OpenCV pour améliorer le code‑barres
import cv2
import numpy as np

def preprocess_barcode(pil_img):
    img = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray = cv2.bilateralFilter(gray, 11, 75, 75)
    sharp = cv2.filter2D(gray, -1, np.array([[0,-1,0],[-1,5,-1],[0,-1,0]]))
    return sharp

# ======================================================
# PAGE SCAN
# ======================================================
if st.session_state.page == "scan":

    st.markdown("<h2 class='title-alstom'>📦 SCAN PRODUIT</h2>", unsafe_allow_html=True)

    # ✅ Choix du mode (Caméra ou Pistolet)
    mode = st.radio(
        "Mode de scan :",
        ["📸 Caméra", "🔫 Pistolet industriel"],
        horizontal=True
    )

    product_code = None


    # ======================================================
    # ✅ MODE CAMÉRA : BARCODE → SINON OF IMPRIMÉ
    # ======================================================
    if mode == "📸 Caméra":

        st.write("### 📸 Scan caméra : Code‑barres OU OF imprimé")

        img = st.camera_input("Scanner l’étiquette…")

        if img:
            pil = Image.open(img)

            # ✅ 1) Essai CODE‑BARRES (qualité mauvaise → souvent NOK)
            processed = preprocess_barcode(pil)
            decoded = pyzbar.decode(processed)

            if decoded:
                product_code = decoded[0].data.decode("utf-8")
                play_success()
                st.success(f"✅ Code-barres détecté : {product_code}")

            else:
                # ✅ 2) Sinon → lire OF imprimé (la 2ᵉ ligne “OF 91285470”)
                ocr_lines = reader.readtext(np.array(pil), detail=0)
                text = " ".join(ocr_lines)
                cleaned = "".join(filter(str.isalnum, text))

                of_found = extract_of(cleaned)

                if of_found:
                    product_code = of_found
                    play_success()
                    st.success(f"✅ OF détecté automatiquement : {product_code}")
                else:
                    play_error()
                    st.error("❌ Ni Code-barres, ni OF détecté. Approchez l’étiquette.")


    # ======================================================
    # ✅ MODE PISTOLET INDUSTRIEL
    # ======================================================
    if mode == "🔫 Pistolet industriel":

        st.write("### 🔫 Scan Pistolet (USB/Bluetooth)")
        st.info("➡️ Scannez ici avec le pistolet")

        scanned = st.text_input("Code scanné…")

        if scanned:
            product_code = scanned.strip()
            play_success()
            st.success(f"✅ Code détecté : {product_code}")


    # ======================================================
    # ✅ FORMULAIRE APRÈS DÉTECTION
    # ======================================================
    if product_code:

        # ✅ OF remplie automatiquement
        of_number = st.text_input("Ordre de fabrication (OF)", value=product_code)

        zone = st.selectbox("Zone", [
            "Zone Coupe",
            "Zone Production",
            "Zone Test",
            "Zone Expédition",
            "Zone Magasin"
        ])

        operator_id = st.text_input("ID Opérateur")

        project = ""
        if zone == "Zone Production":
            dfp = pd.read_sql("SELECT name FROM projets", conn)
            project = st.selectbox("Projet", dfp["name"].tolist())

        if st.button("✅ Enregistrer"):
            ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            c.execute("""
                INSERT INTO tracking(product_code,of_number,zone,project,operator_id,timestamp)
                VALUES (?,?,?,?,?,?)
            """, (product_code, of_number, zone, project, operator_id, ts))

            conn.commit()
            play_success()
            st.success("✅ Enregistré avec succès ✅")

        if st.button("🔄 Scan suivant"):
            st.rerun()

    # ======================================================
    # ✅ MODE PISTOLET INDUSTRIEL
    # ======================================================
    if mode == "🔫 Pistolet industriel":

        st.write("### 🔫 Scan avec Pistolet USB/Bluetooth")
        st.info("➡️ Placez le curseur dans la zone ci‑dessous puis scannez.")

        scanned = st.text_input("Scannez ici")

        if scanned:
            product_code = scanned.strip()
            play_success()
            st.success(f"✅ Code détecté : {product_code}")


    # ======================================================
    # ✅ FORMULAIRE APRÈS DETECTION (commun aux 2 modes)
    # ======================================================
    if product_code:

        # ✅ OF auto rempli
        of_number = st.text_input("Ordre de fabrication (OF)", value=product_code)

        # ✅ Zone
        zone = st.selectbox("Zone", [
            "Zone Coupe",
            "Zone Production",
            "Zone Test",
            "Zone Expédition",
            "Zone Magasin"
        ])

        # ✅ Projet si Production
        project = ""
        if zone == "Zone Production":
            dfp = pd.read_sql("SELECT name FROM projets", conn)
            project = st.selectbox("Projet", dfp["name"].tolist() if not dfp.empty else ["Aucun"])

        # ✅ ID opérateur
        operator_id = st.text_input("ID Opérateur")

        # ✅ Enregistrement
        if st.button("✅ Enregistrer"):
            if not operator_id:
                st.error("❌ ID opérateur obligatoire")
            else:
                ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                c.execute("""
                    INSERT INTO tracking(product_code,of_number,zone,project,operator_id,timestamp)
                    VALUES (?,?,?,?,?,?)
                """, (product_code, of_number, zone, project, operator_id, ts))
                conn.commit()

                play_success()
                st.success("✅ Produit enregistré avec succès ✅")

        # ✅ Scan suivant
        if st.button("🔄 Scan suivant"):
            st.rerun()
# ======================================================
#                PAGE TRANSITIONS
# ======================================================
if st.session_state.page == "transition":
    
    st.markdown("<h2 class='title-alstom'>🔄 Transitions</h2>", unsafe_allow_html=True)
    code = st.text_input("Saisir code produit")

    if st.button("Afficher"):
        df = pd.read_sql("SELECT * FROM transitions WHERE product_code=?", conn, params=(code,))
        st.dataframe(df)

# ======================================================
#                PAGE PROJETS
# ======================================================
if st.session_state.page == "projets":

    st.markdown("<h2 class='title-alstom'>📁 Gestion Projets</h2>", unsafe_allow_html=True)

    newp = st.text_input("Ajouter nouveau projet")

    if st.button("➕ Ajouter"):
        c.execute("INSERT INTO projets (name) VALUES (?)", (newp,))
        conn.commit()
        st.success("✅ Projet ajouté")

    dfp = pd.read_sql("SELECT * FROM projets", conn)
    st.dataframe(dfp)