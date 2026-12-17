"""Estado do torneio (um único documento no Mongo): etapas, sorteio, lutas e desfazer.

Um processo só (Discloud): toda leitura-modificação-escrita passa pela mesma trava.
"""

from __future__ import annotations

import random
import threading

from ..db import agora, get_db
from ..erros import ErroAPI
from ..regras import chave as ch
from ..regras.luta import calcular, validar

trava = threading.RLock()
_ID = "atual"
_CAMPOS_ACAO = ("tipo", "equipe", "proposital")


def _novo(revisao: int = 0) -> dict:
    return {"_id": _ID, "etapa": "cadastro", "sorteio": None, "lutas": [], "revisao": revisao, "atualizado_em": None}


def obter() -> dict:
    get_db().torneio.update_one({"_id": _ID}, {"$setOnInsert": {k: v for k, v in _novo().items() if k != "_id"}}, upsert=True)
    doc = get_db().torneio.find_one({"_id": _ID})
    doc.setdefault("revisao", 0)
    return doc


def _salvar(doc: dict) -> dict:
    doc["atualizado_em"] = agora()
    get_db().torneio.replace_one({"_id": _ID}, doc, upsert=True)
    return doc


def _exigir_etapa(doc: dict, *etapas: str, mensagem: str) -> None:
    if doc["etapa"] not in etapas:
        raise ErroAPI(mensagem, 409)


def _tudo_revelado(doc: dict) -> bool:
    s = doc["sorteio"]
    return s is not None and s["revelados"] >= len(s["itens"])


def _novo_sorteio(numero: int) -> dict:
    ids = [e["_id"] for e in get_db().equipes.find({}, {"_id": 1})]
    if len(ids) < 2:
        raise ErroAPI("Cadastre pelo menos 2 equipes antes do sorteio.", 409)
    primeira = ch.sortear_primeira_fase(ids, random.SystemRandom())
    return {"numero": numero, "primeira_fase": primeira, "itens": ch.itens_de_revelacao(primeira), "revelados": 0}


def iniciar_sorteio() -> dict:
    with trava:
        doc = obter()
        _exigir_etapa(doc, "cadastro", mensagem="O sorteio já foi iniciado.")
        doc["sorteio"], doc["etapa"] = _novo_sorteio(1), "sorteio"
        return _salvar(doc)


def revelar_proximo() -> dict:
    with trava:
        doc = obter()
        _exigir_etapa(doc, "sorteio", mensagem="Não há sorteio em andamento.")
        if _tudo_revelado(doc):
            raise ErroAPI("O sorteio já foi todo revelado.", 409)
        item = doc["sorteio"]["itens"][doc["sorteio"]["revelados"]]
        doc["sorteio"]["revelados"] += 1
        _salvar(doc)
        return item


def sortear_de_novo() -> dict:
    with trava:
        doc = obter()
        _exigir_etapa(doc, "sorteio", mensagem="A chave já está travada.")
        if not _tudo_revelado(doc):
            raise ErroAPI("Revele o sorteio atual até o fim antes de sortear de novo.", 409)
        doc["sorteio"] = _novo_sorteio(doc["sorteio"]["numero"] + 1)
        return _salvar(doc)


def confirmar_inicio() -> dict:
    with trava:
        doc = obter()
        _exigir_etapa(doc, "sorteio", mensagem="Não há sorteio para confirmar.")
        if not _tudo_revelado(doc):
            raise ErroAPI("Revele o sorteio até o fim antes de confirmar o início.", 409)
        doc["lutas"], doc["etapa"] = ch.montar_lutas(doc["sorteio"]["primeira_fase"]), "lutas"
        return _salvar(doc)


def _atualizar_fim_do_torneio(doc: dict) -> None:
    doc["etapa"] = "encerrado" if ch.podio(doc["lutas"])["primeiro"] else "lutas"


def _conferir_ponto_de_vista(doc: dict, luta_id: str | None, revisao: int) -> dict | None:
    """O professor agiu vendo a luta `luta_id` na revisão `revisao`; recusa se algo mudou desde então.

    A revisão só aumenta (ações e desfazer), então um pedido repetido ou atrasado nunca vale para
    outra luta nem para outro momento da mesma luta."""
    atual = ch.luta_atual(doc["lutas"])
    if (atual["id"] if atual else None) != luta_id:
        raise ErroAPI("A luta mudou. Confira o placar e tente de novo.", 409)
    if revisao != doc["revisao"]:
        raise ErroAPI("O placar mudou. Confira e tente de novo.", 409)
    return atual


def aplicar_acao(acao: dict, luta_id: str, revisao: int) -> dict:
    """Aplica uma ação do professor na luta atual e devolve a luta atualizada."""
    with trava:
        doc = obter()
        _exigir_etapa(doc, "lutas", mensagem="Não há luta em andamento.")
        luta = _conferir_ponto_de_vista(doc, luta_id, revisao)
        if luta is None:
            raise ErroAPI("Não há luta em andamento.", 409)
        nova = {k: acao[k] for k in _CAMPOS_ACAO if k in acao}
        nova["em"] = agora()
        validar(luta["acoes"], nova)
        luta["acoes"].append(nova)
        estado = calcular(luta["acoes"], nova["em"])
        if estado["status"] == "encerrada":
            luta.update(yukos=estado["yukos"], motivo=estado["motivo"], encerrada_em=estado["encerrada_em"])
            ch.registrar_resultado(doc["lutas"], luta["id"], estado["vencedor"],
                                   eliminar_perdedor_da_competicao=estado["eliminar_perdedor"])
            _atualizar_fim_do_torneio(doc)
        doc["revisao"] += 1
        _salvar(doc)
        return luta


def _remover_ultima_acao(acoes: list[dict]) -> None:
    """Remove a última ação do professor deixando o cronômetro como estava naquele instante.

    Se a ação removida tinha parado o relógio (Yukô, fim de round, pausa, fim da luta), o relógio
    fica pausado no instante dela, em vez de "correr" todo o tempo que passou até o desfazer.
    A pausa automática faz parte desse desfazer: um novo desfazer a remove junto com a ação anterior."""
    while acoes and acoes[-1].get("automatica"):
        acoes.pop()
    removida = acoes.pop()
    em = removida["em"]
    if calcular(acoes, em)["cronometro"]["correndo"] and not calcular([*acoes, removida], em)["cronometro"]["correndo"]:
        acoes.append({"tipo": "pausar", "em": em, "automatica": True})


def desfazer(luta_id: str | None, revisao: int) -> dict:
    with trava:
        doc = obter()
        _exigir_etapa(doc, "lutas", "encerrado", mensagem="Não há luta para desfazer.")
        atual = _conferir_ponto_de_vista(doc, luta_id, revisao)
        if atual is not None and atual["acoes"]:
            _remover_ultima_acao(atual["acoes"])
        else:
            encerradas = [l for l in doc["lutas"] if l["encerrada_em"] is not None]
            if not encerradas:
                raise ErroAPI("Nada para desfazer.", 409)
            ultima = max(encerradas, key=lambda l: l["encerrada_em"])
            ch.desfazer_resultado(doc["lutas"], ultima["id"])
            _remover_ultima_acao(ultima["acoes"])
            doc["etapa"] = "lutas"
        doc["revisao"] += 1
        return _salvar(doc)


def reiniciar() -> dict:
    with trava:
        return _salvar(_novo(obter()["revisao"] + 1))
