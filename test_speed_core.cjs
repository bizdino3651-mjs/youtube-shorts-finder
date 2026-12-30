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

test('delayed collections use actual hours and do not mix incompatible windows', () => {
  const v = run([[22,100],[14,8100],[6,24100],[0,30100]])
  assert.equal(v.vph,1000)
  assert.equal(v.peak,2000)
  assert.equal(v.trend,'하락')
  assert.equal(v.intervals.at(-1).wide,true)
  assert.equal(run([[13,1],[0,500]]).vph,null)
  assert.equal(run([[12,0],[0,600]]).vph,50)
  assert.equal(run([[12,100],[6,90],[0,60]]).vph,null)
  assert.equal(run([[9,100],[7,200],[5,500],[0,600]]).trend,'미표시')
  assert.equal(run([[18,100],[8,2000],[4,10000],[0,10500]]).trend,'미표시')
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
  assert.equal(v.intervals.length,3)
  assert.equal(v.intervals[0].vph,null)
  assert.equal(v.intervals[1].vph,500)
  assert.equal(v.vph,50)
  assert.equal(v.trend,'미표시')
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
    [[10,0],[9,20000],[2,21000],[1,22000],[0,22500]]
  ]) {
    const v = run(points)
    assert.equal(v.peak,1000)
    assert.equal(v.vph,500)
    assert.equal(v.trend,'미표시')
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
