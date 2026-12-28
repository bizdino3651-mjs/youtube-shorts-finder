// Run from the repository root with node test_trending.cjs. No API key or account needed.

const fs=require('fs'), vm=require('vm'), assert=require('assert')
let h=fs.readFileSync("index.html","utf8")
let script=h.split('<script>')[1].split('</script>')[0].replace('/* DISCOVER */',fs.readFileSync('discover.js','utf8'))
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
