"""Web interface (Flask) for the Health and Fitness Club Management System.

The web layer only collects form input and shows results: every operation
calls the same service functions as the command-line interface, so all rules,
transactions and ORM code live in app/services.

    python -m app.web            # http://127.0.0.1:5000
    python -m app.web --echo     # also print the SQL the ORM runs
"""
from __future__ import annotations

import os
import secrets

from flask import Flask, g

from app import db


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", secrets.token_hex(16))
    if test_config:
        app.config.update(test_config)

    @app.before_request
    def open_session():
        # One ORM session per request: the unit of work for that page.
        g.db = db.new_session()

    @app.teardown_request
    def close_session(exc):
        session = g.pop("db", None)
        if session is not None:
            session.close()

    from app.web.routes import bp
    app.register_blueprint(bp)
    return app
