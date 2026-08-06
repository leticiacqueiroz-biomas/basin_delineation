# Delimitação de bacias hidrográficas, sul da Bahia

Delimitação reprodutível de bacias a partir de dado público de elevação de 30 m,
com a incerteza reportada em vez de escondida.

Três bacias de Mata Atlântica no litoral sul da Bahia: **Rio Tijuípe**, **Rio
Piracanga** e **Rio Sargi**. Cada uma tem polígono, divisor anotado com o quanto
o terreno de fato o determina, cumes, hipsometria, métricas, testes de robustez
e um levantamento em HTML autocontido.

*[Read in English](README.md)*

---

## As bacias

| | Tijuípe | Piracanga | Sargi |
|---|---:|---:|---:|
| Área | 105,43 km² | 39,49 km² | 14,13 km² |
| Perímetro (divisor + costa) | 63,7 km | 56,3 km | 23,2 km |
| Maior caminho de fluxo | 28,34 km | 15,29 km | 8,54 km |
| Desnível total | 430,6 m | 146,7 m | 170,2 m |
| Densidade de drenagem | 1,321 km/km² | 1,384 km/km² | 1,248 km/km² |
| **Divisor em relevo baixo** | **2,0%** | **26,7%** | **10,9%** |
| IoU vs SRTM | 0,886 | 0,771 | 0,682 |
| IoU vs queima de drenagem | 1,0000 | 1,0000 | n/a |

Datum WGS84 / SIRGAS 2000, UTM 24S (EPSG:31984).

As três são delimitações **candidatas**. Nenhuma foi verificada em campo nem
conferida contra a base oficial da ANA.

## Comece por aqui

Abra **[`index.html`](index.html)** — a página de entrada: tabela comparativa,
um cartão por bacia levando ao levantamento completo, e as ressalvas logo de
cara. É também o que o GitHub Pages serve se você publicar este repositório
(Settings → Pages → deploy from branch, pasta raiz).

De lá, **[`map.html`](map.html)** põe as três bacias sobre imagem de satélite
com o divisor colorido pela confiança, cada uma clicável até seu levantamento.

Depois olhe qualquer `basins/*/satellite-check.jpg`. Essa é a conferência que
importa — se o contorno não acompanha os divisores de água visíveis na imagem,
ou se a foz não cai na linha de costa, o resultado está errado e isso aparece
na hora.

## Organização

```
src/
  basin_pipeline.py   delimitação: MDE -> bacia, métricas, robustez, saídas
  basin_report.py     o levantamento em HTML autocontido
  make_map.py         mapa Leaflet, KML, imagem de conferência sobre satélite
  make_index.py       a página de entrada
basins/<rio>/
  basin.geojson       polígono, foz, cumes — para QGIS
  basin.kml           para o Google Earth
  basin.json          tudo que o relatório desenha
  basin.xlsx          resumo, divisor, perfil, cumes, hipsometria, método
  report.html         o levantamento completo, autocontido
  relief-cut.png      renderização hipsométrica, transparente fora do divisor
  relief-context.png  a mesma bacia contra o entorno
  satellite-check.jpg o divisor sobre imagem real
  NOTAS.pt-BR.md      notas de leitura, onde a bacia exigiu uma decisão
inputs/
  rio-sargi-imposed-channel.geojson   curso conhecido em campo, imposto ao MDE
index.html            página de entrada — comece aqui; é a entrada do GitHub Pages
map.html              as três bacias, interativo
docs/METHOD.md        método, validação e os modos de falha
```

## Como rodar

```bash
pip install -r requirements.txt

python src/basin_pipeline.py --name "Rio Piracanga" \
  --outlet -14.21847 -38.99069 \
  --bbox -39.12 -14.32 -38.96 -14.15 \
  --coastal --robustness --out basins/rio-piracanga

python src/make_map.py   --png --out map.html   basins/*/basin.json
python src/make_index.py       --out index.html basins/*/basin.json
```

Os dois regeneram a partir de `basins/*/basin.json`, então as tabelas não têm
como descolar dos dados.

`--help` documenta cada parâmetro. O comando exato de cada bacia está no fim do
respectivo `NOTAS.pt-BR.md`, ou em [docs/METHOD.md](docs/METHOD.md).

## Do que este trabalho toma cuidado

**O divisor não é uma linha só.** Onde o relevo local é menor que 8 m, nenhum
modelo de 30 m consegue dizer por onde a linha passa — o algoritmo precisa pôr
em algum lugar, e põe. Esses trechos saem tracejados em laranja no mapa e
sinalizados em todas as saídas. No Piracanga são 26,7% do perímetro; no
Tijuípe, 2,0%. Um contorno citado sem esse número está prometendo mais do que
tem.

**A robustez é medida, não presumida.** Cada bacia é redelimitada num segundo
MDE independente (SRTM) e com a rede de drenagem do OSM queimada. Os dois IoU
são reportados sejam eles favoráveis ou não. `--robustness` é opcional no código
e não deveria ser na prática: sem ele não há incerteza associada a número
nenhum, e o relatório diz isso na cara.

**O conhecimento de campo ganha do modelo, e fica rotulado quando usado.** Duas
bacias exigiram uma decisão que o dado não conseguia tomar — a foz do Sargi e a
confluência do Tijuipinho com o Tijuípe. As duas estão registradas como
premissas nas saídas, nunca passadas como resultado derivado. Veja as notas em
cada pasta.

**Dois parâmetros são calibrados e precisam ficar fixos.** A janela de relevo
local (90 m) e o limiar de canal (280 células ≈ 0,26 km²). O primeiro comanda a
afirmação de confiança e é brutalmente sensível — uma janela de 300 m reporta
1,8% do divisor do Piracanga como baixa confiança onde a de 90 m reporta 26,7%,
mesmo terreno. O segundo define a densidade de drenagem, que varia de 2,28 a
0,49 km/km² na mesma bacia conforme onde se traça a linha. Nenhum dos dois é
fato sobre o mundo. Mude-os e as bacias deixam de ser comparáveis entre si.

## Validação

O pipeline reproduz um levantamento independente anterior do Rio Piracanga:

| | este pipeline | levantamento anterior | Δ |
|---|---:|---:|---:|
| Área da bacia | 39,49 km² | 39,88 km² | −1,0% |
| Divisor + costa | 56,31 km | 56,38 km | −0,1% |
| Maior caminho de fluxo | 15,29 km | 15,36 km | −0,5% |
| Desnível total | 146,74 m | 146,74 m | 0,0% |
| Área no SRTM | 34,19 km² | 34,2 km² | 0,0% |
| IoU vs SRTM | 0,771 | 0,769 | +0,3% |
| IoU vs queima | 1,0000 | 0,9999 | 0,0% |

O resíduo na área é alinhamento de grade: a foz ancora a 43 m da coordenada
publicada porque a origem do recorte difere.

## Para tornar definitivo

O modelo fotogramétrico de 5 m da SEI Bahia, gratuito sob solicitação,
resolveria os divisores de planície costeira e a posição dos canais sem precisar
impor nada. É o próximo passo para qualquer contorno que precise ser defensável
em vez de indicativo. Nenhum processamento adicional de dado de 30 m chega lá —
é limite de resolução, não de método.

Cruzar com as ottobacias da ANA/SNIRH também vale (`--ana-basins`), lembrando
que a base da ANA é ela própria derivada de MDE (SRTM/Topodata): concordância é
corroboração, não verdade de campo.

## Licença e atribuição

Código: [MIT](LICENSE). Dados derivados em `basins/`:
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.pt-BR).

Os dados de origem têm termos próprios, que você precisa reproduzir — veja
**[DATA_SOURCES.md](DATA_SOURCES.md)**.
