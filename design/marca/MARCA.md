# RatoNet: marca

**O que é:** mantém lives IRL no ar juntando várias conexões de internet, com telemetria e mapa ao vivo, em código aberto.
**Para quem:** streamers IRL que transmitem da rua, da estrada e de lugares remotos, e a audiência que acompanha essas lives.
**Personalidade:** resistente, direta, viva.
**Ponto de partida:** o laranja atual `#FF8C00`, para manter a continuidade com o que os streamers já conhecem.

Todas as contas foram feitas em Python (`colorsys` para HSB/RGB e a fórmula de luminância relativa da WCAG 2.x). O script fica fora do repositório. A saída resumida está colada abaixo.

---

## 1. Paleta

### 1.1 A conta do matiz

```
partida #FF8C00 -> H 32,94°  S 100%  B 100%
destaque bruto:  32,94 - 137,5 = -104,56 -> +360 = 255,44°
  Twitch #9146FF  H 264,3°  distância 8,9°   <- menos de 15°, precisa girar
  Discord #5865F2 H 234,9°  distância 20,5°
  Facebook Gaming H 213,9°  distância 41,6°
  Kick, YouTube, Streamlabs, TikTok: mais de 77°
condição: |(Hp - 137,5) - 264,3| >= 15
  -> Hp <= 26,8°  (descendo, continua laranja)
  -> Hp >= 56,8°  (subindo, já é amarelo, fica fora da família)
menor giro: 32,94° -> 26,5°  (-6,44°, arredondado em meio grau)
conferido depois de arredondar o HEX: destaque 248,9°, a 15,4° da Twitch
```

BELABOX: o site não tem cor-assinatura. É Bootstrap padrão, e o `#603CBA` do código é a cor padrão de ladrilho do gerador de favicon. OBS não tem matiz (cinza escuro).

**Observação honesta sobre o Discord (não é plataforma de live, mas aparece em todo overlay):** depois do giro, o destaque fica a **14,0°** do blurple. Não tem como escapar dentro do laranja: para ficar a 15° da Twitch **e** do Discord, o destaque teria de sair da faixa 219,9° a 279,3° (234,9 − 15 até 264,3 + 15). Isso exige uma principal fora de 357,4° a 56,8° (faixa + 137,5°), ou seja, fora de todo o vermelho-laranja-amarelo. Segui a regra do dono, que é a Twitch. A diferença para o Discord está na saturação (100% contra 64%: azul-ultramar profundo, não lavanda) e no uso: no máximo 10% da tela, nunca em botão de comunidade.

**Laranjas parecidos fora do setor:** Grafana `#F46800` (0,9°), SoundCloud `#FF5500` (6,5°), Strava `#FC4C02` (8,7°). A marca se separa deles pelo símbolo, pelo nome e pelo par com o ultramar. Por isso fica proibido: degradê amarelo→laranja (Grafana), ícone de linha de rota em laranja (Strava) e forma de onda (SoundCloud).

### 1.2 As seis cores (mais uma derivada)

```
principal       HSB( 26,5°, 100,0%, 100,0%)  #FF7100  RGB(255, 113,   0)  L=0,3307
destaque        HSB(249,0°, 100,0%,  95,0%)  #2400F2  RGB( 36,   0, 242)  L=0,0679   26,5 - 137,5 = -111 -> 249°
claro           HSB( 26,5°,  38,2%, 100,0%)  #FFC99E  RGB(255, 201, 158)  L=0,6550   S 100 x 0,382 = 38,2
escuro          HSB( 26,5°, 100,0%,  38,2%)  #612B00  RGB( 97,  43,   0)  L=0,0427   B 100 x 0,382 = 38,2  (antes do ajuste)
escuro ajustado HSB( 26,5°, 100,0%,  34,1%)  #572600  RGB( 87,  38,   0)  L=0,0341   ver 1.4
quase-branco    HSB( 26,5°,   3,0%,  98,0%)  #FAF6F2  RGB(250, 246, 242)  L=0,9265
quase-preto     HSB( 26,5°,  30,0%,   7,0%)  #120F0C  RGB( 18,  15,  12)  L=0,0050
principal-texto HSB( 26,5°, 100,0%,  73,0%)  #BA5200  RGB(186,  82,   0)  L=0,1647   ver 1.4
```

Nos neutros, com pouca saturação, o arredondamento para HEX desloca o matiz lido de volta (26,5° vira 30°). A cor é a mesma, isso é esperado.

| Nome | HSB | HEX | RGB | Onde usar |
|---|---|---|---|---|
| principal | 26,5° / 100% / 100% | `#FF7100` | 255, 113, 0 | marca, botões, marcador do streamer no mapa |
| destaque | 249° / 100% / 95% | `#2400F2` | 36, 0, 242 | só chamadas e detalhes, até 10% da tela; no escuro, só como preenchimento com texto quase-branco |
| claro | 26,5° / 38,2% / 100% | `#FFC99E` | 255, 201, 158 | fundos e cartões no modo claro; texto secundário no escuro |
| escuro | 26,5° / 100% / 34,1% | `#572600` | 87, 38, 0 | superfícies e bordas no escuro; texto no claro |
| quase-branco | 26,5° / 3% / 98% | `#FAF6F2` | 250, 246, 242 | fundo do modo claro; texto do escuro |
| quase-preto | 26,5° / 30% / 7% | `#120F0C` | 18, 15, 12 | fundo do produto (mapa, painéis, overlays); texto do claro |
| principal-texto | 26,5° / 100% / 73% | `#BA5200` | 186, 82, 0 | principal com o brilho reduzido, só para texto e ícone pequeno em fundo claro |

### 1.3 Proporção 60/30/10

| Modo | 60% (base) | 30% (estrutura) | 10% (ação) |
|---|---|---|---|
| Escuro: produto, mapa, overlays | quase-preto | escuro (cartões, painéis, bordas) | principal; destaque no máximo 2% |
| Claro: páginas e documentação | quase-branco | claro (cartões, faixas) | principal; destaque no máximo 2% |

### 1.4 Contraste (WCAG: normal 4,5:1, grande 3:1)

```
texto / fundo                    razão     normal  grande
quase-preto  / quase-branco      17,76:1   passa   passa
escuro       / quase-branco      11,61:1   passa   passa
principal-texto / quase-branco    4,55:1   passa   passa
quase-preto  / claro             12,83:1   passa   passa
escuro       / claro              8,38:1   passa   passa
quase-preto  / principal          6,93:1   passa   passa    (texto do botão)
quase-branco / destaque           8,29:1   passa   passa    (chamada)
destaque     / quase-branco       8,29:1   passa   passa
quase-branco / quase-preto       17,76:1   passa   passa
claro        / quase-preto       12,83:1   passa   passa
principal    / quase-preto        6,93:1   passa   passa
quase-branco / escuro            11,61:1   passa   passa
claro        / escuro             8,38:1   passa   passa
principal    / escuro             4,53:1   passa   passa
--- reprovados, viram proibidos ---
principal    / quase-branco       2,56:1   não     não
quase-branco / principal          2,56:1   não     não
destaque     / quase-preto        2,14:1   não     não
quase-preto  / destaque           2,14:1   não     não
destaque     / escuro             1,40:1   não     não
```

**Ajustes, só no brilho:**

1. **Principal como texto em fundo claro:** dava 2,56:1. Baixei o brilho de 100% para **73%**: `#BA5200`, 4,55:1. Virou o token `principal-texto`. A principal pura continua no botão, com texto quase-preto (6,93:1).
2. **Principal sobre escuro:** com o escuro do método (`#612B00`, B 38,2%), dava 4,11:1. A principal já está em B 100% e não sobe mais. Por isso baixei o brilho do **escuro**, de 38,2% para **34,1%**: `#572600`, 4,53:1. Os outros pares do escuro melhoraram (quase-branco 10,53 para 11,61; claro 7,61 para 8,38).
3. **Destaque em fundo escuro:** dava 2,14:1. Nem com B 100% passa (2,30:1, `#2600FF`): só o brilho não resolve. Regra: no escuro, o destaque só aparece como **preenchimento com texto quase-branco por cima** (8,29:1). Nunca como texto, linha ou ícone solto sobre quase-preto ou escuro.
4. **Texto branco sobre a principal** (2,56:1): não se usa. O botão principal leva texto quase-preto.

**Sobre vídeo (overlays):** todo texto vai numa placa quase-preto a 85%. No pior caso, vídeo branco por trás, a placa vira `#363330`: quase-branco 11,67:1, claro 8,43:1, principal 4,55:1.

---

## 2. Logo

### 2.1 Três ideias de símbolo (grade 32 x 32, sem fonte, sem degradê)

| | Símbolo | Conceito |
|---|---|---|
| A | **Feixe** | Três conexões entram e saem como um sinal só, o ponto ao vivo. |
| B | **Pino-rato** (recomendado) | O pino do mapa ganhou orelha e aponta para onde a live vai. |
| C | **Toca** | A brecha por onde a live passa quando a rede fecha. |

**Por que o B.** Ele é o próprio marcador do mapa: gira com o rumo do GPS (N, NE, L, S na folha 02). Assim, a marca aparece exatamente onde o produto acontece. Lê em 16 px (orelha, focinho e olho continuam separados) e usa o nome sem cair em rato de desenho: é um círculo, uma ponta tangente e uma orelha recortada. A é abstrato demais e em 16 px vira um tridente. C lê bem pequeno, mas lembra porta ou ícone de casa.

**Construção do B:** cabeça = círculo r 8,5 em (12; 18,25) com ponta tangente em (29,5; 18,25), ângulo de 60,9°. Orelha = círculo r 5,5 em (7,75; 10,89), a 120° do centro da cabeça, com folga de 2,25 recortada na cabeça (máscara r 7,75). Olho = furo r 2 em (19,75; 16,75). A folga e o olho foram aumentados depois do teste em 16 px: com 1,75 e 1,7 eles viravam borrão.

### 2.2 Logotipo

- **Fonte:** Barlow Semi Condensed, peso 700. Espaçamento +0,005 em (praticamente zero). O nome é escrito "RatoNet", com o N maiúsculo para separar as duas palavras sem espaço.
- **Por quê:** a Barlow foi desenhada a partir da sinalização pública da Califórnia (placas de estrada, ônibus, trens). É a "fonte de estrada" sem ser a das placas brasileiras. A versão semicondensada economiza largura nos overlays e na barra do painel. O peso 700 segura a leitura sobre vídeo, e os terminais levemente arredondados conversam com os círculos do símbolo.
- **Proporção horizontal:** lado do símbolo = 1,36 x corpo do nome; vão = 0,2 x corpo; centro do símbolo alinhado ao meio da altura das maiúsculas.
- **Proporção empilhada:** lado do símbolo = 2,1 x corpo; vão = 0,18 x corpo; tudo centralizado.

### 2.3 Versões (folha 02)

| Versão | Símbolo | Nome | Fundo |
|---|---|---|---|
| Principal horizontal, positiva | principal | quase-preto | quase-branco ou claro |
| Principal horizontal, negativa | principal | quase-branco | quase-preto ou escuro |
| Empilhada (positiva e negativa) | idem | idem | idem |
| Só o símbolo | principal | (sem nome) | qualquer neutro; no mapa, gira com o rumo |
| Monocromática escura | quase-preto | quase-preto | quase-branco, claro ou principal (brindes) |
| Monocromática clara | quase-branco | quase-branco | quase-preto, escuro ou foto escura |

### 2.4 Respiro e tamanho mínimo

- **Respiro:** **x** em volta de todo o conjunto, sendo x a altura do "x" do nome = 0,514 x corpo do nome (medido no canvas: 51,4 px com o nome a 100 px). Com o nome a 64 px, x = 33 px. Só o símbolo: respiro de 1/4 do lado.
- **Mínimo:** horizontal 100 px de largura ou 25 mm; empilhada 48 px ou 12 mm; símbolo 16 px ou 5 mm. Abaixo disso, usar só o símbolo.

### 2.5 Usos proibidos

- Esticar, achatar ou inclinar.
- Trocar as cores (símbolo em destaque, nome em laranja, nome em principal sobre claro).
- Pôr sombra, brilho, contorno, degradê ou 3D.
- Aplicar sobre foto ou vídeo sem contraste. Sobre imagem, use a placa quase-preto a 85% ou a versão monocromática clara.
- Mudar a fonte do nome, separar "Rato Net" ou escrever tudo em maiúsculas.
- Girar o símbolo fora do mapa. O giro só existe para indicar rumo.
- Recriar o símbolo com dois olhos ou duas orelhas de frente: lembra marca famosa de desenho.

---

## 3. Tipografia e extras

| Papel | Fonte (Google Fonts) | Pesos | Por quê |
|---|---|---|---|
| Títulos e nome | Barlow Semi Condensed | 600, 700 | DNA de placa de estrada, estreita, firme |
| Texto | Atkinson Hyperlegible Next | 400, 700 | Feita pelo Braille Institute para legibilidade; ajuda quem lê o painel no celular, no sol, em movimento |
| Números de telemetria | Atkinson Hyperlegible Mono | 500, 700 | Mono, então os algarismos já são tabulares (87 e 111 têm a mesma largura); 0/O e 1/l bem distintos; mesma família do texto |

Use `font-variant-numeric: tabular-nums` nos números mesmo assim. Barlow também tem `tnum`, se um título levar número.

As três famílias (OFL) são servidas pelo próprio RatoNet, em `static/fonts/`, com os `@font-face` no topo de `static/css/base.css`: nenhuma página chama Google Fonts.

**Escala (px):** 48 display (só hero) / 32 h1 / 24 h2 / 18 h3 / 16 corpo / 14 legenda. Números do overlay: 64 velocidade / 40 bitrate e RTT, com a unidade a 14 em claro. Altura de linha: títulos 1,08; texto 1,5.

**Pattern "o bando"** (`pattern.svg`, ladrilho de 192 px que fecha sem emenda): 14 pino-ratos de 28 px seguindo o mesmo rumo (−24°) e um na contramão (156°) por ladrilho. Escuro sobre quase-preto (1,53:1): é textura, nunca vai atrás de texto pequeno. No modo claro, troque o `fill` por claro sobre quase-branco. Nas redes, pinte um único rato de principal para marcar "a sua live" (folha 04). Alinhe a borda do texto num vão da grade (`background-position: 16px 0` com painel em x = 640) para não cortar rato ao meio.

---

## 4. Entrega

- `static/css/tokens.css`: a fonte única dos tokens (`:root` com `--cor-*`, papéis do modo escuro e `[data-tema="claro"]`, fontes, escala e medidas do logo).
- `simbolos/simbolo-a.svg`, `simbolo-b.svg`, `simbolo-c.svg`: viewBox 0 0 32 32, preenchimento `#FF7100`. Para outra cor, troque o valor ou use `currentColor` inline. O B é o oficial e vive em `static/brand/`.
- `pattern.svg`.
- `static/brand/og-image.png`: banner social/OG 1200x630 com o pattern.

### SVG dos símbolos

```svg
<!-- A. Feixe -->
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
  <g fill="none" stroke="#FF7100" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M4.25 8H11L19 16"/><path d="M4.25 16H19"/><path d="M4.25 24H11L19 16"/>
  </g>
  <circle cx="23.5" cy="16" r="6" fill="#FF7100"/>
</svg>

<!-- B. Pino-rato (recomendado) -->
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" fill="#FF7100">
  <mask id="rn-b">
    <rect width="32" height="32" fill="#fff"/>
    <circle cx="7.75" cy="10.89" r="7.75" fill="#000"/>
    <circle cx="19.75" cy="16.75" r="2" fill="#000"/>
  </mask>
  <path mask="url(#rn-b)" d="M29.5 18.25L16.13 10.82A8.5 8.5 0 1 0 16.13 25.68Z"/>
  <circle cx="7.75" cy="10.89" r="5.5"/>
</svg>

<!-- C. Toca -->
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" fill="#FF7100">
  <path d="M9 3H23A6 6 0 0 1 29 9V29H22V19A6 6 0 0 0 10 19V29H3V9A6 6 0 0 1 9 3Z"/>
  <circle cx="16" cy="23.5" r="2.75"/>
</svg>
```

Ao usar o B inline várias vezes na mesma página, dê um `id` diferente à máscara em cada cópia, ou use `<symbol>` + `<use>` como no `pattern.svg`.

### Resumo para o cliente (5 linhas)

1. A RatoNet ganhou um símbolo próprio, o pino-rato: o marcador do mapa com orelha, que gira para onde a live está indo.
2. O laranja continua, só 6° mais quente (`#FF7100`), para o azul-ultramar de destaque não encostar no roxo da Twitch.
3. O nome usa Barlow, fonte nascida de placa de estrada; o texto usa Atkinson Hyperlegible, feita para ler rápido no celular e no sol.
4. Todos os pares de cor foram medidos pela WCAG; onde não passava, só o brilho foi ajustado, e as contas estão no MARCA.md.
5. Há três ideias de símbolo, seis versões do logo, tokens prontos em CSS e JSON, pattern e um banner 1200x630 para as redes.
