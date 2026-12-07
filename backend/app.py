"""Start serwera Flask. Uruchomienie z katalogu glownego projektu:
    python -m backend.app          ->  http://127.0.0.1:5000"""
from flask import Flask, send_from_directory

import config
from backend.endpointy import bp

app = Flask(__name__, static_folder=config.KATALOG_FRONTEND, static_url_path="/static")
app.register_blueprint(bp)


@app.get("/")
def strona():
    return send_from_directory(config.KATALOG_FRONTEND, "index.html")      # strona glowna (wyszukiwanie)


@app.get("/pociag")
def pociag():
    return send_from_directory(config.KATALOG_FRONTEND, "pociag.html")     # strona wybranego pociagu


if __name__ == "__main__":
    app.run(debug=True)