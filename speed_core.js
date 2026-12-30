// Public observations only. Rebuild once on ingest, never across sessions or model revisions.
const SPVelocity = (() => {
  const HOUR = 3600000, NA = '미표시'
  const count = n => Number.isSafeInteger(n) && n >= 0
  const kst = s => typeof s === 'string' && /^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/.test(s)
    ? Date.parse(s.replace(' ', 'T') + '+09:00') : NaN
  const pubTime = s => typeof s === 'string' && /^\d{4}-\d\d-\d\dT.*(?:Z|[+-]\d\d:\d\d)$/.test(s)
    ? Date.parse(s) : kst(s)

  // Work backwards so that a new ten-minute reading does not become an
  // exaggerated hourly estimate. Never span a counter correction or a gap.
  function windows(points) {
    const result = []
    for (let end = points.length - 1; end > 0;) {
      let start = end - 1, best = Infinity
      for (let i = start; i >= 0; i--) {
        const h = (points[end].time - points[i].time) / HOUR
        if (points[i].views > points[i + 1].views || h > 3) break
        if (h >= 0.5 && Math.abs(h - 1) < best) {
          start = i
          best = Math.abs(h - 1)
        }
        if (h >= 1) break
      }
      const a = points[start], b = points[end]
      const hours = (b.time - a.time) / HOUR, delta = b.views - a.views
      const vph = best === Infinity ? null : delta / hours
      result.push({start:a.stamp, end:b.stamp, hours, delta, vph})
      end = start
    }
    return result.reverse()
  }

  function direction(rates, peak) {
    if (rates.length < 3 || peak < 10) return NA
    const [before, prev, cur] = rates.slice(-3)
    if (cur >= 30 && cur >= prev * 1.25 && cur >= (before + prev) * 0.7) return '급상승'
    if (cur >= peak * 0.9 && prev >= peak * 0.9) return '정점유지'
    if (cur <= peak * 0.65 && cur < prev && (cur <= prev * 0.8 || prev < before)) return '하락'
    if (cur <= peak * 0.85 && cur <= prev && (prev <= before || prev === peak)) return '둔화'
    return NA
  }

  // These are ShortPa heuristics, not official YouTube or third-party scores.
  function timing(v, views, lastPeak) {
    if (!v.verified) return [NA, '쇼츠 형식 확인이 필요해요.']
    if (v.ageHours == null) return [NA, '정확한 게시 시각이 없어요.']
    if (v.ageHours <= 48) return ['초기신작-관찰', '게시 후 48시간 이내예요.']
    if (!v.fresh) return [NA, v.status]
    if (v.vph >= 1000 && (v.trend === '급상승' || v.trend === '정점유지'))
      return ['폭주정점-보류', '시간당 1천 회 이상으로 급상승하거나 고점을 유지하고 있어요.']
    if (v.multiple != null && v.ageHours >= 120 && views < 10000 && v.multiple < 1)
      return ['저성과-후순위', '게시 5일 이상, 1만 회 미만으로 채널 표본 평균보다 낮아요.']
    if (v.vph == null) return [NA, v.status]
    if (v.trend === NA) return [NA, v.status]
    if (v.multiple == null)
      return [NA, v.sampleN < 3 ? '같은 채널의 다른 쇼츠 표본이 3편 미만이에요.' : '비교 기준 조회수가 0이에요.']
    if (views >= 100000 && v.multiple >= 3 && lastPeak >= 1 && lastPeak <= 2 &&
        v.peakRatio >= 0.1 && v.peakRatio <= 0.85 && (v.trend === '둔화' || v.trend === '하락'))
      return ['투입적기', '10만 회·표본 평균 3배 이상, 최근 두 구간 안의 정점보다 속도가 15% 이상 낮아졌어요.']
    return [NA, '현재 수치는 타이밍 조건에 해당하지 않아요.']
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
      // Retain an extra sample because the target itself is never a peer.
      if (group.length > 21) group.length = 21
    }

    function calculate(a) {
      if (cache.has(a)) return cache.get(a)
      const last = kst(a.last), first = kst(a.first), pub = pubTime(a.pub)
      const valid = count(a.v) && Number.isFinite(last) && last <= now
      const fresh = valid && now - last <= 6 * HOUR
      const ageHours = valid && Number.isFinite(pub) && pub <= last ? (now - pub) / HOUR : null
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
      const intervals = windows(points), recent = []
      const current = intervals.at(-1)
      // Delayed collections can still give a meaningful multi-hour average.
      // Keep that series separate from the usual short-window measurements.
      if (current?.hours > 3 && current.hours <= 12) {
        for (const p of intervals) {
          if (p.hours <= 3 || p.hours > 12 || p.delta < 0) continue
          p.wide = true
          p.vph = p.delta / p.hours
        }
      }
      let shortest = Infinity, longest = 0
      // Only one continuous run of valid intervals can support a timing signal.
      for (let i = intervals.length - 1; i >= 0; i--) {
        const p = intervals[i]
        if (p.vph == null || p.wide !== current.wide || last - kst(p.start) > 24 * HOUR) break
        shortest = Math.min(shortest,p.hours)
        longest = Math.max(longest,p.hours)
        if (longest > shortest * 2) break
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
      const isShort = verified(a)
      const peers = isShort ? (byChannel.get(channel(a)) || []).filter(r => r.id !== a.id).slice(0,20) : []
      const sampleN = peers.length
      const avg = sampleN >= 3 ? peers.reduce((total,r) => total + r.v, 0) / sampleN : null
      const multiple = avg > 0 && valid ? a.v / avg : null
      // Legacy rows also use 0/0 for hidden counts. Don't invent a 0% rate.
      const engagement = valid && a.v > 0 && count(a.likes) && count(a.comments) && (a.likes || a.comments)
        ? (a.likes + a.comments) / a.v * 100 : null
      const status = !valid ? '마지막 관측값을 확인할 수 없어요.'
        : !fresh ? '마지막 관측 후 6시간이 지났어요.'
        : !current ? '두 번째 조회수 관측을 기다려요.'
        : current.delta < 0 ? '조회수가 하향 정정되어 다시 수집해야 해요.'
        : current.hours > 12 ? '관측 간격이 12시간을 넘었어요.'
        : current.vph == null ? '30분 이상 떨어진 관측이 필요해요.'
        : rates.length < 3 ? '최근 24시간 안에 비슷한 길이의 구간 3개가 연속으로 필요해요.'
        : trend === NA ? '변화가 작거나 방향이 불분명해요.' : '최근 관측 구간 기준'
      const v = {vph, peak, peakAt, peakRatio, trend, avg, multiple, sampleN, engagement,
        ageHours, fresh, last:valid ? a.last : null, intervals, observedN:points.length,
        verified:isShort, intervalHours:current?.hours ?? null, status, peerIds:peers.map(r=>r.id)}
      const [flag, reason] = timing(v, a.v, rates.length - 1 - peakIndex)
      v.flag = flag
      v.reason = reason
      cache.set(a, v)
      return v
    }
    return calculate
  }
  return {create}
})();
