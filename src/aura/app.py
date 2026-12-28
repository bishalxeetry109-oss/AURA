"""KALI application bootstrap."""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

from aura.branding import APP_DISPLAY_NAME, APP_NAME
from aura.core.env import load_dotenv
from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.qt import QApplication, QIcon, QTimer
from aura.ui.theme.tokens import apply_app_font, build_qss, load_fonts, resolve_theme


def app_icon() -> QIcon:
    """Load the KALI mark if the Qt SVG plugin is available; else no icon."""
    svg = Path(__file__).resolve().parent / "ui" / "assets" / "kali.svg"
    if svg.is_file():
        icon = QIcon(str(svg))
        if not icon.isNull():
            return icon
    return QIcon()


def crash_log_path() -> Path:
    """Where unhandled UI errors are recorded."""
    from aura.core.config import data_dir

    path = data_dir() / "crash.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _write_crash(detail: str) -> None:
    try:
        with crash_log_path().open("a", encoding="utf-8") as handle:
            handle.write(detail + "\n")
    except OSError:
        pass


def resolve_workspace_arg(argv: list[str]) -> str:
    """Return the first existing folder passed on the command line, if any."""
    for arg in argv:
        if not arg or arg.startswith("-"):
            continue
        try:
            path = Path(arg).expanduser().resolve()
        except OSError:
            continue
        if path.is_dir():
            return str(path)
    return ""


def _install_excepthook(app: QApplication) -> None:
    """Record unhandled exceptions instead of losing them with a console traceback."""
    previous = sys.excepthook

    def handler(exc_type, exc, tb) -> None:
        _write_crash("".join(traceback.format_exception(exc_type, exc, tb)))
        previous(exc_type, exc, tb)
        from aura.ui.qt import QMessageBox

        QMessageBox.critical(
            None,
            "KALI IDE",
            f"{exc_type.__name__}: {exc}\n\nDetails were written to the crash log.",
        )

    sys.excepthook = handler


def main() -> int:
    # Optional local overrides. Missing .env is fine: defaults are local.
    load_dotenv()

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_DISPLAY_NAME)
    app.setApplicationDisplayName(APP_DISPLAY_NAME)
    app.setOrganizationName(APP_NAME)
    app.setDesktopFileName("kali-ide")

    _install_excepthook(app)

    state = AppState()
    state.initialize()
    try:
        from aura.integrations.ollama_tool_bridge import ensure_tool_bridge, stop_tool_bridge

        ai_cfg = getattr(getattr(state.config_service.config, "ai", None), "base_url", "")
        ensure_tool_bridge(str(ai_cfg or "http://127.0.0.1:11434"))
        app.aboutToQuit.connect(stop_tool_bridge)
    except Exception:
        pass
    load_fonts()
    apply_app_font(app)
    theme = resolve_theme(state.config_service.config.theme)
    app.setStyleSheet(build_qss(theme))
    icon = app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)

    splash = None
    try:
        from aura.ui.motion import motion_allowed
        from aura.ui.widgets.splash import SplashScreen

        splash = SplashScreen(theme=theme, animated=motion_allowed(state.config_service))
        splash.show()
        app.processEvents()
    except Exception:
        splash = None

    try:
        window = MainWindow(state)
    except Exception:
        detail = traceback.format_exc()
        _write_crash(detail)
        from aura.ui.qt import QMessageBox

        QMessageBox.critical(
            None,
            "KALI IDE could not start",
            "The workspace failed to open. The error was written to the crash log.\n\n"
            + detail.strip().splitlines()[-1],
        )
        return 1
    workspace_arg = resolve_workspace_arg(sys.argv[1:])
    if workspace_arg:
        try:
            window.open_workspace(workspace_arg)
        except Exception:
            _write_crash(traceback.format_exc())

    def _reveal() -> None:
        window.show()
        if splash is not None:
            splash.dismiss()

    if splash is not None and getattr(splash, "_animated", False):
        # Let the launch card animate for a beat before handing over to the shell.
        QTimer.singleShot(420, _reveal)
    else:
        _reveal()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
