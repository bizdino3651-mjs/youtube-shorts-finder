"""Combine public URL results with this viewer's catalog without mutating a shared cache."""

from shortdata import compact_timeline


def apply_report(model):
    result = model.pop("url_result", None)
    if not model.get("active") or not result:
        return
    target = result["row"][0]
    rows = list(model["rows"])
    positions = {r[0]: i for i, r in enumerate(rows)}
    timeline = model["timeline"] = dict(model.get("timeline", {}))
    formats = model["video_formats"] = dict(model.get("video_formats", {}))
    channels = model["channel_map"] = dict(model.get("channel_map", {}))
    model["analyzed_id"] = target
    model["peer_ids"] = []
    for record, fmt in [(result["row"], result["fmt"]), *result.get("peers", [])]:
        row = list(record)
        vid = row[0]
        i = positions.get(vid)
        previous = rows[i] if i is not None else None
        if previous and previous[14] and previous[14] != row[14]:
            continue
        points = dict(timeline.get(vid, []))
        if vid == target:
            points.update(result.get("timeline", []))
        else:
            model["peer_ids"].append(vid)
        if previous:
            points[previous[6]] = previous[7]
            points[previous[5]] = previous[3]
            for j in (8, 9, 13):
                if row[j] is None or row[j] == "":
                    row[j] = previous[j]
            if previous[5] > row[5]:
                points[row[5]] = row[3]
                row = list(previous)
                row[14] = record[14]
        points[row[5]] = row[3]
        samples = [[s, v] for s, v in sorted(points.items()) if s and s <= row[5] and type(v) is int and v >= 0]
        timeline[vid] = compact_timeline(samples, preserve_latest_pair=vid == target)
        row[6], row[7] = samples[0]
        if i is None:
            positions[vid] = len(rows)
            rows.append(row)
        else:
            rows[i] = row
        formats[vid] = list(fmt)
        channels[vid] = row[14]
    model["rows"] = rows
    model["count"] = len(rows)
