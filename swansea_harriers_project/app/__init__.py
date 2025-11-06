# app/__init__.py
import os
from flask import Flask
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

from .routes import bp as web_bp

def create_app():
    # Resolve absolute paths to ../templates and ../static
    here = os.path.dirname(__file__)
    tpl_dir = os.path.abspath(os.path.join(here, "..", "templates"))
    static_dir = os.path.abspath(os.path.join(here, "..", "static"))

    app = Flask(
        __name__,
        template_folder=tpl_dir,
        static_folder=static_dir,
    )
    app.config["JSON_SORT_KEYS"] = False  # keep API field order

    app.register_blueprint(web_bp)
    return app
