# -*- coding: utf-8 -*-
"""savmerge -- two-player replay merge + generic appearance retargeting for QQ飞车 v55.

Public API (see tools/savmerge/cli.py for the command line):

    sav.Container.read_path(path)                container codec (byte-exact round trip)
    sav.identity(container)                      profile/descriptor/uid/entity/57B chain
    tail.parse_tail / tail.build_tail            per-player event arrays + appearance blocks
    appearance.read_reference(path)              appearance snapshot of a reference replay
    appearance.config_from_reference(ref, **kw)  explicit config (any car / skin / 4 slots)
    appearance.apply_to_container(c, ent, cfg)   apply + byte-level diff report
    merge.merge(src1, src2, cfg)                 build a real two-player replay + checks

Everything is read-only towards its inputs; the only writer is the caller that saves the
returned bytes.
"""
from . import sav, tail, appearance, merge  # noqa: F401

__all__ = ['sav', 'tail', 'appearance', 'merge']
