# 🔐 Secret Splitter 3-of-3

Secret Splitter is a security-oriented tool that converts any message into three independent shares:
1. **Text share (TXT)**
2. **Audio share (WAV, audible BFSK)**
3. **Image share (PNG, visible mosaic)**

Only when all three shares are combined can the original message be recovered. None of the shares reveals information on its own.

## Features
- 3-of-3 XOR secret sharing
- Optional password encryption (AES-256-GCM + Scrypt: `fast` / `secure`)
- Audible audio share (BFSK 1200/2200 Hz)
- Visible image share (mosaic)
- Streamlit UI (Encode/Decode, previews)
- EXE build via PyInstaller + launcher (`run_app.py`)

## Run
```bash
pip install -r requirements.txt
streamlit run app.py
python -m PyInstaller --onefile --noconsole ^
  --add-data "app.py;." ^
  --add-data "secret_split.py;." ^
  --copy-metadata streamlit ^
  --collect-all streamlit ^
  run_app.py

> To pole tworzy plik i wkleja całą treść w jednym kroku.

---

## 2) Utwórz `requirements.txt`

Wklej ten blok:

```powershell
@'
streamlit
pillow
cryptography
watchdog
blinker
'@ | Set-Content -Encoding utf8 requirements.txt