"""Análise de chuva para Louveira (SP). Gera analise/relatorio.md.

Pergunta: partindo de um momento sem chuva, qual a chance de chover nas
próximas 3, 6 e 12 horas quando uma condição acontece (pressão caindo, vento
sul, umidade alta etc.), comparada com a chance normal para os mesmos meses
e horários?

Duas bases:
1. Histórico regional: condições medidas no aeroporto de Viracopos (METAR) e
   chuva medida no pluviômetro mais próximo de Louveira que estiver funcionando.
2. A estação da Prefeitura (data/historico.csv), à medida que o histórico cresce.
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime, timedelta
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

from atualiza_regiao import OM_MODELOS, TZ, ler_fonte, outras_previsoes, previsao_hoje_amanha, previsao_proximas_horas

RAIZ = Path(__file__).resolve().parent
HISTORICO = RAIZ / "data" / "historico.csv"
FALHAS = RAIZ / "data" / "falhas.csv"
POSTOS = RAIZ / "data" / "historico_regiao" / "postos_pluviometricos.csv"
SAIDA = RAIZ / "analise" / "relatorio.md"
FONTES = RAIZ / "analise" / "fontes.json"

HORIZONTES = [3, 6, 12]
LIMIAR_CHUVA_MM = 0.2  # menor quantidade que um pluviômetro registra
MIN_HORAS, MIN_DIAS, MIN_CHUVAS = 30, 10, 5  # amostra mínima para tirar conclusão
# Pluviômetro de referência: o mais próximo de Louveira com dado naquela hora.
ORDEM_PLUVIOMETROS = ["352730601A", "IAC-Jundiaí - SP", "355670101A", "2346469", "352590404A", "352590402A"]
SETORES = ["N", "NE", "L", "SE", "S", "SO", "O", "NO"]
NOMES_SETOR = {"N": "norte", "NE": "nordeste", "L": "leste", "SE": "sudeste",
               "S": "sul", "SO": "sudoeste", "O": "oeste", "NO": "noroeste"}
DESTAQUES = [("Pressão caindo em 3 h", "Vento de sul"), ("Pressão caindo em 24 h", "Vento de sul"),
             ("Pressão caindo em 3 h", "Umidade alta"), ("Vento de sul", "Queda de temperatura")]


# ---------------------------------------------------------------- formatação
def fmt_int(n) -> str:
    return f"{int(n):,}".replace(",", ".")


def fmt_pct(x) -> str:
    return "–" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{100 * x:.0f}%"


def fmt_num(x, casas=1) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "–"
    return f"{x:.{casas}f}".replace(".", ",")


def fmt_tempo(dias: float) -> str:
    if dias is None or math.isinf(dias) or math.isnan(dias):
        return "não dá para estimar"
    if dias <= 0:
        return "já tem amostra"
    if dias < 45:
        return f"≈ {math.ceil(dias)} dias"
    if dias < 730:
        return f"≈ {math.ceil(dias / 30)} meses"
    return f"≈ {dias / 365:.0f} anos".replace(".", ",")


def tabela(cabecalho: list[str], linhas: list[list[str]]) -> str:
    out = ["| " + " | ".join(cabecalho) + " |", "|" + "|".join("---" for _ in cabecalho) + "|"]
    out += ["| " + " | ".join(l) + " |" for l in linhas]
    return "\n".join(out)


# ---------------------------------------------------------------- estatística
def wilson(k: float, n: float, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return (float("nan"), float("nan"))
    p = k / n
    den = 1 + z * z / n
    centro = (p + z * z / (2 * n)) / den
    meia = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return centro - meia, centro + meia


def avaliar(cond: pd.Series, alvo: pd.Series, esperado: pd.Series, dia: pd.Series) -> dict:
    """Chance de chuva quando a condição acontece x chance esperada nos mesmos meses/horários."""
    m = cond.fillna(False).astype(bool) & alvo.notna()
    n = int(m.sum())
    if n == 0:
        return {"n": 0, "dias": 0, "k": 0, "p": float("nan"), "esp": float("nan"), "sinal": "?"}
    k = float(alvo[m].sum())
    dias = int(dia[m].nunique())
    p, esp = k / n, float(esperado[m].mean())
    # a margem usa o número de dias, não de horas: horas seguidas não são independentes
    lo, hi = wilson(p * dias, dias)
    if n < MIN_HORAS or dias < MIN_DIAS or k < MIN_CHUVAS:
        sinal = "?"
    elif lo > esp:
        sinal = "▲"
    elif hi < esp:
        sinal = "▼"
    else:
        sinal = "≈"
    return {"n": n, "dias": dias, "k": int(k), "p": p, "esp": esp, "sinal": sinal}


def janela_futura(chuva_h: pd.Series, horas: int) -> pd.Series:
    """1 se choveu (>= limiar) em alguma hora de t até t+horas-1; NaN se faltam dados."""
    choveu = (chuva_h >= LIMIAR_CHUVA_MM).astype(float).where(chuva_h.notna())
    inv = choveu[::-1].rolling(horas, min_periods=math.ceil(0.8 * horas)).max()
    return inv[::-1]


# ---------------------------------------------------------------- dados
def grade_horaria(idx_min, idx_max) -> pd.DatetimeIndex:
    return pd.date_range(idx_min.floor("h"), idx_max.floor("h"), freq="h", tz="UTC")


def preditores_metar() -> pd.DataFrame:
    m = ler_fonte("metar_SBKP")
    if m.empty:
        return pd.DataFrame()
    m["utc"] = pd.to_datetime(m["data_hora_utc"], utc=True)
    m = m[m["utc"].dt.minute == 0].drop_duplicates("utc", keep="last").set_index("utc").sort_index()
    m = m.reindex(grade_horaria(m.index.min(), m.index.max()))
    tem = m["metar"].notna()
    return pd.DataFrame({
        "pressao": m["pressao_qnh_hpa"], "direcao": m["direcao_vento_graus"], "vento": m["vento_kmh"],
        "umidade": m["umidade_pct"], "temperatura": m["temperatura_c"],
        "rajada_forte": (m["rajada_kmh"].notna() & tem).where(tem),
    })


def ler_estacao() -> pd.DataFrame:
    if not HISTORICO.exists():
        return pd.DataFrame()
    e = pd.read_csv(HISTORICO)
    if e.empty:
        return e
    e["utc"] = pd.to_datetime(e["data_hora_leitura"], utc=True)
    return e.sort_values("utc").drop_duplicates("utc")


def horario_estacao(e: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    """Preditores e chuva por hora da estação da Prefeitura."""
    if e.empty:
        return pd.DataFrame(), pd.Series(dtype=float)
    g = e.set_index("utc")
    hora = g.index.floor("h")
    primeira = g.groupby(hora).first()  # leitura mais próxima do início da hora
    ultima = g.groupby(hora).last()
    idx = grade_horaria(primeira.index.min(), primeira.index.max())
    primeira, ultima = primeira.reindex(idx), ultima.reindex(idx)
    rajada = primeira["rajada_kmh"]
    limite_rajada = rajada.quantile(0.9) if rajada.notna().sum() >= 100 else np.nan
    X = pd.DataFrame({
        "pressao": primeira["pressao_hpa"], "direcao": primeira["direcao_vento_graus"],
        "vento": primeira["vento_kmh"], "umidade": primeira["umidade_pct"],
        "temperatura": primeira["temperatura_c"],
        "rajada_forte": (rajada >= limite_rajada).where(rajada.notna() & pd.notna(limite_rajada)),
    })
    # chuva da hora = aumento do acumulado do dia (zera à meia-noite)
    acum = ultima["chuva_dia_mm"]
    dia_local = pd.Series(idx.tz_convert(TZ).date, index=idx)
    ant = acum.shift(1)
    chuva = (acum - ant).where(dia_local == dia_local.shift(1), acum)
    chuva = chuva.clip(lower=0).where(acum.notna() & (ant.notna() | (dia_local != dia_local.shift(1))))
    return X, chuva


def acumulado_estacao(e: pd.DataFrame) -> pd.DataFrame:
    """Chuva acumulada contínua da estação (mm), a partir do acumulado do ano, que só zera na virada do ano.

    Colunas: c = acumulado contínuo; trecho = muda a cada virada de ano (a chuva entre a última leitura do
    ano velho e a meia-noite fica de fora, por isso limites que atravessam a virada não são confiáveis)."""
    if e.empty or "chuva_ano_mm" not in e:
        return pd.DataFrame(columns=["c", "trecho"])
    s = pd.to_numeric(e.set_index("utc")["chuva_ano_mm"], errors="coerce").dropna().sort_index()
    s = s[~s.index.duplicated(keep="last")]
    virada = s.diff() < -1  # o acumulado do ano voltou a zero
    c = (s + s.shift(1).where(virada, 0).cumsum()).cummax()  # oscilações pequenas para baixo não contam
    return pd.DataFrame({"c": c, "trecho": virada.cumsum()})


def limites_chuva_estacao(ac: pd.DataFrame, inicio: pd.DatetimeIndex, horas: int) -> tuple[pd.Series, pd.Series]:
    """Menor e maior chuva possível entre t e t+horas, para cada t, usando só as leituras gravadas.

    Entre duas leituras o acumulado só pode crescer. Então a chuva da janela é pelo menos o que subiu
    entre a primeira e a última leitura dentro dela, e no máximo o que subiu entre a última leitura
    antes dela e a primeira depois. Hora sem leitura e sem mudança no acumulado = hora sem chuva."""
    vazio = pd.Series(np.nan, index=inicio)
    if ac.empty:
        return vazio, vazio.copy()
    t = ac.index.asi8
    v, tr = ac["c"].to_numpy(float), ac["trecho"].to_numpy()
    n = len(t)
    b0 = inicio.asi8
    b1 = (inicio + pd.Timedelta(hours=horas)).asi8

    def ultima_ate(b):  # última leitura <= b
        i = np.searchsorted(t, b, side="right") - 1
        return np.where(i >= 0, v[np.clip(i, 0, n - 1)], np.nan), np.clip(i, 0, n - 1)

    def primeira_desde(b):  # primeira leitura >= b
        j = np.searchsorted(t, b, side="left")
        return np.where(j < n, v[np.clip(j, 0, n - 1)], np.nan), np.clip(j, 0, n - 1)

    a0, ia0 = ultima_ate(b0)
    p0, _ = primeira_desde(b0)
    a1, _ = ultima_ate(b1)
    p1, jp1 = primeira_desde(b1)
    menor = np.clip(a1 - p0, 0, None)
    maior = np.where(tr[ia0] == tr[jp1], p1 - a0, np.nan)  # atravessa a virada do ano: sem limite superior
    return pd.Series(menor, index=inicio), pd.Series(maior, index=inicio)


def chuva_janela_estacao(ac: pd.DataFrame, inicio: pd.DatetimeIndex, horas: int) -> pd.Series:
    """1 se choveu (>= limiar) entre t e t+horas, 0 se com certeza não choveu, NaN se não dá para saber."""
    menor, maior = limites_chuva_estacao(ac, inicio, horas)
    lim = LIMIAR_CHUVA_MM - 1e-9
    r = np.where(menor >= lim, 1.0, np.where(maior < lim, 0.0, np.nan))
    return pd.Series(r, index=inicio)


def chuva_regional() -> tuple[pd.Series, pd.Series]:
    """Chuva por hora no pluviômetro de referência e qual posto foi usado."""
    p = ler_fonte("pluviometros")
    if p.empty:
        return pd.Series(dtype=float), pd.Series(dtype=object)
    p = p[p["qualidade"] == "ok"].copy()
    p["utc"] = pd.to_datetime(p["data_hora_utc"], utc=True)
    p["mes"] = p["utc"].dt.tz_convert(TZ).dt.strftime("%Y-%m")
    horas_no_mes = p["utc"].dt.tz_convert(TZ).dt.days_in_month * 24
    cont = p.groupby(["prefixo", "mes"])["utc"].transform("size")
    p = p[cont >= 0.5 * horas_no_mes]  # mês com menos da metade das horas = posto com problema
    tab = p.pivot_table(index="utc", columns="prefixo", values="chuva_mm", aggfunc="last")
    tab = tab.reindex(grade_horaria(tab.index.min(), tab.index.max()))
    ref = pd.Series(np.nan, index=tab.index)
    qual = pd.Series(None, index=tab.index, dtype=object)
    for pref in ORDEM_PLUVIOMETROS:
        if pref in tab:
            usar = ref.isna() & tab[pref].notna()
            ref[usar], qual[usar] = tab.loc[usar, pref], pref
    return ref, qual


# ---------------------------------------------------------------- condições
def condicoes(X: pd.DataFrame) -> tuple[dict[str, pd.Series], dict]:
    loc = X.index.tz_convert(TZ)
    p = X["pressao"]
    dp3, dp24 = p - p.shift(3), p - p.shift(24)
    # a pressão sobe e desce todo dia (maré atmosférica): compara com o normal do horário e do mês
    grupos = dp3.groupby([loc.month, loc.hour])
    # só compara com o "normal" quando ele vem de pelo menos 20 dias daquele mês e horário
    normal_dp3 = grupos.transform("mean").where(grupos.transform("count") >= 20)
    a3 = dp3 - normal_dp3
    vento = X["vento"]
    # limite de vento forte só com amostra suficiente (estação nova tem poucas leituras)
    limite_vento = vento.quantile(0.9) if vento.notna().sum() >= 100 else np.nan
    setor = ((X["direcao"] + 22.5) // 45 % 8).where((vento > 0) & X["direcao"].between(1, 360))
    du3 = X["umidade"] - X["umidade"].shift(3)
    dt1 = X["temperatura"] - X["temperatura"].shift(1)
    c = {
        "Pressão caindo em 3 h": a3 <= -1,
        "Pressão subindo em 3 h": a3 >= 1,
        "Pressão caindo em 24 h": dp24 <= -3,
        "Pressão subindo em 24 h": dp24 >= 3,
    }
    for i, s in enumerate(SETORES):
        c[f"Vento de {NOMES_SETOR[s]}"] = setor == i
    c["Vento forte"] = vento >= limite_vento
    c["Rajada forte"] = X["rajada_forte"].fillna(False).astype(bool)
    c["Umidade alta"] = X["umidade"] >= 85
    c["Umidade subindo"] = du3 >= 10
    c["Queda de temperatura"] = dt1 <= -3
    info = {"limite_vento": limite_vento}
    return c, info


def familia(nome: str) -> str:
    if nome.startswith("Vento de"):
        return "direcao"
    if "3 h" in nome:
        return "p3"
    if "24 h" in nome:
        return "p24"
    return nome


def avaliar_tudo(X: pd.DataFrame, chuva_h: pd.Series, pares: bool = True, janela=None) -> dict:
    """janela(horas) -> 1/0/NaN por hora; se não vier, é calculada de chuva_h (pluviômetros regionais)."""
    idx = X.index.intersection(chuva_h.index)
    X, chuva_h = X.loc[idx], chuva_h.loc[idx]
    conds, info = condicoes(X)
    if janela is None:
        def janela(horas):
            return janela_futura(chuva_h, horas)
        seco = chuva_h.shift(1) < LIMIAR_CHUVA_MM  # partindo de uma hora sem chuva
    else:
        seco = janela(1).reindex(idx).shift(1) == 0
    loc = idx.tz_convert(TZ)
    dia = pd.Series(loc.date, index=idx)
    res = {"info": info, "isoladas": {}, "pares": {}, "alvos": {}, "base": {}}
    for h in HORIZONTES:
        alvo = janela(h).reindex(idx).where(seco)
        esperado = alvo.groupby([loc.month, loc.hour]).transform("mean")
        res["alvos"][h] = (alvo, esperado)
        res["base"][h] = {"p": float(alvo.mean()), "n": int(alvo.notna().sum())}
        for nome, c in conds.items():
            res["isoladas"].setdefault(nome, {})[h] = avaliar(c, alvo, esperado, dia)
        if pares:
            for a, b in combinations(conds, 2):
                if familia(a) != familia(b):
                    res["pares"].setdefault((a, b), {})[h] = avaliar(conds[a] & conds[b], alvo, esperado, dia)
    res["conds"], res["dia"], res["validas"] = conds, dia, int(res["alvos"][6][0].notna().sum())
    res["dias_total"] = int(dia[res["alvos"][6][0].notna()].nunique())
    return res


def celula(r: dict) -> str:
    if r["n"] == 0:
        return "–"
    return f"{fmt_pct(r['p'])} / {fmt_pct(r['esp'])} {r['sinal']}"


def linha_resultado(nome: str, rs: dict) -> list[str]:
    r6 = rs[6]
    return [nome, f"{fmt_int(r6['n'])} h · {fmt_int(r6['dias'])} dias"] + [celula(rs[h]) for h in HORIZONTES]


CAB = ["Condição", "Vezes (horas · dias)"] + [f"Chuva em {h} h: com / normal" for h in HORIZONTES]


# ---------------------------------------------------------------- seções
def secao_regional(res: dict, ref_usado: pd.Series) -> list[str]:
    out = []
    alvo6 = res["alvos"][6][0]
    validos = alvo6.dropna().index
    if len(validos) == 0:
        return ["Sem dados regionais suficientes."]
    ini = validos.min().tz_convert(TZ).strftime("%m/%Y")
    fim = validos.max().tz_convert(TZ).strftime("%m/%Y")
    uso = ref_usado.loc[validos].value_counts(normalize=True)
    postos = pd.read_csv(POSTOS).set_index("prefixo") if POSTOS.exists() else pd.DataFrame()
    desc = ", ".join(
        f"{postos.loc[p, 'nome'] if p in postos.index else p} ({fmt_pct(v)})" for p, v in uso.items() if v >= 0.01)
    out.append(f"Período: {ini} a {fim}, {fmt_int(res['validas'])} horas em {fmt_int(res['dias_total'])} dias. "
               f"Condições medidas no aeroporto de Viracopos (≈20 km). Chuva medida em: {desc}.")
    out.append("")
    out.append("Chance normal de chover, partindo de uma hora sem chuva: " + ", ".join(
        f"{fmt_pct(res['base'][h]['p'])} em {h} h" for h in HORIZONTES) + ".")
    out.append("")
    out.append(f"Vento forte = a partir de {fmt_num(res['info']['limite_vento'], 0)} km/h (os 10% maiores do aeroporto). "
               "Rajada forte = rajada registrada no METAR.")
    out.append("")
    out.append("### Condições isoladas")
    out.append("")
    out.append(tabela(CAB, [linha_resultado(n, rs) for n, rs in res["isoladas"].items()]))
    out.append("")
    out.append("### Combinações de duas condições")
    out.append("")
    linhas, vistos = [], set()
    for a, b in DESTAQUES:
        chave = (a, b) if (a, b) in res["pares"] else (b, a)
        if chave in res["pares"]:
            linhas.append(linha_resultado(f"**{a} + {b.lower()}**", res["pares"][chave]))
            vistos.add(chave)
    validas = [(k, v) for k, v in res["pares"].items() if k not in vistos and v[6]["sinal"] in "▲▼≈"]
    maiores = sorted(validas, key=lambda kv: -(kv[1][6]["p"] / kv[1][6]["esp"] if kv[1][6]["esp"] else 0))[:10]
    menores = sorted([kv for kv in validas if kv[1][6]["sinal"] == "▼"],
                     key=lambda kv: kv[1][6]["p"] / kv[1][6]["esp"] if kv[1][6]["esp"] else 9)[:3]
    for (a, b), v in maiores + menores:
        linhas.append(linha_resultado(f"{a} + {b.lower()}", v))
    out.append("Em negrito, as combinações pedidas. Depois, as 10 que mais aumentam a chance em 6 h e as 3 que mais diminuem, "
               "entre as que têm amostra suficiente.")
    out.append("")
    out.append(tabela(CAB, linhas))
    pequenas = sum(1 for v in res["pares"].values() if v[6]["sinal"] == "?")
    out.append("")
    out.append(f"{pequenas} de {len(res['pares'])} combinações ainda não têm amostra suficiente no histórico regional.")
    return out


def secao_estacao(e: pd.DataFrame, res_reg: dict) -> list[str]:
    out = []
    if e.empty:
        return ["Ainda não há leituras gravadas em data/historico.csv."]
    ini, fim = e["utc"].min().tz_convert(TZ), e["utc"].max().tz_convert(TZ)
    dias_cobertos = max((fim - ini).total_seconds() / 86400, 0)
    esperadas = dias_cobertos * 24 * 60 / 5.5
    out.append(f"{fmt_int(len(e))} leituras de {ini:%d/%m/%Y %H:%M} a {fim:%d/%m/%Y %H:%M} "
               f"({fmt_num(dias_cobertos)} dias; cerca de {fmt_pct(len(e) / esperadas) if esperadas else '–'} "
               "das leituras que a estação publicou nesse período, contando uma a cada 5,5 min).")
    if FALHAS.exists():
        f = pd.read_csv(FALHAS)
        if not f.empty:
            f["dt"] = pd.to_datetime(f["data_hora_coleta"], utc=True)
            rec = f[f["dt"] >= pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=7)]
            tipos = ", ".join(f"{t}: {n}" for t, n in rec["tipo"].value_counts().items()) or "nenhuma"
            out.append(f"Falhas registradas nos últimos 7 dias: {tipos}.")
    ultima_h = (pd.Timestamp.now(tz="UTC") - e["utc"].max()).total_seconds() / 3600
    if ultima_h > 3:
        out.append(f"**Atenção: a última leitura gravada tem {fmt_num(ultima_h, 0)} horas.** Veja data/falhas.csv e a aba Actions.")
    out.append("")
    X, chuva = horario_estacao(e)
    ac = acumulado_estacao(e)
    if len(X):
        conhecida = chuva_janela_estacao(ac, X.index, 1).notna()
        out.append(f"Chuva conhecida hora a hora (choveu ou não): {fmt_int(conhecida.sum())} de {fmt_int(len(conhecida))} horas "
                   f"({fmt_pct(conhecida.mean())}). Horas sem leitura contam quando o acumulado do ano mostra que "
                   "não choveu nelas, ou quando a chuva do intervalo cabe inteira na janela analisada.")
        out.append("")
    if len(X) < 48:
        out.append("Ainda há menos de 2 dias de dados por hora; a análise própria começa quando houver mais histórico.")
        res = None
    else:
        res = avaliar_tudo(X, chuva, pares=False, janela=lambda h: chuva_janela_estacao(ac, X.index, h))
    # quanto falta
    out.append("### Quanto histórico ainda falta")
    out.append("")
    out.append(f"Para tirar conclusão, cada condição precisa de pelo menos {MIN_HORAS} horas em {MIN_DIAS} dias diferentes, "
               f"com chuva em seguida em {MIN_CHUVAS} delas (horizonte de 6 h). A estimativa usa a frequência de cada "
               "condição no histórico regional.")
    out.append("")
    linhas = []
    dias_reg = max(res_reg["dias_total"], 1)
    for nome, rr in res_reg["isoladas"].items():
        r6 = rr[6]
        proprio = res["isoladas"][nome][6] if res else {"n": 0, "dias": 0, "k": 0, "sinal": "?"}
        taxas = [(MIN_HORAS - proprio["n"], r6["n"] / dias_reg), (MIN_DIAS - proprio["dias"], r6["dias"] / dias_reg),
                 (MIN_CHUVAS - proprio["k"], r6["k"] / dias_reg)]
        falta = max((f / t if t > 0 else float("inf")) if f > 0 else 0 for f, t in taxas)
        linhas.append([nome, f"{fmt_int(proprio['n'])} h · {fmt_int(proprio['dias'])} dias · {fmt_int(proprio['k'])} com chuva",
                       fmt_tempo(falta) if proprio["sinal"] == "?" else "já tem amostra"])
    out.append(tabela(["Condição", "Já observado na estação", "Falta (estimativa)"], linhas))
    if res:
        prontas = [(n, rs) for n, rs in res["isoladas"].items() if rs[6]["sinal"] != "?"]
        if prontas:
            out.append("")
            out.append("### Resultados com os dados da própria estação")
            out.append("")
            out.append(tabela(CAB, [linha_resultado(n, rs) for n, rs in prontas]))
    return out


def secao_openmeteo(res: dict) -> list[str]:
    out = []
    prev = ler_fonte("openmeteo_previsao")
    if prev.empty:
        out.append("As previsões arquivadas do Open-Meteo ainda não foram baixadas (veja a seção de fontes).")
    else:
        prev["utc"] = pd.to_datetime(prev["data_hora_utc"], utc=True)
        s = prev.drop_duplicates("utc").set_index("utc")["chuva_prevista_mm"]
        out.append("O Open-Meteo guarda o que os modelos previam para cada hora. Aqui, \"previu chuva\" = pelo menos "
                   f"{fmt_num(LIMIAR_CHUVA_MM)} mm previstos para a janela. Mesmo critério de chuva observada e mesmo "
                   "ponto de partida (hora sem chuva) da análise acima.")
        out.append("")
        linhas = []
        for h in HORIZONTES:
            alvo, _ = res["alvos"][h]
            soma = s.reindex(alvo.index)[::-1].rolling(h, min_periods=h).sum()[::-1]
            ok = alvo.notna() & soma.notna()
            if ok.sum() == 0:
                continue
            previu, choveu = soma[ok] >= LIMIAR_CHUVA_MM, alvo[ok] == 1
            pc = choveu[previu].mean() if previu.any() else float("nan")
            pn = choveu[~previu].mean() if (~previu).any() else float("nan")
            acerto = previu[choveu].mean() if choveu.any() else float("nan")
            alarme = 1 - pc if previu.any() else float("nan")
            melhor = max(((n, rs[h]) for n, rs in res["isoladas"].items() if rs[h]["sinal"] == "▲"),
                         key=lambda x: x[1]["p"], default=None)
            linhas.append([f"{h} h", fmt_int(ok.sum()), fmt_pct(pc), fmt_pct(pn), fmt_pct(acerto), fmt_pct(alarme),
                           f"{melhor[0]}: {fmt_pct(melhor[1]['p'])}" if melhor else "–"])
        ini = s.index.min().tz_convert(TZ).strftime("%m/%Y")
        out.append(f"Previsões desde {ini}.")
        out.append("")
        out.append(tabela(["Janela", "Horas comparadas", "Choveu quando previu", "Choveu quando não previu",
                           "Chuvas que ela previu", "Alarmes falsos", "Melhor condição do histórico"], linhas))
    try:
        p = previsao_proximas_horas(12)
        out.append("")
        out.append(f"**Previsão do Open-Meteo para as próximas 12 h:** {fmt_num(p['chuva_prevista_mm'].sum())} mm no total, "
                   f"probabilidade máxima de {fmt_num(p['probabilidade_pct'].max(), 0)}% "
                   f"(às {str(p.loc[p['probabilidade_pct'].idxmax(), 'hora'])[11:16]}).")
    except Exception as e:
        out.append("")
        out.append(f"Previsão das próximas horas indisponível agora ({type(e).__name__}).")
    return out


def secao_agora(X_reg: pd.DataFrame, res: dict, e: pd.DataFrame) -> list[str]:
    out = []
    agora = pd.Timestamp.now(tz="UTC").floor("h")
    for nome_base, X in [("Viracopos", X_reg), ("estação da Prefeitura", horario_estacao(e)[0] if not e.empty else pd.DataFrame())]:
        if X.empty:
            continue
        conds, _ = condicoes(X)
        ult = X.dropna(subset=["pressao"]).index.max()
        if pd.isna(ult) or agora - ult > pd.Timedelta(hours=3):
            continue
        ativas = [n for n, c in conds.items() if bool(c.get(ult, False))]
        desc = "; ".join(f"{n} (chance histórica em 6 h: {fmt_pct(res['isoladas'][n][6]['p'])}, normal {fmt_pct(res['isoladas'][n][6]['esp'])})"
                         for n in ativas) or "nenhuma das condições"
        out.append(f"- {nome_base}, {ult.tz_convert(TZ):%d/%m %H:%M}: {desc}.")
    return out or ["- Sem leituras recentes para avaliar."]


# ---------------------------------------------------------------- hoje e amanhã
BLOCOS = [(0, 6, "madrugada"), (6, 12, "manhã"), (12, 18, "tarde"), (18, 24, "noite")]
FAIXAS_BLOCO = [-1, 0.19, 1, 5, 10, math.inf]
FAIXAS_DIA = [-1, 0.19, 1, 5, 10, 20, math.inf]
MIN_CASOS_CALIB = 15
LIMIAR_FORTE_MM = 5
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def calibracao_openmeteo(chuva_h: pd.Series) -> pd.DataFrame:
    """Previsto pelo Open-Meteo x medido no pluviômetro de referência, hora a hora (horário local)."""
    prev = ler_fonte("openmeteo_previsao")
    if prev.empty or chuva_h.empty:
        return pd.DataFrame()
    prev["utc"] = pd.to_datetime(prev["data_hora_utc"], utc=True)
    s = prev.drop_duplicates("utc", keep="last").set_index("utc")["chuva_prevista_mm"].sort_index()
    d = pd.concat([chuva_h.rename("obs"), s.rename("prev")], axis=1, sort=True)
    d = d[d["prev"].notna()]
    loc = d.index.tz_convert(TZ)
    d["dia"], d["hora"], d["mes"] = loc.date, loc.hour, loc.month
    d["choveu"] = (d["obs"] >= LIMIAR_CHUVA_MM).where(d["obs"].notna())
    return d.reset_index(drop=True)


def meses_vizinhos(mes: int) -> list[int]:
    return [(mes - 2) % 12 + 1, mes, mes % 12 + 1]


def chance_calibrada(d: pd.DataFrame, mes: int, h_ini: int, h_fim: int, soma: float) -> dict:
    """Para as mesmas horas do dia (h_ini até h_fim) na mesma época: quanto choveu normalmente
    e quanto choveu nos dias em que o Open-Meteo previu uma quantidade parecida."""
    vazio = {"normal": np.nan, "p": np.nan, "p_forte": np.nan, "n": 0}
    if d.empty:
        return vazio
    horas = h_fim - h_ini
    x = d[d["mes"].isin(meses_vizinhos(mes)) & (d["hora"] >= h_ini) & (d["hora"] < h_fim)]
    sel = x.groupby("dia").agg(prev=("prev", "sum"), n_prev=("prev", "count"), obs=("obs", "sum"),
                               n_obs=("obs", "count"), choveu=("choveu", "max"))
    sel = sel[(sel["n_prev"] == horas) & (sel["n_obs"] >= math.ceil(0.8 * horas))]
    if sel.empty:
        return vazio
    sel["choveu"] = sel["choveu"].astype(bool)
    faixas = FAIXAS_DIA if horas > 12 else FAIXAS_BLOCO
    faixa = pd.cut(sel["prev"], faixas, labels=False)
    alvo = int(pd.cut([soma], faixas, labels=False)[0])
    g = sel[faixa == alvo]
    return {"normal": sel["choveu"].mean(), "p": g["choveu"].mean() if len(g) else np.nan,
            "p_forte": (g["obs"] >= LIMIAR_FORTE_MM).mean() if len(g) else np.nan, "n": len(g)}


def nome_conjunto(coluna: str) -> str:
    m = re.sub(r"^precipitation_(member\d+_)?", "", coluna)
    for chave, nome in [("ecmwf", "ECMWF"), ("gfs", "GFS"), ("gefs", "GFS"), ("icon", "ICON")]:
        if chave in m:
            return nome
    return m


def chance_cenarios(cen: pd.DataFrame, ini: datetime, fim: datetime) -> dict:
    """Fração dos cenários dos conjuntos com chuva no período."""
    vazio = {"p": np.nan, "p_forte": np.nan, "n": 0}
    if cen is None or cen.empty:
        return vazio
    w = cen[(cen.index >= ini) & (cen.index < fim)]
    cols = [c for c in w.columns if c.startswith("precipitation")]
    if w.empty or not cols:
        return vazio
    tot = w[cols].sum(min_count=len(w)).dropna()  # cenário com hora faltando fica de fora
    if tot.empty:
        return vazio
    return {"p": (tot >= LIMIAR_CHUVA_MM).mean(), "p_forte": (tot >= LIMIAR_FORTE_MM).mean(), "n": len(tot),
            "por_modelo": tot.groupby(tot.index.map(nome_conjunto)).size().to_dict()}


def media_disponivel(*valores: float) -> float:
    v = [x for x in valores if x is not None and not (isinstance(x, float) and math.isnan(x))]
    return float(np.mean(v)) if v else np.nan


def fmt_aprox(x: float) -> str:
    return "–" if x is None or math.isnan(x) else f"{round(20 * x) * 5:.0f}%"


def proxima_hora(agora: datetime) -> datetime:
    """Primeira hora cheia que ainda está toda pela frente (18h39 -> 19h; 18h00 -> 18h), sem fuso."""
    h = agora.replace(minute=0, second=0, microsecond=0, tzinfo=None)
    return h if agora.replace(tzinfo=None) == h else h + timedelta(hours=1)


def periodos(agora: datetime) -> list[tuple[str, datetime, datetime, int | None]]:
    """Períodos de hoje que ainda não acabaram (a partir da próxima hora cheia), os quatro de amanhã
    e o dia todo de amanhã."""
    h0 = proxima_hora(agora)
    hoje = datetime.combine(agora.date(), datetime.min.time())
    amanha = hoje + timedelta(days=1)
    out = []
    for i, (a, b, nome) in enumerate(BLOCOS):
        ini, fim = hoje + timedelta(hours=a), hoje + timedelta(hours=b)
        if fim > h0:
            ini = max(ini, h0)
            out.append((f"Hoje, {ini.hour}h–{b}h ({nome})", ini, fim, i))
    for i, (a, b, nome) in enumerate(BLOCOS):
        out.append((f"Amanhã, {a}h–{b}h ({nome})", amanha + timedelta(hours=a), amanha + timedelta(hours=b), i))
    out.append(("**Amanhã, dia todo**", amanha, amanha + timedelta(days=1), None))
    return out


def setor_vento(graus: float) -> str:
    if graus is None or math.isnan(graus):
        return "–"
    return SETORES[int(((graus + 22.5) // 45) % 8)]


def ceu(nuvens: float) -> str:
    if nuvens is None or math.isnan(nuvens):
        return "–"
    return "limpo" if nuvens < 20 else "poucas nuvens" if nuvens < 50 else "nublado" if nuvens < 85 else "encoberto"


def ventos_medios(e: pd.DataFrame) -> tuple[float, float] | None:
    """Vento médio da Prefeitura e de Viracopos (km/h), nas horas em comum dos últimos 30 dias."""
    if e.empty:
        return None
    m = ler_fonte("metar_SBKP")
    if m.empty:
        return None
    m["utc"] = pd.to_datetime(m["data_hora_utc"], utc=True).dt.floor("h")
    mv = m.groupby("utc")["vento_kmh"].mean()
    ev = e.set_index(e["utc"].dt.floor("h"))["vento_kmh"].groupby(level=0).mean()
    j = pd.concat([ev, mv], axis=1, keys=["pref", "vcp"], sort=True).dropna()
    j = j[j.index >= pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=30)]
    if len(j) < 24 or j["vcp"].mean() <= 0:
        return None
    return float(j["pref"].mean()), float(j["vcp"].mean())


def mudancas_do_dia(p: pd.DataFrame, modelos: pd.DataFrame, dif_pressao: float | None,
                    ventos: tuple[float, float] | None, completo: bool) -> list[str]:
    """Frases sobre o que muda ao longo do período: temperatura, umidade, pressão, vento, instabilidade."""
    out = []
    t, u = p["temperature_2m"], p["relative_humidity_2m"]
    linha = (f"**Temperatura:** mínima de {fmt_num(t.min())} °C às {t.idxmin().hour}h e máxima de "
             f"{fmt_num(t.max())} °C às {t.idxmax().hour}h")
    queda = t.diff(2)
    if len(queda.dropna()) and queda.min() <= -3:
        linha += f"; cai {fmt_num(-queda.min())} °C em 2 h até as {queda.idxmin().hour}h"
    if completo and not modelos.empty:
        tmax = [modelos[c].max() for c in modelos.columns if c.startswith("temperature_2m") and modelos[c].notna().all()]
        if len(tmax) >= 2:
            linha += f" (os modelos dão máxima entre {fmt_num(min(tmax))} e {fmt_num(max(tmax))} °C)"
    out.append(linha + ".")
    linha = f"**Umidade:** de {fmt_num(u.min(), 0)}% (às {u.idxmin().hour}h) a {fmt_num(u.max(), 0)}%"
    neblina = p[(u >= 97) & (p["cloud_cover"] < 40) & (p["wind_speed_10m"] < 8) & (p.index.hour <= 8)]
    if len(neblina):
        linha += f"; pode haver neblina por volta das {neblina.index[0].hour}h (ar saturado, céu aberto e pouco vento)"
    out.append(linha + ".")
    pr = p["pressure_msl"]
    linha = (f"**Pressão:** {fmt_num(pr.iloc[0])} hPa no início e {fmt_num(pr.iloc[-1])} hPa no fim; "
             f"máxima {fmt_num(pr.max())} às {pr.idxmax().hour}h, mínima {fmt_num(pr.min())} às {pr.idxmin().hour}h")
    if completo:
        delta = pr.iloc[-1] - pr.iloc[0]
        if delta <= -3:
            linha += f". Cai {fmt_num(-delta)} hPa no dia: sinal de mudança de tempo (frente ou sistema de chuva)"
        elif delta >= 3:
            linha += f". Sobe {fmt_num(delta)} hPa no dia: o tempo tende a firmar"
        else:
            linha += ". Variação normal do dia (sobe de manhã, cai à tarde, sobe à noite)"
    if dif_pressao is not None:
        linha += (f". A estação da Prefeitura costuma marcar {fmt_num(abs(dif_pressao))} hPa "
                  f"{'a mais' if dif_pressao >= 0 else 'a menos'}")
    out.append(linha + ".")
    setores = p["wind_direction_10m"].map(setor_vento)
    pred = setores.mode().iloc[0] if len(setores) else "–"
    raj = p["wind_gusts_10m"]
    linha = (f"**Vento:** predominante de {NOMES_SETOR.get(pred, pred)}, até {fmt_num(p['wind_speed_10m'].max(), 0)} km/h, "
             f"rajadas de até {fmt_num(raj.max(), 0)} km/h às {raj.idxmax().hour}h")
    if ventos is not None:
        linha += (f". A estação da Prefeitura é mais abrigada: nos últimos 30 dias o vento médio lá foi de "
                  f"{fmt_num(ventos[0])} km/h, contra {fmt_num(ventos[1])} km/h em Viracopos")
    out.append(linha + ".")
    cape = p["cape"]
    if cape.notna().any():
        c = cape.max()
        nivel = ("estável" if c < 500 else "um pouco instável" if c < 1500 else "instável, favorece pancadas de chuva"
                 if c < 2500 else "muito instável, favorece trovoadas fortes com rajadas")
        out.append(f"**Instabilidade (CAPE):** até {fmt_int(c)} J/kg às {cape.idxmax().hour}h — ar {nivel}.")
    rad = p["shortwave_radiation"]
    if completo and rad.max() > 50:
        out.append(f"**Sol:** mais forte por volta das {rad.idxmax().hour}h (até {fmt_int(rad.max())} W/m²).")
    return out


COR_SEVERIDADE = {"Perigo Potencial": "amarelo", "Perigo": "laranja", "Grande Perigo": "vermelho"}


def fmt_data_hora(txt: str | None) -> str:
    try:
        return datetime.fromisoformat(str(txt)).strftime("%d/%m %Hh%M")
    except ValueError:
        return str(txt)


def linhas_avisos(fontes: dict) -> list[str]:
    avisos = fontes.get("avisos")
    if isinstance(avisos, dict):
        return [f"Avisos do INMET indisponíveis agora ({avisos.get('erro', '')[:80]})."]
    if not avisos:
        return ["Sem aviso meteorológico do INMET para Louveira agora."]
    out = []
    for w in avisos:
        cor = COR_SEVERIDADE.get(w.get("severidade"), "")
        riscos = " ".join(w.get("riscos") or [])
        out.append(f"> ⚠ **Aviso do INMET para Louveira: {w.get('descricao')} — {w.get('severidade')}"
                   f"{f' ({cor})' if cor else ''}**, de {fmt_data_hora(w.get('inicio'))} a {fmt_data_hora(w.get('fim'))}. {riscos}")
        out.append("")
    return out[:-1]


def linhas_outras_previsoes(fontes: dict, agora: datetime) -> list[str]:
    out = ["**Outras previsões:**", ""]
    hoje, amanha = agora.date(), agora.date() + timedelta(days=1)
    nome_dia = {hoje: "Hoje", amanha: "Amanhã"}
    inmet = fontes.get("inmet")
    if isinstance(inmet, list) and inmet:
        dias = {}
        for x in inmet:
            try:
                d = datetime.strptime(x["dia"], "%d/%m/%Y").date()
            except (TypeError, ValueError):
                continue
            if d in nome_dia:
                dias.setdefault(d, {})[x["periodo"]] = x
        linhas = []
        for d, per in dias.items():
            qualquer = next(iter(per.values()))
            celulas = [(per.get(p) or per.get("dia") or {}).get("resumo") or "–" for p in ("manhã", "tarde", "noite")]
            vento = ", ".join(dict.fromkeys(str((per.get(p) or {}).get("dir_vento") or "").replace("W", "O").replace("E", "L")
                                            for p in ("manhã", "tarde", "noite") if per.get(p)))
            linhas.append([f"{nome_dia[d]} ({d:%d/%m})", *celulas, f"{qualquer.get('temp_min')}–{qualquer.get('temp_max')} °C",
                           f"{vento} {str(qualquer.get('int_vento') or '').lower()}".strip()])
        if linhas:
            out.append("INMET (previsão oficial para Louveira):")
            out.append("")
            out.append(tabela(["Dia", "Manhã", "Tarde", "Noite", "Mín–máx", "Vento"], linhas))
            out.append("")
    elif isinstance(inmet, dict):
        out += [f"INMET: previsão indisponível agora ({inmet.get('erro', '')[:80]}).", ""]
    cptec = fontes.get("cptec")
    if isinstance(cptec, list) and cptec:
        partes = []
        for x in cptec:
            try:
                d = datetime.strptime(x["dia"], "%Y-%m-%d").date()
            except (TypeError, ValueError):
                continue
            if d in nome_dia:
                partes.append(f"{nome_dia[d].lower()} {x['texto']}, {x['minima']}–{x['maxima']} °C")
        if partes:
            out += ["CPTEC/INPE: " + "; ".join(partes) + ".", ""]
    elif isinstance(cptec, dict):
        out += [f"CPTEC/INPE: previsão indisponível agora ({cptec.get('erro', '')[:80]}).", ""]
    taf = fontes.get("taf")
    if isinstance(taf, dict) and taf.get("frases"):
        out.append("Previsão de aviação do aeroporto de Viracopos (TAF), em horário de Brasília:")
        out.append("")
        out += [f"- {fr}" for fr in taf["frases"]]
        out.append("")
        out.append("Texto original: `" + " ".join(taf["raw"].split()) + "`")
        out.append("")
    elif isinstance(taf, dict) and taf.get("erro"):
        out += [f"TAF de Viracopos indisponível agora ({taf['erro'][:80]}).", ""]
    return out[:-1] if out[-1] == "" else out


def secao_hoje_amanha(chuva_h: pd.Series, e: pd.DataFrame, agora: datetime, dados: dict | None = None,
                      fontes: dict | None = None) -> list[str]:
    if fontes is None:
        try:
            fontes = outras_previsoes(agora)
        except Exception as erro:
            fontes = {"avisos": {"erro": str(erro)}}
    topo = linhas_avisos(fontes) + [""]
    outras = linhas_outras_previsoes(fontes, agora)
    try:
        dados = dados or previsao_hoje_amanha(agora.date())
    except Exception as erro:
        return topo + [f"Previsão do Open-Meteo indisponível agora ({type(erro).__name__}: {str(erro)[:120]}).", ""] + outras
    p, mod, cen = dados["principal"], dados.get("modelos", pd.DataFrame()), dados.get("cenarios", pd.DataFrame())
    calib = calibracao_openmeteo(chuva_h)
    mes = agora.month
    epoca = "–".join(MESES[m - 1] for m in meses_vizinhos(mes)[::2])
    out = list(topo)

    # 1) chance de chuva por período
    linhas, linhas_mod = [], []
    for rotulo, ini, fim, bloco in periodos(agora):
        w = p[(p.index >= ini) & (p.index < fim)]
        if w.empty:
            continue
        soma = float(w["precipitation"].sum())
        prob = w["precipitation_probability"].max()
        txt = f"{fmt_num(soma)} mm"
        if soma >= LIMIAR_CHUVA_MM:
            txt += f", mais às {w['precipitation'].idxmax().hour}h"
        if not math.isnan(prob):
            txt += f" (prob. até {prob:.0f}%)"
        h_fim = ini.hour + round((fim - ini).total_seconds() / 3600)
        cal = chance_calibrada(calib, mes, ini.hour, h_fim, soma)
        cen_r = chance_cenarios(cen, ini, fim)
        confiavel = cal["n"] >= MIN_CASOS_CALIB
        est = media_disponivel(cal["p"] if confiavel else np.nan, cen_r["p"])
        est_f = media_disponivel(cal["p_forte"] if confiavel else np.nan, cen_r["p_forte"])
        cel_cal = (f"{fmt_pct(cal['p'])} · {fmt_pct(cal['p_forte'])} ({cal['n']} dias)" if cal["n"]
                   else "–") + ("" if confiavel or not cal["n"] else " ?")
        cel_cen = f"{fmt_pct(cen_r['p'])} · {fmt_pct(cen_r['p_forte'])}" if cen_r["n"] else "–"
        linhas.append([rotulo, txt, fmt_pct(cal["normal"]), cel_cal, cel_cen,
                       f"**{fmt_aprox(est)} · {fmt_aprox(est_f)}**"])
        if not mod.empty:
            wm = mod[(mod.index >= ini) & (mod.index < fim)]
            celulas = []
            for chave in OM_MODELOS:
                col = f"precipitation_{chave}"
                celulas.append(fmt_num(wm[col].sum()) if col in wm and wm[col].notna().all() else "–")
            linhas_mod.append([rotulo] + celulas)
    n_cen = chance_cenarios(cen, *periodos(agora)[-1][1:3])
    inicio_hoje = (f"os períodos de hoje começam às {proxima_hora(agora).hour}h, a próxima hora cheia"
                   if proxima_hora(agora).date() == agora.date() else "o dia de hoje já terminou")
    out.append(f"Previsão do Open-Meteo para Louveira baixada às {agora:%H:%M}; {inicio_hoje}. Em cada célula com dois números: "
               f"chance de chover (pelo menos {fmt_num(LIMIAR_CHUVA_MM)} mm) · chance de passar de {LIMIAR_FORTE_MM} mm.")
    out.append("")
    out.append(tabela(["Período", "Open-Meteo prevê", f"Normal ({epoca})", "Quando previu isso, choveu",
                       "Cenários com chuva", "Estimativa"], linhas))
    out.append("")
    conj = ", ".join(f"{k} {v}" for k, v in n_cen.get("por_modelo", {}).items())
    out.append(f"- **Normal:** quantas vezes choveu nessas horas do dia em {epoca}, nos dias com previsão arquivada (desde 2022).")
    out.append("- **Quando previu isso, choveu:** nos dias da mesma época em que o Open-Meteo previu uma quantidade parecida "
               "para as mesmas horas, quanto choveu de fato no pluviômetro de referência. O arquivo guarda previsões de curto prazo; "
               f"para amanhã o acerto tende a ser um pouco menor. **?** = menos de {MIN_CASOS_CALIB} dias parecidos (não entra na estimativa).")
    out.append(f"- **Cenários com chuva:** fração dos {n_cen['n']} cenários dos conjuntos de previsão ({conj or 'indisponíveis'}) "
               "que mostram chuva no período. A pancada de verão é localizada: um cenário com chuva na região não garante chuva em Louveira.")
    out.append("- **Estimativa:** média das duas colunas anteriores.")
    if linhas_mod:
        out.append("")
        out.append("Chuva prevista por modelo (mm). Quando eles discordam muito, a incerteza é grande:")
        out.append("")
        out.append(tabela(["Período"] + list(OM_MODELOS.values()), linhas_mod))
    if len(outras) > 2:
        out.append("")
        out += outras

    # 2) medições hora a hora (a cada 3 h)
    h0 = proxima_hora(agora)
    hoje = datetime.combine(agora.date(), datetime.min.time())
    linhas = []
    for hora in p.index[(p.index >= h0) & (p.index < hoje + timedelta(days=2)) & (p.index.hour % 3 == 0)]:
        r = p.loc[hora]
        prox = p[(p.index >= hora) & (p.index < hora + timedelta(hours=3))]
        dia = "Hoje" if hora < hoje + timedelta(days=1) else "Amanhã"
        linhas.append([f"{dia} {hora.hour}h", f"{fmt_num(r['temperature_2m'])} °C", f"{fmt_num(r['relative_humidity_2m'], 0)}%",
                       fmt_num(r["pressure_msl"]),
                       f"{setor_vento(r['wind_direction_10m'])} {fmt_num(r['wind_speed_10m'], 0)} ({fmt_num(r['wind_gusts_10m'], 0)})",
                       ceu(r["cloud_cover"]),
                       f"{fmt_num(prox['precipitation'].sum())} mm · {fmt_num(prox['precipitation_probability'].max(), 0)}%"])
    out.append("")
    out.append("**Medições previstas (a cada 3 h):**")
    out.append("")
    out.append(tabela(["Hora", "Temperatura", "Umidade", "Pressão (hPa)", "Vento (rajada) km/h", "Céu",
                       "Chuva nas 3 h seguintes · prob."], linhas))

    # 3) o que muda
    dif = diferenca_pressao(e)
    ventos = ventos_medios(e)
    resto = p[(p.index >= h0) & (p.index < hoje + timedelta(days=1))]
    amanha = p[(p.index >= hoje + timedelta(days=1)) & (p.index < hoje + timedelta(days=2))]
    mod_amanha = mod[(mod.index >= hoje + timedelta(days=1)) & (mod.index < hoje + timedelta(days=2))] if not mod.empty else mod
    if len(resto) >= 3:
        out.append("")
        out.append(f"**O que muda no resto de hoje (até 24h):**")
        out.append("")
        out += [f"- {l}" for l in mudancas_do_dia(resto, pd.DataFrame(), dif[0] if dif else None, ventos, False)]
    if len(amanha) == 24:
        out.append("")
        out.append(f"**O que muda amanhã ({(hoje + timedelta(days=1)):%d/%m}):**")
        out.append("")
        out += [f"- {l}" for l in mudancas_do_dia(amanha, mod_amanha, dif[0] if dif else None, ventos, True)]
    return out


def secao_vizinhos(e: pd.DataFrame) -> list[str]:
    out = []
    hoje = datetime.now(TZ).date()
    dias = [hoje - timedelta(days=i) for i in range(13, -1, -1)]
    colunas = {}
    if not e.empty:
        d = e.assign(dia=e["utc"].dt.tz_convert(TZ).dt.date).groupby("dia")["chuva_dia_mm"].max()
        colunas["Prefeitura (Plugfield)"] = d
    p = ler_fonte("pluviometros")
    postos = pd.read_csv(POSTOS).set_index("prefixo") if POSTOS.exists() else pd.DataFrame()
    if not p.empty:
        p["dia"] = pd.to_datetime(p["data_hora_utc"], utc=True).dt.tz_convert(TZ).dt.date
        p = p[p["dia"] >= dias[0]]
        for pref in ORDEM_PLUVIOMETROS:
            sub = p[p["prefixo"] == pref]
            if len(sub):
                nome = postos.loc[pref, "nome"] if pref in postos.index else pref
                rotulo = f"{nome} ({postos.loc[pref, 'responsavel'] if pref in postos.index else ''})"
                if len(sub) < 0.5 * 24 * 14:  # menos da metade das horas do período
                    rotulo += " ⚠ incompleto"
                colunas[rotulo] = sub.groupby("dia")["chuva_mm"].sum()
    i = ler_fonte("inmet")
    if not i.empty:
        i["dia"] = pd.to_datetime(i["data_hora_utc"], utc=True).dt.tz_convert(TZ).dt.date
        sub = i[(i["estacao"] == "A744") & (i["dia"] >= dias[0])]
        if len(sub):
            colunas["INMET Bragança Paulista"] = sub.groupby("dia")["chuva_mm"].sum()
    if not colunas:
        return ["Sem dados recentes."]
    out.append("Chuva por dia (mm), últimos 14 dias. \"–\" = sem dado (o INMET publica com atraso de semanas). "
               "⚠ incompleto = o posto mandou menos da metade das horas; não é usado na análise.")
    out.append("")
    linhas = []
    for dia in dias:
        linhas.append([dia.strftime("%d/%m")] + [fmt_num(s.get(dia, float("nan"))) for s in colunas.values()])
    out.append(tabela(["Dia"] + list(colunas), linhas))
    # pressão: Prefeitura x Viracopos
    dp = diferenca_pressao(e)
    if dp:
        dif, n, corr = dp
        out.append("")
        out.append(f"Pressão (nível do mar): nos últimos 30 dias a da Prefeitura ficou, em média, "
                   f"{fmt_num(abs(dif))} hPa {'acima' if dif >= 0 else 'abaixo'} da de Viracopos "
                   f"({fmt_int(n)} horas comparadas; correlação {fmt_num(corr, 2)}).")
    return out


def diferenca_pressao(e: pd.DataFrame) -> tuple[float, int, float] | None:
    """Diferença média de pressão Prefeitura − Viracopos nos últimos 30 dias (hPa, horas, correlação)."""
    if e.empty:
        return None
    m = ler_fonte("metar_SBKP")
    if m.empty:
        return None
    m["utc"] = pd.to_datetime(m["data_hora_utc"], utc=True).dt.floor("h")
    mm = m.groupby("utc")["pressao_qnh_hpa"].mean()
    pe = e.set_index(e["utc"].dt.floor("h"))["pressao_hpa"].groupby(level=0).mean()
    j = pd.concat([pe, mm], axis=1, keys=["pref", "vcp"], sort=True).dropna()
    j = j[j.index >= pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=30)]
    if len(j) < 24:
        return None
    return float((j["pref"] - j["vcp"]).mean()), len(j), float(j["pref"].corr(j["vcp"]))


def secao_fontes() -> list[str]:
    if not FONTES.exists():
        return ["Sem registro de atualização."]
    f = json.loads(FONTES.read_text(encoding="utf-8"))
    linhas = [[n, "ok" if v["ok"] else "**falhou**", " ".join(v["detalhe"].replace("|", "/").split())[:300]]
              for n, v in f["fontes"].items()]
    return [f"Última atualização: {f['atualizado_em'].replace('T', ' ')}.", "", tabela(["Fonte", "Situação", "Detalhe"], linhas)]


def resumo(res: dict) -> list[str]:
    out = []
    sobe = [(n, rs[6]) for n, rs in res["isoladas"].items() if rs[6]["sinal"] == "▲"]
    desce = [(n, rs[6]) for n, rs in res["isoladas"].items() if rs[6]["sinal"] == "▼"]
    sobe.sort(key=lambda x: -x[1]["p"] / x[1]["esp"])
    desce.sort(key=lambda x: x[1]["p"] / x[1]["esp"])
    if sobe:
        out.append("- **Aumentam a chance de chuva em 6 h:** " + "; ".join(
            f"{n.lower()} ({fmt_pct(r['p'])} contra {fmt_pct(r['esp'])} normal)" for n, r in sobe[:5]) + ".")
    if desce:
        out.append("- **Diminuem:** " + "; ".join(
            f"{n.lower()} ({fmt_pct(r['p'])} contra {fmt_pct(r['esp'])})" for n, r in desce[:4]) + ".")
    for a, b in DESTAQUES[:1]:
        chave = (a, b) if (a, b) in res["pares"] else (b, a)
        if chave in res["pares"]:
            r = res["pares"][chave][6]
            if r["sinal"] == "?":
                out.append(f"- {a} + {b.lower()}: amostra ainda pequena ({fmt_int(r['n'])} h em {r['dias']} dias).")
            else:
                out.append(f"- {a} + {b.lower()}: {fmt_pct(r['p'])} de chance em 6 h, contra {fmt_pct(r['esp'])} normal "
                           f"({fmt_int(r['n'])} h em {fmt_int(r['dias'])} dias).")
    return out


def main() -> None:
    X_reg = preditores_metar()
    chuva_ref, ref_usado = chuva_regional()
    res = avaliar_tudo(X_reg, chuva_ref)
    e = ler_estacao()
    agora = datetime.now(TZ)
    partes = [
        "# Análise de chuva – Louveira (SP)",
        "",
        f"Gerado em {agora:%d/%m/%Y %H:%M} (horário de Brasília) por `analise_chuva.py`.",
        "",
        "## Resumo",
        "",
        *resumo(res),
        "",
        "**Agora:**",
        "",
        *secao_agora(X_reg, res, e),
        "",
        "## Hoje e amanhã",
        "",
        *secao_hoje_amanha(chuva_ref, e, agora),
        "",
        "## Como ler as tabelas",
        "",
        f"- **Chuva** = pelo menos {fmt_num(LIMIAR_CHUVA_MM)} mm no pluviômetro de referência numa hora. Cada caso parte de uma hora sem chuva.",
        "- **com / normal**: chance de chover na janela quando a condição acontece / chance normal para os mesmos meses e horários do dia. "
        "Comparar com o mesmo horário importa: a pressão cai toda tarde, na hora das pancadas de verão.",
        "- **▲** aumenta e **▼** diminui a chance, com margem de 95% calculada sobre o número de dias (horas seguidas não são independentes). "
        "**≈** sem diferença clara. **?** amostra pequena: menos de "
        f"{MIN_HORAS} horas, {MIN_DIAS} dias ou {MIN_CHUVAS} casos com chuva — não tire conclusão.",
        "- **Pressão caindo/subindo em 3 h** = 1 hPa abaixo/acima da variação normal para aquele horário. **Em 24 h** = 3 hPa.",
        "- **Umidade alta** = 85% ou mais. **Umidade subindo** = 10 pontos ou mais em 3 h. **Queda de temperatura** = 3 °C ou mais em 1 h.",
        "- Direção do vento em 8 setores de 45° (vento sul = de 157,5° a 202,5°). Horas de calmaria não entram em nenhum setor.",
        "",
        "## 1. Histórico regional (já permite conclusões)",
        "",
        *secao_regional(res, ref_usado),
        "",
        "## 2. Estação da Prefeitura de Louveira",
        "",
        *secao_estacao(e, res),
        "",
        "## 3. Comparação com a previsão do Open-Meteo",
        "",
        *secao_openmeteo(res),
        "",
        "## 4. Comparação com estações vizinhas (CEMADEN, IAC, ANA, INMET)",
        "",
        *secao_vizinhos(e),
        "",
        "## 5. Atualização das fontes",
        "",
        *secao_fontes(),
        "",
    ]
    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    SAIDA.write_text("\n".join(partes), encoding="utf-8")
    print(f"Relatório gravado em {SAIDA.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
