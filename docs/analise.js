/* BOTAO "ANALISAR COM CLAUDE" em cada ativo filtrado.
   Abre uma conversa nova em claude.ai com o pedido pronto; voce confere e aperta Enter.
   Nao usa chave de API nem guarda nada: roda na sua conta do Claude.
   A ficha com os numeros do mensal, semanal e diario e gravada pelo scanner em ativos/TICKER.txt. */
(function(){
  "use strict";
  const SITE=/github\.io$/.test(location.hostname)?location.href.replace(/[^/]*([?#].*)?$/,""):"https://cassiocarvalho750-create.github.io/TradeDesk/";
  const PAG=(location.pathname.split("/").pop()||"TradeDesk.html").replace(/\.html$/,"");
  // nome do setup, como a operacao e feita e o que o backtest mediu (teste_resumo.py: 225 ativos, nov/2020 a set/2026, com filtro e slippage)
  const S={
    TradeDeskRAPF:["RAPF e/ou 9.1 (compra)","Tendência de alta no mensal e no semanal; no diário o preço corrige com as médias de 9 e 21 caindo, e o gatilho é o candle que vira a média de 9 para cima. Compra 1 centavo acima da máxima desse candle, stop abaixo do último suporte, alvos 2:1 e 3:1. O 9.1 é parecido: preço acima da média de 200, recuo até a de 20 ou 50, e a média de 9 vira para cima depois de 3 candles de queda. Depois do gatilho diário, posso entrar no gráfico de 1 hora ou de 4 horas pelo DIDI, comprando 1 centavo acima da máxima do candle do DIDI, só no candle seguinte: Bollinger (8,2) abrindo, ADX (8) comprado e a média de 3 já acima da de 8 (a de 20 não precisa ter cruzado), com stop abaixo do último fundo do 1 hora ou, se ele ficar a menos de 2% da entrada, no stop do diário. No backtest de 2024 a 2026, essa entrada no 1 hora deu +0,15R no 3:1 (483 operações) e no 4 horas +0,22R (364), contra +0,04R da ordem normal do diário nos mesmos gatilhos, diferença que pode ser acaso; com stop a menos de 2% perdeu cerca de 0,4R por operação.","39% de acerto e +0,11R no 2:1; 33% e +0,20R no 3:1"],
    TradeDesk91:["9.1 (compra)","Preço acima da média de 200, recuo até a média de 20 ou 50, e o candle que vira a média de 9 para cima depois de 3 candles de queda. Compra 1 centavo acima da máxima desse candle, stop 1 centavo abaixo do último suporte, alvo 3:1.","32% de acerto e +0,15R no 3:1; 38% e +0,07R no 2:1"],
    TradeDesk:["DIDI, Agulhada (compra)","Bandas de Bollinger (8,2) abrindo, a média de 3 já cruzou a de 8 para cima no DIDI Index e ADX (8) comprado. No meu setup basta a média de 3: a de 20 não precisa ter cruzado a de 8, então não trate isso como defeito. Stop no último pivô de baixa.","33% de acerto e +0,07R"],
    TradeDeskVenda:["DIDI, Agulhada (venda)","Espelho da compra: Bollinger abrindo, DIDI cruzado para baixo e ADX vendido. Stop no último pivô de alta.","28% de acerto e −0,16R, ou seja, perdeu"],
    TradeDeskPullback:["Retorno à média (compra)","Ativo forte que recua até as médias e dá um candle de força. Compra acima da máxima, stop abaixo da mínima desse candle, saída na média de 20.","32% de acerto e +0,15R, dependente de poucos ganhos grandes"],
    TradeDeskQulla:["Qullamägi (compra)","Líder de momentum rompendo uma consolidação curta. Stop na mínima do dia anterior, alvo 3:1.","38% de acerto e +0,44R, mas só 93 casos"],
    TradeDeskInsidebar:["Inside bar (compra)","Tendência de alta, consolidação perto da média de 20 e rompimento do inside bar. Metade em 2R, metade em 3R.","48% de acerto e +0,18R, em 357 casos"],
    TradeDeskConsolidacao:["Figura de consolidação (compra)","Bandeira, triângulo ou retângulo em tendência de alta. Compra no rompimento, stop no fundo da figura.","39% de acerto e +0,05R, perto de zero"],
    TradeDeskConsolidacaoVenda:["Figura de baixa (venda)","Figura em tendência de baixa, venda na perda do suporte.","24% de acerto e −0,28R, ou seja, perdeu"],
    TradeDeskConfluencia:["Confluência (compra)","Figura de consolidação somada ao DIDI no diário e no gráfico de 4 horas.","figura com DIDI: 43% de acerto e +0,12R; a confirmação no 4h não foi medida"],
    TradeDeskConfluenciaVenda:["Confluência (venda)","Figura de baixa somada ao DIDI de venda.","as vendas perderam no backtest"],
    TradeDeskCompressao:["Compressão do DIDI (observação)","As três médias do DIDI estão juntas, prestes a cruzar. É lista de observação, não sinal de entrada.","não medido"],
    TradeDeskSemanalRAPF:["RAPF ou 9.1 no gráfico SEMANAL (compra)","Mensal com as médias 9, 21 e 50 em ordem e subindo; no semanal, a média de 50 subindo e o candle semanal que vira a média de 9 para cima depois de uma correção. Compra 1 centavo acima da máxima desse candle semanal, na semana seguinte; stop abaixo do último suporte do semanal; alvos 2:1 e 3:1. Depois do gatilho semanal, posso entrar no diário pelo DIDI, comprando 1 centavo acima da máxima do candle do DIDI, só no pregão seguinte: Bollinger (8,2) abrindo, ADX (8) comprado e a média de 3 já acima da de 8 (a de 20 não precisa ter cruzado), com stop abaixo do último fundo do diário.","46% de acerto e +0,33R no 2:1; 41% e +0,49R no 3:1, com cerca de 3 a 4 meses por operação. Comprar uma semana qualquer dos mesmos ativos rendeu parecido, então o gatilho não mostrou vantagem própria"],
    TradeDeskMensalRAPF:["RAPF ou 9.1 no gráfico MENSAL, com entrada pelo DIDI no SEMANAL (compra)","No mensal, a média de 50 subindo e o candle do mês que vira a média de 9 para cima depois de uma correção. Depois que o mês fecha com esse gatilho, entro no semanal pelo DIDI, até o fim do mês seguinte: Bollinger (8,2) abrindo, ADX (8) comprado e a média de 3 já acima da de 8 (a de 20 não precisa ter cruzado). Compra 1 centavo acima da máxima do candle semanal do DIDI, só na semana seguinte; stop 1 centavo abaixo do último fundo do semanal, com risco de até 30%; metade no 2:1 e o resto no 3:1 ou na perda da média de 21 do semanal.","57% de acerto e de +0,68R a +0,80R, conforme a saída do resto, em só 113 operações de 2021 a 2026, com cerca de 9 meses por operação. O mesmo DIDI no semanal sem o gatilho mensal rendeu +0,50R, então a vantagem do gatilho mensal não está comprovada"],
    TradeDeskForex:["DIDI em moedas e commodities","Mesmo setup do DIDI, aplicado a pares de moedas e commodities.","não medido"]};
  S.TradeDeskConfluenciaQulla=S.TradeDeskConfluencia;
  const setup=S[PAG]||["(setup da página "+PAG+")","",""];

  const limpa=t=>(t||"").replace(/↗/g,"").replace(/\s+/g," ").trim();
  function tickerDe(tk){ const a=tk.querySelector("a"); return limpa(a?a.textContent:tk.childNodes[0]&&tk.childNodes[0].textContent||tk.textContent).split(" ")[0].replace(".SA",""); }
  // o que o card (ou a linha da tabela, com os titulos das colunas) mostra na tela
  function lido(tk,t){
    const tr=tk.closest("tr");
    if(tr){ const th=[...tr.closest("table").querySelectorAll("thead th")]; return [...tr.children].map((c,i)=>i?limpa(th[i]&&th[i].textContent)+": "+limpa(c.textContent):"").filter(Boolean).join("; "); }
    const card=tk.closest(".gcard,.card")||tk.parentElement, linha=[...document.querySelectorAll("tbody tr")].find(r=>{const k=r.querySelector(".tk"); return k&&tickerDe(k)===t;});
    const c=card.cloneNode(true); c.querySelectorAll("svg,canvas,script,style,.bt-claude").forEach(e=>e.remove());
    c.querySelectorAll("*").forEach(e=>e.append(" "));
    const s=limpa(c.textContent).slice(0,700);
    return linha?lido(linha.querySelector(".tk"),t)+". Etiquetas do card: "+s:s;
  }
  function pedido(tk){
    const t=tickerDe(tk), b3=/\d$/.test(t)&&/^[A-Z]{4}\d/.test(t), fx=PAG==="TradeDeskForex";
    const quem=fx?`o ativo ${t} (moeda ou commodity)`:`a ação ${t} (${b3?"B3, Brasil":"bolsa dos EUA"})`;
    return `Analise ${quem}, que apareceu no meu scanner TradeDesk no setup ${setup[0]}. Responda em português, de forma objetiva.

1) DADOS DO GRÁFICO: abra ${SITE}ativos/${encodeURIComponent(t)}.txt e leia o arquivo inteiro. Ele traz mensal, semanal e diário (candles, médias, volume, topos e fundos). Se não abrir ou for de outra data, avise e não invente números.

2) NOTÍCIAS: pesquise na web os fatos relevantes e recentes, com data e fonte: último resultado e projeções da empresa, data do próximo balanço, oferta de compra ou fusão em andamento, processos ou decisões de reguladores, venda ou compra por diretores, mudança em índice, situação do setor. Diga se algum fato explica o movimento do gráfico. Se houver oferta de compra, compare o preço dela com meus alvos.

3) GRÁFICO: analise nesta ordem. Mensal: tendência, posição em relação ao topo histórico, se está esticado. Semanal: topos e fundos, médias, se a correção é saudável ou virou consolidação. ${PAG==="TradeDeskMensalRAPF"?"O gatilho desta operação está no MENSAL e a entrada é pelo SEMANAL: avalie neles a qualidade do gatilho e da entrada, e use o diário só como apoio. Diário:":PAG==="TradeDeskSemanalRAPF"?"O gatilho desta operação está no SEMANAL: avalie nele a qualidade do gatilho e use o diário só como apoio. Diário:":"Diário: qualidade do gatilho,"} suporte do stop, resistências até os alvos, volume, embolado ou respirando.

4) CONCLUSÃO: o que está a favor, o que está contra, o que invalidaria a operação e se os alvos cabem antes da próxima resistência e do próximo balanço. Termine com uma leitura clara: favorável, neutra ou desfavorável, e o grau de confiança. Seja crítico: não force um lado e diga o que não deu para verificar.

MEU SETUP: ${setup[1]} No meu backtest: ${setup[2]||"não medido"}.
Risco 0,5% do capital por operação, com no máximo 6% em risco somando as posições abertas.

O QUE O SCANNER MOSTROU: ${lido(tk,t)}`;
  }
  function aviso(t){
    let d=document.getElementById("avisoClaude");
    if(!d){ d=document.createElement("div"); d.id="avisoClaude"; d.setAttribute("role","status"); document.body.append(d); }
    d.textContent=t; d.className="on"; clearTimeout(aviso.t); aviso.t=setTimeout(()=>d.className="",9000);
  }
  const est=document.createElement("style");
  est.textContent=`.bt-claude{font-family:inherit;font-size:11px;font-weight:600;line-height:1.2;letter-spacing:0;text-transform:none;margin-left:8px;padding:4px 9px;border-radius:6px;border:1px solid #d97757;background:rgba(217,119,87,.12);color:#f0a184;cursor:pointer;white-space:nowrap;vertical-align:middle}
  .bt-rel{border-color:#58a6ff;background:rgba(88,166,255,.12);color:#9cc9ff;text-decoration:none}.bt-rel:hover{background:rgba(88,166,255,.26)!important;color:#cfe4ff!important}
  .bt-claude:hover{background:rgba(217,119,87,.26);color:#ffc4ad}.bt-claude:focus-visible{outline:2px solid #58a6ff;outline-offset:2px}
  #avisoClaude{position:fixed;left:50%;bottom:22px;transform:translateX(-50%);max-width:min(560px,92vw);background:#111823;color:#e6edf3;border:1px solid #d97757;border-radius:8px;padding:11px 16px;font-size:13px;line-height:1.45;display:none;z-index:99}#avisoClaude.on{display:block}`;
  document.head.append(est);
  function poe(){
    document.querySelectorAll(".tk").forEach(tk=>{
      if(tk.dataset.claude||!tickerDe(tk)) return;
      if(tk.closest("tr")&&document.querySelector(".gcard")) return;      // paginas com grafico: o botao fica so no card
      tk.dataset.claude="1";
      const b=document.createElement("button"); b.type="button"; b.className="bt-claude"; b.textContent="Analisar com Claude";
      b.title="Abre uma conversa no Claude com o pedido pronto: notícias da empresa e gráficos mensal, semanal e diário";
      b.onclick=e=>{ e.preventDefault(); e.stopPropagation();
        const q=pedido(tk); try{ navigator.clipboard&&navigator.clipboard.writeText(q).catch(()=>{}); }catch(_){}
        window.open("https://claude.ai/new?q="+encodeURIComponent(q),"_blank","noopener");
        aviso("Abri o Claude com o pedido pronto. Confira e aperte Enter. Se a caixa vier vazia, cole com Ctrl+V: o texto também foi copiado.");
      };
      if(tk.tagName==="TD"||tk.closest("tr")) tk.append(b); else { const m=tk.nextElementSibling; (m&&m.classList.contains("mkt")?m:tk).after(b);
        // relatorio da operacao (Relatorio.html), so nas tres abas principais
        const aba={TradeDeskMensalRAPF:"mensal",TradeDeskSemanalRAPF:"semanal",TradeDeskRAPF:"diario"}[PAG];
        if(aba){ const r=document.createElement("a"); r.className="bt-claude bt-rel"; r.textContent="Relatório"; r.target="_blank"; r.rel="noopener"; r.href="Relatorio.html?aba="+aba+"&t="+encodeURIComponent(tickerDe(tk)); r.title="Abre o relatório da operação: motivo da entrada, gráficos, stop e alvos, pronto para salvar em PDF"; b.after(r); } }
    });
  }
  let ag; const obs=new MutationObserver(()=>{ clearTimeout(ag); ag=setTimeout(poe,60); });
  obs.observe(document.body,{childList:true,subtree:true}); poe();
  window.pedidoClaude=pedido;      // para teste
})();
