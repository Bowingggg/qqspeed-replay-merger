"""Elastic rewind with native per-actor sample cadence and normalized map progress.

Inputs remain immutable.  Each emitted 230-byte pose comes from an original row.
Only the replay clock and corresponding wall clocks are rewritten.
"""
from __future__ import annotations

from bisect import bisect_left
import math
import struct

RS = 230
MAX_EMITTED_ROWS = 200_000
MAX_REWINDS = 64


def readings(chunk: bytes):
    if len(chunk) % RS:
        raise ValueError("invalid 230B motion-frame stride")
    raw = []
    for i in range(len(chunk) // RS):
        t = struct.unpack_from("<I", chunk, i * RS)[0]
        prog = -struct.unpack_from("<f", chunk, i * RS + 36)[0]
        if not math.isfinite(prog):
            raise ValueError("non-finite track progress")
        raw.append((t, prog))
    if len(raw) < 20 or any(raw[i][0] < raw[i - 1][0] for i in range(1, len(raw))):
        raise ValueError("motion timestamps are invalid")
    # Absolute native remaining map distance is shared between same-map runs.
    # Independent start/end normalization creates artificial gaps at identical XYZ.
    highest=-float('inf')
    timeline=[]
    for t,p in raw:
        highest=max(highest,p)
        timeline.append((t,highest))
    return timeline


def _progress(times, distances, t):
    k = bisect_left(times, t)
    if k <= 0:
        return distances[0]
    if k >= len(times):
        return distances[-1]
    t0, t1 = times[k - 1], times[k]
    p0, p1 = distances[k - 1], distances[k]
    return p1 if t1 <= t0 else p0 + (p1 - p0) * (t - t0) / (t1 - t0)


def _time_at(times, distances, p):
    if p > distances[-1] + 1e-8:
        return None
    k = bisect_left(distances, p)
    if k <= 0:
        return float(times[0])
    if k >= len(times):
        return float(times[-1])
    p0, p1 = distances[k - 1], distances[k]
    t0, t1 = times[k - 1], times[k]
    return float(t1 if p1 <= p0 else t0 + (t1 - t0) * (p - p0) / (p1 - p0))


def plan(a, b, n_ms=500):
    if not 50 <= n_ms <= 30_000:
        raise ValueError("N must be within 0.05 .. 30 seconds")
    rows = [a, b]
    times = [[r[0] for r in stream] for stream in rows]
    progress = [[r[1] for r in stream] for stream in rows]
    ix, shifts = [0, 0], [0.0, 0.0]
    last_by_actor = [-1, -1]
    emitted, rewinds = [[], []], []
    armed = True
    last_rewind_t = -10**9
    original_end = max(times[0][-1], times[1][-1])
    # Base compact recordings include a start-grid segment before real movement.
    # Never trigger on native +36 pre-race noise.
    race_start = max(
        next((times[s][k] for k,p in enumerate(progress[s])
              if p-progress[s][0]>=10.),times[s][-1])
        for s in (0,1))
    baseline_ready=False
    for _ in range(MAX_EMITTED_ROWS):
        active = [s for s in (0, 1) if ix[s] < len(rows[s])]
        if not active:
            break
        side = min(active, key=lambda s: (times[s][ix[s]] + shifts[s], s))
        clock = max(int(round(times[side][ix[side]] + shifts[side])),
                    last_by_actor[side] + 1)
        if clock > original_end:
            break
        emitted[side].append((clock, ix[side]))
        ix[side] += 1
        last_by_actor[side] = clock

        # Both positions are evaluated at a single replay clock, using their
        # independent source playheads.  This does NOT add synthetic pose rows.
        play = [clock - shifts[s] for s in (0, 1)]
        pos = [_progress(times[s], progress[s], play[s]) for s in (0, 1)]
        if ix[0] >= len(a) or ix[1] >= len(b):
            continue
        if clock < race_start + 750:
            continue
        # Only arm after both vehicles have been physically near each other.
        # This rejects the source-recording initial +36 reference discrepancy.
        if not baseline_ready:
            if abs(pos[0]-pos[1]) <= 2.0:
                baseline_ready=True
            continue
        if not armed:
            # The post-pull streams may never be within 0.6 progress units,
            # especially for low-frequency shadows. A timed debounce lets
            # either racer become the next leader without oscillating.
            if clock-last_rewind_t >= 1500:
                armed = True
            else:
                continue

        # A full race may need more pulls than the bounded replay can store.
        # Once at capacity, stop rewinding without rejecting the entire merge.
        if len(rewinds) >= MAX_REWINDS:
            continue
        leader = 0 if pos[0] > pos[1] else 1
        trailer = 1 - leader
        t_reach = _time_at(times[trailer], progress[trailer], pos[leader])
        if t_reach is None or t_reach - play[trailer] <= n_ms:
            continue
        t_back = _time_at(times[leader], progress[leader], pos[trailer])
        if t_back is None or play[leader] - t_back < 50:
            continue
        target_row = bisect_left(times[leader], t_back)
        if target_row >= ix[leader] or times[leader][max(0,ix[leader]-1)] - times[leader][target_row] < 150:
            continue
        # Reject an apparent spatial match that leaves the recalculated time
        # lead intact (plateau/noisy +36 values can otherwise fake a pull).
        candidate_play=[play[0],play[1]]
        candidate_play[leader]=times[leader][target_row]
        candidate_pos=[_progress(times[s],progress[s],candidate_play[s]) for s in (0,1)]
        candidate_head=0 if candidate_pos[0]>=candidate_pos[1] else 1
        candidate_tail=1-candidate_head
        candidate_reach=_time_at(times[candidate_tail],progress[candidate_tail],candidate_pos[candidate_head])
        candidate_gap=max(0.,candidate_reach-candidate_play[candidate_tail]) if candidate_reach is not None else 0.
        if candidate_gap > min(125.,n_ms*0.25) or abs(candidate_pos[0]-candidate_pos[1])>0.75:
            continue
        # A finish-order forecast wrongly excluded one racer whenever scores
        # were close. Treat both sides symmetrically: whichever is leading now
        # is eligible for a pull. Score/UID metadata are assigned upstream;
        # rewound playheads may visually finish in a different order.
        old = ix[leader]
        actual_target_time = times[leader][target_row]
        actual_target_progress = progress[leader][target_row]
        # Only change leader source playhead. Clock & follower are untouched.
        ix[leader] = target_row
        shifts[leader] = clock + 1 - actual_target_time
        last_rewind_t = clock
        armed = False
        post_play = [clock - shifts[s] for s in (0, 1)]
        post_pos = [_progress(times[s], progress[s], post_play[s]) for s in (0, 1)]
        post_leader = 0 if post_pos[0] >= post_pos[1] else 1
        post_lag = 1 - post_leader
        post_reach = _time_at(times[post_lag], progress[post_lag], post_pos[post_leader])
        post_gap = max(0., post_reach-post_play[post_lag]) if post_reach is not None else 0.
        rewinds.append({"clock_ms": clock, "player": leader + 1,
                        "from_row": old, "to_row": target_row,
                        "gap_ms": int(round(t_reach - play[trailer])),
                        "source_rewind_ms": int(round(play[leader]-actual_target_time)),
                        "target_progress": pos[trailer],
                        "post_position_gap": abs(post_pos[0]-post_pos[1]),
                        "post_gap_ms": int(round(post_gap)),
                        "fixed_end_ms": original_end})
    else:
        raise ValueError("elastic planner exceeded maximum frame count")
    return emitted, rewinds


def rewrite_frames(frames, segments, n_ms=500):
    if len(segments) != 2:
        raise ValueError("exactly two native actor streams are required")
    chunks = [frames[s["start"] * RS:(s["start"] + s["count"]) * RS]
              for s in segments]
    schedule, events = plan(*(readings(chunk) for chunk in chunks), n_ms=n_ms)
    out, mappings = bytearray(), []
    for side, samples in enumerate(schedule):
        mapping = []
        for clock, source_index in samples:
            row = bytearray(chunks[side][source_index * RS:(source_index + 1) * RS])
            source_clock = struct.unpack_from("<I", row)[0]
            struct.pack_into("<I", row, 0, clock)
            for offset in (185, 193):
                old_wall = struct.unpack_from("<Q", row, offset)[0]
                struct.pack_into("<Q", row, offset, max(0, old_wall + clock - source_clock))
            out.extend(row)
            mapping.append((source_clock, clock, source_index))
        mappings.append(mapping)
    return bytes(out), [len(item) for item in schedule], events, mappings
