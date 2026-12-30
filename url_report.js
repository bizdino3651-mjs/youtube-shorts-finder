// Only the canonical video ID is sent to the server. Drop tracking and playlist parameters.
const urlReport = (() => {
  // The first hour resolves the start of a trend. Two subsequent hours
  // provide comparable intervals without spending five-minute calls forever.
  const schedule=[...Array(12).fill(5), ...Array(4).fill(30)]
  let watching='', auto=false, remaining=0, next=0, paused=false, inFlight=''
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
    if(note)note.textContent=stagedId?'가입하거나 로그인하면 이 쇼츠를 자동으로 분석합니다.':
      submit?'공개 유튜브 쇼츠 URL을 확인해 주세요.':''
    if(stagedId&&submit)access('register')
    else if(submit)$('sp-before')?.focus()
  }
  function guestForm(){
    return `<section class="sp-before" aria-labelledby="sp-before-heading">
      <div class="sp-before-title"><h2 id="sp-before-heading">쇼츠 타이밍 분석</h2><button type="button" onclick="timingHub.demo()">분석 예시 보기 ${icon(12)}</button></div>
      <form onsubmit="event.preventDefault();urlReport.stage($('sp-before').value,true)">
        <div class="sp-link-field">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m10 14 4-4m-6 1-2 2a4 4 0 1 0 5 6l3-3m2-3 2-2a4 4 0 1 0-5-6l-3 3"/></svg>
          <input id="sp-before" type="text" aria-label="유튜브 쇼츠 URL" aria-describedby="sp-before-note" placeholder="분석할 유튜브 쇼츠 URL을 입력하세요" autocomplete="off" inputmode="url" maxlength="2048" value="${stagedId?'https://youtube.com/shorts/'+stagedId:''}" oninput="urlReport.stage(this.value)">
        </div>
        <small role="status" id="sp-before-note">${stagedId?'가입하거나 로그인하면 이 쇼츠를 자동으로 분석합니다.':''}</small>
        <button class="act" type="submit" aria-haspopup="dialog" aria-controls="box" aria-describedby="sp-trial-info">로그인 후 분석 ${icon(12)}</button>
      </form>
      <small id="sp-trial-info">회원가입 화면이 열립니다 · 신규 가입 시 7일 무료</small>
      <div class="sp-before-tags">
        <span>${icon(4)}채널 성과 비교</span>${icon(12)}
        <span>${icon(3)}조회수 추세 분석</span>${icon(12)}
        <span><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 6.5V12l4 2"/></svg>업로드 타이밍</span>
      </div>
    </section>`
  }
  function stop(){
    watching='';paused=false;remaining=next=0
    // Ignore a delayed response after the member closed the watched video.
    if(!inFlight)auto=false
    if($('sp-watch'))$('sp-watch').textContent='자동 관측이 종료되었습니다.'
  }
  const minutes=()=>schedule[schedule.length-remaining]
  function watchLabel(){
    const wait=Math.max(0,Math.ceil((next-Date.now())/60000))
    const soon=wait?'다음 확인까지 약 '+wait+'분':'다음 확인 대기 중'
    const when=typeof clockSkew==='number'&&Number.isFinite(clockSkew)&&wait?
      '다음 관측 '+new Date(next+clockSkew+9*3600000).toISOString().slice(5,16).replace('T',' ')+' KST 예정 · 약 '+wait+'분 후':soon
    return when+' · 남은 관측 '+remaining+'회'
  }
  function watchPanel(){
    if(!watching||!remaining)return '자동 관측이 끝났어요.'
    const text=paused?'자동 관측 일시 정지':auto?'조회수 확인 중…':watchLabel()
    return `<small role="status">${text}</small><button type="button" class="mini" onclick="urlReport.toggle()" ${auto?'disabled':''}>${paused?'다시 시작':'일시 정지'}</button>`
  }
  function toggle(){
    if(auto||!watching||!remaining||!$('sp-watch'))return
    paused=!paused
    $('sp-watch').innerHTML=watchPanel()
  }
  function result(id){
    const previous=auto, scroll=box.scrollTop
    inFlight=''
    auto=false
    if(previous&&(!box.open||watching!==id||$('channelSave')?.dataset?.vid!==id)){stop();return}
    if(!previous){remaining=schedule.length;paused=false}
    watching=id
    next=remaining?Date.now()+60000*minutes():0
    open(id)
    if(previous)box.scrollTop=scroll
  }
  // Only refresh the submitted video while the report is in view.
  // Closing stops these reads. Opt-in 24h tracking runs separately on the server.
  box.addEventListener?.('close',stop)
  setInterval(()=>{
    if(!watching||auto||paused||!remaining||document.hidden||pending)return
    if(!auth||!box.open||$('channelSave')?.dataset?.vid!==watching){stop();return}
    if(Date.now()<next){
      const status=$('sp-watch')?.querySelector('small')
      if(status)status.textContent=watchLabel()
      return
    }
    auto=true
    inFlight=watching
    remaining--
    if($('sp-watch'))$('sp-watch').innerHTML=watchPanel()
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
      <label for="sp-url-field">쇼츠 타이밍 분석</label>
      <input id="sp-url-field" aria-label="쇼츠 타이밍 분석용 유튜브 쇼츠 URL" type="text" maxlength="2048" autocomplete="off" inputmode="url" placeholder="분석할 유튜브 쇼츠 URL을 입력하세요" onpaste="urlReport.paste(event)">
      <button class="act" type="submit">분석 시작하기</button>
      <small>${model.api?'붙여넣으면 분석합니다. 조회수는 5분, 같은 채널 비교 자료는 최대 1시간 재사용합니다.':'현재 수집된 쇼츠의 주소로 비교할 수 있습니다.'}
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
    auto=false;inFlight=''
    toast('조회수와 같은 채널의 다른 쇼츠를 비교하고 있어요…',0)
    send('analyze_url',{vid})
  }
  const activeJob=job=>job&&!['done','unavailable'].includes(job.status)
  const showTime=t=>new Date(t*1000+9*3600000).toISOString().slice(5,16).replace('T',' ')
  function coverage(job){
    if(!Number.isInteger(job?.captured))return ''
    const {captured,missed,remaining,unknown}=job
    const extra=unknown?' · 이전 기록 미확인 '+unknown+'회':''
    const reason={delayed:'조회가 지연됐습니다.',limited:'조회 한도에 도달했습니다.',unavailable:'공개 상태를 확인하세요.',missed:'예정된 확인을 놓쳤습니다.'}[job.last_status]
    return `<div class="sp-checks">
      <div><strong>수집 ${captured}/24회</strong><span>미수집 ${missed}회 · 남은 확인 ${remaining}회${extra}</span></div>
      <progress max="24" value="${captured}" aria-label="24시간 동안 수집한 횟수"></progress>
      ${reason||missed?'<small>'+(reason||'')+' 기록이 없는 시간은 추정하여 채우지 않습니다.</small>':''}
    </div>`
  }
  function background(a){
    if(!auth||!Array.isArray(model.watch24))return ''
    const job=model.watch24.find(x=>x.vid===a.id)
    if(!activeJob(job)&&(!model.api||model.analyzed_id!==a.id))return ''
    const on=activeJob(job)
    return `<section class="tm-overnight"><div class="tm-split"><b>${on?'24시간 추적 중':'창을 닫아도 24시간 추적'}</b>
      <button class="mini" type="button" onclick="send('${on?'watch24_stop':'watch24_start'}',{vid:$('channelSave').dataset.vid})">${on?'추적 중지':'24시간 추적 시작'}</button></div>
      <small>${on?'추적 종료 예정 '+showTime(job.until)+' KST · 쇼츠 타이밍에서 확인':'선택한 영상만 매시간 확인합니다. 최대 5편까지 등록할 수 있습니다.'}
      숏파 서버가 가동 중이고 조회 한도가 남아 있을 때만 수집합니다.</small>${coverage(job)}</section>`
  }
  function trackerList(){
    if(!auth||!model.watch24?.length)return ''
    const messages={waiting:'첫 관측 대기',ok:'추적 중',delayed:'확인 지연',limited:'한도 도달',done:'기간 종료',unavailable:'공개 상태 확인 필요'}
    const jobs=model.watch24.filter(j=>/^[\w-]{11}$/.test(j.vid))
    return `<section class="tm-overnight"><h3>24시간 추적 · ${jobs.filter(activeJob).length}편 진행 중</h3>
      ${jobs.map(job=>{
        const a=all.find(x=>x.id===job.vid),on=activeJob(job)
        return `<div class="tm-split"><div><button class="sp-see" type="button" onclick="urlReport.run('https://youtube.com/shorts/${job.vid}')">${a?titleFor(a):esc(job.vid)}</button>
          <small>${messages[job.status]||'상태 확인 중'}${job.checked?' · 마지막 관측 '+showTime(job.checked):''}${on?' · 다음 '+showTime(job.next_at):''} (KST)</small>${coverage(job)}</div>
          <button type="button" class="mini" onclick="send('watch24_stop',{vid:'${job.vid}'})">${on?'추적 중지':'목록에서 삭제'}</button></div>`
      }).join('')}</section>`
  }
  function compare(a,v,pool,calc){
    if(watching&&a.id!==watching)stop()
    const group=new Map(pool.map(b=>[b.id,b]))
    const peers=v.peerIds.map(id=>group.get(id)).filter(Boolean).sort((a,b)=>b.v-a.v)
    const fmt=n=>n==null?'미표시':n.toLocaleString('ko-KR',{maximumFractionDigits:1})
    const rank=1+peers.filter(p=>p.v>a.v).length
    const matched=v.matched
    const age=h=>h==null?'미표시':h<24?fmt(h)+'시간':fmt(h/24)+'일'
    const ageTitle=v.observedAgeHours==null?'게시 시각 미확인':'게시 후 '+age(v.observedAgeHours)+' 기준'
    const byAge=`<details><summary>비슷한 시점 비교 · ${ageTitle} · ${matched.length}편</summary>
      <p>같은 채널에서 게시 후 경과 시간이 ±20% 이내인 기록을 한 편당 하나씩 비교합니다. 최대 7일 차이까지 허용합니다. ${matched.length<3?'다른 쇼츠가 3편 미만이라 배수는 계산하지 않았습니다.':'다른 쇼츠의 평균은 '+fmt(v.ageAvg)+'회입니다.'}</p>
      ${matched.length?`<div class="tm-scroll"><table><thead><tr><th>비교 영상</th><th>게시 후</th><th>당시 조회수</th></tr></thead>
        <tbody><tr><td>선택한 쇼츠</td><td>${age(v.observedAgeHours)}</td><td>${fmt(a.v)}</td></tr>
        ${matched.map(p=>{const b=group.get(p.id);return `<tr><td>${b?'<button class="tm-keytitle" onclick="analyze('+b.i+')">'+titleFor(b)+'</button>':esc(p.id)}</td><td>${age(p.ageHours)}</td><td>${fmt(p.views)}</td></tr>`}).join('')}</tbody></table></div>`:''}</details>`
    const panel=peers.length?`<details><summary>누적 조회수 참고 · ${peers.length+1}편 중 조회수 ${rank}위</summary>
      <p>게시 후 경과 시간이 서로 달라 이 순위는 타이밍 판정에서 제외합니다. 배수는 비슷한 시점의 기록으로만 계산합니다.</p>
      <div class="tm-scroll"><table><thead><tr><th>비교 영상</th><th>경과일</th><th>조회수</th><th>평균 VPH</th></tr></thead>
      <tbody>${[a,...peers].map(b=>{const p=calc(b);return `<tr><td>${b===a?'<b>선택한 쇼츠</b>':'<button class="tm-keytitle" onclick="analyze('+b.i+')">'+titleFor(b)+'</button>'}</td><td>${fmt(p.observedAgeHours==null?null:p.observedAgeHours/24)}</td><td>${fmt(b.v)}</td><td>${fmt(p.vph)}</td></tr>`}).join('')}</tbody></table></div></details>`:''
    const notice=!model.api?'':watching===a.id&&remaining?
      `<div class="tm-split tm-next-read" id="sp-watch">${watchPanel()}</div>
      <small>분석창이 보일 때 첫 1시간은 5분, 이후 2시간은 30분 간격으로 확인해요. 창을 닫으면 빠른 관측만 멈춥니다.</small>`:
      `<div class="tm-split"><small>공개 조회수는 유튜브 집계에 따라 늦게 반영될 수 있어요.</small>
      <button class="mini" type="button" onclick="urlReport.run('https://youtube.com/shorts/'+$('channelSave').dataset.vid)">5분 추적 시작</button></div>`
    return `${notice}${background(a)}${byAge}${panel}<div class="sp-next">
      <details><summary>내 영상이라면 YouTube 스튜디오에서 확인할 것</summary>
      <p>평소 비슷한 길이의 쇼츠와 비교해 보세요. 계속 시청한 비율이 낮다면 첫 화면을, 평균 조회율이 낮다면 시청 지속 시간 그래프에서 이탈이 큰 구간을 확인하세요. 이 수치는 공개 주소만으로 확인할 수 없습니다.</p></details></div>`
  }
  return {form,paste,run,open,compare,idFrom,stop,result,toggle,guestForm,stage,discard,resume,trackerList,staged:()=>!!stagedId}
})();
