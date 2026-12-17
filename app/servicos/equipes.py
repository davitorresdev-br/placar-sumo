"""Cadastro das equipes (feito pela organização) e códigos de equipe para o cadastro do líder."""

from __future__ import annotations

import secrets

from pymongo.errors import DuplicateKeyError

from ..db import get_db, novo_id
from ..erros import ErroAPI
from . import torneio

ALFABETO_CODIGO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_CAMPOS = ("nome", "lider_nome", "lider_email")
_TRAVADO = "As equipes não podem mais ser incluídas ou removidas depois do sorteio."


def novo_codigo() -> str:
    return "".join(secrets.choice(ALFABETO_CODIGO) for _ in range(6))


def normalizar_email(email: str) -> str:
    return "".join(str(email or "").split()).lower()


def preparar_indices(db) -> None:
    db.equipes.create_index("nome", unique=True, name="nome_unico")
    db.equipes.create_index("lider_email", unique=True, name="lider_email_unico")


def _limpar(dados: dict, campos=_CAMPOS) -> dict:
    limpos = {}
    for campo in campos:
        if campo in dados:
            valor = normalizar_email(dados[campo]) if campo == "lider_email" else " ".join(str(dados[campo] or "").split())
            if not valor:
                raise ErroAPI("Preencha nome da equipe, nome e e-mail do líder.", 400)
            if campo == "lider_email" and "@" not in valor:
                raise ErroAPI("Informe um e-mail válido para o líder.", 400)
            limpos[campo] = valor
    return limpos


def _checar_duplicados(limpos: dict, ignorar_id: str | None = None) -> None:
    filtro_outros = {"_id": {"$ne": ignorar_id}}
    if "lider_email" in limpos and get_db().equipes.find_one({**filtro_outros, "lider_email": limpos["lider_email"]}):
        raise ErroAPI("Este e-mail já é líder de outra equipe.", 409)
    if "nome" in limpos and get_db().equipes.find_one({**filtro_outros, "nome": limpos["nome"]}):
        raise ErroAPI("Já existe uma equipe com este nome.", 409)


def _gravar(funcao, limpos: dict, ignorar_id: str | None = None):
    _checar_duplicados(limpos, ignorar_id)
    try:
        return funcao()
    except DuplicateKeyError as erro:  # corrida entre dois cadastros simultâneos
        raise ErroAPI("Já existe uma equipe com este nome ou e-mail de líder.", 409) from erro


def _exigir_cadastro() -> None:
    if torneio.obter()["etapa"] != "cadastro":
        raise ErroAPI(_TRAVADO, 409)


def listar() -> list[dict]:
    return list(get_db().equipes.find().sort("nome", 1))


def obter(equipe_id: str) -> dict:
    equipe = get_db().equipes.find_one({"_id": equipe_id})
    if equipe is None:
        raise ErroAPI("Equipe não encontrada.", 404)
    return equipe


def criar(dados: dict) -> dict:
    _exigir_cadastro()
    limpos = _limpar({c: dados.get(c) for c in _CAMPOS})
    equipe = {"_id": novo_id(), **limpos, "codigo": novo_codigo()}
    _gravar(lambda: get_db().equipes.insert_one(equipe), limpos)
    return equipe


def editar(equipe_id: str, dados: dict) -> dict:
    anterior = obter(equipe_id)
    limpos = _limpar(dados)
    if "nome" in limpos and torneio.obter()["etapa"] != "cadastro":
        raise ErroAPI("O nome da equipe não pode mudar depois do sorteio.", 409)
    if limpos:
        _gravar(lambda: get_db().equipes.update_one({"_id": equipe_id}, {"$set": limpos}), limpos, equipe_id)
    if limpos.get("lider_email", anterior["lider_email"]) != anterior["lider_email"]:
        get_db().lideres.delete_many({"equipe_id": equipe_id})  # o novo líder cria a própria conta
    return obter(equipe_id)


def remover(equipe_id: str) -> None:
    _exigir_cadastro()
    obter(equipe_id)
    get_db().equipes.delete_one({"_id": equipe_id})
    get_db().lideres.delete_many({"equipe_id": equipe_id})


def importar_iniciais(lista: list[dict]) -> int:
    """Cadastra a lista inicial de equipes uma única vez, e só com o banco ainda sem equipes.

    Depois da primeira vez fica uma marca no banco: se a organização apagar equipes, reiniciar o
    servidor não as traz de volta."""
    if get_db().config.find_one({"_id": "importacao_inicial"}) is not None:
        return 0
    criadas = [criar(dados) for dados in lista] if get_db().equipes.count_documents({}) == 0 else []
    get_db().config.insert_one({"_id": "importacao_inicial", "equipes": len(criadas)})
    return len(criadas)


def gerar_novo_codigo(equipe_id: str) -> str:
    atual = obter(equipe_id)["codigo"]
    codigo = novo_codigo()
    while codigo == atual:
        codigo = novo_codigo()
    get_db().equipes.update_one({"_id": equipe_id}, {"$set": {"codigo": codigo}})
    return codigo
