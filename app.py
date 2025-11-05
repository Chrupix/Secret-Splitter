# app.py – frontend Streamlit do secret_split.py
# Uruchom: streamlit run app.py

import os
import io
import zipfile
import tempfile
import base64
import streamlit as st

import secret_split as ss   # używa backendu, który wkleiłeś wcześniej


# ======================================================================
# Konfiguracja strony
# ======================================================================

st.set_page_config(
    page_title="Secret Splitter 3-z-3",
    page_icon="🔐",
    layout="centered"
)

st.title("🔐 3-z-3 Secret Splitter")
st.caption("TXT + słyszalny WAV (BFSK) + widoczny PNG + opcjonalne hasło (AES-GCM)")


# ======================================================================
# Pomocnicze funkcje
# ======================================================================

def make_zip(files: dict) -> bytes:
    """
    files = {"nazwa.ext": bytes}
    Zwraca ZIP jako bytes.
    """
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, mode="w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    bio.seek(0)
    return bio.getvalue()


def load_bytes(upload):
    if upload is None:
        return None
    return upload.read()


# ======================================================================
#  UI: zakładki
# ======================================================================

tab_encode, tab_decode = st.tabs(["🟩 ENCODE", "🟦 DECODE"])


# ======================================================================
#  ENCODE TAB
# ======================================================================

with tab_encode:
    st.subheader("Zakoduj wiadomość na trzy udziały")

    method = st.radio("Źródło wiadomości:", ["Wpisz tekst", "Wgraj plik"], horizontal=True)

    message_bytes = None

    if method == "Wpisz tekst":
        msg_text = st.text_area("Wiadomość:", height=150)
        if msg_text:
            message_bytes = msg_text.encode("utf-8")
    else:
        up = st.file_uploader("Wgraj plik z wiadomością", type=None)
        if up:
            message_bytes = load_bytes(up)

    st.write("---")

    col1, col2 = st.columns(2)
    with col1:
        password = st.text_input("Hasło (opcjonalne)", type="password")

    with col2:
        kdf = st.selectbox("Profil KDF:", ["fast", "secure"], index=0)

    st.write("---")

    run_encode = st.button("🔧 Zakoduj", type="primary")

    if run_encode:
        if not message_bytes:
            st.error("Brak wiadomości.")
        else:
            try:
                # 1) Szyfrujemy i dzielimy
                s1, s2, s3 = ss.encode_message(
                    message_bytes,
                    password=password if password else None,
                    kdf=kdf
                )

                # 2) Generujemy pliki w TMP
                with tempfile.TemporaryDirectory() as tmp:
                    p_txt = os.path.join(tmp, "share_text.txt")
                    p_wav = os.path.join(tmp, "share_audio.wav")
                    p_png = os.path.join(tmp, "share_image.png")

                    ss.save_text_share(p_txt, s1)
                    ss.save_audio_share_wav(p_wav, s2)
                    ss.save_image_share_png(p_png, s3)

                    with open(p_txt, "rb") as f: b_txt = f.read()
                    with open(p_wav, "rb") as f: b_wav = f.read()
                    with open(p_png, "rb") as f: b_png = f.read()

                # 3) Wyświetlenie wyników
                st.success("Wygenerowano trzy udziały.")

                st.write("### 1) Udział TXT")
                st.code(b_txt.decode("utf-8"), language="text")
                st.download_button("⬇ Pobierz TXT", b_txt, "share_text.txt")

                st.write("### 2) Udział AUDIO (WAV — BFSK)")
                st.audio(b_wav, format="audio/wav")
                st.download_button("⬇ Pobierz WAV", b_wav, "share_audio.wav")

                st.write("### 3) Udział OBRAZ (PNG — widoczna mozaika)")
                st.image(b_png)
                st.download_button("⬇ Pobierz PNG", b_png, "share_image.png")

                # ZIP
                zip_bytes = make_zip({
                    "share_text.txt": b_txt,
                    "share_audio.wav": b_wav,
                    "share_image.png": b_png
                })
                st.download_button("⬇ Pobierz wszystkie (ZIP)", zip_bytes, "shares.zip")

            except Exception as e:
                st.error(f"Błąd: {e}")


# ======================================================================
#  DECODE TAB
# ======================================================================

with tab_decode:
    st.subheader("Odtwórz wiadomość z trzech udziałów")

    f_txt = st.file_uploader("Plik TXT:", type=["txt"])
    f_wav = st.file_uploader("Plik WAV:", type=["wav"])
    f_png = st.file_uploader("Plik PNG:", type=["png"])

    password_dec = st.text_input("Hasło (jeśli było użyte)", type="password")
    kdf_dec = st.selectbox("Profil KDF (taki jak przy Encode):", ["fast", "secure"], index=0)

    run_decode = st.button("🧩 Dekoduj", type="primary")

    if run_decode:
        if not (f_txt and f_wav and f_png):
            st.error("Wgraj wszystkie trzy udziały.")
        else:
            try:
                # zapisz do TMP
                with tempfile.TemporaryDirectory() as tmp:
                    p_txt = os.path.join(tmp, "i_txt.txt")
                    p_wav = os.path.join(tmp, "i_wav.wav")
                    p_png = os.path.join(tmp, "i_png.png")

                    with open(p_txt, "wb") as f: f.write(load_bytes(f_txt))
                    with open(p_wav, "wb") as f: f.write(load_bytes(f_wav))
                    with open(p_png, "wb") as f: f.write(load_bytes(f_png))

                    s1 = ss.load_text_share(p_txt)
                    s2 = ss.load_audio_share_wav(p_wav)
                    s3 = ss.load_image_share_png(p_png)

                # wyrównanie długości
                min_len = min(len(s1), len(s2), len(s3))
                s1, s2, s3 = s1[:min_len], s2[:min_len], s3[:min_len]

                # rekonstrukcja
                secret = ss.decode_message(
                    s1, s2, s3,
                    password=password_dec if password_dec else None,
                    kdf=kdf_dec
                )

                try:
                    decoded = secret.decode("utf-8")
                    st.success("Odzyskana wiadomość:")
                    st.text_area("Treść:", decoded, height=150)
                except:
                    st.warning("Dane nie są UTF-8 — możesz pobrać surowe bajty.")
                    st.download_button("⬇ Pobierz dane BIN", secret, "recovered.bin")

            except Exception as e:
                st.error(f"Błąd dekodowania: {e}")
