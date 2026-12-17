"""Rotas do Responsável pelas Lutas: equipes, contas de líderes, sorteio e controle das lutas."""

from __future__ import annotations

from flask import Blueprint, jsonify

from ..ao_vivo import agendar_mudancas_de_tempo
from ..db import agora
from ..erros import ErroAPI
from ..regras import chave as ch
from ..regras.luta import calcular
from ..seguranca import corpo_json, exigir_responsavel
from ..servicos import contas, equipes, torneio

bp = Blueprint("painel", __name__, url_prefix="/painel")


@bp.before_request
@exigir_responsavel
def _so_responsavel():
    return None


def _equipe_painel(e: dict, com_conta: set[str]) -> dict:
    return {"id": e["_id"], "nome": e["nome"], "lider_nome": e["lider_nome"],
            "lider_email": e["lider_email"], "codigo": e["codigo"], "tem_conta": e["_id"] in com_conta}


@bp.get("/equipes")
def listar_equipes():
    com_conta = contas.equipes_com_conta()
    return jsonify(equipes=[_equipe_painel(e, com_conta) for e in equipes.listar()])


@bp.post("/equipes")
def criar_equipe():
    return jsonify(_equipe_painel(equipes.criar(corpo_json()), set())), 201


@bp.patch("/equipes/<equipe_id>")
def editar_equipe(equipe_id):
    return jsonify(_equipe_painel(equipes.editar(equipe_id, corpo_json()), contas.equipes_com_conta()))


@bp.delete("/equipes/<equipe_id>")
def remover_equipe(equipe_id):
    equipes.remover(equipe_id)
    return jsonify(ok=True)


@bp.post("/equipes/<equipe_id>/codigo")
def novo_codigo(equipe_id):
    return jsonify(codigo=equipes.gerar_novo_codigo(equipe_id))


@bp.delete("/lideres/<equipe_id>")
def apagar_conta_lider(equipe_id):
    return jsonify(ok=True, apagada=contas.apagar_conta_da_equipe(equipe_id))


@bp.post("/sorteio/iniciar")
def iniciar_sorteio():
    torneio.iniciar_sorteio()
    return jsonify(ok=True)


@bp.post("/sorteio/revelar")
def revelar():
    return jsonify(item=torneio.revelar_proximo())


@bp.post("/sorteio/refazer")
def refazer():
    torneio.sortear_de_novo()
    return jsonify(ok=True)


@bp.post("/torneio/confirmar")
def confirmar():
    torneio.confirmar_inicio()
    return jsonify(ok=True)


def _ponto_de_vista(dados: dict) -> tuple[str | None, int]:
    """Luta e revisão que o professor estava vendo quando clicou."""
    luta_id, revisao = dados.get("luta_id"), dados.get("revisao")
    if not isinstance(revisao, int) or isinstance(revisao, bool) or not (luta_id is None or isinstance(luta_id, str)):
        raise ErroAPI("Envie a luta e a revisão do placar que você está vendo.", 400)
    return luta_id, revisao


def _agendar_avisos_da_luta_atual() -> None:
    """Avisa as telas nos instantes em que o status muda só com o tempo (fim do preparo, do relógio, do intervalo)."""
    atual = ch.luta_atual(torneio.obter()["lutas"])
    if atual is not None:
        agendar_mudancas_de_tempo(calcular(atual["acoes"], agora()), agora())


@bp.post("/luta/acao")
def acao():
    dados = corpo_json()
    luta_id, revisao = _ponto_de_vista(dados)
    if not isinstance(dados.get("acao"), dict):
        raise ErroAPI("Envie a ação.", 400)
    torneio.aplicar_acao(dados["acao"], luta_id, revisao)
    _agendar_avisos_da_luta_atual()
    return jsonify(ok=True)


@bp.post("/luta/desfazer")
def desfazer():
    torneio.desfazer(*_ponto_de_vista(corpo_json()))
    _agendar_avisos_da_luta_atual()
    return jsonify(ok=True)


@bp.post("/torneio/reiniciar")
def reiniciar():
    if corpo_json().get("confirmacao") != "REINICIAR":
        raise ErroAPI("Digite REINICIAR para confirmar.", 400)
    torneio.reiniciar()
    return jsonify(ok=True)
