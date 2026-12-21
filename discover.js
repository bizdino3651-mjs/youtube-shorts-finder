// 숏파 · 탐색, 검색, 급등 영상, 랭킹. Archive dates are observation dates.
const finderViews = (() => {
  const css = `<style>
  .fd {color:#0f172a;word-break:keep-all;overflow-wrap:anywhere}
  .fd .panel{padding:26px;border-radius:28px;margin:0 0 22px}
  .fd .fd-block + .fd-block{border-top:1px solid #f1f5f9;margin-top:27px;padding-top:25px}
  .fd .fd-block h3{color:#8594a9;font-size:14px;margin:0 0 12px;font-weight:750}
  .fd .fd-block:first-child h3{margin-bottom:23px}
  .fd .fd-split{display:grid;grid-template-columns:1fr 1fr;gap:25px}
  .fd .fd-choices{display:flex;flex-wrap:wrap;gap:9px}
  .fd .fd-choices button{padding:10px 17px;border-radius:99px;font-size:15.5px;line-height:1.5;background:#f8fafc;color:#64748b;border:1px solid #edf0f5;font-weight:700}
  .fd .fd-choices button[aria-pressed=true]{background:linear-gradient(125deg,#6265ed,#3b82f6);box-shadow:0 4px 16px #5458dd45;color:#fff;border-color:transparent}
  .fd .fd-topic button{background:var(--wash);color:var(--tone);border-color:color-mix(in srgb,var(--tone) 16%,white)}
  .fd .fd-topic button[aria-pressed=true]{background:linear-gradient(125deg,#8b5cf6,#de44a8)}
  .fd .fd-sf{padding:35px}
  .fd .fd-input{display:flex;align-items:center;position:relative;flex:1;min-width:0}
  .fd .fd-input svg{position:absolute;left:17px;pointer-events:none;color:#8493a9;width:20px;height:20px}
  .fd .fd-input input{margin:0;padding:17px 14px 17px 54px;border-radius:18px;min-width:0;font-size:18px;font-weight:600}
  .fd .fd-input input::placeholder{color:#94a3b8}
  .fd .fd-sf .primary{height:63px;border-radius:18px;background:linear-gradient(115deg,#8b5cf6,#ea4897);box-shadow:0 9px 22px #8652ef55}
  .fd .fd-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:18px;margin:26px 0 27px}
  .fd label{font-size:14px;color:#64748b;font-weight:650}
  .fd select{height:50px;padding:0 10px;min-width:0;cursor:pointer}
  .fd .fd-inline,.fd .fd-toolbar,.fd .fd-line{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
  .fd .fd-toolbar{padding:13px 17px;border-radius:17px;gap:14px}
  .fd .fd-dense .fd-choices{gap:6px}
  .fd .fd-dense .fd-choices button,.fd .fd-refresh{padding:7px 13px;border-radius:9px;background:#fff;font-weight:700;font-size:13px;border:1px solid #ecf0f4;box-shadow:0 1px 2px #0f172a05;color:#57677e}
  .fd .fd-dense .fd-choices button[aria-pressed=true]{background:#1e293b;box-shadow:none;color:white;border-color:#1e293b}
  .fd .fd-refresh{font-size:12px;padding:7px 11px}
  .fd .fd-rank-intro{background:linear-gradient(120deg,#7c3aed,#db2777);border-radius:18px;padding:19px 22px;color:white;margin-bottom:22px}
  .fd .fd-rank-intro h2{font-size:18px;font-weight:800;margin-bottom:6px}
  .fd .fd-rank-intro small{display:block;font-size:12px;line-height:1.5;margin-top:10px;color:#fff;opacity:.88}
  .fd .fd-rank-panel{border-radius:19px;padding:18px 22px}
  .fd .fd-line{gap:11px;margin-bottom:13px}
  .fd .fd-line:last-child{border-top:1px solid #f1f5f9;margin:0;padding-top:13px}
  .fd .fd-line>small{font-weight:650;color:#8795a9;width:43px;font-size:12px}
  .fd .fd-line select,.fd .fd-line input{height:36px;font-size:13px;border-radius:10px;margin:0}
  .fd .fd-line select{width:133px}
  .fd .fd-line .fd-input{flex:1 1 160px;max-width:360px}
  .fd .fd-line .fd-input input{padding-left:34px}
  .fd .fd-line .fd-input svg{left:10px;width:14px;height:14px}
  .fd .fd-right{margin-left:auto}.fd .fd-note{font-size:13px;color:#64748b;line-height:1.65}
  .fd .fd-board{display:grid;grid-template-columns:repeat(auto-fill,minmax(138px,1fr));gap:15px;margin-top:18px}
  .fd .fd-tile{min-width:0;border-radius:17px;background:white;overflow:hidden;box-shadow:0 1px 4px #0f172a14;position:relative}
  .fd .fd-picture{display:block;position:relative;background:#172036;aspect-ratio:9/14;overflow:hidden}
  .fd .fd-picture img{width:100%;height:100%;object-fit:cover;position:absolute;inset:0;transition:transform .2s}
  .fd .fd-picture:hover img{transform:scale(1.05)}.fd .fd-picture time{position:absolute;bottom:8px;right:7px;border-radius:6px;background:#0f172ac9;color:#fff;font-size:11px;padding:2px 6px}
  .fd .fd-tile .star{position:absolute;top:9px;right:8px;width:30px;height:30px}
  .fd .fd-tile .star svg{width:16px;height:16px}
  .fd .fd-cap{padding:11px}.fd .fd-cap button{padding:0;text-align:left;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;font-size:14px;line-height:1.5;width:100%;overflow-wrap:anywhere}
  .fd .fd-cap small{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:12px;margin:5px 0}
  .fd .fd-cap b{font-size:13px}.fd .fd-cap em{display:block;font-size:12px;color:#c2410c;font-style:normal}
  .fd .fd-list{margin-top:15px;padding:4px 20px}
  .fd .fd-channel{display:grid;grid-template-columns:30px minmax(130px,1fr) minmax(100px,auto) minmax(100px,auto) auto;gap:18px;align-items:center;padding:17px 0}
  .fd .fd-channel + .fd-channel{border-top:1px solid #f1f5f9}
  .fd .fd-channel>strong{color:#94a3b8;text-align:center}
  .fd .fd-channel>button:not(.star){padding:0;text-align:left;display:flex;align-items:center;gap:12px;min-width:0;overflow-wrap:anywhere}
  .fd .fd-channel img{width:53px;height:53px;object-fit:cover;border-radius:13px}
  .fd .fd-channel small{display:block;font-size:12px;text-align:inherit}
  .fd .fd-measure{text-align:right;font-weight:700;font-size:14px}
  .fd .fd-empty{text-align:center;margin-top:16px;padding:37px 16px}.fd .fd-empty p{font-size:14px;margin:7px 0 16px}
  @media(max-width:1120px){.fd .fd-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.fd .fd-line .fd-choices{flex:1}.fd .fd-sf{padding:24px}}
  @media(max-width:710px){.fd .panel{padding:16px;border-radius:17px}.fd .fd-split{grid-template-columns:1fr;gap:18px}.fd .fd-choices{gap:6px}.fd .fd-choices button{padding:7px 11px;font-size:13px}.fd .fd-grid{gap:12px;margin:20px 0}.fd .fd-grid label,.fd select{font-size:13px}.fd .fd-grid select{height:43px;padding:0 5px}.fd .fd-sf .primary{font-size:16px;height:53px;padding:10px}.fd .fd-channel{grid-template-columns:18px 1fr 1fr auto;gap:10px}.fd .fd-channel>strong,.fd .fd-channel .star{grid-row:1/3}.fd .fd-channel .star{grid-column:4}.fd .fd-channel>button:not(.star){grid-column:2/4;font-size:14px}.fd .fd-channel img{display:none}.fd .fd-channel .fd-measure{text-align:left;font-size:12px}.fd .fd-inline{gap:8px}.fd .fd-dense .fd-choices button{font-size:12px;padding:6px 9px}.fd .fd-board{grid-template-columns:repeat(2,minmax(0,1fr));gap:11px}.fd .fd-line>small{width:36px}.fd .fd-input input{font-size:15px;padding-left:38px}.fd .fd-input svg{left:12px;width:16px;height:16px}}
  </style>`;
  const categories = [
    ['전체',/.*/], ['건강/의학',/건강|의학|운동|식단|병원|다이어트|영양/],
    ['영화/드라마 리뷰',/영화|드라마|넷플릭스|무비|영화리뷰/], ['연예인/이슈',/예능|연예|아이돌|이슈|장원영|카리나|김지원|배우|에스파|아이브/],
    ['연예인 추천템',/추천템|애착템|최애템|내돈내산|쇼핑|왓츠인|공항패션|찐템/],
    ['재테크/부동산',/재테크|주식|부동산|투자|아파트|코인/], ['동기부여/명언',/동기부여|명언|성공|인생조언/],
    ['AI/IT 꿀팁',/\bai\b|\bit\b|챗지피티|아이폰|갤럭시|태블릿|인공지능|chatgpt/],
    ['라이프스타일/Vlog',/일상|브이로그|vlog|인테리어|라이프스타일/], ['반려동물',/강아지|고양이|반려|댕댕|냥이|동물|시바견/],
    ['블랙박스/사건사고',/블랙박스|사건|사고|교통/], ['뷰티',/메이크업|뷰티|립밤|틴트|피부|향수|크림|화장|쿠션/],
    ['요리',/요리|레시피|먹방|간식|집밥|맛집/], ['여행',/여행|관광|비행기|호텔|공항/]
  ];
  const palette=['7e22ce','047857','1d4ed8','a21caf','4338ca','b45309','c2410c','0e7490','6d28d9','4d7c0f','be123c','be185d','a16207','0f766e'];
  const regions=['','KR','US','JP','GB','TW','VN','TH','ID'];
  const regionLabels=['전체','KR 한국','US 미국','JP 일본','GB 영국','TW 대만','VN 베트남','TH 태국','ID 인도네시아'];
  const durations=[0,1,7,30,180,365];
  const dateLabels=['전체','최근 24시간','최근 1주일','최근 1개월','최근 6개월','최근 12개월'];
  const maxima=[Infinity,1e4,5e4,1e5,5e5,1e6];
  const thresholds=[0,0,1e4,5e4,1e5,3e5,1e6,Infinity];
  const KST = t => Date.parse(t && t.includes(' ') ? t.replace(' ','T')+'+09:00' : t);
  const byViews=(a,b)=>b.v-a.v;
  const byDaily=(a,b)=>((b.speed??-Infinity)-(a.speed??-Infinity)) || byViews(a,b);
  let s;
  function reset() {
    s={topic:0,mode:0,bracket:0,sort:0,region:0,period:0,source:0,days:0,cap:0,range:0,order:0,
       query:'',channel:'',needle:'',searched:false,limit:12};
  }
  reset();
  function choose(k,v){
    if(k==='mode'&&page===2)s.searched=false;
    if(k==='source' && k in s && s.source!==v) {
      s.days=v?2:0; s.order=0; s.searched=false; s.channel='';
    }
    s[k]=v; s.limit=12; render();
  }
  function chips(k,items,cls=''){
    return `<div class="fd-choices ${cls}">${items.map((label,i)=>`<button type="button" aria-pressed="${s[k]===i}" onclick="finderViews.choose('${k}',${i})" style="--tone:#${palette[i]};--wash:#${palette[i]}0e">${label}</button>`).join('')}</div>`;
  }
  const opts=(k,items)=>items.map((label,i)=>`<option value="${i}" ${i===s[k]?'selected':''}>${label}</option>`).join('');
  const field=(k,title,items)=>`<label>${title}<select name="${k}" onchange="finderViews.draft('${k}',+this.value)">${opts(k,items)}</select></label>`;
  function draft(k,v){s[k]=v;s.searched=false;}
  const empty=(title,desc,action='',label='')=>`<div class="panel fd-empty"><h3>${title}</h3><p>${desc}</p>${action?`<button class="chip on" onclick="${action}">${label}</button>`:''}</div>`;
  const gate=()=>empty('회원 전용 기능','회원 승인과 이용권 확인 후 사용할 수 있습니다.','requireMember()','이용 상태 확인');
  const more=n=>n>s.limit?`<button class="chip more" onclick="finderViews.more()">더 보기　＋</button>`:'';
  const refresh=`<button class="fd-refresh" type="button" onclick="if(requireMember())send('refresh',{})">↻　새로고침</button>`;
  const saveButton=(a,type)=>{
    const yes=mem[type].includes(type==='v'?a.id:a.c);
    return `<button class="star ${yes?'saved':''}" aria-label="${type==='v'?'영상':'채널'} 즐겨찾기 ${yes?'해제':'추가'}" aria-pressed="${yes}" onclick="save(${a.i},'${type}')">${icon(5)}</button>`;
  };
  const labels=categories.map(x=>x[0]);
  const combined=()=>{
    const ids=new Set(liveRows.map(a=>a.id));
    return data.filter(a=>!ids.has(a.id)).concat(liveRows);
  };
  function channel(name){
    go(2);s.channel=name;s.searched=true;render();
  }
  function keyword(word){
    go(2);s.query=word;s.searched=true;render();
  }
  function find(){
    if(!requireMember())return false;
    s.query=$('fd-query').value.trim();s.channel='';s.limit=12;s.searched=true;
    if(s.source){
      if(!s.query){$('fd-query').focus();return false;}
      send('search',{query:s.query,order:['viewCount','date','relevance'][s.order],days:durations[s.days],longform:!!s.mode,region:regions[s.region]||'KR'});
    }else render();
    return false;
  }
  function searchPage(){
    const live=!!s.source;
    const bar=`<form class="panel fd-sf" onsubmit="return finderViews.find()" style="${theme(2)}">
      <div class="fd-dense fd-inline" style="margin-bottom:18px">${chips('source',['저장 데이터','YouTube 실시간'])}
        ${live?chips('mode',['쇼츠','롱폼'])+`<select aria-label="검색 지역" onchange="finderViews.draft('region',+this.value)" style="width:126px;margin:0;height:36px;font-size:13px;padding:0 8px">${opts('region',regionLabels.map((x,i)=>i?x:'기본 · 한국'))}</select>`:''}</div>
      <div class="fd-input">${icon(2)}<input id="fd-query" type="search" maxlength="80" aria-label="쇼츠 검색어" placeholder="검색어를 입력하세요 (예: 장원영 가방, 김지원 립밤)" value="${esc(s.query)}" oninput="finderViews.draft('query',this.value)" ${live?'required':''}></div>
      <div class="fd-grid">
      ${field('days',live?'📅 업로드 일자':'📅 수집 일자',dateLabels)}
      ${field('cap','👥 최대 구독자',['제한 없음','1만 명','5만 명','10만 명','50만 명','100만 명'])}
      ${field('range','👀 조회수 범위',['제한 없음','1만회 미만','1만 ~ 5만회','5만 ~ 10만회','10만 ~ 30만회','30만 ~ 100만회','100만회 이상'])}
      ${field('order','🔀 정렬',live?['조회수 높은순','최신순','관련성순']:['조회수 높은순','최신 수집순','급등순'])}</div>
      <button type="submit" class="primary">🚀　떡상 ${live&&s.mode?'롱폼':'쇼츠'} 발굴 시작</button></form>`;
    if(!s.searched)return bar+`<div class="fd-note">${live?'실시간 검색은 서버의 YouTube API 연결이 필요합니다.':'저장된 영상은 수집일을 기준으로 찾습니다. 구독자 수를 지정하면 해당 정보가 확인된 영상만 표시됩니다.'}</div>`;
    if(!auth)return bar+gate();
    if(live&&liveQuery!==s.query)return bar+`<div class="fd-note">실시간 검색 결과가 아직 없습니다.</div>`;
    const words=s.query.toLowerCase().split(/\s+/);
    const low=thresholds[s.range],high=thresholds[s.range+1];
    const pool=live?liveRows:s.channel||s.cap?combined():data;
    const since=Date.now()-durations[s.days]*864e5;
    let results=pool.filter(a=>(!s.channel||s.channel===a.c)&&
      (live||words.every(w=>a.text.includes(w)))&&(!s.cap||a.sub!=null&&a.sub<=maxima[s.cap])&&
      (!s.range||a.v>=low&&a.v<high)&&(!s.days||live||KST(a.last)>=since));
    if(!live||s.order!==2)results.sort([byViews,(a,b)=>KST(live?b.pub:b.last)-KST(live?a.pub:a.last),byDaily][s.order]);
    return bar+`<div class="fd-inline"><b>검색 결과 ${results.length.toLocaleString()}개</b>
      ${s.channel?`<button class="mini" onclick="finderViews.choose('channel','')">${esc(s.channel)} ×</button>`:''}
      ${s.query?`<button class="mini fd-right ${mem.k.includes(s.query)?'saved':''}" onclick="finderViews.saveQuery()">${icon(5)} 키워드 ${mem.k.includes(s.query)?'저장됨':'저장'}</button>`:''}</div>`+
      (results.length?results.slice(0,s.limit).map(a=>card(a)).join('')+more(results.length):
      empty('조건에 맞는 영상이 없습니다.',s.cap?'구독자 수가 확인된 영상만 포함됩니다. 최대 구독자를 제한 없음으로 바꿔 보세요.':'기간을 넓히거나 다른 검색어로 찾아보세요.','finderViews.clear()','조건 초기화'));
  }
  function trending(){
    const rows=auth?data.filter(a=>(s.mode===2||(s.mode===1?a.d>180:a.d<=180))&&(s.sort!==0||a.speed>0))
      .sort([byDaily,byViews,(a,b)=>b.last.localeCompare(a.last)][s.sort]):[];
    const bar=`<div class="panel fd-dense fd-toolbar">${chips('mode',['쇼츠','롱폼','전체'])}<span style="border-right:1px solid #f1f5f9;height:22px"></span>${chips('sort',['🔥 급등순','👁 조회수순','🕐 최신순'])}<small class="fd-right">${auth?'총 '+rows.length.toLocaleString()+'개':''}</small>${refresh}</div>`;
    if(!auth)return bar+gate();
    if(!rows.length)return bar+empty('표시할 영상이 없습니다.',s.mode===1?'아직 수집한 롱폼이 없습니다. 실시간 검색으로 찾아보세요.':'다른 정렬 조건을 선택해 보세요.',s.mode===1?'finderViews.liveLong()':"finderViews.choose('sort',1)",s.mode===1?'롱폼 검색':'조회수순');
    return bar+`<div class="fd-note">급등순은 첫 수집부터 최근 수집까지의 하루 평균 조회수 증가량, 최신순은 최근 수집일 기준입니다.</div><div class="fd-board">${rows.slice(0,s.limit).map(a=>`<article class="fd-tile"><a class="fd-picture" target="_blank" rel="noopener" href="${esc(link(a))}" aria-label="${esc(a.t)} 유튜브에서 보기"><img loading="lazy" alt="" src="https://i.ytimg.com/vi/${esc(a.id)}/hqdefault.jpg" onerror="this.remove()">${a.d?`<time>${Math.floor(a.d/60)}:${String(a.d%60).padStart(2,'0')}</time>`:''}</a>${saveButton(a,'v')}<div class="fd-cap"><button onclick="analyze(${a.i})">${esc(a.t)}</button><small>${esc(a.c)}</small><b>조회수 ${num(a.v)}회</b>${a.speed==null?'':`<em>${a.speed>0?'+':''}${num(a.speed)}회/일</em>`}</div></article>`).join('')}</div>`+more(rows.length);
  }
  function channelRows(ranking){
    if(!auth)return [];
    const pool=combined(), groups=new Map();
    const since=Date.now()-[0,1,7,30][s.period]*864e5;
    for(const a of pool){
      if(!a.c||!categories[s.topic][1].test(a.text)||!a.c.toLowerCase().includes(s.needle.toLowerCase().trim()))continue;
      if(s.region&&a.country!==regions[s.region]||s.period&&KST(a.last)<since)continue;
      if(s.bracket&&a.sub==null)continue;
      if(ranking){
        if(![true,a.sub<1e6,a.sub<1e5,a.sub<1e4,a.sub>=1e6][s.bracket])continue;
        if(s.mode===1&&a.d>180||s.mode===2&&a.d<=180)continue;
      }else{
        if(![true,a.sub<1e4,a.sub>=1e4&&a.sub<5e4,a.sub>=5e4&&a.sub<=1e5][s.bracket])continue;
        if(s.mode===0&&a.d>180||s.mode===1&&a.d<=180)continue;
      }
      let g=groups.get(a.c);
      if(!g){g={a,n:0,speed:null,sub:null,short:false,long:false};groups.set(a.c,g);}
      g.n++;if(a.v>g.a.v)g.a=a;
      if(a.d>180)g.long=true;else g.short=true;
      if(a.speed!=null)g.speed=(g.speed||0)+a.speed;
      if(a.sub!=null)g.sub=a.sub;
    }
    return [...groups.values()].filter(g=>s.mode!==3||g.short&&g.long)
      .sort((a,b)=>[(b.speed??-Infinity)-(a.speed??-Infinity),b.a.v-a.a.v,(b.sub??-1)-(a.sub??-1)][s.sort]||b.a.v-a.a.v);
  }
  function channels(ranking){
    const groups=channelRows(ranking);
    const line=(label,key,items)=>`<div class="fd-line"><small>${label}</small>${chips(key,items)}</div>`;
    const bar=ranking?`<div class="fd-rank-intro"><h2>지금 뜨는 채널의 조회수가 하루에 얼마나 늘었는지 확인해 보세요</h2>채널을 누르면 수집된 영상과 제작 포인트를 볼 수 있습니다.<small>영상의 첫 수집과 최근 수집 사이 일평균 조회수 변화를 채널명별로 합산합니다. 기간은 최근 수집일 기준이며, 국가와 구독자 필터는 정보가 확인된 영상에만 적용됩니다.</small></div>
      <div class="panel fd-dense fd-rank-panel">
      ${line('국가','region',regionLabels)}
      ${line('기간','period',['전체','24시간','7일','30일'])}
      ${line('형식','mode',['전체','쇼츠','롱폼','혼합'])}
      ${line('구독자','bracket',['전체','100만 미만','10만 미만','1만 미만','100만 이상'])}
      <form class="fd-line" onsubmit="event.preventDefault();finderViews.choose('needle',$('fd-channel-q').value)">
        <small>주제</small><select aria-label="관심 주제" onchange="finderViews.choose('topic',+this.value)">${opts('topic',labels)}</select>
        <div class="fd-input">${icon(2)}<input id="fd-channel-q" type="search" aria-label="채널 이름 검색" value="${esc(s.needle)}" placeholder="채널 이름 검색" onchange="finderViews.choose('needle',this.value)"></div>
        <small class="fd-right" style="width:auto">${auth?'채널 '+groups.length.toLocaleString()+'개':''}</small>${refresh}
      </form></div>`:
      `<div class="panel">
        <div class="fd-block"><h3>관심 주제</h3>${chips('topic',labels,'fd-topic')}</div>
        <div class="fd-block"><h3>영상 타입</h3>${chips('mode',['쇼츠','롱폼'])}</div>
        <div class="fd-block fd-split"><div><h3>구독자 구간</h3>${chips('bracket',['전체','0~1만 명 (급성장)','1만~5만 명','5만~10만 명'])}</div>
        <div><h3>정렬 기준</h3>${chips('sort',['요즘 뜨는 순','조회수 높은 순','구독자 많은 순'])}</div></div></div>`;
    if(!auth)return bar+gate();
    if(!groups.length){
      const long=ranking?s.mode===2:s.mode===1;
      const unavailable=s.region||s.bracket||long;
      return bar+empty('조건에 맞는 채널이 없습니다.',unavailable?'저장 데이터에 없는 국가·구독자 정보나 롱폼은 YouTube 실시간 검색 후 확인할 수 있습니다.':'기간과 주제를 넓혀서 검색해 보세요.',unavailable?long?'finderViews.liveLong()':'finderViews.liveSearch()':'finderViews.clear()',unavailable?'실시간 검색':'조건 초기화');
    }
    return bar+`<div class="fd-note">채널명 기준 ${groups.length.toLocaleString()}개 · 수집 영상의 일평균 조회수 변화 합계 · 구독자 수는 확인된 채널만 표시합니다.</div>
      <div class="panel fd-list">${groups.slice(0,s.limit).map(({a,n,speed,sub},j)=>`<div class="fd-channel">
        <strong>${j+1}</strong>
        <button data-name="${esc(a.c)}" onclick="openChannel(this.dataset.name)"><img loading="lazy" alt="" src="https://i.ytimg.com/vi/${esc(a.id)}/hqdefault.jpg" onerror="this.remove()"><span>${esc(a.c)} ↗<small>영상 ${n}개${sub==null?'':' · 구독자 '+num(sub)+'명'}</small></span></button>
        <div class="fd-measure"><small>일평균 변화</small>${speed==null?'미집계':(speed>0?'+':'')+num(speed)+'회'}</div>
        <div class="fd-measure"><small>최고 조회수</small>${num(a.v)}회</div>
        ${saveButton(a,'c')}</div>`).join('')}</div>`+more(groups.length);
  }
  return {
    reset,channel,keyword,choose,find,draft,
    saveQuery(){if(requireMember())saveKeyword(s.query);},
    clear(){reset();render();},
    more(){s.limit+=12;render();},
    liveLong(){go(2);s.mode=1;choose('source',1);},
    liveSearch(){const reg=s.region;go(2);s.region=reg;choose('source',1);},
    html(){return css+'<section class="fd">'+(page===2?searchPage():page===3?trending():channels(page===4))+'</section>';}
  };
})();
function discover(){return finderViews.html();}
function resetDiscover(){finderViews.reset();}
function openChannel(name){finderViews.channel(name);}
function openKeyword(keyword){finderViews.keyword(keyword);}
