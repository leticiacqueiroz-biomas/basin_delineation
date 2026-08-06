# Bacia do Rio Tijuípe — versão corrigida (com o Tijuipinho)

Itacaré e Uruçuca (BA). **Esta versão substitui `bacia_rio_tijuipe/`**, que
deixava o Tijuipinho de fora.

## O que estava acontecendo

O Tijuipinho termina num sumidouro a **0,00 m de altitude, a 92 metros da foz do
Tijuípe**, e nunca chega a encostar na máscara oceânica do modelo. Os dois rios
entram no mar por células praticamente vizinhas do mesmo estuário, mas como o
modelo não vê a confluência em água salobra, tratava cada um como bacia
independente.

Você já tinha razão antes de eu rodar qualquer coisa — e o teste de robustez
tinha apontado para o mesmo lugar sem saber nomeá-lo: era exatamente o "bloco
contestado de 31,14 km²" da nota anterior.

## O resultado, e por que ele se sustenta

| | corrigido | anterior |
|---|---|---|
| **Área** | **105,43 km²** | 74,29 km² |
| Composição | 74,29 (Tijuípe) + 31,14 (Tijuipinho) | só o Tijuípe |
| Perímetro | 63,7 km | 58,7 km |
| Maior caminho de fluxo | 28,34 km | *(igual)* |
| Divisor em relevo baixo | 2,0% | 1,7% |
| **IoU vs queima de drenagem** | **1,0000** | 0,705 |
| **IoU vs SRTM** | **0,887** | 0,625 |

**O mais importante da tabela não é a área — são as duas últimas linhas.**

A delimitação anterior era instável: mudava 31 km² conforme a hipótese de
roteamento (queima 0,705) e discordava bastante do SRTM (0,625). Incluindo o
Tijuipinho, a queima de drenagem passa a **não mudar uma única célula** (1,0000)
e a concordância com o SRTM sobe para 0,887 — a melhor das três bacias.

Isto é uma confirmação independente e forte. A instabilidade não era ruído: era
o modelo hesitando exatamente sobre o pedaço que você apontou. Resolvida a
filiação do Tijuipinho, a hesitação desaparece.

Vale registrar também que a área corrigida (105,43 km²) coincide com o que a
rodada com queima de drenagem já previa (105,43 km²) antes de eu saber o nome do
rio.

## Conferências

- Rio Tijuípe do OSM: **98,2% dentro** da bacia.
- Bacia **não truncada** pela área baixada.
- **Sem sobreposição** com Sargi nem com Piracanga (0,000% nas duas).
- Conferi se Piracanga e Sargi escondem tributários do mesmo tipo: **não
  escondem** — cada uma tem uma única descarga. Os números das duas seguem
  válidos como estavam.

## O que aqui é premissa

A união das duas descargas é **afirmação de campo, não resultado derivado**. O
relatório declara isso, e cada foz somada é impressa na execução para poder ser
auditada em vez de aceita no escuro:

```
foz somada: -14.42042,-39.02319   74.29 km2
foz somada: -14.42125,-39.02319   31.14 km2
```

## Reproduzir

```bash
python basin_pipeline.py --name "Rio Tijuipe" \
  --outlet-near -14.4220 -39.0188 --snap-km 1.5 \
  --estuary-radius-m 300 \
  --bbox -39.35 -14.58 -38.97 -14.32 --coastal --robustness \
  --out ./bacia_rio_tijuipe_v2
```

`--estuary-radius-m` é a opção nova. Ela varre todas as células do raio em ordem
decrescente de acumulação e soma as que ainda não pertencem à bacia — cada canal
distinto entra uma vez. Não basta procurar células encostadas no mar: foi
justamente isso que deixou o Tijuipinho de fora na primeira tentativa, porque
ele morre num sumidouro atrás da restinga sem nunca ser vizinho de mar.

## As três bacias, agora

| | Tijuípe | Piracanga | Sargi |
|---|---|---|---|
| Área | 105,43 km² | 39,49 km² | 14,13 km² |
| Desnível | 430,6 m | 146,7 m | 170,2 m |
| Divisor em relevo baixo | 2,0% | 26,7% | 10,9% |
| IoU vs SRTM | 0,887 | 0,771 | 0,682 |
| IoU vs queima | 1,0000 | 0,9996 | n/a |

---

Status: **candidato**, com união de estuário assumida. Não verificado em campo
quanto ao divisor.

Copernicus GLO-30 © DLR e.V. 2010–2014 / Airbus DS GmbH 2019, sob COPERNICUS
pela União Europeia e ESA. NASA SRTM (NASA/USGS). OpenStreetMap © colaboradores
do OpenStreetMap, ODbL.
