// node --test test_speed_core.cjs (no Streamlit process, browser, credentials, or network)
const {test} = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const path = require('node:path')
const core = vm.runInNewContext(fs.readFileSync(path.join(__dirname, 'speed_core.js'), 'utf8') + '\nSPVelocity')
const now = Date.parse('2026-12-30T00:00:00+09:00')
const at = hoursAgo => new Date(now - hoursAgo*3600000)
const k = hoursAgo => new Date(+at(hoursAgo) + 9*3600000).toISOString().slice(0,19).replace('T',' ')
const id = 'z0000000000', cid = 'UC' + 'Y'.repeat(22)
const defaultRow = {
  id, t:'테스트', c:'이름', v:120000, old:115000, last:k(0), first:k(3),
  d:40, kind:'short', pub:at(96).toISOString(), likes:2100, comments:300, channelId:cid
}
const peers = [1,2,3].map(n => ({...defaultRow,id:'v'+String(n).padStart(10,'0'),v:n*10000}))
const model = {server_time:now/1000}
test('only observed deltas anchored to this row survive, including signed corrections',()=>{
  const a={...defaultRow,pub:at(800).toISOString()}
  const config={...model,ticks:{[id]:[-100,k(5/60),k(0)]},growth24:{[id]:[850,k(24),k(0)]},
    window_growth:{'7d':{[id]:[950,k(162),k(0)]},'30d':{[id]:[5000,k(732),k(0)]}}}
  const v=core.measured(config,a)
  assert.equal(v.tick.delta,-100)
  assert.equal(v.tick.hours,5/60)
  assert.equal(v.day.delta,850)
  assert.equal(v.week.delta,950)
  assert.equal(v.month.delta,5000)
  assert.equal(core.measured(config,defaultRow).week,undefined)
  assert.equal(core.measured(config,{...a,last:k(1)}).tick,undefined)
  assert.equal(core.measured({...config,server_time:model.server_time+6*3600+1},a).day,undefined)
  config.window_growth['7d'][id][1]=k(161)
  config.window_growth['30d'][id][1]=k(733)
  config.ticks[id][0]=a.v+1
  assert.equal(core.measured(config,a).week,undefined)
  assert.equal(core.measured(config,a).month,undefined)
  assert.equal(core.measured(config,a).tick,undefined)
})
function run(points, changes={}, others=peers, config={}) {
  const entries = points.map(([hoursAgo,views]) => [k(hoursAgo),views])
  const a = {...defaultRow, first:entries[0][0], old:entries[0][1],
    last:entries.at(-1)[0], v:entries.at(-1)[1], ...changes}
  const calc = core.create({...model,timeline:{[id]:entries},...config}, [a,...others])
  assert.equal(calc(a),calc(a))
  return calc(a)
}
function speeds(gains, changes={}, others, config) {
  let views = (changes.v ?? 120000) - gains.reduce((a,b) => a+b,0)
  const points = [[gains.length,views]]
  gains.forEach((gain,i) => points.push([gains.length-i-1,views+=gain]))
  return run(points, changes, others, config)
}

test('actual KST window, UTC age and sample mean exclude the video itself', () => {
  const v = speeds([500,3000,1500])
  assert.equal(v.observedN,4)
  assert.equal(v.intervalHours,1)
  assert.equal(v.vph,1500)
  assert.equal(v.ageHours,96)
  assert.equal(v.peak,3000)
  assert.equal(v.peakAt,k(1))
  assert.equal(v.peakRatio,0.5)
  assert.equal(v.engagement,2)
  assert.equal(v.avg,20000)
  assert.equal(v.multiple,6)
  assert.equal(v.sampleN,3)
  assert.equal(v.flag,'투입적기')
  assert.equal(v.trend,'하락')
})

test('delayed collections normalize elapsed time across short and long intervals', () => {
  const v = run([[22,100],[14,8100],[6,24100],[0,30100]])
  assert.equal(v.vph,1000)
  assert.equal(v.peak,2000)
  assert.equal(v.trend,'하락')
  assert.equal(v.intervals.at(-1).wide,true)
  assert.equal(run([[13,1],[0,500]]).vph,499/13)
  assert.equal(run([[12,0],[0,600]]).vph,50)
  assert.equal(run([[12,100],[6,90],[0,60]]).vph,null)
  for (const v of [
    run([[9,100],[7,200],[5,500],[0,600]]),
    run([[18,100],[8,2000],[4,10000],[0,10500]])
  ]) {
    assert.equal(v.trend,'하락')
    assert.equal(v.recentCount,3)
    assert.equal(v.provisional,false)
    assert.match(v.status,/3구간 비교/)
  }
})

test('Jan 2 reported 15h17m then 40m intervals support provisional timing at 10:39 KST', () => {
  const first='2027-01-01 17:28:00', mid='2027-01-02 08:45:00', last='2027-01-02 09:25:00'
  const server_time=Date.parse('2027-01-02T10:39:00+09:00')/1000
  const pub='2026-12-29T09:25:00+09:00'
  const group=peers.map(a=>({...a,first:last,last,pub,old:a.v}))
  function compare(gain, others=group, changes={}) {
    const a={...defaultRow,first,last,pub,old:120000-gain-9170,...changes}
    const timeline={[id]:[[first,a.old],[mid,a.v-gain],[last,a.v]]}
    return core.create({server_time,timeline},[a,...others])(a)
  }
  for (const [gain,trend,flag] of [
    [800,'급상승','폭주정점-보류'],[400,'정점유지','미표시'],
    [320,'둔화','투입적기'],[200,'하락','투입적기']
  ]) {
    const v=compare(gain)
    assert.equal(v.recentCount,2)
    assert.equal(v.provisional,true)
    assert.match(v.status,/잠정 판정/)
    assert.equal(v.intervals[0].hours,917/60)
    assert.equal(v.intervals[0].vph,600)
    assert.equal(v.intervalHours,40/60)
    assert.equal(v.vph,gain*1.5)
    assert.equal(v.trend,trend)
    assert.equal(v.flag,flag)
  }
  assert.equal(compare(320,group.slice(0,2)).flag,'미표시')
  assert.equal(compare(320,group,{pub:'2027-01-01T16:00:00+09:00'}).flag,'초기신작-관찰')
  assert.equal(compare(0).flag,'미표시')
})

test('two measured half-hours stay distinct and provisional thresholds retain floors', () => {
  const v=run([[1,100],[0.5,150],[0,250]])
  assert.equal(v.recentCount,2)
  assert.equal(v.vph,200)
  assert.equal(v.trend,'급상승')
  assert.equal(v.provisional,true)
  assert.equal(speeds([100,125]).trend,'급상승')
  assert.equal(speeds([100,124]).trend,'미표시')
  assert.equal(speeds([0,29]).trend,'미표시')
  assert.equal(speeds([0,30]).trend,'급상승')
  assert.equal(speeds([100,85]).trend,'둔화')
  assert.equal(speeds([100,65]).trend,'하락')
  assert.equal(speeds([9,5]).trend,'미표시')
  assert.equal(speeds([0,0]).trend,'미표시')
})

test('slower rates alone do not waive follow-up conditions and report the missing evidence', () => {
  for (const [v,reason] of [
    [speeds([100,80],{},peers.slice(0,2)),/3편 미만/],
    [speeds([100,80],{v:99999}),/10만 회 미만/],
    [speeds([100,80],{},peers.map(p=>({...p,v:50000}))),/3배 미만/],
    [speeds([100,9]),/15~90%/],
    [speeds([1000,400,300,260,210]),/직전 두 구간/],
  ]) {
    assert.equal(v.flag,'미표시')
    assert.match(v.reason,reason)
  }
  assert.equal(speeds([100,10],{v:100000}).flag,'투입적기')
  assert.equal(speeds([100,85],{},peers.map(p=>({...p,v:40000}))).flag,'투입적기')
})

test('only a fresh continuous comparison ending within the latest 24h gives a signal', () => {
  const edge=run([[30,0],[6.5,2350],[6,2450]])
  assert.equal(edge.vph,200)
  assert.equal(edge.trend,'급상승')
  assert.equal(edge.recentCount,2)
  const over=run([[24+1/3600,0],[0.5,2350],[0,2450]])
  assert.equal(over.recentCount,1)
  assert.equal(over.vph,200)
  assert.equal(over.trend,'미표시')
  assert.equal(over.provisional,false)
  assert.match(over.status,/2개/)
  const stale=run([[12,0],[7,1000],[6+1/3600,2000]])
  assert.equal(stale.provisional,false)
  assert.equal(stale.vph,null)
  assert.equal(stale.trend,'미표시')
  const corrected=run([[16,0],[1,1000],[0.75,900],[0,1800]])
  assert.equal(corrected.recentCount,1)
  assert.equal(corrected.trend,'미표시')
})

test('single observation, missing totals, invalid timestamps and counter changes', () => {
  for (const v of [
    run([[0,123]]), run([[1,100],[0,90]]), run([[24,100],[0,300]]),
    run([[0.2,100],[0,310]]), run([[0,100],[-1,300]]),
    run([[1,100],[0,310]],{last:'invalid'}), run([[1,100],[0,100]],{v:null})
  ]) {
    assert.equal(v.vph,null)
    assert.equal(v.trend,'미표시')
    assert.equal(v.flag,'미표시')
    assert.ok(v.status)
  }
  assert.equal(run([[1,0],[0,0]]).vph,0)
  assert.equal(run([[1,0],[0,0]]).engagement,null)
  assert.equal(run([[1,0],[0,10]],{likes:0,comments:0}).engagement,null)
  assert.equal(run([[1,0],[0,10]],{likes:null,comments:1}).engagement,null)
  assert.equal(run([[1,0],[0,10]],{likes:1,comments:0}).engagement,10)
})

test('catalog and live endpoints can overlap without future or foreign-channel data', () => {
  const archive = {...defaultRow, first:k(2), old:116000, last:k(1), v:118000}
  const live = {...defaultRow, first:k(0), old:120000}
  const calc = core.create(model,[archive,live])
  assert.equal(calc(live).vph,2000)
  assert.equal(calc(live).observedN,3)
  assert.equal(calc(archive).observedN,2)
  const mismatch = {...archive,channelId:'UC'+'Z'.repeat(22)}
  assert.equal(core.create(model,[mismatch,live])(live).vph,null)
})

test('hour-normalized irregular readings, downsampling gaps, and a stale end', () => {
  const v = run([[8,100],[2,200],[1.5,450],[1,700],[1/3,710],[0,750]])
  assert.equal(v.intervals.length,4)
  assert.equal(v.intervals[0].vph,100/6)
  assert.equal(v.intervals[1].vph,500)
  assert.equal(v.vph,50)
  assert.equal(v.trend,'하락')
  assert.equal(run([[1.5,100],[0,700]]).vph,400)
  assert.equal(run([[0.5,100],[0,700]]).vph,1200)
  const stale = run([[11,0],[10,1000],[9,4000],[8,5000]])
  assert.equal(stale.fresh,false)
  assert.equal(stale.vph,null)
  assert.equal(stale.trend,'미표시')
  assert.equal(stale.flag,'미표시')
  assert.equal(stale.intervals.at(-1).vph,1000)
})

test('corrections and gaps reset the peak; cached endpoints win duplicates', () => {
  for (const points of [
    [[4,0],[3,20000],[2,19000],[1,20000],[0,20500]],
    [[30,0],[29,20000],[2,21000],[1,22000],[0,22500]]
  ]) {
    const v = run(points)
    assert.equal(v.peak,1000)
    assert.equal(v.vph,500)
    assert.equal(v.trend,'하락')
    assert.equal(v.provisional,true)
    assert.equal(v.intervals[1].vph,null)
  }
  const correction = run([[1,100],[0.5,200],[0.4,190],[0,240]])
  assert.equal(correction.vph,null)
  const v = run([[2,20],[0,100]],{},[],{timeline:{[id]:[
    [k(0),9],[k(-1),500],[k(1),40],[k(1),60],['invalid',1],[k(2),12]
  ]}})
  assert.equal(v.vph,40)
  assert.equal(v.observedN,3)
  assert.equal(v.intervals[0].delta,40)
})

test('other channels, long videos, stale peers, duplicate IDs and missing IDs are excluded', () => {
  const other = [...peers, peers[0], {...defaultRow,v:888888},
    {...defaultRow,id:'other1',channelId:'UC'+'B'.repeat(22)},
    {...defaultRow,id:'other2',channelId:''},
    {...defaultRow,id:'other3',kind:'regular'},
    {...defaultRow,id:'other4',last:k(721)},
    {...defaultRow,id:'other5',d:181}]
  const v = speeds([500,3000,1500],{},other)
  assert.equal(v.sampleN,3)
  assert.equal(v.avg,20000)
  const absent = speeds([500,3000,1500],{channelId:''})
  assert.equal(absent.multiple,null)
  assert.equal(absent.flag,'미표시')
  const short = speeds([500,3000,1500],{channelId:'',kind:'',d:0},peers,{
    channel_map:{[id]:cid}, video_formats:{[id]:[20,'short']}
  })
  assert.equal(short.multiple,6)
  const limited = speeds([500,3000,1500],{},peers.slice(0,2))
  assert.equal(limited.sampleN,2)
  assert.equal(limited.avg,null)
  assert.equal(limited.flag,'미표시')
  const old = Array.from({length:22},(_,i)=>({...peers[0],id:'a'+i,v:100+i,last:k(i+1)}))
  assert.equal(speeds([20,30,60],{},old).avg,109.5)
})

test('thresholds, 48-hour priority, old peaks, positive and negative controls', () => {
  assert.equal(speeds([100,200,1500]).flag,'폭주정점-보류')
  assert.equal(speeds([100,200,1500]).trend,'급상승')
  assert.equal(speeds([100,2000,1900]).trend,'정점유지')
  assert.equal(speeds([100,2000,1600]).trend,'둔화')
  assert.equal(speeds([100,2000,1600],{pub:at(48).toISOString()}).flag,'초기신작-관찰')
  assert.equal(speeds([100,200,1500],{pub:''}).flag,'미표시')
  assert.equal(speeds([100,200,1500],{kind:'regular'}).flag,'미표시')
  assert.equal(speeds([100,200,1500],{},peers,{video_formats:{[id]:[40,'live']}}).flag,'미표시')
  assert.equal(speeds([100,100,80],{pub:at(120).toISOString(),v:9900}).flag,'저성과-후순위')
  assert.equal(speeds([100,100,80],{pub:at(119).toISOString(),v:9900}).flag,'미표시')
  assert.equal(speeds([1000,400,300,260,210]).flag,'미표시')
  assert.equal(speeds([1000,400,0]).flag,'미표시')
  assert.equal(speeds([1,2,4]).trend,'미표시')
  assert.equal(speeds([1000,0,0,0]).trend,'둔화')
  assert.equal(speeds([1000,0,0,0]).flag,'미표시')
  assert.equal(speeds([3000,...Array(24).fill(100)]).peak,100)
})

test('short change, long net rate and current VPH remain independent', () => {
  const old = {pub:at(9000).toISOString()}
  const v = run([[219,1015143],[11/60,1023257],[0,1023357]],old)
  assert.equal(v.lastChange.start,k(11/60))
  assert.equal(v.lastChange.end,k(0))
  assert.equal(v.lastChange.delta,100)
  assert.equal(v.lastChange.hours,11/60)
  assert.equal(v.longWindow.start,k(219))
  assert.equal(v.longWindow.end,k(0))
  assert.equal(v.longWindow.hours,219)
  assert.equal(v.longWindow.delta,8214)
  assert.equal(v.longWindow.vph,8214/219)
  assert.equal(v.vph,null)
  assert.equal(v.peak,null)
  assert.equal(v.trend,'미표시')
  assert.equal(v.flag,'미표시')
  assert.equal(run([[0,120]]).lastChange,null)
  assert.equal(run([[24,200],[0,100]]).lastChange.delta,-100)
  assert.equal(run([[24,200],[0,100]]).longWindow,null)
  assert.equal(run([[24,100],[0,100]]).longWindow.vph,0)
  assert.equal(run([[23,100],[0,500]]).longWindow,null)
  assert.equal(run([[721,100],[0,800]],old).longWindow,null)
  assert.equal(run([[720,100],[0,800]],old).longWindow.hours,720)
  const recent = run([[192,10],[167,30],[30,50],[1,240],[0,250]],old)
  assert.equal(recent.longWindow.hours,167)
  assert.equal(recent.vph,10)
})

test('match actual historical readings by age at measurement, including a stale target', () => {
  const older = peers.map((a,i)=>({...a,pub:at(240).toISOString(),first:k(204),
    old:1000*(i+1),v:500000}))
  const timeline = {[older[1].id]:[[k(199),11000],[k(200),5000],[k(-1),1000000]]}
  const v = run([[8,120000]],{pub:at(48).toISOString()},[...older,older[0]],{timeline})
  assert.equal(v.ageHours,48)
  assert.equal(v.observedAgeHours,40)
  assert.equal(v.matched.length,3)
  assert.equal(v.matched[1].stamp,k(200))
  assert.equal(v.matched[1].ageHours,40)
  assert.equal(v.matched[1].views,5000)
  assert.equal(v.ageAvg,3000)
  assert.equal(v.ageMultiple,40)
  assert.equal(v.multiple,0.24)
})

test('cumulative outliers do not decide timing without sufficient matched shorts', () => {
  const clip = speeds([500,3000,1500],{pub:at(349*24).toISOString()})
  assert.equal(clip.multiple,6)
  assert.equal(clip.ageMultiple,null)
  assert.equal(clip.ageAvg,null)
  assert.equal(clip.matched.length,0)
  assert.equal(clip.flag,'미표시')
  const young = speeds([500,3000,1500],{},[...peers.slice(0,2),{...peers[2],pub:''}])
  assert.equal(young.matched.length,2)
  assert.equal(young.ageAvg,null)
  assert.equal(young.flag,'미표시')
  const old = speeds([100,100,80],{pub:at(121).toISOString(),v:9900})
  assert.equal(old.flag,'미표시')
  const zero = speeds([500,3000,1500],{},peers.map(a=>({...a,v:0})))
  assert.equal(zero.ageAvg,0)
  assert.equal(zero.ageMultiple,null)
  assert.equal(zero.flag,'미표시')
  const historical = peers.map(a=>({...a,pub:at(240).toISOString(),first:k(144),old:10000,v:500000}))
  const matched = speeds([500,3000,1500],{},historical)
  assert.equal(matched.ageMultiple,12)
  assert.equal(matched.multiple,0.24)
  assert.equal(matched.flag,'투입적기')
})

test('apply seven-day cap, deduplicate peers and enforce observation constraints', () => {
  const older = peers.map(a=>({...a,pub:at(1200-168).toISOString(),first:k(0)}))
  const candidates = [...older,older[0],{...older[0],id:'bad',pub:at(1031).toISOString()},
    {...older[0],id:'invalid',pub:at(-1).toISOString()},
    {...older[0],id:'future',last:k(-2)}, {...older[0],id:'missing',pub:''},
    {...older[0],id:'regular',kind:'regular'}, {...older[0],id:'other',channelId:'UC'+'B'.repeat(22)}]
  const v = run([[0,120000]],{pub:at(1200).toISOString()},candidates)
  assert.equal(v.matched.length,3)
  assert.equal(v.ageMultiple,6)
  const large = Array.from({length:25},(_,i)=>({...older[0],id:'v'+String(i).padStart(10,'0')}))
  assert.equal(run([[0,120000]],{pub:at(1200).toISOString()},large).matched.length,20)
  assert.equal(run([[0,120000]],{pub:''}).observedAgeHours,null)
})

test('cumulative curve aligns each actual observation by elapsed age and preserves the source', () => {
  const a = Object.freeze({...defaultRow, pub:at(48).toISOString(), first:k(44), old:80, last:k(8), v:1200})
  const group = peers.map((r,i) => ({...r, pub:at(240).toISOString(), first:k(236), old:(i+1)*10, v:90000}))
  const timeline = {[a.id]:[[k(50),1],[k(28),500],[k(28),470],[k(8),5000],[k(2),8000]]}
  group.forEach((peer,i) => {
    timeline[peer.id] = [[k(199),6000],[k(200),(i+1)*400]]
    if (i < 2) timeline[peer.id].push([k(220),200])
  })
  const snapshots = JSON.stringify(timeline)
  const calc = core.create({...model,timeline},[a,...group,group[0],
    {...group[0],id:'wrong',channelId:'UC'+'Z'.repeat(22)},
    {...group[0],id:'other',kind:'regular'}])
  const curve = calc.curve(a)
  assert.equal(curve.published,+at(48))
  assert.deepEqual(Array.from(curve.points,p=>({...p})),[
    {time:+at(44),stamp:k(44),views:80,average:20,samples:3},
    {time:+at(28),stamp:k(28),views:470,average:null,samples:2},
    {time:+at(8),stamp:k(8),views:1200,average:800,samples:3}
  ])
  const v = calc(a)
  assert.equal(curve.points.at(-1).average,v.ageAvg)
  assert.equal(curve.points.at(-1).samples,v.matched.length)
  assert.notEqual(curve.points[0],v.observations[0])
  assert.equal('average' in v.observations[0],false)
  assert.equal(JSON.stringify(timeline),snapshots)
})

test('one-point curve distinguishes measured zero from insufficient or unverified peers', () => {
  const a = {...defaultRow, first:k(0), old:0, v:0, pub:k(96)}
  const group = peers.map(r=>({...r, first:k(0), old:0, v:0}))
  const calc = core.create(model,[a,...group])
  const curve = calc.curve(a)
  assert.equal(curve.points.length,1)
  assert.equal(curve.published,+at(96))
  assert.equal(curve.points[0].views,0)
  assert.equal(curve.points[0].samples,3)
  assert.equal(curve.points[0].average,0)
  assert.equal(calc(a).ageMultiple,null)
  const sparse = core.create(model,[a,...group.slice(0,2)]).curve(a).points[0]
  assert.equal(sparse.average,null)
  assert.equal(sparse.samples,2)
  for (const target of [{...a,kind:'unknown'},{...a,channelId:''}]) {
    const single = core.create(model,[target,...group]).curve(target).points[0]
    assert.equal(single.average,null)
    assert.equal(single.samples,0)
  }
})

test('unknown upload date retains actual points only, invalid observation windows stay empty', () => {
  for (const pub of ['', 'invalid', undefined]) {
    const a = {...defaultRow,pub}
    const curve = core.create(model,[a,...peers]).curve(a)
    assert.equal(curve.published,null)
    assert.equal(curve.points.length,2)
    assert(curve.points.every(p=>p.samples===0 && p.average===null))
  }
  for (const change of [{pub:at(-1).toISOString()},{last:k(-1)},{v:null}]) {
    const a = {...defaultRow,...change}
    const curve = core.create(model,[a,...peers]).curve(a)
    assert.equal(curve.published,null)
    assert.equal(curve.points.length,0)
  }
})
