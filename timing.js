// The member's existing authorized catalog is the only input. Nothing leaves the iframe.
const timingHub = (() => {
  const NA='미표시', fmt=n=>n==null?NA:Number(n).toLocaleString('ko-KR',{maximumFractionDigits:1})
  const pct=x=>x==null?NA:x.toFixed(2)+'%', mult=x=>x==null?NA:(x>0&&x<.01?'<0.01':+x.toFixed(2))+'배'
  const shortTime=t=>t?String(t).slice(5,16):NA
  // Cumulative views. Use only the current dialog's observations, never a synthetic
  // zero at publication or an estimate at the end of a selected interval.
  globalThis.SPViewCurve = (() => {
    const HOUR=3600000
    const periods=[['첫 24시간',24],['첫 7일',168],['첫 28일',672],['전체',null]]
    const exact=n=>Math.round(n).toLocaleString('ko-KR')+'회'
    const date=t=>new Date(t+9*HOUR).toISOString().slice(0,19).replace('T',' ')
    const label=t=>date(t).slice(5,16).replace('-','.')
    function selected({points,published},i){
      const hours=periods[i][1]
      if(hours===null)return points
      if(!Number.isFinite(published))return []
      return points.filter(p=>p.time>=published&&p.time<=published+hours*HOUR)
    }
    function ratio(p){
      if(p.average==null)return '비교 영상 부족'
      if(p.average===0)return '채널 평균 0회'
      const n=p.views/p.average
      return '평균 대비 '+(n>0&&n<.1?'0.1배 미만':n.toLocaleString('ko-KR',{minimumFractionDigits:1,maximumFractionDigits:1})+'배')
    }
    function legend(p){
      return '<span>이 영상 <b>'+exact(p.views)+'</b></span><span>채널 평균 <b>'+
        (p.average==null?'—':exact(p.average))+'</b></span>'
    }
    function reading(p){
      return label(p.time)+' 기준, 조회수 '+exact(p.views)+(p.average==null?'':', 다른 쇼츠 '+p.samples+'편 평균 '+exact(p.average))
    }
    function plot(points){
      const start=points[0].time,end=points.at(-1).time
      const values=points.map(p=>Math.max(p.views,p.average??0))
      const max=Math.max(4,...values)
      const base=10**Math.floor(Math.log10(max/4))
      const top=4*base*Math.ceil(max/(4*base))
      const xy=points.map(p=>({
        x:end===start?50:100*(p.time-start)/(end-start),
        y:100-100*p.views/top,avg:p.average==null?null:100-100*p.average/top
      }))
      const line=xy.map(({x,y})=>x+','+y).join(' ')
      // A missing average splits the dashed series. Isolated comparisons stay visible.
      const mean=xy.map(({x,avg},i)=>avg==null?'':(xy[i-1]?.avg==null?'M':'L')+x+' '+avg).join(' ')
      const ticks=[0,1,2,3,4].map(i=>`<span style="top:${i*25}%">${num(top*(4-i)/4)}</span>`).join('')
      const span=end-start
      const tick=t=>span>=48*HOUR?label(t).slice(0,5):span>=24*HOUR?label(t).slice(3,5)+'일 '+label(t).slice(6,11):span<120000?date(t).slice(11,19):date(t).slice(11,16)
      const dates=span?[start,(start+end)/2,end].map(t=>`<span>${tick(t)}</span>`).join(''):''
      const marks=xy.map(({x,y,avg},i)=>{
        const isolated=avg!=null&&xy[i-1]?.avg==null&&xy[i+1]?.avg==null
        return (isolated?`<i class="vc-peer" style="left:${x}%;top:${avg}%"></i>`:'')+
          (points.length<=8||i===0||i===points.length-1?`<i class="vc-dot" style="left:${x}%;top:${y}%"></i>`:'')
      }).join('')
      const last=xy.at(-1),p=points.at(-1)
      return `<div class="vc-scale">${ticks}
        <div class="vc-plane" data-top="${top}" role="slider" aria-label="관측 시점, 좌우 방향키로 이동" tabindex="0"
          aria-valuemin="1" aria-valuemax="${points.length}" aria-valuenow="${points.length}" aria-valuetext="${reading(p)}"
          onpointermove="SPViewCurve.pointer(this,event)" onpointerdown="SPViewCurve.pointer(this,event)"
          onkeydown="SPViewCurve.key(this,event)">
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            <defs><linearGradient id="vc-wash" x1="0" y1="0" x2="0" y2="1">
              <stop stop-color="#704df6" stop-opacity=".21"/><stop offset="1" stop-color="#704df6" stop-opacity=".015"/>
            </linearGradient></defs>
            <path class="vc-rule" d="M0 0H100M0 25H100M0 50H100M0 75H100M0 100H100"/>
            ${span?`<polygon points="0,100 ${line} 100,100" fill="url(#vc-wash)" stroke="none"/>`:''}
            ${mean.trim()?`<path class="vc-avg" d="${mean}"/>`:''}
            ${span?`<polyline points="${line}"/>`:''}
          </svg>
          ${marks}<i class="vc-guide" style="left:${last.x}%"></i>
          <i class="vc-now" style="left:${last.x}%;top:${last.y}%"></i>
        </div>
      </div>
      <div class="vc-axis">${dates}</div>`
    }
    function content(series,i){
      const pts=selected(series,i), p=pts.at(-1)
      if(!p){
        const first=series.points[0]
        const reason=!first?'조회수 기록을 기다리고 있어요.':
          !Number.isFinite(series.published)?'게시 시각이 없어 기간별로 비교할 수 없어요.':
          '게시 후 '+periods[i][0]+'에 수집한 조회수가 없어요.'
        return `<div class="vc-empty"><b>${reason}</b>${first?`<span>첫 기록 ${label(first.time)} KST</span><button type="button" onclick="SPViewCurve.period(this,3)">전체 기록 보기</button>`:''}</div>`
      }
      const hasPeer=pts.some(s=>s.average!=null)
      const note=pts.length===1?'기록이 1개라 점으로 표시했어요. ':
        '숏파가 확인한 값만 연결했어요. '
      return `<div class="vc-total">
          <div><span>누적 조회수</span><strong title="${exact(p.views)}">${num(p.views)}<small>회</small></strong></div>
          <div class="vc-score"><b class="${p.average>0?'':'vc-missing'}">${ratio(p)}</b>
            <small>${p.average==null?'비교 가능한 영상 '+p.samples+'편':'같은 채널 '+p.samples+'편 기준'}</small></div>
        </div>
        <div class="vc-legend">${legend(p)}</div>
        ${plot(pts)}
        <div class="vc-status"><time>${label(p.time)} KST</time><span>기록 ${pts.length}개</span></div>
        <div class="vc-tip">${note}${hasPeer?'평균은 비슷한 시점의 다른 쇼츠 기준입니다.':'평균은 비교할 쇼츠가 3편 이상일 때 표시해요.'}</div>`
    }
    function card(series){
      // Keep only numeric, visible series data on the dialog; it leaves with its DOM.
      const compact=series.points.map(p=>[p.time,p.views,p.average,p.samples])
      return `<section class="vc" aria-label="누적 조회수 비교" data-curve="${esc(JSON.stringify([series.published,compact]))}">
        <div class="vc-tabs" role="group" aria-label="게시 후 기간">
          ${periods.map(([name],i)=>`<button type="button" aria-pressed="${i===3}" onclick="SPViewCurve.period(this,${i})">${name}</button>`).join('')}
        </div>
        <div class="vc-body">${content(series,3)}</div>
      </section>`
    }
    const attached=new WeakMap()
    function dataFor(root){
      if(!attached.has(root)){
        const [published,rows]=JSON.parse(root.dataset.curve)
        attached.set(root,{published,points:rows.map(([time,views,average,samples])=>({time,views,average,samples})),index:3})
      }
      return attached.get(root)
    }
    function period(button,i){
      const root=button.closest('.vc'), data=dataFor(root)
      if(i===data.index)return
      data.index=i
      const tabs=root.querySelectorAll('.vc-tabs button')
      tabs.forEach((b,j)=>b.setAttribute('aria-pressed',String(i===j)))
      if(!button.closest('.vc-tabs'))tabs[i].focus({preventScroll:true})
      root.querySelector('.vc-body').innerHTML=content(data,i)
    }
    function move(el,pts,j){
      const p=pts[j],root=el.closest('.vc')
      if(!p||+el.getAttribute('aria-valuenow')===j+1)return
      const x=100*(p.time-pts[0].time)/(pts.at(-1).time-pts[0].time)+'%'
      const marker=el.querySelector('.vc-now')
      marker.style.left=el.querySelector('.vc-guide').style.left=x
      marker.style.top=(100-100*p.views/Number(el.dataset.top))+'%'
      el.setAttribute('aria-valuenow',String(j+1))
      el.setAttribute('aria-valuetext',reading(p))
      root.querySelector('.vc-legend').innerHTML=legend(p)
      const total=root.querySelector('.vc-total strong'), score=root.querySelector('.vc-score b')
      total.innerHTML=num(p.views)+'<small>회</small>'
      total.title=exact(p.views)
      score.textContent=ratio(p)
      score.classList.toggle('vc-missing',!(p.average>0))
      root.querySelector('.vc-score small').textContent=p.average==null?'비교 가능한 영상 '+p.samples+'편':'같은 채널 '+p.samples+'편 기준'
      root.querySelector('.vc-status time').textContent=label(p.time)+' KST'
    }
    function pointer(el,e){
      const data=dataFor(el.closest('.vc')),pts=selected(data,data.index)
      if(pts.length<2)return
      const rect=el.getBoundingClientRect()
      const t=pts[0].time+(e.clientX-rect.left)/rect.width*(pts.at(-1).time-pts[0].time)
      const j=pts.reduce((best,p,i)=>Math.abs(t-p.time)<Math.abs(t-pts[best].time)?i:best,0)
      move(el,pts,j)
    }
    function key(el,e){
      const data=dataFor(el.closest('.vc')),pts=selected(data,data.index)
      const j=+el.getAttribute('aria-valuenow')-1
      const next={ArrowLeft:j-1,ArrowDown:j-1,ArrowRight:j+1,ArrowUp:j+1,Home:0,End:pts.length-1}
      if(!Object.hasOwn(next,e.key))return
      e.preventDefault()
      move(el,pts,next[e.key])
    }
    return {card,period,pointer,key}
  })();
  function decision(v){
    return v.flag==='투입적기'?'추천':v.flag==='저성과-후순위'?'비추천':'보류'
  }
  // A single valid VPH is useful even before a second interval is available.
  // The trend and the separate follow-up recommendation can overlap.
  const comparable=v=>v.vph!=null&&v.recentCount>=2
  const trendLabel=v=>!comparable(v)?'비교 제외':v.trend===NA?'신호 없음':v.trend
  const trendBasis=v=>!comparable(v)?'비교 제외':v.provisional?'잠정 판정 · 2구간':v.recentCount+'구간 비교'
  let calc, pool=[], ready=null, explorer=null, hits=0, alerts=0, pending=0, pendingAlerts=0
  const init=()=>({tab:0,query:'',scope:'all',sort:'vph',take:15})
  let state=init()
  function clear(){state=init()}
  function ingest(){
    ready=explorer=calc=null; pool=[]; hits=alerts=pending=pendingAlerts=0
    if(!auth)return
    const map=new Map(), rows=data.concat(liveRows)
    calc=SPVelocity.create(model,rows)
    for(const a of rows){
      if(!isShort(a)||!/^[\w-]{11}$/.test(a.id)||!Number.isSafeInteger(a.v))continue
      const old=map.get(a.id)
      if(!old||a.last>old.last)map.set(a.id,a)
    }
    pool=[...map.values()]
    for(const a of pool){
      if(!model.timeline?.[a.id]&&a.first===a.last&&!liveRows.length)continue
      const v=calc(a)
      if(v.flag==='투입적기'){
        hits++
        if(v.provisional)pending++
        if(followed(a)){alerts++;if(v.provisional)pendingAlerts++}
      }
    }
  }
  function followed(a){
    const cid=observedChannel(a)
    return mem.v.includes(a.id)||!!(cid&&(Object.hasOwn(model.watched||{},cid)||model.creator_channel?.cid===cid||model.watch_ids?.[a.c]===cid))
  }
  function tools(){return explorer??=SPRelated.create(pool,model.channel_map||{})}
  function entries(){
    return ready??=pool.map(a=>({a,v:calc(a),growth:SPVelocity.measured(model,a),shop:SPRelated.shopping(a),saved:followed(a)}))
  }
  const rateIcon='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 13h4l4-9 4 16 4-11 2 4h2"/></svg>'
  function nav(){
    return `<button class="${page===11?'on':''}" ${page===11?'aria-current="page"':''} onclick="go(11)">${rateIcon}쇼츠 타이밍${alerts?`<span class="dot" title="관심 영상 투입적기">${alerts}</span>`:''}</button>`
  }
  function headline(){
    if(!hits)return ''
    const tentative=alerts?pendingAlerts:pending
    return `<button class="tm-strip" onclick="timingHub.open(${alerts?4:1})">${rateIcon}<b>${alerts?'관심 채널·영상 '+alerts+'편':'쇼츠 '+hits+'편'}이 투입적기 조건에 들어왔어요${tentative?' · 잠정 '+tentative+'편 포함':''}</b><span>시간당 조회수 보기 ${icon(12)}</span></button>`
  }
  function badge(v){
    const state=decision(v)
    const label=v.flag==='초기신작-관찰'?'신작 관찰':v.flag==='폭주정점-보류'?'정점 보류':
      v.flag===NA&&!comparable(v)?'판정 대기':state
    return `<span class="tm-label ${state==='추천'?'good':state==='비추천'?'hot':''}" title="${esc(v.reason)}">${label}</span>`
  }
  function local(s,key){
    return !s||s.toLowerCase().split(/\s+/).every(w=>key.includes(w))
  }
  function compareRows(x,y){
    const by=a=>['day','week','month'].includes(state.sort)?a.growth[state.sort]?.delta:
      state.sort==='views'?a.a.v:state.sort==='multiple'?a.v.ageMultiple:state.sort==='new'?Date.parse(a.a.pub):a.v.vph
    const value=a=>Number.isFinite(by(a))?by(a):-Infinity
    return value(y)-value(x)||y.a.last.localeCompare(x.a.last)||y.a.v-x.a.v
  }
  function chosen(){
    const scope=state.scope
    const basis=entries().filter(({a,shop,saved})=>
      (scope==='all'||(scope==='shop'&&shop)||(scope==='saved'&&saved))&&local(state.query,a.text+' '+a.id.toLowerCase()+' '+(shop?.category||'')))
    const filters=[()=>true,x=>x.v.flag==='투입적기',x=>x.v.flag==='폭주정점-보류',x=>x.v.trend==='급상승',
      x=>x.saved&&x.v.flag==='투입적기',x=>x.v.flag==='초기신작-관찰',x=>x.v.ageMultiple>=3,
      x=>!comparable(x.v),()=>true,x=>x.v.trend!==NA,
      x=>x.v.trend==='둔화'||x.v.trend==='하락',x=>comparable(x.v)&&x.v.trend===NA]
    const counts=filters.map(f=>basis.filter(f).length)
    const measured=basis.filter(x=>x.v.vph!=null).length
    const tentative=basis.filter(x=>x.v.provisional).length
    return {basis,counts,measured,tentative,rows:basis.filter(filters[state.tab]||filters[0]).sort(compareRows)}
  }
  function chart(v,big){
    const points=v.intervals.slice(-24)
    if(!points.some(p=>p.vph!=null))return `<span class="tm-wait">${big?esc(v.status):'관측 대기'}</span>`
    const w=big?500:112,h=big?114:36,pad=big?9:3
    const max=Math.max(1,...points.map(p=>p.vph||0))
    const width=(w-2*pad)/points.length
    const lines=big?[.5,1].map(f=>`<path d="M${pad} ${h-pad-(h-2*pad)*f}h${w-2*pad}" stroke="#e4e7ef" stroke-dasharray="3 4" stroke-width="1"/>`).join(''):''
    const bars=points.map((p,i)=>{
      const x=pad+i*width,b=Math.max(1,(h-pad*2)*(p.vph||0)/max)
      const tip=shortTime(p.start)+' → '+shortTime(p.end)+' · '+(p.vph==null?'비교 제외':fmt(p.vph)+'회/시간')
      const color=p.vph==null?'#dadee8':i===points.length-1?'#5836df':p.end===v.peakAt?'#0c9d83':'#b6a8fa'
      return `<rect x="${x+width*.12}" y="${h-pad-b}" rx="1.5" width="${width*.76}" height="${b}" fill="${color}"><title>${esc(tip)}</title></rect>`
    }).join('')
    return `<svg class="tm-graph" role="img" aria-label="관측 구간별 시간당 조회수, 최고 ${fmt(Math.max(...points.map(p=>p.vph||0)))}회" viewBox="0 0 ${w} ${h}">${lines}${bars}</svg>${big?`<div class="tm-axis"><span>${esc(shortTime(points[0].start))}</span><span>관측 구간순 · KST</span><span>${esc(shortTime(points.at(-1).end))}</span></div>`:''}`
  }
  const metric=(k,v,note='')=>`<div><small>${k}</small><b>${esc(v)}</b>${note?`<small>${esc(note)}</small>`:''}</div>`
  const delta=point=>point?(point.delta>0?'+':'')+fmt(point.delta)+'회':'관측 대기'
  function liveStatus(){
    const health=model.pulse_status
    if(!model.api||!health)return '<p><small>정기 수집 기록 기준 · 영상별 관측 시각을 확인하세요.</small></p>'
    const label={running:'조회수 확인 중',waiting:'관측 대기',ready:'최근 확인 '+fmt(health.size)+'편',
      limited:'오늘의 추적 한도 도달',partial:'일부 지연 · '+fmt(health.size)+'편 확인',delayed:'조회 지연 · 이전 기록 표시',cached:'저장된 기록',offline:'정기 수집 기준'}[health.state]
    const stamp=health.last?' · '+new Date(health.last*1000+32400000).toISOString().slice(5,16).replace('T',' ')+' KST':''
    return `<p class="tm-split"><small class="tm-label ${health.state==='ready'?'good':''}">${label||'관측 대기'}${stamp}</small>
      <small>이용 중 주요 영상 최대 100편을 약 5~10분마다 확인해요. 영상별 확인 시각은 다릅니다.</small></p>`
  }
  function changes(a,v){
    const g=SPVelocity.measured(model,a)
    if(!g.tick&&v.fresh&&v.lastChange?.hours<=1)g.tick=v.lastChange
    const age=g.age==null?'시각 확인 필요':g.age>6?'6시간 이상 경과 · 갱신 대기':'마지막 확인'
    const box=(name,p)=>metric(name,delta(p),p?(p.hours<1?fmt(p.hours*60)+'분':fmt(p.hours)+'시간')+' 동안'+(p.delta<0?' · 정정':''):'비교 기록 부족')
    return `<div class="tm-split"><b>실측 조회수 변화</b><small>${age} · ${esc(shortTime(a.last))} KST</small></div>
      <div class="tm-figures">${box('직전 대비',g.tick)}${box('약 24시간',g.day)}${box('약 7일',g.week)}${box('약 30일',g.month)}</div>`
  }
  function demo(){
    // Illustrative public example, entirely separate from the signed-in catalog.
    const rates=[500,1000,1800,2400,3000,1500]
    const published=Date.parse('2026-11-25T15:00:00+09:00')
    const series=[[.25,240,140],[1,1800,610],[3,5200,1300],[6,8700,2400],[12,14500,3200],[18,17000,3960],[24,18900,4200],
      [36,34000,6900],[48,51000,9100],[72,64300,11500],[96,72200,14200],[120,78200,16100],[168,84100,17000],
      [216,88700,18400],[288,93100,20500],[336,95800,22100],[432,97900,23200],[552,99800,24900],
      [672,102100,26100],[744,105000,27500],[792,107000,28100],[834,109800,29400]]
    for(const rate of rates){
      const [h,n,avg]=series.at(-1)
      series.push([h+1,n+rate,avg+100])
    }
    const points=series.map(([h,views,average])=>({time:published+h*3600000,views,average,samples:10}))
    const stamp=i=>'2026-12-30 '+String(i+9).padStart(2,'0')+':00:00'
    const v={flag:'투입적기',ageHours:840,peakRatio:.5,ageMultiple:4,matched:Array(10),vph:1500,intervalHours:1,
      lastChange:{hours:1,delta:1500},engagement:3.2,peakAt:stamp(5),intervals:rates.map((vph,i)=>({start:stamp(i),end:stamp(i+1),vph}))}
    box.innerHTML=`<section class="insight sp-demo">
      <div class="insightBar"><h2>숏파 스코어카드 <small>예시 데이터</small></h2><button class="close" aria-label="닫기" onclick="box.close()">✕</button></div>
      <div class="tm-detail"><h3>필기감 좋은 볼펜, 직접 써봤어요</h3><p>쇼핑 소재 · 가상 예시</p>
      ${advice(v)}
      ${SPViewCurve.card({published,points})}
      ${simpleFigures(v)}
      ${rules()}
      <details><summary>시간당 조회수 자세히 보기</summary>
      <p>최고 3,000회 → 최근 1,500회 · 한 시간에 늘어난 조회수입니다.</p>
      <div class="tm-plot">${chart(v,true)}</div></details>
      <p>기능 설명을 위한 예시입니다. 실제 영상은 수집한 기록으로만 비교합니다.</p>
      </div><button class="act" onclick="box.close();document.getElementById('${auth?'sp-url-field':'sp-before'}')?.focus()">내 쇼츠 주소 넣기</button></section>`
    if(!box.open)box.showModal()
    box.scrollTop=0
  }
  function duration(h){
    if(h<1/60)return Math.round(h*3600)+'초'
    if(h>=24)return fmt(h/24)+'일'
    const minutes=Math.round(h*60), remainder=minutes%60
    return minutes<60?minutes+'분':Math.floor(minutes/60)+'시간'+(remainder?' '+remainder+'분':'')
  }
  function comparison(v){
    if(!comparable(v))return ''
    const pair=v.intervals.slice(-2).map(p=>duration(p.hours)+' 평균 '+fmt(p.vph)+'회')
    return `<small>${trendLabel(v)} · ${trendBasis(v)}<br>시간당 조회수　${pair.join(' → ')}</small>`
  }
  const net=d=>(d>0?'+':'')+fmt(d)+'회'
  // Separate the editorial advice from the underlying measured timing flag.
  function action(v){
    if(v.flag==='투입적기')return [v.provisional?'후속편을 준비하고 다음 기록을 확인하세요':'지금 후속편을 올려 보세요',
      '조회수가 채널 평균의 '+mult(v.ageMultiple)+'이고 시간당 증가량은 최고치보다 '+fmt((1-v.peakRatio)*100)+'% 줄었어요. 같은 주제에 새로운 내용을 더해 보세요.']
    if(v.flag==='폭주정점-보류')return ['후속편은 준비하고 조금 더 기다리세요',
      '원래 영상이 시간당 '+fmt(v.vph)+'회씩 늘고 있어요. 증가 속도가 꺾이는지 한 번 더 확인하세요.']
    if(v.flag==='초기신작-관찰')return ['지금은 첫 반응을 더 보세요',
      '게시한 지 이틀이 안 됐어요. 이 영상 때문에 다음 업로드를 앞당기지 말고 게시 후 48시간에 다시 확인하세요.']
    if(v.flag==='저성과-후순위')return ['이번에는 다른 소재를 먼저 올려 보세요',
      '게시 후 5일이 넘었고 조회수가 1만 회 미만이면서 채널 평균보다 낮아요. 다음 편은 첫 장면이나 주제를 바꿔 보세요.']
    const c=v.lastChange
    let reason
    if(!v.verified)reason='아직 쇼츠 형식인지 확인되지 않았어요.'
    else if(!v.last)reason='최근 조회수 기록을 확인할 수 없어요.'
    else if(c?.delta<0)reason='조회수가 하향 조정돼서 증가 속도를 다시 확인해야 해요.'
    else if(c?.hours>=24)reason=duration(c.hours)+' 동안 '+(c.delta?fmt(c.delta)+'회 늘었지만':'조회수 변화가 없었지만')+' 확인 간격이 길어 지금의 증가 속도는 알 수 없어요.'
    else if(!v.fresh)reason='마지막 기록 이후 6시간이 넘어서 지금의 증가 속도는 알 수 없어요.'
    else if(!c)reason='아직 기록이 한 번뿐이라 조회수가 얼마나 빨리 늘고 있는지 알 수 없어요.'
    else if(!comparable(v))reason=v.status
    else if(v.observedAgeHours==null)reason='게시 시각을 몰라 다른 영상과 같은 시점에 비교하기 어려워요.'
    else if(v.trend===NA)reason=v.vph===0?'최근 기록에서 조회수가 늘지 않았어요.':'구간별 시간당 조회수를 비교했지만 뚜렷한 추세가 없어요.'
    else if(v.matched.length<3)reason='비슷한 시점에 비교할 쇼츠가 '+v.matched.length+'편이에요. 채널 평균을 알려면 3편 이상 필요해요.'
    else reason=v.reason||'지금 후속편을 앞당겨 올릴 근거가 충분하지 않아요.'
    return ['추가 업로드는 잠시 미루세요',reason+' 진행 중인 업로드 일정은 유지하세요.']
  }
  function advice(v){
    const [title,body]=action(v),state=decision(v)
    const help=v.flag===NA&&!comparable(v)?'추세 비교 제외 · 유효한 구간 '+(v.fresh?v.recentCount:0)+'개 / 최소 2개':''
    return `<div class="vc-advice ${state==='추천'?'good':state==='비추천'?'low':''}"><div><span>${state}</span><b>${esc(title)}</b></div><p>${esc(body)}</p>${comparison(v)}${help?`<small>${esc(help)}</small>`:''}</div>`
  }
  function simpleFigures(v){
    const age=v.ageHours==null?'게시 시각 미확인':v.ageHours<1?'1시간 이내':v.ageHours<24?Math.floor(v.ageHours)+'시간 전':Math.floor(v.ageHours/24)+'일 전'
    const speed=v.vph==null?'최근 기록 부족':v.vph>0&&v.vph<0.01?'0.01회 미만':v.vph.toLocaleString('ko-KR',{maximumFractionDigits:2})+'회'
    return `<dl class="vc-stats"><div><dt>업로드</dt><dd>${age}</dd></div>
      <div><dt>시간당 조회수${v.vph==null?'':`<small>${duration(v.intervalHours)} 평균</small>`}</dt><dd>${speed}</dd></div>
      <div><dt>참여율<small>(좋아요 + 댓글) ÷ 조회수</small></dt><dd>${v.engagement==null?'확인 어려움':pct(v.engagement)}</dd></div></dl>`
  }
  function rules(){
    return `<details class="vc-rules"><summary>후속편 타이밍 · 추천, 비추천, 보류 기준</summary>
      <p>같은 소재의 후속편을 지금 올릴지 판단하는 숏파의 참고 기준입니다. 예약된 영상은 원래 일정대로 올려도 됩니다.</p>
      <p><b>추천</b>　누적 10만 회 이상, 채널 평균의 3배 이상이고 최근 한두 구간 전 정점보다 시간당 증가량이 15~90% 줄어들며 둔화 또는 하락할 때입니다.</p>
      <p><b>비추천</b>　게시 후 5일 이상 지난 기록에서 조회수가 1만 회 미만이고 채널 평균에도 못 미칠 때입니다.</p>
      <p><b>보류</b>　게시 후 48시간 이내이거나, 시간당 1천 회 이상으로 급상승하거나 정점을 유지할 때 우선 보류합니다. 기록이 부족하거나 두 기준에 들지 않을 때도 보류합니다.</p>
      <p>최근 6시간 이내에 확인한 쇼츠만 평가합니다. 채널 평균은 같은 채널에서 게시 후 비슷한 시점에 기록한 다른 쇼츠 3~20편으로 계산합니다. 마지막 관측 전 24시간 안의 연속 구간을 시간당 평균으로 비교합니다. 2구간은 잠정 판정이며, 3구간부터 일반 판정입니다.</p>
    </details>`
  }
  function velocityFigures(v){
    const c=v.lastChange,l=v.longWindow
    const stamp=v.vph!=null?duration(v.intervalHours)+' 평균':'30분 이상 간격 필요'
    const primary=v.vph==null&&c&&(!v.fresh||c.hours>1)
      ?metric(c.delta<0?'조회수 정정':'직전 관측 대비',net(c.delta),duration(c.hours)+' 동안')
      :metric('시간당 조회수 (VPH)',v.vph==null?'관측 대기':fmt(v.vph)+'회',stamp)
    const peakNote=v.peakRatio==null?'마지막 관측 기준 24시간':(v.peakRatio===1?'구간 최고치':'고점 대비 '+((1-v.peakRatio)*100).toFixed(1)+'% 감소')
    const second=v.vph==null&&l?metric('장기 평균',fmt(l.vph)+'회/시간',duration(l.hours)+' 기준'):
      v.peak!=null?metric('관측 최고 VPH',fmt(v.peak),peakNote):(c?metric('관측 간격',duration(c.hours),'직전 관측 기준'):metric('집계 기준','최소 2회','30분 이상 간격'))
    const sample=v.matched.length>=3?'같은 채널 '+v.matched.length+'편 평균':'비교 가능 '+v.matched.length+'편 · 최소 3편'
    return `<div class="tm-figures">${primary}${second}${metric('비슷한 게시 경과 기준',v.ageMultiple==null?(v.matched.length>=3?'평균 0회':'표본 부족'):mult(v.ageMultiple),sample)}${metric('참여율',pct(v.engagement),'좋아요 + 댓글')}</div>
      ${c&&c.hours>1&&v.vph!=null?`<small>직전 관측 대비 ${duration(c.hours)} 동안 ${net(c.delta)}</small>`:''}
      ${l?`<p class="tm-baseline">${v.vph==null?'장기 평균 구간':'장기 평균 시간당 '+fmt(l.vph)+'회'} · ${esc(shortTime(l.start))} → ${esc(shortTime(l.end))} KST<br><small>${duration(l.hours)}간 ${net(l.delta)} · 최근 VPH 순위와 타이밍 판정에서 제외</small></p>`:''}`
  }
  function detail(a){
    if(!auth||!calc||!shortCandidate(a))return ''
    const v=calc(a), shop=SPRelated.shopping(a), near=tools().near(a,2)
    const valid=v.intervals.slice(-24).some(p=>p.vph!=null)
    return `<section class="tm-detail">
      <h3 class="tm-vtitle">${titleFor(a)}</h3>
      ${advice(v)}
      ${SPStudio.points(a,v)}
      ${SPViewCurve.card(calc.curve(a))}
      ${simpleFigures(v)}
      ${changes(a,v)}
      ${rules()}
      <details class="vc-more"><summary>시간당 조회수와 계산 근거 보기</summary>
      <p>시간당 조회수(VPH)는 두 기록 사이에 늘어난 조회수를 시간으로 나눈 값입니다. 아래 막대는 각 구간의 평균 속도입니다.</p>
      <p>조회수 ${fmt(a.v)}회 · 좋아요 ${fmt(a.likes)} · 댓글 ${fmt(a.comments)}${v.flag===NA?'':' · '+esc(v.flag)}</p>
      ${velocityFigures(v)}
      <div class="tm-split"><b>${v.vph==null?'최근 VPH 관측 대기':trendLabel(v)}</b><small>${v.vph==null||comparable(v)?trendBasis(v):'유효한 구간 1개'}</small></div>
      <p>${esc(v.reason)}${v.status!==v.reason&&v.trend===NA?' '+esc(v.status):''}</p>
      ${valid?`<div class="tm-plot">${chart(v,true)}</div>`:''}
      ${v.observations.length?`<details><summary>관측 내역 · 표시용 기록 ${v.observedN}개</summary><p>최근 기록을 우선해 최대 30개를 표시합니다. 변화량은 표의 이전 시각과 비교합니다. VPH는 30분 이상 간격을 확보해 별도로 계산합니다.</p><div class="tm-scroll"><table><thead><tr><th>관측 시각 (KST)</th><th>조회수</th><th>변화량</th></tr></thead><tbody>
      ${v.observations.map((p,i)=>`<tr><td>${esc(shortTime(p.stamp))}</td><td>${fmt(p.views)}</td><td>${i?net(p.views-v.observations[i-1].views):'—'}</td></tr>`).reverse().join('')}</tbody></table></div></details>`:''}
      ${valid?`<details><summary>VPH 계산 구간 보기</summary><div class="tm-scroll"><table><thead><tr><th>구간 시작 → 끝 (KST)</th><th>경과 시간</th><th>조회수 변화</th><th>VPH</th></tr></thead><tbody>
      ${v.intervals.slice(-24).filter(p=>p.vph!=null).reverse().map(p=>`<tr><td>${esc(shortTime(p.start))} → ${esc(shortTime(p.end))}</td><td>${duration(p.hours)}</td><td>${fmt(p.delta)}</td><td>${fmt(p.vph)}</td></tr>`).join('')}</tbody></table></div></details>`:''}
      <small>숏파 자체 계산${v.ageAvg!=null?' · 비슷한 시점의 평균 '+fmt(v.ageAvg)+'회':''}${shop?' · '+esc(shop.category)+' 관련 표현 ‘'+esc(shop.matched)+'’':''}</small>
      </details>
      ${urlReport.compare(a,v,pool,calc)}
      ${near.length?`<div class="tm-near"><b>같은 소재 영상</b>${near.map(({a:b,match})=>`<button onclick="analyze(${b.i})"><span>${titleFor(b)}</span><small>${esc(match)} · ${num(b.v)}회 · 시간당 ${fmt(calc(b).vph)}</small></button>`).join('')}</div>`:''}
    </section>`
  }
  function row({a,v,shop,saved,growth}){
    const metricKey={day:'24시간',week:'7일',month:'30일'}[state.sort]
    const diff=metricKey?growth[state.sort]:growth.tick
    const note=metricKey?'약 '+metricKey+' '+delta(diff):diff?fmt(diff.hours*60)+'분간 '+delta(diff):''
    return `<div class="tm-line">
      <div class="tm-main"><a href="${esc(link(a))}" aria-label="YouTube에서 열기" target="_blank" rel="noopener">${imageTag(a)}</a>
      <div><button class="tm-title" onclick="analyze(${a.i})">${titleFor(a)}</button><small>${esc(a.c)} · ${num(a.v)}회${saved?' · 관심':''}${shop?' · '+esc(shop.category):''}</small>${note?`<small>${note}</small>`:''}</div></div>
      <button class="tm-vph" onclick="analyze(${a.i})" title="${esc(v.status)}"><b>${fmt(v.vph)}</b>${v.vph!=null?'<small>'+duration(v.intervalHours)+' 평균</small>':''}<small>${trendLabel(v)}${v.provisional?' · 잠정':''}</small></button>
      <button class="tm-mini" onclick="analyze(${a.i})" aria-label="시간당 조회수 그래프">${chart(v,false)}</button>
      <div class="tm-multi"><b>${esc(mult(v.ageMultiple))}</b><small>비교 ${v.matched.length}편</small></div>
      <div class="tm-flag">${badge(v)}<small>${esc(shortTime(v.last))}</small></div>
      <div class="tm-actions">${markVideo(a)}<button class="mini" onclick="analyze(${a.i})">분석</button></div>
    </div>`
  }
  function kwPanel(basis){
    // Count only the currently selected scope, with the query applied by the keyword tool.
    const source=state.scope==='all'?tools():SPRelated.create(basis.map(x=>x.a),model.channel_map||{})
    const words=source.keywords(state.query,12)
    return `<section class="tm-panel"><h2>키워드별 경쟁 영상</h2><p>수집 검색어와 제목 해시태그에 해당하는 영상만 비교합니다. 채널 수는 ID 확인분이며, 유튜브 전체 검색량은 제공하지 않습니다.</p>
      ${words.length?`<div class="tm-scroll"><table><thead><tr><th>키워드</th><th>영상</th><th>채널</th><th>조회수 중앙값</th><th>최다 조회 영상</th></tr></thead><tbody>
      ${words.map(({word,videos,channels,median,top},i)=>`<tr><td><button onclick="timingHub.keyword(${i})">${esc(word)}</button></td><td>${fmt(videos)}</td><td>${fmt(channels)}</td><td>${fmt(median)}</td><td><button class="tm-keytitle" onclick="analyze(${top.i})">${titleFor(top)}</button></td></tr>`).join('')}</tbody></table></div>`:'<p>조건에 맞는 비교 표본이 없습니다.</p>'}
    </section>`
  }
  const labels=['전체','투입적기','폭주정점 보류','급상승','관심 알림','48시간 이내','평균 3배 이상','비교 제외','키워드 비교','추세 확인','둔화·하락','신호 없음']
  function view(){
    if(!auth)return locked()
    const {basis,counts,measured,tentative,rows}=chosen(), n=state.tab
    const names=['전체 쇼츠','쇼핑 소재','관심 채널·영상']
    return `<section class="tm">
      <div class="tm-split tm-heading"><div><h1>쇼츠 타이밍</h1><p>시간당 조회수와 고점 이후의 변화를 비교하세요.</p></div>
      <div class="flex">${n!==8?'<button class="mini" onclick="timingHub.exportRows()" '+(rows.length?'':'disabled')+'>CSV 저장</button>':''}<button class="act" onclick="send('refresh')">새로고침</button></div></div>
      ${urlReport.form()}
      ${urlReport.trackerList()}
      ${liveStatus()}
      <div class="tm-filters">
        <div class="tm-scopes">${['all','shop','saved'].map((k,i)=>`<button aria-pressed="${state.scope===k}" onclick="timingHub.scope('${k}')">${names[i]}</button>`).join('')}</div>
        <form role="search" onsubmit="event.preventDefault();timingHub.find()"><input id="tm-word" type="search" aria-label="수집 영상 필터" placeholder="영상 제목, 채널, 키워드" value="${esc(state.query)}" maxlength="80"><button>검색</button></form>
        <button class="tm-reset" onclick="timingHub.reset()">초기화</button></div>
      <div class="tm-stats">${[[0,'확인 쇼츠',basis.length,'VPH 집계 '+fmt(measured)+'편'],[1,'투입적기',counts[1],'최근 고점 이후 둔화'],[2,'폭주정점 보류',counts[2],'시간당 1천 회 이상'],[3,'급상승',counts[3],'직전 구간 대비 가속']].map(([key,name,count,desc])=>`<button onclick="timingHub.tab(${key})" aria-pressed="${n===key}"><small>${name}</small><strong>${fmt(count)}<em>편</em></strong><small>${esc(desc)}</small></button>`).join('')}</div>
      <p class="tm-split" role="status"><small><b>추세 비교 ${fmt(counts[9]+counts[11])}편</b>${tentative?' · 2구간 잠정 '+fmt(tentative)+'편 포함':''}</small>
        <small>급상승과 폭주정점 보류에 같은 영상이 포함될 수 있어요.</small></p>
      <div class="tm-tabs">${[0,9,1,2,3,10,4,5,6,11,7,8].map(i=>`<button aria-pressed="${i===n}" onclick="timingHub.tab(${i})">${labels[i]}${[4,7,9,10,11].includes(i)?' '+fmt(counts[i]):''}</button>`).join('')}</div>
      ${n===8?kwPanel(basis):`<div class="tm-panel">
        <div class="tm-split"><h2>${labels[n]} <small>${fmt(rows.length)}편</small></h2>
        <select aria-label="결과 정렬" onchange="timingHub.sort(this.value)">${[['vph','시간당 조회수(VPH) 높은 순'],['day','24시간 증가순'],['week','7일 증가순'],['month','30일 증가순'],['multiple','비슷한 시점 대비 배수순'],['views','조회수순'],['new','최근 게시순']].map(([k,v])=>`<option value="${k}" ${state.sort===k?'selected':''}>${v}</option>`).join('')}</select></div>
        ${n===7?`<p class="tm-help">최근 VPH가 없는 영상 ${fmt(basis.length-measured)}편과 한 구간만 계산된 영상 ${fmt(measured-counts[9]-counts[11])}편입니다. 분석에서 영상별 사유를 확인하세요.</p>`:
          n===11?'<p class="tm-help">두 구간 이상 비교했지만 변화가 작거나 방향이 뚜렷하지 않은 영상입니다.</p>':
          state.sort==='vph'?'<p class="tm-help"><b>VPH</b>는 구간별 조회수 증가량을 실제 경과 시간으로 나눈 값입니다. 30분 이상인 구간 2개부터 길이가 달라도 비교합니다. 두 구간만 있으면 잠정 판정입니다.</p>':''}
        ${state.sort==='multiple'?'<p>같은 채널에서 게시 후 비슷한 시간이 지났을 때의 조회수를 비교합니다. 비교 가능한 다른 쇼츠가 3편 이상이어야 배수가 표시됩니다.</p>':''}
        ${n===4||state.scope==='saved'?'<p>즐겨찾기한 영상과 추적 중인 채널을 모았습니다. 관심 알림은 그중 현재 투입적기인 영상만 보여줍니다.</p>':''}
        ${state.scope==='shop'?'<p>영상 제목의 제품 관련 표현으로 분류합니다. 실제 유튜브 상품 태그 유무는 확인되지 않습니다.</p>':''}
        ${rows.length?`<div class="tm-columns"><span>영상 · 누적 조회수</span><span>시간당 조회수</span><span>시간당 변화</span><span>평균 대비</span><span>후속편 · 확인 시각</span><span>도구</span></div>
        ${rows.slice(0,state.take).map(row).join('')}${rows.length>state.take?'<button class="chip more" onclick="timingHub.more()">15편 더 보기</button>':''}`:
          n===1&&counts[10]?`<div class="tm-empty"><h3>속도가 줄어든 ${fmt(counts[10])}편 중 투입적기 조건을 모두 충족한 영상은 없어요.</h3>
            <p>게시 경과 시간, 누적 조회수, 같은 채널 평균 대비 배수와 고점 이후 감소 폭을 함께 확인합니다.</p>
            <button class="mini" onclick="timingHub.tab(10)">둔화·하락 영상 보기</button></div>`:
          `<div class="tm-empty"><h3>${n===4?'관심 영상 중 투입적기인 영상이 없습니다.':'현재 조건에 맞는 영상이 없습니다.'}</h3><p>쇼츠 형식과 관측 기록이 확인되면 결과가 달라질 수 있습니다.</p><button class="mini" onclick="timingHub.reset()">전체 쇼츠 보기</button></div>`}
      </div>`}
      <details class="tm-method"><summary>숏파 계산 기준과 미표시 사유</summary>
      <p>직전 대비는 1시간 이내 두 관측의 조회수 차이입니다. 약 24시간은 ±2시간, 7일은 ±6시간, 30일은 ±12시간 안에서 가장 가까운 기록과 비교합니다. 최근 6시간 이내에 끝나는 실제 구간만 사용하고, 기준 기록이 없으면 관측 대기로 표시해요. 음수는 공개 조회수가 줄어든 경우입니다.</p>
      <p>VPH는 구간별 조회수 증가량을 실제 경과 시간으로 나눈 값입니다. 30분 미만의 짧은 기록은 이전 기록과 합쳐 계산하고, 24시간 이상인 구간은 최근 VPH에서 제외합니다. 마지막 관측이 6시간보다 오래됐거나 조회수가 하향 정정된 경우 해당 구간은 현재 판정에 쓰지 않습니다.</p>
      <p>마지막 관측 직전 24시간 안에 연속 2구간이 있으면 잠정 판정하고, 3구간부터 일반 판정합니다. 긴 구간의 평균은 그 안의 짧은 변화를 보여 주지 못하므로 다음 관측에서 다시 확인하세요. 신호 없음은 비교 후 뚜렷한 방향이 없는 경우, 비교 제외는 유효한 구간이 부족한 경우입니다.</p>
      <p>막대는 최근 최대 24개 관측 구간입니다. 막대 간격은 동일하고 실제 경과 시간은 다를 수 있습니다. 초록은 최근 24시간의 연속 관측 최고치, 보라는 마지막 구간입니다. 시각은 한국 기준입니다.</p>
      <p>배수는 같은 채널에서 게시 후 경과 시간이 비슷한 다른 쇼츠 3~20편의 평균과 비교합니다. 기준 시점의 ±20% 안에서 최대 7일 차이까지 허용하고, 영상별로 가장 가까운 실제 관측값만 씁니다. 장기 평균은 1~30일 중 7일에 가장 가까운 관측 구간을 사용합니다. 참여율은 좋아요와 댓글 합계를 조회수로 나눈 비율입니다.</p>
      <p>게시 48시간 이내는 관찰을 우선합니다. 10만 회·평균 3배 이상이고 직전 두 구간 안의 정점에서 속도가 15~90% 낮아진 하락·둔화 영상은 투입적기, 시간당 1천 회 이상 급상승·정점 유지는 보류, 5일 이상·1만 회 미만·표본 평균 미만은 후순위입니다. 숏파의 참고 기준이며 성과를 보장하지 않습니다.</p></details>
    </section>`
  }
  function update(extra){Object.assign(state,{take:15},extra);render()}
  function exportRows(){
    if(!auth)return
    const rows=chosen().rows
    if(!rows.length)return
    const csvCell=value=>{
      let s=String(value??NA)
      if(/^[\s\uFEFF]*[=+@-]/.test(s))s="'"+s
      return '"'+s.replaceAll('"','""')+'"'
    }
    const lines=[['observed_at_kst','video_url','title','channel','published_at','views','likes','comments','engagement_percent','shortpa_vph','interval_minutes','vph_trend','observed_peak_vph','other_shorts','sample_avg','sample_multiple','shopping_topic','timing_flag','reason','last_change_start_kst','last_change_views','long_start_kst','long_avg_per_hour','matched_count','age_matched_avg','age_matched_multiple']]
    const f=x=>x==null?NA:+x.toFixed(2)
    const periods=['tick','day','week','month']
    lines[0].push(...periods.flatMap(period=>[period+'_delta',period+'_from_kst']))
    lines[0].push('comparison_status','comparison_intervals','previous_vph','previous_interval_minutes')
    for(const {a,v,shop,growth} of rows){
      const previous=comparable(v)?v.intervals.at(-2):null
      lines.push([v.last,link(a),a.t,a.c,a.pub||NA,a.v,a.likes,a.comments,f(v.engagement),f(v.vph),v.vph==null?NA:f(v.intervalHours*60),v.trend,f(v.peak),v.sampleN,f(v.avg),f(v.multiple),shop?.category,v.flag,v.reason,v.lastChange?.start,v.lastChange?.delta,v.longWindow?.start,f(v.longWindow?.vph),v.matched.length,f(v.ageAvg),f(v.ageMultiple),...periods.flatMap(p=>[growth[p]?.delta,growth[p]?.start]),
        trendBasis(v),v.fresh?v.recentCount:0,f(previous?.vph),previous?f(previous.hours*60):NA])
    }
    const blob=new Blob([lines.map(line=>line.map(csvCell).join(',')).join('\r\n')+'\r\n'],{type:'text/csv;charset=utf-8'})
    const anchor=document.createElement('a');anchor.href=URL.createObjectURL(blob)
    anchor.download='shortpa_timing_'+new Date(serverNow()*1000+32400000).toISOString().slice(0,10)+'.csv'
    anchor.click();setTimeout(()=>URL.revokeObjectURL(anchor.href),30000)
  }
  return {ingest,clear,nav,headline,detail,entries,view,exportRows,demo,
    open(tab){clear();state.tab=tab;go(11)},tab(tab){update({tab})},sort(sort){update({sort})},
    scope(scope){update({scope,tab:state.tab===8?8:0})},
    find(){update({query:$('tm-word').value.trim().slice(0,80)})},
    reset(){clear();render()},more(){state.take+=15;render()},
    keyword(i){const word=document.querySelectorAll('.tm-panel tbody tr td:first-child button')[i]?.textContent;if(word)update({tab:0,query:word})}
  }
})();
