"""Atualiza o histórico meteorológico regional (data/historico_regiao/).

Fontes públicas, sem cadastro:
- METAR do aeroporto de Viracopos (SBKP), pelo arquivo da Iowa State University (IEM);
- pluviômetros do CEMADEN, IAC e ANA, pelo SIBH da SP Águas;
- reanálise ERA5 e previsões arquivadas do Open-Meteo para Louveira;
- estações automáticas do INMET em Bragança Paulista (A744) e Barueri (A755).

Cada fonte é atualizada separadamente; se uma falhar, as outras seguem.
O resultado de cada uma vai para analise/fontes.json, que o relatório mostra.
"""

from __future__ import annotations

import gzip
import io
import json
import re
import time
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests

RAIZ = Path(__file__).resolve().parent
REG = RAIZ / "data" / "historico_regiao"
STATUS = RAIZ / "analise" / "fontes.json"
TZ = ZoneInfo("America/Sao_Paulo")
LAT, LON = -23.08639, -46.95056  # Louveira (busca de cidades do Open-Meteo)
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
SESSAO = requests.Session()
SESSAO.headers["User-Agent"] = UA

# Pluviômetros (id do SIBH -> prefixo). Metadados em postos_pluviometricos.csv.
PLUVIOMETROS = {9535: "352730601A", 33434: "IAC-Jundiaí - SP", 9489: "355670101A",
                26022: "2346469", 9579: "352590404A", 27107: "352590402A"}
SIBH = "https://cth.daee.sp.gov.br/sibh/api/v1/measurements/grouped"
INMET_ESTACOES = {"A744": "BRAGANCA PAULISTA", "A755": "BARUERI"}

CHAVES = {
    "metar_SBKP": ["data_hora_utc", "metar"],
    "pluviometros": ["prefixo", "data_hora_utc"],
    "era5": ["data_hora_utc"],
    "inmet": ["estacao", "data_hora_utc"],
    "openmeteo_previsao": ["data_hora_utc"],
}


# ---------------------------------------------------------------- utilidades
def hora_local(utc: pd.Series) -> pd.Series:
    return (utc.dt.tz_convert(TZ).dt.strftime("%Y-%m-%dT%H:%M:%S%z")
            .str.replace(r"(\d\d)(\d\d)$", r"\1:\2", regex=True))


def hora_utc(utc: pd.Series) -> pd.Series:
    return utc.dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def get(url, *, params=None, timeout=120, tentativas=4, stream=False):
    erro = None
    for t in range(tentativas):
        try:
            r = SESSAO.get(url, params=params, timeout=timeout, stream=stream)
            if r.status_code == 200:
                return r
            erro = f"HTTP {r.status_code}: {r.text[:200]}"
            if r.status_code in (400, 401, 403, 404, 429):
                break
        except requests.RequestException as e:
            erro = f"{type(e).__name__}: {e}"
        time.sleep(10 * (t + 1))
    raise RuntimeError(erro)


def ler_fonte(nome: str) -> pd.DataFrame:
    """Lê todos os anos de uma fonte (arquivos AAAA.csv ou AAAA.csv.gz)."""
    pasta = REG / nome
    arquivos = sorted(pasta.glob("*.csv*")) if pasta.exists() else []
    if not arquivos:
        return pd.DataFrame()
    return pd.concat([pd.read_csv(a, low_memory=False) for a in arquivos], ignore_index=True)


def gravar_fonte(nome: str, novo: pd.DataFrame) -> int:
    """Junta linhas novas aos arquivos anuais (ano local), sem duplicar. Devolve linhas novas."""
    if novo is None or novo.empty:
        return 0
    pasta = REG / nome
    pasta.mkdir(parents=True, exist_ok=True)
    ano_atual = datetime.now(TZ).year
    chaves = CHAVES[nome]
    novas = 0
    for ano, parte in novo.groupby(novo["data_hora_local"].str[:4]):
        plano, comp = pasta / f"{ano}.csv", pasta / f"{ano}.csv.gz"
        existente = pd.read_csv(comp if comp.exists() else plano, low_memory=False) if (comp.exists() or plano.exists()) else pd.DataFrame(columns=parte.columns)
        antes = len(existente)
        junto = pd.concat([existente, parte], ignore_index=True)
        ordem = [chaves[0], "data_hora_utc"] if nome in ("pluviometros", "inmet") else ["data_hora_utc"]
        junto = junto.drop_duplicates(chaves, keep="last").sort_values(ordem, kind="stable")
        novas += max(len(junto) - antes, 0)
        if int(ano) < ano_atual:
            junto.to_csv(comp, index=False, compression={"method": "gzip", "mtime": 0})
            if plano.exists():
                plano.unlink()
        else:
            junto.to_csv(plano, index=False)
    return novas


def compactar_anos_antigos() -> None:
    """Arquivos de anos encerrados ficam compactados (o ano corrente fica em texto)."""
    ano_atual = datetime.now(TZ).year
    for plano in REG.glob("*/*.csv"):
        if plano.stem.isdigit() and int(plano.stem) < ano_atual:
            df = pd.read_csv(plano, low_memory=False)
            df.to_csv(plano.with_suffix(".csv.gz"), index=False, compression={"method": "gzip", "mtime": 0})
            plano.unlink()


# ---------------------------------------------------------------- METAR SBKP
def converter_metar(m: pd.DataFrame) -> pd.DataFrame:
    """Converte o CSV da IEM (unidades americanas) para o padrão do projeto."""
    m = m.copy()
    m["utc"] = pd.to_datetime(m["valid"]).dt.tz_localize("UTC")
    m = m.drop_duplicates(subset=["valid", "metar"]).sort_values("utc")
    num = lambda c: pd.to_numeric(m[c], errors="coerce")
    wx = m["wxcodes"].fillna("").astype(str)
    chovendo = wx.apply(lambda w: any((not t.startswith("VC")) and re.search(r"RA|DZ|GR|GS|PL|SN|UP", t) for t in w.split()))
    pressao = (num("alti") * 33.8639).round(0)
    vento = (num("sknt") * 1.852).round(1)
    out = pd.DataFrame({
        "data_hora_local": hora_local(m["utc"]),
        "data_hora_utc": hora_utc(m["utc"]),
        "temperatura_c": ((num("tmpf") - 32) * 5 / 9).round(1),
        "ponto_orvalho_c": ((num("dwpf") - 32) * 5 / 9).round(1),
        "umidade_pct": num("relh").round(0),
        "direcao_vento_graus": num("drct"),
        "vento_kmh": vento.where(vento <= 110),
        "rajada_kmh": (num("gust") * 1.852).round(1),
        "pressao_qnh_hpa": pressao.where(pressao.between(950, 1050)),
        "visibilidade_km": (num("vsby") * 1.609344).round(1),
        "tempo_presente": wx,
        "chovendo": chovendo.astype(int),
        "trovoada": wx.str.contains("TS").astype(int),
        "metar": m["metar"].fillna(""),
    })
    return out


def atualizar_metar(dias: int = 4) -> str:
    ini = datetime.now(timezone.utc) - timedelta(days=dias)
    fim = datetime.now(timezone.utc) + timedelta(days=1)
    params = [("station", "SBKP")] + [("data", d) for d in
              ["tmpf", "dwpf", "relh", "drct", "sknt", "gust", "alti", "mslp", "vsby", "wxcodes", "metar"]] + [
        ("year1", ini.year), ("month1", ini.month), ("day1", ini.day),
        ("year2", fim.year), ("month2", fim.month), ("day2", fim.day),
        ("tz", "Etc/UTC"), ("format", "onlycomma"), ("missing", "empty"), ("trace", "T"),
        ("direct", "no"), ("report_type", 3), ("report_type", 4)]
    r = get("https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py", params=params, timeout=180)
    bruto = pd.read_csv(io.StringIO(r.text), dtype=str)
    if bruto.empty:
        return "sem linhas novas"
    n = gravar_fonte("metar_SBKP", converter_metar(bruto))
    return f"{n} observações novas"


# ---------------------------------------------------------------- pluviômetros (SIBH)
def baixar_pluviometro(sid: int, inicio: datetime, fim: datetime) -> pd.DataFrame:
    params = [("format", "json"), ("station_prefix_ids[]", sid), ("group_type", "hour"),
              ("start_date", inicio.strftime("%Y-%m-%dT%H:00:00.000Z")),
              ("end_date", fim.strftime("%Y-%m-%dT%H:00:00.000Z"))]
    dados = get(SIBH, params=params, timeout=600).json()["json"]
    if not dados:
        return pd.DataFrame()
    d = pd.DataFrame(dados)
    utc = pd.to_datetime(d["date"], utc=True)
    return pd.DataFrame({"prefixo": PLUVIOMETROS[sid], "data_hora_local": hora_local(utc),
                         "data_hora_utc": hora_utc(utc), "chuva_mm": d["value"].astype(float).round(2),
                         "n_registros_na_hora": d["qtd_measurements"], "qualidade": "ok"})


def atualizar_pluviometros(dias: int = 4) -> str:
    fim = datetime.now(timezone.utc) + timedelta(hours=1)
    ini = fim - timedelta(days=dias)
    partes, erros = [], []
    for sid in PLUVIOMETROS:
        try:
            partes.append(baixar_pluviometro(sid, ini, fim))
        except Exception as e:
            erros.append(f"{PLUVIOMETROS[sid]}: {e}")
    n = gravar_fonte("pluviometros", pd.concat(partes, ignore_index=True)) if partes else 0
    return f"{n} horas novas" + (f"; falhas: {'; '.join(erros)}" if erros else "")


# ---------------------------------------------------------------- Open-Meteo
def openmeteo_csv(url: str, params: dict) -> pd.DataFrame:
    r = get(url, params={**params, "format": "csv"}, timeout=180)
    linhas = r.text.splitlines()
    inicio = next(i for i, l in enumerate(linhas) if l.startswith("time,"))
    return pd.read_csv(io.StringIO("\n".join(linhas[inicio:])))


ERA5_VARS = {"temperature_2m": "temperatura_c", "relative_humidity_2m": "umidade_pct",
             "dew_point_2m": "ponto_orvalho_c", "precipitation": "chuva_mm",
             "pressure_msl": "pressao_nivel_mar_hpa", "surface_pressure": "pressao_superficie_hpa",
             "cloud_cover": "nebulosidade_pct", "wind_speed_10m": "vento_kmh",
             "wind_direction_10m": "direcao_vento_graus", "wind_gusts_10m": "rajada_kmh",
             "shortwave_radiation": "radiacao_wm2"}


def atualizar_era5(dias: int = 14) -> str:
    hoje = date.today()
    e = openmeteo_csv("https://archive-api.open-meteo.com/v1/archive", {
        "latitude": LAT, "longitude": LON, "start_date": (hoje - timedelta(days=dias)).isoformat(),
        "end_date": hoje.isoformat(), "hourly": ",".join(ERA5_VARS), "models": "era5",
        "timezone": "GMT", "wind_speed_unit": "kmh"})
    e.columns = [c.split(" (")[0] for c in e.columns]
    e = e.rename(columns=ERA5_VARS).dropna(subset=["temperatura_c", "chuva_mm"], how="all")
    utc = pd.to_datetime(e["time"]).dt.tz_localize("UTC")
    e.insert(0, "data_hora_local", hora_local(utc))
    e.insert(1, "data_hora_utc", hora_utc(utc))
    n = gravar_fonte("era5", e.drop(columns=["time"]))
    return f"{n} horas novas"


def atualizar_previsao_openmeteo() -> str:
    """Previsões arquivadas (Historical Forecast API). Na 1ª vez baixa desde 2022."""
    pasta = REG / "openmeteo_previsao"
    hoje = date.today()
    if any(pasta.glob("*.csv*")):
        periodos = [(hoje - timedelta(days=10), hoje)]
    else:
        periodos = [(date(a, 1, 1), min(date(a, 12, 31), hoje)) for a in range(2022, hoje.year + 1)]
    total, erros = 0, []
    for ini, fim in periodos:
        try:
            p = openmeteo_csv("https://historical-forecast-api.open-meteo.com/v1/forecast", {
                "latitude": LAT, "longitude": LON, "start_date": ini.isoformat(), "end_date": fim.isoformat(),
                "hourly": "precipitation", "timezone": "GMT"})
            p = p.dropna(subset=[p.columns[1]])
            utc = pd.to_datetime(p["time"]).dt.tz_localize("UTC")
            total += gravar_fonte("openmeteo_previsao", pd.DataFrame({
                "data_hora_local": hora_local(utc), "data_hora_utc": hora_utc(utc),
                "chuva_prevista_mm": p[p.columns[1]].round(2)}))
        except Exception as e:
            erros.append(f"{ini}: {e}")
        time.sleep(2)
    return f"{total} horas novas" + (f"; falhas: {'; '.join(erros)}" if erros else "")


def previsao_proximas_horas(horas: int = 12) -> pd.DataFrame:
    p = openmeteo_csv("https://api.open-meteo.com/v1/forecast", {
        "latitude": LAT, "longitude": LON, "hourly": "precipitation,precipitation_probability",
        "forecast_hours": horas, "timezone": "America/Sao_Paulo"})
    p.columns = ["hora", "chuva_prevista_mm", "probabilidade_pct"]
    return p


OM_HORARIAS = ["temperature_2m", "relative_humidity_2m", "dew_point_2m", "precipitation",
               "precipitation_probability", "pressure_msl", "cloud_cover", "wind_speed_10m",
               "wind_direction_10m", "wind_gusts_10m", "cape", "shortwave_radiation"]
# modelos comparados (nome no Open-Meteo -> nome no relatório)
OM_MODELOS = {"ecmwf_ifs025": "ECMWF (Europa)", "gfs_seamless": "GFS (EUA)", "icon_seamless": "ICON (Alemanha)",
              "ukmo_seamless": "UKMO (Reino Unido)", "meteofrance_seamless": "Météo-France", "jma_seamless": "JMA (Japão)"}
# conjuntos de cenários (cada modelo roda dezenas de vezes com pequenas variações)
OM_CONJUNTOS = {"ecmwf_ifs025": "ECMWF", "gfs025": "GFS", "icon_seamless": "ICON"}


def horario_om(j: dict) -> pd.DataFrame:
    """Converte a resposta JSON horária do Open-Meteo numa tabela indexada pela hora local."""
    h = pd.DataFrame(j["hourly"])
    h["time"] = pd.to_datetime(h["time"])
    return h.set_index("time")


def previsao_hoje_amanha(hoje: date | None = None) -> dict[str, pd.DataFrame]:
    """Previsão hora a hora de hoje e amanhã: a principal do Open-Meteo, a de cada modelo
    e a de cada cenário dos conjuntos. Só a principal é obrigatória."""
    hoje = hoje or datetime.now(TZ).date()
    base = {"latitude": LAT, "longitude": LON, "timezone": "America/Sao_Paulo",
            "start_date": hoje.isoformat(), "end_date": (hoje + timedelta(days=1)).isoformat()}
    pedidos = {
        "principal": ("https://api.open-meteo.com/v1/forecast", {"hourly": ",".join(OM_HORARIAS)}),
        "modelos": ("https://api.open-meteo.com/v1/forecast",
                    {"hourly": "precipitation,temperature_2m", "models": ",".join(OM_MODELOS)}),
        "cenarios": ("https://ensemble-api.open-meteo.com/v1/ensemble",
                     {"hourly": "precipitation", "models": ",".join(OM_CONJUNTOS)}),
    }
    out = {}
    for chave, (url, params) in pedidos.items():
        try:
            out[chave] = horario_om(get(url, params={**base, **params}, timeout=120, tentativas=3).json())
        except Exception as e:
            if chave == "principal":
                raise
            print(f"Previsão '{chave}' indisponível: {e}")
            out[chave] = pd.DataFrame()
    return out


# ---------------------------------------------------------------- INMET
INMET_COLS = ["data", "hora", "chuva_mm", "pressao_estacao_hpa", "pressao_max_hpa", "pressao_min_hpa",
              "radiacao_kjm2", "temperatura_c", "ponto_orvalho_c", "temp_max_c", "temp_min_c",
              "orvalho_max_c", "orvalho_min_c", "umidade_max_pct", "umidade_min_pct", "umidade_pct",
              "direcao_vento_graus", "rajada_ms", "vento_ms"]


def converter_inmet(texto: str) -> pd.DataFrame:
    linhas = texto.splitlines()
    meta = dict((l.split(":;")[0].strip(), l.split(":;")[1].strip()) for l in linhas[:8] if ":;" in l)
    cab = next(i for i, l in enumerate(linhas) if re.match(r"DATA[^:;]*;", l.upper()))
    df = pd.read_csv(io.StringIO("\n".join(linhas[cab + 1:])), sep=";", header=None, usecols=range(19),
                     names=INMET_COLS, dtype=str)
    for c in INMET_COLS[2:]:
        df[c] = pd.to_numeric(df[c].str.replace(",", ".", regex=False), errors="coerce")
        df[c] = df[c].where(df[c] > -9000)
    hh = df["hora"].str.replace(" UTC", "").str.replace(":", "").str.zfill(4)
    utc = pd.to_datetime(df["data"].str.replace("/", "-") + " " + hh.str[:2] + ":" + hh.str[2:],
                         format="%Y-%m-%d %H:%M").dt.tz_localize("UTC")
    vento, rajada = (df["vento_ms"] * 3.6).round(1), (df["rajada_ms"] * 3.6).round(1)
    return pd.DataFrame({
        "estacao": meta.get("CODIGO (WMO)") or meta.get("CODIGO"), "data_hora_local": hora_local(utc),
        "data_hora_utc": hora_utc(utc), "chuva_mm": df["chuva_mm"], "pressao_estacao_hpa": df["pressao_estacao_hpa"],
        "temperatura_c": df["temperatura_c"], "ponto_orvalho_c": df["ponto_orvalho_c"], "umidade_pct": df["umidade_pct"],
        "direcao_vento_graus": df["direcao_vento_graus"], "vento_kmh": vento.where(vento <= 100),
        "rajada_kmh": rajada.where(rajada <= 140), "radiacao_wm2": (df["radiacao_kjm2"] / 3.6).round(1)})


def atualizar_inmet() -> str:
    ano = date.today().year
    url = f"https://portal.inmet.gov.br/uploads/dadoshistoricos/{ano}.zip"
    marca = REG / "inmet" / "versao_baixada.txt"
    try:
        cab = SESSAO.head(url, timeout=60)
    except requests.RequestException as e:
        return f"falha ao consultar: {e}"
    if cab.status_code != 200:
        return f"arquivo de {ano} ainda não publicado (HTTP {cab.status_code})"
    versao = cab.headers.get("Last-Modified", "")
    if marca.exists() and marca.read_text().strip() == versao:
        return f"sem novidade (arquivo de {ano} de {versao})"
    r = get(url, timeout=900)
    z = zipfile.ZipFile(io.BytesIO(r.content))
    partes = [converter_inmet(z.read(n).decode("latin-1")) for n in z.namelist()
              if any(f"_{c}_" in n for c in INMET_ESTACOES)]
    n = gravar_fonte("inmet", pd.concat(partes, ignore_index=True)) if partes else 0
    marca.parent.mkdir(parents=True, exist_ok=True)
    marca.write_text(versao + "\n")
    return f"{n} horas novas (arquivo de {ano} de {versao})"


# ---------------------------------------------------------------- principal
def main() -> None:
    status = {}
    for nome, func in [("METAR Viracopos (IEM)", atualizar_metar),
                       ("Pluviômetros CEMADEN/IAC/ANA (SIBH)", atualizar_pluviometros),
                       ("ERA5 (Open-Meteo)", atualizar_era5),
                       ("Previsões arquivadas (Open-Meteo)", atualizar_previsao_openmeteo),
                       ("INMET A744/A755", atualizar_inmet)]:
        try:
            msg = func()
            status[nome] = {"ok": "falha" not in msg, "detalhe": msg}
        except Exception as e:
            status[nome] = {"ok": False, "detalhe": " ".join(f"{type(e).__name__}: {e}".split())[:300]}
        print(f"{nome}: {status[nome]['detalhe']}")
    compactar_anos_antigos()
    STATUS.parent.mkdir(parents=True, exist_ok=True)
    STATUS.write_text(json.dumps({"atualizado_em": datetime.now(TZ).isoformat(timespec="minutes"),
                                  "fontes": status}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
