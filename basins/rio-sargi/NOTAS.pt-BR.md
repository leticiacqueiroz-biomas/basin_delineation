# Bacia do Rio Sargi — versão corrigida

Serra Grande, Uruçuca (BA). **Esta versão substitui a anterior** (`bacia_rio_sargi/`),
que colocava a foz na Praia do Sargi. A foz correta é o canal meandrante ao sul,
identificado em campo. Esta pasta é a que vale.

## O que mudou e por quê

O modelo de 30 m fazia a água sair 1,6 km ao norte. Fui conferir o terreno: o
curso inferior corre a 3,5–5,4 m de altitude e a faixa costeira que ele teria de
atravessar tem valores entre 2,6 e 9,5 m — **a "barreira" que decidia entre uma
foz e outra é da mesma ordem de grandeza que a altura do dossel e o ruído do
modelo de superfície**. Ou seja: a escolha não estava sendo feita pelo terreno,
estava sendo feita pelo ruído. Nesse regime o conhecimento de campo ganha do
dado, e não por gentileza — por mérito técnico.

O curso real foi então imposto ao modelo antes do roteamento
(`canal_imposto.geojson`, opção `--burn-lines`).

## Resultado

| | corrigido | anterior |
|---|---|---|
| **Área da bacia** | **14,13 km²** | 13,22 km² |
| Perímetro | 23,19 km | 23,58 km |
| Maior caminho de fluxo | 8,54 km | 7,41 km |
| Desnível total | 170,2 m | 170,5 m |
| Ponto mais alto | 171,2 m | 171,2 m |
| Densidade de drenagem | 1,248 km/km² | 1,276 km/km² |
| Divisor em relevo baixo | 10,9% | 11,0% |
| Foz | **−14,51181, −39,03625** | −14,49792, −39,03486 |
| Cabeceira | −14,49514, −39,07597 | *(igual)* |
| IoU contra SRTM | **0,682** | 0,533 |

**A correção mexe pouco na bacia e muito na foz.** IoU de 0,936 entre as duas
delimitações: ganha 0,90 km² de faixa costeira, perde 0,01 km². O divisor
interior — 89% dele em relevo bem marcado — não mudou, o que era de se esperar,
já que ele é determinado por relevo real e não pela planície.

O que mudou de fato: a foz, o curso inferior, e +1,13 km no caminho de fluxo.

## Conferências

- **Canal do Sargi dentro da bacia: 85,2%** (antes: 0,0%). O curso mapeado agora
  pertence à bacia que o drena, como tem de ser.
- **Foz a 153 m da linha de costa do OSM.** Dentro de uma célula do modelo.
- **Concordância com o SRTM subiu de 0,533 para 0,682** quando os dois modelos
  recebem a mesma hidrografia imposta. Os dois concordam mais do que parecia — a
  discordância anterior era em boa parte artefato de estarem escolhendo fozes
  diferentes.
- **Bacia não truncada** pela área baixada.

## O que aqui é derivado e o que é premissa

Distinção que precisa ficar registrada:

- **Derivado do dado:** o divisor em terreno de relevo marcado, a área, os cumes,
  a hipsometria, a cabeceira. Nada disso depende da correção.
- **Premissa sua:** a posição da foz e o traçado do curso inferior. Estão em
  `canal_imposto.geojson`, e o relatório declara isso explicitamente.
- **Hipótese minha, e a parte mais frágil:** o *conector* — o trecho que liga o
  canal principal à cabeceira do trecho mapeado pelo OSM. Não observei esse
  traçado; assumi uma reta de ~700 m. Se o rio faz outro caminho ali, edite a
  linha em QGIS ou Google Earth e rode de novo:

```bash
python basin_pipeline.py --name "Rio Sargi" \
  --outlet-near -14.51404 -39.03577 --snap-km 0.6 \
  --bbox -39.18 -14.62 -38.99 -14.44 --coastal --robustness \
  --burn-lines canal_imposto.geojson --out ./saida
```

O teste de queima de drenagem **não se aplica** a esta rodada: ele mede a
sensibilidade do traçado a impor hidrografia, e aqui a hidrografia já foi
imposta — o teste estaria medindo a própria premissa e devolveria um número
bonito e vazio.

## Para tornar definitivo

O modelo fotogramétrico de 5 m da SEI Bahia, gratuito sob solicitação. Resolveria
a planície costeira sem precisar impor nada — que é o certo. Enquanto isso, a
foz é conhecimento de campo, não resultado de sensoriamento.

---

Status: **candidato, com hidrografia imposta.** Não verificado em campo quanto ao
divisor.

Copernicus GLO-30 © DLR e.V. 2010–2014 / Airbus DS GmbH 2019, sob COPERNICUS
pela União Europeia e ESA. NASA SRTM (NASA/USGS). OpenStreetMap © colaboradores
do OpenStreetMap, ODbL.
