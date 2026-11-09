"""Flask local: interfaz única, API con origen/CSRF, partidas DEMO y NFC NDEF."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from pathlib import Path

from flask import Flask, jsonify, render_template, request, session, send_from_directory

from .admin import AdminError, configured, session_active, setup_pin, verify_pin
from .catalog import ProfileError, list_profiles
from .db import DEFAULT_INSTANCE, DatabaseError, backup_database, check_database
from .engine import GameError, create_game, current_game, execute, get_game
from .nfc import (prepare as prepare_nfc, resolve as resolve_nfc,
                  verify as verify_nfc, list_player_cards, list_property_catalog)

APP_VERSION = "0.11.0"
SMOKE = Path(__file__).resolve().parent / "diagnostic"


def _secret(instance: Path) -> str:
    if not instance.exists():
        return secrets.token_hex(32)  # Las pruebas de salud no crean directorios.
    if instance.is_symlink():
        raise DatabaseError("El directorio de instancia no es seguro")
    path = instance / "session-secret.key"
    if path.is_symlink():
        raise DatabaseError("Archivo de sesión inseguro")
    if not path.exists():
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w") as stream:
            stream.write(secrets.token_hex(32))
    if path.stat().st_mode & 0o077:
        raise DatabaseError("Permisos inseguros de clave de sesión")
    return path.read_text(encoding="ascii").strip()


def create_app(test_config: dict | None = None) -> Flask:
    options = dict(test_config or {})
    instance = Path(options.pop("INSTANCE_PATH", DEFAULT_INSTANCE))
    app = Flask(__name__, instance_path=str(instance), static_folder="static",
                template_folder="templates")
    app.config.update(
        SECRET_KEY=_secret(instance),
        TRUSTED_HOSTS=["localhost", "127.0.0.1"],
        MAX_CONTENT_LENGTH=16 * 1024,
        JSON_SORT_KEYS=True,
        DEBUG=False,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=False,  # Únicamente HTTP loopback de confianza.
        PERMANENT_SESSION_LIFETIME=3600,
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
            "default-src 'none'; script-src 'self'; style-src 'self'; "
            "connect-src 'self'; img-src 'self'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        )
        return response

    @app.before_request
    def protect_mutations():
        if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.path.startswith("/api/"):
            # No confiar en un Host no validado; Flask lo valida al rutear.
            actual_origin = request.host_url.rstrip("/")
            if request.headers.get("Origin") != actual_origin:
                return jsonify({"code":"ORIGIN_REJECTED",
                                "message_es":"Origen HTTP no autorizado"}), 403
            supplied = request.headers.get("X-CSRF-Token", "")
            known = session.get("csrf_token", "")
            if not known or not hmac.compare_digest(supplied, known):
                return jsonify({"code":"CSRF_REJECTED",
                                "message_es":"Falta token de sesión válido"}), 403
            if request.mimetype != "application/json":
                return jsonify({"code":"INVALID_CONTENT_TYPE",
                                "message_es":"Se requiere application/json"}), 415

    def body() -> dict:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise GameError("INVALID_INPUT","Se requiere un objeto JSON",422)
        return data

    def admin_required():
        if not session_active(session):
            raise GameError("ADMIN_AUTH_REQUIRED",
                            "Autoriza la operación con tu PIN de banquero",403)

    @app.errorhandler(GameError)
    def game_error(exc):
        return jsonify({"code":exc.code,"message_es":exc.message}), exc.status

    @app.errorhandler(ProfileError)
    def profile_error(exc):
        return jsonify({"code":"RULE_NOT_VERIFIED","message_es":str(exc)}), 422

    @app.errorhandler(AdminError)
    def admin_error(exc):
        return jsonify({"code":exc.code,"message_es":str(exc)}), 403

    @app.errorhandler(DatabaseError)
    def database_error(exc):
        return jsonify({"code":"DATABASE_UNAVAILABLE",
                        "message_es":"La base no está inicializada o necesita diagnóstico"}), 503

    @app.errorhandler(sqlite3.Error)
    def sqlite_error(exc):
        app.logger.error("SQLite error during API action: %s", type(exc).__name__)
        return jsonify({"code":"DATABASE_UNAVAILABLE",
                        "message_es":"Operación de base de datos rechazada"}), 503

    @app.get("/", provide_automatic_options=False)
    def home():
        return render_template("index.html")

    @app.get("/api/v1/health", provide_automatic_options=False)
    def health():
        try:
            database = check_database(instance)
        except DatabaseError:
            return jsonify({
                "status":"unavailable","version":APP_VERSION,
                "schema_ready":False,"gameplay_available":False,
            }), 503
        return jsonify({
            "status":"ready","version":APP_VERSION,
            "schema_ready":True,
            "gameplay_available":True,
            "mode":"DEMO_ONLY",
            "database":database,
        })

    @app.get("/api/v1/session", provide_automatic_options=False)
    def start_session():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        return jsonify({
            "csrf_token":session["csrf_token"],
            "admin_authenticated":session_active(session),
            "admin_configured":configured(instance),
            "mode":"DEMO_ONLY",
        })

    @app.get("/api/v1/editions", provide_automatic_options=False)
    def editions():
        return jsonify({"editions":list_profiles()})

    @app.get("/api/v1/games/current", provide_automatic_options=False)
    def current():
        return jsonify({"game":current_game(instance)})

    @app.get("/api/v1/games/<game_id>", provide_automatic_options=False)
    def show_game(game_id):
        return jsonify({"game":get_game(game_id,instance)})

    @app.post("/api/v1/games", provide_automatic_options=False)
    def new_game():
        data=body()
        game = create_game(data.get("profile_id"), request.headers.get("Idempotency-Key",""),
                           instance, require_player_cards=data.get("require_player_cards",False))
        return jsonify({"game":game}), 201

    @app.post("/api/v1/games/<game_id>/actions", provide_automatic_options=False)
    def action(game_id):
        data=body()
        kind=data.get("action")
        if not isinstance(kind,str):
            raise GameError("INVALID_ACTION","Acción no válida",422)
        if kind=='REVERSE_OPERATION':
            admin_required()
        if kind=="ABANDON":
            existing=get_game(game_id,instance)
            if existing["status"] in ("ACTIVE","PAUSED"):
                admin_required()
        outcome=execute(game_id,kind,data.get("data",{}),
                        request.headers.get("Idempotency-Key",""),
                        data.get("expected_version"),instance)
        return jsonify({"game":outcome})

    @app.get("/api/v1/nfc/player-cards", provide_automatic_options=False)
    def nfc_player_cards():
        return jsonify({"cards":list_player_cards(instance)})

    @app.get("/api/v1/nfc/properties/<edition_id>", provide_automatic_options=False)
    def nfc_property_catalog(edition_id):
        return jsonify(list_property_catalog(edition_id, instance))

    @app.post("/api/v1/nfc/prepare", provide_automatic_options=False)
    def nfc_prepare():
        data=body()
        result=prepare_nfc(data.get("kind"),request.headers.get("Idempotency-Key",""),
                           data.get("edition_id"),data.get("position"),instance)
        return jsonify(result)

    @app.post("/api/v1/nfc/verify", provide_automatic_options=False)
    def nfc_verify():
        data=body()
        return jsonify(verify_nfc(data.get("tag_id"),data.get("payload"),instance))

    @app.post("/api/v1/nfc/resolve", provide_automatic_options=False)
    def nfc_resolve():
        data=body()
        return jsonify(resolve_nfc(data.get("payload"),instance))

    @app.post("/api/v1/admin/setup", provide_automatic_options=False)
    def setup():
        data=body()
        pin=data.get("pin")
        setup_pin(pin,instance)
        session["admin_until"]=time.time()+600
        return jsonify({"configured":True,"authenticated":True})

    @app.post("/api/v1/admin/login", provide_automatic_options=False)
    def login():
        data=body()
        if not verify_pin(data.get("pin"),instance):
            raise GameError("INVALID_PIN","PIN incorrecto",403)
        session["admin_until"]=time.time()+600
        return jsonify({"authenticated":True})

    @app.post("/api/v1/admin/logout", provide_automatic_options=False)
    def logout():
        session.pop("admin_until",None)
        return jsonify({"authenticated":False})

    @app.post("/api/v1/admin/backup", provide_automatic_options=False)
    def backup():
        body()
        admin_required()
        saved=backup_database(instance)
        return jsonify({"backup_file":saved.name,
                        "sha256":hashlib.sha256(saved.read_bytes()).hexdigest(),
                        "status":"verified"})

    # Se conserva el diagnóstico de Fase 0 en el mismo origen para no perder
    # los tokens de prueba almacenados en localStorage.
    @app.get("/diagnostics/nfc", provide_automatic_options=False)
    def nfc_diagnostic():
        return send_from_directory(SMOKE, "index.html")

    @app.get("/<asset>", provide_automatic_options=False)
    def nfc_diagnostic_asset(asset):
        if asset not in ("styles.css", "app.mjs", "nfc.mjs"):
            raise GameError("NOT_FOUND","Archivo no encontrado",404)
        return send_from_directory(SMOKE, asset)

    @app.get("/health", provide_automatic_options=False)
    def legacy_smoke_health():
        return jsonify({"status":"ok","purpose":"web-nfc-smoke-test",
                        "hardware_verified":False,
                        "diagnostic_url":"/diagnostics/nfc"})

    return app
