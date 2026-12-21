// 숏파 · 채널 탐색, 영상 검색, 급등 영상, 채널 랭킹
const finderViews = (() => {
  const css = `<style>
  .fd{--fd-ink:#191b2f;--fd-muted:#697087;--fd-line:#e6e7f0;--fd-violet:#6547ee;--fd-soft:#f0edff;--fd-positive:#5d40da;
    container:finder / inline-size;color:var(--fd-ink);word-break:keep-all;overflow-wrap:anywhere;font-size:14px;letter-spacing:-.025em}
  .fd button,.fd select{letter-spacing:inherit}
  .fd button:focus-visible,.fd a:focus-visible{outline:2px solid var(--fd-violet);outline-offset:2px}
  .fd .fd-pane,.fd .fd-tile{background:#fff;border:1px solid var(--fd-line);border-radius:16px;box-shadow:0 2px 4px #28255603}
  .fd .fd-pane{padding:21px 23px;margin-bottom:20px}
  .fd .fd-inline,.fd .fd-row,.fd .fd-opts,.fd .fd-line,.fd .fd-segments,.fd .fd-hint,.fd .fd-caps{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
  .fd .fd-row{justify-content:space-between}
  .fd .fd-opts{gap:7px}
  .fd .fd-filter{display:grid;grid-template-columns:80px minmax(0,1fr);align-items:baseline;gap:12px}
  .fd .fd-filter+.fd-filter{margin-top:13px}
  .fd .fd-filter>span,.fd .fd-grid label{color:#51576e;font-size:13px;font-weight:650}
  .fd .fd-rule{padding-top:16px;border-top:1px solid #eef0f6;margin-top:16px}
  .fd .fd-opts button,.fd .fd-secondary,.fd .fd-reset,.fd .fd-segments button,.fd .fd-submit{
    display:inline-flex;justify-content:center;align-items:center;gap:6px;min-height:33px;font-size:13px;font-weight:600;
    line-height:1.3;padding:7px 13px;border:1px solid var(--fd-line);background:white;border-radius:9px;color:#50556d;cursor:pointer}
  .fd .fd-opts button:hover,.fd .fd-secondary:hover{color:var(--fd-violet);border-color:#c4b9ff;background:#faf9ff;opacity:1;filter:none}
  .fd .fd-opts button[aria-pressed=true],.fd .fd-secondary.saved{color:#5939d7;background:var(--fd-soft);border-color:#dbd3ff;font-weight:750}
  .fd .fd-opts.fd-topics button{border-radius:24px}
  .fd .fd-opts.fd-topics button[aria-pressed=true],.fd .fd-submit{color:#fff;background:var(--fd-violet);border-color:var(--fd-violet);font-weight:700}
  .fd .fd-segments{padding:4px;gap:2px;background:#f3f4f9;border-radius:11px;width:fit-content}
  .fd .fd-segments button{background:transparent;border:0;padding:6px 13px;min-height:30px;color:#646c84;border-radius:8px}
  .fd .fd-segments button[aria-pressed=true]{background:#fff;box-shadow:0 1px 5px #34365f14;color:var(--fd-ink);font-weight:750}
  .fd .fd-reset{color:var(--fd-muted);padding:6px 2px;border:none;background:none;font-weight:550}
  .fd .fd-reset:hover{color:var(--fd-violet)}
  .fd .fd-secondary svg,.fd .fd-reset svg,.fd .fd-submit svg,.fd .fd-hint svg,.fd .fd-caps svg{flex:none;width:15px;height:15px;stroke-width:1.9}
  .fd .fd-submit{font-size:14px;min-height:44px;padding:10px 25px;border-radius:11px;box-shadow:0 3px 7px #6347ef17}
  .fd .fd-submit:not(:disabled):hover{background:#5638d7;opacity:1;filter:none}
  .fd .fd-submit:disabled{background:#eff0f7;color:#767d92;border-color:#eff0f7;opacity:1;cursor:default}
  .fd .fd-input{display:flex;align-items:center;flex:1;position:relative;min-width:0}
  .fd .fd-input svg{position:absolute;left:14px;width:18px;height:18px;color:var(--fd-muted);pointer-events:none}
  .fd .fd-input input,.fd select{display:block;width:100%;padding:0 10px;margin:0;border:1px solid #dfe1ec;border-radius:10px;height:40px;font-size:14px;
    background:#fff;color:var(--fd-ink);min-width:0;font-weight:550;box-shadow:none}
  .fd .fd-input input{padding:0 12px 0 41px}
  .fd .fd-input input::placeholder{color:#83889d;font-weight:450}
  .fd .fd-input input:focus,.fd select:focus-visible{border-color:#9583fa;box-shadow:0 0 0 3px #6547ee14;outline:none}
  .fd .fd-search{display:flex;gap:9px;margin:18px 0}
  .fd .fd-search input{height:46px;font-size:15px;border-radius:11px}
  .fd .fd-search .fd-submit{min-height:46px}
  .fd .fd-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:15px}
  .fd .fd-grid select{margin-top:6px;width:100%}
  .fd .fd-grid label{min-width:0}
  .fd .fd-line select{width:156px;font-size:13px}
  .fd .fd-line .fd-input{min-width:136px;max-width:340px}
  .fd .fd-line .fd-secondary{height:40px}
  .fd .fd-line .fd-reset{margin-left:auto}
  .fd .fd-live-opts{margin-top:14px}
  .fd .fd-live-opts select{width:132px;font-size:13px;height:34px}
  .fd .fd-hint,.fd .fd-note,.fd .fd-caps{color:var(--fd-muted);font-size:13px;line-height:1.65}
  .fd .fd-hint{gap:7px;align-items:flex-start;flex-wrap:nowrap}
  .fd .fd-hint svg{margin-top:3px;color:#8c92a7}
  .fd .fd-hint button{color:var(--fd-positive);font-weight:650;padding:0 2px}
  .fd .fd-tags{margin:19px 0}
  .fd .fd-tags b{font-size:13px;color:#565c73}
  .fd .fd-tags button{font-size:13px;color:var(--fd-positive);background:#f0edff;padding:6px 11px;border-radius:22px}
  .fd .fd-results{margin:24px 0 13px}
  .fd .fd-results h2{font-size:17px;line-height:1.5;margin:0;letter-spacing:-.04em;font-weight:780}
  .fd .fd-results h2 span{color:var(--fd-violet);margin-left:3px;font-variant-numeric:tabular-nums}
  .fd .fd-results .fd-secondary{max-width:100%;overflow-wrap:anywhere}
  .fd .fd-empty{text-align:center;margin-top:18px;padding:43px 16px}
  .fd .fd-empty h3{color:var(--fd-ink);font-size:17px;font-weight:750}
  .fd .fd-empty p{font-size:14px;margin:6px 0 17px;line-height:1.6;color:var(--fd-muted)}
  .fd .fd-empty>i{display:inline-grid;place-items:center;width:46px;height:46px;border-radius:15px;margin-bottom:14px;background:var(--fd-soft);color:var(--fd-violet)}
  .fd .fd-empty>i svg{width:21px;height:21px}
  .fd .fd-more{display:flex;width:max-content;margin:22px auto 0;padding:10px 20px}
  .fd .fd-toolbar{display:flex;align-items:center;gap:16px;flex-wrap:wrap;padding:15px 18px;margin-bottom:15px}
  .fd .fd-toolbar .fd-reset{margin-left:auto}
  .fd .fd-board{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:18px 15px}
  .fd .fd-tile{min-width:0;overflow:hidden;position:relative}
  .fd .fd-picture{display:grid;place-items:center;position:relative;background:#23253d;aspect-ratio:9/13;overflow:hidden;color:white;font-size:13px}
  .fd .fd-picture>span{padding:12px;text-align:center}
  .fd .fd-picture img{width:100%;height:100%;object-fit:cover;position:absolute;inset:0;transition:transform .25s}
  .fd .fd-picture:hover{opacity:1}
  .fd .fd-picture:hover img{transform:scale(1.045)}
  .fd .fd-picture time,.fd .fd-position{position:absolute;bottom:9px;right:9px;border-radius:5px;background:#111222cc;color:#fff;
     font-size:11.5px;font-variant-numeric:tabular-nums;line-height:1.45;padding:2px 6px;font-weight:650}
  .fd .fd-position{inset:10px auto auto 10px;min-width:25px;padding:3px 6px;border-radius:7px;line-height:1.5;text-align:center;font-size:12.5px}
  .fd .fd-tile:nth-child(-n+3) .fd-position{background:var(--fd-violet)}
  .fd .fd-board.fd-long{grid-template-columns:repeat(4,minmax(0,1fr))}
  .fd .fd-long .fd-picture{aspect-ratio:16/9}
  .fd .fd-save{display:grid;place-items:center;border-radius:50%;width:34px;height:34px;padding:0;color:#737b91;background:#fff;border:1px solid var(--fd-line)}
  .fd .fd-tile .fd-save{position:absolute;top:9px;right:9px;background:#ffffffed;border:none;color:#343855}
  .fd .fd-save:hover,.fd .fd-save.saved{color:var(--fd-violet);background:var(--fd-soft);border-color:#d9d1ff;opacity:1;filter:none}
  .fd .fd-save.saved svg,.fd .fd-secondary.saved svg{fill:currentColor}
  .fd .fd-save svg{width:17px;height:17px}
  .fd .fd-cap{padding:12px 13px 14px;font-variant-numeric:tabular-nums}
  .fd .fd-cap button{padding:0;text-align:left;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;
    font-size:14px;line-height:1.5;font-weight:700;min-height:3em;width:100%;overflow-wrap:anywhere}
  .fd .fd-cap button:hover,.fd .fd-name:hover{color:var(--fd-violet)}
  .fd .fd-cap small{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:12.5px;margin:4px 0 10px;color:var(--fd-muted)}
  .fd .fd-cap b{font-size:13px}
  .fd .fd-caps{gap:4px;font-size:12px;font-weight:650;margin-top:3px}
  .fd .fd-caps svg{width:13px;height:13px}
  .fd .fd-plus{color:var(--fd-positive)}
  .fd .fd-list{padding:0 20px;overflow:hidden;margin-bottom:13px}
  .fd .fd-channel{display:grid;grid-template-columns:36px minmax(0,1fr) 117px 123px 36px;gap:20px;align-items:center;padding:13px 0;font-variant-numeric:tabular-nums}
  .fd .fd-channel+.fd-channel{border-top:1px solid #eef0f6}
  .fd .fd-channel>strong{width:30px;height:30px;display:grid;place-items:center;justify-self:center;color:var(--fd-muted);font-size:14px;border-radius:9px}
  .fd .fd-channel:nth-child(-n+4)>strong{background:var(--fd-soft);color:var(--fd-positive)}
  .fd .fd-channel:nth-child(2)>strong{color:#fff;background:var(--fd-violet)}
  .fd .fd-table-head{font-size:12px;color:var(--fd-muted);font-weight:600}
  .fd .fd-table-head span{text-align:right}
  .fd .fd-table-head span:first-child,.fd .fd-table-head span:last-child{text-align:center}
  .fd .fd-table-head span:nth-child(2){text-align:left}
  .fd .fd-name{padding:0;text-align:left;display:flex;align-items:center;gap:13px;min-width:0;font-size:15px;font-weight:700}
  .fd .fd-name img{flex:none;width:70px;height:46px;object-fit:cover;border-radius:9px;background:#f0eefb}
  .fd .fd-name span{min-width:0}
  .fd .fd-name b{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;overflow-wrap:anywhere}
  .fd .fd-channel small{display:block;font-size:12px;color:var(--fd-muted);font-weight:500;text-align:inherit;margin-top:3px}
  .fd .fd-measure{text-align:right;font-weight:700;font-size:14px}
  .fd .fd-measure small{display:none}
  .fd .fd-meter{display:block;height:4px;border-radius:5px;background:#efeff7;overflow:hidden;margin-top:5px}
  .fd .fd-meter::before{content:'';display:block;width:var(--fill);height:100%;background:#a18afc;border-radius:inherit}
  @container finder (max-width:1110px){
    .fd .fd-board{grid-template-columns:repeat(4,minmax(0,1fr))}
    .fd .fd-board.fd-long{grid-template-columns:repeat(3,minmax(0,1fr))}
  }
  @container finder (max-width:820px){
    .fd .fd-channel{grid-template-columns:32px minmax(0,1fr) 100px 106px 34px;gap:14px}
    .fd .fd-grid{gap:10px}
    .fd .fd-toolbar{gap:10px}
    .fd .fd-board{grid-template-columns:repeat(3,minmax(0,1fr))}
    .fd .fd-board.fd-long{grid-template-columns:repeat(2,minmax(0,1fr))}
  }
  @container finder (max-width:650px){
    .fd .fd-pane{padding:16px}
    .fd .fd-list{padding:0 15px}
    .fd .fd-filter{display:block}
    .fd .fd-filter>span{display:block;margin-bottom:8px}
    .fd .fd-filter+.fd-filter{margin-top:17px}
    .fd .fd-opts{gap:6px}
    .fd .fd-opts button,.fd .fd-secondary,.fd .fd-reset,.fd .fd-segments button{min-height:34px;padding:7px 10px}
    .fd .fd-reset{padding-inline:0}
    .fd .fd-line{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:10px}
    .fd .fd-line select{max-width:100%}
    .fd .fd-line .fd-input{order:3;min-width:0;max-width:none}
    .fd .fd-line .fd-secondary{order:4}
    .fd .fd-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:13px}
    .fd .fd-grid select{padding:0 6px;font-size:13px}
    .fd .fd-submit{padding:10px 17px}
    .fd .fd-input input,.fd .fd-search input{font-size:16px;padding-left:34px}
    .fd .fd-input svg{left:11px;width:16px}
    .fd .fd-channel{grid-template-columns:29px minmax(0,1fr) minmax(0,1fr) 34px;gap:8px 10px;align-items:center}
    .fd .fd-table-head{display:none}
    .fd .fd-channel:nth-child(2){border-top:none}
    .fd .fd-channel>strong{grid-row:1}
    .fd .fd-name{grid-column:2/4;gap:10px;font-size:14px}
    .fd .fd-name img{width:46px;height:46px}
    .fd .fd-channel .fd-save{grid-column:4;grid-row:1}
    .fd .fd-channel .fd-measure{grid-column:2/3;text-align:left;font-size:13px}
    .fd .fd-channel .fd-measure+.fd-measure{grid-column:3/5}
    .fd .fd-measure small{display:block;margin:0;font-size:11.5px}
    .fd .fd-meter{display:none}
    .fd .fd-results{margin-top:18px}
    .fd .fd-board,.fd .fd-board.fd-long{grid-template-columns:repeat(2,minmax(0,1fr));gap:14px 10px}
    .fd .fd-cap{padding:10px}
    .fd .fd-cap button{font-size:13.5px}
    .fd .fd-empty{padding:32px 14px}
  }
  @container finder (max-width:410px){
    .fd .fd-board.fd-long{grid-template-columns:1fr}
    .fd .fd-search .fd-submit{padding:9px 13px}
    .fd .fd-segments button,.fd .fd-sf .fd-reset{font-size:12px}
    .fd .fd-segments button{padding-inline:8px}
    .fd .fd-sf .fd-reset svg{display:none}
    .fd .fd-name img{display:none}
    .fd .fd-channel{gap:8px}
    .fd .fd-toolbar{gap:8px}
    .fd .fd-toolbar .fd-reset{margin:0}
  }
  @media(prefers-reduced-motion:reduce){.fd .fd-picture img{transition:none}.fd .fd-picture:hover img{transform:none}}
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
  const draw=d=>`<svg viewBox="0 0 24 24" aria-hidden="true" stroke="currentColor" fill="none" stroke-linecap="round" stroke-linejoin="round"><path d="${d}"/></svg>`;
  const again=draw('M3 11a9 9 0 1 1 2 7M3 4v7h7');
  const arrow=draw('M3 17l6-7 4 4 8-9m-6 0h6v6');
  const hint=text=>`<div class="fd-hint">${draw('M12 11v5m0-9v.1M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0')}<span>${text}</span></div>`;
  const resetButton=`<button type="button" class="fd-reset" onclick="finderViews.clear()">${again} 초기화</button>`;
  const refresh=`<button class="fd-reset" type="button" onclick="if(requireMember())send('refresh',{})">${again} 새로고침</button>`;
  function chips(k,items,label,cls='fd-opts'){
    return `<div class="${cls}" role="group" aria-label="${label}">${items.map((name,i)=>`<button type="button" aria-pressed="${s[k]===i}" onclick="finderViews.choose('${k}',${i})">${name}</button>`).join('')}</div>`;
  }
  const line=(label,key,items)=>`<div class="fd-filter"><span>${label}</span>${chips(key,items,label,key==='topic'?'fd-opts fd-topics':'fd-opts')}</div>`;
  const opts=(k,items)=>items.map((label,i)=>`<option value="${i}" ${i===s[k]?'selected':''}>${label}</option>`).join('');
  const field=(k,title,items)=>`<label>${title}<select name="${k}" onchange="finderViews.draft('${k}',+this.value)">${opts(k,items)}</select></label>`;
  function draft(k,v){s[k]=v;s.searched=false;}
  const empty=(title,desc,action='',label='')=>`<div class="fd-pane fd-empty"><i>${icon(2)}</i><h3>${title}</h3><p>${desc}</p>${action?`<button class="fd-submit" onclick="${action}">${label}</button>`:''}</div>`;
  const gate=()=>empty('회원 전용 기능',model.user?'내 계정에서 이용권 상태를 확인해 주세요.':'가입하면 즉시 7일간 무료로 이용할 수 있어요.','requireMember()',model.user?'이용 상태 확인':'로그인 또는 회원가입');
  const more=n=>n>s.limit?`<button class="fd-secondary fd-more" onclick="finderViews.more()">${Math.min(12,n-s.limit)}개 더 보기 ${draw('M6 9l6 6 6-6')}</button>`:'';
  const heading=(label,n,action='')=>`<div class="fd-row fd-results"><h2>${label} <span>${n.toLocaleString('ko-KR')}개</span></h2>${action}</div>`;
  const delta=n=>n==null?'미집계':(n>0?'+':n<0?'−':'')+num(Math.abs(n))+'회';
  const saveButton=(a,type)=>{
    const yes=mem[type].includes(type==='v'?a.id:a.c);
    return `<button class="fd-save ${yes?'saved':''}" aria-label="${type==='v'?'영상':'채널'} 즐겨찾기 ${yes?'해제':'추가'}" aria-pressed="${yes}" onclick="save(${a.i},'${type}')">${icon(5)}</button>`;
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
    go(2);s.query=word.trim();s.searched=true;render();
  }
  function find(){
    if(!requireMember())return false;
    s.query=$('fd-query').value.trim();s.limit=12;
    if(s.source){
      if(!model.api){render();return false;}
      if(!s.query){$('fd-query').focus();return false;}
      s.searched=true;
      send('search',{query:s.query,order:['viewCount','date','relevance'][s.order],days:durations[s.days],longform:!!s.mode,region:regions[s.region]||'KR'});
    }else{s.searched=true;render();}
    return false;
  }
  function suggestions(){
    if(!auth || s.source)return '';
    const words=new Set();
    for(const a of data){
      for(const part of a.k.split('|')){
        const k=part.trim();
        if(k && k.length<=22 && !words.has(k))words.add(k);
        if(words.size===6)break;
      }
      if(words.size===6)break;
    }
    return words.size?`<div class="fd-inline fd-tags"><b>수집 키워드</b>${[...words].map(k=>`<button data-word="${esc(k)}" onclick="openKeyword(this.dataset.word)">${esc(k)}</button>`).join('')}</div>`:'';
  }
  function searchPage(){
    const live=!!s.source, noKey=live&&!model.api;
    const channelName=s.channel?`<div class="fd-inline fd-rule"><button type="button" class="fd-secondary" onclick="finderViews.choose('channel','')">${esc(s.channel)} ${draw('M6 6l12 12M6 18 18 6')}</button><small class="fd-note">이 채널에서 검색 중</small></div>`:'';
    const bar=`<form class="fd-pane fd-sf" onsubmit="return finderViews.find()">
      <div class="fd-row">${chips('source',['수집 영상','YouTube 실시간'],'검색 범위','fd-segments')}${resetButton}</div>
      ${live?`<div class="fd-inline fd-live-opts">${chips('mode',['쇼츠','롱폼'],'영상 형식')}<select aria-label="검색 지역" onchange="finderViews.draft('region',+this.value)">${opts('region',regionLabels.map((x,i)=>i?x:'기본 · 한국'))}</select></div>`:''}
      ${channelName}
      <div class="fd-search"><div class="fd-input">${icon(2)}<input id="fd-query" type="search" maxlength="80" aria-label="쇼츠 검색어" placeholder="${live?'YouTube 검색어':s.channel?'채널 내 검색':'제목, 채널명, 키워드'}" value="${esc(s.query)}" oninput="finderViews.draft('query',this.value)" ${live?'required':''}></div>
      <button type="submit" class="fd-submit" ${noKey?'disabled':''}>검색</button></div>
      <div class="fd-grid">
      ${field('days',live?'업로드 기간':'수집 기간',dateLabels)}
      ${field('cap','최대 구독자 수',['제한 없음','1만 명','5만 명','10만 명','50만 명','100만 명'])}
      ${field('range','조회수 범위',['제한 없음','1만 회 미만','1만~5만 회','5만~10만 회','10만~30만 회','30만~100만 회','100만 회 이상'])}
      ${field('order','정렬 기준',live?['조회수순','최신순','관련성순']:['조회수순','최근 수집순','급등순'])}</div>
    </form>`;
    if(noKey)return bar+hint(`실시간 검색용 API 키가 연결되지 않았어요. <button onclick="finderViews.choose('source',0)">수집 영상 검색</button>${model.admin?`<button onclick="go(7)">연결 상태 보기</button>`:''}`);
    if(!s.searched)return bar+hint(live?'YouTube에서 직접 찾을 검색어를 입력하세요.':'검색어를 비우면 선택한 조건에 맞는 모든 영상을 볼 수 있어요. 구독자 수를 제한하면 구독자 수가 공개된 채널만 보여요.')+suggestions();
    if(!auth)return bar+gate();
    if(live&&liveQuery!==s.query)return bar+hint('아직 실시간 검색 결과가 없어요.');
    const words=s.query.toLowerCase().split(/\s+/);
    const low=thresholds[s.range],high=thresholds[s.range+1];
    const pool=live?liveRows:s.channel||s.cap?combined():data;
    const since=Date.now()-durations[s.days]*864e5;
    const results=pool.filter(a=>(!s.channel||s.channel===a.c)&&
      (live||words.every(w=>a.text.includes(w)))&&(!s.cap||a.sub!=null&&a.sub<=maxima[s.cap])&&
      (!s.range||a.v>=low&&a.v<high)&&(!s.days||live||KST(a.last)>=since));
    if(!live||s.order!==2)results.sort([byViews,(a,b)=>KST(live?b.pub:b.last)-KST(live?a.pub:a.last),byDaily][s.order]);
    const saved=mem.k.includes(s.query);
    const button=s.query?`<button class="fd-secondary ${saved?'saved':''}" aria-pressed="${saved}" data-word="${esc(s.query)}" onclick="if(requireMember())saveKeyword(this.dataset.word)">${icon(5)} 키워드 ${saved?'저장됨':'저장'}</button>`:'';
    return bar+heading('검색 결과',results.length,button)+
      (results.length?results.slice(0,s.limit).map(a=>card(a)).join('')+more(results.length):
      empty('조건에 맞는 영상이 없어요',s.cap?'최대 구독자 수를 제한 없음으로 바꿔 보세요.':'기간을 늘리거나 다른 검색어를 입력해 보세요.','finderViews.clear()','조건 초기화'));
  }
  function trending(){
    const rows=auth?data.filter(a=>(s.mode===2||(s.mode===1?a.d>180:a.d<=180))&&(s.sort!==0||a.speed>0))
      .sort([byDaily,byViews,(a,b)=>b.last.localeCompare(a.last)][s.sort]):[];
    const bar=`<div class="fd-pane fd-toolbar">${chips('mode',['쇼츠','롱폼','전체'],'영상 형식','fd-segments')}${chips('sort',['급등순','조회수순','최신순'],'정렬 기준')}${refresh}</div>`;
    if(!auth)return bar+gate();
    if(!rows.length){
      const live=s.mode===1&&model.api;
      return bar+empty('조건에 맞는 영상이 없어요',live?'YouTube 실시간 검색에서 롱폼을 찾아보세요.':'형식이나 정렬 기준을 넓혀 보세요.',live?'finderViews.liveLong()':'finderViews.allVideos()',live?'롱폼 검색':'전체 영상 보기');
    }
    const note=['첫 수집부터 최근 수집까지 하루 평균 조회수가 늘어난 순서예요.','마지막으로 수집한 조회수가 높은 순서예요.','최근에 수집한 순서로 정렬했어요.'][s.sort];
    const tiles=rows.slice(0,s.limit).map((a,i)=>`<article class="fd-tile">
      <a class="fd-picture" target="_blank" rel="noopener" href="${esc(link(a))}" aria-label="${esc(a.t)} 유튜브에서 보기">
        <span>${esc(a.c)}</span><img loading="lazy" alt="" src="https://i.ytimg.com/vi/${esc(a.id)}/hqdefault.jpg" onerror="this.remove()">
        <b class="fd-position">${i+1}</b>${a.d?`<time>${Math.floor(a.d/60)}:${String(a.d%60).padStart(2,'0')}</time>`:''}
      </a>${saveButton(a,'v')}
      <div class="fd-cap"><button onclick="analyze(${a.i})" title="${esc(a.t)}">${esc(a.t)}</button><small>${esc(a.c)}</small><b>조회수 ${num(a.v)}회</b>
        <div class="fd-caps ${a.speed>0?'fd-plus':''}">${a.speed>0?arrow:''}일평균 ${delta(a.speed)}</div>
      </div></article>`).join('');
    return bar+heading('영상',rows.length,`<span class="fd-note">${note}</span>`)+`<div class="fd-board ${s.mode===1?'fd-long':''}">${tiles}</div>`+more(rows.length);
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
    const bar=ranking?`<div class="fd-pane">
      ${line('국가','region',regionLabels)}
      ${line('수집 기간','period',['전체','24시간','7일','30일'])}
      ${line('영상 형식','mode',['전체','쇼츠','롱폼','혼합'])}
      ${line('구독자 수','bracket',['전체','100만 미만','10만 미만','1만 미만','100만 이상'])}
      <form class="fd-line fd-rule" onsubmit="event.preventDefault();finderViews.choose('needle',$('fd-channel-q').value.trim())">
        <select aria-label="관심 주제" onchange="finderViews.choose('topic',+this.value)">${opts('topic',['모든 주제',...labels.slice(1)])}</select>
        <div class="fd-input">${icon(2)}<input id="fd-channel-q" type="search" aria-label="채널 이름 검색" maxlength="100" value="${esc(s.needle)}" placeholder="채널 이름 검색"></div>
        <button class="fd-secondary" type="submit">검색</button>${resetButton}
      </form></div>`:
      `<div class="fd-pane">
        ${line('관심 주제','topic',labels)}
        <div class="fd-rule">
        ${line('영상 형식','mode',['쇼츠','롱폼'])}
        ${line('구독자 수','bracket',['전체','1만 미만','1만~5만','5만~10만'])}
        ${line('정렬 기준','sort',['급등순','조회수순','구독자순'])}
        </div></div>`;
    if(!auth)return bar+gate();
    if(!groups.length){
      const long=ranking?s.mode===2:s.mode===1;
      const canSearch=model.api && (s.region||s.bracket||long);
      return bar+empty('조건에 맞는 채널이 없어요',canSearch?'YouTube 실시간 검색에서 다른 영상을 찾아보세요.':'국가와 구독자 수는 정보가 있는 영상만 비교해요. 선택한 조건을 넓혀 보세요.',canSearch?long?'finderViews.liveLong()':'finderViews.liveSearch()':'finderViews.clear()',canSearch?'실시간 검색':'조건 초기화');
    }
    const high=groups.reduce((n,g)=>Math.max(n,g.speed||0),0);
    const list=groups.slice(0,s.limit).map(({a,n,speed,sub},j)=>`<div class="fd-channel">
        <strong>${j+1}</strong>
        <button class="fd-name" data-name="${esc(a.c)}" onclick="openChannel(this.dataset.name)">
          <img loading="lazy" alt="" src="https://i.ytimg.com/vi/${esc(a.id)}/hqdefault.jpg" onerror="this.remove()">
          <span><b>${esc(a.c)}</b><small>영상 ${n.toLocaleString('ko-KR')}개${sub==null?'':' · 구독자 '+num(sub)+'명'}</small></span>
        </button>
        <div class="fd-measure ${speed>0?'fd-plus':''}"><small>일평균 변화</small>${delta(speed)}${speed>0?`<span class="fd-meter" aria-hidden="true" style="--fill:${100*speed/high}%"></span>`:''}</div>
        <div class="fd-measure"><small>최고 조회수</small>${num(a.v)}회</div>${saveButton(a,'c')}</div>`).join('');
    return bar+heading('채널',groups.length,ranking?refresh:resetButton)+
      `<div class="fd-pane fd-list"><div class="fd-channel fd-table-head"><span>순위</span><span>채널명</span><span>일평균 조회수 변화</span><span>최고 조회수</span><span>저장</span></div>${list}</div>`+
      hint('같은 채널명의 영상별 일평균 조회수 변화를 합산했어요. 첫 수집과 최근 수집 기록이 모두 있어야 변화량을 계산할 수 있어요.')+more(groups.length);
  }
  return {
    reset,channel,keyword,choose,find,draft,
    saveQuery(){if(requireMember())saveKeyword(s.query);},
    clear(){reset();render();},
    more(){s.limit+=12;render();},
    allVideos(){s.mode=2;choose('sort',1);},
    liveLong(){go(2);s.mode=1;choose('source',1);},
    liveSearch(){const reg=s.region;go(2);s.region=reg;choose('source',1);},
    html(){return css+'<section class="fd">'+(page===2?searchPage():page===3?trending():channels(page===4))+'</section>';}
  };
})();
function discover(){return finderViews.html();}
function resetDiscover(){finderViews.reset();}
function openChannel(name){finderViews.channel(name);}
function openKeyword(keyword){finderViews.keyword(keyword);}
