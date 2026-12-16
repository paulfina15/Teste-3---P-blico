# Análise de chuva – Louveira (SP)

Gerado em 16/12/2026 06:56 (horário de Brasília) por `analise_chuva.py`.

## Resumo

- **Aumentam a chance de chuva em 6 h:** rajada forte (30% contra 15% normal); umidade alta (22% contra 12% normal); vento de norte (21% contra 14% normal); queda de temperatura (20% contra 14% normal); vento de nordeste (17% contra 12% normal).
- **Diminuem:** vento de sudeste (7% contra 11%); vento forte (8% contra 12%).
- Pressão caindo em 3 h + vento de sul: 10% de chance em 6 h, contra 16% normal (526 h em 440 dias).

**Agora:**

- Viracopos, 16/12 06:00: Vento de norte (chance histórica em 6 h: 21%, normal 14%); Umidade alta (chance histórica em 6 h: 22%, normal 12%).
- estação da Prefeitura, 16/12 06:00: Umidade alta (chance histórica em 6 h: 22%, normal 12%).

## Como ler as tabelas

- **Chuva** = pelo menos 0,2 mm no pluviômetro de referência numa hora. Cada caso parte de uma hora sem chuva.
- **com / normal**: chance de chover na janela quando a condição acontece / chance normal para os mesmos meses e horários do dia. Comparar com o mesmo horário importa: a pressão cai toda tarde, na hora das pancadas de verão.
- **▲** aumenta e **▼** diminui a chance, com margem de 95% calculada sobre o número de dias (horas seguidas não são independentes). **≈** sem diferença clara. **?** amostra pequena: menos de 30 horas, 10 dias ou 5 casos com chuva — não tire conclusão.
- **Pressão caindo/subindo em 3 h** = 1 hPa abaixo/acima da variação normal para aquele horário. **Em 24 h** = 3 hPa.
- **Umidade alta** = 85% ou mais. **Umidade subindo** = 10 pontos ou mais em 3 h. **Queda de temperatura** = 3 °C ou mais em 1 h.
- Direção do vento em 8 setores de 45° (vento sul = de 157,5° a 202,5°). Horas de calmaria não entram em nenhum setor.

## 1. Histórico regional (já permite conclusões)

Período: 01/2015 a 11/2026, 94.754 horas em 4.290 dias. Condições medidas no aeroporto de Viracopos (≈20 km). Chuva medida em: Louveira (Delegacia de Policia) (71%), Jundiaí - SP (19%), Jundiaí (Fazenda Grande) (6%), Vinhedo (Casa de Agricultura) (3%), Jundiaí (Jardim Florestal) (1%).

Chance normal de chover, partindo de uma hora sem chuva: 7% em 3 h, 12% em 6 h, 20% em 12 h.

Vento forte = a partir de 24 km/h (os 10% maiores do aeroporto). Rajada forte = rajada registrada no METAR.

### Condições isoladas

| Condição | Vezes (horas · dias) | Chuva em 3 h: com / normal | Chuva em 6 h: com / normal | Chuva em 12 h: com / normal |
|---|---|---|---|---|
| Pressão caindo em 3 h | 8.729 h · 3.285 dias | 9% / 8% ▲ | 16% / 13% ▲ | 26% / 21% ▲ |
| Pressão subindo em 3 h | 8.059 h · 3.057 dias | 13% / 8% ▲ | 18% / 13% ▲ | 26% / 21% ▲ |
| Pressão caindo em 24 h | 9.131 h · 1.372 dias | 9% / 7% ▲ | 16% / 12% ▲ | 27% / 19% ▲ |
| Pressão subindo em 24 h | 9.912 h · 1.301 dias | 8% / 7% ≈ | 12% / 12% ≈ | 18% / 19% ≈ |
| Vento de norte | 10.386 h · 2.526 dias | 12% / 8% ▲ | 21% / 14% ▲ | 35% / 23% ▲ |
| Vento de nordeste | 5.072 h · 2.202 dias | 11% / 7% ▲ | 17% / 12% ▲ | 30% / 21% ▲ |
| Vento de leste | 14.476 h · 3.527 dias | 6% / 7% ≈ | 10% / 11% ≈ | 17% / 19% ▼ |
| Vento de sudeste | 40.026 h · 3.888 dias | 4% / 7% ▼ | 7% / 11% ▼ | 12% / 19% ▼ |
| Vento de sul | 6.036 h · 2.479 dias | 9% / 8% ≈ | 13% / 13% ≈ | 20% / 20% ≈ |
| Vento de sudoeste | 3.426 h · 1.730 dias | 13% / 9% ▲ | 19% / 14% ▲ | 26% / 20% ▲ |
| Vento de oeste | 5.300 h · 2.105 dias | 13% / 10% ▲ | 20% / 16% ▲ | 28% / 23% ▲ |
| Vento de noroeste | 4.822 h · 2.001 dias | 12% / 9% ▲ | 21% / 15% ▲ | 31% / 23% ▲ |
| Vento forte | 12.824 h · 2.415 dias | 6% / 8% ▼ | 8% / 12% ▼ | 13% / 19% ▼ |
| Rajada forte | 575 h · 428 dias | 26% / 9% ▲ | 30% / 15% ▲ | 36% / 22% ▲ |
| Umidade alta | 17.307 h · 2.970 dias | 15% / 7% ▲ | 22% / 12% ▲ | 34% / 20% ▲ |
| Umidade subindo | 18.840 h · 3.997 dias | 7% / 7% ≈ | 11% / 11% ≈ | 16% / 18% ▼ |
| Queda de temperatura | 2.446 h · 2.087 dias | 17% / 9% ▲ | 20% / 14% ▲ | 24% / 20% ▲ |

### Combinações de duas condições

Em negrito, as combinações pedidas. Depois, as 10 que mais aumentam a chance em 6 h e as 3 que mais diminuem, entre as que têm amostra suficiente.

| Condição | Vezes (horas · dias) | Chuva em 3 h: com / normal | Chuva em 6 h: com / normal | Chuva em 12 h: com / normal |
|---|---|---|---|---|
| **Pressão caindo em 3 h + vento de sul** | 526 h · 440 dias | 6% / 10% ▼ | 10% / 16% ▼ | 17% / 23% ▼ |
| **Pressão caindo em 24 h + vento de sul** | 426 h · 274 dias | 11% / 9% ≈ | 18% / 14% ≈ | 24% / 21% ≈ |
| **Pressão caindo em 3 h + umidade alta** | 1.828 h · 1.107 dias | 17% / 8% ▲ | 26% / 12% ▲ | 39% / 21% ▲ |
| **Vento de sul + queda de temperatura** | 202 h · 193 dias | 26% / 10% ▲ | 32% / 15% ▲ | 34% / 21% ▲ |
| Rajada forte + umidade alta | 42 h · 42 dias | 81% / 11% ▲ | 81% / 17% ▲ | 83% / 24% ▲ |
| Vento de sudoeste + rajada forte | 58 h · 56 dias | 62% / 10% ▲ | 67% / 16% ▲ | 71% / 23% ▲ |
| Vento de sudoeste + umidade alta | 320 h · 231 dias | 39% / 7% ▲ | 49% / 12% ▲ | 56% / 20% ▲ |
| Umidade alta + queda de temperatura | 184 h · 181 dias | 71% / 12% ▲ | 75% / 19% ▲ | 78% / 27% ▲ |
| Vento de sudoeste + queda de temperatura | 121 h · 115 dias | 55% / 11% ▲ | 63% / 16% ▲ | 69% / 23% ▲ |
| Vento de sudoeste + vento forte | 164 h · 133 dias | 48% / 9% ▲ | 53% / 14% ▲ | 60% / 21% ▲ |
| Rajada forte + queda de temperatura | 112 h · 108 dias | 67% / 14% ▲ | 69% / 20% ▲ | 73% / 27% ▲ |
| Pressão subindo em 3 h + rajada forte | 135 h · 116 dias | 45% / 10% ▲ | 50% / 15% ▲ | 56% / 22% ▲ |
| Vento de norte + umidade alta | 1.283 h · 508 dias | 32% / 8% ▲ | 45% / 14% ▲ | 61% / 25% ▲ |
| Vento de oeste + umidade alta | 396 h · 248 dias | 32% / 7% ▲ | 38% / 12% ▲ | 46% / 20% ▲ |
| Vento de sudeste + queda de temperatura | 1.423 h · 1.270 dias | 3% / 7% ▼ | 4% / 11% ▼ | 7% / 18% ▼ |
| Vento de sudeste + vento forte | 10.766 h · 1.833 dias | 3% / 7% ▼ | 5% / 12% ▼ | 9% / 19% ▼ |
| Vento de sudeste + umidade subindo | 11.080 h · 3.192 dias | 3% / 7% ▼ | 5% / 11% ▼ | 10% / 18% ▼ |

2 de 106 combinações ainda não têm amostra suficiente no histórico regional.

## 2. Estação da Prefeitura de Louveira

18 leituras de 15/12/2026 08:32 a 16/12/2026 06:19 (0,9 dias; cerca de 8% das leituras que a estação publicou nesse período, contando uma a cada 5,5 min).
Falhas registradas nos últimos 7 dias: valor_faltando: 10, sem_dados: 3.

Ainda há menos de 2 dias de dados por hora; a análise própria começa quando houver mais histórico.
### Quanto histórico ainda falta

Para tirar conclusão, cada condição precisa de pelo menos 30 horas em 10 dias diferentes, com chuva em seguida em 5 delas (horizonte de 6 h). A estimativa usa a frequência de cada condição no histórico regional.

| Condição | Já observado na estação | Falta (estimativa) |
|---|---|---|
| Pressão caindo em 3 h | 0 h · 0 dias · 0 com chuva | ≈ 16 dias |
| Pressão subindo em 3 h | 0 h · 0 dias · 0 com chuva | ≈ 16 dias |
| Pressão caindo em 24 h | 0 h · 0 dias · 0 com chuva | ≈ 32 dias |
| Pressão subindo em 24 h | 0 h · 0 dias · 0 com chuva | ≈ 33 dias |
| Vento de norte | 0 h · 0 dias · 0 com chuva | ≈ 17 dias |
| Vento de nordeste | 0 h · 0 dias · 0 com chuva | ≈ 26 dias |
| Vento de leste | 0 h · 0 dias · 0 com chuva | ≈ 15 dias |
| Vento de sudeste | 0 h · 0 dias · 0 com chuva | ≈ 12 dias |
| Vento de sul | 0 h · 0 dias · 0 com chuva | ≈ 27 dias |
| Vento de sudoeste | 0 h · 0 dias · 0 com chuva | ≈ 38 dias |
| Vento de oeste | 0 h · 0 dias · 0 com chuva | ≈ 25 dias |
| Vento de noroeste | 0 h · 0 dias · 0 com chuva | ≈ 27 dias |
| Vento forte | 0 h · 0 dias · 0 com chuva | ≈ 20 dias |
| Rajada forte | 0 h · 0 dias · 0 com chuva | ≈ 8 meses |
| Umidade alta | 0 h · 0 dias · 0 com chuva | ≈ 15 dias |
| Umidade subindo | 0 h · 0 dias · 0 com chuva | ≈ 11 dias |
| Queda de temperatura | 0 h · 0 dias · 0 com chuva | ≈ 2 meses |

## 3. Comparação com a previsão do Open-Meteo

O Open-Meteo guarda o que os modelos previam para cada hora. Aqui, "previu chuva" = pelo menos 0,2 mm previstos para a janela. Mesmo critério de chuva observada e mesmo ponto de partida (hora sem chuva) da análise acima.

Previsões desde 12/2021.

| Janela | Horas comparadas | Choveu quando previu | Choveu quando não previu | Chuvas que ela previu | Alarmes falsos | Melhor condição do histórico |
|---|---|---|---|---|---|---|
| 3 h | 39.063 | 29% | 5% | 55% | 71% | Rajada forte: 26% |
| 6 h | 39.046 | 41% | 6% | 64% | 59% | Rajada forte: 30% |
| 12 h | 38.984 | 52% | 9% | 74% | 48% | Rajada forte: 36% |

**Previsão do Open-Meteo para as próximas 12 h:** 23,7 mm no total, probabilidade máxima de 100% (às 12:00).

## 4. Comparação com estações vizinhas (CEMADEN, IAC, ANA, INMET)

Chuva por dia (mm), últimos 14 dias. "–" = sem dado (o INMET publica com atraso de semanas). ⚠ incompleto = o posto mandou menos da metade das horas; não é usado na análise.

| Dia | Prefeitura (Plugfield) | Louveira (Delegacia de Policia) (CEMADEN) ⚠ incompleto | Vinhedo (Casa de Agricultura) (CEMADEN) | Jundiaí (PCH Porto Góes Bom Jardim) (ANA) | Jundiaí (Fazenda Grande) (CEMADEN) |
|---|---|---|---|---|---|
| 03/12 | – | 0,4 | 1,2 | 0,0 | 0,0 |
| 04/12 | – | 0,0 | 0,2 | 0,0 | 0,0 |
| 05/12 | – | 0,2 | 0,4 | 11,4 | 22,2 |
| 06/12 | – | 1,4 | 4,4 | 14,4 | 26,8 |
| 07/12 | – | 0,6 | 12,0 | 39,6 | 70,4 |
| 08/12 | – | 0,2 | 1,8 | 0,0 | 0,0 |
| 09/12 | – | 0,6 | 9,1 | 10,0 | 18,4 |
| 10/12 | – | 0,6 | 11,6 | 11,2 | 20,8 |
| 11/12 | – | 0,4 | 35,6 | 39,4 | 66,8 |
| 12/12 | – | 0,2 | 0,2 | 0,2 | 0,0 |
| 13/12 | – | 0,2 | 0,0 | 0,0 | 0,0 |
| 14/12 | – | 0,2 | 16,3 | 15,0 | 38,0 |
| 15/12 | 18,0 | 0,2 | 10,0 | 3,2 | 17,8 |
| 16/12 | 0,0 | 0,2 | 4,2 | 0,0 | 0,0 |

## 5. Atualização das fontes

Última atualização: 2026-12-16 06:56-03:00.

| Fonte | Situação | Detalhe |
|---|---|---|
| METAR Viracopos (IEM) | ok | 18 observações novas |
| Pluviômetros CEMADEN/IAC/ANA (SIBH) | ok | 48 horas novas |
| ERA5 (Open-Meteo) | ok | 24 horas novas |
| Previsões arquivadas (Open-Meteo) | ok | 24 horas novas |
| INMET A744/A755 | ok | sem novidade (arquivo de 2026 de Fri, 04 Dec 2026 17:24:47 GMT) |
