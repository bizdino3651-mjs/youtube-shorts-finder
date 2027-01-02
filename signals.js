// ShortPa's discovery rules use public, measured SPVelocity windows only.
const SPSignals = (() => {
  const positiveCount = n => Number.isSafeInteger(n) && n > 0

  // Only the final continuous run counts. Do not skip a correction, take a
  // cached high point, or mix delayed multi-hour averages with hourly data.
  function latestThree(a,v) {
    if (!v?.verified || !v.fresh || !v.last || v.last !== a.last ||
        !Number.isInteger(v.recentCount) || v.recentCount < 3 ||
        !Array.isArray(v.intervals) || v.intervals.length < 3) return null
    const tail = v.intervals.slice(-3)
    let min = Infinity, max = 0, end = v.last
    for (let i = 2; i >= 0; --i) {
      const p = tail[i]
      if (!p?.start || p.end !== end || p.wide ||
          !Number.isFinite(p.hours) || p.hours < 0.5 || p.hours > 3 ||
          !Number.isSafeInteger(p.delta) || p.delta < 0 || p.vph !== p.delta / p.hours) return null
      end = p.start
      min = Math.min(min,p.hours)
      max = Math.max(max,p.hours)
    }
    return max <= 2 * min && tail[2].vph === v.vph ? tail.map(p => p.vph) : null
  }

  function radar(a,v) {
    if (!positiveCount(a?.sub) || a.sub > 10000 || !positiveCount(a.v) || a.v >= 1000000) return null
    const rates = latestThree(a,v)
    if (!rates) return null
    const [before,previous,current] = rates
    // Both floors suppress noisy multiples when the denominator is tiny.
    if (previous <= before || previous < 50 || current < 100 || current < previous * 1.5) return null
    return {before,previous,current,ratio:current / previous}
  }

  // This is a discovery score, not a forecast or an upload recommendation.
  // Fixed benchmarks keep the result reproducible across filters and sessions.
  function score(a,v) {
    const missing = reason => ({total:null,label:'자료 부족',parts:[],reason})
    if (!v?.verified) return missing('쇼츠 형식을 확인해야 해요.')
    if (!positiveCount(a?.v) || !positiveCount(a.sub))
      return missing('조회수와 공개 구독자 수가 모두 필요해요.')
    if (!v.fresh || v.last !== a.last) return missing('최근 6시간 안에 수집한 기록이 필요해요.')
    const rates = latestThree(a,v)
    if (!rates) return missing('숏파 스코어는 상승 지속성도 평가해요. 타이밍 추세는 2구간부터 확인할 수 있고, 점수 계산에는 최근 24시간 안에 길이가 비슷한 30분~3시간 구간이 연속 3개 필요해요.')
    if (!Array.isArray(v.matched) || v.matched.length < 3 ||
        !Number.isFinite(v.ageMultiple) || v.ageMultiple <= 0)
      return missing('같은 채널에서 게시 후 비슷한 시점의 쇼츠 3편 이상과 평균 조회수가 필요해요.')
    if (!Number.isFinite(v.engagement) || v.engagement < 0)
      return missing('좋아요와 댓글을 기준으로 참여율을 확인해야 해요.')

    const [before,previous,current] = rates
    let sustained = 0
    if (current >= 10 && previous > before && current > previous) {
      const bothStrong = before > 0 && previous * 10 >= before * 11 && current * 10 >= previous * 11
      sustained = bothStrong ? 15 : 8
    }
    function scaled(name,value,benchmark,max) {
      return {name,points:Math.round(Math.min(1,value / benchmark) * max),max}
    }
    const parts = [
      scaled('시간당 조회수',current,1000,30),
      scaled('구독자 대비 조회수',a.v / a.sub,10,20),
      scaled('채널 평균 대비',v.ageMultiple,3,20),
      scaled('참여율',v.engagement,5,15),
      {name:'상승 지속성',points:sustained,max:15}
    ]
    const total = parts.reduce((sum,p) => sum + p.points,0)
    const label = total >= 90 ? '폭발적 상승' : total >= 80 ? '강력한 상승'
      : total >= 70 ? '주목할 영상' : total >= 50 ? '일반적인 수준' : '낮은 반응'
    return {total,label,parts,reason:'숏파가 최근 조회 속도와 같은 채널의 비슷한 시점 성과 등을 종합한 점수예요.'}
  }

  return {radar,score}
})();
