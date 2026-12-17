"""Login do Responsável pelas Lutas e cadastro/login dos líderes."""

from __future__ import annotations

import hmac

from flask import Blueprint, current_app, jsonify, session

from ..erros import ErroAPI
from ..seguranca import SEM_SESSAO, corpo_json, iniciar_sessao, ip, lider_atual, limitador, papel_atual
from ..servicos import contas
from ..servicos.equipes import normalizar_email

bp = Blueprint("contas", __name__)
MUITAS_TENTATIVAS = "Muitas tentativas. Aguarde alguns minutos."


def _checar_bloqueio(nome: str, chave: str) -> None:
    if limitador(nome).bloqueado(chave):
        raise ErroAPI(MUITAS_TENTATIVAS, 429)


@bp.post("/auth/responsavel")
def entrar_responsavel():
    dados = corpo_json()
    usuario, senha = str(dados.get("usuario", "")), str(dados.get("senha", ""))
    esperado_usuario = current_app.config.get("RESPONSAVEL_USUARIO")
    esperada_senha = current_app.config.get("RESPONSAVEL_SENHA")
    if not esperado_usuario or not esperada_senha:
        raise ErroAPI("O login do Responsável não foi configurado no servidor.", 503)
    chave = f"{ip()}|responsavel"
    _checar_bloqueio("login", chave)
    ok_usuario = hmac.compare_digest(usuario.strip().encode(), esperado_usuario.encode())
    ok_senha = hmac.compare_digest(senha.encode(), esperada_senha.encode())
    if not (ok_usuario and ok_senha):
        limitador("login").registrar_falha(chave)
        raise ErroAPI("Usuário ou senha incorretos.", 401)
    limitador("login").zerar(chave)
    iniciar_sessao("responsavel")
    return jsonify(papel="responsavel", equipe=None)


def _verificar(dados: dict) -> dict:
    chave = ip()
    _checar_bloqueio("cadastro", chave)
    try:
        return contas.verificar_codigo(dados.get("email"), dados.get("codigo"))
    except ErroAPI as erro:
        if erro.status == 400:
            limitador("cadastro").registrar_falha(chave)
        raise


@bp.post("/auth/lider/verificar")
def verificar_lider():
    equipe = _verificar(corpo_json())
    return jsonify(equipe=contas.equipe_publica(equipe))


@bp.post("/auth/lider/cadastro")
def cadastrar_lider():
    dados = corpo_json()
    _verificar(dados)
    lider, equipe = contas.cadastrar(dados.get("email"), dados.get("codigo"), dados.get("senha"))
    iniciar_sessao("lider", lider["_id"])
    return jsonify(papel="lider", equipe=contas.equipe_publica(equipe)), 201


@bp.post("/auth/lider/entrar")
def entrar_lider():
    dados = corpo_json()
    chave = f"{ip()}|{normalizar_email(dados.get('email'))}"
    _checar_bloqueio("login", chave)
    lider = contas.autenticar(dados.get("email"), dados.get("senha"))
    if lider is None:
        limitador("login").registrar_falha(chave)
        raise ErroAPI("E-mail ou senha incorretos.", 401)
    limitador("login").zerar(chave)
    iniciar_sessao("lider", lider["_id"])
    return jsonify(papel="lider", equipe=contas.equipe_publica(lider_atual()["equipe"]))


@bp.post("/auth/sair")
def sair():
    session.clear()
    return jsonify(ok=True)


@bp.get("/auth/eu")
def eu():
    papel = papel_atual()
    if papel is None:
        raise ErroAPI(SEM_SESSAO, 401)
    equipe = contas.equipe_publica(lider_atual()["equipe"]) if papel == "lider" else None
    return jsonify(papel=papel, equipe=equipe)
