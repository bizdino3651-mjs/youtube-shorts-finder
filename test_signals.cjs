// Offline fixtures. Generate rates through the same observation engine as the app.
const {test} = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const path = require('node:path')
const load = (name,symbol) => vm.runInNewContext(fs.readFileSync(path.join(__dirname,name),'utf8') + '\n' + symbol)
const velocity = load('speed_core.js','SPVelocity')
const signals = load('signals.js','SPSignals')
const now = Date.parse('2026-12-30T09:00:00+09:00')
const stamp = h => new Date(now+(9-h)*3600000).toISOString().slice(0,19).replace('T',' ')
function sample(gains=[25,50,100], row={}, {hours=[1,1,1],delay=0,peers=3,mean=5000}={}) {
  const a = {id:'s0000000000',v:50000,sub:10000,likes:2400,comments:100,kind:'short',
    d:60,last:stamp(delay),pub:new Date(now-72*3600000).toISOString(),
    channelId:'UC'+'X'.repeat(22),...row}
  let age=delay, views=a.v
  const readings=[[a.last,views]]
  for (let i=gains.length-1;i>=0;--i) {
    age += hours[i]
    views -= gains[i]
    readings.unshift([stamp(age),views])
  }
  const others=Array.from({length:peers},(_,i)=>({...a,id:'p'+String(i).padStart(10,'0'),v:mean}))
  const calc=velocity.create({server_time:now/1000,timeline:{[a.id]:readings}},[a,...others])
  return [a,calc(a)]
}

test('radar shows measured rates before a million, including exact thresholds',()=>{
  const hit = signals.radar(...sample([10,100,150],{v:999999}))
  assert.equal(hit.before,10)
  assert.equal(hit.previous,100)
  assert.equal(hit.current,150)
  assert.equal(hit.ratio,1.5)
  assert.equal(signals.radar(...sample()).ratio,2)
  for (const row of [{sub:0},{sub:null},{sub:10001},{v:1000000},{kind:'long'},{d:null}])
    assert.equal(signals.radar(...sample(undefined,row)),null)
})

test('radar compares hourly rates instead of raw gains; both steps must rise',()=>{
  assert.equal(signals.radar(...sample([60,100,300],{},{hours:[1.5,1,1.5]})).current,200)
  assert.equal(signals.radar(...sample([40,50,100],{},{hours:[1,1,2]})),null)
  for (const gains of [[0,0,10000],[20,49,100],[20,50,99],[20,100,149],[50,50,200],[60,50,200]])
    assert.equal(signals.radar(...sample(gains)),null)
})

test('radar never reuses stale, corrected, sparse or incomparable windows',()=>{
  assert.equal(signals.radar(...sample(undefined,{},{delay:6})).ratio,2)
  assert.equal(signals.radar(...sample(undefined,{},{delay:6.01})),null)
  assert.equal(signals.radar(...sample([50,100])),null)
  assert.equal(signals.radar(...sample([-1,50,100])),null)
  assert.equal(signals.radar(...sample([40,200,400],{},{hours:[0.5,1.5,1.5]})),null)
  const [a,v]=sample([40,200,400],{},{hours:[4,4,4]})
  assert.equal(v.recentCount,3)
  assert.equal(signals.radar(a,v),null)
  const [b,w]=sample()
  assert.equal(signals.radar(b,{...w,recentCount:2}),null)
  assert.equal(signals.radar(b,{...w,vph:200}),null)
  assert.equal(signals.radar({...b,last:stamp(1)},w),null)
  w.intervals[1].start=stamp(1.5)
  assert.equal(signals.radar(b,w),null)
})

test('score uses the matched mean, public ratios and actual hourly speed with independent caps',()=>{
  const full=signals.score(...sample([100,500,1200],{sub:4000,likes:2800}))
  assert.equal(full.total,100)
  assert.equal(full.label,'폭발적 상승')
  assert.deepEqual(Array.from(full.parts,p=>p.max),[30,20,20,15,15])
  const mid=signals.score(...sample([700,600,500],{v:30000,likes:500,comments:100},{mean:20000}))
  assert.deepEqual(Array.from(mid.parts,p=>p.points),[15,6,10,6,0])
  assert.equal(mid.total,37)
  const [a,v]=sample()
  assert.equal(signals.score(a,{...v,multiple:0.1}).parts[2].points,20)
})

test('score awards sustained gains only for two consecutive increases with meaningful speed',()=>{
  for (const [gains,points] of [
    [[100,110,121],15],[[100,109,130],8],[[100,110,111],8],[[0,200,400],8],
    [[0,0,0],0],[[1,2,9],0],[[0,0,10000],0],[[500,600,600],0],[[500,300,600],0]
  ]) {
    const score=signals.score(...sample(gains))
    assert.equal(score.parts[4].points,points)
    assert.equal(score.total,score.parts.reduce((n,p)=>n+p.points,0))
  }
})

test('score classifies totals on both sides of each grade boundary',()=>{
  for (const [rates,sub,total,label] of [
    [[100,200,667],5000,90,'폭발적 상승'],[[100,200,633],5000,89,'강력한 상승'],
    [[100,200,333],5000,80,'강력한 상승'],[[100,200,300],5000,79,'주목할 영상'],
    [[5,8,10],5000,70,'주목할 영상'],[[500,500,467],5000,69,'일반적인 수준'],
    [[500,500,167],10000,50,'일반적인 수준'],[[500,500,133],10000,49,'낮은 반응']
  ]) {
    const result=signals.score(...sample(rates,{sub}))
    assert.equal(result.total,total)
    assert.equal(result.label,label)
  }
})

test('score withholds the whole grade when any necessary observation is missing',()=>{
  const [a,v]=sample()
  for (const pair of [
    sample([50,100]), sample([10,-5,100]),sample([100,200,300],{},{hours:[5,5,5]}),
    sample(undefined,{},{delay:7}), sample(undefined,{},{peers:2}), sample(undefined,{},{mean:0}),
    sample(undefined,{pub:''}), sample(undefined,{sub:0}),sample(undefined,{comments:0,likes:0}),
    sample(undefined,{kind:'long'}),[a,{...v,ageMultiple:null}], [a,{...v,engagement:NaN}],
    [a,{...v,matched:v.matched.slice(0,2)}],[a,{...v,recentCount:2}],[a,null]
  ]) {
    const result=signals.score(...pair)
    assert.equal(result.total,null)
    assert.equal(result.label,'자료 부족')
    assert.equal(result.parts.length,0)
    assert.ok(result.reason.length>0)
  }
})
