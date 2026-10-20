"""The two small panels that float over the viewport while the G-code preview is showing: a vertical layer
slider on the right edge (as in OrcaSlicer) and a legend of the features bottom-left, each with a tick box."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QCheckBox, QFrame, QGridLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget


def _swatch(hex_colour: str, size: int = 12) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(hex_colour))
    p.drawRoundedRect(0, 0, size, size, 2, 2)
    p.end()
    return pm


class LayerSlider(QFrame):
    """Top layer shown, 1 .. n. Emits the layer number as the slider moves."""
    layerChanged = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PreviewPanel")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(4)
        self.lbl_top = QLabel("Layer")
        self.lbl_top.setObjectName("Sub")
        self.lbl_top.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(self.lbl_top)
        self.slider = QSlider(Qt.Orientation.Vertical)
        self.slider.setRange(1, 1)
        self.slider.setToolTip("Drag to show the print up to this layer (Page Up / Page Down, arrows)")
        self.slider.valueChanged.connect(self._changed)
        lay.addWidget(self.slider, 1, Qt.AlignmentFlag.AlignHCenter)
        self.lbl_z = QLabel("")
        self.lbl_z.setObjectName("Sub")
        self.lbl_z.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(self.lbl_z)
        self._z: list[float] = []
        self.setFixedWidth(96)

    def set_layers(self, layer_z: list[float]) -> None:
        self._z = list(layer_z)
        n = max(1, len(self._z))
        self.slider.blockSignals(True)
        self.slider.setRange(1, n)
        self.slider.setValue(n)
        self.slider.blockSignals(False)
        self._changed(n)

    def _changed(self, n: int) -> None:
        z = self._z[n - 1] if 0 < n <= len(self._z) else 0.0
        self.lbl_top.setText(f"Layer\n{n} / {len(self._z)}")
        self.lbl_z.setText(f"Z\n{z:.2f} mm")
        self.layerChanged.emit(n)

    def value(self) -> int:
        return self.slider.value()


class Legend(QFrame):
    """One tick box per feature present, with its colour, plus the way back to the checks."""
    featureToggled = Signal(str, bool)
    closeRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PreviewPanel")
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(10, 8, 10, 8)
        self._grid.setHorizontalSpacing(14)
        self._grid.setVerticalSpacing(2)
        self._boxes: dict[str, QCheckBox] = {}
        self.lbl_title = QLabel("G-code preview")
        self.lbl_title.setObjectName("Sub")
        self.btn_close = QPushButton("Back to checks")
        self.btn_close.setToolTip("Hide the toolpaths and colour the model by the checks again (Esc)")
        self.btn_close.clicked.connect(self.closeRequested.emit)

    def set_features(self, features: list[tuple[str, str, float]]) -> None:
        """features: (name, hex colour, length in mm), in display order."""
        while self._grid.count():
            item = self._grid.takeAt(0)
            w = item.widget()
            if w is not None and w not in (self.lbl_title, self.btn_close):
                w.deleteLater()
        self._boxes.clear()
        self._grid.addWidget(self.lbl_title, 0, 0, 1, 2)
        cols = 2 if len(features) > 5 else 1
        for i, (name, colour, length) in enumerate(features):
            cb = QCheckBox(f"{name}  ({length / 1000:.1f} m)" if length >= 1000 else f"{name}  ({length:.0f} mm)")
            cb.setChecked(True)
            cb.setIcon(_swatch(colour))
            cb.toggled.connect(lambda on, n=name: self.featureToggled.emit(n, on))
            self._boxes[name] = cb
            self._grid.addWidget(cb, 1 + i // cols, i % cols)
        rows = 1 + (len(features) + cols - 1) // cols
        self._grid.addWidget(self.btn_close, rows, 0, 1, 2)
        self.adjustSize()

    def visible_features(self) -> set[str]:
        return {n for n, cb in self._boxes.items() if cb.isChecked()}
