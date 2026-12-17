"""Motor de uma luta de Robô Sumô (itens 4 a 8 das regras oficiais).

O estado nunca é guardado pronto: ele é recalculado a partir da lista de ações (cada uma com o
instante "em", em segundos) e do instante atual. Assim o cronômetro é o mesmo em qualquer tela,
sobrevive a recarregar a página ou reiniciar o servidor, e "desfazer" é só remover a última ação.
"""

from __future__ import annotations

from ..erros import ErroAPI

DURACAO_ROUND = 60
EXTENSAO = 30
PREPARO = 5
INTERVALO = 30
MAX_ROUNDS = 3

_ATIVO = ("preparando", "correndo", "pausada", "esgotado")
_PONTUAVEL = ("correndo", "pausada", "esgotado")
_ENTRE_ROUNDS = ("aguardando", "intervalo", "aguardando_round")
_COM_EQUIPE = ("yuko", "violacao", "decisao_juizes", "desclassificar", "lesao", "wo")
_TIPOS = ("iniciar_round", "pausar", "retomar", "estender", "round_sem_vencedor", *_COM_EQUIPE)


def _outro(lado: str) -> str:
    return "b" if lado == "a" else "a"


class _Luta:
    def __init__(self):
        self.fase = "aguardando"
        self.rounds: list[dict] = []
        self.yukos = {"a": 0, "b": 0}
        self.violacoes = {"a": 0, "b": 0}
        self.duracao = DURACAO_ROUND
        self.acumulado = 0.0
        self.inicio_segmento: float | None = None
        self.preparo_ate: float | None = None
        self.intervalo_ate: float | None = None
        self.vencedor: str | None = None
        self.motivo: str | None = None
        self.eliminar_perdedor = False
        self.encerrada_em: float | None = None

    # ---------------------------------------------------------------- tempo

    def corrido(self, t: float) -> float:
        extra = (t - self.inicio_segmento) if self.inicio_segmento is not None else 0.0
        return min(self.duracao, self.acumulado + extra)

    def _parar_relogio(self, t: float) -> None:
        self.acumulado = self.corrido(t)
        self.inicio_segmento = None

    def avancar(self, t: float) -> None:
        """Aplica as mudanças que só dependem do tempo passar."""
        if self.fase == "preparando" and t >= self.preparo_ate:
            self.fase, self.inicio_segmento = "correndo", self.preparo_ate
        if self.fase == "correndo" and self.corrido(t) >= self.duracao:
            self.acumulado, self.inicio_segmento, self.fase = float(self.duracao), None, "esgotado"
        if self.fase == "intervalo" and t >= self.intervalo_ate:
            self.fase = "aguardando_round"

    # ---------------------------------------------------------------- ações

    def aplicar(self, acao: dict) -> None:
        tipo, t = acao.get("tipo"), float(acao["em"])
        if tipo not in _TIPOS:
            raise ErroAPI("Ação desconhecida.", 400)
        equipe = acao.get("equipe")
        if tipo in _COM_EQUIPE and equipe not in ("a", "b"):
            raise ErroAPI("Informe a equipe (a ou b).", 400)
        self.avancar(t)
        if self.fase == "encerrada":
            raise ErroAPI("A luta já terminou.", 409)
        getattr(self, f"_{tipo}")(t, equipe, acao)

    def _iniciar_round(self, t, _equipe, _acao):
        if self.fase not in _ENTRE_ROUNDS or len(self.rounds) >= MAX_ROUNDS:
            raise ErroAPI("Não é possível iniciar um round agora.", 409)
        self.rounds.append({"vencedor": None, "estendido": False})
        self.duracao, self.acumulado, self.inicio_segmento = DURACAO_ROUND, 0.0, None
        self.preparo_ate, self.intervalo_ate, self.fase = t + PREPARO, None, "preparando"

    def _pausar(self, t, _equipe, _acao):
        if self.fase != "correndo":
            raise ErroAPI("Só dá para pausar com o round em andamento.", 409)
        self._parar_relogio(t)
        self.fase = "pausada"

    def _retomar(self, t, _equipe, _acao):
        if self.fase != "pausada":
            raise ErroAPI("A luta não está pausada.", 409)
        self.inicio_segmento, self.fase = t, "correndo"

    def _estender(self, t, _equipe, _acao):
        if self.fase not in _PONTUAVEL:
            raise ErroAPI("Só dá para estender um round em andamento.", 409)
        if self.rounds[-1]["estendido"]:
            raise ErroAPI("Este round já foi estendido.", 409)
        self.rounds[-1]["estendido"] = True
        self.duracao = DURACAO_ROUND + EXTENSAO
        if self.fase == "esgotado":
            self.inicio_segmento, self.fase = t, "correndo"

    def _exigir_round(self):
        if self.fase not in _PONTUAVEL:
            raise ErroAPI("Não há round em andamento.", 409)

    def _yuko(self, t, equipe, _acao):
        self._exigir_round()
        self.rounds[-1]["vencedor"] = equipe
        self.yukos[equipe] += 1
        self._fechar_round(t)

    def _round_sem_vencedor(self, t, _equipe, _acao):
        self._exigir_round()
        self._fechar_round(t)

    def _fechar_round(self, t):
        self._parar_relogio(t)
        a, b = self.yukos["a"], self.yukos["b"]
        if max(a, b) >= 2:
            self._encerrar(t, "a" if a > b else "b", "normal")
        elif len(self.rounds) >= MAX_ROUNDS:
            if a != b:
                self._encerrar(t, "a" if a > b else "b", "normal")
            else:
                self.fase = "decisao_juizes"
        else:
            self.fase, self.intervalo_ate = "intervalo", t + INTERVALO

    def _violacao(self, t, equipe, _acao):
        self.violacoes[equipe] += 1
        if self.violacoes[equipe] % 2 == 0:
            adversario = _outro(equipe)
            self.yukos[adversario] += 1
            if self.yukos[adversario] >= 2:
                self._encerrar(t, adversario, "normal")
            elif self.fase == "decisao_juizes" and self.yukos["a"] != self.yukos["b"]:
                # os 3 rounds já acabaram empatados: com um Yukô a mais, vence quem o tem (item 4.3)
                self._encerrar(t, "a" if self.yukos["a"] > self.yukos["b"] else "b", "normal")

    def _decisao_juizes(self, t, equipe, _acao):
        self.yukos[equipe] += 1
        self._encerrar(t, equipe, "juizes")

    def _desclassificar(self, t, equipe, _acao):
        adversario = _outro(equipe)
        self.yukos[adversario] = 2
        self._encerrar(t, adversario, "desclassificacao")

    def _lesao(self, t, equipe, acao):
        adversario = _outro(equipe)
        estendido = self.fase in _ATIVO and self.rounds[-1]["estendido"]
        self.yukos[adversario] = min(2, self.yukos[adversario] + 1) if estendido else 2
        self.eliminar_perdedor = bool(acao.get("proposital"))
        self._encerrar(t, adversario, "lesao")

    def _wo(self, t, equipe, _acao):
        if self.fase != "aguardando" or self.rounds:
            raise ErroAPI("W.O. só pode ser marcado antes do início da luta.", 409)
        adversario = _outro(equipe)
        self.yukos = {adversario: 2, equipe: 0}
        self._encerrar(t, adversario, "wo")

    def _encerrar(self, t, vencedor, motivo):
        self._parar_relogio(t)
        self.fase, self.vencedor, self.motivo, self.encerrada_em = "encerrada", vencedor, motivo, t

    # ---------------------------------------------------------------- saída

    def retrato(self, t: float) -> dict:
        self.avancar(t)
        if self.fase in ("aguardando", "intervalo", "aguardando_round"):
            cronometro = {"duracao": DURACAO_ROUND, "restante": DURACAO_ROUND, "correndo": False}
        else:
            restante = max(0.0, self.duracao - self.corrido(t))
            cronometro = {"duracao": self.duracao, "restante": restante, "correndo": self.fase == "correndo"}
        proximo = 1 if self.fase in _ENTRE_ROUNDS and len(self.rounds) < MAX_ROUNDS else 0
        return {
            "status": "andamento" if self.fase == "correndo" else self.fase,
            "round": len(self.rounds) + proximo,
            "rounds": [dict(r) for r in self.rounds],
            "yukos": dict(self.yukos),
            "violacoes": dict(self.violacoes),
            "cronometro": cronometro,
            "preparo_ate": self.preparo_ate if self.fase == "preparando" else None,
            "intervalo_ate": self.intervalo_ate if self.fase == "intervalo" else None,
            "vencedor": self.vencedor,
            "motivo": self.motivo,
            "eliminar_perdedor": self.eliminar_perdedor,
            "encerrada_em": self.encerrada_em,
        }


def _reduzir(acoes: list[dict]) -> _Luta:
    luta = _Luta()
    for acao in acoes:
        luta.aplicar(acao)
    return luta


def calcular(acoes: list[dict], agora: float) -> dict:
    return _reduzir(acoes).retrato(agora)


def validar(acoes: list[dict], acao: dict) -> None:
    """Lança ErroAPI se `acao` não cabe no estado da luta no instante dela."""
    _reduzir(acoes).aplicar(acao)
