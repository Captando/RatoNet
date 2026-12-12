# RatoNet: regras de interface (aprovadas: direção B, símbolo B, mapa OSM escurecido)

Números de `marca/MARCA.md` e `../static/css/tokens.css`. Componentes em `componentes.html` e `BASE.md`.

**Paleta 60/30/10.** Contraste WCAG conferido; todos os pares de uso passam AA (4,5:1).
| Cor | Hex | Uso | Contraste |
|---|---|---|---|
| quase-preto | `#120F0C` | 60%: fundo do produto (mapa, painéis, overlays) | quase-branco 17,76 · claro 12,83 |
| escuro | `#572600` | 30%: painéis, cartões, bordas; texto no claro | quase-branco 11,61 · principal 4,53 |
| principal | `#FF7100` | 10%: marca, botão, item ativo, marcador | texto quase-preto por cima 6,93 |
| claro | `#FFC99E` | texto secundário no escuro; fundo no modo claro | no escuro 8,38 |
| quase-branco | `#FAF6F2` | texto no escuro; fundo do modo claro | quase-preto 17,76 |
| principal-texto | `#BA5200` | link e ícone pequeno em fundo claro | no quase-branco 4,55 |
| destaque | `#2400F2` | chamada rara (até 2% da tela); no escuro só preenchimento com texto quase-branco | 8,29 |

Reprovados, logo proibidos: principal sobre quase-branco e branco sobre principal (2,56), destaque sobre quase-preto (2,14) ou escuro (1,40). Texto sobre vídeo vai numa placa quase-preto a 85%. Estado nunca é só cor: vai a palavra ("Estável", "Instável", "Crítico").

**Fontes.** Títulos e nome em Barlow Semi Condensed 600/700. Texto em Atkinson Hyperlegible Next 400/700. Números e rótulos técnicos em Atkinson Hyperlegible Mono 500/700 com `tabular-nums`. Saem Inter, Michroma, JetBrains Mono e Font Awesome; os ícones passam a ser SVG de traço. **Escala (px):** 48 display (só no hero) / 32 / 24 / 18 / 16 corpo / 14 legenda. Overlay: 64 velocidade, 40 bitrate e RTT. Linha 1,08 nos títulos e 1,5 no texto. Campo com 16 no celular.

**Espaço e grade.** Espaços de 4, 8, 12, 16, 20, 24 e 32 px; o que as prévias têm fora disso se arredonda. O dashboard ocupa a tela cheia. Em 1440 são três colunas: lista 320, mapa e telemetria 380. De 768 a 1180, lista e mapa, com a telemetria em gaveta. Abaixo de 768, o mapa fica no topo, a folha passa por cima e as abas ficam embaixo. Páginas de texto vão até 1200 px, com parágrafos de até 68 caracteres. Toque mínimo de 44 px.

**Raio, sombra e borda.** A borda de 1 px separa tudo. Sem glow, sem sombra colorida e sem degradê. Círculo só em marcador, avatar e ponto ao vivo. Foco com contorno de 2 px na principal. Raio e sombra seguem o estilo.

**Tom e botões.** Português direto, frase curta, verbo no imperativo ("Copiar chave"). O estado vem em palavra ("Ao vivo", "Sinal perdido"). Nada de "Bem-vindo", exclamação ou número de enfeite. Hora em America/Sao_Paulo. O primário tem fundo principal e texto quase-preto 700, um por tela. O secundário tem borda de 1 px no claro. O terciário é só texto.

**Estilo escolhido: B · Glassmorphism.** A coluna A fica só como registro da alternativa.

**Mapa de fundo.** Tiles padrão do OpenStreetMap escurecidos por filtro CSS no tile pane (nunca nos marcadores), sem chave, com a atribuição do OSM sempre visível. A URL vem da variável `MAP_TILE_URL` (padrão `https://tile.openstreetmap.org/{z}/{x}/{y}.png`), servida ao front pela API, para quem tiver outro provedor. A CARTO saiu: exige chave e hoje mostra "API KEY REQUIRED".

| | A · Blueprint (prancheta de campo) | B · Glassmorphism (vidro quente) |
|---|---|---|
| Ideia | O mapa fica entre réguas de coordenadas, com uma grade de lat/long de 1 px; o selecionado projeta linhas tracejadas até as réguas. | O mapa ocupa a tela cheia, e a interface flutua em vidro (véu de 8%, blur de 24, saturate de 120%; a 170% o laranja do marcador vira halo e derruba o contraste do texto). O topo fica 94% opaco. |
| Forma | Raio 0, sem sombra. O estado aparece no preenchimento (cheio, hachurado ou laranja). Topo de 48 px. | Raio de 28 nos painéis e 16 nas linhas, com uma sombra só no vidro. Fundo sólido se `prefers-reduced-transparency`. |
| Movimento | Pulso no marcador ao vivo. Números trocam sem mexer o layout. | Mola sem quique nas abas. A folha de 3 alturas segue o dedo 1:1. Toque em 0,97. |

Nas duas: animar só `transform` e `opacity`, interação frequente entre 100 e 150 ms, hover só com `(hover: hover)`, e `prefers-reduced-motion` desliga tudo. O overlay do OBS usa a placa a 85%, sem vidro.

**Proibido.** Degradê (roxo ou amarelo→laranja), glow, 3D, emoji como ícone, fileira de cards iguais, lorem e número, depoimento ou streamer inventado (como "viewers" falso). Também logo, nome ou cor de Twitch, Kick, YouTube, OBS, Streamlabs, BELABOX ou Discord, ícone de rota laranja, forma de onda, letra larga sci-fi e esconder a atribuição do mapa.

**Marca.** O wordmark é "RatoNet" em Barlow Semi Condensed 700, com +0,005em e N maiúsculo. O símbolo é o pino-rato (`marca/simbolos/simbolo-b.svg`), com 1,36× o corpo e vão de 0,2×. O respiro é x (0,514× o corpo). Mínimos: 100 px na horizontal e 16 px só o símbolo. Não esticar, não trocar as cores, não pôr sombra. **Rodapé:** "RatoNet · código aberto · Captando", link para https://github.com/Captando/RatoNet e status real lido da API. Sem CNPJ e sem razão social.
