"""Rotas públicas (telão e chave) e a área do líder."""

from __future__ import annotations

from flask import Blueprint, jsonify

from ..db import agora
from ..regras import chave as ch
from ..seguranca import exigir_lider, lider_atual
from ..servicos import contas, estado, torneio

bp = Blueprint("publico", __name__)


@bp.get("/estado")
def ver_estado():
    return jsonify(estado.montar(torneio.obter(), agora()))


@bp.get("/lider/resumo")
@exigir_lider
def resumo_lider():
    equipe = lider_atual()["equipe"]
    doc = torneio.obter()
    if doc["lutas"]:
        resumo = ch.resumo_equipe(doc["lutas"], equipe["_id"])
    else:
        resumo = {"proxima": None, "faltam": None, "eh_a_vez": False, "eliminada": False, "caminho": []}
    return jsonify(equipe=contas.equipe_publica(equipe), etapa=doc["etapa"], **resumo)
