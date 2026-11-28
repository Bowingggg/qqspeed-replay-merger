"""QQSpeed Merger release entrypoint; independently test CLI and GUI."""
from __future__ import annotations
import os,sys,traceback
from pathlib import Path

def _failure(error):
    folder=Path(os.environ.get('LOCALAPPDATA') or str(Path.home()))/'QQSpeedReplayMerger'
    message=''.join(traceback.format_exception(type(error),error,error.__traceback__))
    try:
        folder.mkdir(parents=True,exist_ok=True)
        log=folder/'startup-error.log'
        log.write_text('QQSpeed Merger v0.8.17 startup exception\n'+message[-10000:],encoding='utf-8')
    except Exception:
        log=None
    details='程序启动失败，原因：'+str(error)
    if log is not None:details+='\n\n诊断日志：'+str(log)
    if len(sys.argv)>1:
        print(details,file=sys.stderr)
    else:
        # Native Windows fallback even when Tcl/Tk itself cannot be imported.
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,details,'QQ飞车录像合并器：启动失败',0x10)
        except Exception:pass

def main():
    try:
        if len(sys.argv)>1:
            from qqmerge.cli import main as run_cli
            return run_cli()
        from qqmerge.gui import main as run_gui
        run_gui()
        return 0
    except Exception as err:
        _failure(err)
        return 1

if __name__=='__main__':
    raise SystemExit(main())
