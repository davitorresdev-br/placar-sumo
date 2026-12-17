"""Contas dos líderes: cadastro com e-mail + código da equipe, login e remoção."""

from __future__ import annotations

from pymongo.errors import DuplicateKeyError
from werkzeug.security import check_password_hash, generate_password_hash

from ..db import agora, get_db, novo_id
from ..erros import ErroAPI
from .equipes import normalizar_email

NAO_CONFERE = "E-mail ou código da equipe não conferem. Procure a organização."
JA_TEM_LIDER = "Esta equipe já tem um líder cadastrado. Procure a organização."
SENHA_MINIMA = 6


def preparar_indices(db) -> None:
    db.lideres.create_index("email", unique=True, name="email_unico")
    db.lideres.create_index("equipe_id", unique=True, name="equipe_unica")


def equipe_publica(equipe: dict) -> dict:
    return {"id": equipe["_id"], "nome": equipe["nome"]}


def verificar_codigo(email: str, codigo: str) -> dict:
    """Equipe cujo líder é `email` e cujo código é `codigo`; erro se não conferir ou já tiver conta."""
    codigo = "".join(str(codigo or "").split()).upper()
    equipe = get_db().equipes.find_one({"lider_email": normalizar_email(email), "codigo": codigo})
    if equipe is None or not codigo:
        raise ErroAPI(NAO_CONFERE, 400)
    if get_db().lideres.find_one({"equipe_id": equipe["_id"]}):
        raise ErroAPI(JA_TEM_LIDER, 409)
    return equipe


def cadastrar(email: str, codigo: str, senha: str) -> tuple[dict, dict]:
    equipe = verificar_codigo(email, codigo)
    if len(str(senha or "")) < SENHA_MINIMA:
        raise ErroAPI(f"A senha precisa ter pelo menos {SENHA_MINIMA} caracteres.", 400)
    lider = {"_id": novo_id(), "email": equipe["lider_email"], "equipe_id": equipe["_id"],
             "senha_hash": generate_password_hash(senha), "criado_em": agora()}
    try:
        get_db().lideres.insert_one(lider)
    except DuplicateKeyError as erro:
        raise ErroAPI(JA_TEM_LIDER, 409) from erro
    return lider, equipe


def autenticar(email: str, senha: str) -> dict | None:
    lider = get_db().lideres.find_one({"email": normalizar_email(email)})
    if lider and check_password_hash(lider["senha_hash"], str(senha or "")):
        return lider
    return None


def apagar_conta_da_equipe(equipe_id: str) -> bool:
    return get_db().lideres.delete_one({"equipe_id": equipe_id}).deleted_count > 0


def equipes_com_conta() -> set[str]:
    return {l["equipe_id"] for l in get_db().lideres.find({}, {"equipe_id": 1})}
