// Catalogue-only discovery. A product mention is not evidence of a YouTube shop tag.
const SPRelated = (() => {
  const clean = text => String(text ?? '').normalize('NFKC').replace(/https?:\/\/\S+/giu, ' ')
    .replace(/[\u200b-\u200f\ufeff]/g, '').trim().toLowerCase()
  const key = word => clean(word).replace(/[#\s_]+/g, '')
  const labels = [
    ['뷰티', '립밤 립글로스 립글로우 립스틱 립플럼퍼 립틴트 립라이너 틴트 쿠션 팩트 파운데이션 컨실러 베이스메이크업 파우더 블러셔 아이섀도 마스카라 아이라이너 아이브로우 속눈썹 뷰러 메이크업브러시 선크림 선스틱 토너 클렌징 앰플 에센스 샴푸 트리트먼트 헤어오일 향수 핸드크림 수분크림 목주름크림 아이크림 보습크림 마스크팩 화장품 피부관리기 고데기 헤어드라이어 손거울 머리빗 헤어미스트'],
    ['패션', '가방 데일리백 백팩 토트백 숄더백 크로스백 에코백 파우치 지갑 운동화 스니커즈 슬리퍼 구두 목걸이 귀걸이 팔찌 반지 선글라스 볼캡 티셔츠 기본티 맨투맨 셔츠 니트 패딩 트위드 재킷 자켓 청바지 슬랙스 잠옷 레깅스 신발 모자'],
    ['생활', '스팀다리미 다리미 청소기 공기청정기 에어프라이어 프라이팬 후라이팬 냄비 텀블러 찜기 밀폐용기 세탁기 건조기 식기세척기 가습기 제습기 커피머신 믹서기 전자레인지 수납함 정리함 옷걸이 치약 칫솔 가글 스프레이 물티슈 주방세제 세탁세제 수세미 장난감 볼펜 만년필'],
    ['식품', '아귀포 육포 호떡 견과류 마카다미아 간식 과자 초콜릿 아이스크림 피스타치오 그래놀라 단백질바 영양제 비타민 간장 올리브유 참기름 프로폴리스'],
    ['디지털', '충전기 보조배터리 멀티어댑터 무선이어폰 이어폰 에어팟 헤드폰 노트북 스마트워치 키보드 마우스 휴대폰케이스 맥세이프'],
  ]
  const tagHints = ['추천템','꿀템','살림템','찐템','애정템','애착템','최애템','쇼핑템','뷰티템','인생템','쇼핑리스트','내돈내산','공동구매','구매후기','왓츠인마이백','구매링크','다이소추천','올리브영추천','쿠팡추천','올영세일','올영추천']
  const products = new Map(labels.flatMap(([category, names]) => names.split(' ').map(name => [name, category])))
  for(const [category, words] of [
    ['뷰티','세럼 립크림 크림 립오일 미스트 헤어에센스'],
    ['생활','먼지털이 청소용품 청소포 돌돌이'],
    ['패션','겨울옷 후리스 플리스 이브닝백 바지 핸드백'],
  ])for(const word of words.split(' '))products.set(word,category)
  const byLength = arr => Array.from(arr).sort((a,b) => b.length-a.length)
  const productRE = new RegExp(byLength(products.keys()).join('|'), 'gu')
  const aliases = new Map(Object.entries({후라이팬:'프라이팬',자켓:'재킷',립틴트:'틴트',스팀다리미:'다리미',데일리백:'가방',karina:'카리나',jangwonyoung:'장원영',anyujin:'안유진'}))
  const people = '김숙 김남일 안정환 손태영 황보라 공효진 강주은 엄지원 전혜빈 엄정화 오연수 장윤정 김완선 수지 한혜연 조서형 정국 최유라 장원영 안유진 카리나 윈터 지젤 닝닝 에이티즈 백지영 지수 차예련 주상욱 최은경 최화정 이서진 고현정 김희애 이사배 안은진 정소민 김지원 이효리 송혜교 제니 아이유 유재석 채정안 송은이 이시안 설현 한소희 박보영 태연 이영자 유인나'.split(' ')
  people.push(...'김나영 이영애 전지현 윤미라 이현이 주우재 김새롬 조혜련 서인영 빽가 홍혜걸 장영란 한혜진 차승원 이시영 박나래 이국주 신봉선 이지혜 신세경 덱스 장도연 성시경'.split(' '))
  const peopleRE = new RegExp('(?<![가-힣a-z])(?:에스파|아이브|블랙핑크|방탄소년단)?(' + people.join('|') + '|karina|jangwonyoung|anyujin)(?=님|씨|이|가|을|를|도|의|한테|에게|은|는|와|과|처럼|추천|애용|최애|찐템|템|[ㄱ-ㅎ]|[^가-힣a-z]|$|'+productRE.source+')', 'gu')
  const stop = new Set(('short shorts youtubeshorts ytshorts youtube reel reels tiktok viral video videos trending trend daily fyp fypシ kpop idol korea korean funny comedy asmr edit meme shortsfeed vlog 쇼츠 숏츠 숏폼 릴스 유튜브 유튜브쇼츠 추천 추천템 꿀템 살림템 찐템 추천영상 알고리즘 알고리즘떠라 인기 급상승 대박 이슈 아이돌 연예인 연예인템 연예인추천템 일상 브이로그 광고 유료광고 광고아님 내돈내산 정보 꿀팁 리뷰 쇼핑 쇼핑쇼츠 뷰티 메이크업 화장품 다이소 올리브영 쿠팡 올영 요즘 진짜 이런 의외로 이게 보이면 이거 이것 이것도 하나 역대급 역대급으로').split(' '))
  // These words can describe a search group, but by themselves prove no shared subject.
  const topicWords = new Set(['올리브영','다이소','올영','쿠팡','쇼핑','뷰티','연예인템','연예인추천템','메이크업','화장품'])
  const tags = text => Array.from(text.matchAll(/#([\p{L}\p{N}_]{2,40})(?![\p{L}\p{N}_])/gu), m=>m[1])
  const named = new Set(people)
  const title = a => clean(a?.t)
  function merchandise(text) {
    // Split compounds with spaces in product names, not arbitrary syllables across a title.
    text = text.replace(/(스팀|목주름|수분|보조|멀티|핸드|헤어|립)\s+(다리미|크림|배터리|어댑터|미스트|오일|밤)/gu, '$1$2')
      .replace(/(겨울|청소|헤어|먼지)\s+(옷|용품|에센스|털이)/gu,'$1$2')
      .replace(/모자이크|모자라|반지의\s*제왕|구두점|마우스피스|팩트\s*체크|막바지|미스터리|미스트롯/gu, ' ')
    const items=[]
    for(const {index,0:word} of text.matchAll(productRE)){
      // A contrast such as "립밤 대신" is not the product being recommended.
      if(/^\s*(?:을|를|이|가)?\s*(?:대신|말고|아닌|아니라)/u.test(text.slice(index+word.length)))continue
      if(/^(?:가방|파우치|핸드백|백팩)$/.test(word)&&/^\s*(?:안에|속|에서)/.test(text.slice(index+word.length)))continue
      if(word==='크림'&&(!/바르|발라|피부|보습|뷰티|화장|얼굴|입술|립밤/u.test(text)||/생크림|크림빵|크림치즈|크림소스/u.test(text)))continue
      items.push(word)
    }
    return items
  }
  function shopping(a) {
    const text=title(a), [matched] = merchandise(text)
    if (matched) return {category:products.get(matched), matched}
    const compact=text.replace(/\s+/g,'')
    const hint=tagHints.find(w=>compact.includes(w))
    return hint ? {category:'추천·쇼핑', matched:hint} : null
  }
  function collectible(raw) {
    let word=raw.trim().replace(/^#+/,'').replace(/\s+/g,' ')
    if (!/^[\p{L}\p{N}][\p{L}\p{N}_ -]{1,39}$/u.test(word) || !/\p{L}/u.test(word)) return ''
    // Some old collection labels contain the first word of the title with a particle.
    const stem=word.replace(/(?:님으로|에서|이가|의|이|가|은|는|을|를|도)$/u,'')
    if (named.has(stem) || ['다이소','올리브영','쿠팡','의사','유진'].includes(stem)) word=stem
    if (/^\S+(?:버린|화된|해주는|하는|하면|였던)$/u.test(word)) return ''
    return stop.has(key(word)) && !topicWords.has(word) ? '' : word
  }
  function names(text){
    const result=new Set()
    for(const [,name] of text.matchAll(peopleRE)){
      if(name==='지수'&&/코스피|주식|나스닥|지수함수|혈당|경제지표|소비자물가|코스닥/.test(text))continue
      if(name==='수지'&&/(무역|경상|인조|합성)\s*수지/.test(text))continue
      result.add(aliases.get(name)||name)
    }
    return [...result]
  }
  function concepts(text) {
    const terms=new Map()
    function put(term, weight) {
      const label=aliases.get(term) || term
      if (label && !stop.has(label)) terms.set(label,Math.max(terms.get(label)||0, weight))
    }
    for (const name of names(text)) put(name,4)
    for (const word of merchandise(text)) put(word,6)
    for (const tag of tags(text).slice(0,16)) {
      if (tag.length<3 || /^\d+$/.test(tag) || /(?:추천템|꿀템|쇼츠|shorts?|리뷰|추천|일상|명언|꿀팁)$/u.test(tag)) continue
      put(tag,3)
    }
    return terms
  }
  const channelID = value => typeof value==='string' && /^UC[\w-]{22}$/.test(value)
  const valid = a => a && typeof a.id==='string' && a.id && Number.isSafeInteger(a.v) && a.v>=0
  const size = n => Number.isFinite(n) ? Math.max(0, Math.trunc(n)) : 0
  function create(items, channelMap={}) {
    const unique=new Map()
    for(const a of items) {
      if(!valid(a)) continue
      const old=unique.get(a.id)
      if(!old || (a.last||'')>(old.last||'')) unique.set(a.id,a)
    }
    let index, summary
    function prepare() {
      if(index) return
      index=new Map()
      const groups=new Map()
      for(const a of unique.values()) {
        const text=title(a)
        for(const [term] of concepts(text)) {
          if(!index.has(term)) index.set(term,[])
          index.get(term).push(a)
        }
        const words=new Map()
        const seeds=clean(a.k).split(/[|,;#]/gu)
        for(const raw of [...seeds,...tags(text)]) {
          const w=collectible(raw)
          if(w) words.set(key(w),w)
        }
        const channel=channelID(a.channelId) ? a.channelId : channelMap?.[a.id]
        for(const [id,word] of words) {
          if(!groups.has(id)) groups.set(id,{word,items:[],ids:new Set()})
          const g=groups.get(id)
          g.items.push(a)
          if(channelID(channel)) g.ids.add(channel)
        }
      }
      summary=[]
      for(const g of groups.values()) {
        const videos=g.items.length
        g.items.sort((a,b)=>b.v-a.v || a.id.localeCompare(b.id))
        const mid=Math.floor(videos/2), median=(g.items[mid].v+g.items[Math.floor((videos-1)/2)].v)/2
        summary.push({word:g.word, videos, channels:g.ids.size, median, top:g.items[0]})
      }
      summary.sort((a,b)=>b.videos-a.videos || b.channels-a.channels || b.median-a.median || a.word.localeCompare(b.word,'ko'))
    }
    function near(a,limit=2) {
      if(!a?.id || !size(limit)) return []
      const terms=concepts(title(a))
      if(!terms.size) return []
      prepare()
      const candidates=new Map()
      for(const [word,weight] of terms) {
        const matches=index.get(word)
        if(!matches || (weight===3 && matches.length>Math.max(10,unique.size*0.08))) continue
        for(const b of matches) {
          if(b.id===a.id || !b.v) continue
          if(!candidates.has(b.id)) candidates.set(b.id,{a:b, matches:[], score:0})
          const c=candidates.get(b.id)
          c.matches.push(word)
          c.score+=weight
        }
      }
      return Array.from(candidates.values()).sort((x,y)=>y.score-x.score || y.a.v-x.a.v || x.a.id.localeCompare(y.a.id))
        .slice(0,size(limit)).map(c=>({a:c.a, match:c.matches.slice(0,2).join(' · ')}))
    }
    function keywords(query='',limit=8) {
      if(!size(limit)) return []
      prepare()
      const q=key(query)
      if(!q) return String(query).trim() ? [] : summary.slice(0,size(limit))
      const found=summary.filter(x=>key(x.word).includes(q))
      const exact=found.findIndex(x=>key(x.word)===q)
      if(exact>0) found.unshift(...found.splice(exact,1))
      return found.slice(0,size(limit))
    }
    return {near,keywords}
  }
  return {shopping,create,peopleFor:a=>names(title(a))}
})();
