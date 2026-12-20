# Monitor da estação meteorológica de Louveira (SP)

Coleta automática dos dados da [estação meteorológica da Prefeitura de Louveira](https://louveira.sp.gov.br/estacao-meteorologica) (marca Plugfield) e análise da chance de chuva, atualizada a cada 3 horas. Roda só no GitHub Actions: não precisa de servidor, chave de API nem computador ligado.

> **Aviso:** o GitHub não garante o horário das execuções agendadas. Em horários de muito uso, a coleta "a cada 5 minutos" pode atrasar 10, 20 minutos ou mais, e algumas execuções são puladas. Como a página só mostra o valor do momento, leituras perdidas não podem ser recuperadas. Espere buracos no histórico.

## Como funciona

1. **Coleta** (`coletor.py`, workflow `.github/workflows/coleta.yml`, a cada 5 minutos)
   - Abre a página da estação num navegador Chromium sem tela (Playwright).
   - A página carrega os valores com um widget da Plugfield, que busca um JSON (`prod-api.plugfield.com.br/widgets/device/3135`). O coletor lê essa resposta, a mesma que a página recebe. Se ela não vier, lê o texto do widget.
   - Grava uma linha por leitura em `data/historico.csv`. Se o horário da leitura for igual ao da última linha, não grava nada (a estação renova os valores a cada 5 a 6 minutos).
   - Problemas vão para `data/falhas.csv` e o workflow termina sem erro, para não ficar vermelho à toa:
     - `tela_de_verificacao`: uma verificação anti-robô bloqueou a página. O coletor não tenta contorná-la;
     - `sem_dados`: o widget não carregou;
     - `valor_faltando`: a leitura foi gravada, mas com alguma célula vazia;
     - `erro_navegador` ou `erro_inesperado`: falha do próprio navegador ou do script.
   - Quando a página não carrega, uma cópia dela (HTML e imagem) fica disponível por 3 dias como artefato da execução, para diagnóstico.
   - O commit só acontece quando há linha nova em `data/historico.csv` ou em `data/falhas.csv`. O Chromium fica em cache entre as execuções.

2. **Análise de chuva** (`atualiza_regiao.py` + `analise_chuva.py`, workflow `.github/workflows/analise.yml`, a cada 3 horas: 00h13, 03h13, 06h13 ... 21h13)
   - Atualiza o histórico público da região em `data/historico_regiao/` (veja o [LEIA-ME](data/historico_regiao/LEIA-ME.md)):
     - METAR do aeroporto de Viracopos;
     - pluviômetros do CEMADEN, IAC e ANA perto de Louveira;
     - estações do INMET em Bragança Paulista e Barueri;
     - reanálise ERA5 e previsões arquivadas do Open-Meteo.
   - Gera `analise/relatorio.md` com:
     - **Hoje e amanhã:** a chance de chuva em cada período do dia (madrugada, manhã, tarde e noite) e no dia todo de amanhã. Junta três fontes:
       - a previsão do Open-Meteo;
       - quanto choveu de fato quando ele previu uma quantidade parecida, conferido nos pluviômetros desde 2022;
       - a fração dos 122 cenários dos conjuntos ECMWF, GFS e ICON que mostram chuva.
       Mostra em destaque o aviso meteorológico do INMET para Louveira, quando houver, e traz a previsão oficial do INMET (manhã, tarde e noite), a do CPTEC/INPE e a previsão de aviação (TAF) do aeroporto de Viracopos traduzida para o horário de Brasília.
       Traz também a chuva prevista por seis modelos, as medições previstas a cada 3 horas (temperatura, umidade, pressão, vento, céu) e um resumo do que muda ao longo do dia;
     - a chance de chover nas próximas 3, 6 e 12 horas para cada condição, comparada com a chance normal dos mesmos meses e horários. As condições são: pressão caindo ou subindo em 3 h e em 24 h, direção do vento em 8 setores, vento e rajada fortes, umidade alta ou subindo, queda de temperatura e combinações de duas delas;
     - quantas vezes cada condição aconteceu e se a amostra basta para concluir algo;
     - quanto histórico a estação da Prefeitura ainda precisa juntar para ter conclusões próprias;
     - a comparação com a previsão do Open-Meteo e com os pluviômetros e estações vizinhas.
   - Enquanto a estação da Prefeitura junta histórico, as conclusões vêm do histórico regional: condições medidas em Viracopos e chuva medida no pluviômetro mais próximo de Louveira, desde 2015.

## Onde ficam os dados

| Arquivo | Conteúdo |
|---|---|
| `data/historico.csv` | Uma linha por leitura da estação da Prefeitura |
| `data/falhas.csv` | Falhas de coleta (data e hora, tipo, detalhe) |
| `data/historico_regiao/` | Histórico público da região (ver o LEIA-ME da pasta) |
| `analise/relatorio.md` | Relatório de chuva (atualizado a cada 3 horas) |
| `analise/fontes.json` | Resultado da última atualização de cada fonte regional |

Colunas de `data/historico.csv`:

- **Horários:** `data_hora_leitura` (horário da leitura mostrado pela estação, com precisão de minuto) e `data_hora_coleta` (quando o coletor leu), ambos em horário de Brasília (America/Sao_Paulo) com o deslocamento, por exemplo `2026-12-15T08:13:00-03:00`.
- **Temperatura e umidade:** `temperatura_c`, `temperatura_min_c`, `temperatura_max_c`, `sensacao_termica_c`, `ponto_orvalho_c`, `umidade_pct`.
- **Pressão:** `pressao_hpa` (reduzida ao nível do mar, como na página) e `pressao_absoluta_hpa` (na altitude da estação).
- **Chuva:** `chuva_intervalo_mm`, `chuva_dia_mm`, `chuva_mes_mm`, `chuva_ano_mm`.
- **Vento:** `vento_kmh`, `rajada_kmh`, `direcao_vento_graus`, `direcao_vento_cardeal`.
- **Sol:** `uv_indice`, `radiacao_wm2`, `luminosidade_lux`.
- **Solo:** `temperatura_solo_c`, `umidade_solo_pct`, `condutividade_solo_us`.
- **Outros:** `delta_t_c`, `evapotranspiracao_ontem_mm`, `bateria_pct`.
- **Origem:** `fonte` (`json` ou `texto`).

O separador decimal é o ponto, e célula vazia significa valor que a página não mostrou.

## Como rodar na mão

**No GitHub:** aba **Actions**, escolha **Coleta da estação** ou **Análise de chuva**, clique em **Run workflow** e confirme.

**No computador** (Python 3.11 ou mais novo):

```bash
pip install -r requirements-coletor.txt -r requirements-analise.txt
python -m playwright install chromium
python coletor.py           # uma leitura
python atualiza_regiao.py   # atualiza o histórico regional
python analise_chuva.py     # gera analise/relatorio.md
```

## Limites e cuidados

- **Agendamento:**
  - o GitHub só agenda workflows da branch principal (`main`);
  - em repositório público, desativa o agendamento depois de 60 dias sem atividade. Os commits da própria coleta contam como atividade; se a coleta parar por muito tempo, reative em **Actions**.
- **Cadência real:** cerca de 250 commits por dia, um por leitura nova.
- **Mudanças na página:** se a Prefeitura ou a Plugfield mudarem a página ou o widget, o coletor passa a registrar `sem_dados`. O relatório mostra a hora da última leitura gravada e avisa quando ela tem mais de 3 horas.
- **O que a análise mede:** a seção "Hoje e amanhã" é previsão, ajustada pelo histórico de acertos do Open-Meteo; o resto do relatório é associação estatística, não previsão. A chuva varia muito em poucos quilômetros, e o histórico regional vem de lugares a até 20 km da estação.
