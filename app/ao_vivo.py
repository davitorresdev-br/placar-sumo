"""Atualização ao vivo (Server-Sent Events).

Quem está numa tela (telão, painel, líder, chave) abre GET /api/ao-vivo e recebe um aviso sempre que
o estado do torneio muda. O aviso só diz que mudou; a tela busca GET /api/estado de novo, então nada
sensível trafega aqui. Também avisamos nos instantes em que o status muda só com o tempo (fim do
preparo de 5 s, fim do cronômetro, fim do intervalo), para as telas trocarem de status sem clique.

Um único processo (Discloud) com gevent: cada conexão aberta é um greenlet, não uma thread.
"""

from __future__ import annotations

import json
import queue
import threading
import time

from flask import Blueprint, Response, request

from .erros import ErroAPI

bp = Blueprint("ao_vivo", __name__)

PING_S = 20
DURACAO_MAX_S = 30 * 60
LIMITE_CONEXOES = 2000


class Transmissor:
    def __init__(self, limite: int = LIMITE_CONEXOES):
        self._inscritos: set[queue.Queue] = set()
        self._trava = threading.Lock()
        self.limite = limite
        self.versao = 0

    def inscrever(self) -> queue.Queue | None:
        with self._trava:
            if len(self._inscritos) >= self.limite:
                return None
            q: queue.Queue = queue.Queue(maxsize=50)
            self._inscritos.add(q)
            return q

    def sair(self, q: queue.Queue) -> None:
        with self._trava:
            self._inscritos.discard(q)

    def publicar(self, tipo: str = "estado") -> None:
        with self._trava:
            self.versao += 1
            evento = {"tipo": tipo, "versao": self.versao}
            for q in self._inscritos:
                try:
                    q.put_nowait(evento)
                except queue.Full:
                    pass  # cliente lento: ele busca tudo de novo no próximo aviso

    def agendar(self, atraso_s: float) -> None:
        """Publica um aviso daqui a `atraso_s` segundos (+0,2 s de folga)."""
        if 0 < atraso_s < 10 * 60:
            timer = threading.Timer(atraso_s + 0.2, self.publicar)
            timer.daemon = True
            timer.start()


transmissor = Transmissor()


def agendar_mudancas_de_tempo(estado_luta: dict, agora: float) -> None:
    alvos = [estado_luta.get("preparo_ate"), estado_luta.get("intervalo_ate")]
    cron = estado_luta["cronometro"]
    if cron["correndo"]:
        alvos.append(agora + cron["restante"])
    elif estado_luta.get("preparo_ate"):
        alvos.append(estado_luta["preparo_ate"] + cron["restante"])
    for alvo in alvos:
        if alvo:
            transmissor.agendar(alvo - agora)


def _sse(evento: str, dados: dict) -> str:
    return f"event: {evento}\ndata: {json.dumps(dados, ensure_ascii=False)}\n\n"


@bp.get("/ao-vivo")
def fluxo():
    q = transmissor.inscrever()
    if q is None:
        raise ErroAPI("Muitas pessoas conectadas agora. A página continua atualizando a cada 30 segundos.", 503)

    def gerar():
        inicio = time.monotonic()
        try:
            yield "retry: 5000\n\n"
            yield _sse("conectado", {"versao": transmissor.versao})
            while time.monotonic() - inicio < DURACAO_MAX_S:
                try:
                    evento = q.get(timeout=PING_S)
                except queue.Empty:
                    yield ": ping\n\n"
                    continue
                yield _sse("atualizacao", evento)
        finally:
            transmissor.sair(q)

    return Response(gerar(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


def registrar(app) -> None:
    app.register_blueprint(bp, url_prefix="/api")

    @app.after_request
    def avisar_mudanca(resp):
        if request.method in ("POST", "PATCH", "DELETE") and resp.status_code < 400 and request.path.startswith("/api/painel/"):
            transmissor.publicar("estado")
        return resp
