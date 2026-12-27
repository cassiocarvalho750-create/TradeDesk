/* GRAFICO DO TRADE: candles + entrada, stop e objetivos 2:1 e 3:1.
   desenhaTrade(elemento, ativo). O ativo traz a.graf {d,o,h,l,c,m9,m20,m50,i} (i = candle do sinal),
   a.ent_graf, a.stop, a.alvo2_graf e a.alvo3_graf. Redesenha quando a largura muda. */
(function(){
  const est=document.createElement("style");
  est.textContent=`.gt{width:100%}.gt svg{display:block;width:100%;height:auto}
  .gt text{font:12px "Segoe UI",system-ui,sans-serif;fill:#9fb0c3}.gt text.nv{fill:#e6edf3;font-weight:600}
  .gt-leg{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12px;color:#9fb0c3;margin-top:6px}
  .gt-leg i{display:inline-block;width:14px;height:2px;margin-right:5px;vertical-align:middle}`;
  document.head.appendChild(est);
  const n2=v=>Number(v).toFixed(2), dm=s=>s.split("-").reverse().slice(0,2).join("/");
  let seq=0;
  function svg(a,W){
    const g=a.graf, n=g.c.length, longo=new Date(g.d[n-1])-new Date(g.d[0])>2e10, MS=["jan","fev","mar","abr","mai","jun","jul","ago","set","out","nov","dez"], dt=x=>g.mes?MS[+x.slice(5,7)-1]+"/"+x.slice(2,4):dm(x)+(longo?"/"+x.slice(2,4):""), estreito=W<460, H=estreito?270:310, T=12, B=24, L=4, R=11+Math.max(...[a.alvo3_graf,a.ent_graf].map(v=>n2(v).length))*7.2+58;
    const niv=[{k:"3:1",v:a.alvo3_graf,c:"#3fb950"},{k:"2:1",v:a.alvo2_graf,c:"#3fb950"},
               {k:"Entrada",v:a.ent_graf,c:"#58a6ff"},{k:"Stop",v:a.stop,c:"#f0603a"}];
    const ys=[...g.h,...g.l,...niv.map(x=>x.v)].filter(v=>v!=null);
    let lo=Math.min(...ys), hi=Math.max(...ys); const pad=(hi-lo)*.04||1; lo-=pad; hi+=pad;
    const folga=6, passo=(W-L-R)/(n+folga), X=i=>L+passo*(i+.5), Y=v=>T+(H-T-B)*(1-(v-lo)/(hi-lo));
    const xs=X(g.i), xf=W-R, f=v=>v.toFixed(1), id="gt"+(++seq);
    let s=`<clipPath id="${id}"><rect x="0" y="${T}" width="${f(xf)}" height="${H-T-B}"/></clipPath>`;
    // zonas de risco e de ganho, a partir do candle do sinal
    const faixa=(p,q,c,op)=>`<rect x="${f(xs)}" y="${f(Math.min(Y(p),Y(q)))}" width="${f(xf-xs)}" height="${f(Math.abs(Y(p)-Y(q)))}" fill="${c}" opacity="${op}"/>`;
    s+=faixa(a.ent_graf,a.stop,"#f0603a",.16)+faixa(a.ent_graf,a.alvo2_graf,"#3fb950",.15)+faixa(a.alvo2_graf,a.alvo3_graf,"#3fb950",.08);
    s+=`<rect x="${f(xs-passo/2)}" y="${T}" width="${f(passo)}" height="${H-T-B}" fill="#b58af4" opacity=".16"/>`;
    const lin=(m,c)=>{let d="";(m||[]).forEach((v,i)=>{if(v!=null)d+=(d?"L":"M")+f(X(i))+" "+f(Y(v));});return `<path d="${d}" fill="none" stroke="${c}" stroke-width="1.3" clip-path="url(#${id})"/>`;};
    s+=lin(g.m50,"#7c8cf0")+lin(g.m20,"#d29922")+lin(g.m9,"#b58af4");
    const cw=Math.max(2,passo*.62);
    for(let i=0;i<n;i++){ if(g.c[i]==null||g.o[i]==null) continue;
      const c=g.c[i]>=g.o[i]?"#3fb950":"#f0603a", x=X(i), yo=Y(g.o[i]), yc=Y(g.c[i]);
      s+=`<path d="M${f(x)} ${f(Y(g.h[i]))}V${f(Y(g.l[i]))}" stroke="${c}"/><rect x="${f(x-cw/2)}" y="${f(Math.min(yo,yc))}" width="${f(cw)}" height="${f(Math.max(1,Math.abs(yo-yc)))}" fill="${c}"/>`;}
    // rotulos sem sobreposicao: afasta de baixo para cima e puxa um traco ate o nivel
    const P=niv.map(x=>({...x,y:Y(x.v),t:Y(x.v)})).sort((p,q)=>p.t-q.t), M=17;
    for(let i=1;i<P.length;i++) if(P[i].t<P[i-1].t+M) P[i].t=P[i-1].t+M;
    const sobra=P[P.length-1].t-(H-B-4); if(sobra>0){P[P.length-1].t-=sobra; for(let i=P.length-2;i>=0;i--) if(P[i].t>P[i+1].t-M) P[i].t=P[i+1].t-M;}
    // suporte que define o stop: pontilhado do fundo ate o candle do sinal
    if(g.s!=null&&g.s<g.i) s+=`<path d="M${f(X(g.s))} ${f(Y(a.stop))}H${f(xs)}" stroke="#f0603a" stroke-width="1.4" stroke-dasharray="2 4"/><circle cx="${f(X(g.s))}" cy="${f(Y(g.l[g.s]))}" r="5" fill="none" stroke="#f0603a" stroke-width="1.6"/>`;
    P.forEach(p=>{ s+=`<path d="M${f(xs)} ${f(p.y)}H${f(xf)}L${f(xf+8)} ${f(p.t)}" fill="none" stroke="${p.c}" stroke-width="1.4" ${p.k==="Entrada"||p.k==="Stop"?"":'stroke-dasharray="5 3"'}/>`
      +`<text class="nv" x="${f(xf+11)}" y="${f(p.t+4)}">${p.k}<tspan dx="6">${n2(p.v)}</tspan></text>`; });
    s+=`<text x="${L}" y="${H-6}">${dt(g.d[0])}</text><text x="${f(xs)}" y="${H-6}" text-anchor="middle">${dt(g.d[g.i])}</text>`;
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Candles de ${a.ticker}: entrada ${n2(a.ent_graf)}, stop ${n2(a.stop)}, objetivo 2:1 em ${n2(a.alvo2_graf)} e 3:1 em ${n2(a.alvo3_graf)}">${s}</svg>`;
  }
  const obs=new ResizeObserver(es=>es.forEach(e=>{const el=e.target,w=Math.round(e.contentRect.width); if(w>0&&w!==el._w){el._w=w; el.innerHTML=svg(el._a,w);}}));
  window.desenhaTrade=(el,a)=>{ if(!a.graf||!a.graf.c||!a.graf.c.length) return; el.classList.add("gt"); el._a=a; obs.observe(el); };
  // nomes das medias mudam por setup: legendaMedias("MME9","MME21","MME50",true)
  window.legendaMedias=(a,b,c,sup)=>`<div class="gt-leg"><span><i style="background:#b58af4"></i>${a}</span><span><i style="background:#d29922"></i>${b}</span><span><i style="background:#7c8cf0"></i>${c}</span><span><i style="background:#b58af4;opacity:.4;height:10px"></i>candle do sinal</span>${sup?'<span><i style="width:9px;height:9px;border:1.6px solid #f0603a;border-radius:50%;background:none"></i>suporte do stop</span>':""}</div>`;
  window.legendaTrade=legendaMedias("MME9","EMA20","EMA50");
})();
