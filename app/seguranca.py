"""Sessão, permissões e limite de tentativas."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from functools import wraps

from flask import current_app, g, request, session

from .db import get_db
from .erros import ErroAPI

SEM_SESSAO = "Sessão inválida ou expirada. Entre novamente."
SEM_PERMISSAO = "Você não tem permissão para esta ação."


class LimitadorTentativas:
    """N falhas por chave dentro de uma janela de tempo (em memória: um processo só)."""

    def __init__(self, maximo: int, janela_segundos: int):
        self.maximo = maximo
        self.janela = janela_segundos
        self._falhas: dict[str, deque] = defaultdict(deque)
        self._trava = threading.Lock()

    def _limpar(self, chave: str, agora: float) -> deque:
        fila = self._falhas[chave]
        while fila and agora - fila[0] > self.janela:
            fila.popleft()
        return fila

    def bloqueado(self, chave: str) -> bool:
        with self._trava:
            return len(self._limpar(chave, time.monotonic())) >= self.maximo

    def registrar_falha(self, chave: str) -> None:
        with self._trava:
            self._limpar(chave, time.monotonic()).append(time.monotonic())

    def zerar(self, chave: str) -> None:
        with self._trava:
            self._falhas.pop(chave, None)


def registrar_limitadores(app) -> None:
    app.extensions["limitadores"] = {
        "login": LimitadorTentativas(maximo=8, janela_segundos=15 * 60),
        "cadastro": LimitadorTentativas(maximo=10, janela_segundos=15 * 60),
    }


def limitador(nome: str) -> LimitadorTentativas:
    return current_app.extensions["limitadores"][nome]


def ip() -> str:
    return request.remote_addr or "?"


def iniciar_sessao(papel: str, lider_id: str | None = None) -> None:
    session.clear()
    session.permanent = True
    session["papel"] = papel
    if lider_id:
        session["lider_id"] = lider_id


def lider_atual() -> dict | None:
    """Conta do líder logado (com a equipe), ou None se a sessão não for de um líder válido."""
    if "lider" not in g:
        g.lider = None
        if session.get("papel") == "lider":
            lider = get_db().lideres.find_one({"_id": session.get("lider_id")})
            equipe = get_db().equipes.find_one({"_id": lider["equipe_id"]}) if lider else None
            if lider and equipe:
                g.lider = {**lider, "equipe": equipe}
            else:
                session.clear()
    return g.lider


def papel_atual() -> str | None:
    if session.get("papel") == "responsavel":
        return "responsavel"
    return "lider" if lider_atual() else None


def _exigir(papel: str):
    def deco(f):
        @wraps(f)
        def interno(*args, **kwargs):
            atual = papel_atual()
            if atual is None:
                raise ErroAPI(SEM_SESSAO, 401)
            if atual != papel:
                raise ErroAPI(SEM_PERMISSAO, 403)
            return f(*args, **kwargs)
        return interno
    return deco


exigir_responsavel = _exigir("responsavel")
exigir_lider = _exigir("lider")


def corpo_json() -> dict:
    dados = request.get_json(silent=True)
    if not isinstance(dados, dict):
        raise ErroAPI("Envie os dados em JSON.", 400)
    return dados
