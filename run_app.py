# run_app.py — launcher, który uruchamia "streamlit run app.py" w trybie osadzonym
import os
import threading
import time
import webbrowser

from streamlit.web import bootstrap

HERE = os.path.dirname(os.path.abspath(__file__))
APP_PATH = os.path.join(HERE, "app.py")

def open_browser():
    # daj Streamlitowi chwilę na start, potem otwórz przeglądarkę
    time.sleep(1.5)
    try:
        webbrowser.open("http://localhost:8501")
    except Exception:
        pass

if __name__ == "__main__":
    # uruchom otwieranie przeglądarki w tle
    threading.Thread(target=open_browser, daemon=True).start()

    # start serwera Streamlit (jak "streamlit run app.py")
    # flag_options możesz rozszerzyć, np. {"server.port": 8502}
    bootstrap.run(APP_PATH, "", [], flag_options={})
