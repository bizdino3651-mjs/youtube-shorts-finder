// Exercise the actual iframe receiver with a simulated Streamlit parent.
const {test}=require('node:test')
const assert=require('node:assert/strict')
const fs=require('node:fs'),vm=require('node:vm'),zlib=require('node:zlib')
const {randomUUID}=require('node:crypto')
const read=p=>fs.readFileSync(p,'utf8')
const scripts=['discover.js','speed_core.js','related_tools.js','url_report.js','timing.js','signals.js','studio.js']
const source=read('index.html').split('<script>')[1].split('</script>')[0]
  .replace('/* DISCOVER */',()=>scripts.map(read).join('\n;\n'))
function fixture(storage){
  const els={},sent=[],timers=new Map(),submit={}
  const el=id=>els[id]??={value:'',innerHTML:'',classList:{remove(){}},showModal(){this.open=true},
    close(){this.open=false},querySelector(selector){if(selector==='button[type=submit]')return submit},
    append(node){this.retry=node}}
  const wnd={addEventListener(type,cb){this[type]=cb},postMessage(e){
    if(e.type==='streamlit:setComponentValue')sent.push(e.value)
  }}
  wnd.parent=wnd
  wnd.navigator={onLine:true}
  if(storage)wnd.sessionStorage={
    setItem(k,v){storage.set(k,v)}, getItem(k){return storage.get(k)}, removeItem(k){storage.delete(k)}
  }
  const ctx={console,window:wnd,parent:wnd,location:{origin:'https://example.test'},
    document:{getElementById:el,body:el('body'),addEventListener(){},createElement(){return {}}},
    atob,Blob,Response,DecompressionStream,URL,setInterval(){},
    setTimeout(cb,ms){timers.set(ms,cb);return ms},clearTimeout(id){timers.delete(id)}}
  const run=s=>vm.runInNewContext(s,ctx)
  run(source)
  const deliver=model=>wnd.message({source:wnd,origin:ctx.location.origin,data:{type:'streamlit:render',args:{model}}})
  const guest={active:false,user:null,admin:false,configured:true,rows:[],saved:[],marks:{c:[],k:[]},
    nonce:'first',count:0,latest:'',monthly_price:9900,overview:{}}
  deliver(guest)
  el('visitorId').value='qa_user'
  const password=el('visitorPw').value=randomUUID()
  const login=()=>run('enterShortpa()')
  return {submit,el,sent,run,deliver,guest,password,login,wnd,timers,tick(ms){
    const cb=timers.get(ms);timers.delete(ms);cb()
  }}
}
test('guest typing does not submit; duplicate submit is ignored, timeout allows an explicit retry',()=>{
  const f=fixture()
  assert.doesNotMatch(f.el('main').innerHTML.match(/<form id="guestLogin"[\s\S]*?<\/form>/)[0],/onblur|onchange|oninput/i)
  f.deliver({...f.guest,nonce:'next'})
  assert.equal(f.sent.length,0)
  f.login();f.login()
  assert.equal(f.sent.length,1)
  assert.equal(f.sent[0].nonce,'next')
  assert.equal(f.el('visitorPw').value,f.password)
  assert.equal(f.submit.disabled,true)
  f.tick(4000)
  assert.match(f.el('guestStatus').textContent,/기다리고/)
  f.tick(20000)
  assert.equal(f.submit.disabled,false)
  assert.match(f.el('guestStatus').textContent,/다시 로그인/)
  assert.equal(f.sent.length,1)
  f.login()
  assert.notEqual(f.sent[0].attempt,f.sent[1].attempt)
  f.deliver({...f.guest,nonce:'after',feedback:{id:'next',op:'login',ok:false,message:'입력을 확인해 주세요.'}})
  assert.equal(f.el('visitorPw').value,'')
  assert.match(f.el('main').innerHTML,/입력을 확인해 주세요/)
  assert.match(f.el('main').innerHTML,/value="qa_user"/)
})
test('reset while signing in never silently loses a submission or replays it',()=>{
  const f=fixture()
  f.login()
  f.deliver({...f.guest,nonce:'newSession'})
  assert.match(f.el('main').innerHTML,/연결이 초기화/)
  assert.equal(f.sent.length,1)
  assert.equal(f.el('visitorPw').value,'')
  assert.equal(f.submit.disabled,false)
  f.el('visitorPw').value=randomUUID()
  f.login()
  assert.equal(f.sent[1].nonce,'newSession')
})
test('ack requests the workspace once without credentials; manual retry stays compressed',()=>{
  const f=fixture()
  f.login()
  const feedback={id:'first',op:'login',ok:true,message:'완료'}
  const ack={opening:true,nonce:'ok',feedback}
  f.deliver(ack);f.deliver(ack)
  assert.equal(f.sent.length,2)
  assert.equal(f.sent[1].op,'workspace')
  assert.ok(!('password' in f.sent[1]))
  assert.equal(f.el('visitorPw').value,'')
  assert.match(f.el('guestStatus').textContent,/로그인되었습니다/)
  f.tick(20000);f.el('guestStatus').retry.onclick()
  assert.equal(f.sent[2].plain,false)
  assert.equal(f.sent[2].light,true)
  assert.ok(!f.timers.has(2000))
  assert.equal(f.sent[2].nonce,'ok')
  f.deliver({...f.guest,nonce:'ok',feedback})
  assert.match(f.el('main').innerHTML,/연결이 초기화/)
})
const ok={opening:true,nonce:'ready',feedback:{id:'first',op:'login',ok:true,message:'완료'}}
test('slow server triggers exactly two bounded, lighter workspace requests with no password',()=>{
  const f=fixture()
  f.login();f.deliver(ok);f.tick(6000)
  assert.match(f.el('guestStatus').textContent,/분석 자료/)
  f.tick(20000);f.tick(2000);f.tick(30000);f.tick(5000);f.tick(30000)
  assert.equal(f.sent.length,4)
  assert.match(f.el('guestStatus').textContent,/2회/)
  assert.equal(f.timers.size,0)
  for(const e of f.sent.slice(2)){
    assert.deepEqual(Object.keys(e).sort(),['attempt','light','nonce','op','plain'])
    assert.equal(e.op,'workspace');assert.equal(e.nonce,'ready')
    assert.ok(e.light&&!e.plain)
  }
})
test('offline recovery, DB response and a successful retry cancel outstanding timers',()=>{
  const f=fixture()
  f.login();f.deliver(ok)
  f.wnd.navigator.onLine=false;f.wnd.offline()
  assert.match(f.el('guestStatus').textContent,/인터넷 연결/)
  assert.equal(f.sent.length,2)
  f.wnd.navigator.onLine=true;f.wnd.online()
  assert.equal(f.sent.length,3)
  f.deliver({workspaceError:'database',nonce:'ready'})
  assert.match(f.el('guestStatus').textContent,/저장소/)
  f.tick(2000)
  f.deliver({...f.guest,nonce:'ready',user:{name:'qa_user',active:true,state:'approved'},active:true,light:true})
  assert.equal(f.run('auth'),true)
  assert.equal(f.run('pending'),'')
  assert.ok(!f.timers.has(30000))
  assert.match(f.el('flash').textContent,/다음 갱신/)
})
test('bad compressed response requests a plain recovery exactly once',async()=>{
  const f=fixture()
  f.login();f.deliver(ok)
  f.deliver({nonce:'ready',packed:'!'})
  await new Promise(r=>setImmediate(r))
  assert.equal(f.sent.length,3)
  assert.ok(f.sent[2].plain&&f.sent[2].light)
  assert.doesNotMatch(JSON.stringify(f.sent[2]),/password/)
})
test('refresh restores a member using only a rotated ticket, logout and expiry remove it',()=>{
  const storage=new Map(),ticket=randomUUID()
  const first=fixture(storage)
  first.login();first.deliver({...ok,ticket})
  assert.deepEqual([...storage.values()],[ticket])
  const f=fixture(storage)
  assert.equal(f.sent.length,1)
  assert.equal(f.sent[0].op,'resume')
  assert.equal(f.sent[0].ticket,ticket)
  assert.ok(!('password' in f.sent[0]))
  const feedback={...ok.feedback,op:'resume'}
  f.deliver({...ok,feedback,ticket:'new-ticket'})
  f.deliver({...f.guest,nonce:'ready',feedback,user:{name:'qa_user',active:true,state:'approved'},active:true})
  assert.deepEqual([...storage.values()],['new-ticket'])
  f.run("send('logout')")
  assert.equal(storage.size,0)
  const expired=fixture(new Map([['shortpa.member.tab.v1',ticket]]))
  expired.deliver({...expired.guest,nonce:'denied',feedback:{id:'first',op:'login',ok:false,message:'복구 시간이 지났어요.'}})
  assert.equal(expired.run('tabTicket()'),undefined)
  assert.equal(expired.sent.length,1)
  assert.match(expired.el('main').innerHTML,/복구 시간이/)
  assert.equal(expired.submit.disabled,false)
})
test('compact workspace opens after authentication and a delayed decode cannot undo logout',async()=>{
  const f=fixture()
  f.login()
  const feedback={id:'first',op:'login',ok:true,message:'완료'}
  f.deliver({opening:true,nonce:'ok',feedback})
  const pack=nonce=>({nonce,packed:zlib.gzipSync(JSON.stringify({...f.guest,nonce,feedback,
    user:{name:'qa_user',active:true,state:'approved'},active:true})).toString('base64')})
  f.deliver(pack('ok'))
  for(let i=0;i<100&&!f.run('auth');i++)await new Promise(r=>setTimeout(r,5))
  assert.equal(f.run('auth'),true)
  assert.match(f.el('main').innerHTML,/오늘의 숏파 픽/)
  assert.equal(f.run('pending'),'')
  f.deliver(pack('refresh'))
  f.deliver({...f.guest,nonce:'out',feedback:{op:'logout',ok:true,id:'ok'}})
  await new Promise(r=>setTimeout(r,50))
  assert.equal(f.run('auth'),false)
  assert.match(f.el('main').innerHTML,/guestLogin/)
})
test('incorrect administrator credentials are explained inside the dialog',()=>{
  const f=fixture()
  f.run("access('owner')")
  f.el('uid').value='qa_user';f.el('pw').value=f.password
  f.el('authform').onsubmit({preventDefault(){}})
  assert.equal(f.sent[0].op,'owner')
  assert.equal(f.el('pw').value,f.password)
  f.deliver({...f.guest,nonce:'again',feedback:{id:'first',op:'owner',ok:false,message:'다시 확인해 주세요.'}})
  assert.equal(f.el('pw').value,'')
  assert.match(f.el('problem').textContent,/다시 확인/)
  assert.equal(f.submit.disabled,false)
})

function shopFixture(){
  const f=fixture(),last='2027-01-01 10:00:00',before='2026-12-31 10:00:00'
  const row=(n,t,tag='관심 쇼핑채널',pub='2026-12-30T00:00:00Z',d=35)=>
    [String(n).padStart(11,'a'),t,'채널',900,d,last,last,900,tag,700,pub,20,10,'KR','UC'+'X'.repeat(22)]
  const rows=[row(0,'가방 신작'),row(1,'세럼 테스트'),row(2,'일반 가방'),row(3,'라이브 가방'),
    row(4,'카리나의 립밤 <태그>',''),row(5,'상승한 간식'),row(6,'소재 검토용'),
    row(7,'오래된 가방','','2026-12-10T00:00:00Z'),row(8,'예정 가방','','2027-01-02T00:00:00Z'),
    row(9,'긴 가방','','2026-12-30T00:00:00Z',181),row(10,'증가 없는 간식')]
  const video_formats={}
  for(const [i,kind] of ['short','unknown','regular','live','','short','short','short','short','','short'].entries()){
    if(kind)video_formats[rows[i][0]]=[kind==='live'?0:35,kind]
  }
  const live=[row(0,'가방 새 관측','검색'),row(11,'상품 없는 제목')]
  live[0][5]='2027-01-01 10:01:00'
  const growth24={[rows[5][0]]:[100,before,last],[rows[10][0]]:[0,before,last]}
  f.deliver({...f.guest,nonce:'member',active:true,user:{name:'qa_user',active:true,state:'approved'},
    server_time:Date.parse('2027-01-01T01:02:00Z')/1000,rows,video_formats,growth24,live,latest:last,count:rows.length})
  f.run('SPStudio.open(2)')
  return f
}
test('Member watch list separates provisional formats, unique channels and measured gains',()=>{
  const f=shopFixture(),html=f.run('SPStudio.view()')
  assert.match(html,/관찰 중 · 5편/)
  assert.match(html,/24시간 상승 TOP 100 · 1편/)
  assert.match(html,/가방 새 관측/)
  assert.match(html,/소재 검토용/)
  assert.match(html,/상품 확인 필요/)
  assert.match(html,/증가 없음/)
  assert.equal(html.match(/쇼츠 형식 확인 중/g).length,2)
  assert.match(html,/&lt;태그&gt;/)
  assert.doesNotMatch(html,/상승한 간식|일반 가방|라이브 가방|오래된 가방|예정 가방|긴 가방|가방 신작|상품 없는 제목|<태그>/)
  const rank=f.run("SPStudio.shelf('rank');SPStudio.view()")
  assert.match(rank,/상승한 간식/)
  assert.match(rank,/1위 · \+100회/)
  assert.doesNotMatch(rank,/가방 새 관측|형식 확인 중|증가 없는 간식/)
  f.run("SPStudio.shelf('watch');SPStudio.filter({dataset:{topic:'연예인템'}})")
  assert.match(f.run('SPStudio.view()'),/관찰 중 · 1편/)
  f.run("SPStudio.filter({dataset:{topic:'관심 쇼핑채널'}})")
  assert.match(f.run('SPStudio.view()'),/관찰 중 · 4편/)
})
test('Reference links are de-duplicated only in this view, never posted or carried over',()=>{
  const f=shopFixture(),count=f.sent.length
  f.el('st-exclude').value='https://youtu.be/aaaaaaaaaa0?si=test\nhttps://www.youtube.com/watch?v=aaaaaaaaaa0\nhttps://youtube.com/shorts/aaaaaaaaaa5\nhttps://example.org/aaaaaaaaaa1'
  const html=f.run('SPStudio.excludeLinks();SPStudio.view()')
  assert.match(html,/주소 2개 중 현재 결과 2편 제외/)
  assert.doesNotMatch(html,/가방 새 관측|si=test/)
  assert.match(html,/세럼 테스트/)
  assert.match(html,/상승 TOP 100 · 0편/)
  assert.equal(f.sent.length,count)
  assert.match(f.run('SPStudio.open(2);SPStudio.view()'),/가방 새 관측/)
  assert.doesNotMatch(f.run('auth=false;SPStudio.view()'),/가방 새 관측/)
})
