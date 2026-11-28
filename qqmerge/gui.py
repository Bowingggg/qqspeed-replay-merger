"""Responsive traditional desktop UI, standard-library tkinter/ttk only."""
from __future__ import annotations
import queue
import sys
from pathlib import Path
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .output import merge_to_directory
from .preferences import read_preferences, remember_folder
from .player_view import choices, _score_label
from .map_picker import peek_map_id, pick_same_map


class MergeWindow(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('QQ飞车录像合并器 v0.8.17')
        # Same multi-size ICO as the EXE, taskbar and Windows titlebar.
        icon_root=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent.parent))
        icon_file=icon_root/'QQSpeed_Merger.ico'
        if icon_file.is_file():
            self.iconbitmap(default=str(icon_file))

        self.geometry('780x744')
        self.minsize(710, 690)
        self.configure(bg='#f6f7fb')
        self._events = queue.Queue()
        self._cancel = threading.Event()
        self._worker = None
        self.playback_mode = tk.StringVar(value='皮筋式拉回')
        self.threshold = tk.StringVar(value='0.5')
        self.replace_board = tk.BooleanVar(value=False)
        self.description = tk.StringVar(value='')
        self.p1 = tk.StringVar()
        self.p2 = tk.StringVar()
        remembered = read_preferences()
        self.source_folder = remembered.get('source_dir', str(Path.home()))
        self.out = tk.StringVar(value=remembered.get('output_dir', str(Path.home() / '合并器输出')))
        self.status = tk.StringVar(value='就绪')
        self.last_repair_batch_report = None
        self.actor_vars=[tk.StringVar(),tk.StringVar()]
        self.racer_choices=[{},{}]
        self.racer_paths=[None,None]
        self.valid_paths=['','']
        self._render()
        self.description.trace_add('write',lambda *_:self._sync_description_button())
        self._sync_description_button()
        self.after(80, self._pump)

    def _render(self):
        style = ttk.Style(self)
        style.theme_use('vista' if 'vista' in style.theme_names() else 'clam')
        style.configure('TLabel', font=('Microsoft YaHei UI', 10))
        style.configure('TButton', font=('Microsoft YaHei UI', 10), padding=(12, 6))
        style.configure('Title.TLabel', font=('Microsoft YaHei UI', 17, 'bold'))
        style.configure('Hint.TLabel', font=('Microsoft YaHei UI', 9), foreground='#666d7a')
        style.configure('Inactive.TLabel',font=('Microsoft YaHei UI', 10),
                        foreground='#9a9a9a')
        # One-window layout: repair action is accessible beneath merge controls.
        pane=ttk.Frame(self,padding=(22,18))
        pane.pack(fill='both',expand=True)
        ttk.Label(pane, text='双人录像合并', style='Title.TLabel').pack(anchor='w')
        ttk.Label(pane, text='支持 v34/v35/v37/v47 单人、部分 v53、v55 单/多人、v61 已适配单人；同图跨版本合并',
                  style='Hint.TLabel').pack(anchor='w', pady=(3, 1))
        ttk.Label(pane, text='选取录像与玩家 → 设置保存文件夹 → 开始合并',
                  style='Hint.TLabel').pack(anchor='w', pady=(1, 12))
        self.entries = []
        self.path_widgets={}
        for title, variable, action in (
            ('玩家 1 录像', self.p1, lambda: self._choose_sav(self.p1)),
            ('玩家 2 录像', self.p2, lambda: self._choose_sav(self.p2)),
            ('保存到', self.out, self._choose_output),
        ):
            row = ttk.Frame(pane)
            row.pack(fill='x', pady=5)
            ttk.Label(row, text=title, width=13).pack(side='left')
            entry = ttk.Entry(row, textvariable=variable)
            entry.pack(side='left', fill='x', expand=True, padx=(0, 8))
            self.entries.append(entry)
            self.path_widgets[title]=(entry,None)
            if variable is self.p1 or variable is self.p2:
                slot=0 if variable is self.p1 else 1
                entry.bind('<FocusOut>', lambda _event,s=slot:self._check_typed_path(s))
            button = ttk.Button(row, text='浏览…', command=action)
            button.pack(side='right')
            self.entries.append(button)
            self.path_widgets[title]=(entry,button)
        self.racer_controls=[]
        for slot in (0,1):
            row=ttk.Frame(pane)
            row.pack(fill='x',pady=3)
            ttk.Label(row,text=f'玩家 {slot+1} 选择',width=13).pack(side='left')
            combo=ttk.Combobox(row,textvariable=self.actor_vars[slot],
                               state='readonly',values=(),width=55)
            combo.pack(side='left',fill='x',expand=True)
            self.racer_controls.append(combo)
            self.entries.append(combo)
        mode_row=ttk.Frame(pane)
        mode_row.pack(fill='x',pady=(9,4))
        ttk.Label(mode_row,text='播放模式',width=13).pack(side='left')
        mode=ttk.Combobox(mode_row,textvariable=self.playback_mode,state='readonly',
                          values=('同时起步','同时过线','皮筋式拉回'),width=25)
        mode.pack(side='left')
        self.entries.append(mode)
        self.threshold_label=ttk.Label(mode_row,text='拉回阈值 N（秒）')
        self.threshold_label.pack(side='left',padx=(15,4))
        self.threshold_entry=ttk.Entry(mode_row,textvariable=self.threshold,width=8)
        self.threshold_entry.pack(side='left')
        self.entries.append(self.threshold_entry)
        self.playback_mode.trace_add('write',lambda *_:self._sync_threshold_mode())
        self._sync_threshold_mode()
        # Introduction field is directly BETWEEN mode and car-replacement.
        description_row=ttk.Frame(pane)
        description_row.pack(fill='x',pady=(7,3))
        ttk.Label(description_row,text='简介：',width=13).pack(side='left')
        self.description_entry=ttk.Entry(description_row,textvariable=self.description)
        self.description_entry.pack(side='left',fill='x',expand=True)
        self.entries.append(self.description_entry)
        self.description_hint=ttk.Label(
            pane,text='简介留空则自动填写输出文件名；输入文字后可单独修改已有录像。',
            style='Hint.TLabel')
        self.description_hint.pack(anchor='w',pady=(2,6))
        board=ttk.Checkbutton(pane,text='替换车型为板车（不勾选则保留原车型与外改）',
                              variable=self.replace_board)
        board.pack(anchor='w',pady=(0,0))
        self.entries.append(board)
        self._sync_source_controls()
        for index in (0,1):
            self.racer_controls[index].bind(
                '<<ComboboxSelected>>',
                lambda event,slot=index:self._sync_distinct_racers(slot))
        # Persist directly entered paths as well as browse selections.
        self.p1.trace_add('write', lambda *_: self._changed_source_path(self.p1))
        self.p2.trace_add('write', lambda *_: self._changed_source_path(self.p2))
        self.out.trace_add('write', self._changed_output_path)
        ttk.Label(pane,text='不同玩家保持各自原始采样节奏；超过阈值自动拉回领先者。',
                  style='Hint.TLabel').pack(anchor='w',pady=(12,5))
        actions = ttk.Frame(pane)
        actions.pack(fill='x', pady=(14, 9))
        self.start_button = ttk.Button(actions, text='开始合并', command=self._start)
        self.start_button.pack(side='left')
        self.cancel_button = ttk.Button(actions, text='取消', command=self._stop,
                                        state='disabled')
        self.cancel_button.pack(side='left', padx=8)
        repair_row=ttk.Frame(pane)
        repair_row.pack(fill='x',pady=(4,2))
        self.repair_button=ttk.Button(repair_row,text='副视角录像修复（可多选）…',
                                      command=self._repair_choose)
        self.repair_button.pack(side='left')
        self.entries.append(self.repair_button)
        self.description_button=ttk.Button(repair_row,text='修改录像简介…',
                                           command=self._description_choose,state='disabled')
        self.description_button.pack(side='left',padx=(10,0))
        self.entries.append(self.description_button)
        ttk.Label(repair_row,text='多选用 Ctrl/Shift；输出到“保存到”',
                  style='Hint.TLabel').pack(side='left',padx=(12,0))
        # Two fixed lower panels: process result on the left, release notice on right.
        bottom=ttk.Frame(pane)
        bottom.pack(side='bottom',fill='x',pady=(5,0))
        bottom.columnconfigure(0,weight=1,uniform='foot')
        bottom.columnconfigure(1,weight=1,uniform='foot')
        self.status_box=tk.Label(bottom,textvariable=self.status,
            font=('Microsoft YaHei UI',9),anchor='nw',justify='left',
            relief='solid',bd=1,bg='#ffffff',fg='#333333',
            padx=7,pady=5,height=3,wraplength=310)
        self.status_box.grid(row=0,column=0,sticky='nsew',padx=(0,9))
        self.notice_box=tk.Label(bottom,
            text='本软件免费，若付费获得为盗版途径，请注意，软件来源搜B站视频“QQ飞车录像合并器”',
            font=('Microsoft YaHei UI',9),anchor='nw',justify='left',
            relief='solid',bd=1,bg='#ffffff',fg='#333333',
            padx=7,pady=5,height=3,wraplength=310)
        self.notice_box.grid(row=0,column=1,sticky='nsew',padx=(9,0))
        bottom.bind('<Configure>',self._layout_bottom_boxes)

    def _layout_bottom_boxes(self,event=None):
        width=max(200,self.winfo_width()-70)
        wrap=max(130,(width-36)//2-24)
        self.status_box.configure(wraplength=wrap)
        self.notice_box.configure(wraplength=wrap)

    def _sync_description_button(self):
        # Enable by text alone. The file is chosen when clicked, not as a
        # prerequisite for illuminating the separate edit button.
        busy=str(self.start_button.cget('state'))=='disabled' if hasattr(self,'start_button') else False
        enabled=bool(self.description.get().strip()) and not busy
        self.description_button.configure(state='normal' if enabled else 'disabled')

    def _sync_threshold_mode(self):
        enabled=self.playback_mode.get()=='皮筋式拉回'
        busy=bool(self._worker and self._worker.is_alive()) if hasattr(self,'_worker') else False
        self.threshold_entry.configure(state='normal' if enabled and not busy else 'disabled')
        self.threshold_label.configure(style='TLabel' if enabled else 'Inactive.TLabel')

    def _changed_source_path(self, variable):
        value=variable.get().strip()
        if value and Path(value).parent.is_dir():
            new_folder=str(Path(value).parent)
            if new_folder!=self.source_folder:
                self.source_folder=new_folder
                remember_folder('source_dir',new_folder)

    def _changed_output_path(self, *_):
        value=self.out.get().strip()
        if value and Path(value).is_dir():
            remember_folder('output_dir',value)

    def _sync_source_controls(self):
        ready=bool(self.valid_paths[0] and Path(self.valid_paths[0]).is_file())
        state='normal' if ready else 'disabled'
        for widget in self.path_widgets.get('玩家 2 录像',()):
            if widget is not None:
                widget.configure(state=state)
        if hasattr(self,'racer_controls') and len(self.racer_controls)>1:
            self.racer_controls[1].configure(state='readonly' if ready else 'disabled')

    def _clear_player_two(self):
        self.p2.set('')
        self.valid_paths[1]=''
        self.racer_paths[1]=None
        self.racer_choices[1]={}
        self.actor_vars[1].set('')
        self.racer_controls[1]['values']=()

    def _choose_sav(self, var):
        slot = 0 if var is self.p1 else 1
        if slot == 0:
            # Player 1 is the free map anchor, NEVER constrained by player 2.
            name = filedialog.askopenfilename(
                parent=self, title='选择 QQ飞车 SAV 录像',
                initialdir=self.source_folder,
                filetypes=[('QQ飞车 SAV 录像', '*.sav'), ('所有文件', '*.*')])
        else:
            if not self.valid_paths[0]:
                return
            try:
                required_map=peek_map_id(self.valid_paths[0])
            except (OSError, ValueError) as exc:
                messagebox.showerror('录像 1 不可读取',str(exc),parent=self)
                return
            name=pick_same_map(self,self.source_folder,required_map)
        if name and self._accept_source_path(slot,name):
            self.source_folder=str(Path(name).parent)
            remember_folder('source_dir',self.source_folder)

    def _accept_source_path(self, slot, filename):
        other = self.valid_paths[0] if slot == 1 else ''
        try:
            from .format_guard import inspect_path
            info = inspect_path(filename)
            if other and Path(other).is_file():
                expected = peek_map_id(other)
                if info.map_id != expected:
                    raise ValueError('两份录像必须属于同一地图，请重新选择。')
        except (OSError, ValueError) as exc:
            (self.p1 if slot==0 else self.p2).set(self.valid_paths[slot])
            messagebox.showerror('无法选择这份录像', str(exc), parent=self)
            return False
        var = self.p1 if slot == 0 else self.p2
        prev=self.valid_paths[slot]
        var.set(str(filename))
        self.valid_paths[slot]=str(filename)
        if slot == 0 and prev!=str(filename):
            self._clear_player_two()
        self._refresh_racers(slot)
        self._sync_distinct_racers(slot)
        self._sync_source_controls()
        return True

    def _check_typed_path(self, slot):
        var=self.p1 if slot==0 else self.p2
        name=var.get().strip()
        if not name or name==self.valid_paths[slot]:
            return
        if slot==1 and not self.valid_paths[0]:
            var.set('')
            return
        self._accept_source_path(slot,name)

    def _refresh_racers(self,slot):
        filename=(self.p1 if slot==0 else self.p2).get().strip()
        options={}
        items=[]
        selected=[]
        try:
            from .format_guard import inspect_path
            info=inspect_path(filename)
            for person in choices(filename):
                if not person['eligible']:
                    continue
                actor=person['actor']
                title=f"{person['name']}  {_score_label(person['score_ms'])}"
                # Identical names and results can occur; keep the actor only
                # as an internal mapping key, never as visible UI text.
                if title in options:
                    title += '  ' + ('（重复名称）' * (1+sum(k.startswith(title) for k in options)))
                else:
                    selected.append(title)
                options[title]=person
                items.append(title)
            self.racer_controls[slot]['values']=items
            self.racer_choices[slot]=options
            self.racer_paths[slot]=filename
            if len(selected)==1:
                self.actor_vars[slot].set(selected[0])
            else:
                self.actor_vars[slot].set('')
            self.status.set(f'已读取录像，可选 {len(items)} 名玩家。')
        except Exception as exc:
            self.racer_controls[slot]['values']=()
            self.racer_choices[slot]={}
            self.racer_paths[slot]=filename
            self.actor_vars[slot].set('')
            messagebox.showerror('无法读取玩家列表',str(exc),parent=self)

    def _sync_distinct_racers(self, changed_slot):
        # One SAV may be used twice, but its same actor may not be used twice.
        # Filter the opposite combobox dynamically; selection mapping stays
        # actor-based, not nickname-based (duplicates can share names/times).
        paths=[self.racer_paths[0],self.racer_paths[1]]
        same=bool(paths[0] and paths[1] and
                  Path(paths[0]).resolve()==Path(paths[1]).resolve())
        for slot in (0,1):
            own=self.racer_choices[slot]
            other_slot=1-slot
            excluded=None
            if same:
                selected=self.racer_choices[other_slot].get(
                    self.actor_vars[other_slot].get())
                if selected is not None:
                    excluded=selected['actor']
            available=[name for name,item in own.items()
                       if not same or item['actor']!=excluded]
            self.racer_controls[slot]['values']=available
            current=self.actor_vars[slot].get()
            if current and current not in available:
                self.actor_vars[slot].set(available[0] if available else '')
            elif not current and len(available)==1:
                self.actor_vars[slot].set(available[0])
        # The side the user just selected takes precedence when a collision
        # exists, so repeat after the other side has been changed.
        if same:
            chosen=self.racer_choices[changed_slot].get(
                self.actor_vars[changed_slot].get())
            if chosen:
                other=1-changed_slot
                old=self.racer_choices[other].get(self.actor_vars[other].get())
                if old and old['actor']==chosen['actor']:
                    alternatives=[name for name,item in self.racer_choices[other].items()
                                  if item['actor']!=chosen['actor']]
                    self.actor_vars[other].set(alternatives[0] if alternatives else '')
            for slot in (0,1):
                selected=self.racer_choices[1-slot].get(
                    self.actor_vars[1-slot].get())
                excluded=selected['actor'] if selected else None
                self.racer_controls[slot]['values']=[
                    name for name,item in self.racer_choices[slot].items()
                    if item['actor']!=excluded]

    def _selected_actor(self,slot):
        filename=(self.p1 if slot==0 else self.p2).get().strip()
        if self.racer_paths[slot]!=filename:
            self._refresh_racers(slot)
        item=self.racer_choices[slot].get(self.actor_vars[slot].get())
        if item is None or not item['eligible']:
            raise ValueError(f'请选择玩家 {slot+1} 录像中资料完整的一位玩家')
        return item['actor']

    def _choose_output(self):
        folder = filedialog.askdirectory(parent=self, title='选择合并器输出目录',
                                         initialdir=self.out.get() if Path(self.out.get()).is_dir() else str(Path(self.out.get()).parent))
        if folder:
            self.out.set(folder)
            remember_folder('output_dir', folder)

    def _start(self):
        if self._worker and self._worker.is_alive():
            return
        p1, p2, dest = self.p1.get().strip(), self.p2.get().strip(), self.out.get().strip()
        if not (p1 and p2 and dest):
            messagebox.showerror('缺少输入', '请先选择两份单人 SAV 和输出文件夹。', parent=self)
            return
        if self.playback_mode.get()=='皮筋式拉回':
            try:
                threshold=float(self.threshold.get().strip())
                if not 0.05 <= threshold <= 30:
                    raise ValueError()
            except ValueError:
                messagebox.showerror('阈值错误','N 必须是 0.05 到 30 秒。',parent=self)
                return
        else:
            # N is irrelevant to start/finish modes; stale edits never block them.
            threshold=0.5
        try:
            actor_a=self._selected_actor(0)
            actor_b=self._selected_actor(1)
            from .format_guard import inspect_path
            im1=inspect_path(p1)
            im2=inspect_path(p2)
            if im1.map_id!=im2.map_id:
                raise ValueError(f'地图不一致：{im1.map_id} ≠ {im2.map_id}')
            if Path(p1).resolve()==Path(p2).resolve() and actor_a==actor_b:
                raise ValueError('同一录像需要选择不同的两位玩家')
        except (OSError, ValueError) as exc:
            messagebox.showerror('玩家或地图不匹配',str(exc),parent=self)
            return
        mode={'同时起步':'simultaneous_start','同时过线':'simultaneous_finish','皮筋式拉回':'elastic_rewind'}[self.playback_mode.get()]
        board_enabled=bool(self.replace_board.get())
        description=self.description.get().strip()  # '' means final output filename
        remember_folder('output_dir', dest)
        if not Path(p1).parent.is_dir():
            raise ValueError('来源目录不存在')
        # Preserve the most recently selected directory, never reset from player 1.
        # File decoding is performed inside the worker. Even a large or corrupt SAV
        # must never freeze the GUI's event loop during preflight.
        self._cancel.clear()
        self.start_button.configure(state='disabled')
        self.cancel_button.configure(state='normal')
        for widget in self.entries:
            widget.configure(state='disabled')
        self._sync_description_button()
        self.status.set('正在读取录像…')

        def run():
            try:
                target, report = merge_to_directory(
                    p1, p2, dest, playback_mode=mode, threshold_s=threshold,
                    replace_board=board_enabled,
                    source_a_actor=actor_a,source_b_actor=actor_b,
                    description=description, cancelled=self._cancel.is_set,
                    on_phase=lambda phase: self._events.put(('phase', phase)))
                self._events.put(('done', target, report))
            except Exception as exc:
                self._events.put(('error', str(exc)))
        self._worker = threading.Thread(target=run, daemon=True, name='SAV-merge-worker')
        self._worker.start()

    def _description_choose(self):
        if self._worker and self._worker.is_alive():
            return
        text=self.description.get().strip()
        if not text:return
        source=filedialog.askopenfilename(
            parent=self,title='选择需要单独修改简介的 SAV',
            initialdir=self.source_folder,
            filetypes=[('QQ飞车 SAV 录像','*.sav')])
        if not source:return
        folder=self.out.get().strip()
        if not folder:
            messagebox.showerror('缺少保存目录','请先设置保存到目录。',parent=self)
            return
        self._cancel.clear()
        self.start_button.configure(state='disabled')
        self.cancel_button.configure(state='normal')
        for widget in self.entries:
            widget.configure(state='disabled')
        self._sync_description_button()
        self.status.set('正在单独修改录像简介…')
        def work():
            try:
                from .description_workflow import publish_single_description
                output,info=publish_single_description(
                    source,folder,text,cancelled=self._cancel.is_set)
                self._events.put(('description_done',output,info))
            except Exception as exc:
                self._events.put(('error',str(exc)))
        self._worker=threading.Thread(target=work,daemon=True,name='SAV-description-edit')
        self._worker.start()

    def _repair_choose(self):
        if self._worker and self._worker.is_alive():
            return
        # Selecting only one SAV preserves the original single-source workflow.
        selected=filedialog.askopenfilenames(
            parent=self,title='选择需要修复副视角的 SAV（可多选）',
            initialdir=self.source_folder,
            filetypes=[('QQ飞车录像','*.sav')])
        if not selected:
            return
        sources=tuple(selected) if not isinstance(selected,str) else (selected,)
        if not sources:
            return
        destination=self.out.get().strip()
        if not destination:
            messagebox.showerror('缺少保存目录','请先设置“保存到”目录。',parent=self)
            return
        description=self.description.get().strip()
        source_dir=str(Path(sources[0]).parent)
        if Path(source_dir).is_dir():
            self.source_folder=source_dir
            remember_folder('source_dir',source_dir)
        self._cancel.clear()
        self.start_button.configure(state='disabled')
        self.cancel_button.configure(state='normal')
        for widget in self.entries:
            widget.configure(state='disabled')
        self._sync_description_button()
        self.last_repair_batch_report=None
        self.status.set(f'正在批量修复副视角录像（已选择 {len(sources)} 份）…')
        def work():
            try:
                from .repair_batch import repair_many
                report=repair_many(
                    sources,destination,description,
                    cancelled=self._cancel.is_set,
                    progress=lambda stage,index,total,source,detail:
                        self._events.put(('repair_progress',stage,index,total,
                                          Path(source).name,detail)))
                if report['total']==1 and report['success']==1:
                    item=report['successes'][0]
                    self._events.put(('done',Path(item['output']),item['clock_report']))
                elif report['total']==1 and report['failed']==1:
                    self._events.put(('error',report['failures'][0]['error']))
                else:
                    self._events.put(('repair_batch_done',report))
            except Exception as exc:
                self._events.put(('error',str(exc)))
        self._worker=threading.Thread(target=work,daemon=True,
                                      name='SAV-secondary-batch-repair')
        self._worker.start()

    def _stop(self):
        self._cancel.set()
        self.status.set('正在取消…')
        self.cancel_button.configure(state='disabled')

    def _pump(self):
        try:
            while True:
                event = self._events.get_nowait()
                if event[0] == 'phase':
                    phase=event[1]
                    if '校验两份录像' in phase or '加载固定' in phase:
                        status='正在读取录像…'
                    elif '合并数据已验证' in phase:
                        status='正在写入录像…'
                    elif '独立回读' in phase:
                        status='正在检查输出文件…'
                    elif '修复' in phase or '纠正' in phase:
                        status=phase+'…'
                    else:
                        status='正在合并录像…'
                    self.status.set(status)
                elif event[0] == 'done':
                    target, report = event[1:]
                    self._reset()
                    if isinstance(report,list):
                        fallback=sum(x.get('clock_source')=='aux193_fallback' for x in report)
                        estimated=sum(x.get('estimated_clock',False) for x in report)
                        addition=f'；旧版估计时钟 {estimated} 条' if estimated else ''
                        self.status.set(f'副视角修复完成（{len(report)} 条；备用时钟 {fallback} 条{addition}）：' + str(target))
                    else:
                        self.status.set('输出：' + str(target))

                elif event[0] == 'repair_progress':
                    _,stage,index,total,name,detail=event
                    if stage=='start':
                        self.status.set(f'修复副视角 {index}/{total}：{name}')
                    elif stage=='success':
                        self.status.set(f'修复副视角 {index}/{total} 已完成：{name}')
                    elif stage=='failed':
                        self.status.set(f'修复副视角 {index}/{total} 未通过：{name}；继续下一份')
                elif event[0] == 'repair_batch_done':
                    report=event[1]
                    self.last_repair_batch_report=report
                    self._reset()
                    total=report['total']
                    passed=report['success']
                    failed=report['failed']
                    skipped=report['skipped']
                    summary=f'副视角批量修复完成：共 {total} 份，成功 {passed}、失败 {failed}'
                    if skipped:
                        summary+=f'、取消/未处理 {skipped}'
                    summary+='；结果保存在：'+report['destination']
                    self.status.set(summary)
                    if failed:
                        lines=[f"{x['name']}：{x['error']}" for x in report['failures'][:8]]
                        if failed>8:
                            lines.append(f'其余 {failed-8} 份失败文件未在弹窗中展示')
                        messagebox.showwarning('副视角批量修复结果',
                            summary+'\n\n失败明细：\n'+'\n'.join(lines),parent=self)
                    elif skipped:
                        pass
                    else:
                        messagebox.showinfo('副视角批量修复完成',summary,parent=self)
                elif event[0] == 'description_done':
                    target,info=event[1:]
                    self._reset()
                    self.status.set('简介已修改，原录像未改动：'+str(target))
                elif event[0] == 'error':
                    self._reset()
                    self.status.set('失败：' + event[1])
                    messagebox.showerror('处理失败', event[1], parent=self)
        except queue.Empty:
            pass
        self.after(80, self._pump)

    def _reset(self):
        self.start_button.configure(state='normal')
        self.cancel_button.configure(state='disabled')
        for widget in self.entries:
            widget.configure(state='normal')
        for combo in self.racer_controls:
            combo.configure(state='readonly')
        self._sync_source_controls()
        self._sync_threshold_mode()
        self._sync_description_button()


def main():
    MergeWindow().mainloop()


if __name__ == '__main__':
    main()
