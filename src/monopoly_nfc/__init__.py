"""Fábrica mínima de Flask: API local de solo lectura (fase 1)."""
from __future__ import annotations

from pathlib import Path

from flask import Flask, jsonify

from .db import DEFAULT_INSTANCE, DatabaseError, check_database

APP_VERSION = "0.1.0"


def create_app(test_config: dict | None = None) -> Flask:
    options = dict(test_config or {})
    instance = Path(options.pop("INSTANCE_PATH", DEFAULT_INSTANCE))
    app = Flask(__name__, instance_path=str(instance), static_folder=None)
    app.config.update(
        TRUSTED_HOSTS=["localhost", "127.0.0.1"],
        MAX_CONTENT_LENGTH=16 * 1024,
        JSON_SORT_KEYS=True,
        DEBUG=False,
    )
    app.config.update(options)

    @app.after_request
    def security_headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        )
        return response

    @app.get("/api/v1/health", provide_automatic_options=False)
    def health():
        try:
            database = check_database(instance)
        except DatabaseError:
            # No publicar rutas internas ni detalles sensibles por HTTP.
            return jsonify({
                "status": "unavailable",
                "version": APP_VERSION,
                "schema_ready": False,
                "gameplay_available": False,
            }), 503
        return jsonify({
            "status": "ready",
            "version": APP_VERSION,
            "schema_ready": True,
            "gameplay_available": False,
            "database": database,
        }), 200

    @app.get("/", provide_automatic_options=False)
    def home():
        return jsonify({
            "product": "MonopolyNFC",
            "phase": "bootstrap",
            "message_es": "Base local lista; las partidas y la banca aún no están implementadas.",
            "health_url": "/api/v1/health",
        })

    return app
