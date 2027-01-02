// Member-only workspace. Scope preferences and derived values to the latest render.
const SPStudio = (() => {
  const tabs=['내 채널','급상승 레이더','쇼핑 쇼츠','관심 알림']
  let tab=0,take=10,category='',term='',editing=false
  let shelf='',excludeNote=''
  const excluded=new Set()
  const reset=()=>{tab=0;take=10;term=category=shelf=excludeNote='';excluded.clear();editing=false;visible=[]}
  function open(n=0){reset();tab=n;go(12)}
  const int=n=>Math.round(n).toLocaleString('ko-KR')
  const dec=n=>n.toLocaleString('ko-KR',{maximumFractionDigits:1})
  const plus=n=>n==null?'기록 대기':(n>0?'+':'')+int(n)+'회'
  const dateKey=t=>new Date(t+9*3600000).toISOString().slice(0,10)
  const title=a=>esc(a.t)
  const empty=msg=>`<p class="st-none">${msg}</p>`
  const boxes=arr=>`<div class="st-fig">${arr.map(([tag,val,caption])=>`<div><span>${tag}</span><strong>${val}</strong><small>${caption}</small></div>`).join('')}</div>`
  function nav(){
    return `<button class="${page===12?'on':''}" ${page===12?'aria-current="page"':''} onclick="SPStudio.open()">${icon(4)}크리에이터 센터</button>`
  }
  function slotReport(entries){
    // Count each video once. A posting-hour comparison needs similar first-day readings.
    const slots=Array.from({length:6},(_,i)=>({label:`${String(i*4).padStart(2,'0')}–${String(i*4+4).padStart(2,'0')}시`,views:[],dates:new Set()}))
    for(const {a,v} of entries){
      const pub=Date.parse(a.pub)
      if(!Number.isFinite(pub))continue
      const target=pub+864e5, dist=p=>Math.abs(p.time-target)
      const best=v.observations.filter(p=>dist(p)<=72e5).sort((a,b)=>dist(a)-dist(b))[0]
      if(!best)continue
      const s=slots[Math.floor(new Date(pub+324e5).getUTCHours()/4)]
      s.views.push(best.views);s.dates.add(dateKey(pub))
    }
    for(const s of slots){
      const vs=s.views.sort((a,b)=>a-b), i=Math.floor(vs.length/2)
      s.mid=s.dates.size>=3?(vs[i]+vs[Math.floor((vs.length-1)/2)])/2:null
    }
    const valid=slots.filter(s=>s.mid!=null).sort((a,b)=>b.mid-a.mid)
    const best=valid.length>=2&&valid[0].mid>valid[1].mid?valid[0]:null
    return {slots,best}
  }
  function slotsCard(rows){
    const {slots,best}=slotReport(rows), peak=Math.max(1,...slots.map(s=>s.mid||0))
    return `<section class="st-panel"><div class="st-line"><h2>업로드 시간대</h2><small>한국 시간 · 첫날 조회수 중앙값</small></div>
     <p>${best?`<b>${best.label}</b>에 올린 ${best.views.length}편이 가장 높았어요. 다음 영상에서 이 시간대를 시험해 보세요.`:'비교할 수 있는 시간대가 부족하거나 차이가 없어요. 추천은 보류합니다.'}</p>
     <div class="st-bars">${slots.map(s=>`<div class="${s===best?'win':''}"><b>${s.mid!=null?num(Math.round(s.mid)):'—'}</b><div><i style="height:${100*(s.mid||0)/peak}%"></i></div><span>${s.label}</span><small>${s.views.length}편</small></div>`).join('')}</div>
     <small>게시 22~26시간 후의 기록만 사용해요. 서로 다른 3일 이상 게시한 시간대가 두 곳 이상이어야 비교해요. 같은 성과를 보장하지 않아요.</small></section>`
  }
  function line({a,v,growth},tag='',right=''){
    return `<div class="st-row"><button type="button" onclick="analyze(${a.i})"><strong>${title(a)}</strong><small>${esc(a.c)} · ${num(a.v)}회 ${tag?' · '+tag:''}</small></button>
      <div>${right||`<b>${plus(growth.day?.delta)}</b><small>${growth.day?dec(growth.day.hours)+'시간 동안':'24시간 변화'}</small>`}</div>
      <button class="mini" onclick="analyze(${a.i})">분석</button><button class="mini" onclick="SPStudio.draft(${a.i})">기획</button></div>`
  }
  const recent=(x,y)=>(Date.parse(y.a.pub)||0)-(Date.parse(x.a.pub)||0)
  function personal(entries){
    const channel=model.creator_channel
    const bind=`<form class="st-bind" onsubmit="event.preventDefault();SPStudio.bind()">
      <label for="studio-channel">분석할 유튜브 채널</label>
      <div><input id="studio-channel" autocomplete="off" required maxlength="512" placeholder="채널 주소 또는 @핸들"><button class="act">${channel?'변경':'등록'}</button></div>
      <small>공개된 채널 지표만 비교합니다. 채널 소유 인증이나 유튜브 계정 연결은 필요 없어요.</small>
      ${!model.api?'<small>채널 주소를 조회할 수 없을 때는 이미 수집된 채널 ID를 입력하거나 영상 분석창에서 내 채널로 등록하세요.</small>':''}</form>`
    if(!channel)return `<div class="st-panel"><h2>내 채널에서 잘된 쇼츠를 확인하세요</h2><p>채널을 등록하면 최근 조회수 변화와 다음 영상을 올려 볼 시간대를 비교해 드려요.</p>${bind}</div>`
    const own=entries.filter(x=>observedChannel(x.a)===channel.cid).sort(recent)
    const measured=own.filter(x=>x.growth.day).sort((x,y)=>y.growth.day.delta-x.growth.day.delta)
    const latest=own[0], best=measured[0], sum=measured.reduce((s,x)=>s+x.growth.day.delta,0)
    const heading=`<div class="st-line st-name"><h2>${esc(channel.title)}</h2>
      <button class="mini" onclick="SPStudio.edit()">${editing?'닫기':'채널 설정'}</button></div>${editing?`<div class="st-panel">${bind}<button class="mini" onclick="SPStudio.unbind()">채널 등록 해제</button></div>`:''}`
    if(!own.length)return heading+empty('이 채널에서 확인된 쇼츠가 아직 없어요. 쇼츠 타이밍에서 공개 주소를 분석하거나 다음 수집을 기다려 주세요.')
    const gain=latest.v.ageMultiple
    const next=own.find(x=>x.v.flag==='투입적기')
    return heading+boxes([
      ['최근 24시간 변화',measured.length?plus(sum):'기록 대기',`수집 ${own.length}편 중 ${measured.length}편 · 22~26시간 간격`],
      ['가장 최근 쇼츠',num(latest.a.v)+'회',gain!=null?`비슷한 시점 ${latest.v.matched.length}편 평균의 ${dec(gain)}배`:'비슷한 시점의 비교 기록 부족'],
      ['하루 증가 1위',best&&best.growth.day.delta>0?plus(best.growth.day.delta):'상승 기록 없음',best&&best.growth.day.delta>0?title(best.a):'수집한 쇼츠 기준']
    ])+`<div class="st-split">${slotsCard(own)}<section class="st-panel st-tip"><small>다음 영상 제안</small>
     <h2>${next?.v.provisional?'잠정 후보예요. 다음 관측을 확인하세요':next?'후속편을 준비해 보세요':'후속편 추천은 보류 중이에요'}</h2>
     <p>${next?title(next.a):'최근 쇼츠의 상승세와 반응을 먼저 확인하세요. 24시간 추적을 켜 두면 다음 판단에 필요한 기록을 모을 수 있어요.'}</p>
     ${next?`<p>${esc(next.v.reason)}</p>`:''}<button class="act" onclick="analyze(${(next||latest).a.i})">${next?'추천 근거 확인':'최근 영상 분석'} ${icon(12)}</button></section></div>
     <section class="st-panel"><div class="st-line"><h2>최근 쇼츠</h2><small>게시일순 · 오른쪽은 하루 동안의 변화</small></div>
     ${own.slice(0,take).map(x=>line(x,esc(dateMark(x.a.pub)))).join('')}${more(own.length)}</section>`
  }
  const more=n=>n>take?`<button class="mini st-next" onclick="SPStudio.more()">더 보기 · ${take}/${n}</button>`:''
  const clean=s=>String(s??'').normalize('NFKC').toLowerCase().replace(/\s+/g,'')
  function filters(labels){
    return `<form class="st-controls" onsubmit="event.preventDefault();SPStudio.find()">
      <input id="st-find" value="${esc(term)}" maxlength="60" placeholder="제목, 채널, 키워드" aria-label="결과에서 찾기"><button class="mini">검색</button>
      <button type="button" class="mini" onclick="SPStudio.open(${tab})">초기화</button></form>
      <div class="st-controls">${['',...labels].map((t,i)=>`<button class="st-chip" aria-pressed="${category===t}" onclick="SPStudio.filter(this)" data-topic="${esc(t)}">${esc(t||'전체')}</button>`).join('')}</div>`
  }
  const matches=x=>!term||clean(x.a.text).includes(clean(term))
  function radar(entries){
    const hits=[]
    for(const x of entries){
      const signal=SPSignals.radar(x.a,x.v)
      if(signal)hits.push({...x,signal,topic:x.shop?.category||'일반'})
    }
    hits.sort((a,b)=>b.signal.ratio-a.signal.ratio||b.signal.current-a.signal.current)
    const labels=Array.from(new Set(hits.map(x=>x.topic)))
    const list=hits.filter(x=>matches(x)&&(!category||x.topic===category))
    return `<section class="st-panel"><div class="st-line"><h2>급상승 레이더 · ${list.length}편</h2><small>직전 대비 조회 속도 배수순</small></div>
     <p>구독자 1만 명 이하 채널의 100만 조회 미만 쇼츠 중 최근 3구간의 속도가 연속으로 오른 영상을 골랐어요.</p>
     ${filters(labels)}
     <details class="st-why"><summary>어떤 영상을 골랐나요?</summary>최근 6시간 내에 관측한 쇼츠에서 길이가 비슷한 30분~3시간 구간 3개를 비교합니다. 직전 시간당 50회 이상, 최근 시간당 100회 이상에 직전의 1.5배 이상이어야 합니다. 실제 성장 신호이며 미래 조회수 예측은 아닙니다.</details>
     ${list.length?list.slice(0,take).map(({a,v,signal:s,topic})=>line({a,v},esc(topic)+' · 구독자 '+num(a.sub)+'명',
     `<b>${dec(s.ratio)}배${SPSignals.score(a,v).total==null?'':' · '+SPSignals.score(a,v).total+'점'}</b><small>시간당 ${int(s.before)} → ${int(s.previous)} → ${int(s.current)}회</small>`)).join(''):empty('조건에 맞는 상승 신호가 없어요. 필터를 초기화하거나 다음 관측을 기다려 주세요.')}${more(list.length)}</section>`
  }
  function points(a,v){
    const s=SPSignals.score(a,v)
    if(s.total==null)return `<details class="st-score"><summary>숏파 스코어 <b>자료 부족</b></summary><p>${esc(s.reason)}</p></details>`
    return `<details class="st-score"><summary>숏파 스코어 <b>${s.total} / 100 · 최근 속도 ${esc(v.trend==='미표시'?'확인 중':v.trend)}</b></summary>
      ${s.parts.map(p=>`<div><span>${esc(p.name)}</span><meter min="0" max="${p.max}" value="${p.points}"></meter><b>${p.points}/${p.max}</b></div>`).join('')}
      <p>종합 등급은 ‘${s.label}’입니다. 영상의 종합 반응을 비교하는 숏파 자체 기준이에요. 후속편 추천과 별개이며 상승세가 꺾여도 누적 성과가 높을 수 있어요.</p>
      <p>각 항목의 만점 기준은 시간당 조회수 1천 회, 구독자 수의 10배, 비슷한 게시 시점의 채널 평균 3배, 참여율 5%예요. 지속성은 최근 시간당 10회 이상이면서 두 구간 연속 상승하면 8점, 두 번 모두 10% 이상 상승하면 15점이에요.</p></details>`
  }
  function excludeLinks(clear=false){
    if(!auth||tab!==2)return
    if(clear){excluded.clear();excludeNote=''}
    else{
      const ids=$('st-exclude').value.slice(0,100000).split(/[\s,"<>]+/).map(urlReport.idFrom).filter(Boolean)
      for(const id of ids)excluded.add(id)
      excludeNote=ids.length?'':'유효한 유튜브 영상 주소가 없어요.'
    }
    take=10;render()
  }
  function shopping(entries){
    const sections=['연예인템','관심 쇼핑채널','생활용품','뷰티','주방','전자제품','패션','식품','추천·쇼핑']
    const stats=new Map(),items=[],sources=new Set(),byId=new Map(entries.map(x=>[x.a.id,x]))
    const now=serverNow()*1000
    const newer=a=>{const age=now-Date.parse(a.pub);return age>=0&&age<=14*864e5}
    // Only the collected catalog can establish the source, never a member's search term.
    for(const a of data)if(a.k==='관심 쇼핑채널')sources.add(a.id)
    const pending=new Map()
    for(const rows of [data,liveRows])for(const a of rows){
      if(byId.has(a.id)||!/^[\w-]{11}$/.test(a.id)||!Number.isSafeInteger(a.v)||a.v<0||
         !['','unknown'].includes(a.kind)||['regular','live'].includes(model.video_formats?.[a.id]?.[1])||
         !(a.d>0&&a.d<=180)||!newer(a))continue
      if(!pending.has(a.id)||pending.get(a.id).last<a.last)pending.set(a.id,a)
    }
    for(const a of pending.values())byId.set(a.id,{a,shop:SPRelated.shopping(a),growth:{}})
    let hidden=0
    for(const x of byId.values()){
      const tracked=sources.has(x.a.id),confirmed=isShort(x.a)
      if(!x.shop&&(!tracked||!newer(x.a)))continue
      const {category:cat,matched:item}=x.shop||{}
      const kitchen=/에어프라이어|프라이팬|후라이팬|냄비|텀블러|찜기|밀폐용기|식기세척기|커피머신|믹서기|전자레인지|주방세제|수세미/
      const group=cat==='생활'?(kitchen.test(item)?'주방':'생활용품'):cat==='디지털'?'전자제품':cat
      if(confirmed&&item){
        const cid=observedChannel(x.a)
        if(!stats.has(item))stats.set(item,{ids:new Set(),videos:0})
        const s=stats.get(item)
        s.videos++
        if(/^UC[\w-]{22}$/.test(cid))s.ids.add(cid)
      }
      const ranked=confirmed&&!!item&&x.growth.day?.delta>0
      if(!ranked&&!newer(x.a))continue
      const people=SPRelated.peopleFor(x.a)
      const celeb=people.length>0||/연예인|아이돌|여배우|배우(?!는|다|기|고|며|자|면|러)|셀럽|가수(?!분해)/.test(x.a.t)
      if(category&&!(category==='연예인템'?celeb&&item:category==='관심 쇼핑채널'?tracked:category===group))continue
      if(!matches(x)&&!clean(people.join(' ')).includes(clean(term)))continue
      if(excluded.has(x.a.id)){hidden++;continue}
      items.push({...x,item,group,celeb,people,tracked,confirmed,ranked})
    }
    const ranked=items.filter(x=>x.ranked).sort((a,b)=>b.growth.day.delta-a.growth.day.delta||b.a.v-a.a.v).slice(0,100)
    const watching=items.filter(x=>!x.ranked).sort(recent)
    const showRank=shelf?shelf==='rank':!watching.length&&!!ranked.length
    const labels=x=>[x.item?x.group+' · '+x.item:'상품 확인 필요',x.people.length?x.people.join(' · '):x.celeb?'연예인 언급':'',x.tracked?'관심 쇼핑채널':''].filter(Boolean).join(' · ')
    const head=`<section class="st-panel"><div class="st-line"><h2>쇼핑 소재 찾기</h2><small>원본에서 출연자 발화와 상품을 확인하세요.</small></div>
      ${filters(sections)}
      <details class="st-why" ${excludeNote?'open':''}><summary>이미 사용한 영상 제외${excluded.size?' · 주소 '+excluded.size+'개 중 현재 결과 '+hidden+'편 제외':''}</summary>
        <p>두 채널의 영상 주소를 함께 붙여 넣으세요. 이 화면에서만 영상 ID를 대조하며, 초기화하거나 다른 메뉴로 이동하면 지워집니다.</p>
        <div class="st-controls"><textarea id="st-exclude" aria-label="사용한 유튜브 영상 주소" maxlength="100000" rows="3" style="width:100%;padding:10px;border:1px solid #ccc8df;border-radius:10px" placeholder="유튜브 영상 URL을 한 줄에 하나씩 입력하세요"></textarea></div>
        <div class="st-controls"><button class="mini" onclick="SPStudio.excludeLinks()">목록에 추가</button><button class="mini" onclick="SPStudio.excludeLinks(true)">제외 해제</button><span role="status">${excludeNote}</span></div>
      </details>
      <div class="st-controls" role="group" aria-label="쇼핑 소재 보기">
        <button class="st-chip" aria-pressed="${!showRank}" onclick="SPStudio.shelf('watch')">관찰 중 · ${watching.length}편</button>
        <button class="st-chip" aria-pressed="${showRank}" onclick="SPStudio.shelf('rank')">24시간 상승 TOP 100 · ${ranked.length}편</button>
      </div>`
    if(!showRank)return head+`<div class="st-line"><b>최근 14일 신작</b><small>최신 게시순 · 한국 시간</small></div>
      <p>제목에 상품 단서가 있거나 관심 쇼핑채널에서 찾은 영상이에요. 상승 순위에 오른 영상은 여기서 빠집니다.</p>
      ${watching.length?watching.slice(0,take).map(x=>{
        const {a}=x
        const status=!x.confirmed?'쇼츠 형식 확인 중':!x.item?'상품 미확인':x.growth.day?'증가 없음':'하루 비교 대기'
        const stamp=esc(a.last.slice(5,16).replace('-','.'))
        return `<div class="st-row"><button type="button" onclick="analyze(${a.i})"><strong>${title(a)}</strong>
          <small>${esc(a.c)} · ${dateMark(a.pub)} 게시 · ${esc(labels(x))}</small></button>
          <div><b>${num(a.v)}회</b><small>${stamp} 관측 · ${status}</small></div>
          <a class="mini" href="${esc(link(a))}" target="_blank" rel="noopener">원본 ↗</a>
          <button class="mini" onclick="analyze(${a.i})">분석</button></div>`
      }).join(''):empty('조건에 맞는 신작이 없어요. 검색 조건이나 24시간 상승 목록을 확인해 보세요.')}${more(watching.length)}</section>`
    const leader=ranked[0], counts=new Map()
    for(const x of ranked)counts.set(x.item,(counts.get(x.item)||0)+1)
    const hot=[...counts.entries()].sort((a,b)=>b[1]-a[1])[0]
    const setup=leader?`<div class="st-highlight"><div><small>1위 소재로 만드는 촬영 예시</small><h2>${esc(leader.item)} · ${leader.a.d}초 영상</h2>
      <p>첫 3초에 “${esc(leader.item)}, 쓸 때와 안 쓸 때 얼마나 다를까요?”를 던지고 같은 조건에서 비교한 뒤 차이가 보이는 장면으로 마무리해 보세요.</p></div>
      <button class="act" onclick="SPStudio.draft(${leader.a.i})">30초 기획서</button></div>`:''
    return head+`<div class="st-line"><h2>쇼핑 쇼츠 TOP 100</h2><small>24시간 증가량순 · ${ranked.length}편</small></div>
      ${setup}
      <div class="st-line"><b>${hot?`자주 등장한 소재 · ${esc(hot[0])} ${hot[1]}편`:'집계한 소재 없음'}</b></div>
      <details class="st-why"><summary>어떻게 순위를 매기나요?</summary>최근 6시간 안에 관측한 쇼츠 중 22~26시간 전보다 조회수가 증가한 영상만 비교해요. 연예인템은 제목에서 이름이나 직업과 상품 단서를 함께 찾은 후보예요. 같은 소재의 채널 수는 전체 수집 쇼츠에서 확인한 채널 ID 기준이에요.</details>
      ${ranked.length?ranked.slice(0,take).map((x,i)=>{
        const s=stats.get(x.item)
        return line(x,esc(labels(x))+' · 같은 소재 '+s.videos+'편 / '+(s.ids.size?s.ids.size+'개 채널 확인':'채널 미확인'),
          `<b>${i+1}위 · ${plus(x.growth.day.delta)}</b><small>${dec(x.growth.day.hours)}시간 동안</small>`)
      }).join(''):empty('이 조건에 맞는 하루 상승 기록이 없어요. 다른 소재를 골라 보세요.')}${more(ranked.length)}</section>`
  }
  function signals(entries){
    const seen=new Set(model.news_read||[]), keys=mem.k.map(clean).filter(Boolean)
    const items=[], now=serverNow()*1000
    for(const x of entries){
      const {a,v,growth}=x, cid=observedChannel(a)
      const channel=!!cid&&(Object.hasOwn(model.watched||{},cid)||model.watch_ids?.[a.c]===cid||model.creator_channel?.cid===cid)
      const phrase=keys.find(k=>clean(a.t).includes(k))
      const saved=mem.v.includes(a.id)
      if(!channel&&!phrase&&!saved)continue
      const clues=[], tokens=[]
      function add(tag,msg,id){
        clues.push({tag,msg})
        tokens.push(a.id+':'+id)
      }
      const date=a.last.slice(0,10).replaceAll('-','')
      const pub=Date.parse(a.pub)
      if(channel&&pub<=now&&pub>=now-7*864e5)add('새 영상','새 영상 · '+dateMark(a.pub),'new')
      if(channel||saved){
        for(const threshold of [100000,500000,1000000]){
          const crossed=v.observations.some((p,i,ps)=>i>0&&p.time>=now-7*864e5&&p.time<=now&&p.time-ps[i-1].time<=26*36e5&&ps[i-1].views<threshold&&p.views>=threshold)
          if(crossed&&a.v>=threshold)add('조회수 돌파',threshold/10000+'만 돌파','m'+threshold/10000)
        }
      }
      const rising=SPSignals.radar(a,v)
      const hot=growth.day?.delta>=(model.spike_threshold||10000)
      if(hot&&(channel||saved))add('급상승','하루 '+plus(growth.day.delta),date)
      if(rising&&(channel||saved))add('급상승','속도 '+dec(rising.ratio)+'배','r'+date)
      if(phrase&&(hot||rising))add('키워드','키워드 상승 · '+phrase,'k'+date)
      if((channel||saved)&&v.flag==='투입적기')add('후속편',v.provisional?'후속편 잠정 후보':'후속편 추천','f'+date)
      if(tokens.length)items.push({x,clues,tokens,unread:tokens.filter(t=>!seen.has(t))})
    }
    return items.sort((a,b)=>Number(!!b.unread.length)-Number(!!a.unread.length)||b.x.a.last.localeCompare(a.x.a.last)||recent(a.x,b.x))
  }
  let visible=[]
  function alerts(entries){
    const list=signals(entries)
    const filtered=list.filter(n=>!category||(category==='안 읽음'?n.unread.length:n.clues.some(c=>c.tag===category)))
    visible=filtered.slice(0,take)
    const count=list.filter(n=>n.unread.length).length
    return `<section class="st-panel"><div class="st-line"><h2>관심 알림 · 안 읽음 ${count}편</h2><button class="mini" onclick="SPStudio.read()" ${visible.some(n=>n.unread.length)?'':'disabled'}>화면에 보이는 알림 읽음</button></div>
      <p>내 채널과 저장한 채널·영상·키워드의 소식을 이곳에서 확인하세요. 새 게시물과 조회수 돌파는 최근 7일, 급상승과 후속편은 최근 관측 기준이에요.</p>
      <div class="st-controls">${['','안 읽음','새 영상','조회수 돌파','급상승','후속편','키워드'].map(t=>`<button class="st-chip" aria-pressed="${category===t}" onclick="SPStudio.filter(this)" data-topic="${t}">${t||'전체'}</button>`).join('')}</div>
      ${visible.length?visible.map(({x,clues,unread},i)=>line(x,clues.map(c=>esc(c.msg)).join(' · '),
        unread.length?`<button class="mini" onclick="SPStudio.read(${i})">읽음 표시</button>`:'<small>읽음</small>')).join(''):empty('새로운 소식이 없어요. 채널이나 관심 키워드를 저장해 보세요.')}${more(filtered.length)}
      <small>확인 시각 기준으로 조회수 10만·50만·100만을 넘긴 두 기록 사이가 26시간 이하일 때만 돌파로 표시합니다. 기기 알림은 발송하지 않아요.</small></section>`
  }
  // Mock-only writing provider. No API key, network, or account data in a brief.
  function brief(a,x){
    const base=makePlan(a), item=SPRelated.shopping(a)
    const topic=item?.matched||base.focus, v=x?.v, evidence=[]
    if(v?.ageMultiple!=null)evidence.push(`같은 채널 쇼츠 ${v.matched.length}편의 비슷한 시점 평균 대비 ${dec(v.ageMultiple)}배`)
    if(x?.growth.day)evidence.push(`${dec(x.growth.day.hours)}시간 동안 ${plus(x.growth.day.delta)}`)
    if(v?.vph!=null)evidence.push(`최근 시간당 ${dec(v.vph)}회`)
    if(v?.engagement!=null)evidence.push(`좋아요와 댓글의 합이 조회수의 ${dec(v.engagement)}%`)
    return {topic,base,item,evidence,source:link(a)}
  }
  function localDraft({topic:t,item,base:p}){
    const titles=item?[t+' 두 가지, 이름을 가리면 뭘 고를까?',t+' 처음 쓸 때 먼저 볼 한 가지',t+' 눈으로 보고 고르는 30초']:planTitles(p,0).map(s=>s.replaceAll('20초','30초'))
    titles.push(t+' 차이가 가장 잘 보이는 한 장면',t+' 첫인상과 마지막 선택이 같을까?')
    const hooks=[item?`${t}, 둘 중 어느 쪽을 고르시겠어요?`:p.hook,'딱 한 곳만 달라요. 보이세요?',`${t}, 마지막 장면부터 볼까요?`]
    const beats=item?[
      ['A와 B의 결과를 나란히 보여 주고 제품명은 가려요.',hooks[0]],
      ['조건을 맞춘 두 장면을 보여 주세요.','같은 조건에서 한 가지만 바꿔 봤어요.'],
      ['A와 B를 차례로 직접 사용하는 손동작을 보여 주세요.',`먼저 A, 이어서 B예요. ${t} 쓸 때 이 부분을 살펴보세요.`],
      ['화면을 멈추고 관찰한 차이나 차이가 없던 점을 표시해요.','처음 선택한 쪽과 지금 고른 쪽이 같나요?'],
      ['제품명을 공개한 뒤 처음 구도로 돌아가요.','다시 한 번 나란히 볼게요.']
    ]:[
      [p.scenes[0].body,hooks[0]],
      ['직접 촬영한 시작 장면을 넓게 보여 주세요.',`${t}, 처음엔 이랬어요.`],
      [p.scenes[1].body,'다음 장면에서 달라지는 곳을 찾아보세요.'],
      [p.scenes[2].body,'바로 이 순간이에요. 눈에 들어왔나요?'],
      [p.ending,'처음부터 다시 보면 어떨까요?']
    ]
    const times=['0–3초','3–8초','8–18초','18–26초','26–30초']
    const scenes=beats.map(([shot,line],i)=>({time:times[i],shot,line}))
    const tags=[t,item?.category||p.theme,...(item?['제품비교','제품리뷰','사용후기','생활아이템','선택기준']:['장면비교','포인트찾기','비하인드','직접촬영','한장면']),'30초','쇼츠','Shorts','영상기획','클로즈업','숏폼']
    return {titles,hooks,scenes,tags:[...new Set(tags.map(s=>s.replace(/[^\p{L}\p{N}_]/gu,'')).filter(Boolean))].slice(0,10).map(s=>'#'+s)}
  }
  function draft(i,provider=localDraft){
    if(!auth||!all[i])return
    const a=all[i], info=brief(a,timingHub.entries().find(x=>x.a.id===a.id))
    const {titles,hooks,scenes,tags}=provider(info)
    const evidence=info.evidence.length?info.evidence.join(' · '):'비교 기록이 아직 충분하지 않아요.'
    const guess=info.item?'결과를 나란히 보여주면 제품을 고르는 기준이 명확해지는지 시험해 보세요.':'첫 장면과 마지막 장면을 이어서 차이를 찾게 하는 구성을 시험해 보세요.'
    const lines=['숏파 · 30초 기획서','참고 영상  '+a.t,'출처  '+a.c+'  '+info.source,'','관측한 반응',evidence,'기획 가설',guess,'','제목 후보',...titles.map((s,i)=>`${i+1}. ${s}`),'','첫 3초 대사',...hooks,'','30초 대본',...scenes.map(s=>`${s.time}  ${s.shot}\n“${s.line}”`),'',tags.join(' ')]
    box.innerHTML=`${modalHead(a,'30초 기획서',17)}<div class="st-note">숏파가 수집한 공개 지표와 촬영 서식으로 만든 초안이에요. 외부 AI에는 전송하지 않아요.</div>
      <div id="idea">
      <div class="beat"><b>관측한 반응</b><div>${esc(evidence)}</div></div>
      <div class="beat"><b>기획 가설</b><div>${esc(guess)}<small>제목과 공개 지표만으로 인기의 원인을 확정할 수 없어요.</small></div></div>
      <div class="beat"><b>제목 5안</b><div>${titles.map((t,j)=>`<strong>${j+1}. ${esc(t)}</strong>`).join('')}</div></div>
      <div class="beat"><b>첫 3초</b><div>${hooks.map(t=>`<strong>“${esc(t)}”</strong>`).join('')}</div></div>
      ${scenes.map(s=>`<div class="beat"><b>${s.time}</b><div><strong>“${esc(s.line)}”</strong>${esc(s.shot)}</div></div>`).join('')}
      <div class="beat"><b>해시태그</b><div>${esc(tags.join(' '))}</div></div></div>
      <textarea id="editNote" rows="16" aria-label="기획서 편집" hidden>${esc(lines.join('\n'))}</textarea>
      <div class="copyStatus" id="copyStatus" role="status">촬영 후 확인한 내용에 맞게 대사를 다듬어 주세요.</div>
      <div class="planFoot"><button class="mini" onclick="plan(${i})">20초 노트</button><button class="mini" id="editBtn" onclick="editPlan()">편집</button><button class="act" onclick="copyPlan()">기획서 복사</button></div>`
    if(!box.open)box.showModal()
    box.scrollTop=0
  }
  function view(){
    if(!auth)return empty('로그인 후 이용권을 확인해 주세요.')
    const entries=timingHub.entries()
    return `<div class="studio">
      <div class="st-top"><div><small>SHORTPA &nbsp; / &nbsp; STUDIO</small><h1>크리에이터 센터</h1></div><button class="mini" onclick="send('refresh')">새로고침</button></div>
      <div class="st-tabs">${tabs.map((t,i)=>`<button aria-pressed="${i===tab}" onclick="SPStudio.open(${i})">${t}</button>`).join('')}</div>
      ${tab===1?radar(entries):tab===2?shopping(entries):tab===3?alerts(entries):personal(entries)}</div>`
  }
  return {draft,brief,localDraft,points,view,nav,open,reset,slotReport,more(){take+=10;render()},edit(){editing=!editing;render()},
    signals,read(i){
      if(!auth||page!==12||tab!==3)return
      const tokens=(i==null?visible:[visible[i]]).flatMap(n=>n?.unread||[]).slice(0,500)
      if(tokens.length)send('read_news',{tokens})
    },
    find(){term=$('st-find').value.trim().slice(0,60);take=10;render()},
    excludeLinks,shelf(value){shelf=value;take=10;render()},
    filter(el){category=el.dataset.topic;take=10;render()},
    bindKnown(i){
      const a=all[i], cid=a&&observedChannel(a)
      if(!auth||!/^UC[\w-]{22}$/.test(cid))return
      if(!model.creator_channel||confirm('기존 분석 채널을 '+a.c+' 채널로 변경할까요?'))send('channel_bind',{channel:cid})
    },
    bind(){const channel=$('studio-channel').value.trim();if(channel)send('channel_bind',{channel})},
    unbind(){if(confirm('내 채널 등록을 해제할까요? 즐겨찾기는 유지됩니다.'))send('channel_clear')}}
})();
