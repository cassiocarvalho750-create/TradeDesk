/* GRAFICOS DO DIARIO na aba semanal.
   desenhaDidi(el, a):    candles + MM3, MM8, MM20 e Bollinger 8,2; embaixo o Didi Index e o ADX, no mesmo eixo de datas.
   desenhaFiguras(el, a): candles + MME9, MME21, MME50 e as figuras (a.figuras) desenhadas pelos pivos.
   a.graf = {d,o,h,l,c,e9,e21,e50,m3,m8,m20,bs,bi,dc,dl,adx,dip,dim}. Redesenham quando a largura muda. */
(function(){
  const est=document.createElement("style");
  est.textContent=`.gd{width:100%;min-width:0}.gd svg{display:block;width:100%;height:auto}
  .gd text{font:12px "Segoe UI",system-ui,sans-serif;fill:#9fb0c3}.gd text.nv{fill:#e6edf3;font-weight:600}
  .dsds{display:flex;flex-wrap:wrap;gap:5px;margin-top:7px}.dsd{font-size:11.5px;font-weight:600;line-height:1.3;padding:2px 8px;border-radius:5px;border:1px solid}
  .dsd.v{color:#56d364;border-color:rgba(63,185,80,.5);background:rgba(63,185,80,.12)}.dsd.m{color:#e3b341;border-color:rgba(227,179,65,.45);background:rgba(227,179,65,.1)}.dsd.c{color:#9fb0c3;border-color:#2b3a4b}
  .gd text.fg{font-weight:700;paint-order:stroke;stroke:#111823;stroke-width:4px;stroke-linejoin:round}`;
  document.head.appendChild(est);
  const UP="#3fb950", DN="#f0603a", f=v=>v.toFixed(1), n2=v=>Number(v).toFixed(2);
  const dt=s=>{const [d,h]=s.split(" "), p=d.split("-"); return p[2]+"/"+p[1]+(h?" "+h:"");};
  const corta=(g,k)=>{const o={}; for(const x in g) o[x]=g[x].slice(-k); return o;};
  function linha(m,X,Y,c,w,extra){ let d="",on=false; (m||[]).forEach((v,i)=>{ if(v==null){on=false;return;} d+=(on?"L":"M")+f(X(i))+" "+f(Y(v)); on=true; }); return `<path d="${d}" fill="none" stroke="${c}" stroke-width="${w||1.3}" ${extra||""}/>`; }
  function velas(g,X,Y,passo){ let s=""; const cw=Math.max(1.6,passo*.62);
    for(let i=0;i<g.c.length;i++){ if(g.c[i]==null||g.o[i]==null) continue; const c=g.c[i]>=g.o[i]?UP:DN,x=X(i),a=Y(g.o[i]),b=Y(g.c[i]);
      s+=`<path d="M${f(x)} ${f(Y(g.h[i]))}V${f(Y(g.l[i]))}" stroke="${c}"/><rect x="${f(x-cw/2)}" y="${f(Math.min(a,b))}" width="${f(cw)}" height="${f(Math.max(1,Math.abs(a-b)))}" fill="${c}"/>`; } return s; }
  const faixaY=(ar,p)=>{const v=ar.flat().filter(x=>x!=null); let a=Math.min(...v),b=Math.max(...v); const q=(b-a)*p||1; return [a-q,b+q];};
  // rotulos a direita sem sobreposicao
  function afasta(P,M,lim){ P.sort((a,b)=>a.t-b.t); for(let i=1;i<P.length;i++) if(P[i].t<P[i-1].t+M) P[i].t=P[i-1].t+M;
    const s=P.length?P[P.length-1].t-lim:0; if(s>0){P[P.length-1].t-=s; for(let i=P.length-2;i>=0;i--) if(P[i].t>P[i+1].t-M) P[i].t=P[i+1].t-M;} return P; }

  // numeros de cada painel, escritos como na aba do DIDI: "BB 8,2 · abriu +33%", "DIDI há 3d", "23,2 · +1,6 pts · virou há 0d"
  const br=(v,k)=>(v>0?"+":v<0?"−":"")+Math.abs(v).toFixed(k).replace(".",","), pc=v=>br(Math.round(v)||0,0)+"%", pt=v=>br(v,1)+" pts";
  function numeros(a){ const F=a.forca||{}, d=a.desde, ha=n=>a.tempo?`há ${n} ${n===1?"candle":"candles"}`:`há ${n}d`;
    return {bb:F.bb==null?"BB 8,2":`BB 8,2 · ${F.bb<0?"fechou":"abriu"} ${pc(F.bb)}`,
      didi:d?`DIDI ${d.didi.lado==="cima"?"":"para baixo "}${ha(d.didi.ha)}`:"",
      adx:(F.adx==null?"":F.adx.toFixed(1).replace(".",",")+(F.pts==null?"":` · ${pt(F.pts)}`))+(d?`${F.adx==null?"":" · "}${d.adx.lado==="subindo"?"virou":"caindo"} ${ha(d.adx.ha)}`:"")}; }

  function svgDidi(a,W){
    const g=corta(a.graf,W<460?42:60), n=g.c.length, nv=a.niveis, L=4, T=30, HP=230, HI=74, GAP=36, num=numeros(a), H=T+HP+2*(HI+GAP)+22;
    // so entrada e stop: com os alvos na escala, as medias e as bandas ficavam espremidas (os alvos vao no texto)
    const niv=nv?[{k:"Entrada",v:nv.entrada,c:"#58a6ff"},{k:"Stop",v:nv.stop,c:DN}]:[];
    const R=nv?11+Math.max(...niv.map(x=>n2(x.v).length))*7.2+58:88;
    const passo=(W-L-R)/(n+(nv?4:1)), X=i=>L+passo*(i+.5), xf=W-R;
    const eixo=(y0,h,lo,hi)=>v=>y0+h*(1-(v-lo)/(hi-lo)), titulo=(y,n,v)=>`<text x="${L}" y="${y}">${n}</text><text class="nv" x="${W-2}" y="${y}" text-anchor="end">${v}</text>`;
    let [lo,hi]=faixaY([g.h,g.l,g.bs,g.bi,niv.map(x=>x.v)],.03), Y=eixo(T,HP,lo,hi), s="";
    const is=nv?g.d.indexOf(nv.data):-1;
    if(is>=0){ const x=X(is); s+=`<rect x="${f(x-passo/2)}" y="${T}" width="${f(passo)}" height="${H-T-22}" fill="#58a6ff" opacity=".14"/>`;
      const z=(p,q,c,o)=>`<rect x="${f(x)}" y="${f(Math.min(Y(p),Y(q)))}" width="${f(xf-x)}" height="${f(Math.abs(Y(p)-Y(q)))}" fill="${c}" opacity="${o}"/>`;
      s+=z(nv.entrada,nv.stop,DN,.18); }
    let ar=""; g.bs.forEach((v,i)=>{if(v!=null)ar+=(ar?"L":"M")+f(X(i))+" "+f(Y(v));}); for(let i=n-1;i>=0;i--) if(g.bi[i]!=null) ar+="L"+f(X(i))+" "+f(Y(g.bi[i]));
    s+=`<path d="${ar}Z" fill="#8aa0b8" opacity=".09"/>`+linha(g.bs,X,Y,"#8aa0b8",1,'opacity=".75"')+linha(g.bi,X,Y,"#8aa0b8",1,'opacity=".75"');
    s+=velas(g,X,Y,passo)+linha(g.m20,X,Y,"#f778ba",1.5)+linha(g.m8,X,Y,"#e3b341",1.5)+linha(g.m3,X,Y,"#e6edf3",1.5);
    if(is>=0) afasta(niv.map(x=>({...x,y:Y(x.v),t:Y(x.v)})),17,T+HP-4).forEach(p=>{ s+=`<path d="M${f(X(is))} ${f(p.y)}H${f(xf)}L${f(xf+8)} ${f(p.t)}" fill="none" stroke="${p.c}" stroke-width="1.4"/><text class="nv" x="${f(xf+11)}" y="${f(p.t+4)}">${p.k}<tspan dx="6">${n2(p.v)}</tspan></text>`; });
    s+=titulo(14,"Candles + médias + BB",num.bb);
    // paineis dos indicadores
    const painel=(k,nome,val,ser,extra)=>{ const y0=T+HP+GAP+k*(HI+GAP); let [p,q]=faixaY(ser.map(x=>x[0]).concat(k===0?[[0]]:[]),.06); const Z=eixo(y0,HI,p,q);
      s+=`<path d="M${L} ${y0-GAP+9}H${W-2}" stroke="#1e2a38"/>`+titulo(y0-10,nome,val)+(extra?extra(Z):"")+ser.map(x=>linha(x[0],X,Z,x[1],x[2])).join("");
      afasta(ser.map(x=>({v:x[0][n-1],c:x[1],r:x[3],y:0})).filter(x=>x.v!=null).map(x=>({...x,t:Z(x.v)})),14,y0+HI).forEach(x=>{ s+=`<circle cx="${f(xf+4)}" cy="${f(x.t)}" r="3" fill="${x.c}"/><text x="${f(xf+11)}" y="${f(x.t+4)}">${x.r} ${k===0?n2(x.v):Number(x.v).toFixed(0)}</text>`; }); };
    painel(0,"Didi Index",num.didi,[[g.dl,DN,1.6,"MM20"],[g.dc,UP,1.6,"MM3"]],Z=>`<path d="M${L} ${f(Z(0))}H${f(xf)}" stroke="#e3b341" stroke-dasharray="3 3"/>`);
    painel(1,"ADX / DI",num.adx,[[g.dim,DN,1.2,"DI−"],[g.dip,UP,1.2,"DI+"],[g.adx,"#e6edf3",1.9,"ADX"]]);
    s+=`<text x="${L}" y="${H-5}">${dt(g.d[0])}</text><text x="${f(X(n-1))}" y="${H-5}" text-anchor="middle">${dt(g.d[n-1])}</text>`;
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${a.tempo||"Diário"} de ${a.ticker} com as médias de 3, 8 e 20, Bollinger, Didi Index e ADX">${s}</svg>`;
  }

  const CF={compra:"#39c5cf",venda:"#ff7b9c",cons:"#e6edf3"};
  window.corFigura=x=>x.tipo==="consolidacao"?CF.cons:CF[x.lado];
  function svgFig(a,W,alto){
    const F=a.figuras||[], N=a.graf.c.length, prim=Math.min(N-(W<460?70:110),...F.flatMap(x=>(x.pts||x.sup).map(p=>p[0]-4))), z=Math.max(0,prim), g=corta(a.graf,N-z), n=g.c.length;
    const L=4,T=14,B=22,R=62,H=alto||(W<460?290:360), folga=2, passo=(W-L-R)/(n+folga), X=i=>L+passo*(i+.5), xf=W-R;
    const niveis=F.map(x=>x.nivel), [lo,hi]=faixaY([g.h,g.l,g.e50,niveis],.05), Y=v=>T+(H-T-B)*(1-(v-lo)/(hi-lo));
    let s=velas(g,X,Y,passo)+linha(g.e50,X,Y,"#7c8cf0",1.5)+linha(g.e21,X,Y,"#d29922",1.5)+linha(g.e9,X,Y,"#b58af4",1.5), rot=[];
    // duas figuras nos mesmos pivos: a primeira vai larga por baixo e a outra fina por cima
    const lg=F.filter(x=>x.pts).length>1;
    F.forEach((x,k)=>{ const c=corFigura(x), px=p=>f(X(p[0]-z))+" "+f(Y(p[1]));
      if(x.pts){ s+=`<path d="M${x.pts.map(px).join("L")}" fill="none" stroke="${c}" stroke-width="${lg?(k?1.6:5):2.2}" stroke-linejoin="round" opacity="${lg&&!k?.6:.95}"/>`+x.pts.map(p=>`<circle cx="${f(X(p[0]-z))}" cy="${f(Y(p[1]))}" r="${lg?(k?2.6:5):3.4}" fill="${c}"/>`).join("")
          +`<path d="M${f(X(x.pts[0][0]-z))} ${f(Y(x.nivel))}H${f(xf)}" stroke="${c}" stroke-width="1.4" stroke-dasharray="6 4"/>`; }
      else [x.sup,x.inf].forEach(r=>{ s+=`<path d="M${r.map(px).join("L")}" stroke="${c}" stroke-width="2.2"/>`; });
      const p0=(x.pts||x.sup)[0], cima=x.lado==="compra"; rot.push({c,n:x.nome,v:x.nivel,x:X(p0[0]-z),t:Y(x.pts?x.nivel:p0[1])+(cima?-8:16)}); });
    afasta(rot,16,H-B-2).forEach(r=>{ const w=r.n.length*7; s+=`<text class="fg" x="${f(Math.max(L,Math.min(r.x,xf-w)))}" y="${f(Math.max(T,r.t))}" style="fill:${r.c}">${r.n}</text>`; });
    afasta(F.map(x=>({v:x.nivel,c:corFigura(x),t:Y(x.nivel)})).concat([{v:g.c[n-1],c:"#e6edf3",t:Y(g.c[n-1]),p:1}]),15,H-B).forEach(r=>{ s+=`<text class="${r.p?"nv":""}" x="${f(xf+6)}" y="${f(r.t+4)}" ${r.p?"":`style="fill:${r.c}"`}>${n2(r.v)}</text>`; });
    s+=`<text x="${L}" y="${H-5}">${dt(g.d[0])}</text><text x="${f(X(n-1))}" y="${H-5}" text-anchor="middle">${dt(g.d[n-1])}</text>`;
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${a.tempo||"Diário"} de ${a.ticker} com as médias de 9, 21 e 50${F.length?" e as figuras: "+F.map(x=>x.nome).join(", "):""}">${s}</svg>`;
  }
  const obs=new ResizeObserver(es=>es.forEach(e=>{const el=e.target,w=Math.round(e.contentRect.width); if(w>0&&w!==el._w){el._w=w; el.innerHTML=el._f(el._a,w);}}));
  const liga=fn=>(el,a)=>{ if(!a.graf||!a.graf.c||!a.graf.c.length) return; el.classList.add("gd"); el._a=a; el._f=fn; obs.observe(el); };
  window.desenhaDidi=liga(svgDidi); window.desenhaFiguras=liga((a,w)=>svgFig(a,w,w<460?290:444));
  // o que falta no DIDI para a entrada: cruzar, cruzar de novo (o cruzamento passou de 10 candles) ou voltar a subir
  window.faltaDidi=(a,un)=>{ const D=(a.desde||{}).didi; return !D||D.lado!=="cima"?"MM3 acima da MM8 e subindo":D.ha>10?`um cruzamento novo da MM3 com a MM8 (o atual já tem ${D.ha} ${un})`:"MM3 voltar a subir"; };
  // DIDI, Bollinger e ADX: ha quantos candles cada um esta como esta. Verde = cumpre a condicao da entrada agora.
  // diario: "hoje" / "ha 3 pregoes"; 1 hora: "no ultimo candle" / "ha 3 candles"
  window.tagsDesde=(a,hora)=>{ const d=a.desde, ok=a.ok||{}; if(!d) return "";
    const sm=hora==="semana", q=n=>sm?(n===0?"na última semana":`há ${n} ${n===1?"semana":"semanas"}`):n===0?(hora?"no último candle":"hoje"):`há ${n} ${hora?(n===1?"candle":"candles"):(n===1?"pregão":"pregões")}`;
    const t=(c,x,dica)=>`<span class="dsd ${c}" title="${dica}">${x}</span>`, D=d.didi, B=d.bb, X=d.adx;
    const F=a.forca||{}, E=a.forca_ent, un=hora?"no último candle, contra o anterior":"no último pregão, contra o anterior";
    const db=F.bb==null?"":` A distância entre as bandas variou ${pc(F.bb)} ${un}.${E&&E.bb!=null?` No candle da entrada: ${pc(E.bb)}.`:""}`;
    const da=F.pts==null?"":` O ADX andou ${pt(F.pts)} ${un}.${E&&E.pts!=null?` No candle da entrada: ${pt(E.pts)}.`:""}`;
    return `<span class="dsds">`
      +(D.lado==="cima"?t(ok.didi?"v":"m",`DIDI ${q(D.ha)}`,`A média de 3 cruzou a de 8 para cima ${q(D.ha)}. ${ok.didi?"Vale para a entrada.":D.ha>10?"Cruzamento velho: passou de 10 candles.":"Mas a média de 3 está perdendo força."}`)
        :t("c",`DIDI para baixo ${q(D.ha)}`,`A média de 3 cruzou a de 8 para baixo ${q(D.ha)}.`))
      +(B.lado==="abrindo"?t("v",`BB abriu ${q(B.ha)}`,`As bandas de Bollinger começaram a abrir ${q(B.ha)} e seguem abrindo.${db}`):t("c",`BB fechando ${q(B.ha)}`,`As bandas de Bollinger começaram a fechar ${q(B.ha)}.${db}`))
      +(X.lado==="subindo"?t(ok.adx?"v":"m",`ADX subiu ${q(X.ha)}`,`O ADX virou para cima ${q(X.ha)} e segue subindo. ${ok.adx?"Comprado: vale para a entrada.":X.di?"Mas ainda está abaixo da força vendedora.":"Mas quem manda é a força vendedora (DI− acima do DI+)."}${da}`):t("c",`ADX caindo ${q(X.ha)}`,`O ADX virou para baixo ${q(X.ha)}.${da}`))
      +`</span>`; };
  // situacao da ordem do DIDI: compra stop 1 centavo acima da maxima do candle do sinal, valida so no candle seguinte (diario_semanal.executa)
  window.ordemDidi=(n,hora)=>{ if(!n||!n.ordem) return ""; const q=n.exec_data?dt(n.exec_data):"";
    return n.ordem==="ativada"?`A ordem ${n.gap?"abriu já acima e comprou":"disparou"} ${hora==="semana"?"na semana de ":hora?"no candle de ":"em "}${q}, a ${n2(n.entrada)}${n.stop_tocado?", e o stop já foi tocado":""}.`
      :n.ordem==="venceu"?"A ordem venceu sem disparar: espere um novo DIDI dentro do prazo.":n.ordem==="cancelada"?"O preço abriu abaixo do stop: ordem cancelada.":`A ordem vale só ${hora==="semana"?"na semana seguinte ao candle do DIDI":hora?"no próximo candle de "+(hora===true?"1 hora":hora):"no próximo pregão"}.`; };
  window.legendaCores=l=>`<div class="gt-leg">${l.map(([c,t])=>`<span><i style="background:${c}"></i>${t}</span>`).join("")}</div>`;
})();
