"""Application entry point."""
from __future__ import annotations

import sys

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QComboBox

from layerwise import APP_NAME, __version__
from layerwise import brand
from layerwise.brand import ICON_PATH


class _NoWheelOnBoxes(QObject):
    """The scroll wheel never changes a spin box or a combo box (Paul, 21/10/2026: scrolling the side panel
    was nudging top / bottom layers on the way past). The event is swallowed here but left *ignored*, which
    is what makes Qt carry a real wheel on to the parent, so the side panel still scrolls under the box.
    (Re-sending the event to the parent would not do: Qt never propagates a synthesized wheel event.)"""

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.Wheel and isinstance(watched, (QAbstractSpinBox, QComboBox)):
            event.ignore()
            return True
        return super().eventFilter(watched, event)


UI_SCALES = (1.0, 1.15, 1.3, 1.5, 1.75)       # View > UI size; applied through QT_SCALE_FACTOR, so at start-up


def ui_scale() -> float:
    """The saved UI size (View > UI size), 1.0 when unset or nonsense."""
    from PySide6.QtCore import QSettings
    try:
        s = float(QSettings("CDG 3D TECH", APP_NAME).value("ui_scale", 1.0))
    except (TypeError, ValueError):
        return 1.0
    return s if 0.5 <= s <= 3.0 else 1.0


def main(argv: list[str] | None = None) -> int:
    # The fix engine runs the kernel in a second process (fix/engine.py). In the frozen app that process is this
    # same exe re-launched; freeze_support() is what makes the re-launch act as the worker and return.
    import multiprocessing
    multiprocessing.freeze_support()
    argv = list(sys.argv if argv is None else argv)

    # View > UI size scales every widget, font and picture (and the 3D view's pixel ratio) through Qt's own
    # scale factor, which has to be in the environment before the QApplication exists; hence the restart
    # when it changes (Paul, 22/10/2026). It multiplies the Windows display scaling, it does not replace it.
    import os
    scale = ui_scale()
    if abs(scale - 1.0) > 1e-6:
        os.environ["QT_SCALE_FACTOR"] = f"{scale:g}"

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
    # DEMO MODE (temporary, Paul 10/12/2026): --demo starts the way a new PC does. The saved style is put aside
    # (a first start is light) and put back when the demo closes, whatever was picked on the welcome card.
    demo = "--demo" in argv
    saved_theme = str(QSettings("CDG 3D TECH", APP_NAME).value("theme", "light"))
    brand.set_theme("light" if demo else saved_theme)
    app.setStyleSheet(brand.STYLESHEET)
    if ICON_PATH.exists():
        app.setWindowIcon(QIcon(str(ICON_PATH)))
    wheel_guard = _NoWheelOnBoxes(app)
    app.installEventFilter(wheel_guard)

    from layerwise.ui.main_window import MainWindow   # imported late: VTK is slow to load

    win = MainWindow()
    win.show()
    closing: list[bool] = []                 # set by the --screenshot grab: no more boxes after it

    # Licence: first run offers the trial, an ended trial asks for a key. "--no-licence-check" skips it for tests
    # from source only: the frozen exe ignores the switch (the source is readable, the switch must not be a bypass).
    if demo:
        from layerwise import licence
        if licence.status().allowed:                    # a demo needs a PC that may run the app at all
            from PySide6.QtCore import QTimer

            def _first_run() -> None:
                win.show_licence(first_run=True, demo=True)
                if not closing:
                    win.offer_tutorial(demo=True)
            QTimer.singleShot(300, _first_run)
        else:
            win.show_licence(first_run=licence.status().state == "none")
    elif "--no-licence-check" not in argv or getattr(sys, "frozen", False):
        from layerwise import licence
        st = licence.status()
        if st.state != "licensed":
            win.show_licence(first_run=st.state == "none")
        if licence.status().allowed and "--screenshot" not in argv and "--schematic" not in argv:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(300, win.offer_tutorial)      # the welcome card, once per PC (ui/tutorial.py)

    # Optional: a model path on the command line (the path after --screenshot is where the grab goes, not a model:
    # with no model before it, it used to be opened as one)
    not_models = {argv.index(flag) + 1 for flag in ("--screenshot", "--schematic") if flag in argv}
    for i, arg in enumerate(argv):
        if i >= 1 and i not in not_models and not arg.startswith("-"):
            win.open_path(arg, checks="now")
            break

    # --screenshot PATH: grab the window after it has rendered, then quit (used by the smoke test).
    # With --preview as well, press Preview G-code first and grab once the toolpaths are up (or after 90 s),
    # which is the only way to see the frozen build drive the bundled slicing engine.
    if "--screenshot" in argv:
        from PySide6.QtCore import QTimer
        import time
        out = argv[argv.index("--screenshot") + 1]

        def _grab() -> None:
            # the window; in a demo, the first-run box that is up over it
            ((app.activeModalWidget() if demo else None) or win).grab().save(out)
            closing.append(True)
            for w in app.topLevelWidgets():
                if w is not win and w.isVisible() and hasattr(w, "reject"):
                    w.reject()
            # quit once the box's own event loop has unwound: quitting from inside it tore Qt down under a
            # dialog still on the stack, and one run in four ended in an access violation at exit
            QTimer.singleShot(200, app.quit)

        if "--preview" in argv:
            t0 = time.monotonic()

            def _start() -> None:
                win.preview_gcode()
                _poll()

            def _poll() -> None:
                if win.viewport.previewing or time.monotonic() - t0 > 90:
                    QTimer.singleShot(800, _grab)
                else:
                    QTimer.singleShot(300, _poll)
            QTimer.singleShot(2500, _start)
        elif "--fix" in argv:
            # Scan and fix smoke: open the wizard on the loaded STEP, grab once the first preview is up
            QTimer.singleShot(1500, win.scan_and_fix)
            QTimer.singleShot(4000, _grab)
        else:
            QTimer.singleShot(3000, _grab)

    # --schematic PATH: write the schematics PDF of the loaded model, then quit. The frozen build's proof that
    # the kernel's line views (drawing.py) and the dimensions work inside it; with --picker as well, the picker is
    # built and its picture saved beside the PDF.
    if "--schematic" in argv:
        from PySide6.QtCore import QTimer
        sheet = argv[argv.index("--schematic") + 1]

        def _sheet() -> None:
            win.export_schematic(sheet)
            if "--picker" in argv and win.model is not None:        # and a picture of the picker, PATH + .png
                from layerwise import drawing
                from layerwise.rules import ALL_RULES
                from layerwise.ui.schematic_dialog import SchematicDialog
                lines = drawing.make(win.model)
                if lines is not None:
                    box = SchematicDialog(win.model, lines, win.panel.profile(), win.results, ALL_RULES, {}, None, win)
                    box.show()
                    app.processEvents()
                    box.grab().save(sheet + ".png")
                    box.close()
            closing.append(True)
            QTimer.singleShot(200, app.quit)
        QTimer.singleShot(2500, _sheet)

    rc = app.exec()
    win.shutdown_fix_engine()
    if demo:
        QSettings("CDG 3D TECH", APP_NAME).setValue("theme", saved_theme)
    return rc
