"""Chave mata-mata: sorteio, byes, avanço de vencedores, 3º lugar, pódio e resumo por equipe.

Funções puras sobre listas de dicts ("Luta"). Uma Luta tem:
  id ("r{rodada}-{posicao}" ou "terceiro"), rodada (0 = primeira), posicao, fase,
  a, b (id da equipe ou None), vencedor/perdedor ("a" | "b" | None), yukos {"a", "b"},
  motivo ("normal" | "bye" | "wo" | "desclassificacao" | "lesao" | "juizes" | None),
  acoes (lista de ações da luta), encerrada_em (float | None).
"""

from __future__ import annotations

import random

from ..erros import ErroAPI

TERCEIRO = "terceiro"
_FASES = {2: "Final", 4: "Semifinal", 8: "Quartas de final", 16: "Oitavas de final"}


def tamanho_chave(n: int) -> int:
    if n < 2:
        raise ErroAPI("São necessárias pelo menos 2 equipes.", 400)
    p = 2
    while p < n:
        p *= 2
    return p


def sortear_primeira_fase(equipe_ids: list[str], rng: random.Random) -> list[list[str | None]]:
    ids = list(equipe_ids)
    p = tamanho_chave(len(ids))
    rng.shuffle(ids)
    byes = set(rng.sample(range(p // 2), p - len(ids)))
    pares, fila = [], iter(ids)
    for i in range(p // 2):
        pares.append([next(fila), None] if i in byes else [next(fila), next(fila)])
    return pares


def itens_de_revelacao(primeira_fase) -> list[dict]:
    duplas = [{"tipo": "dupla", "a": a, "b": b} for a, b in primeira_fase if b is not None]
    diretos = [{"tipo": "direto", "equipe": a} for a, b in primeira_fase if b is None]
    return duplas + diretos


def nome_fase(equipes_na_rodada: int, primeira: bool) -> str:
    return _FASES.get(equipes_na_rodada, "1ª fase")


def _nova_luta(luta_id, rodada, posicao, fase, a=None, b=None) -> dict:
    return {
        "id": luta_id, "rodada": rodada, "posicao": posicao, "fase": fase, "a": a, "b": b,
        "vencedor": None, "perdedor": None, "yukos": {"a": 0, "b": 0}, "motivo": None,
        "acoes": [], "encerrada_em": None,
    }


def _rodadas(lutas) -> int:
    return 1 + max(l["rodada"] for l in lutas if l["id"] != TERCEIRO)


def _mapa(lutas) -> dict:
    return {l["id"]: l for l in lutas}


def montar_lutas(primeira_fase) -> list[dict]:
    p = len(primeira_fase) * 2
    n = sum(1 for par in primeira_fase for x in par if x is not None)
    lutas, rodada, equipes_na_rodada = [], 0, p
    while equipes_na_rodada >= 2:
        fase = nome_fase(equipes_na_rodada, rodada == 0)
        for pos in range(equipes_na_rodada // 2):
            a, b = primeira_fase[pos] if rodada == 0 else (None, None)
            lutas.append(_nova_luta(f"r{rodada}-{pos}", rodada, pos, fase, a, b))
        rodada += 1
        equipes_na_rodada //= 2
    if n >= 4:
        lutas.append(_nova_luta(TERCEIRO, rodada - 1, 0, "Disputa de 3º lugar"))
    for luta in lutas:
        if luta["rodada"] == 0 and luta["id"] != TERCEIRO and luta["b"] is None:
            luta["motivo"] = "bye"
            _definir_vencedor(lutas, luta, "a")
    return lutas


def _outro(lado: str) -> str:
    return "b" if lado == "a" else "a"


def _destino(lutas, luta) -> tuple[dict, str] | None:
    """Luta e lado para onde vai o vencedor."""
    if luta["id"] == TERCEIRO or luta["rodada"] == _rodadas(lutas) - 1:
        return None
    seguinte = _mapa(lutas)[f"r{luta['rodada'] + 1}-{luta['posicao'] // 2}"]
    return seguinte, ("a" if luta["posicao"] % 2 == 0 else "b")


def _destino_perdedor(lutas, luta) -> tuple[dict, str] | None:
    """Perdedores das semifinais vão para a disputa de 3º lugar."""
    terceiro = _mapa(lutas).get(TERCEIRO)
    if terceiro is None or luta["id"] == TERCEIRO or luta["rodada"] != _rodadas(lutas) - 2:
        return None
    return terceiro, ("a" if luta["posicao"] == 0 else "b")


def _definir_vencedor(lutas, luta, vencedor: str) -> None:
    luta["vencedor"], luta["perdedor"] = vencedor, _outro(vencedor)
    destino = _destino(lutas, luta)
    if destino:
        seguinte, lado = destino
        seguinte[lado] = luta[vencedor]
    destino = _destino_perdedor(lutas, luta)
    if destino:
        terceiro, lado = destino
        terceiro[lado] = luta[luta["perdedor"]]
        _resolver_terceiro_por_wo(terceiro)


def _resolver_terceiro_por_wo(terceiro) -> None:
    eliminado = terceiro.get("eliminado")
    if eliminado and terceiro["a"] and terceiro["b"] and terceiro["vencedor"] is None:
        vencedor = _outro(eliminado)
        terceiro["vencedor"], terceiro["perdedor"] = vencedor, eliminado
        terceiro["yukos"] = {vencedor: 2, eliminado: 0}
        terceiro["motivo"] = "wo"


def registrar_resultado(lutas, luta_id: str, vencedor: str, eliminar_perdedor_da_competicao: bool = False) -> None:
    luta = _mapa(lutas)[luta_id]
    destino = _destino_perdedor(lutas, luta)
    if eliminar_perdedor_da_competicao and destino:
        destino[0]["eliminado"] = destino[1]
    _definir_vencedor(lutas, luta, vencedor)


def desfazer_resultado(lutas, luta_id: str) -> None:
    luta = _mapa(lutas)[luta_id]
    bloqueio = ErroAPI("Não dá para desfazer: a próxima luta do vencedor já começou.", 409)
    destinos = [d for d in (_destino(lutas, luta), _destino_perdedor(lutas, luta)) if d]
    for seguinte, _ in destinos:
        if seguinte["acoes"]:
            raise bloqueio
    for seguinte, lado in destinos:
        seguinte[lado] = None
        if seguinte["id"] == TERCEIRO and seguinte.get("eliminado") == lado:
            seguinte.pop("eliminado")
        if seguinte["id"] == TERCEIRO and seguinte["motivo"] == "wo" and not seguinte["acoes"]:
            seguinte.update(vencedor=None, perdedor=None, yukos={"a": 0, "b": 0}, motivo=None)
    luta.update(vencedor=None, perdedor=None, yukos={"a": 0, "b": 0}, motivo=None, encerrada_em=None)


def ordem_de_jogo(lutas) -> list[str]:
    jogaveis = [l for l in lutas if l["motivo"] != "bye" and l["id"] != TERCEIRO]
    jogaveis.sort(key=lambda l: (l["rodada"], l["posicao"]))
    ids = [l["id"] for l in jogaveis]
    if TERCEIRO in _mapa(lutas):
        ids.insert(len(ids) - 1, TERCEIRO)
    return ids


def _pendentes(lutas) -> list[dict]:
    mapa = _mapa(lutas)
    return [mapa[i] for i in ordem_de_jogo(lutas) if mapa[i]["vencedor"] is None]


def luta_atual(lutas) -> dict | None:
    pendentes = _pendentes(lutas)
    if pendentes and pendentes[0]["a"] and pendentes[0]["b"]:
        return pendentes[0]
    return None


def proxima_luta(lutas) -> dict | None:
    pendentes = _pendentes(lutas)
    return pendentes[1] if len(pendentes) > 1 else None


def podio(lutas) -> dict:
    final = _mapa(lutas)[f"r{_rodadas(lutas) - 1}-0"]
    resultado = {"primeiro": None, "segundo": None, "terceiro": None}
    if final["vencedor"]:
        resultado["primeiro"] = final[final["vencedor"]]
        resultado["segundo"] = final[final["perdedor"]]
    terceiro = _mapa(lutas).get(TERCEIRO)
    if terceiro is not None:
        if terceiro["vencedor"]:
            resultado["terceiro"] = terceiro[terceiro["vencedor"]]
    elif _rodadas(lutas) >= 2:
        semis = [l for l in lutas if l["rodada"] == _rodadas(lutas) - 2 and l["vencedor"] and l["motivo"] != "bye"]
        if len(semis) == 1:
            resultado["terceiro"] = semis[0][semis[0]["perdedor"]]
    return resultado


def resumo_equipe(lutas, equipe_id: str) -> dict:
    mapa = _mapa(lutas)
    ordem = ordem_de_jogo(lutas)
    pendentes = [i for i in ordem if mapa[i]["vencedor"] is None]
    caminho, proxima, perdeu = [], None, False
    for luta in sorted(lutas, key=lambda l: (l["rodada"], l["id"] == TERCEIRO, l["posicao"])):
        if equipe_id not in (luta["a"], luta["b"]):
            continue
        lado = "a" if luta["a"] == equipe_id else "b"
        if luta["vencedor"] is None:
            proxima = proxima or luta
            caminho.append({"fase": luta["fase"], "resultado": "atual"})
        elif luta["motivo"] == "bye":
            caminho.append({"fase": luta["fase"], "resultado": "direto"})
        else:
            venceu = luta["vencedor"] == lado
            perdeu = perdeu or not venceu
            caminho.append({"fase": luta["fase"], "resultado": "venceu" if venceu else "perdeu"})
    if proxima and proxima["id"] != TERCEIRO:
        for rodada in range(proxima["rodada"] + 1, _rodadas(lutas)):
            caminho.append({"fase": mapa[f"r{rodada}-0"]["fase"], "resultado": "futura"})
    atual = luta_atual(lutas)
    resumo = {"proxima": None, "faltam": None, "eh_a_vez": False, "eliminada": perdeu and proxima is None, "caminho": caminho}
    if proxima:
        lado = "a" if proxima["a"] == equipe_id else "b"
        resumo["proxima"] = {"luta_id": proxima["id"], "fase": proxima["fase"], "adversario": proxima[_outro(lado)]}
        resumo["faltam"] = pendentes.index(proxima["id"])
        resumo["eh_a_vez"] = atual is not None and atual["id"] == proxima["id"]
    return resumo
