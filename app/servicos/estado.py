"""Retrato público do torneio: o que o telão, a chave, o painel e o líder enxergam.

Nunca inclui código de equipe, e-mail/nome do líder, nem partes do sorteio ainda não reveladas.
"""

from __future__ import annotations

from ..db import get_db
from ..regras import chave as ch
from ..regras.luta import calcular


def _luta_publica(luta: dict | None) -> dict | None:
    if luta is None:
        return None
    publica = {k: v for k, v in luta.items() if k not in ("acoes", "eliminado")}
    publica["acoes_count"] = len(luta["acoes"])
    return publica


def montar(doc: dict, agora: float) -> dict:
    equipes = {e["_id"]: {"nome": e["nome"]} for e in get_db().equipes.find()}
    sorteio = None
    if doc["etapa"] == "sorteio" and doc["sorteio"]:
        s = doc["sorteio"]
        sorteio = {"numero": s["numero"], "revelados": s["itens"][: s["revelados"]], "total": len(s["itens"])}
    retrato = {"agora": agora, "revisao": doc.get("revisao", 0), "etapa": doc["etapa"], "equipes": equipes, "sorteio": sorteio, "lutas": [],
               "atual": None, "proxima": None, "ultima_encerrada": None, "podio": None}
    lutas = doc["lutas"]
    if not lutas:
        return retrato
    atual = ch.luta_atual(lutas)
    encerradas = [l for l in lutas if l["encerrada_em"] is not None]
    retrato.update(
        lutas=[_luta_publica(l) for l in lutas],
        atual={"luta": _luta_publica(atual), "estado": calcular(atual["acoes"], agora)} if atual else None,
        proxima=_luta_publica(ch.proxima_luta(lutas) if atual else None),
        ultima_encerrada=_luta_publica(max(encerradas, key=lambda l: l["encerrada_em"])) if encerradas else None,
        podio=ch.podio(lutas),
    )
    return retrato
