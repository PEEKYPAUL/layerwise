"""The Export report dialog: PDF or HTML, where to save it, and whether to open it afterwards."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QRadioButton, QVBoxLayout, QWidget)

FORMATS = {
    "pdf": ("PDF", "Prints and emails well: the pass / fail list, six views and every finding.", "PDF report (*.pdf)"),
    "html": ("HTML", "Opens in any browser, nothing to install; the same content on one scrolling page.", "HTML report (*.html)"),
}


class ExportDialog(QDialog):
    def __init__(self, defaults: dict[str, Path], parent: QWidget | None = None, initial: str = "pdf") -> None:
        super().__init__(parent)
        self.setWindowTitle("Export report")
        self.setModal(True)
        self.setMinimumWidth(520)
        self._defaults = defaults
        self._radios: dict[str, QRadioButton] = {}

        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        head = QLabel("FORMAT")
        head.setObjectName("Heading")
        lay.addWidget(head)
        for key, (name, blurb, _filt) in FORMATS.items():
            rb = QRadioButton(name)
            rb.setChecked(key == initial)
            rb.toggled.connect(lambda on, k=key: on and self._format_changed(k))
            self._radios[key] = rb
            lay.addWidget(rb)
            sub = QLabel(blurb)
            sub.setObjectName("Sub")
            sub.setIndent(24)
            sub.setWordWrap(True)
            lay.addWidget(sub)

        head2 = QLabel("SAVE AS")
        head2.setObjectName("Heading")
        lay.addWidget(head2)
        row = QHBoxLayout()
        self.path = QLineEdit(str(defaults[initial]))
        self.path.setCursorPosition(0)
        row.addWidget(self.path, 1)
        browse = QPushButton("Browse...")
        browse.setObjectName("Secondary")
        browse.clicked.connect(self._browse)
        row.addWidget(browse)
        lay.addLayout(row)

        self.open_after = QCheckBox("Open the report when it is saved")
        self.open_after.setChecked(True)
        lay.addWidget(self.open_after)

        buttons = QDialogButtonBox()
        self.btn_export = buttons.addButton("Export", QDialogButtonBox.ButtonRole.AcceptRole)
        cancel = buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        cancel.setObjectName("Secondary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons, 0, Qt.AlignmentFlag.AlignRight)

    # ---- state ---------------------------------------------------------------------------------
    def format(self) -> str:
        return next(k for k, rb in self._radios.items() if rb.isChecked())

    def chosen_path(self) -> Path:
        p = Path(self.path.text().strip() or str(self._defaults[self.format()]))
        want = "." + self.format()
        if p.suffix.lower() != want:
            p = p.with_suffix(want)
        return p

    def _format_changed(self, key: str) -> None:
        """Keep the extension in step; if the path is still a default, swap to that format's default."""
        current = Path(self.path.text().strip()) if self.path.text().strip() else None
        if current is None or current in self._defaults.values():
            self.path.setText(str(self._defaults[key]))
        else:
            self.path.setText(str(current.with_suffix("." + key)))
        self.path.setCursorPosition(0)

    def _browse(self) -> None:
        key = self.format()
        start = self.path.text().strip() or str(self._defaults[key])
        chosen, _ = QFileDialog.getSaveFileName(self, "Save report as", start, FORMATS[key][2])
        if chosen:
            self.path.setText(chosen)
            self.path.setCursorPosition(0)
