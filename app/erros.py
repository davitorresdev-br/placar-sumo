from __future__ import annotations

from flask import jsonify


class ErroAPI(Exception):
    """Erro de regra de negócio, devolvido ao front como {"mensagem": ...}."""

    def __init__(self, mensagem: str, status: int = 400):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status = status


def registrar(app) -> None:
    @app.errorhandler(ErroAPI)
    def _erro_api(e: ErroAPI):
        return jsonify(mensagem=e.mensagem), e.status

    @app.errorhandler(404)
    def _nao_encontrado(_):
        return jsonify(mensagem="Rota não encontrada."), 404

    @app.errorhandler(405)
    def _metodo(_):
        return jsonify(mensagem="Método não permitido."), 405

    @app.errorhandler(500)
    def _interno(e):
        app.logger.exception("Erro interno: %s", e)
        return jsonify(mensagem="Erro interno no servidor. Tente novamente."), 500
