from PyQt5.QtGui import QFont


PLAY_NEXUS_QSS = """
QWidget {
    color: #e6f7ff;
    font-family: "Inter", "Segoe UI", sans-serif;
    font-size: 12px;
}
QMainWindow {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #071023, stop:0.5 #0b1935, stop:1 #0f2b4f);
}
QTabWidget::pane {
    border: 1px solid rgba(0, 255, 255, 0.2);
    background: rgba(10, 20, 40, 0.7);
    border-radius: 12px;
}
QTabBar::tab {
    background: rgba(10, 20, 40, 0.7);
    border: 1px solid rgba(0, 255, 255, 0.2);
    padding: 8px 14px;
    margin: 4px;
    border-radius: 8px;
}
QTabBar::tab:selected {
    background: rgba(0, 255, 255, 0.18);
    border: 1px solid rgba(0, 255, 255, 0.6);
}
QPushButton {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #00d1ff, stop:1 #00ffa6);
    color: #041018;
    border: none;
    border-radius: 10px;
    padding: 8px 16px;
}
QPushButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #00ffa6, stop:1 #00d1ff);
}
QPushButton:disabled {
    background: rgba(120, 140, 160, 0.4);
    color: rgba(255, 255, 255, 0.6);
}
QListWidget, QLineEdit, QComboBox, QSpinBox, QSlider, QTextEdit {
    background: rgba(10, 20, 40, 0.65);
    border: 1px solid rgba(0, 255, 255, 0.25);
    border-radius: 8px;
}
QProgressBar {
    background: rgba(10, 20, 40, 0.7);
    border: 1px solid rgba(0, 255, 255, 0.2);
    border-radius: 8px;
    text-align: center;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #00d1ff, stop:1 #00ffa6);
    border-radius: 8px;
}
QGroupBox {
    font-weight: 600;
    color: #00f0ff;
    border: 1px solid rgba(0, 255, 255, 0.35);
    border-radius: 10px;
    margin-top: 12px;
    padding: 14px 10px 10px 14px;
    background: rgba(7, 16, 35, 0.5);
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 2px 10px;
    color: #00f0ff;
    background: rgba(7, 16, 35, 0.9);
    border-radius: 6px;
}
QSlider::groove:horizontal {
    height: 8px;
    background: rgba(10, 20, 40, 0.8);
    border: 1px solid rgba(0, 255, 255, 0.2);
    border-radius: 4px;
}
QSlider::sub-page:horizontal {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #00d1ff, stop:1 #00ffa6);
    border-radius: 4px;
}
QSlider::handle:horizontal {
    width: 18px;
    height: 18px;
    margin: -6px 0;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #00f0ff, stop:1 #00b8d4);
    border: 1px solid rgba(0, 255, 255, 0.6);
    border-radius: 9px;
}
QSlider::handle:horizontal:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #00ffa6, stop:1 #00d1ff);
}
QCheckBox {
    color: #e6f7ff;
    spacing: 8px;
}
QCheckBox::indicator {
    width: 18px;
    height: 18px;
    border: 1px solid rgba(0, 255, 255, 0.4);
    border-radius: 4px;
    background: rgba(10, 20, 40, 0.8);
}
QCheckBox::indicator:checked {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #00d1ff, stop:1 #00ffa6);
    border-color: rgba(0, 255, 255, 0.7);
}
QCheckBox::indicator:hover {
    border-color: rgba(0, 255, 255, 0.7);
}
QLabel {
    color: #e6f7ff;
}
"""


def apply_play_nexus_font(app) -> None:
    app.setFont(QFont("Inter", 10))
