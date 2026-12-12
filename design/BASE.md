# Base do redesign: guia de uso

Fonte de verdade: `static/css/tokens.css`, `static/css/base.css`, `static/js/ui.js`, `static/icons/icons.svg`. A galeria `design/componentes.html` mostra tudo funcionando (sirva por http).

BASE RATONET: GUIA DE USO (direção B, vidro quente). A galeria /design/componentes.html mostra cada item abaixo funcionando e usa os mesmos caminhos absolutos /static/. Para abri-la, sirva a raiz do repositório por http (python3 -m http.server); por file:// o <use> do sprite externo não carrega.

1) <head> de toda página
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover, interactive-widget=resizes-content">
<meta name="theme-color" content="#120F0C"><meta name="color-scheme" content="dark">
<link rel="icon" href="/static/brand/favicon.svg" type="image/svg+xml"><link rel="icon" href="/static/brand/favicon-32.png" sizes="32x32"><link rel="apple-touch-icon" href="/static/brand/apple-touch-icon.png">
<link rel="preload" href="/static/fonts/atkinson-hyperlegible-next-var-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/static/fonts/barlow-semi-condensed-700-latin.woff2" as="font" type="font/woff2" crossorigin>   (wordmark e títulos acima da dobra; sem isto o topo muda de largura quando a fonte chega)
[com mapa: <link rel="stylesheet" href="/static/vendor/leaflet-1.9.4/leaflet.css"> ANTES dos dois abaixo]
<link rel="stylesheet" href="/static/css/tokens.css"><link rel="stylesheet" href="/static/css/base.css">
[com mapa: <script src="/static/vendor/leaflet-1.9.4/leaflet.js"></script>]
<script src="/static/js/ui.js" defer></script>
<script src="/static/js/SUA-PAGINA.js" defer></script>   (o script da página vem DEPOIS do ui.js e também com defer; os dois rodam em ordem, antes do DOMContentLoaded. Script inline não aceita defer: se for inline, ponha o código dentro de document.addEventListener('DOMContentLoaded', …).)
- Os integrity do CDN continuam valendo no arquivo local: leaflet.js sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=, leaflet.css sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=.
- As fontes vêm de base.css: nenhum <link> ao Google. Font Awesome e o CDN do Tailwind saem do projeto.
- OG: og:image = URL absoluta para /static/brand/og-image.png (1200x630).
- Manifest do PWA (próxima fase): /static/brand/icon-192.png e icon-512.png com purpose "any"; icon-maskable-512.png com purpose "maskable"; background_color e theme_color #120F0C.
- App de tela cheia (mapa, painel): <html lang="pt-BR" data-app>. Overlay do OBS: <html data-overlay>, que deixa o fundo transparente.
- Modo claro, só em páginas de texto: data-tema="claro" no html ou num bloco. Nele, foco e erro viram principal-texto e o link dentro de .cartao vira escuro (já vem pronto).

2) Tokens: só var(--...). Nenhuma página escreve cor solta.
- Paleta: --cor-principal #FF7100, --cor-principal-texto, --cor-destaque, --cor-claro, --cor-escuro, --cor-quase-branco, --cor-quase-preto.
- Papéis: --fundo, --superficie, --texto, --texto-2 (claro), --texto-3 (legenda, claro a 80%), --link, --acao, --acao-texto, --acao-hover, --chamada, --chamada-texto, --foco, --erro, --erro-texto.
- Linhas e preenchimentos: --linha, --linha-fraca, --linha-forte (borda de campo, 3:1), --linha-hover, --preenchimento, --preenchimento-hover, --preenchimento-forte, --selecionado, --anel-selecionado (3:1), --campo-fundo, --tick-vazio, --tom-1 a --tom-4.
- Vidro: --vidro-veu, --vidro-filtro (blur 24, saturate 120%, brightness .68), --vidro-borda, --vidro-solido (opaco), --topo-fundo, --topo-filtro (blur 20, saturate 120%), --placa-overlay, --sombra-vidro (a única sombra). Mapa: --mapa-filtro, --etiqueta-filtro (blur 12, saturate 120%). Todo backdrop-filter sai de um token; saturate passa de 120% nunca (halo laranja).
- Fontes: --fonte-titulo (Barlow), --fonte-texto (Atkinson Next), --fonte-numero (Atkinson Mono).
- Tamanhos: --texto-48, -32, -24, -18, -16, -14; --numero-64, --numero-40.
- Espaços: --e-4, -8, -12, -16, -20, -24, -32 (só estes).
- Raios: --raio-painel 28, --raio-linha 16, --raio-pilula.
- Medidas: --toque 44, --topo 60, --coluna-lista 320, --coluna-telemetria 380, --largura-texto 1200, --medida-texto 68ch.
- Camadas: --z-mapa 0, --z-painel 800, --z-folha 850, --z-topo 1000, --z-toast 1100.
- Movimento: --dur-toque 100ms, --dur-rapida 150ms, --dur-media 220ms, --dur-toast 400ms; --ease-out, --ease-in-out, --ease-folha; --escala-toque .97. As --mola-* são lidas pelo ui.js.
- Todo hover novo vai dentro de @media (hover: hover) and (pointer: fine).
- Toda transição nova: só transform e opacity (REGRAS), nunca "all" e nunca cor. A cor de hover troca direto, sem transição.

3) Classes de base.css
- Tipografia: h1, h2, h3 (ou .h1, .h2, .h3), .display (48, só no hero), .legenda, .texto-2, .texto-3. Use .num em todo número (mono + tabular-nums; b.num em 700). Mais: .prosa (68ch), .conteudo (largura máxima 1200 + respiro), .sr (só leitor de tela), .pular (link de pular com 44 px de altura, href="#conteudo").
- Rolagem: o html já tem scroll-padding-top da altura do topo. Foco por Tab/Shift+Tab e âncoras param abaixo do cabeçalho fixo; não precisa de scroll-margin.
- Ícone: <svg class="ico" aria-hidden="true"><use href="/static/icons/icons.svg#i-NOME"/></svg>. Padrão 20px; outro tamanho com style="--ico:16px". Botão só com ícone leva aria-label. Em .selo (14 px), .linha-meta e .linha-sub (16 px) o traço já cai para 1,5. Ícone detalhado (i-satelite, i-cpu, i-bateria-carregando) só a partir de 20 px; a 14/16 px use os simples (i-alerta, i-pino, i-check).
- Nomes de ícone: i-mapa, i-grade (eyeRat), i-dividir (Split), i-mais, i-menos, i-localizar, i-enquadrar, i-pino, i-pino-off, i-bateria, i-bateria-carregando, i-cpu, i-termometro, i-sinal, i-wifi, i-satelite, i-rede, i-link, i-copiar, i-olho, i-olho-fechado, i-chave, i-lixeira, i-sair, i-check, i-x, i-seta, i-chevron, i-externo, i-atualizar, i-alerta, i-play, i-ao-vivo, i-usuario, i-escudo.
- Símbolo da marca: #pino-rato (viewBox 0 0 32 32, pinta com currentColor).
- Marca: <a class="marca" href="/"><svg class="marca-simbolo" viewBox="0 0 32 32" aria-hidden="true"><use href="/static/icons/icons.svg#pino-rato"/></svg><span translate="no">RatoNet</span></a>. Ponto ao vivo: <span class="ponto-vivo"></span>.
- Cabeçalho: <header class="topo"> com .topo-esq | centro opcional (ex.: .segmentado) | .topo-dir. Sem centro, ponha só os dois (nada de <span> vazio): a base dá o resto da linha à .topo-dir. Elemento position:fixed DENTRO do .topo fica preso a ele (o backdrop-filter vira o bloco de contenção): deixe-o fora do <header>. Separador: .topo-divisor (some no celular). Tudo com .esconder-celular some abaixo de 768. A marca nunca encolhe; qualquer outro filho de .topo-esq (rótulo, nome) corta sozinho com reticências quando falta espaço (entre 768 e cerca de 880 px o rótulo "Componentes" vira "Comp…"). Marca + segmentado de 3 botões cabem a partir de 320 px. Não ponha overflow:hidden em .topo-esq (corta o anel de foco da marca). O conteúdo abaixo do topo precisa de padding-top: calc(var(--topo) + env(safe-area-inset-top,0px)).
- Superfícies: .vidro (véu 8%, blur 24, saturate 120%, raio 28; vira sólido sozinho sem backdrop-filter, em reduced-transparency e em contraste alto). Mais: .cartao (superfície sólida), .separador.
- Botões: .botao junto com .botao-primario (fundo principal, texto quase-preto 700, um por tela), .botao-secundario (borda claro), .botao-terciario (só texto), .botao-destrutivo (excluir/remover: borda principal de 2 px, a linguagem de erro; rótulo com verbo e objeto, "Excluir conta", nunca "OK"; #i-lixeira opcional) ou .botao-icone (44x44; .sem-fundo tira o fundo); .botao-largo ocupa 100%; .botao-gigante (64 px, texto 18) é a ação principal de uso no carro. Estados: disabled ou aria-disabled="true"; enviando = aria-busy="true", com texto terminando em "…".
- Campos: <div class="campo"><label for=x>Rótulo</label><input class="entrada" id=x name autocomplete><p class="campo-ajuda">…</p><p class="campo-erro" id=x-erro><svg class="ico"…#i-alerta/>Mensagem com a correção.</p></div>.
  - Erro: aria-invalid="true" + aria-describedby no input; esconda o .campo-erro com hidden quando não houver erro.
  - .entrada.num para chaves e URLs; textarea.entrada; select dentro de <div class="selecao"><select class="entrada">.
  - Campo + botão na mesma linha: .campo-acao.
- Segredo: <div class="campo-segredo"><input class="entrada num" id="k" type="password"><button type="button" class="botao botao-icone" data-segredo="k" data-nome="chave" aria-pressed="false" aria-label="Mostrar chave"><svg class="ico ico-mostrar"…#i-olho/><svg class="ico ico-ocultar"…#i-olho-fechado/></button></div>.
- Copiar: <button class="botao botao-secundario" data-copiar-de="#k" data-copiado="Copiada"><svg class="ico"…#i-copiar/><span class="rotulo">Copiar chave</span></button>. Para um texto fixo, data-copiar="texto". Funciona em http sem contexto seguro (plano B com execCommand) e devolve o foco ao botão.
- Toggle: <label class="toggle"><input type="checkbox" role="switch"> Texto</label>.
- Segmentado: <div class="segmentado" data-segmentado role="group" aria-label="Modo de visualização"><button type="button" data-valor="mapa" aria-pressed="true">…</button>…</div>. Os botões têm a mesma largura; o indicador (criado pelo JS) ocupa a célula com 4 px de recuo e anel de 3:1. No celular os ícones somem.
- Selos (sempre com a palavra): .selo junto com .selo-vivo ("Ao vivo"), .selo-off ("Offline"), .selo-instavel ("Instável", tem fundo escuro próprio e pode levar #i-alerta) ou .selo-critico ("Crítico"); .selo sozinho = neutro ("Sem dados").
- Medidores: .medidor (20 tracinhos de 5 pontos) com role="meter" aria-valuemin=0 aria-valuemax=100 aria-label e style="--valor:94"; .medidor.grande no overlay. .barra-mini (32x4, --valor). Conexões: <div class="barra-links"><i class="tom-1" style="flex:12"></i>…</div>; legenda com .amostra.tom-N ou .amostra.off.
- Lista: <ul class="lista" role="list"><li><button class="linha" aria-pressed="false">…</button></li></ul>. A linha ativa usa aria-pressed="true" (ou aria-current).
  - Dentro de .linha: <span class="avatar" style="--cor:#hex;--cor-texto:VAR" aria-hidden="true">AB</span> + <span class="linha-txt"> com .linha-titulo (corta em 2 linhas), .linha-meta (selos, velocidade) e .linha-sub (ícone + <span> com reticências), depois o lado:
    <span class="linha-lado"><span class="sr">Saúde do vídeo: </span><span class="num">94</span><span class="sr"> de 100</span><span class="barra-mini" style="--valor:94"></span></span>
    Sem dado: <span class="linha-lado"><span class="sr">Sem dados de saúde</span><span class="num" aria-hidden="true">–</span><span class="barra-mini"></span></span>. NÃO use aria-label em <span> (o ARIA 1.2 proíbe e o VoiceOver pode ignorar).
  - Avatar maior: .avatar.grande (48).
- Painel de dados: .bloco (borda no topo) com .bloco-titulo (<span> à direita em peso normal); .numero-grande (.num 64 + .unidade), .numero-grande.medio (40); <dl class="dados"><div><dt>Bateria</dt><dd>…</dd></div></dl>.
- Folha inferior (só abaixo de 768; acima disso é painel comum e a página a posiciona, ex.: lista 320 à esquerda): <section class="folha vidro" data-folha data-alturas="148,45%,100%" data-nivel="1"><header class="folha-cabeca"><button type="button" class="folha-alca" aria-label="Expandir ou recolher a lista"></button>…</header><div class="folha-corpo">…</div></section>.
  - data-alturas aceita px ou % da janela, em ordem crescente; 100% = a folha inteira; 0 = fechada (aí ela fica inert e sem sombra).
  - Na altura mais baixa acima de 0 (ex.: 148), só a .folha-cabeca fica no foco e no leitor de tela; o resto vira inert. Foco de teclado que cai abaixo da borda visível (Tab até a linha cortada ou o rodapé) sobe a folha até a altura que o mostra.
  - O arraste vale só na .folha-cabeca. Botões dentro dela não iniciam arraste; para outro elemento ficar de fora, use data-sem-arrasto.
  - .folha-corpo tem padding de 4 px para o anel de foco de uma .linha de largura cheia caber no overflow. Pode aumentar, não zere.
  - NÃO coloque a folha dentro de elemento com z-index ou transform (stacking context): deixe-a como filha do body.
- Barra de ação no pé: <div class="acao-fixa">[.campo-erro opcional]<button class="botao botao-primario botao-largo botao-gigante">…</button></div> como último filho de um contêiner flex em coluna. No celular fica grudada no pé (sticky, fundo do topo, área segura); a partir de 768 vira bloco comum.
- Diálogo de confirmação: <dialog class="dialogo" aria-labelledby aria-describedby><h2 class="h3">Pergunta?</h2><p>O que se perde.</p>[.campo para digitar o nome]<div class="dialogo-acoes"><button class="botao botao-secundario">Cancelar</button><button class="botao botao-destrutivo">Excluir conta</button></div></dialog>.
  - Abra com showModal(): o navegador põe o foco no primeiro controle (campo ou Cancelar; a ação vem depois) e Esc fecha (evento close com returnValue vazio = não). Fundo sólido, uma sombra, ::backdrop na placa a 85%, entrada em opacity + scale(.96).
  - Com <form method="dialog">, a grade passa para o form e value="sim" no botão vira dlg.returnValue. Vários parágrafos: embrulhe num <div class="prosa">.
- Toast: o ui.js põe a caixa (aria-live, no topo) vazia no body já no carregamento; leitor de tela pula região viva que nasce com texto. Com um <dialog> modal aberto, a caixa vai para dentro dele (acima do ::backdrop; fora do diálogo tudo fica inerte). O texto só entra 100 ms depois de a caixa ser posta (no carregamento ou ao mudar de camada). Quando o diálogo fecha, a caixa volta com os toasts. RatoUI.anunciar também entra no diálogo.
- Vazio: <div class="vazio"><svg class="vazio-simbolo" viewBox="0 0 32 32" aria-hidden="true"><use href="/static/icons/icons.svg#pino-rato"/></svg><p>…</p>[.botao opcional]</div>. Não repita o título da seção: uma frase com o que vai aparecer ou o que fazer (h3 só se a seção não tiver título).
- Mapa:
  - Contêiner com class="mapa"; a posição fica com a página, ex.: position:fixed; inset:0; z-index:var(--z-mapa). O filtro escurece só o .leaflet-tile-pane. O foco do mapa (o Leaflet põe tabindex=0) já aparece por dentro (outline-offset -4px).
  - JS: L.map(el,{zoomControl:false}); map.attributionControl.setPrefix(false); L.tileLayer(MAP_TILE_URL ?? 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19, attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'}). A atribuição já vem estilizada e nunca pode ser escondida.
  - Atribuição: o link tem 44 px de área de toque (cresce para dentro do mapa, sem aumentar a caixa) e anel por dentro (outline-offset -2px), que não é cortado no canto. No computador fica embaixo à direita; abaixo de 768, só em <html data-app>, a base a leva ao ALTO à esquerda (logo abaixo do topo), porque a folha cobre o pé da tela. Overlay e página comum mantêm embaixo à direita. Não ponha nada fixo por cima dela.
  - Controles: <div class="controles-mapa vidro" role="group" aria-label="Controles do mapa"> com .botao.botao-icone (i-mais, i-menos, <hr>, i-enquadrar ou i-localizar). A página os posiciona: no computador, embaixo à direita (ex.: right:var(--e-16); bottom:var(--e-32)); abaixo de 768, NO ALTO à direita: top: calc(var(--topo) + env(safe-area-inset-top,0px) + var(--e-8)); right: var(--e-12); bottom: auto. z-index: var(--z-painel).
  - Marcador: L.divIcon({className:'marcador-wrap', iconSize:[0,0], iconAnchor:[0,0], html:`<div class="marcador[ sel][ esq]" style="--cor:${cor}"><svg class="marcador-pino" viewBox="0 0 32 32" style="transform:rotate(${heading-90}deg)" aria-hidden="true"><use href="/static/icons/icons.svg#pino-rato"/></svg><span class="marcador-etiqueta"><span class="marcador-ponto"></span><span class="marcador-nome">${nomeEscapado}</span><span class="num">${vel}</span></span></div>`}). Use .sel no selecionado e .esq perto da borda direita, para a etiqueta passar ao lado esquerdo. O alvo de toque de 44 px em volta do pino já vem no CSS. Depois de desenhar e a cada moveend, chame RatoUI.separarEtiquetas(map.getContainer()): etiqueta que cruza outra vira de lado, fica só com a velocidade (.curta) ou some (.sem-etiqueta); a .sel nunca muda.
- Overlay OBS: .placa (quase-preto 85%, sem vidro), .placa-numero (64), .placa-numero.medio (40), .placa-unidade (24, claro), .placa-titulo, .placa-meta.
- Alto contraste do Windows (forced-colors): toggle, linha selecionada e indicador do segmentado já ganham cor do sistema ou contorno. Estado novo que dependa só de fundo ou sombra precisa da mesma atenção.

4) JS: window.RatoUI. O ui.js liga [data-segmentado] e [data-folha] sozinho no DOMContentLoaded; segredo e copiar vão por clique delegado e valem para HTML criado depois.
- Para usar a instância na página, CHAME a função, que é idempotente e devolve a instância: const folha = RatoUI.folha(document.getElementById('lista')); const modos = RatoUI.segmentado(el). Não leia el.rato: num script que roda antes do DOMContentLoaded ele ainda é undefined.
- RatoUI.segmentado(el) → {valor(), selecionar(valor,{animar,avisar})}. Evento 'segmentado:mudou' (e.detail.valor), que borbulha.
- RatoUI.folha(el,{alturas,nivel}) → {ir(i), pular(i), nivel(), alturas(), layout()}. Evento 'folha:mudou' (detail.nivel, detail.altura). As setas ↑/↓ na alça mudam a altura.
- RatoUI.toast(texto,{tipo:'ok'|'erro'|'info', duracao:4000}) → função que fecha.
- RatoUI.copiar(texto) → Promise<boolean> (o plano B devolve o foco ao elemento que o tinha).
- RatoUI.anunciar(texto): só para leitor de tela.
- RatoUI.medidor(el, 0-100): grava --valor e aria-valuenow.
- RatoUI.coordenadas(lat, lng) → "-23,5505; -46,6333": pt-BR, vírgula decimal, 4 casas, sem milhar, "; " entre as duas. Toda página que mostra coordenada usa esta.
- RatoUI.iniciais(nome) e RatoUI.corDoTexto(hex): este devolve 'var(--cor-quase-preto|branco)' para o --cor-texto do avatar.
- RatoUI.mola(est,alvo,{resposta,amortecimento,limiar},aplicar,fim), para pílulas de seleção próprias; já respeita reduced-motion.
- RatoUI.separarEtiquetas(contêinerDoMapa, { esq }): resolve etiquetas de .marcador que se cruzam (ver Mapa > Marcador). esq (opcional) = px do mapa cobertos por painel à esquerda; a etiqueta não vira para debaixo dele.
- RatoUI.ligar(raiz): religa segmentados e folhas inseridos depois.
- RatoUI.ICONES = '/static/icons/icons.svg'.
- Continua valendo static/js/dom.js (RatoNetUI.escapeHTML, safeURL, color): escape todo nome antes de innerHTML e valide a cor do streamer com RatoNetUI.color antes de pôr em style.

5) Regras práticas
- Velocidade e números de telemetria: Intl.NumberFormat('pt-BR',{useGrouping:false}). Em mono, "9.999" fica espaçado; use "9999".
- Hora em America/Sao_Paulo.
- Em svg dentro de contêiner de largura 0, use max-width:none (o reset dá max-width:100% ao svg).
- Toque mínimo de 44 px já vem nos componentes (incluindo marcador e link de pular).
- Foco visível de 2 px já é global (principal no escuro, principal-texto no claro); não remova outline e não ponha overflow:hidden colado num elemento focável sem 4 px de folga. Alvo de foco programático com tabindex="-1" (título da seção focado ao trocar de aba) não mostra anel: não é controle.
- Espaços só da escala (4/8/12/16/20/24/32); não use 2, 3 ou 6 px de gap, margem ou padding.

6) Mudanças da integração (a base absorveu o que as páginas contornavam)
- Diálogo: .dialogo, .dialogo-acoes e .botao-destrutivo na base; painel e admin apagaram o CSS local. tokens.css repete --placa-overlay no ::backdrop (antes do Chrome 122 / Safari 17.4 ele não herda do :root).
- Toast e RatoUI.anunciar entram no <dialog> modal aberto (antes ficavam atrás do ::backdrop e inertes).
- .folha-alca é flex com o traço no alto: o traço fica a 8 px do topo da folha, não mais a 24 px em cima do título. O index.html apagou o padding-top de contorno.
- .topo aceita dois filhos (.topo-dir vai sempre à última coluna; sem centro ela fica com o resto da linha). Saíram o <span>/<div> vazio da PWA, do painel e do admin e o grid local do index.html.
- Atribuição do Leaflet no alto só em html[data-app]; o overlay map.html apagou o contorno.
- prefers-reduced-motion também zera @keyframes (animation: none); o anel de "enviando" fica parado.
- .botao-gigante e .acao-fixa saíram das duas telas da PWA para a base.
- RatoUI.coordenadas: painel, admin e PWA mostram coordenadas do mesmo jeito (a PWA usava ponto e 6 casas).
