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
from datetime import datetime, timedelta
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

from atualiza_regiao import TZ, ler_fonte, previsao_proximas_horas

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


def avaliar_tudo(X: pd.DataFrame, chuva_h: pd.Series, pares: bool = True) -> dict:
    idx = X.index.intersection(chuva_h.index)
    X, chuva_h = X.loc[idx], chuva_h.loc[idx]
    conds, info = condicoes(X)
    seco = chuva_h.shift(1) < LIMIAR_CHUVA_MM  # partindo de uma hora sem chuva
    loc = idx.tz_convert(TZ)
    dia = pd.Series(loc.date, index=idx)
    res = {"info": info, "isoladas": {}, "pares": {}, "alvos": {}, "base": {}}
    for h in HORIZONTES:
        alvo = janela_futura(chuva_h, h).where(seco)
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
    if len(X) < 48:
        out.append("Ainda há menos de 2 dias de dados por hora; a análise própria começa quando houver mais histórico.")
        res = None
    else:
        res = avaliar_tudo(X, chuva, pares=False)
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
    if not e.empty:
        m = ler_fonte("metar_SBKP")
        if not m.empty:
            m["utc"] = pd.to_datetime(m["data_hora_utc"], utc=True).dt.floor("h")
            mm = m.groupby("utc")["pressao_qnh_hpa"].mean()
            pe = e.set_index(e["utc"].dt.floor("h"))["pressao_hpa"].groupby(level=0).mean()
            j = pd.concat([pe, mm], axis=1, keys=["pref", "vcp"]).dropna()
            j = j[j.index >= pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=30)]
            if len(j) >= 24:
                out.append("")
                dif = (j["pref"] - j["vcp"]).mean()
                out.append(f"Pressão (nível do mar): nos últimos 30 dias a da Prefeitura ficou, em média, "
                           f"{fmt_num(abs(dif))} hPa {'acima' if dif >= 0 else 'abaixo'} da de Viracopos "
                           f"({fmt_int(len(j))} horas comparadas; correlação {fmt_num(j['pref'].corr(j['vcp']), 2)}).")
    return out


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
