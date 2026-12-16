"""Coletor da estação meteorológica da Prefeitura de Louveira (SP).

Abre https://louveira.sp.gov.br/estacao-meteorologica num Chromium headless,
lê a resposta JSON que o widget da Plugfield recebe e grava uma linha por
leitura em data/historico.csv. Se o JSON não vier, tenta ler o texto do widget.

Nunca termina com erro: falhas vão para data/falhas.csv e o script sai com 0.
"""

from __future__ import annotations

import asyncio
import csv
import os
import re
import sys
import traceback
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

URL = "https://louveira.sp.gov.br/estacao-meteorologica"
API_WIDGET = "prod-api.plugfield.com.br/widgets/device/"
TZ = ZoneInfo("America/Sao_Paulo")
RAIZ = Path(__file__).resolve().parent
HISTORICO = RAIZ / "data" / "historico.csv"
FALHAS = RAIZ / "data" / "falhas.csv"
DEBUG = RAIZ / "debug"
ESPERA_DADOS_S = 60  # tempo máximo esperando o widget responder, por tentativa
TENTATIVAS = 2

# (coluna no CSV, chave no JSON do widget, obrigatória?)
CAMPOS = [
    ("temperatura_c", "temp", True),
    ("temperatura_min_c", "temp_min", True),
    ("temperatura_max_c", "temp_max", True),
    ("sensacao_termica_c", "feel", True),
    ("ponto_orvalho_c", "dewpoint", False),
    ("umidade_pct", "humi", True),
    ("pressao_hpa", "prre", True),  # reduzida ao nível do mar
    ("pressao_absoluta_hpa", "sensor:r", False),
    ("chuva_intervalo_mm", "sensor:o", False),
    ("chuva_dia_mm", "rain_day", True),
    ("chuva_mes_mm", "rain_month", True),
    ("chuva_ano_mm", "rain_year", True),
    ("vento_kmh", "wind", True),
    ("rajada_kmh", "winb", True),
    ("direcao_vento_graus", "sensor:n", True),
    ("direcao_vento_cardeal", "dire", True),
    ("uv_indice", "uv", True),
    ("radiacao_wm2", "radiation", True),
    ("luminosidade_lux", "luminosity", True),
    ("temperatura_solo_c", "ground_temp", True),
    ("umidade_solo_pct", "ground_humi", True),
    ("condutividade_solo_us", "sensor:wc", False),
    ("delta_t_c", "deltat", False),
    ("evapotranspiracao_ontem_mm", "yestardayEvaptransp", False),
    ("bateria_pct", "sensor:c", False),
]
COLUNAS = ["data_hora_leitura", "data_hora_coleta"] + [c for c, _, _ in CAMPOS] + ["fonte"]
COLUNAS_FALHAS = ["data_hora_coleta", "tipo", "detalhe"]

# Rótulos do texto do widget (reserva, se o JSON não vier): valor vem antes do rótulo.
ROTULOS_TEXTO = {
    "pressao_hpa": "Pressão",
    "umidade_pct": "Umidade",
    "sensacao_termica_c": "Sens. térmica",
    "delta_t_c": "Delta T",
    "chuva_dia_mm": "Hoje",
    "chuva_mes_mm": "Mês",
    "chuva_ano_mm": "Ano",
    "vento_kmh": "Vento",
    "rajada_kmh": "Rajada",
    "direcao_vento_cardeal": "Direção",
    "uv_indice": "UV",
    "radiacao_wm2": "Radiação",
    "luminosidade_lux": "Luminosidade",
    "temperatura_solo_c": "Temperatura do solo",
    "umidade_solo_pct": "Umidade do solo",
}
SINAIS_VERIFICACAO = re.compile(
    r"just a moment|checking your browser|verifica(ndo|ção)|captcha|cf-challenge|"
    r"attention required|sou humano|não sou um robô|access denied|acesso negado",
    re.I,
)


def agora() -> datetime:
    return datetime.now(TZ).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.astimezone(TZ).isoformat()


def anexar_csv(caminho: Path, colunas: list[str], linha: dict) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    novo = not caminho.exists() or caminho.stat().st_size == 0
    with caminho.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=colunas, extrasaction="ignore")
        if novo:
            w.writeheader()
        w.writerow(linha)


def registrar_falha(tipo: str, detalhe: str) -> None:
    detalhe = " ".join(str(detalhe).split())[:500]
    anexar_csv(FALHAS, COLUNAS_FALHAS, {"data_hora_coleta": iso(agora()), "tipo": tipo, "detalhe": detalhe})
    print(f"FALHA [{tipo}] {detalhe}")


def ultima_leitura() -> str | None:
    if not HISTORICO.exists():
        return None
    ultima = None
    with HISTORICO.open(encoding="utf-8") as f:
        for linha in csv.DictReader(f):
            ultima = linha.get("data_hora_leitura") or ultima
    return ultima


def numero(v):
    if v is None or v == "":
        return None
    try:
        x = round(float(v if isinstance(v, (int, float)) else str(v).replace(",", ".")), 2)
    except ValueError:
        return None
    return int(x) if x.is_integer() else x


def de_json(d: dict) -> tuple[dict, list[str]]:
    sensores = {
        s.get("sensorCode"): s.get("dataValue")
        for s in (d.get("last_sensor_data") or {}).get("sensorDataList") or []
    }
    linha, faltando = {}, []
    for col, chave, obrigatoria in CAMPOS:
        bruto = sensores.get(chave[7:]) if chave.startswith("sensor:") else d.get(chave)
        valor = bruto.strip() if col == "direcao_vento_cardeal" and isinstance(bruto, str) else numero(bruto)
        if valor in (None, ""):
            valor = ""
            if obrigatoria:
                faltando.append(col)
        linha[col] = valor
    ts = d.get("last_update_timestamp") or (d.get("last_sensor_data") or {}).get("time")
    if ts:
        linha["data_hora_leitura"] = iso(datetime.fromtimestamp(int(ts) / 1000, TZ).replace(second=0))
    else:
        linha["data_hora_leitura"] = horario_texto(d.get("lastupdate") or "")
    return linha, faltando


def horario_texto(texto: str) -> str:
    m = re.search(r"(\d{2})/(\d{2})/(\d{4})\s+(\d{2})h(\d{2})", texto)
    if not m:
        return ""
    dia, mes, ano, hh, mm = map(int, m.groups())
    return iso(datetime(ano, mes, dia, hh, mm, tzinfo=TZ))


def de_texto(texto: str) -> tuple[dict, list[str]]:
    """Reserva: extrai valores do texto do widget (valor numa linha, rótulo depois)."""
    linhas = [l.strip() for l in texto.splitlines() if l.strip()]
    linha, faltando = {c: "" for c, _, _ in CAMPOS}, []
    for col, rotulo in ROTULOS_TEXTO.items():
        for i, l in enumerate(linhas):
            if l == rotulo and i > 0:
                anterior = linhas[i - 1]
                if col == "direcao_vento_cardeal":
                    linha[col] = anterior if re.fullmatch(r"[NSLOEW]{1,3}", anterior) else ""
                else:
                    m = re.match(r"(-?\d+(?:[.,]\d+)?)", anterior)
                    linha[col] = numero(m.group(1)) if m else ""
                break
    temps = re.findall(r"^([↓↑]?)(-?\d+(?:[.,]\d+)?)\s*℃", texto, re.M)
    for seta, v in temps:
        col = {"": "temperatura_c", "↓": "temperatura_min_c", "↑": "temperatura_max_c"}[seta]
        if linha.get(col) in ("", None):
            linha[col] = numero(v)
    for col, _, obrigatoria in CAMPOS:
        if obrigatoria and linha.get(col) in ("", None):
            faltando.append(col)
    if linha.get("direcao_vento_cardeal") and "direcao_vento_graus" in faltando:
        faltando.remove("direcao_vento_graus")  # o texto do widget só mostra a direção em letras
    linha["data_hora_leitura"] = horario_texto(texto)
    return linha, faltando


async def capturar() -> tuple[dict | None, str | None, str, datetime]:
    """Abre a página e devolve (json_do_widget, texto_do_widget, html_da_pagina, hora_da_coleta)."""
    from playwright.async_api import async_playwright

    exe = os.environ.get("CHROMIUM_PATH") or None
    async with async_playwright() as p:
        navegador = await p.chromium.launch(executable_path=exe, args=["--lang=pt-BR"])
        contexto = await navegador.new_context(locale="pt-BR", timezone_id="America/Sao_Paulo")
        pagina = await contexto.new_page()
        resultado: dict = {}

        async def ao_responder(resp):
            if API_WIDGET in resp.url and resp.request.method == "GET":
                try:
                    resultado["json"] = await resp.json()
                except Exception as e:  # resposta sem JSON
                    resultado["erro_json"] = f"HTTP {resp.status}: {e}"

        pagina.on("response", ao_responder)
        texto, html = None, ""
        try:
            for tentativa in range(1, TENTATIVAS + 1):
                try:
                    await pagina.goto(URL, wait_until="domcontentloaded", timeout=45000)
                except Exception as e:
                    print(f"Tentativa {tentativa}: erro ao abrir a página: {e}")
                for _ in range(ESPERA_DADOS_S * 2):
                    if "json" in resultado:
                        break
                    await pagina.wait_for_timeout(500)
                if "json" in resultado:
                    resultado["hora"] = agora()
                    break
            # texto do widget (também serve de conferência)
            try:
                await pagina.wait_for_function(
                    "() => { const w=document.querySelector('#widget_plugfield');"
                    " const r=w && w.shadowRoot && w.shadowRoot.querySelector('.root');"
                    " return r && /atualizados em/.test(r.innerText) }",
                    timeout=10000 if "json" in resultado else 20000,
                )
                texto = await pagina.evaluate(
                    "() => document.querySelector('#widget_plugfield').shadowRoot.querySelector('.root').innerText"
                )
            except Exception:
                pass
            try:
                html = await pagina.content()
            except Exception:
                html = ""
            if "json" not in resultado and texto is None:
                DEBUG.mkdir(exist_ok=True)
                (DEBUG / "pagina.html").write_text(html, encoding="utf-8")
                try:
                    await pagina.screenshot(path=str(DEBUG / "pagina.png"), full_page=True)
                except Exception:
                    pass
        finally:
            await navegador.close()
        if "erro_json" in resultado and "json" not in resultado:
            print("Resposta do widget sem JSON:", resultado["erro_json"])
        return resultado.get("json"), texto, html, resultado.get("hora") or agora()


def main() -> int:
    try:
        dados, texto, html, coleta = asyncio.run(capturar())
    except Exception as e:
        registrar_falha("erro_navegador", f"{type(e).__name__}: {e}")
        traceback.print_exc()
        return 0

    if dados:
        linha, faltando = de_json(dados)
        linha["fonte"] = "json"
    elif texto:
        linha, faltando = de_texto(texto)
        linha["fonte"] = "texto"
    else:
        conteudo = re.sub(r"<[^>]+>", " ", html or "")
        if SINAIS_VERIFICACAO.search(conteudo) or SINAIS_VERIFICACAO.search(html or ""):
            registrar_falha("tela_de_verificacao", "A página mostrou uma verificação e os dados não carregaram.")
        else:
            registrar_falha("sem_dados", "O widget não carregou dentro do tempo de espera.")
        return 0

    if not linha.get("data_hora_leitura"):
        registrar_falha("sem_horario", "Não foi possível ler o horário da leitura.")
        return 0

    linha["data_hora_coleta"] = iso(coleta)
    if linha["data_hora_leitura"] == ultima_leitura():
        print(f"Leitura de {linha['data_hora_leitura']} já gravada. Nada a fazer.")
        return 0

    anexar_csv(HISTORICO, COLUNAS, linha)
    print(f"Gravada leitura de {linha['data_hora_leitura']} (fonte: {linha['fonte']}).")
    # à noite (luminosidade zero) o widget não informa a radiação: não é falha
    if "radiacao_wm2" in faltando and str(linha.get("luminosidade_lux")) in ("0", "0.0"):
        faltando.remove("radiacao_wm2")
    if faltando:
        registrar_falha("valor_faltando", "Leitura " + linha["data_hora_leitura"] + ": " + ", ".join(faltando))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # nunca deixar o workflow vermelho por falha de coleta
        try:
            registrar_falha("erro_inesperado", f"{type(e).__name__}: {e}")
        finally:
            traceback.print_exc()
        sys.exit(0)
