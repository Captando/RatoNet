/* RatoNet, comportamento da base (sem dependências). Script comum:
   <script src="/static/js/ui.js" defer></script>
   Expõe window.RatoUI e liga sozinho, ao carregar:
   - [data-segmentado]  controle segmentado com indicador em mola
   - [data-folha]       folha inferior de 3 alturas no celular
   - [data-segredo]     botão mostrar/ocultar de um campo de segredo (clique delegado)
   - [data-copiar] / [data-copiar-de]  copiar para a área de transferência com retorno (clique delegado)
   Tudo respeita prefers-reduced-motion: a mola pula direto para o fim.
   Na página, pegue a instância com RatoUI.folha(el) / RatoUI.segmentado(el) (idempotentes), não com el.rato:
   script inline roda antes do DOMContentLoaded, quando o ligar() automático ainda não passou. */
(() => {
  'use strict';

  const ICONES = '/static/icons/icons.svg';
  const raiz = document.documentElement;
  const reduz = matchMedia('(prefers-reduced-motion: reduce)');
  const movel = matchMedia('(max-width: 767px)');
  const token = (nome, padrao) => parseFloat(getComputedStyle(raiz).getPropertyValue(nome)) || padrao;

  // ---------------------------------------------------------------
  // Mola (Apple: resposta + amortecimento). Parte do valor e da velocidade atuais,
  // então pode ser interrompida e redirecionada no meio.
  // est = { x, v, raf }; limiar = quão perto do alvo conta como parado (na unidade de x).
  // ---------------------------------------------------------------
  function mola(est, alvo, { resposta = 0.34, amortecimento = 1, limiar = 0.3 } = {}, aplicar, fim) {
    cancelAnimationFrame(est.raf);
    if (reduz.matches) { est.x = alvo; est.v = 0; aplicar(alvo); if (fim) fim(); return; }
    const k = (2 * Math.PI / resposta) ** 2;
    const c = 4 * Math.PI * amortecimento / resposta;
    let t0 = performance.now();
    const passo = (t) => {
      const dt = Math.min((t - t0) / 1000, 1 / 30); t0 = t;
      for (let i = 0; i < 4; i++) { const h = dt / 4; est.v += (-k * (est.x - alvo) - c * est.v) * h; est.x += est.v * h; }
      if (Math.abs(est.x - alvo) < limiar && Math.abs(est.v) < limiar * 12) {
        est.x = alvo; est.v = 0; aplicar(alvo); if (fim) fim(); return;
      }
      aplicar(est.x);
      est.raf = requestAnimationFrame(passo);
    };
    est.raf = requestAnimationFrame(passo);
  }
  const molaPadrao = () => ({ resposta: token('--mola-resposta', 0.34), amortecimento: token('--mola-amortecimento', 1) });
  const molaFolha = () => ({ resposta: token('--mola-folha-resposta', 0.3), amortecimento: token('--mola-folha-amortecimento', 0.8) });
  const projetar = (v, d = 0.998) => (v / 1000) * d / (1 - d);                    // aonde o arraste "ia" parar
  const borracha = (x, dim, c = 0.55) => (x * dim * c) / (dim + c * Math.abs(x));  // limite macio

  // ---------------------------------------------------------------
  // Controle segmentado. Botões com data-valor e aria-pressed.
  // Botões têm a mesma largura (grid 1fr), então o indicador só anda em translateX.
  // Avisa com o evento "segmentado:mudou" (detail.valor), que borbulha.
  // ---------------------------------------------------------------
  function segmentado(el) {
    if (el.rato) return el.rato;
    const botoes = [...el.querySelectorAll('button[data-valor]')];
    let ind = el.querySelector('.segmentado-ind');
    if (!ind) {
      ind = document.createElement('span');
      ind.className = 'segmentado-ind';
      ind.setAttribute('aria-hidden', 'true');
      el.prepend(ind);
    }
    el.style.setProperty('--n', botoes.length);
    const est = { x: 0, v: 0, raf: 0 };
    const aplicar = (x) => { ind.style.transform = `translateX(${x * 100}%)`; };
    const api = {
      valor: () => (botoes.find((b) => b.getAttribute('aria-pressed') === 'true') || {}).dataset?.valor,
      selecionar(valor, { animar = true, avisar = false } = {}) {
        const i = botoes.findIndex((b) => b.dataset.valor === valor);
        if (i < 0) return;
        botoes.forEach((b, j) => b.setAttribute('aria-pressed', String(j === i)));
        if (animar) mola(est, i, { ...molaPadrao(), limiar: 0.002 }, aplicar);
        else { cancelAnimationFrame(est.raf); est.x = i; est.v = 0; aplicar(i); }
        if (avisar) el.dispatchEvent(new CustomEvent('segmentado:mudou', { bubbles: true, detail: { valor } }));
      },
    };
    botoes.forEach((b) => b.addEventListener('click', () => {
      if (b.getAttribute('aria-pressed') !== 'true') api.selecionar(b.dataset.valor, { avisar: true });
    }));
    api.selecionar(api.valor() ?? botoes[0]?.dataset.valor, { animar: false });
    el.rato = api;
    return api;
  }

  // ---------------------------------------------------------------
  // Folha inferior (só abaixo de 768 px). Arraste 1:1 pela .folha-cabeca, velocidade na soltura,
  // projeção do impulso para escolher a altura, limite com borracha. A alça também é botão
  // (clique alterna; setas sobem e descem) para quem não arrasta.
  // data-alturas: px ou % da janela, separados por vírgula; 100% = a folha inteira. 0 = fechada.
  // data-nivel: altura inicial (índice). Evento "folha:mudou" (detail.nivel, detail.altura).
  // ---------------------------------------------------------------
  function folha(el, { alturas = el.dataset.alturas || '148,45%,100%', nivel: nivelInicial = Number(el.dataset.nivel ?? 1) } = {}) {
    if (el.rato) return el.rato;
    const cabeca = el.querySelector('.folha-cabeca') || el;
    const alca = el.querySelector('.folha-alca');
    const lista = String(alturas).split(',').map((s) => s.trim());
    const est = { x: 0, v: 0, raf: 0 };
    let H = 0, nivel = nivelInicial, id = null, y0 = 0, p0 = 0, hist = [], moveu = false, ignorarClique = false;

    const medir = () => { H = el.offsetHeight; };
    const detentes = () => lista.map((s) => Math.min(H, s.endsWith('%') ? Math.round(innerHeight * parseFloat(s) / 100) : parseFloat(s)));
    const yDe = (vis) => H - vis;
    const aplicar = (y) => { est.x = y; el.style.transform = `translate3d(0,${y}px,0)`; };
    // na altura mais baixa (148 px) só a cabeça aparece: o resto sai do foco e do leitor de tela (WCAG 2.4.11)
    const resto = cabeca === el ? [] : [...el.children].filter((f) => f !== cabeca);
    const baixa = (sim) => {
      if (sim && resto.some((f) => f.contains(document.activeElement))) alca?.focus({ preventScroll: true });
      resto.forEach((f) => { f.inert = sim; });
    };
    const marcar = () => {
      const ds = detentes();
      el.dataset.nivel = nivel;
      if (alca) alca.setAttribute('aria-expanded', String(nivel === lista.length - 1));
      el.inert = ds[nivel] === 0;   // fechada: fora do foco e do leitor de tela
      baixa(nivel === 0 && ds[0] > 0);
    };

    const api = {
      nivel: () => nivel,
      alturas: () => (medir(), detentes()),
      ir(i, { v = 0, cfg = molaPadrao() } = {}) {
        if (!movel.matches) return;
        medir();
        nivel = Math.max(0, Math.min(lista.length - 1, i));
        est.v = v;
        marcar();
        mola(est, yDe(detentes()[nivel]), cfg, aplicar);
        el.dispatchEvent(new CustomEvent('folha:mudou', { bubbles: true, detail: { nivel, altura: detentes()[nivel] } }));
      },
      pular(i = nivel) {  // sem animação (troca de layout, conteúdo novo)
        if (!movel.matches) return;
        medir(); cancelAnimationFrame(est.raf);
        nivel = Math.max(0, Math.min(lista.length - 1, i));
        marcar(); aplicar(yDe(detentes()[nivel]));
      },
      layout() {
        if (movel.matches) api.pular(nivel);
        else { cancelAnimationFrame(est.raf); el.style.transform = ''; el.inert = false; baixa(false); }
      },
    };

    // foco de teclado abaixo da borda visível (Tab até a linha cortada ou o rodapé): a folha sobe até a altura que o mostra
    el.addEventListener('focusin', (e) => {
      if (!movel.matches || id !== null || !e.target.matches(':focus-visible')) return;
      medir();
      const ds = detentes(), fundo = e.target.getBoundingClientRect().bottom - el.getBoundingClientRect().top;
      if (fundo <= ds[nivel]) return;
      const i = ds.findIndex((d) => d >= fundo);   // alturas em ordem crescente
      api.ir(i < 0 ? ds.length - 1 : i);
    });

    cabeca.addEventListener('pointerdown', (e) => {
      if (!movel.matches || id !== null || e.button > 0) return;              // um dedo só
      if (e.target.closest('button, a, input, select, textarea, [data-sem-arrasto]') && !e.target.closest('.folha-alca')) return;
      id = e.pointerId; moveu = false; medir(); cancelAnimationFrame(est.raf);
      y0 = est.x; p0 = e.clientY; hist = [[e.timeStamp, e.clientY]];
    });
    cabeca.addEventListener('pointermove', (e) => {
      if (e.pointerId !== id) return;
      const d = e.clientY - p0;
      if (!moveu) {
        if (Math.abs(d) < 8) return;                                        // histerese antes de decidir que é arraste
        moveu = true; cabeca.setPointerCapture(id); el.setAttribute('data-arrastando', '');
      }
      const ds = detentes(), topo = yDe(Math.max(...ds)), base = yDe(Math.min(...ds));
      let y = y0 + d;
      if (y < topo) y = topo - borracha(topo - y, H);
      if (y > base) y = base + borracha(y - base, H);
      aplicar(y);                                                           // 1:1, sem mola enquanto o dedo está na tela
      hist.push([e.timeStamp, e.clientY]); if (hist.length > 5) hist.shift();
    });
    const soltar = (e) => {
      if (e.pointerId !== id) return;
      id = null;
      if (!moveu) return;
      el.removeAttribute('data-arrastando');
      ignorarClique = true; setTimeout(() => { ignorarClique = false; }, 0);
      const [ta, ya] = hist[0], [tb, yb] = hist[hist.length - 1];
      const v = tb > ta && e.timeStamp - tb < 100 ? (yb - ya) / ((tb - ta) / 1000) : 0;   // parou antes de soltar: sem impulso
      const visProj = H - (est.x + projetar(v));
      const ds = detentes();
      const alvo = ds.reduce((m, d, i) => (Math.abs(d - visProj) < Math.abs(ds[m] - visProj) ? i : m), 0);
      api.ir(alvo, { v, cfg: Math.abs(v) > 300 ? molaFolha() : molaPadrao() }); // quique leve só se houve impulso
    };
    cabeca.addEventListener('pointerup', soltar);
    cabeca.addEventListener('pointercancel', soltar);
    if (alca) {
      alca.addEventListener('click', () => {
        if (ignorarClique) return;
        const ultimo = lista.length - 1;
        api.ir(nivel >= ultimo ? Math.min(1, ultimo) : ultimo);
      });
      alca.addEventListener('keydown', (e) => {
        if (e.key === 'ArrowUp') { e.preventDefault(); api.ir(nivel + 1); }
        if (e.key === 'ArrowDown') { e.preventDefault(); api.ir(nivel - 1); }
      });
    }
    movel.addEventListener('change', api.layout);
    let rafResize = 0;
    addEventListener('resize', () => { cancelAnimationFrame(rafResize); rafResize = requestAnimationFrame(() => { if (id === null) api.layout(); }); });
    api.layout();
    el.rato = api;
    return api;
  }

  // ---------------------------------------------------------------
  // Com um <dialog> modal aberto, o resto da página fica atrás do ::backdrop e inerte (fora do leitor de tela).
  // Toast e aviso falado vão para dentro do diálogo do alto. Não usamos popover: por cima de um modal ele
  // apareceria, mas continuaria inerte e o aria-live não seria lido.
  // ---------------------------------------------------------------
  function camada() {
    let d = null;
    try { d = [...document.querySelectorAll('dialog:modal')].pop(); } catch { /* sem :modal (navegador antigo) */ }
    return d || document.body;
  }

  // ---------------------------------------------------------------
  // Toast: RatoUI.toast('Chave copiada', { tipo: 'ok' | 'erro' | 'info', duracao: 4000 }). Devolve a função que fecha.
  // Entra e sai pelo topo, com transição (não keyframe: dois seguidos não pulam).
  // A região viva já está vazia na página desde o carregamento: NVDA e VoiceOver pulam a que nasce com texto.
  // ---------------------------------------------------------------
  let caixa = null, caixaPosta = 0;   // caixaPosta: quando a caixa entrou na camada em que está
  const colocar = (alvo) => { alvo.append(caixa); caixaPosta = performance.now(); };
  function prepararCaixa() {
    if (caixa) return;
    caixa = document.createElement('div');
    caixa.className = 'toasts';
    caixa.setAttribute('role', 'status');
    caixa.setAttribute('aria-live', 'polite');
    colocar(document.body);
  }
  function toast(texto, { tipo = 'info', duracao = 4000 } = {}) {
    prepararCaixa();
    const alvo = camada();
    if (caixa.parentNode !== alvo) {
      colocar(alvo);
      // diálogo fechado esconde o que tem dentro: a caixa volta para a camada de baixo, com os toasts
      if (alvo !== document.body) alvo.addEventListener('close', () => { if (caixa.parentNode === alvo) colocar(camada()); }, { once: true });
    }
    const t = document.createElement('div');
    t.className = 'toast';
    t.dataset.tipo = tipo;
    t.dataset.estado = 'entrando';
    const ic = { ok: 'check', erro: 'alerta' }[tipo];
    if (ic) t.innerHTML = `<svg class="ico" aria-hidden="true"><use href="${ICONES}#i-${ic}"/></svg>`;
    const span = document.createElement('span');
    span.textContent = texto;
    t.append(span);
    let fechado = false;
    const entrar = () => {
      if (fechado) return;
      caixa.append(t);
      while (caixa.children.length > 3) caixa.firstElementChild.remove();
      t.getBoundingClientRect();           // aplica o estado inicial antes de tirar o data-estado
      t.removeAttribute('data-estado');
    };
    // caixa recém-posta (criada ou levada de camada): o texto só entra 100 ms depois dela, senão o leitor de tela não lê
    const espera = caixaPosta + 100 - performance.now();
    if (espera > 0) setTimeout(entrar, espera); else entrar();
    const fechar = () => {
      if (fechado) return; fechado = true;
      t.dataset.estado = 'saindo';
      const fim = () => t.remove();
      t.addEventListener('transitionend', fim, { once: true });
      setTimeout(fim, 700);
    };
    if (duracao > 0) setTimeout(fechar, duracao);
    return fechar;
  }

  // ---------------------------------------------------------------
  // Copiar. Usa a Clipboard API; sem contexto seguro (http na rede local), cai no execCommand.
  // ---------------------------------------------------------------
  async function copiar(texto) {
    try { await navigator.clipboard.writeText(texto); return true; } catch { /* segue para o plano B */ }
    const antes = document.activeElement;   // select() rouba o foco; devolvemos depois
    const ta = document.createElement('textarea');
    ta.value = texto;
    ta.setAttribute('readonly', '');
    ta.style.cssText = 'position:fixed;top:0;left:0;opacity:0;pointer-events:none';
    document.body.append(ta);
    ta.select();
    ta.setSelectionRange(0, ta.value.length);  // iOS não seleciona textarea readonly só com select()
    let ok = false;
    try { ok = document.execCommand('copy'); } catch { ok = false; }
    ta.remove();
    antes?.focus?.({ preventScroll: true });
    return ok;
  }

  let anuncio = null;
  function anunciar(texto) {  // leitor de tela, sem toast visível
    if (!anuncio) {
      anuncio = document.createElement('div');
      anuncio.className = 'sr';
      anuncio.setAttribute('aria-live', 'polite');
    }
    const alvo = camada();
    if (anuncio.parentNode !== alvo) alvo.append(anuncio);
    anuncio.textContent = '';
    setTimeout(() => { anuncio.textContent = texto; }, 50);
  }

  // ---------------------------------------------------------------
  // Cliques delegados: servem para conteúdo criado depois (innerHTML).
  // ---------------------------------------------------------------
  document.addEventListener('click', async (e) => {
    const seg = e.target.closest('[data-segredo]');
    if (seg) {
      const campo = document.getElementById(seg.dataset.segredo);
      if (!campo) return;
      const mostrar = campo.type === 'password';
      campo.type = mostrar ? 'text' : 'password';
      seg.setAttribute('aria-pressed', String(mostrar));
      const nome = seg.dataset.nome || 'segredo';
      seg.setAttribute('aria-label', `${mostrar ? 'Ocultar' : 'Mostrar'} ${nome}`);
      return;
    }
    const cp = e.target.closest('[data-copiar], [data-copiar-de]');
    if (!cp || cp.disabled) return;
    let texto = cp.dataset.copiar;
    if (cp.dataset.copiarDe) {
      const fonte = document.querySelector(cp.dataset.copiarDe);
      texto = fonte ? ('value' in fonte ? fonte.value : fonte.textContent.trim()) : '';
    }
    if (!texto) return;
    const ok = await copiar(texto);
    if (!ok) { toast('Não deu para copiar. Selecione o texto e copie à mão.', { tipo: 'erro' }); return; }
    anunciar(cp.dataset.copiado || 'Copiado');
    const rotulo = cp.querySelector('.rotulo');
    const uso = cp.querySelector('use');
    clearTimeout(cp.ratoTimer);
    if (!cp.hasAttribute('data-copiado-ativo')) {
      cp.ratoOriginal = [rotulo && rotulo.textContent, uso && uso.getAttribute('href')];
    }
    cp.setAttribute('data-copiado-ativo', '');
    if (rotulo) rotulo.textContent = cp.dataset.copiado || 'Copiado';
    if (uso) uso.setAttribute('href', `${ICONES}#i-check`);
    cp.ratoTimer = setTimeout(() => {
      cp.removeAttribute('data-copiado-ativo');
      if (rotulo) rotulo.textContent = cp.ratoOriginal[0];
      if (uso) uso.setAttribute('href', cp.ratoOriginal[1]);
    }, 1600);
  });

  // ---------------------------------------------------------------
  // Pequenos ajudantes de dado
  // ---------------------------------------------------------------
  function medidor(el, valor) {  // saúde 0 a 100 no .medidor (ou .barra-mini)
    const v = Math.max(0, Math.min(100, Math.round(Number(valor) || 0)));
    el.style.setProperty('--valor', v);
    if (el.getAttribute('role') === 'meter') el.setAttribute('aria-valuenow', v);
  }
  // coordenadas iguais em todas as páginas: pt-BR (vírgula decimal), 4 casas (cerca de 11 m), sem milhar, "; " entre as duas
  const fmtGrau = new Intl.NumberFormat('pt-BR', { useGrouping: false, minimumFractionDigits: 4, maximumFractionDigits: 4 });
  const coordenadas = (lat, lng) => `${fmtGrau.format(lat)}; ${fmtGrau.format(lng)}`;
  function iniciais(nome) {
    const p = String(nome || '').split(/\s+/).filter((w) => /[\p{L}\p{N}]/u.test(w));
    return p.slice(0, 2).map((w) => [...w.replace(/[^\p{L}\p{N}]/gu, '')][0] || '').join('').toUpperCase() || '?';
  }
  function corDoTexto(hex) {  // quase-preto ou quase-branco, o que contrastar mais com a cor do streamer
    const m = /^#?([0-9a-f]{6})$/i.exec(hex || '');
    if (!m) return 'var(--cor-quase-preto)';
    const [r, g, b] = [0, 2, 4].map((i) => {
      const c = parseInt(m[1].slice(i, i + 2), 16) / 255;
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.18 ? 'var(--cor-quase-preto)' : 'var(--cor-quase-branco)';
  }

  // ---------------------------------------------------------------
  // Etiquetas de marcador que se cruzam no mapa. A selecionada (.sel) fica onde está; cada outra tenta, nesta ordem:
  // o lado que a página escolheu, o outro lado do pino, só a velocidade (.curta) e, por fim, sem etiqueta (o pino fica).
  // Chame depois de desenhar os marcadores e a cada moveend (o Leaflet também o dispara no fim do zoom).
  // livre.esq: px à esquerda do mapa cobertos por um painel; a etiqueta só vira para a esquerda se terminar depois dele.
  // ---------------------------------------------------------------
  function separarEtiquetas(raiz, livre = {}) {
    const borda = raiz.getBoundingClientRect(), ocupado = [];
    const bate = (r) => ocupado.some((o) => r.left < o.right && r.right > o.left && r.top < o.bottom && r.bottom > o.top);
    const sel = (m) => m.classList.contains('sel');
    for (const m of [...raiz.querySelectorAll('.marcador')].sort((a, b) => sel(b) - sel(a))) {
      const et = m.querySelector('.marcador-etiqueta');
      if (!et) continue;
      const esq = m.ratoEsq ??= m.classList.contains('esq');   // .esq da página: à direita bateria nos painéis
      const opcoes = sel(m) ? [[esq, '']] : [[esq, ''], ...(esq ? [] : [[true, '']]), [esq, 'curta'], [esq, 'sem-etiqueta']];
      let r = null;
      for (const [lado, forma] of opcoes) {
        m.classList.toggle('esq', lado);
        m.classList.remove('curta', 'sem-etiqueta');
        if (forma) m.classList.add(forma);
        if (forma === 'sem-etiqueta') { r = null; break; }
        r = et.getBoundingClientRect();
        if (sel(m) || (!bate(r) && (lado === esq || r.left >= borda.left + (livre.esq || 0)))) break;
      }
      if (r) ocupado.push(r);
    }
  }

  function ligar(raizBusca = document) {
    raizBusca.querySelectorAll('[data-segmentado]').forEach(segmentado);
    raizBusca.querySelectorAll('[data-folha]').forEach((el) => folha(el));
  }
  const iniciar = () => { prepararCaixa(); ligar(); };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', iniciar);
  else iniciar();

  window.RatoUI = { ICONES, mola, projetar, borracha, segmentado, folha, toast, copiar, anunciar, medidor, coordenadas, iniciais, corDoTexto, separarEtiquetas, ligar };
})();
