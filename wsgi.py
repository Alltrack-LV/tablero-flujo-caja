"""Entry point para producción (systemd), sirve `app` con waitress."""
from waitress import serve

from app import app

if __name__ == "__main__":
    serve(app, host="127.0.0.1", port=8000)
