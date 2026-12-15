# Histórico meteorológico da região de Louveira (SP)

Dados públicos, sem cadastro, reunidos em 15/12/2026 e atualizados todo dia pelo workflow **Análise de chuva** (`atualiza_regiao.py`). Eles substituem, por enquanto, o histórico da estação Plugfield da Prefeitura, que não é público.

Ponto de referência: Louveira, −23,0864 / −46,9506.

## Formato dos arquivos

- Cada fonte tem uma pasta, com um arquivo por ano (pelo horário de Brasília).
- Anos encerrados ficam compactados (`.csv.gz`); o ano corrente fica em `.csv` comum.
- Python lê os dois formatos com `pandas.read_csv`. Para ler os compactados em outro programa, descompacte com gzip, 7-Zip ou WinRAR.
- Datas e horas aparecem em duas colunas:
  - `data_hora_local`: horário de Brasília, com o deslocamento do UTC, porque até 2019 havia horário de verão;
  - `data_hora_utc`.
- O separador decimal é o ponto, e célula vazia significa sem dado.

| Pasta ou arquivo | Fonte | Local (distância) | Desde | Passo | Variáveis |
|---|---|---|---|---|---|
| `pluviometros/` | CEMADEN, IAC e ANA, via SIBH da SP Águas | 6 postos em Louveira, Jundiaí e Vinhedo (2 a 10 km), veja `postos_pluviometricos.csv` | 2015 | hora | chuva |
| `metar_SBKP/` | METAR do aeroporto de Viracopos, arquivo da Iowa State (IEM) | Campinas (≈20 km) | 1990 | hora* | temperatura, orvalho, umidade, pressão QNH, direção e velocidade do vento, rajada, visibilidade, tempo presente, `chovendo` (0/1), `trovoada` (0/1), METAR original |
| `inmet/` | INMET, estações automáticas | Bragança Paulista A744 (46 km, desde dez/2017), Barueri A755 (49 km, desde mar/2011) | 2011 | hora | chuva, pressão na estação, temperatura, orvalho, umidade, vento, rajada, radiação |
| `era5/` | Reanálise ERA5 (Copernicus/ECMWF), via Open-Meteo | grade de ≈25 km sobre Louveira | 2000 | hora | chuva, pressão, temperatura, orvalho, umidade, nuvens, vento, direção, rajada, radiação |
| `openmeteo_previsao/` | Previsões arquivadas do Open-Meteo | Louveira | 2022 | hora | chuva prevista |
| `spaguas_postos_diario.csv.gz` | SP Águas (antigo DAEE), postos convencionais | Jundiaí (IAC), Vinhedo, Itatiba, Ermida, Campinas (4 a 27 km) | 1936 | dia | chuva |

\* Além das observações de hora em hora, o METAR traz observações extras (SPECI) quando o tempo muda.

## Cuidados

- **Nenhuma destas séries é a estação Plugfield.** A chuva muda muito de um lugar para outro a poucos km.
- **Pluviômetro do CEMADEN em Louveira (352730601A):** está bom de 2015 a jul/2024. Desde ago/2024 manda poucos dados, quase sempre 0,2 mm (defeito).
  - A análise ignora meses em que um posto mandou menos da metade das horas e passa a usar o posto seguinte mais próximo.
- **Totais altos de dez/2022 a mar/2023 em Louveira** (682 mm em dezembro) são reais: Vinhedo e Fazenda Grande mediram o mesmo de forma independente.
- **Jardim Florestal (352590402A):** mediu de menos nesse mesmo período e está marcado com `qualidade = suspeito_muito_abaixo_dos_vizinhos`.
- **Dados brutos:** CEMADEN, ANA, IAC e INMET publicam sem validação. No INMET, o valor −9999 vira célula vazia. Barueri tem muitas falhas de chuva.
- **Valores impossíveis apagados:**
  - METAR: pressão fora de 950–1050 hPa e vento médio acima de 110 km/h;
  - INMET: rajada acima de 140 km/h.
- **METAR:**
  - não mede quantidade de chuva, só informa se estava chovendo na hora;
  - `chovendo` ignora chuva só nas vizinhanças (código VC);
  - a pressão é QNH (reduzida ao nível do mar), em hPa inteiros.
- **SP Águas (diário):**
  - cada valor é a chuva das 7h do dia anterior às 7h do dia indicado;
  - a coluna `qualidade` marca o posto E3-084 em janeiro de 1952 (vários dias acima de 200 mm) e dias acima de 250 mm.
- **ERA5:** é resultado de modelo, não medição. Representa bem pressão, vento e umidade, mas subestima pancadas fortes de chuva.

## Créditos

- CEMADEN/MCTI, ANA e IAC, pelo SIBH da SP Águas (cth.daee.sp.gov.br/sibh)
- SP Águas / DAEE – Banco de Dados Hidrológicos
- INMET – Instituto Nacional de Meteorologia
- Iowa Environmental Mesonet (Iowa State University)
- Open-Meteo (CC BY 4.0) e Copernicus Climate Change Service – ERA5
