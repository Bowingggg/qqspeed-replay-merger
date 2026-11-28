"""Fast map-aware SAV selection without reading full motion payloads.

Only the common v34/v35/v37/v47/v55 header and profile byte lengths are read to prefilter
possible matches. The selected file is fully validated separately.
"""
from __future__ import annotations

from pathlib import Path
import struct

from .format_guard import HEAD_LEN, MAX_SAV_BYTES, SavFormatError


def peek_map_id(path: str | Path) -> int:
    path = Path(path)
    size = path.stat().st_size
    if not 600 <= size <= MAX_SAV_BYTES:
        raise SavFormatError("录像文件尺寸无效")
    with path.open("rb") as stream:
        head = stream.read(HEAD_LEN)
        if len(head) != HEAD_LEN:
            raise SavFormatError("录像文件头不完整，无法读取版本号")
        version=struct.unpack_from("<I", head)[0]
        if version not in (34,35,37,47,53,55,61):
            from .format_guard import SUPPORTED_SAV_VERSIONS
            raise SavFormatError(
                f"检测到不支持的 SAV 版本：v{version}。当前支持：{SUPPORTED_SAV_VERSIONS}。")
        lengths = struct.unpack_from("<6I", head, 216)
        if any(n > 8_000_000 for n in lengths):
            raise SavFormatError("Profile 长度异常")
        prefix_pos = HEAD_LEN + sum(lengths)
        if prefix_pos + 75 > size:
            raise SavFormatError("录像头部不完整")
        stream.seek(prefix_pos + 37)
        raw = stream.read(2)
        if len(raw) != 2:
            raise SavFormatError("缺少地图编号")
        return struct.unpack("<H", raw)[0]


def compatible_files(folder: str | Path, map_id: int) -> list[Path]:
    """Only immediate SAV children; no recursive scan or costly full replay decoding."""
    folder = Path(folder)
    result = []
    try:
        for path in folder.iterdir():
            if path.is_file() and path.suffix.casefold() == ".sav":
                try:
                    if peek_map_id(path) == map_id:
                        result.append(path)
                except (OSError, ValueError, struct.error):
                    continue
    except (OSError, ValueError):
        return []
    return sorted(result, key=lambda item: item.name.casefold())


def pick_same_map(parent, initial_folder, map_id: int):
    """Modal file picker that cannot highlight/accept a different map."""
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox

    dialog = tk.Toplevel(parent)
    dialog.title("选择同地图录像")
    dialog.geometry("700x475")
    dialog.minsize(530, 330)
    dialog.transient(parent)
    dialog.withdraw()
    # Geometrically attach to the invoking merger window, not screen (0, 0).
    # Following its <Configure> also keeps the picker with its parent when moved.
    def place_over_parent(_event=None):
        if not dialog.winfo_exists() or not parent.winfo_exists():
            return
        if _event is not None and _event.widget is not parent:
            return
        parent.update_idletasks()
        width,height=dialog.winfo_width(),dialog.winfo_height()
        if width<=1: width=700
        if height<=1: height=475
        sw,sh=dialog.winfo_screenwidth(),dialog.winfo_screenheight()
        x=parent.winfo_rootx()+(parent.winfo_width()-width)//2
        y=parent.winfo_rooty()+(parent.winfo_height()-height)//2
        x=max(0,min(x,sw-width))
        y=max(0,min(y,sh-height))
        dialog.geometry(f'+{x}+{y}')

    result = {"path": None}
    current = {"folder": Path(initial_folder)}
    label = tk.StringVar()
    summary = tk.StringVar()
    main = ttk.Frame(dialog, padding=16)
    main.pack(fill="both", expand=True)
    ttk.Label(main, text=f"仅显示地图 ID {map_id} 的 SAV 录像",
              font=("Microsoft YaHei UI", 11, "bold")).pack(anchor="w")
    ttk.Label(main, textvariable=label, wraplength=660).pack(
        fill="x", pady=(8, 4))
    holder = ttk.Frame(main)
    holder.pack(fill="both", expand=True)
    listing = tk.Listbox(holder, font=("Microsoft YaHei UI", 10),
                         selectmode="browse", exportselection=False)
    scrolling = ttk.Scrollbar(holder, command=listing.yview)
    listing.configure(yscrollcommand=scrolling.set)
    listing.pack(side="left", fill="both", expand=True)
    scrolling.pack(side="right", fill="y")
    ttk.Label(main, textvariable=summary).pack(anchor="w", pady=(7, 6))
    actions = ttk.Frame(main)
    actions.pack(fill="x")
    available = {"files": []}

    def refresh():
        folder = current["folder"]
        label.set(str(folder))
        listing.delete(0, "end")
        files = compatible_files(folder, map_id)
        available["files"] = files
        for path in files:
            listing.insert("end", path.name)
        summary.set(f"找到 {len(files)} 份同地图录像" if files
                    else "这个文件夹没有符合地图要求的 SAV，可更换文件夹。")
        if files:
            listing.selection_set(0)
            listing.activate(0)

    def choose_folder():
        folder = filedialog.askdirectory(parent=dialog, initialdir=str(
            current["folder"]), title="选择包含同地图录像的文件夹")
        if folder:
            current["folder"] = Path(folder)
            refresh()

    def accept(_event=None):
        selected = listing.curselection()
        if not selected:
            return
        path = available["files"][selected[0]]
        # Do not trust the prefilter alone: file may have changed on disk.
        from .format_guard import inspect_path
        try:
            info = inspect_path(path)
            if info.map_id != map_id:
                raise SavFormatError("文件地图已变化，不可选择")
        except (OSError, ValueError) as exc:
            messagebox.showerror("录像不可使用", str(exc), parent=dialog)
            refresh()
            return
        result["path"] = str(path)
        dialog.destroy()

    ttk.Button(actions, text="更换文件夹", command=choose_folder).pack(side="left")
    ttk.Button(actions, text="取消", command=dialog.destroy).pack(side="right")
    ttk.Button(actions, text="选择此录像", command=accept).pack(
        side="right", padx=(0, 9))
    listing.bind("<Double-Button-1>", accept)
    listing.bind("<Return>", accept)
    dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
    refresh()
    dialog.update_idletasks()
    place_over_parent()
    dialog.deiconify()
    follow_id=parent.bind('<Configure>',place_over_parent,add='+')
    try:
        dialog.grab_set()
        dialog.focus_set()
        parent.wait_window(dialog)
    finally:
        # Don't retain references/callbacks after the dialog closes.
        if follow_id:
            parent.unbind('<Configure>',follow_id)
    return result["path"]
