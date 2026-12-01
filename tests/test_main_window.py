import sys
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QApplication, QFileDialog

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


def test_main_window_displays_project_folders(app, tmp_path):
    (tmp_path / "Project B").mkdir()
    (tmp_path / "Project A").mkdir()
    (tmp_path / "Nested").mkdir()
    (tmp_path / "Nested" / "child").mkdir()

    window = MainWindow()
    projects = window.set_source_folder(tmp_path)

    assert [project.name for project in projects] == ["Nested", "Project A", "Project B"]
    assert window.project_list.count() == 3
    assert window.project_list.item(0).text() == "Nested"

    window.close()


def test_browse_selects_directory(app, tmp_path, monkeypatch):
    (tmp_path / "Project One").mkdir()
    monkeypatch.setattr(
        QFileDialog,
        "getExistingDirectory",
        lambda *args, **kwargs: str(tmp_path),
    )

    window = MainWindow()
    window.browse_source_folder()

    assert window.source_path_edit.text() == str(tmp_path)
    assert window.project_list.count() == 1
    assert window.project_list.item(0).text() == "Project One"

    window.close()
