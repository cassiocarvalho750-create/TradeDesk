/* FILTRO DE TENDENCIA — faixa no topo das paginas do diario.
   Mostra quantos ativos o mensal + semanal liberaram e a lista deles.
   Uso: <script src="filtro.js" data-setup="didi" data-lado="compra"></script> */
(function(){
  const eu=document.currentScript, setup=eu.dataset.setup, lados=eu.dataset.lado.split(",");
  const cx=document.createElement("div");
  cx.style.cssText="max-width:1200px;margin:14px auto 0;padding:0 16px";
  eu.parentNode.insertBefore(cx,eu);
  const est=document.createElement("style");
  est.textContent=`.ft{border:1px solid #1e2a38;border-radius:8px;background:#111823;color:#e6edf3;font-size:13px;line-height:1.5}
  .ft summary{cursor:pointer;padding:10px 14px}.ft summary:focus-visible{outline:2px solid #58a6ff;outline-offset:2px}
  .ft .cp{padding:0 14px 12px;color:#9fb0c3}.ft h4{margin:10px 0 6px;font-size:12px;color:#e6edf3}
  .ft .ls{display:flex;flex-wrap:wrap;gap:6px}.ft .ls span{border:1px solid #1e2a38;border-radius:4px;padding:2px 7px;color:#e6edf3;font-size:12px}
  .ft .ls i{font-style:normal;color:#8fa1b5;margin-left:5px}.ft.av{border-color:#e3b341;padding:10px 14px}`;
  document.head.appendChild(est);
  const aviso=t=>{cx.innerHTML=`<div class="ft av">${t}</div>`;};
  // resultado medido na cesta de backtest (225 ativos, nov/2020 a set/2026)
  const MED={"didi|compra":["+0,108R","+0,176R"],"didi|venda":["−0,139R","−0,152R"],
             "rapf|compra":["+0,157R","+0,192R"],"9.1|compra":["+0,101R","+0,396R"],"retorno|compra":["+0,218R","+0,328R"]};
  fetch("painel_filtro.json?t="+Date.now(),{cache:"no-store"}).then(r=>r.ok?r.json():null).then(p=>{
    if(!p){ aviso("Filtro de tendência ainda não rodou. Os cards abaixo são da rodada anterior, sem filtro."); return; }
    if(!(setup in p.ligado)){ aviso("Este setup é novo e ainda não passou pelo filtro de tendência. Rode o scanner."); return; }
    if(!p.ligado[setup]){ aviso("Filtro de tendência desligado neste setup: todos os ativos são analisados."); return; }
    const quando=new Date(p.gerado_utc).toLocaleString("pt-BR",{day:"2-digit",month:"2-digit",hour:"2-digit",minute:"2-digit"});
    // o Yahoo as vezes entrega o candle do dia sem fechamento: dizer com que dado a pagina foi feita
    const dm=s=>s.split("-").reverse().slice(0,2).join("/"), D=p.dados||{};
    const cand=["EUA","B3"].filter(k=>D[k]).map(k=>`${k} ${dm(D[k].candle)}`).join(", ");
    const ruim=Object.keys(D).filter(k=>(D[k].faltando||[]).length);
    const alerta=ruim.length?`<div class="ft av" style="margin-bottom:8px"><b>Dados incompletos.</b> O Yahoo não entregou o pregão de ${ruim.map(k=>D[k].faltando.map(dm).join(", ")+" ("+k+")").join(" e ")}. Os sinais desses ativos podem estar errados: não opere por esta rodada e rode de novo mais tarde.</div>`:"";
    cx.innerHTML=alerta+lados.map(l=>{
      const L=p.lista[l], sinal=l==="compra"?">":"<", dir=l==="compra"?"cima":"baixo", tf=l==="compra"?"subindo":"caindo";
      const g={}; L.forEach(x=>(g[x.m]=g[x.m]||[]).push(x));
      const m=MED[setup+"|"+l];
      return `<details class="ft" style="margin-bottom:8px"><summary><b>Filtro de tendência · ${l}</b>: ${L.length} ativos liberados de ${p.n_analisados} · mensal a favor em ${p.n_mensal[l]} · ${quando}${cand?` · candles: ${cand}`:""}</summary>
      <div class="cp">Mensal: médias 9 ${sinal} 21 ${sinal} 50, as três apontadas para ${dir}. Semanal: topos e fundos ${tf}, médias alinhadas (a 9 pode cruzar a 21 na retração) e histórico de respeito às médias. ${p.n_sem_historico} ativos ficaram fora por terem menos de 50 meses de histórico.
      ${m?`<br>No backtest, por operação: liberados ${m[0]}, barrados ${m[1]}.`:""}
      ${Object.keys(g).sort().map(k=>`<h4>${k} (${g[k].length})</h4><div class="ls">${g[k].map(x=>`<span title="${x.x==="retracao"?"Semanal em retração. ":""}${x.p?"Costuma parar na média de "+x.p+". ":""}">${x.t}${x.a?`<i>na ${x.a}</i>`:""}</span>`).join("")}</div>`).join("")}
      <div style="margin-top:8px">"na 9", "na 21" ou "na 50": média do semanal em que o preço encostou nas duas últimas semanas fechadas.</div></div></details>`;
    }).join("");
  }).catch(()=>aviso("Não consegui ler o filtro de tendência."));
})();

/* ETIQUETA do mensal (topos e fundos de meses fechados). So informa: nao barra ninguem.
   Uso no card: ${tagMensal(a.mensal_tf,"compra")} */
window.tagMensal=(e,lado)=>{
  const T={subindo:["TOPOS E FUNDOS SUBINDO","Os 2 últimos topos e os 2 últimos fundos do mensal estão subindo."],
    caindo:["TOPOS E FUNDOS CAINDO","Os 2 últimos topos e os 2 últimos fundos do mensal estão caindo."],
    rompeu:["ACIMA DO ÚLTIMO TOPO","Topos e fundos não estão em ordem, mas o último mês fechou acima do último topo."],
    perdeu:["ABAIXO DO ÚLTIMO FUNDO","Topos e fundos não estão em ordem, e o último mês fechou abaixo do último fundo."],
    lateral:["LATERAL","Topos e fundos não estão em ordem, e o preço segue entre o último fundo e o último topo do mensal."],
    poucos:["POUCOS TOPOS E FUNDOS","Ainda não há 2 topos e 2 fundos confirmados no mensal."]}[e];
  if(!T) return "";
  const alta=["subindo","rompeu"].includes(e), baixa=["caindo","perdeu"].includes(e), favor=lado==="venda"?baixa:alta, contra=lado==="venda"?alta:baixa;
  const [f,c]=favor?["63,185,80","#3fb950"]:contra?["240,96,58","#ff8a65"]:e==="lateral"?["227,179,65","#e3b341"]:["107,125,146","#aab7c6"];
  return ` <span class="tagmes" style="display:inline-block;font-size:10.5px;font-weight:700;letter-spacing:.03em;padding:2px 7px;border-radius:5px;vertical-align:middle;white-space:nowrap;background:rgba(${f},.14);color:${c};border:1px solid rgba(${f},.45)" title="${T[1]} O topo ou fundo só vale depois de 3 meses. É informação, não filtro: nos testes, nenhuma situação do mensal se mostrou claramente melhor.">MENSAL: ${T[0]}</span>`;
};

/* FORCA DA TENDENCIA LONGA, 0 a 100 (RAPF e 9.1). Ordena os cards, nao barra ninguem. */
window.notaForca=a=>a.forca&&a.forca.nota!=null?a.forca.nota:null;
window.porForca=(a,b)=>(notaForca(b)??-1)-(notaForca(a)??-1);
window.tagForca=(a,curta)=>{
  const f=a.forca, n=notaForca(a); if(n==null) return curta?"—":"";
  const [r,c]=n>=50?["63,185,80","#3fb950"]:n>=25?["107,125,146","#c3ccd6"]:["227,179,65","#e3b341"];
  const p=v=>(v>0?"+":"")+String(v).replace(".",",")+"%";
  const t=`Força da tendência longa, de 0 a 100. Alta em 12 meses: ${p(f.alta12)}. Preço contra a média de 9 do mensal: ${p(f.mensal9)}, a de 50 do semanal: ${p(f.sem50)} e a de 200 do diário: ${p(f.dia200)}. Média de 21 contra a de 50 no semanal: ${p(f.abertura)}. Serve para escolher entre sinais do mesmo dia. Acima de 75 não rendeu mais que entre 50 e 75.`;
  return ` <span class="tagforca" style="display:inline-block;font-size:10.5px;font-weight:700;letter-spacing:.03em;padding:2px 7px;border-radius:5px;vertical-align:middle;white-space:nowrap;background:rgba(${r},.14);color:${c};border:1px solid rgba(${r},.45)" title="${t}">${curta?"":"FORÇA "}${n}</span>`;
};
/* CORPO do candle do sinal em ATR (so no 9.1). Informa, nao barra. */
window.tagCorpo=a=>{
  const v=a.corpo_atr; if(v==null) return "";
  const ok=v>=0.4, [r,c]=ok?["63,185,80","#3fb950"]:["227,179,65","#e3b341"];
  return ` <span class="tagcorpo" style="display:inline-block;font-size:10.5px;font-weight:700;letter-spacing:.03em;padding:2px 7px;border-radius:5px;vertical-align:middle;white-space:nowrap;background:rgba(${r},.14);color:${c};border:1px solid rgba(${r},.45)" title="Tamanho do corpo do candle do sinal, medido em ATR (a variação média de um dia). No backtest do 9.1, com 0,4 ATR ou mais: +0,17R por operação; menor que isso: −0,07R. É informação, não filtro.">${ok?"CORPO":"CORPO PEQUENO"} ${v.toFixed(2).replace(".",",").replace("-","−")} ATR</span>`;
};
