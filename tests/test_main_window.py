import sys
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QApplication

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
sys.path.insert(0, str(SRC_DIR))

from qm_automation_tool.ui.main_window import MainWindow


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    yield application


def test_main_window_opens(app):
    window = MainWindow()
    window.show()

    assert window.isVisible()
    assert window.windowTitle() == "QM Automation Tool"

    window.close()
