// Public observations only. Rebuild once on ingest, never across sessions or model revisions.
const SPVelocity = (() => {
  const HOUR = 3600000, NA = '미표시'
  const count = n => Number.isSafeInteger(n) && n >= 0
  const kst = s => typeof s === 'string' && /^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/.test(s)
    ? Date.parse(s.replace(' ', 'T') + '+09:00') : NaN
  const pubTime = s => typeof s === 'string' && /^\d{4}-\d\d-\d\dT.*(?:Z|[+-]\d\d:\d\d)$/.test(s)
    ? Date.parse(s) : kst(s)

  // Never rescale a short interval into daily growth. A delta must end at
  // this exact reading, not at another cached row of the same public video.
  function measured(model,a) {
    const last=kst(a.last), age=(model.server_time*1000-last)/HOUR
    const result={age:Number.isFinite(age)&&age>=0?age:null}
    const pairs=[
      ['tick',model.ticks?.[a.id],0,1],['day',model.growth24?.[a.id],22,26],
      ['week',model.window_growth?.['7d']?.[a.id],162,174],
      ['month',model.window_growth?.['30d']?.[a.id],708,732]
    ]
    for(const [key,pair,min,max] of pairs){
      if(!Array.isArray(pair)||pair[2]!==a.last||!Number.isSafeInteger(pair[0]))continue
      const hours=(last-kst(pair[1]))/HOUR
      if(!(age>=0&&age<=6&&hours>0&&hours>=min&&hours<=max))continue
      if(!count(a.v)||!count(a.v-pair[0])||kst(pair[1])<pubTime(a.pub))continue
      result[key]={delta:pair[0],hours,start:pair[1],end:pair[2]}
    }
    return result
  }

  // Work backwards from the latest reading. Coalesce only sub-30-minute
  // samples so two real half-hour intervals survive as two measurements.
  // Full-day and longer windows belong to the long-term comparison.
  function windows(points) {
    const result = []
    for (let end = points.length - 1; end > 0;) {
      let start = end - 1
      for (let i = start; i >= 0; i--) {
        const h = (points[end].time - points[i].time) / HOUR
        if (points[i].views > points[i + 1].views || h >= 24) break
        if (h >= 0.5) {
          start = i
          break
        }
      }
      const a = points[start], b = points[end]
      const hours = (b.time - a.time) / HOUR, delta = b.views - a.views
      const vph = hours >= 0.5 && hours < 24 && delta >= 0 ? delta / hours : null
      result.push({start:a.stamp, end:b.stamp, hours, delta, vph, wide:hours > 3})
      end = start
    }
    return result.reverse()
  }

  function direction(rates, peak) {
    if (rates.length < 2 || peak < 10) return NA
    const before = rates.at(-3), prev = rates.at(-2), cur = rates.at(-1)
    // Two measured rates support a provisional comparison. Retain the
    // additional check against the prior two rates when both are known.
    if (cur >= 30 && cur >= prev * 1.25 && (before == null || cur >= (before + prev) * 0.7)) return '급상승'
    if (cur >= peak * 0.9 && prev >= peak * 0.9) return '정점유지'
    if (cur <= peak * 0.65 && cur < prev && (cur <= prev * 0.8 || (before != null && prev < before))) return '하락'
    if (cur <= peak * 0.85 && cur <= prev && (prev === peak || (before != null && prev <= before))) return '둔화'
    return NA
  }

  // Keep the immediate change and long-term net rate separate from the
  // short-window series used for peak, direction and timing decisions.
  function changes(points) {
    const end = points.at(-1)
    function since(start) {
      return {start:start.stamp, end:end.stamp,
        hours:(end.time-start.time)/HOUR, delta:end.views-start.views}
    }
    const lastChange = points.length > 1 ? since(points.at(-2)) : null
    const week = 7 * 24
    let longWindow = null
    for (let i = points.length - 2; i >= 0; i--) {
      const p = since(points[i])
      if (p.hours > 30 * 24) break
      if (p.hours < 24 || p.delta < 0) continue
      if (!longWindow || Math.abs(p.hours - week) < Math.abs(longWindow.hours - week))
        longWindow = {...p, vph:p.delta / p.hours}
    }
    return {lastChange, longWindow}
  }

  // These are ShortPa heuristics, not official YouTube or third-party scores.
  function timing(v, views, lastPeak) {
    if (!v.verified) return [NA, '쇼츠 형식 확인이 필요해요.']
    if (v.ageHours == null) return [NA, '정확한 게시 시각이 없어요.']
    if (v.ageHours <= 48) return ['초기신작-관찰', '게시 후 48시간 이내예요.']
    if (!v.fresh) return [NA, v.status]
    if (v.vph >= 1000 && (v.trend === '급상승' || v.trend === '정점유지'))
      return ['폭주정점-보류', '시간당 1천 회 이상으로 급상승하거나 고점을 유지하고 있어요.']
    if (v.ageMultiple != null && v.observedAgeHours >= 120 && views < 10000 && v.ageMultiple < 1)
      return ['저성과-후순위', '게시 5일 이상, 1만 회 미만으로 게시 후 비슷한 시점의 채널 평균보다 낮아요.']
    if (v.vph == null) return [NA, v.status]
    if (v.trend === NA) return [NA, v.status]
    if (v.ageMultiple == null)
      return [NA, v.matched.length < 3 ? '같은 채널에서 게시 후 비슷한 시점의 기록이 있는 쇼츠가 3편 미만이에요.' : '비슷한 시점의 평균 조회수가 0이에요.']
    if (v.trend !== '둔화' && v.trend !== '하락')
      return [NA, '최근 조회 속도가 둔화되거나 하락하는 시점을 기다려요.']
    if (views < 100000) return [NA, '누적 조회수가 투입적기 기준인 10만 회 미만이에요.']
    if (v.ageMultiple < 3) return [NA, '게시 후 비슷한 시점의 채널 평균 대비 조회수가 3배 미만이에요.']
    if (lastPeak < 1 || lastPeak > 2) return [NA, '조회 속도 정점이 직전 두 구간에 없어요.']
    if (v.peakRatio < 0.1 || v.peakRatio > 0.85)
      return [NA, '정점 대비 조회 속도가 15~90% 줄었을 때만 투입적기로 봐요.']
    return ['투입적기', '10만 회·게시 후 비슷한 시점의 채널 평균 3배 이상, 최근 두 구간 안의 정점보다 속도가 15~90% 낮아졌어요.']
  }

  function create(model, rows) {
    const now = Number.isFinite(model.server_time) ? model.server_time * 1000 : Date.now()
    const cache = new WeakMap(), byChannel = new Map(), byVideo = new Map(), overlap = new Map()
    const verified = a => {
      const fmt = model.video_formats?.[a.id]
      const seconds = fmt ? fmt[0] : a.d
      return (fmt ? fmt[1] : a.kind) === 'short' && Number.isInteger(seconds) && seconds > 0 && seconds <= 180
    }
    const channel = a => {
      const cid = a.channelId || model.channel_map?.[a.id]
      return /^UC[\w-]{22}$/.test(cid) ? cid : ''
    }
    for (const a of rows) {
      if (!a.id || !count(a.v)) continue
      const time = kst(a.last)
      if (!Number.isFinite(time) || time > now) continue
      const other = byVideo.get(a.id)
      if (other && other !== a) {
        if (!overlap.has(a.id)) overlap.set(a.id, [other])
        overlap.get(a.id).push(a)
      }
      if (!other || other.last < a.last) byVideo.set(a.id, a)
    }
    for (const a of byVideo.values()) {
      const cid = channel(a)
      if (!cid || !verified(a) || now - kst(a.last) > 30 * 24 * HOUR) continue
      if (!byChannel.has(cid)) byChannel.set(cid, [])
      byChannel.get(cid).push(a)
    }
    for (const group of byChannel.values()) {
      group.sort((a,b) => b.last.localeCompare(a.last) || a.id.localeCompare(b.id))
    }

    const histories = new WeakMap()
    function history(a) {
      if (histories.has(a)) return histories.get(a)
      const last = kst(a.last), first = kst(a.first), pub = pubTime(a.pub)
      const valid = count(a.v) && Number.isFinite(last) && last <= now
      const series = new Map()
      function add(stamp, views) {
        if (!valid || !count(views)) return
        const time = kst(stamp)
        if (!Number.isFinite(time) || time > last || time < pub) return
        series.set(time, {time, stamp, views})
      }
      // A live result may share an ID with a catalog video and carry a
      // single observation. Its fresh reading still anchors the last window.
      for (const other of overlap.get(a.id) || []) {
        if (other === a || other.last > a.last || (channel(other) && channel(a) && channel(other) !== channel(a))) continue
        if (other.first <= other.last) add(other.first, other.old)
        add(other.last, other.v)
      }
      for (const item of model.timeline?.[a.id] || []) if (Array.isArray(item)) add(item[0], item[1])
      if (first <= last) add(a.first, a.old)
      add(a.last, a.v)
      const points = Array.from(series.values()).sort((a,b) => a.time - b.time)
      const record = {last, pub, valid, points}
      histories.set(a, record)
      return record
    }

    // Use one real reading per other video. Do not backfill a missing age
    // with today's cumulative count or interpolate between observations.
    function matchedPeers(group, id, targetAge) {
      if (targetAge == null) return []
      const tolerance = Math.min(targetAge * 0.2, 7 * 24)
      const matched = []
      for (const peer of group) {
        if (peer.id === id) continue
        const {pub, points} = history(peer)
        if (!Number.isFinite(pub)) continue
        let best = null, error = Infinity
        for (const p of points) {
          const ageHours = (p.time - pub) / HOUR
          const distance = Math.abs(ageHours - targetAge)
          if (distance <= tolerance && distance <= error) {
            best = {id:peer.id, stamp:p.stamp, views:p.views, ageHours}
            error = distance
          }
        }
        if (best) matched.push(best)
        if (matched.length === 20) break
      }
      return matched
    }

    const matchedMean = matches => matches.length >= 3
      ? matches.reduce((sum, r) => sum + r.views, 0) / matches.length : null

    function calculate(a) {
      if (cache.has(a)) return cache.get(a)
      const {last, pub, valid, points} = history(a)
      const fresh = valid && now - last <= 6 * HOUR
      const ageHours = valid && Number.isFinite(pub) && pub <= last ? (now - pub) / HOUR : null
      const observedAgeHours = ageHours == null ? null : (last - pub) / HOUR
      const {lastChange, longWindow} = changes(points)
      const intervals = windows(points), recent = []
      const current = intervals.at(-1)
      // All intervals are hourly averages. Irregular spacing alone must
      // not discard a valid comparison. Stop at corrections or the 24h edge.
      for (let i = intervals.length - 1; i >= 0; i--) {
        const p = intervals[i]
        if (p.vph == null || last - kst(p.start) > 24 * HOUR) break
        recent.push(p)
      }
      recent.reverse()
      const rates = recent.map(p => p.vph)
      const peak = rates.length ? Math.max(...rates) : null
      const peakIndex = rates.lastIndexOf(peak)
      const peakAt = recent[peakIndex]?.end || null
      const vph = fresh && current ? current.vph : null
      const peakRatio = vph != null && peak > 0 ? vph / peak : null
      const trend = vph != null ? direction(rates, peak) : NA
      const provisional = fresh && rates.length === 2
      const isShort = verified(a)
      const group = isShort ? (byChannel.get(channel(a)) || []) : []
      const peers = group.slice(0,21).filter(r => r.id !== a.id).slice(0,20)
      const sampleN = peers.length
      const avg = sampleN >= 3 ? peers.reduce((total,r) => total + r.v, 0) / sampleN : null
      const multiple = avg > 0 && valid ? a.v / avg : null
      const matched = matchedPeers(group, a.id, observedAgeHours)
      const ageAvg = matchedMean(matched)
      const ageMultiple = ageAvg > 0 ? a.v / ageAvg : null
      // Legacy rows also use 0/0 for hidden counts. Don't invent a 0% rate.
      const engagement = valid && a.v > 0 && count(a.likes) && count(a.comments) && (a.likes || a.comments)
        ? (a.likes + a.comments) / a.v * 100 : null
      const status = !valid ? '마지막 관측값을 확인할 수 없어요.'
        : !fresh ? '마지막 관측 후 6시간이 지났어요.'
        : !current ? '두 번째 조회수 관측을 기다려요.'
        : current.delta < 0 ? '조회수가 하향 정정되어 다시 수집해야 해요.'
        : current.hours >= 24 ? '관측 간격이 24시간 이상이라 최근 속도 비교에서 제외했어요.'
        : current.vph == null ? '30분 이상 떨어진 관측이 필요해요.'
        : rates.length < 2 ? '최근 24시간 안에 30분 이상인 구간 2개가 필요해요. 구간 길이는 달라도 됩니다.'
        : trend === NA ? '변화가 작거나 방향이 불분명해요.'
        : provisional ? '잠정 판정 · 2구간의 시간당 조회수를 비교했어요.'
        : rates.length + '구간 비교 · 실제 경과 시간으로 환산한 시간당 조회수 기준이에요.'
      const v = {vph, peak, peakAt, peakRatio, trend, provisional, recentCount:rates.length, avg, multiple, sampleN, engagement,
        observedAgeHours, matched, ageAvg, ageMultiple, lastChange, longWindow,
        ageHours, fresh, last:valid ? a.last : null, intervals, observations:points, observedN:points.length,
        verified:isShort, intervalHours:current?.hours ?? null, status, peerIds:peers.map(r=>r.id)}
      const [flag, reason] = timing(v, a.v, rates.length - 1 - peakIndex)
      v.flag = flag
      v.reason = reason
      cache.set(a, v)
      return v
    }

    // Only a detail view needs a peer comparison at each measured time.
    // Keep age matching out of list rendering and never add an upload-time zero.
    calculate.curve = function(a) {
      const {last, pub, valid, points} = history(a)
      const published = valid && Number.isFinite(pub) && pub <= last ? pub : null
      const group = verified(a) ? (byChannel.get(channel(a)) || []) : []
      return {published, points: points.map(({time, stamp, views}) => {
        const age = published == null ? null : (time - published) / HOUR
        const matches = matchedPeers(group, a.id, age)
        return {time, stamp, views, average:matchedMean(matches), samples:matches.length}
      })}
    }
    return calculate
  }
  return {create,measured}
})();
