"""LayerWise Licence Maker: Paul's small offline program for issuing licence keys.

Run from source:   .venv\\Scripts\\python.exe tools\\licence_maker.py
Build an exe:      tools\\build_licence_maker.cmd   ->  dist\\LicenceMaker\\LicenceMaker.exe
Keep layerwise_signing.key next to the exe (or in C:\\dev\\layerwise-keys). Never ship this program
or the private key to customers.
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE))

from PySide6.QtCore import QDate, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QIcon  # noqa: E402
from PySide6.QtWidgets import (QApplication, QCheckBox, QDateEdit, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,  # noqa: E402
                               QHeaderView, QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import licence_issuer as issuer  # noqa: E402
from layerwise import brand, licence  # noqa: E402

TITLE = "LayerWise Licence Maker"


class MakerWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(TITLE)
        self.resize(760, 760)
        self.key_path: Path | None = issuer.find_private_key()
        self.last: issuer.Issued | None = None

        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(10)

        title = QLabel(TITLE)
        title.setObjectName("Title")
        lay.addWidget(title)
        sub = QLabel("Issues signed LayerWise licence keys offline. Keep this program and the private key to yourself.")
        sub.setObjectName("Sub")
        lay.addWidget(sub)

        # ---- private key
        krow = QHBoxLayout()
        self.lbl_key = QLabel()
        self.lbl_key.setWordWrap(True)
        krow.addWidget(self.lbl_key, 1)
        btn_key = QPushButton("Choose key file...")
        btn_key.setObjectName("Secondary")
        btn_key.clicked.connect(self._choose_key)
        krow.addWidget(btn_key)
        lay.addLayout(krow)

        # ---- form
        gb = QGroupBox("NEW LICENCE")
        form = QFormLayout(gb)
        form.setHorizontalSpacing(12)
        self.ed_name = QLineEdit()
        self.ed_name.setPlaceholderText("Jane Smith")
        form.addRow("Name", self.ed_name)
        self.ed_company = QLineEdit()
        self.ed_company.setPlaceholderText("Acme Ltd (optional)")
        form.addRow("Company", self.ed_company)
        mrow = QHBoxLayout()
        self.ed_machine = QLineEdit()
        self.ed_machine.setPlaceholderText("LW-1A2B-3C4D-5E6F, from the customer's licence box")
        mrow.addWidget(self.ed_machine, 1)
        self.chk_any = QCheckBox("Any PC (company-wide)")
        self.chk_any.toggled.connect(lambda on: self.ed_machine.setEnabled(not on))
        mrow.addWidget(self.chk_any)
        form.addRow("Machine ID", mrow)
        erow = QHBoxLayout()
        self.chk_expires = QCheckBox("Expires on")
        self.date_expires = QDateEdit(QDate.currentDate().addYears(1))
        self.date_expires.setCalendarPopup(True)
        self.date_expires.setDisplayFormat("dd/MM/yyyy")
        self.date_expires.setEnabled(False)
        self.chk_expires.toggled.connect(self.date_expires.setEnabled)
        erow.addWidget(self.chk_expires)
        erow.addWidget(self.date_expires)
        erow.addWidget(QLabel("(leave unticked for a perpetual key)"))
        erow.addStretch(1)
        form.addRow("Expiry", erow)
        self.ed_notes = QLineEdit()
        self.ed_notes.setPlaceholderText("Order / invoice reference (optional, ledger only)")
        form.addRow("Notes", self.ed_notes)
        self.btn_generate = QPushButton("Generate key")
        self.btn_generate.setMinimumHeight(36)
        self.btn_generate.clicked.connect(self._generate)
        form.addRow("", self.btn_generate)
        lay.addWidget(gb)

        # ---- result
        gb2 = QGroupBox("KEY")
        v2 = QVBoxLayout(gb2)
        self.txt_key = QPlainTextEdit()
        self.txt_key.setReadOnly(True)
        self.txt_key.setFixedHeight(80)
        self.txt_key.setPlaceholderText("The key appears here")
        v2.addWidget(self.txt_key)
        rrow = QHBoxLayout()
        self.btn_copy = QPushButton("Copy key")
        self.btn_copy.clicked.connect(lambda: self._copy(self.last.key if self.last else ""))
        self.btn_email = QPushButton("Copy email text")
        self.btn_email.setObjectName("Secondary")
        self.btn_email.clicked.connect(lambda: self._copy(issuer.email_text(self.last) if self.last else ""))
        self.btn_save = QPushButton("Save as .lwlic file...")
        self.btn_save.setObjectName("Secondary")
        self.btn_save.clicked.connect(self._save_file)
        for b in (self.btn_copy, self.btn_email, self.btn_save):
            b.setEnabled(False)
            rrow.addWidget(b)
        rrow.addStretch(1)
        v2.addLayout(rrow)
        lay.addWidget(gb2)

        # ---- verify
        gb3 = QGroupBox("CHECK A KEY")
        v3 = QHBoxLayout(gb3)
        self.ed_check = QLineEdit()
        self.ed_check.setPlaceholderText("Paste any key to see who it was issued to")
        v3.addWidget(self.ed_check, 1)
        btn_check = QPushButton("Check")
        btn_check.setObjectName("Secondary")
        btn_check.clicked.connect(self._check)
        v3.addWidget(btn_check)
        lay.addWidget(gb3)

        # ---- ledger
        h = QLabel("ISSUED KEYS")
        h.setObjectName("Heading")
        lay.addWidget(h)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Issued", "Licence", "Name", "Company", "Machine", "Expires"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.itemSelectionChanged.connect(self._ledger_pick)
        lay.addWidget(self.table, 1)
        self.statusBar().showMessage("Ready.")
        self._refresh_key_label()
        self._load_ledger()

    # ---- private key -----------------------------------------------------------------------
    def _refresh_key_label(self) -> None:
        if self.key_path is None:
            self.lbl_key.setText("<b style='color:#C8322D'>Private signing key not found.</b> Put layerwise_signing.key "
                                 "next to this program, or choose it.")
            self.btn_generate.setEnabled(False)
            return
        try:
            issuer.load_private_key(self.key_path)
        except Exception as exc:
            self.lbl_key.setText(f"<b style='color:#C8322D'>Key problem:</b> {exc}")
            self.btn_generate.setEnabled(False)
            return
        self.lbl_key.setText(f"Signing key: <b>{self.key_path}</b> (matches the key built into LayerWise)")
        self.btn_generate.setEnabled(True)

    def _choose_key(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose the private signing key", str(Path.home()),
                                              "Private key (*.key *.pem);;All files (*.*)")
        if path:
            self.key_path = Path(path)
            self._refresh_key_label()
            self._load_ledger()

    # ---- issuing --------------------------------------------------------------------------------
    def _generate(self) -> None:
        if self.key_path is None:
            return
        machine = "*" if self.chk_any.isChecked() else self.ed_machine.text()
        expires = None
        if self.chk_expires.isChecked():
            q = self.date_expires.date()
            expires = date(q.year(), q.month(), q.day())
        try:
            self.last = issuer.issue(self.key_path, self.ed_name.text(), self.ed_company.text(), machine, expires,
                                     self.ed_notes.text())
        except Exception as exc:
            QMessageBox.warning(self, TITLE, str(exc))
            return
        self.txt_key.setPlainText(self.last.key)
        for b in (self.btn_copy, self.btn_email, self.btn_save):
            b.setEnabled(True)
        self._load_ledger()
        self.statusBar().showMessage(f"Licence {self.last.id} issued to {self.last.name} for {self.last.machine}; "
                                     "logged to the ledger.")
        self._copy(self.last.key, quiet=True)

    def _copy(self, text: str, quiet: bool = False) -> None:
        if not text:
            return
        QGuiApplication.clipboard().setText(text)
        if not quiet:
            self.statusBar().showMessage("Copied to the clipboard.")

    def _save_file(self) -> None:
        if self.last is None:
            return
        name = "".join(ch for ch in self.last.name if ch.isalnum() or ch in " -_").strip().replace(" ", "_") or "licence"
        path, _ = QFileDialog.getSaveFileName(self, "Save licence file", str(Path.home() / f"LayerWise_{name}.lwlic"),
                                              "LayerWise licence (*.lwlic)")
        if path:
            Path(path).write_text(self.last.key, encoding="utf-8")
            self.statusBar().showMessage(f"Saved {path}")

    def _check(self) -> None:
        text = self.ed_check.text()
        try:
            body, sig = licence.unpack_key(text)
            from cryptography.hazmat.primitives.asymmetric import ed25519
            pub = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(licence.PUBLIC_KEY_HEX))
            pub.verify(sig, body)
            info = licence.parse_payload(body)
        except Exception as exc:
            QMessageBox.warning(self, TITLE, f"Not a valid LayerWise key: {exc}")
            return
        QMessageBox.information(self, TITLE, f"Valid key.\n\nLicence {info.id}\nName: {info.name}\nCompany: {info.company or '-'}\n"
                                             f"Machine: {'any PC' if info.machine == '*' else info.machine}\n"
                                             f"Issued: {licence.fmt_date(info.issued)}\nExpires: {licence.fmt_date(info.expires)}"
                                             + ("\n\nTHIS KEY HAS EXPIRED." if info.expired else ""))

    # ---- ledger ---------------------------------------------------------------------------------
    def _load_ledger(self) -> None:
        rows = issuer.read_ledger(self.key_path) if self.key_path else []
        self._rows = list(reversed(rows))
        self.table.setRowCount(len(self._rows))
        for r, row in enumerate(self._rows):
            for c, col in enumerate(("issued", "id", "name", "company", "machine", "expires")):
                self.table.setItem(r, c, QTableWidgetItem(row.get(col, "")))

    def _ledger_pick(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        row = self._rows[rows[0].row()]
        self.txt_key.setPlainText(row.get("key", ""))
        exp = row.get("expires", "never")
        self.last = issuer.Issued(row.get("id", ""), row.get("name", ""), row.get("company", ""), row.get("machine", ""),
                                  date.fromisoformat(row["issued"]) if row.get("issued") else date.today(),
                                  date.fromisoformat(exp) if exp and exp != "never" else None, row.get("key", ""))
        for b in (self.btn_copy, self.btn_email, self.btn_save):
            b.setEnabled(bool(self.last.key))
        self.statusBar().showMessage(f"Showing licence {self.last.id} from the ledger.")


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    brand.set_theme("light")
    app.setStyleSheet(brand.STYLESHEET)
    if brand.ICON_PATH.exists():
        app.setWindowIcon(QIcon(str(brand.ICON_PATH)))
    win = MakerWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
