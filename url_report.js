// Only the canonical video ID is sent to the server. Drop tracking and playlist parameters.
const urlReport = (() => {
  let watching='', auto=false, remaining=0, next=0
  // Keep just the video ID in the open tab until sign-in succeeds.
  let stagedId=''
  function discard(){stagedId=''}
  function resume(){
    if(!auth||!stagedId)return
    const url='https://youtube.com/shorts/'+stagedId
    discard()
    if($('sp-url-field'))$('sp-url-field').value=url
    run(url)
  }
  function stage(value,submit=false){
    stagedId=idFrom(value)
    const note=$('sp-before-note')
    if(note)note.textContent=stagedId?'주소가 준비됐습니다. 로그인하면 바로 분석합니다.':
      submit?'공개 유튜브 쇼츠 주소를 확인해 주세요.':'주소를 먼저 넣고 로그인하면 자동으로 분석합니다.'
    if(stagedId&&submit)$('visitorId')?.focus()
    else if(submit)$('sp-before')?.focus()
  }
  function guestForm(){
    return `<section class="sp-before" aria-label="쇼츠 주소 분석">
      <div class="sp-before-title"><strong>쇼츠 주소 분석</strong><button onclick="timingHub.demo()">분석 예시 보기 ${icon(12)}</button></div>
      <form onsubmit="event.preventDefault();urlReport.stage($('sp-before').value,true)">
        <input id="sp-before" type="text" aria-label="유튜브 쇼츠 주소" placeholder="유튜브 쇼츠 주소를 붙여넣으세요" autocomplete="off" inputmode="url" maxlength="2048" value="${stagedId?'https://youtube.com/shorts/'+stagedId:''}" oninput="urlReport.stage(this.value)">
        <button class="act" type="submit">로그인 후 분석</button>
      </form>
      <small role="status" id="sp-before-note">${stagedId?'주소가 준비됐습니다. 로그인하면 바로 분석합니다.':'주소를 먼저 넣고 로그인하면 자동으로 분석합니다.'}</small>
      <div class="sp-before-tags"><span>채널 평균 대비</span><span>시간당 조회수</span><span>후속편 타이밍</span></div>
    </section>`
  }
  function stop(){watching='';auto=false;remaining=next=0}
  function result(id){
    if(auto&&(!box.open||$('channelSave')?.dataset?.vid!==id)){stop();return}
    if(!auto)remaining=3
    auto=false
    watching=id
    next=Date.now()+3600000
    open(id)
  }
  // Only refresh the submitted video while the report is in view.
  // No worker or API traffic is left behind after closing the report.
  box.addEventListener?.('close',stop)
  setInterval(()=>{
    if(!watching||auto||!remaining||document.hidden||pending||Date.now()<next)return
    if(!auth||!box.open||$('channelSave')?.dataset?.vid!==watching){stop();return}
    auto=true
    remaining--
    send('analyze_url',{vid:watching})
  },30000)
  function idFrom(text) {
    if(typeof text!=='string'||text.length>2048)return ''
    let raw=text.trim()
    if(!/^https?:\/\//i.test(raw))raw='https://'+raw
    try {
      const u=new URL(raw)
      if(u.username||u.password||u.port||!['http:','https:'].includes(u.protocol))return ''
      const host=u.hostname.toLowerCase()
      let id=''
      if(['youtu.be','www.youtu.be'].includes(host))id=u.pathname.slice(1).replace(/\/$/,'')
      else if(['youtube.com','www.youtube.com','m.youtube.com','music.youtube.com'].includes(host)){
        if(/^\/watch\/?$/.test(u.pathname))id=u.searchParams.get('v')
        else id=u.pathname.match(/^\/(?:shorts|embed)\/([\w-]{11})\/?$/)?.[1]
      }
      return id&&/^[\w-]{11}$/.test(id)?id:''
    }catch{return ''}
  }
  function form(){
    return `<form class="sp-url" onsubmit="event.preventDefault();urlReport.run($('sp-url-field').value)">
      <label for="sp-url-field">쇼츠 주소 분석</label>
      <input id="sp-url-field" aria-label="유튜브 쇼츠 주소" type="text" maxlength="2048" autocomplete="off" inputmode="url" placeholder="공개 쇼츠 주소를 붙여넣으세요" onpaste="urlReport.paste(event)">
      <button class="act" type="submit">비교 분석</button>
      <small>${model.api?'붙여넣으면 자동 분석합니다. 같은 주소는 10분간 결과를 재사용합니다.':'현재 수집된 쇼츠의 주소로 비교할 수 있습니다.'}
      ${page===11?'<button class="sp-see" type="button" onclick="timingHub.demo()">분석 예시 보기</button>':'<button class="sp-see" type="button" onclick="go(11)">쇼츠 타이밍 열기 →</button>'}</small>
    </form>`
  }
  function paste(event){
    const text=event.clipboardData?.getData('text/plain')||''
    const id=idFrom(text)
    if(!id)return
    event.preventDefault()
    event.target.value='https://youtube.com/shorts/'+id
    run(event.target.value)
  }
  function open(id){
    const a=all.filter(x=>x.id===id&&isShort(x)).sort((a,b)=>b.last.localeCompare(a.last))[0]
    if(a)analyze(a.i)
    else toast('수집된 쇼츠가 없습니다. 공개 상태와 주소를 확인해 주세요.')
  }
  function run(text){
    if(!requireMember())return
    const vid=idFrom(text)
    if(!vid)return toast('유튜브의 공개 쇼츠 주소를 입력해 주세요.')
    if(pending)return toast('처리 중인 요청이 있습니다. 잠시 후 다시 시도해 주세요.')
    if(!model.api)return open(vid)
    toast('조회수와 같은 채널의 다른 쇼츠를 비교하고 있어요…',0)
    send('analyze_url',{vid})
  }
  function compare(a,v,pool,calc){
    if(watching&&a.id!==watching)stop()
    const group=new Map(pool.map(b=>[b.id,b]))
    const peers=v.peerIds.map(id=>group.get(id)).filter(Boolean).sort((a,b)=>b.v-a.v)
    const fmt=n=>n==null?'미표시':n.toLocaleString('ko-KR',{maximumFractionDigits:1})
    const rank=1+peers.filter(p=>p.v>a.v).length
    const panel=peers.length?`<details><summary>같은 채널 비교 · ${peers.length+1}편 중 조회수 ${rank}위</summary>
      <p>최근 30일 안에 관측한 다른 쇼츠 최대 20편과 누적 조회수를 비교합니다. 게시 후 경과 시간은 영상마다 다릅니다.</p>
      <div class="tm-scroll"><table><thead><tr><th>비교 영상</th><th>경과일</th><th>조회수</th><th>평균 VPH</th></tr></thead>
      <tbody>${[a,...peers].map(b=>{const p=calc(b);return `<tr><td>${b===a?'<b>선택한 쇼츠</b>':'<button class="tm-keytitle" onclick="analyze('+b.i+')">'+titleFor(b)+'</button>'}</td><td>${fmt(p.ageHours==null?null:p.ageHours/24)}</td><td>${fmt(b.v)}</td><td>${fmt(p.vph)}</td></tr>`}).join('')}</tbody></table></div></details>`:''
    const follow={
      '초기신작-관찰':'게시 48시간까지는 첫 반응을 더 관찰하세요.',
      '폭주정점-보류':'같은 소재의 후속편은 미리 준비하고, 다음 관측에서 속도가 꺾이는지 확인하세요.',
      '투입적기':'이 소재로 후속편을 검토하세요. 원편에서 다루지 않은 질문이나 비교 장면을 첫 컷으로 써 보세요.',
      '저성과-후순위':'같은 소재를 반복하기 전에 첫 장면과 이탈 시점을 비교해 보세요.'
    }
    const check=v.vph==null?'관측 대기 · 30분 이상 간격으로 주소를 다시 분석하면 최근 조회수 변화를 비교할 수 있습니다. 관측 기록은 서버 재시작 시 사라질 수 있습니다.':'최근 관측만으로 후속편 시점을 정하기 어렵습니다.'
    const notice=watching===a.id&&remaining?`<p><small>이 분석창을 보고 있는 동안 1시간 간격으로 자동 관측합니다. 남은 관측 ${remaining}회</small></p>`:''
    return `${notice}${panel}<div class="sp-next"><b>후속편 타이밍</b><p>${follow[v.flag]||check}</p>
      ${v.vph==null&&follow[v.flag]?'<small>'+check+'</small>':''}
      <details><summary>내 영상이라면 YouTube 스튜디오에서 확인할 것</summary>
      <p>평소 비슷한 길이의 쇼츠와 비교해 보세요. 계속 시청한 비율이 낮다면 첫 화면을, 평균 조회율이 낮다면 시청 지속 시간 그래프에서 이탈이 큰 구간을 확인하세요. 이 수치는 공개 주소만으로 확인할 수 없습니다.</p></details></div>`
  }
  return {form,paste,run,open,compare,idFrom,stop,result,guestForm,stage,discard,resume,staged:()=>!!stagedId}
})();
