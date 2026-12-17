"""Conexão com o MongoDB e relógio do servidor.

MONGODB_URI aceita "mongomock://" para desenvolvimento e testes sem servidor.
"""

from __future__ import annotations

from bson import ObjectId
from flask import current_app, g
from pymongo import MongoClient

_clientes: dict[str, MongoClient] = {}


def criar_cliente(uri: str):
    if uri.startswith("mongomock://"):
        import mongomock

        return mongomock.MongoClient()
    return MongoClient(uri, serverSelectionTimeoutMS=15000, appname="placar-sumo", tz_aware=False)


def cliente_para(uri: str):
    if uri not in _clientes:
        _clientes[uri] = criar_cliente(uri)
    return _clientes[uri]


def get_db():
    if "db" not in g:
        g.db = cliente_para(current_app.config["MONGODB_URI"])[current_app.config["MONGODB_DB"]]
    return g.db


def agora() -> float:
    """Hora do servidor em segundos (epoch). Nos testes, o relógio é controlável."""
    return float(current_app.config["RELOGIO"]())


def novo_id() -> str:
    return str(ObjectId())
