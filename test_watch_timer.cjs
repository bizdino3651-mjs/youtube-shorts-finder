// Deterministic report lifecycle, no timers or API calls outside the VM.
const {test}=require('node:test')
const assert=require('node:assert/strict')
const fs=require('node:fs')
const path=require('node:path')
const vm=require('node:vm')
const id='a1234567890'
const source=fs.readFileSync(path.join(__dirname,'url_report.js'),'utf8')
function fixture(){
  let tick,close,now=0,opens=0
  const sent=[], label={}, panel={innerHTML:'',querySelector:()=>label}
  const ctx={
    Date:{now:()=>now}, URL, document:{hidden:false}, auth:true,pending:'',
    setInterval:f=>{tick=f}, box:{open:true,scrollTop:450,addEventListener:(_,f)=>{close=f}},
    $:key=>key==='channelSave'?{dataset:{vid:id}}:panel,model:{api:true},
    all:[{id,i:1}],isShort:()=>true,analyze(){opens++;ctx.box.scrollTop=0},
    send:(op,{vid})=>sent.push([op,vid])
  }
  const report=vm.runInNewContext(source+';urlReport',ctx)
  report.result(id)
  return {ctx,report,sent,advance(minutes){now+=minutes*60000;tick()},
    close(){ctx.box.open=false;close()},opens:()=>opens}
}

test('polls only a visible report, respects pause, and never reopens a closed report',()=>{
  const f=fixture()
  f.ctx.document.hidden=true
  f.advance(10)
  assert.equal(f.sent.length,0)
  f.ctx.document.hidden=false
  f.report.toggle()
  f.advance(5)
  assert.equal(f.sent.length,0)
  f.report.toggle()
  f.advance(1)
  assert.deepEqual(f.sent,[['analyze_url',id]])
  f.advance(1)
  assert.equal(f.sent.length,1)
  f.close()
  f.report.result(id)
  f.advance(60)
  assert.equal(f.opens(),1)
  assert.equal(f.sent.length,1)
})

test('limited to twelve five-minute and four half-hour reads, with no scroll jumps',()=>{
  const f=fixture()
  for(let i=0;i<16;i++){
    f.ctx.box.scrollTop=450
    f.advance(i<12?4:29)
    assert.equal(f.sent.length,i)
    f.advance(1)
    assert.equal(f.sent.length,i+1)
    f.report.result(id)
    assert.equal(f.ctx.box.scrollTop,450)
  }
  f.advance(60)
  assert.equal(f.sent.length,16)
})
