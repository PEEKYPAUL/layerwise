"""The licence dialog: trial status, machine ID, key entry, and how to buy."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QPushButton,
                               QVBoxLayout, QWidget)

from layerwise import APP_NAME, licence


class LicenceDialog(QDialog):
    """Returns Accepted when the app may run (trial started or still running, or a key activated)."""

    def __init__(self, parent: QWidget | None = None, first_run: bool = False, demo: bool = False) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} licence")
        self.setModal(True)
        self.setMinimumWidth(560)
        self.mid = licence.machine_id()
        self.status = licence.status()
        # DEMO MODE (temporary, Paul 10/12/2026): the box as a brand-new PC sees it, the trial offer and all,
        # while the real licence on this PC is neither read out nor touched
        self.demo = demo
        if demo:
            self.status = licence.Status("none")

        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        title = QLabel(APP_NAME)
        title.setObjectName("Title")
        lay.addWidget(title)
        self.lbl_status = QLabel()
        self.lbl_status.setWordWrap(True)
        lay.addWidget(self.lbl_status)

        # ---- machine ID
        h = QLabel("THIS PC")
        h.setObjectName("Heading")
        lay.addWidget(h)
        row = QHBoxLayout()
        self.lbl_mid = QLabel(self.mid)
        self.lbl_mid.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_mid.setStyleSheet("font-family: Consolas, monospace; font-size: 12pt; font-weight: 700;")
        row.addWidget(self.lbl_mid, 1)
        btn_copy = QPushButton("Copy")
        btn_copy.setObjectName("Secondary")
        btn_copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.mid))
        row.addWidget(btn_copy)
        lay.addLayout(row)
        note = QLabel(f"A licence is issued for this machine ID. Email it to {licence.CONTACT_EMAIL} and you will "
                      "receive a key by return.")
        note.setObjectName("Sub")
        note.setWordWrap(True)
        lay.addWidget(note)

        # ---- key entry
        h2 = QLabel("LICENCE KEY")
        h2.setObjectName("Heading")
        lay.addWidget(h2)
        self.txt_key = QPlainTextEdit()
        self.txt_key.setPlaceholderText("Paste the key from your licence email here (it starts with LW1-)")
        self.txt_key.setFixedHeight(72)
        lay.addWidget(self.txt_key)
        krow = QHBoxLayout()
        self.btn_activate = QPushButton("Activate")
        self.btn_activate.clicked.connect(self._activate)
        krow.addWidget(self.btn_activate)
        btn_file = QPushButton("Load key file...")
        btn_file.setObjectName("Secondary")
        btn_file.clicked.connect(self._load_file)
        krow.addWidget(btn_file)
        krow.addStretch(1)
        lay.addLayout(krow)

        # ---- actions
        arow = QHBoxLayout()
        self.btn_buy = QPushButton("Email Paul for a licence")
        self.btn_buy.setObjectName("Secondary")
        self.btn_buy.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(licence.mailto(self.mid))))
        arow.addWidget(self.btn_buy)
        arow.addStretch(1)
        self.btn_trial = QPushButton(f"Try free for {licence.TRIAL_DAYS} days")
        self.btn_trial.clicked.connect(self._start_trial)
        arow.addWidget(self.btn_trial)
        self.btn_continue = QPushButton("Continue")
        self.btn_continue.clicked.connect(self.accept)
        arow.addWidget(self.btn_continue)
        self.btn_close = QPushButton("Close")
        self.btn_close.setObjectName("Secondary")
        self.btn_close.clicked.connect(self.reject)
        arow.addWidget(self.btn_close)
        lay.addLayout(arow)
        self._refresh(first_run)

    # ---- state ---------------------------------------------------------------------------------
    def _refresh(self, first_run: bool = False) -> None:
        s = self.status
        if s.state == "licensed" and s.licence is not None:
            lic = s.licence
            who = lic.name + (f", {lic.company}" if lic.company else "")
            self.lbl_status.setText(f"<b>Licensed</b> to {who}. Licence {lic.id}, issued {licence.fmt_date(lic.issued)}, "
                                    f"expires {licence.fmt_date(lic.expires)}, "
                                    f"{'any PC' if lic.machine == '*' else 'this PC'}.")
            self.btn_trial.hide()
            self.btn_continue.setText("Close")
            self.btn_close.hide()
        elif s.state == "trial":
            self.lbl_status.setText(f"<b>Trial:</b> {s.days_left} day{'s' if s.days_left != 1 else ''} left. "
                                    f"Enter a licence key below, or email {licence.CONTACT_EMAIL} to buy one.")
            self.btn_trial.hide()
            self.btn_continue.setText("Continue trial")
            self.btn_close.hide()
        elif s.state == "none":
            self.lbl_status.setText(f"Welcome. Try {APP_NAME} free for {licence.TRIAL_DAYS} days, or enter a licence key. "
                                    f"To buy a licence, email {licence.CONTACT_EMAIL} with the machine ID below.")
            self.btn_continue.hide()
        else:
            extra = f" {s.note}" if s.note else ""
            self.lbl_status.setText(f"<b>Your {licence.TRIAL_DAYS} day trial has ended.</b>{extra} To keep using {APP_NAME}, "
                                    f"email {licence.CONTACT_EMAIL} with the machine ID below to obtain a licence, "
                                    "then paste the key here.")
            self.btn_trial.hide()
            self.btn_continue.hide()
        self.lbl_status.setTextFormat(Qt.TextFormat.RichText)

    def _start_trial(self) -> None:
        if self.demo:
            self.accept()                      # nothing is recorded in a demo
            return
        self.status = licence.start_trial()
        self.accept()

    def _activate(self) -> None:
        key = self.txt_key.toPlainText()
        try:
            info = licence.activate(key)
        except licence.LicenceError as exc:
            QMessageBox.warning(self, APP_NAME, str(exc))
            return
        self.status = licence.status()
        who = info.name + (f", {info.company}" if info.company else "")
        QMessageBox.information(self, APP_NAME, f"Thank you. {APP_NAME} is now licensed to {who}.")
        self.accept()

    def _load_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open licence key file", str(Path.home()),
                                              "LayerWise licence (*.lwlic *.txt);;All files (*.*)")
        if path:
            try:
                self.txt_key.setPlainText(Path(path).read_text(encoding="utf-8").strip())
            except OSError as exc:
                QMessageBox.warning(self, APP_NAME, f"Could not read {path}:\n\n{exc}")
