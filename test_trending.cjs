// Run from the repository root with node test_trending.cjs. No API key or account needed.

const fs=require('fs'), vm=require('vm'), assert=require('assert')
let h=fs.readFileSync("index.html","utf8")
let script=h.split('<script>')[1].split('</script>')[0].replace('/* DISCOVER */',()=>['discover.js','speed_core.js','related_tools.js','url_report.js','timing.js','signals.js','studio.js'].map(name=>fs.readFileSync(name,'utf8')).join('\n;\n'))
const els={},el=k=>els[k]??={innerHTML:'',classList:{remove(){}},showModal(){this.open=true},close(){this.open=false},querySelector(){},value:''}
const wnd={addEventListener(t,f){this[t]=f},postMessage(){},scrollTo(){}}
wnd.parent=wnd
const context={console,document:{getElementById:el,body:el('body'),addEventListener(){}},window:wnd,parent:wnd,location:{origin:'https://sample.local'},setTimeout(){},clearTimeout(){},setInterval(){}}
const runner=s=>vm.runInNewContext(s,context)
runner(script)
const rows=Array.from({length:50},(_,i)=>['a'+String(i).padStart(10,'0'),'영상','채널 '+i,120000+i,i*7,'2026-12-21 10:00:00','2026-12-19 11:01:00',10000,'테스트',300,'2026-12-16T00:00:00Z',25,3,'KR','A'])
let m={active:false,admin:false,nonce:'test',rows:rows.slice(0,12),saved:[],marks:{k:[],c:[]},latest:rows[0][5],count:50,api:false,configured:true}
function verifyTrending() {
  const fixtures = [], video_formats = {}
  // Vary views, collection date and growth independently. Higher-growth
  // non-Shorts would otherwise displace most of the first page.
  function fixture(title, duration, format, expected, growth) {
    const i = fixtures.length, row = rows[i].slice()
    row[1] = title
    row[3] = 100000 + ((i * 7) % 31)
    row[4] = duration
    const day = 2 + ((i * 11) % 23)
    const stamp = n => '2026-12-' + String(n).padStart(2, '0') + ' 10:00:00'
    row[5] = stamp(day)
    row[6] = stamp(day - 1)
    row[7] = row[3] - growth
    if (format) video_formats[row[0]] = format
    fixtures.push({row, expected, growth})
  }
  fixture('Main Film', 0, null, 'unknown', 1600)
  fixture('방송', 0, [0, 'live'], 'live', 1550)
  fixture('짧은 생중계', 20, [20, 'live'], 'live', 1500)
  fixture('가로 영상 #Shorts', 30, [30, 'regular'], 'regular', 1450)
  fixture('3분 초과', 181, [181, 'regular'], 'regular', 1400)
  fixture('가로세로 미확인', 26, [26, 'unknown'], 'unknown', 1350)
  fixture('분류 대기 중', 22, null, 'unknown', 1300)
  fixture('길이 오류', -1, [-1, 'short'], 'invalid', 1250)
  fixture('잘못된 분류', 182, [182, 'short'], 'invalid', 1200)
  fixture('기존 기록 길이 보완', 0, [32, 'short'], 'short', 1150)
  for (const [i, seconds] of [1,60,61,180,12,19,38,120,35,95,119,101,75].entries())
    fixture('세로 영상 ' + i, seconds, [seconds, 'short'], 'short', 1000 - i)
  fixture('조회수 변화 없음', 27, [27, 'short'], 'short', 0)

  m = {...m, active:true, admin:false, nonce:'trending-regression',
    user:{name:'회원', active:true, state:'approved'}, marks:{k:[],c:[]}, saved:[],
    rows:fixtures.map(x=>x.row), count:fixtures.length, video_formats}
  wnd.message({source:wnd, origin:context.location.origin, data:{type:'streamlit:render', args:{model:m}}})
  runner('go(3)')
  const choose = (key, value) => runner('finderViews.choose(' + JSON.stringify(key) + ',' + value + ')')
  const links = () => Array.from(els.main.innerHTML.matchAll(/href="https:\/\/www\.youtube\.com\/(shorts\/|watch\?v=)([\w-]{11})"/g),
    ([,prefix,id])=> prefix + id)
  const more = () => runner('finderViews.more()')
  const bySort = [
    (a,b)=>b.growth - a.growth,
    (a,b)=>b.row[3] - a.row[3],
    (a,b)=>b.row[5].localeCompare(a.row[5])
  ]
  for (const [sort, compare] of bySort.entries()) {
    choose('sort', sort)
    const expected = fixtures.filter(x=>x.expected==='short' && (sort || x.growth>0))
      .sort(compare).map(x=>'shorts/'+x.row[0])
    assert.deepStrictEqual(links(), expected.slice(0,12), 'Shorts first page, sort '+sort)
    assert(els.main.innerHTML.includes('더 보기'))
    more()
    assert.deepStrictEqual(links(), expected, 'Shorts expanded, sort '+sort)
    assert(els.main.innerHTML.includes('0:32'), 'corrected duration should appear on card')
    choose('mode',1)
    const longLinks = links()
    for (const x of fixtures.filter(x=>x.expected==='regular'))
      assert(longLinks.includes('watch?v='+x.row[0]), x.row[1]+' should have standard playback')
    assert(!longLinks.some(url=>url.startsWith('shorts/')))
    choose('mode',2)
    more()
    const allLinks = links()
    for (const x of fixtures.filter(x=>x.expected==='unknown'))
      assert(allLinks.includes('watch?v='+x.row[0]), 'All should retain '+x.row[1])
    for (const url of expected) assert(allLinks.includes(url), 'All should retain '+url)
    choose('mode',0)
    assert.deepStrictEqual(links(), expected.slice(0,12), 'Shorts mode resets pagination')
  }
  runner('go(0)')
  const pulse=els.main.innerHTML.split('<section class="pulse">')[1].split('</section>')[0]
  assert(pulse.includes('기존 기록 길이 보완'))
  assert(!pulse.includes('가로 영상')&&!pulse.includes('생중계')&&!pulse.includes('Main Film'))
  const unverified={...m,nonce:'empty-verification',video_formats:{}}
  wnd.message({source:wnd,origin:context.location.origin,data:{type:'streamlit:render',args:{model:unverified}}})
  runner('go(3)')
  assert.strictEqual(links().length,0,'unverified videos stay out of the Shorts ranking')
  runner('finderViews.allVideos()')
  assert(links().length>0,'the All tab still works while waiting for checks')
  console.log('Trending: verified Shorts, duration boundaries, rechecks, 3 sorts, pagination, mode switches and playback links OK')
}
verifyTrending()

function verifyDaily(){
  let seq=0
  const stamp='2026-12-28 17:00:00'
  const inputs=[[10000,1000000,10000],[10001,4000000,12000],[null,1200000,0],[100,999999,-23],[500,2000000,null],[30,1000000,70000]]
  const items=inputs.map(([sub,v,change],i)=>[rows[i][0],`강아지 산책 ${i}`,'채널 '+i,v,30,stamp,'2026-11-12 19:00:00',v-100,'강아지',sub,i===0?'2026-12-28T00:00:00Z':'2026-10-12T00:00:00Z',0,0,'KR','UC'+i])
  const formats=Object.fromEntries(items.map((r,i)=>[r[0],[30,i===5?'regular':'short']]))
  const growth24=Object.fromEntries(items.flatMap((r,i)=>inputs[i][2]===null?[]:[[r[0],[inputs[i][2],'2026-12-27 17:05:00',stamp]]]))
  const update=fields=>{
    m={...m,nonce:'fresh'+(++seq),...fields}
    wnd.message({source:wnd,origin:context.location.origin,data:{type:'streamlit:render',args:{model:m}}})
  }
  update({active:true,admin:false,user:{name:'test',state:'approved',active:true},server_time:Date.parse('2026-12-28T17:03:00+09:00')/1000,
    saved:[],marks:{k:['산책'],c:['채널 0','채널 3','채널 1']},video_formats:formats,growth24,rows:items,count:items.length,latest:stamp})
  const html=()=>els.main.innerHTML
  const ids=()=>Array.from(html().matchAll(/youtube\.com\/shorts\/([\w-]{11})"/g),m=>m[1])
  runner('go(0)')
  assert(html().includes('작은 채널 100만+')&&html().includes('관심 채널 알림')&&html().includes('pickReason'))
  runner("finderViews.focus(1)")
  assert.deepStrictEqual(ids(),[items[4][0],items[0][0]])
  runner("finderViews.focus(2)")
  assert.deepStrictEqual(ids(),[items[1][0],items[0][0]])
  assert(html().includes('12-27 17:05')&&html().includes('1.2만회'))
  runner("analyze(0)")
  assert(els.box.innerHTML.includes('약 24시간 조회수 변화'))
  runner("plan(0)")
  assert(els.box.innerHTML.includes('추천 제목')&&els.box.innerHTML.includes('첫 3초 대사'))
  runner("go(6)")
  assert.equal(runner("unread.length"),2)
  runner("newsFilter(1)")
  assert(html().includes('강아지 산책 0')&&!html().includes('강아지 산책 1'))
  runner("newsFilter(2)")
  assert(html().includes('강아지 산책 1')&&html().includes('강아지 산책 0'))
  let payload
  wnd.postMessage=e=>payload=e.value
  runner('readNews()')
  assert.equal(payload.op,'read_news')
  assert.equal(payload.tokens.length,3)
  update({news_read:payload.tokens})
  assert.equal(runner('unread.length'),0)
  update({marks:{c:[],k:[]},news_read:[],growth24:{}})
  runner("finderViews.focus(2)")
  assert(html().includes('비교할 영상이 아직 없어요')&&!ids().length)
  assert.equal(runner('notices.length'),0)
  update({window_growth:{'7d':{[items[1][0]]:[1400,'2026-12-21 16:45:00',stamp],
    [items[2][0]]:[9000,'2026-12-21 17:00:00',stamp],
    [items[3][0]]:[30000,'2026-12-19 17:00:00','2026-12-26 17:00:00']},
    '30d':{[items[4][0]]:[5600,'2026-11-28 17:00:00',stamp]}}})
  runner('finderViews.focus(3)')
  assert.deepStrictEqual(ids(), [items[2][0],items[1][0]])
  assert(html().includes('12-21 16:45')&&html().includes('7일 급상승'))
  runner('finderViews.focus(4)')
  assert.deepStrictEqual(ids(), [items[4][0]])
  assert(html().includes('11-28 17:00')&&html().includes('30일 급상승'))
  runner('go(7)')
  assert(html().includes('28개 검색어'))
  assert(!html().includes('회원 정보 저장'))
  console.log('Daily picks, inclusive 10k/1M boundaries, real 24h growth, alerts, read status and plans OK')
}
verifyDaily()

function verifyTiming(){
  const stamp=h=>'2026-12-28 '+String(h).padStart(2,'0')+':00:00'
  const cid='UC'+'X'.repeat(22)
  const items=[120000,10000,20000,30000].map((views,i)=>[
    rows[i][0],i?'산책 '+i:'=1+1 "볼펜" <img>', '테스트 채널', views, 30,
    stamp(14),stamp(11),i?views-30:115000,'산책',100,'2026-12-23T00:00:00Z',2100,300,'KR',cid])
  const id=items[0][0]
  const sendModel=active=>{
    const model={active,admin:false,nonce:'timing-'+active,user:{name:'timing',active,state:'approved'},
      rows:items,count:items.length,marks:{k:[],c:[]},saved:[{video_id:id}],latest:stamp(14),
      server_time:Date.parse('2026-12-28T14:03:00+09:00')/1000,
      video_formats:Object.fromEntries(items.map(r=>[r[0],[30,'short']])),
      timeline:{[id]:[[stamp(12),115500],[stamp(13),118500]]}}
    wnd.message({source:wnd,origin:context.location.origin,data:{type:'streamlit:render',args:{model}}})
    runner('go(11)')
  }
  const html=()=>els.main.innerHTML
  const ids=()=>Array.from(html().matchAll(/youtube\.com\/shorts\/([\w-]{11})"/g),m=>m[1])
  sendModel(true)
  assert.equal(ids().length,4)
  assert(!html().includes('<img>')&&html().includes('&lt;img&gt;'))
  runner('timingHub.tab(1)')
  assert.deepStrictEqual(ids(),[id])
  assert(html().includes('1,500')&&html().includes('6배')&&html().includes('하락'))
  runner('analyze(0)')
  const detail=els.box.innerHTML
  assert(els.box.open&&detail.includes('투입적기')&&detail.includes('2.00%'))
  assert(detail.includes('3,000')&&detail.includes('50.0%')&&detail.includes('tm-graph'))
  runner('box.close();timingHub.tab(4)')
  assert.deepStrictEqual(ids(),[id])
  let csv, clicks=0
  context.Blob=class{constructor(parts){csv=parts.join('')}}
  context.URL=class extends URL {static createObjectURL(){return 'blob:sample'}}
  context.document.createElement=()=>({click(){clicks++}})
  runner('timingHub.exportRows()')
  assert.equal(clicks,1)
  assert.equal(csv.trimEnd().split('\r\n').length,2)
  assert(csv.includes(`"'=1+1 ""볼펜"" <img>"`)&&csv.includes('"1500","60","하락"'))
  runner("timingHub.scope('shop')")
  assert.deepStrictEqual(ids(),[id])
  runner("timingHub.scope('saved')")
  assert.deepStrictEqual(ids(),[id])
  runner("timingHub.scope('all');timingHub.tab(8)")
  assert(html().includes('키워드별 경쟁 영상')&&html().includes('산책'))
  runner('timingHub.tab(9)')
  assert.deepStrictEqual(ids(),[id])
  for(const url of ['https://www.youtube.com/shorts/'+id+'?si=hidden', 'https://youtu.be/'+id,
      'm.youtube.com/watch?v='+id+'&list=x','youtube.com/embed/'+id]){
    assert.equal(runner('urlReport.idFrom('+JSON.stringify(url)+')'),id)
  }
  for(const url of ['https://youtube.com.example/shorts/'+id,'https://youtu.be/x','https://a@youtube.com/shorts/'+id]){
    assert.equal(runner('urlReport.idFrom('+JSON.stringify(url)+')'),'')
  }
  runner("urlReport.run('youtu.be/"+id+"')")
  assert(els.box.open&&els.box.innerHTML.includes('4편 중 조회수 1위'))
  let payload
  wnd.postMessage=e=>payload=e.value
  runner("box.close();model.api=true;urlReport.paste({target:{},preventDefault(){},clipboardData:{getData(){return 'https://youtu.be/"+id+"?si=secret'}}})")
  assert.equal(payload.op,'analyze_url')
  assert.equal(payload.vid,id)
  assert(!JSON.stringify(payload).includes('secret'))
  const result=runner("({...model,nonce:'url-done',analyzed_id:all[0].id,feedback:{id:model.nonce,ok:true,op:'analyze_url',message:'OK'}})")
  wnd.message({source:wnd,origin:context.location.origin,data:{type:'streamlit:render',args:{model:result}}})
  assert(els.box.open&&els.box.innerHTML.includes('후속편 타이밍'))
  runner("box.close()")
  sendModel(false)
  assert(!ids().length&&!html().includes('볼펜'))
  assert.equal(runner('timingHub.detail(all[0])'),'')
  runner('timingHub.exportRows()')
  assert.equal(clicks,1)
  console.log('Timing: member gate, observed rate, flag, detail, scopes, keyword comparison and CSV safety OK')
}
verifyTiming()

function verifyUrlEntry(){
  const assertHome=()=>{
    assert.equal(runner('page'),0)
    assert(els.main.innerHTML.includes('<h1>오늘의 숏파 픽'))
    assert(els.main.innerHTML.includes('class="homeDeck"'))
    assert.equal(els.pageScroll.scrollTop,0)
  }
  let sent=null
  wnd.postMessage=e=>{if(e.type==='streamlit:setComponentValue')sent=e.value}
  const deliver=model=>wnd.message({source:wnd,origin:context.location.origin,
    data:{type:'streamlit:render',args:{model}}})
  const guest={user:null,admin:false,active:false,rows:[],saved:[],marks:{c:[],k:[]},latest:'',
    nonce:'before-auth',count:0,monthly_price:9900,overview:{},feedback:null}
  deliver(guest)
  assert(els.main.innerHTML.includes('분석 예시 보기')&&els.main.innerHTML.includes('id="sp-before"'))
  assert.match(els.main.innerHTML,/<h1>내 쇼츠 성과부터<br><em>업로드 타이밍까지<\/em><\/h1>/)
  assert.match(els.main.innerHTML,/쇼츠 주소 하나로 영상의 성장 흐름과[\s\S]+다음 업로드 시점<\/strong>을 똑똑하게 분석해 드립니다\./)
  assert.match(els.main.innerHTML,/채널 성과 비교[\s\S]+조회수 추세 분석[\s\S]+업로드 타이밍/)
  assert.match(els.main.innerHTML,/id="sp-before-heading">쇼츠 타이밍 분석<\/h2>/)
  assert.match(els.main.innerHTML,/placeholder="분석할 유튜브 쇼츠 URL을 입력하세요"/)
  assert.match(els.main.innerHTML,/aria-haspopup="dialog" aria-controls="box" aria-describedby="sp-trial-info">로그인 후 분석/)
  assert.match(els.main.innerHTML,/id="sp-trial-info">회원가입 화면이 열립니다 · 신규 가입 시 7일 무료/)
  assert(!els.main.innerHTML.includes('쇼츠 주소 분석'))
  assert(!els.main.innerHTML.includes('class="pitchTotals"'))
  assert(els.main.innerHTML.includes('aria-describedby="sp-before-note"'))
  deliver({...guest,nonce:'with-counts',overview:{channels:5393,videos:9083}})
  assert.match(els.main.innerHTML,/class="pitchTotals"[\s\S]+5,393개[\s\S]+9,083개/)
  runner('timingHub.demo()')
  assert(els.box.open&&els.box.innerHTML.includes('예시 데이터')&&els.box.innerHTML.includes('tm-graph'))
  const sample=els.box.innerHTML
  assert(sample.includes('숏파 스코어카드')&&sample.includes('vc-advice good'))
  assert(sample.includes('평균 대비 4.0배')&&sample.includes('누적 조회수 비교'))
  const curve=sample.match(/data-curve="([^"]+)"/)[1]
  const body={innerHTML:''}
  const tabs=Array.from({length:4},()=>({setAttribute(k,v){this[k]=v}}))
  const root={dataset:{curve},querySelectorAll:()=>tabs,querySelector:()=>body}
  const toggle={closest:()=>root}
  for(const [period,views] of ['18,900','84,100','102,100','120,000'].entries()){
    context.SPViewCurve.period(toggle,period)
    assert.equal(tabs[period]['aria-pressed'],'true')
    assert(body.innerHTML.includes(views+'회')&&!body.innerHTML.includes('NaN'))
  }
  let focus=''
  el('sp-before').focus=()=>{focus='url'}
  runner("box.close();urlReport.stage('',true)")
  assert.equal(focus,'url')
  assert(!sent&&!els.box.open&&!runner('urlReport.staged()'))
  runner("urlReport.stage('invalid',true)")
  assert(!sent&&!els.box.open&&!runner('urlReport.staged()'))
  runner("urlReport.stage('https://youtu.be/a1234567890?si=ignored')")
  assert(!sent&&!els.box.open&&runner('urlReport.staged()'))
  runner("urlReport.stage('https://youtu.be/a1234567890?si=ignored',true)")
  assert(els.box.open&&els.box.innerHTML.includes('숏파 회원가입'))
  assert(els.box.innerHTML.includes('id="pw2"'))
  assert(!sent)
  runner("access('login')")
  assert(els.box.open&&els.box.innerHTML.includes('숏파 로그인'))
  assert(!els.box.innerHTML.includes('id="pw2"'))
  assert(!sent)
  deliver({...guest,nonce:'auth-failed',feedback:{id:'one',op:'login',ok:false,message:'인증 오류'}})
  assert(!sent&&els.main.innerHTML.includes('youtube.com/shorts/a1234567890'))
  assert(!els.main.innerHTML.includes('ignored'))
  const signedIn={...guest,active:true,user:{name:'testviewer',active:true,state:'approved'},
    nonce:'after-auth',api:true,feedback:{id:'two',op:'login',ok:true,message:'OK'}}
  deliver(signedIn)
  assert.equal(sent?.op,'analyze_url')
  assert.equal(sent.vid,'a1234567890')
  assertHome()
  assert.match(els.main.innerHTML,/for="sp-url-field">쇼츠 타이밍 분석/)
  assert(!els.main.innerHTML.includes('id="sp-before"'))
  assert(!runner('urlReport.staged()'))
  sent=null
  deliver({...signedIn,nonce:'later'})
  assert(!sent)
  runner('go(0)')
  assert.match(els.main.innerHTML,/for="sp-url-field">쇼츠 타이밍 분석/)
  assert(!els.main.innerHTML.includes('id="sp-before"'))
  assert(els.main.innerHTML.indexOf('id="sp-url-field"')>0)
  assert(els.main.innerHTML.indexOf('id="sp-url-field"')<els.main.innerHTML.indexOf('class="homeDeck"'))
  deliver({...guest,nonce:'new-guest'})
  el('pageScroll').scrollTop=600
  deliver({...signedIn,nonce:'direct',open_timing:true,feedback:{...signedIn.feedback,id:'three'}})
  assertHome()
  assert(!sent)
  assert(!els.box.open)
  runner('go(11)')
  deliver({...signedIn,nonce:'manual-timing',open_timing:true,feedback:{id:'still-here',op:'refresh',ok:true}})
  assert.equal(runner('page'),11)
  assert(!sent)
  deliver({...guest,nonce:'signup-guest',feedback:{id:'four',op:'logout',ok:true}})
  sent=null
  runner("urlReport.stage('https://www.youtube.com/shorts/DKd8MI_zFow?si=ignored',true)")
  assert(els.box.open&&els.box.innerHTML.includes('id="pw2"')&&!sent)
  deliver({...guest,nonce:'bad-join',feedback:{id:'five',op:'register',ok:false,message:'가입 오류'}})
  assert(els.box.open&&!sent&&els.main.innerHTML.includes('youtube.com/shorts/DKd8MI_zFow'))
  assert(!els.main.innerHTML.includes('ignored'))
  const joined={...signedIn,nonce:'joined',feedback:{id:'six',op:'register',ok:true,message:'가입 성공'}}
  deliver(joined)
  assert(!els.box.open&&!runner('urlReport.staged()'))
  assertHome()
  assert.equal(sent?.op,'analyze_url')
  assert.equal(sent.vid,'DKd8MI_zFow')
  sent=null
  deliver({...joined,nonce:'after-join'})
  assert(!sent)
  assertHome()
  deliver({...guest,nonce:'normal-guest',feedback:{id:'seven',op:'logout',ok:true}})
  deliver({...signedIn,nonce:'normal',feedback:{...signedIn.feedback,id:'eight'}})
  assertHome()
  assert(!sent&&!els.box.open)
  deliver({...guest,nonce:'admin-guest',feedback:{id:'nine',op:'logout',ok:true}})
  deliver({...signedIn,user:null,admin:true,open_timing:true,nonce:'owner',feedback:{id:'ten',op:'owner',ok:true}})
  assertHome()
  assert(!sent&&!els.box.open)
  console.log('URL entry: guest demo, registration first, retry, login switch, single analysis, home after login and manual timing OK')
}
verifyUrlEntry()

function verifySparseObservation(){
  const cid='UC'+'Q'.repeat(22)
  const end='2026-12-30 12:20:00', previous='2026-12-30 12:09:00', old='2026-12-21 09:20:00'
  const items=[120100,2500,3000,3500].map((views,i)=>[
    rows[i][0],'비교 테스트 '+i,'채널',views,30,end,i?end:old,i?views:111886,
    '생활',null,i?'2026-12-28T00:00:00Z':'2026-01-15T00:00:00Z',80,10,'KR',cid])
  const id=items[0][0]
  const model={active:true,user:{name:'demo',active:true,state:'approved'},admin:false,api:true,
    nonce:'short-gap',analyzed_id:id,watch24:[],rows:items,count:items.length,saved:[],marks:{c:[],k:[]},latest:end,
    server_time:Date.parse('2026-12-30T12:21:00+09:00')/1000,
    video_formats:Object.fromEntries(items.map(r=>[r[0],[30,'short']])),timeline:{[id]:[[previous,120000]]}}
  wnd.message({source:wnd,origin:context.location.origin,data:{type:'streamlit:render',args:{model}}})
  runner("go(11);urlReport.result('"+id+"')")
  const h=els.box.innerHTML
  assert(h.includes('+100회')&&h.includes('11분 동안')&&h.includes('37.5회/시간'))
  assert(h.includes('표본 부족')&&h.includes('다음 관측')&&h.includes('최근 VPH 관측 대기'))
  assert(!h.includes('투입적기')&&!h.includes('NaN'))
  assert(els.main.innerHTML.includes('시간당 조회수(VPH) 높은 순'))
  assert(h.includes('24시간 추적 시작')&&h.includes('watch24_start'))
  assert(h.includes('누적 조회수 비교')&&h.includes('비교 영상 부족')&&h.includes('<span>보류</span>'))
  runner('box.close();timingHub.tab(6)')
  assert(!els.main.innerHTML.includes('비교 테스트 0'))
  const job={vid:id,started:model.server_time,until:model.server_time+86400,
    checked:0,next_at:model.server_time+3600,status:'waiting'}
  const tracking={...model,nonce:'tracking',watch24:[job]}
  wnd.message({source:wnd,origin:context.location.origin,data:{type:'streamlit:render',args:{model:tracking}}})
  runner("go(11);urlReport.result('"+id+"')")
  assert(els.box.innerHTML.includes('추적 중지')&&els.box.innerHTML.includes('watch24_stop'))
  assert(els.main.innerHTML.includes('첫 관측 대기'))
  const partial={...tracking,nonce:'coverage',watch24:[{...job,captured:20,missed:2,remaining:2,unknown:0,last_status:'limited'}]}
  wnd.message({source:wnd,origin:context.location.origin,data:{type:'streamlit:render',args:{model:partial}}})
  assert(els.main.innerHTML.includes('수집 20/24회')&&els.main.innerHTML.includes('미수집 2회'))
  assert(els.main.innerHTML.includes('조회 한도에 도달했습니다.'))
  runner('box.close()')
  console.log('Sparse timeline: short delta, independent long average, matched comparison and next check OK')
}
verifySparseObservation()
