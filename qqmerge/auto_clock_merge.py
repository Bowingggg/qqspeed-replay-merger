"""Apply the same verified standalone secondary clock repair before merging.

Only selected secondary actors from multi-player recordings; source SAV remains
byte-for-byte untouched. Do not synthesize frames or change source duration.
"""
from __future__ import annotations
from dataclasses import replace
from statistics import median
import struct

def repair_selected(view, source_players):
    if source_players<2 or not hasattr(view,'original'):
        return view,{'status':'not_multiplayer'}
    from savmerge import native,sav
    segs=native.segments(view.original)
    if len(segs)<2 or view.actor==segs[0]['actor']:
        return view,{'status':'primary_or_unknown'}
    # The previous shortcut looked only for duplicate timestamps. Original
    # multiplayer secondary recordings also exhibit 18/36/54ms timing jitter
    # with ZERO duplicates; standalone correction has no such threshold.
    from .clock_repair import restore_clock_rows
    try:
        fixed,stats=restore_clock_rows(view.frames)
    except ValueError as exc:
        return view,{'status':'unsafe_clock','reason':str(exc)}
    return replace(view,frames=fixed),{'status':'repaired',
        'method':'same_as_standalone_clock_repair','repeats':stats['original_duplicate'],**stats}
