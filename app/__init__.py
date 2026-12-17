"""API do Placar de Robô Sumô (Flask + MongoDB)."""

from __future__ import annotations

import os
import time
from datetime import timedelta

from dotenv import load_dotenv
from flask import Flask, jsonify, request

from . import erros
from .erros import ErroAPI


def _proteger_csrf(app: Flask) -> None:
    """Requisições que alteram dados precisam ser JSON: um formulário de outro site
    não consegue enviar JSON com cookie sem passar pelo CORS, que não está liberado."""

    @app.before_request
    def _checar():
        if request.method in ("POST", "PUT", "PATCH") and request.path.startswith("/api/"):
            tipo = (request.content_type or "").split(";")[0].strip().lower()
            if tipo != "application/json":
                raise ErroAPI("Envie os dados em JSON.", 415)


def create_app(config: dict | None = None) -> Flask:
    load_dotenv()
    app = Flask(__name__)
    producao = os.environ.get("FLASK_ENV_PRODUCAO", "0") == "1"
    app.config.update(
        MONGODB_URI=os.environ.get("MONGODB_URI", "mongomock://"),
        MONGODB_DB=os.environ.get("MONGODB_DB", "sumo_dev"),
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        RESPONSAVEL_USUARIO=os.environ.get("RESPONSAVEL_USUARIO"),
        RESPONSAVEL_SENHA=os.environ.get("RESPONSAVEL_SENHA"),
        RELOGIO=time.time,
        SESSION_COOKIE_NAME="placar_sumo_sessao",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=producao,
        PERMANENT_SESSION_LIFETIME=timedelta(days=7),
        MAX_CONTENT_LENGTH=1 * 1024 * 1024,
    )
    if config:
        app.config.update(config)
    if not app.config["SECRET_KEY"]:
        raise RuntimeError("Defina SECRET_KEY no arquivo .env (veja .env.example).")
    app.json.ensure_ascii = False
    app.json.sort_keys = False

    erros.registrar(app)
    _proteger_csrf(app)

    from .seguranca import registrar_limitadores

    registrar_limitadores(app)

    from . import ao_vivo
    from .rotas import contas as rotas_contas
    from .rotas import painel, publico

    for bp in (rotas_contas.bp, publico.bp):
        app.register_blueprint(bp, url_prefix="/api")
    app.register_blueprint(painel.bp, url_prefix="/api/painel")
    ao_vivo.registrar(app)

    @app.get("/api/saude")
    def saude():
        return jsonify(ok=True)

    @app.after_request
    def cabecalhos(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        if resp.mimetype == "application/json":
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    from .db import cliente_para
    from .servicos import contas, equipes

    banco = cliente_para(app.config["MONGODB_URI"])[app.config["MONGODB_DB"]]
    equipes.preparar_indices(banco)
    contas.preparar_indices(banco)
    return app
