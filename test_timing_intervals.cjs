// Exercise the real velocity calculator, timing filters, detail panel and CSV offline.
const {test}=require('node:test')
const assert=require('node:assert/strict')
const vm=require('node:vm'), fs=require('node:fs'), path=require('node:path')
const source=['speed_core.js','timing.js'].map(f=>fs.readFileSync(path.join(__dirname,f),'utf8')).join('\n;\n')

function setup(){
  const first='2027-01-01 17:28:00', middle='2027-01-02 08:45:00', last='2027-01-02 09:25:00'
  const model={server_time:Date.parse('2027-01-02T10:39:00+09:00')/1000,timeline:{}}
  const data=[]
  function add(name,old,mid,v,begin=first){
    const i=data.length, id='a'+String(i).padStart(10,'0')
    const row={i,id,c:'채널',t:name,text:name,v,first:begin,last,old,d:30,kind:'short',
      channelId:'UC'+'A'.repeat(22),pub:'2026-12-29T09:25:00+09:00',likes:40,comments:4}
    if(mid!=null)model.timeline[id]=[[middle,mid]]
    data.push(row)
  }
  add('slow',110530,119700,120000) // 600 → 450 VPH, peer average under 40k
  add('fast',9930,19100,20000) // 600 → 1,350 VPH, also peak hold
  add('flat',13000,13000,13000)
  add('one interval',11980,null,12000,middle)
  add('one reading',10000,null,10000,last)
  const empty=()=>''
  let csv
  const hub=vm.runInNewContext(source+'\ntimingHub',{
    model,data,auth:true,liveRows:[],mem:{v:[data[0].id]},observedChannel:a=>a.channelId,
    isShort:()=>true,shortCandidate:()=>true,SPRelated:{shopping:()=>null,create:()=>({near:()=>[]})},
    SPStudio:{points:empty},urlReport:{form:empty,trackerList:empty,compare:empty},
    esc:String,num:String,link:a=>'https://www.youtube.com/shorts/'+a.id,titleFor:a=>a.t,
    imageTag:empty,markVideo:empty,render:empty,icon:empty,serverNow:()=>model.server_time,
    document:{createElement:()=>({click(){}})},URL:{createObjectURL:empty},
    Blob:class{constructor(parts){csv=parts.join('')}},setTimeout(){}
  })
  hub.ingest()
  return {hub,data,csv:()=>csv,tab(n){hub.tab(n);return hub.view()}}
}

test('irregular samples keep signal, no-signal and insufficient history distinct',()=>{
  const {hub,tab}=setup(), html=hub.view()
  for(const label of ['VPH 집계 4편','추세 비교 3편','2구간 잠정 3편','추세 확인 2',
    '신호 없음 1','비교 제외 2','둔화·하락 1','둔화 · 잠정','급상승 · 잠정'])assert.ok(html.includes(label),label)
  assert.doesNotMatch(html,/비슷한 길이|연속 3구간 이상|NaN|undefined/)
  assert.match(hub.headline(),/잠정 1편 포함/)
  for(const [n,names] of [[1,['slow']],[2,['fast']],[3,['fast']],[9,['fast','slow']],
    [10,['slow']],[11,['flat']],[7,['one interval','one reading']]]){
    const page=tab(n)
    assert.deepEqual(Array.from(page.matchAll(/class="tm-title"[^>]*>([^<]+)/g),m=>m[1]),names)
  }
  assert.match(hub.view(),/최근 VPH가 없는 영상 1편과 한 구간만 계산된 영상 1편/)
})

test('details and CSV disclose actual lengths and provisional comparison',()=>{
  const {hub,data,csv,tab}=setup(), html=hub.detail(data[0])
  assert.match(html,/둔화 · 잠정 판정 · 2구간/)
  assert.match(html,/15시간 17분 평균 600회 → 40분 평균 450회/)
  assert.doesNotMatch(html,/지금 후속편을 올려 보세요|NaN|undefined/)
  tab(10)
  hub.exportRows()
  const [header,row]=csv().trim().split('\r\n')
  assert.match(header,/"comparison_status","comparison_intervals","previous_vph","previous_interval_minutes"$/)
  assert.match(row,/"450","40","둔화"/)
  assert.match(row,/"잠정 판정 · 2구간","2","600","917"$/)
})

test('a slowdown without enough channel peers is visible when entry candidates are empty',()=>{
  const {hub,data,tab}=setup()
  data[0].channelId='UC'+'B'.repeat(22)
  hub.ingest()
  assert.match(tab(1),/속도가 줄어든 1편 중 투입적기 조건을 모두 충족한 영상은 없어요/)
  assert.match(tab(10),/>slow<\/button>/)
  assert.match(hub.detail(data[0]),/비슷한 시점에 비교할 쇼츠가 0편/)
})
