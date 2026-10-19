"""Application entry point."""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from layerwise import APP_NAME, __version__
from layerwise import brand
from layerwise.brand import ICON_PATH


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)

    # Windows: give the process its own taskbar identity so the icon is ours, not python.exe's
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"CDG.LayerWise.{__version__}")
        except Exception:
            pass

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName("CDG 3D TECH")
    app.setStyle("Fusion")
    from PySide6.QtCore import QSettings
    brand.set_theme(str(QSettings("CDG 3D TECH", APP_NAME).value("theme", "light")))
    app.setStyleSheet(brand.STYLESHEET)
    if ICON_PATH.exists():
        app.setWindowIcon(QIcon(str(ICON_PATH)))

    from layerwise.ui.main_window import MainWindow   # imported late: VTK is slow to load

    win = MainWindow()
    win.show()

    # Licence: first run offers the trial, an ended trial asks for a key; "--no-licence-check" skips it for tests
    if "--no-licence-check" not in argv:
        from layerwise import licence
        st = licence.status()
        if st.state != "licensed":
            win.show_licence(first_run=st.state == "none")

    # Optional: a model path on the command line
    for arg in argv[1:]:
        if not arg.startswith("-"):
            win.open_path(arg)
            break

    # --screenshot PATH: grab the window after it has rendered, then quit (used by the smoke test)
    if "--screenshot" in argv:
        from PySide6.QtCore import QTimer
        out = argv[argv.index("--screenshot") + 1]

        def _grab() -> None:
            win.grab().save(out)
            app.quit()
        QTimer.singleShot(3000, _grab)

    return app.exec()
