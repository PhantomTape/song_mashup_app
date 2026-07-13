import sys

from PyQt5.QtWidgets import QApplication

from ui.main_window import MainWindow
from ui.theme import PLAY_NEXUS_QSS, apply_play_nexus_font


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Play Nexus Mashup Lab")
    apply_play_nexus_font(app)
    app.setStyleSheet(PLAY_NEXUS_QSS)
    window = MainWindow()
    window.show()
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
