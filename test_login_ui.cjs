// Exercise the actual iframe receiver with a simulated Streamlit parent.
const {test}=require('node:test')
const assert=require('node:assert/strict')
const fs=require('node:fs'),vm=require('node:vm'),zlib=require('node:zlib')
const {randomUUID}=require('node:crypto')
const read=p=>fs.readFileSync(p,'utf8')
const scripts=['discover.js','speed_core.js','related_tools.js','url_report.js','timing.js','signals.js','studio.js']
const source=read('index.html').split('<script>')[1].split('</script>')[0]
  .replace('/* DISCOVER */',()=>scripts.map(read).join('\n;\n'))
function fixture(){
  const els={},sent=[],timers=new Map(),submit={}
  const el=id=>els[id]??={value:'',innerHTML:'',classList:{remove(){}},showModal(){this.open=true},
    close(){this.open=false},querySelector(selector){if(selector==='button[type=submit]')return submit},
    append(node){this.retry=node}}
  const wnd={addEventListener(type,cb){this[type]=cb},postMessage(e){
    if(e.type==='streamlit:setComponentValue')sent.push(e.value)
  }}
  wnd.parent=wnd
  const ctx={console,window:wnd,parent:wnd,location:{origin:'https://example.test'},
    document:{getElementById:el,body:el('body'),addEventListener(){},createElement(){return {}}},
    atob,Blob,Response,DecompressionStream,setInterval(){},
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
  return {submit,el,sent,run,deliver,guest,password,login,tick:ms=>timers.get(ms)()}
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
test('ack requests the workspace once without credentials; plain fallback keeps the same session',async()=>{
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
  assert.equal(f.sent[2].plain,true)
  assert.equal(f.sent[2].nonce,'ok')
  f.deliver({...f.guest,nonce:'ok',feedback})
  assert.match(f.el('main').innerHTML,/연결이 초기화/)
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
