// The member's existing authorized catalog is the only input. Nothing leaves the iframe.
const timingHub = (() => {
  const NA='미표시', fmt=n=>n==null?NA:Number(n).toLocaleString('ko-KR',{maximumFractionDigits:1})
  const pct=x=>x==null?NA:x.toFixed(2)+'%', mult=x=>x==null?NA:(x>0&&x<.01?'<0.01':+x.toFixed(2))+'배'
  const shortTime=t=>t?String(t).slice(5,16):NA
  let calc, pool=[], ready=null, explorer=null, hits=0, alerts=0
  const init=()=>({tab:0,query:'',scope:'all',sort:'vph',take:15})
  let state=init()
  function clear(){state=init()}
  function ingest(){
    ready=explorer=calc=null; pool=[]; hits=alerts=0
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
      if(calc(a).flag==='투입적기'){hits++;if(followed(a))alerts++}
    }
  }
  function followed(a){
    const cid=observedChannel(a)
    return mem.v.includes(a.id)||!!(cid&&(Object.hasOwn(model.watched||{},cid)||model.watch_ids?.[a.c]===cid))
  }
  function tools(){return explorer??=SPRelated.create(pool,model.channel_map||{})}
  function entries(){
    return ready??=pool.map(a=>({a,v:calc(a),shop:SPRelated.shopping(a),saved:followed(a)}))
  }
  const rateIcon='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 13h4l4-9 4 16 4-11 2 4h2"/></svg>'
  function nav(){
    return `<button class="${page===11?'on':''}" ${page===11?'aria-current="page"':''} onclick="go(11)">${rateIcon}쇼츠 타이밍${alerts?`<span class="dot" title="관심 영상 투입적기">${alerts}</span>`:''}</button>`
  }
  function headline(){
    if(!hits)return ''
    return `<button class="tm-strip" onclick="timingHub.open(${alerts?4:1})">${rateIcon}<b>${alerts?'관심 채널·영상 '+alerts+'편':'쇼츠 '+hits+'편'}이 투입적기 조건에 들어왔어요</b><span>시간당 조회수 보기 ${icon(12)}</span></button>`
  }
  function tone(v){
    return v.flag==='투입적기'?'good':v.flag==='폭주정점-보류'?'hot':v.flag==='초기신작-관찰'?'new':v.trend==='급상승'?'hot':''
  }
  function badge(v){
    return `<span class="tm-label ${tone(v)}" title="${esc(v.reason)}">${v.flag===NA?'판단 대기':v.flag.replace('-', ' · ')}</span>`
  }
  function local(s,key){
    return !s||s.toLowerCase().split(/\s+/).every(w=>key.includes(w))
  }
  function compareRows(x,y){
    const by=a=>state.sort==='views'?a.a.v:state.sort==='multiple'?a.v.ageMultiple:state.sort==='new'?Date.parse(a.a.pub):a.v.vph
    const value=a=>Number.isFinite(by(a))?by(a):-Infinity
    return value(y)-value(x)||y.a.last.localeCompare(x.a.last)||y.a.v-x.a.v
  }
  function chosen(){
    const scope=state.scope
    const basis=entries().filter(({a,shop,saved})=>
      (scope==='all'||(scope==='shop'&&shop)||(scope==='saved'&&saved))&&local(state.query,a.text+' '+a.id.toLowerCase()+' '+(shop?.category||'')))
    const filters=[()=>true,x=>x.v.flag==='투입적기',x=>x.v.flag==='폭주정점-보류',x=>x.v.trend==='급상승',x=>x.saved&&x.v.flag==='투입적기',x=>x.v.flag==='초기신작-관찰',x=>x.v.ageMultiple>=3,x=>x.v.vph==null,()=>true,x=>x.v.trend!==NA]
    const counts=filters.map(f=>basis.filter(f).length)
    return {basis,counts,rows:basis.filter(filters[state.tab]||filters[0]).sort(compareRows)}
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
  function demo(){
    // Isolated, illustrative example. No private rows, auth changes or API calls.
    const stamp=i=>'2026-12-30 '+String(i+9).padStart(2,'0')+':00:00'
    const rates=[500,1000,1800,2400,3000,1500]
    const v={peakAt:stamp(5),intervals:rates.map((vph,i)=>({start:stamp(i),end:stamp(i+1),vph}))}
    box.innerHTML=`<section class="insight sp-demo">
      <div class="insightBar"><h2>내 쇼츠 분석 <small>예시 데이터</small></h2><button class="close" aria-label="닫기" onclick="box.close()">✕</button></div>
      <div class="tm-detail"><h3>필기감 좋은 볼펜, 직접 써봤어요</h3><p>게시 3일 경과 · 쇼핑 소재</p>
      <div class="tm-figures">${metric('조회수','12만','누적 조회')}${metric('비슷한 게시 경과 기준','4.0배','다른 10편 평균 3만')}${metric('구간 평균 VPH','1,500','60분 평균')}${metric('참여율','3.2%','좋아요 + 댓글')}</div>
      <div class="tm-split"><h3>시간당 조회수</h3><small>최고 3,000회 → 최근 1,500회</small></div>
      <div class="tm-plot">${chart(v,true)}</div>
      <div class="sp-next"><div class="tm-split"><b>후속편 타이밍</b><span class="tm-label good">투입적기</span></div>
      <p>같은 채널의 비슷한 시점 평균 대비 조회수가 4배이고, 시간당 조회수는 정점에서 50% 줄었습니다. 후속편으로 두 제품의 필기감을 비교해 보세요.</p></div>
      <p>기능 설명을 위한 가상 예시입니다. 실제 영상은 관측 기록이 충분할 때만 추세를 표시합니다.</p>
      </div><button class="act" onclick="box.close();document.getElementById('${auth?'sp-url-field':'sp-before'}')?.focus()">내 쇼츠 주소 넣기</button></section>`
    if(!box.open)box.showModal()
    box.scrollTop=0
  }
  const duration=h=>h<1/60?Math.round(h*3600)+'초':h<3?fmt(Math.round(h*60))+'분':h<24?fmt(h)+'시간':fmt(h/24)+'일'
  const net=d=>(d>0?'+':'')+fmt(d)+'회'
  function velocityFigures(v){
    const c=v.lastChange,l=v.longWindow
    const stamp=v.vph!=null?duration(v.intervalHours)+' 평균':'30분 이상 간격 필요'
    const primary=v.vph==null&&c
      ?metric(c.delta<0?'조회수 정정':'직전 관측 대비',net(c.delta),duration(c.hours)+' 동안')
      :metric('시간당 조회수 (VPH)',v.vph==null?'관측 대기':fmt(v.vph)+'회',stamp)
    const peakNote=v.peakRatio==null?'마지막 관측 기준 24시간':(v.peakRatio===1?'구간 최고치':'고점 대비 '+((1-v.peakRatio)*100).toFixed(1)+'% 감소')
    const second=v.vph==null&&l?metric('장기 평균',fmt(l.vph)+'회/시간',duration(l.hours)+' 기준'):
      v.peak!=null?metric('관측 최고 VPH',fmt(v.peak),peakNote):(c?metric('최근 VPH','관측 대기','30분~12시간 기준'):metric('집계 기준','최소 2회','30분 이상 간격'))
    const sample=v.matched.length>=3?'같은 채널 '+v.matched.length+'편 평균':'비교 가능 '+v.matched.length+'편 · 최소 3편'
    return `<div class="tm-figures">${primary}${second}${metric('비슷한 게시 경과 기준',v.ageMultiple==null?(v.matched.length>=3?'평균 0회':'표본 부족'):mult(v.ageMultiple),sample)}${metric('참여율',pct(v.engagement),'좋아요 + 댓글')}</div>
      ${c&&v.vph!=null?`<small>직전 관측 대비 ${duration(c.hours)} 동안 ${net(c.delta)}</small>`:''}
      ${l?`<p class="tm-baseline">${v.vph==null?'장기 평균 구간':'장기 평균 시간당 '+fmt(l.vph)+'회'} · ${esc(shortTime(l.start))} → ${esc(shortTime(l.end))} KST<br><small>${duration(l.hours)}간 ${net(l.delta)} · 최근 VPH 순위와 타이밍 판정에서 제외</small></p>`:''}`
  }
  function detail(a){
    if(!auth||!calc||!shortCandidate(a))return ''
    const v=calc(a), shop=SPRelated.shopping(a), near=tools().near(a,2)
    const valid=v.intervals.slice(-24).some(p=>p.vph!=null)
    return `<section class="tm-detail">
      <div class="tm-split"><h3>${rateIcon} 쇼츠 비교 분석</h3>${badge(v)}</div>
      <b class="tm-vtitle">${titleFor(a)}</b>
      <p><b>${fmt(a.v)}회</b> · 좋아요 ${fmt(a.likes)} · 댓글 ${fmt(a.comments)} · 게시 ${v.ageHours==null?NA:(v.ageHours<24?fmt(v.ageHours)+'시간':fmt(v.ageHours/24)+'일')+' 경과'}</p>
      ${velocityFigures(v)}
      <div class="tm-split"><b>${v.trend===NA?(v.vph==null?'최근 VPH 관측 대기':'추세 판단 대기'):v.trend}</b><small>최근 관측 ${esc(shortTime(v.last))} KST</small></div>
      <p>${esc(v.reason)}${v.status!==v.reason&&v.trend===NA?' '+esc(v.status):''}</p>
      ${valid?`<div class="tm-plot">${chart(v,true)}</div>`:''}
      ${v.observations.length?`<details><summary>관측 내역 · 표시용 기록 ${v.observedN}개</summary><p>최근 기록을 우선해 최대 30개를 표시합니다. 변화량은 표의 이전 시각과 비교합니다. VPH는 30분 이상 간격을 확보해 별도로 계산합니다.</p><div class="tm-scroll"><table><thead><tr><th>관측 시각 (KST)</th><th>조회수</th><th>변화량</th></tr></thead><tbody>
      ${v.observations.map((p,i)=>`<tr><td>${esc(shortTime(p.stamp))}</td><td>${fmt(p.views)}</td><td>${i?net(p.views-v.observations[i-1].views):'—'}</td></tr>`).reverse().join('')}</tbody></table></div></details>`:''}
      ${valid?`<details><summary>VPH 계산 구간 보기</summary><div class="tm-scroll"><table><thead><tr><th>구간 시작 → 끝</th><th>조회수 변화</th><th>VPH</th></tr></thead><tbody>
      ${v.intervals.slice(-24).filter(p=>p.vph!=null).reverse().map(p=>`<tr><td>${esc(shortTime(p.start))} → ${esc(shortTime(p.end))}</td><td>${fmt(p.delta)}</td><td>${fmt(p.vph)}</td></tr>`).join('')}</tbody></table></div></details>`:''}
      <small>숏파 자체 계산${v.ageAvg!=null?' · 비슷한 시점의 평균 '+fmt(v.ageAvg)+'회':''}${shop?' · '+esc(shop.category)+' 관련 표현 ‘'+esc(shop.matched)+'’':''}</small>
      ${urlReport.compare(a,v,pool,calc)}
      ${near.length?`<div class="tm-near"><b>같은 소재 영상</b>${near.map(({a:b,match})=>`<button onclick="analyze(${b.i})"><span>${titleFor(b)}</span><small>${esc(match)} · ${num(b.v)}회 · VPH ${fmt(calc(b).vph)}</small></button>`).join('')}</div>`:''}
    </section>`
  }
  function row({a,v,shop,saved}){
    return `<div class="tm-line">
      <div class="tm-main"><a href="${esc(link(a))}" aria-label="YouTube에서 열기" target="_blank" rel="noopener">${imageTag(a)}</a>
      <div><button class="tm-title" onclick="analyze(${a.i})">${titleFor(a)}</button><small>${esc(a.c)} · ${num(a.v)}회${saved?' · 관심':''}${shop?' · '+esc(shop.category):''}</small></div></div>
      <button class="tm-vph" onclick="analyze(${a.i})" title="${esc(v.status)}"><b>${fmt(v.vph)}</b>${v.vph!=null?'<small>'+Math.round(v.intervalHours*60)+'분 평균</small>':''}<small>${v.trend===NA?'추세 대기':v.trend}</small></button>
      <button class="tm-mini" onclick="analyze(${a.i})" aria-label="시간당 조회수 그래프">${chart(v,false)}</button>
      <div class="tm-multi"><b>${esc(mult(v.ageMultiple))}</b><small>표본 ${v.matched.length}편</small></div>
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
  const labels=['전체','투입적기','폭주정점 보류','급상승','관심 알림','48시간 이내','평균 3배 이상','관측 대기','키워드 비교','추세 확인']
  function view(){
    if(!auth)return locked()
    const {basis,counts,rows}=chosen(), n=state.tab
    const names=['전체 쇼츠','쇼핑 소재','관심 채널·영상']
    return `<section class="tm">
      <div class="tm-split tm-heading"><div><h1>쇼츠 타이밍</h1><p>시간당 조회수와 고점 이후의 변화를 비교하세요.</p></div>
      <div class="flex">${n!==8?'<button class="mini" onclick="timingHub.exportRows()" '+(rows.length?'':'disabled')+'>CSV 저장</button>':''}<button class="act" onclick="send('refresh')">새로고침</button></div></div>
      ${urlReport.form()}
      <div class="tm-filters">
        <div class="tm-scopes">${['all','shop','saved'].map((k,i)=>`<button aria-pressed="${state.scope===k}" onclick="timingHub.scope('${k}')">${names[i]}</button>`).join('')}</div>
        <form role="search" onsubmit="event.preventDefault();timingHub.find()"><input id="tm-word" type="search" aria-label="수집 영상 필터" placeholder="영상 제목, 채널, 키워드" value="${esc(state.query)}" maxlength="80"><button>검색</button></form>
        <button class="tm-reset" onclick="timingHub.reset()">초기화</button></div>
      <div class="tm-stats">${[[0,'확인 쇼츠',basis.length,'VPH 집계 '+fmt(basis.length-counts[7])+'편'],[1,'투입적기',counts[1],'최근 고점 이후 둔화'],[2,'폭주정점 보류',counts[2],'시간당 1천 회 이상'],[3,'급상승',counts[3],'직전 구간 대비 가속']].map(([key,name,count,desc])=>`<button onclick="timingHub.tab(${key})" aria-pressed="${n===key}"><small>${name}</small><strong>${fmt(count)}<em>편</em></strong><small>${esc(desc)}</small></button>`).join('')}</div>
      <div class="tm-tabs">${[0,9,1,2,3,4,5,6,7,8].map(i=>`<button aria-pressed="${i===n}" onclick="timingHub.tab(${i})">${labels[i]}${i===4||i===9?' '+counts[i]:''}</button>`).join('')}</div>
      ${n===8?kwPanel(basis):`<div class="tm-panel">
        <div class="tm-split"><h2>${labels[n]} <small>${fmt(rows.length)}편</small></h2>
        <select aria-label="결과 정렬" onchange="timingHub.sort(this.value)">${[['vph','시간당 조회수(VPH) 높은 순'],['multiple','비슷한 시점 대비 배수순'],['views','조회수순'],['new','최근 게시순']].map(([k,v])=>`<option value="${k}" ${state.sort===k?'selected':''}>${v}</option>`).join('')}</select></div>
        ${state.sort==='vph'?'<p class="tm-help"><b>VPH</b>는 최근 관측 구간에서 한 시간에 평균 몇 회 늘었는지 보여줍니다. 2시간에 1,000회 늘면 VPH는 500입니다. 계산 대기 영상은 맨 아래에 표시됩니다.</p>':''}
        ${state.sort==='multiple'?'<p>같은 채널에서 게시 후 비슷한 시간이 지났을 때의 조회수를 비교합니다. 비교 가능한 다른 쇼츠가 3편 이상이어야 배수가 표시됩니다.</p>':''}
        ${n===4||state.scope==='saved'?'<p>즐겨찾기한 영상과 추적 중인 채널을 모았습니다. 관심 알림은 그중 현재 투입적기인 영상만 보여줍니다.</p>':''}
        ${state.scope==='shop'?'<p>영상 제목의 제품 관련 표현으로 분류합니다. 실제 유튜브 상품 태그 유무는 확인되지 않습니다.</p>':''}
        ${rows.length?`<div class="tm-columns"><span>영상 · 누적 조회수</span><span>평균 VPH</span><span>구간별 VPH</span><span>비슷한 시점 대비</span><span>판정 · 관측 시각</span><span>도구</span></div>
        ${rows.slice(0,state.take).map(row).join('')}${rows.length>state.take?'<button class="chip more" onclick="timingHub.more()">15편 더 보기</button>':''}`:`<div class="tm-empty"><h3>${n===4?'관심 영상 중 투입적기인 영상이 없습니다.':'현재 조건에 맞는 영상이 없습니다.'}</h3><p>쇼츠 형식과 관측 기록이 확인되면 결과가 달라질 수 있습니다.</p><button class="mini" onclick="timingHub.reset()">전체 쇼츠 보기</button></div>`}
      </div>`}
      <details class="tm-method"><summary>숏파 계산 기준과 미표시 사유</summary>
      <p>VPH는 두 관측 사이 조회수 변화량을 실제 경과 시간으로 나눈 숏파 계산값입니다. 30분~3시간 중 1시간에 가까운 간격을 우선합니다. 관측 간격이 3시간을 넘으면 최대 12시간까지 구간 평균으로 표시합니다. 6시간 넘게 갱신되지 않았거나 조회수가 하향 정정된 구간은 현재 VPH에서 제외합니다. 추세는 마지막 관측 기준 24시간 내 연속 3구간 이상을 비교합니다. 단기와 장기 구간은 분리하고, 가장 긴 간격이 가장 짧은 간격의 2배를 넘으면 비교를 중단합니다. 시각은 한국 기준입니다.</p>
      <p>막대는 최근 최대 24개 관측 구간입니다. 막대 간격은 동일하고 실제 경과 시간은 다를 수 있습니다. 초록은 최근 24시간의 연속 관측 최고치, 보라는 마지막 구간입니다. 최신 추세는 비교 가능한 연속 3구간 이상에서만 판독합니다.</p>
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
    for(const {a,v,shop} of rows)lines.push([v.last,link(a),a.t,a.c,a.pub||NA,a.v,a.likes,a.comments,f(v.engagement),f(v.vph),v.vph==null?NA:f(v.intervalHours*60),v.trend,f(v.peak),v.sampleN,f(v.avg),f(v.multiple),shop?.category,v.flag,v.reason,v.lastChange?.start,v.lastChange?.delta,v.longWindow?.start,f(v.longWindow?.vph),v.matched.length,f(v.ageAvg),f(v.ageMultiple)])
    const blob=new Blob([lines.map(line=>line.map(csvCell).join(',')).join('\r\n')+'\r\n'],{type:'text/csv;charset=utf-8'})
    const anchor=document.createElement('a');anchor.href=URL.createObjectURL(blob)
    anchor.download='shortpa_timing_'+new Date(serverNow()*1000+32400000).toISOString().slice(0,10)+'.csv'
    anchor.click();setTimeout(()=>URL.revokeObjectURL(anchor.href),30000)
  }
  return {ingest,clear,nav,headline,detail,view,exportRows,demo,
    open(tab){clear();state.tab=tab;go(11)},tab(tab){update({tab})},sort(sort){update({sort})},
    scope(scope){update({scope,tab:state.tab===8?8:0})},
    find(){update({query:$('tm-word').value.trim().slice(0,80)})},
    reset(){clear();render()},more(){state.take+=15;render()},
    keyword(i){const word=document.querySelectorAll('.tm-panel tbody tr td:first-child button')[i]?.textContent;if(word)update({tab:0,query:word})}
  }
})();
