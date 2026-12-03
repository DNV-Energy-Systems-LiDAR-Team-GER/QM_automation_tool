import sys
import tempfile
import threading
import time
import os
from pathlib import Path

import pytest
from PyQt6.QtCore import QThread, Qt
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QGroupBox, QHeaderView, QPlainTextEdit, QScrollArea,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
sys.path.insert(0, str(SRC_DIR))

from qm_automation_tool.ui.main_window import MainWindow
from qm_automation_tool.services.work_zip import (
    CACHE_FOLDER_NAME,
    STALE_SECONDS,
    WorkZipCreationError,
)


def wait_for_zip(window):
    deadline = time.monotonic() + 5
    while window._zip_operation_active and time.monotonic() < deadline:
        window._zip_thread.wait(10)
        QApplication.processEvents()
    assert not window._zip_operation_active


def validation_messages(window):
    messages = []
    for row in range(window.validation_table.rowCount()):
        window.validation_table.selectRow(row)
        messages.append(window.validation_details_panel.fields["Details"].text())
    return "\n".join(messages)


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    yield application


@pytest.fixture(autouse=True)
def isolate_zip_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))


def test_main_window_opens(app):
    window = MainWindow()
    window.show()

    assert window.isVisible()
    assert window.windowTitle() == "QM Automation Tool"

    window.close()


def test_workflows_are_grouped_in_source_then_qm_order(app):
    window = MainWindow()
    groups = [
        group for group in window.findChildren(QGroupBox)
        if group.title() in (
            "Source Project Validation",
            "QM Destination Investigation",
            "Backup Plan Preview",
        )
    ]

    assert [group.title() for group in groups] == [
        "Source Project Validation",
        "QM Destination Investigation",
        "Backup Plan Preview",
    ]

    source_group, qm_group, _ = groups
    source_layout = source_group.layout()
    qm_layout = qm_group.layout()
    source_actions = next(
        source_layout.itemAt(i).layout()
        for i in range(source_layout.count())
        if source_layout.itemAt(i).layout() is not None
        and source_layout.itemAt(i).layout().indexOf(window.validate_button) >= 0
    )
    assert source_layout.indexOf(source_actions) < source_layout.indexOf(window.search_field)
    assert source_layout.indexOf(window.search_field) < source_layout.indexOf(
        window.project_list
    )
    assert source_layout.indexOf(window.project_list) < source_layout.indexOf(
        window.validation_table
    )
    qm_actions = next(
        qm_layout.itemAt(i).layout()
        for i in range(qm_layout.count())
        if qm_layout.itemAt(i).layout() is not None
        and qm_layout.itemAt(i).layout().indexOf(window.qm_lookup_button) >= 0
    )
    assert qm_layout.indexOf(window.qm_report_name_edit) < qm_layout.indexOf(qm_actions)
    assert qm_layout.indexOf(qm_actions) < qm_layout.indexOf(window.qm_status_label)
    assert isinstance(window.centralWidget(), QScrollArea)

    window.close()


def test_action_toolbars_wrap_without_overlapping_following_content(app):
    window = MainWindow()
    window.show()
    source = (
        window.browse_button, window.refresh_button,
        window.validate_button, window.create_work_zip_button,
    )
    qm = (
        window.qm_cache_refresh_button, window.qm_lookup_button, window.batch_qm_button,
    )
    window.resize(1200, 750)
    for _ in range(3):
        app.processEvents()
    assert len({button.y() for button in source}) == 1
    assert len({button.y() for button in qm}) == 1
    assert len({button.height() for button in (*source, *qm)}) == 1

    window.resize(400, 750)
    for _ in range(3):
        app.processEvents()
    assert len({button.y() for button in source}) > 1
    assert len({button.y() for button in qm}) > 1
    assert max(button.y() + button.height() for button in source) <= window.search_field.y()
    assert max(button.y() + button.height() for button in qm) <= window.qm_cache_status_label.y()
    window.close()


def test_create_work_zip_validates_selected_project_first(
    app,
    tmp_path,
    monkeypatch,
):
    project = tmp_path / "Project A"
    work = project / "06_work"
    work.mkdir(parents=True)
    (project / "01_PM").mkdir()
    (project / "07_Reports").mkdir()
    (work / "notes.txt").write_text("notes", encoding="utf-8")
    window = MainWindow()
    window.set_source_folder(tmp_path)
    window.project_list.item(0).setSelected(True)

    window.create_work_zip_button.click()
    wait_for_zip(window)

    assert window.create_work_zip_button.isEnabled()
    assert "ZIP created successfully: Project A" in (
        window.work_zip_results_label.text()
    )
    assert "ZIP path:" in window.active_zip_label.text()
    assert "ZIP size:" in window.active_zip_label.text()
    assert "ZIP created:" in window.active_zip_label.text()
    assert window.open_zip_location_button.isEnabled()
    assert "Project A" in window.validation_snapshots
    assert window.validation_table.rowCount() == 3
    assert "No MSG file found" in validation_messages(window)
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url) or True)
    window.open_zip_location_button.click()
    assert Path(opened[0].toLocalFile()) == window.work_zip_service.cache_dir
    window.close()


def test_create_work_zip_skips_structurally_invalid_project(
    app,
    tmp_path,
    monkeypatch,
):
    project = tmp_path / "Project A"
    (project / "06_Work").mkdir(parents=True)
    window = MainWindow()
    window.set_source_folder(tmp_path)
    window.project_list.item(0).setSelected(True)

    window.create_work_zip_button.click()
    wait_for_zip(window)

    assert "project structure validation failed" in (
        window.work_zip_results_label.text()
    )
    window.close()


def test_startup_removes_only_stale_cached_zips(app, tmp_path):
    cache = tmp_path / CACHE_FOLDER_NAME
    cache.mkdir()
    stale = cache / "qm_work_stale.zip"
    partial = cache / "qm_work_interrupted.part"
    unrelated = tmp_path / "qm_work_unrelated.zip"
    stale.write_bytes(b"old")
    partial.write_bytes(b"partial")
    unrelated.write_bytes(b"old")
    old_time = time.time() - STALE_SECONDS - 100
    os.utime(stale, (old_time, old_time))
    os.utime(partial, (old_time, old_time))
    os.utime(unrelated, (old_time, old_time))

    window = MainWindow()

    assert not stale.exists()
    assert not partial.exists()
    assert unrelated.exists()
    window.close()


def test_multiple_projects_keep_only_last_successful_zip(app, tmp_path):
    for name in ("Project A", "Project B"):
        project = tmp_path / name
        (project / "01_PM").mkdir(parents=True)
        (project / "06_Work").mkdir()
        (project / "07_Reports").mkdir()
    window = MainWindow()
    window.set_source_folder(tmp_path)
    window.project_list.item(0).setSelected(True)
    window.project_list.item(1).setSelected(True)

    window.create_work_zip_button.click()
    wait_for_zip(window)

    active = window.work_zip_service.active_zip
    assert active is not None
    assert active.project_name == "Project B"
    assert list(window.work_zip_service.cache_dir.glob("qm_work_*.zip")) == [
        active.zip_path
    ]
    assert "Only the last successful ZIP remains active." in (
        window.work_zip_results_label.text()
    )
    assert "Active ZIP: Project B" in window.active_zip_label.text()
    window.close()


def test_work_zip_disables_controls_and_ignores_duplicate_request(
    app,
    tmp_path,
    monkeypatch,
):
    project = tmp_path / "Project A"
    (project / "01_PM").mkdir(parents=True)
    (project / "06_Work").mkdir()
    (project / "07_Reports").mkdir()
    window = MainWindow()
    window.set_source_folder(tmp_path)
    window.project_list.item(0).setSelected(True)
    started = threading.Event()
    release = threading.Event()
    calls = []
    runs_in_worker_thread = []

    def delayed_create(project_path, progress_callback=None):
        calls.append(project_path)
        runs_in_worker_thread.append(QThread.currentThread() != window.thread())
        if progress_callback is not None:
            progress_callback(0)
            progress_callback(4)
        started.set()
        release.wait(5)
        raise WorkZipCreationError("unexpected test path")

    monkeypatch.setattr(window.work_zip_service, "create", delayed_create)
    try:
        window.create_work_zip_button.click()
        assert started.wait(2)
        assert not window.create_work_zip_button.isEnabled()
        assert not window.validate_button.isEnabled()
        assert not window.refresh_button.isEnabled()
        assert not window.work_zip_progress.isHidden()
        QApplication.processEvents()
        assert "4 file(s) processed" in window.work_zip_results_label.text()

        window.create_work_zips_for_selected()
        assert len(calls) == 1
    finally:
        release.set()

    wait_for_zip(window)
    assert runs_in_worker_thread == [True]
    assert window.create_work_zip_button.isEnabled()
    assert window.validate_button.isEnabled()
    assert window.refresh_button.isEnabled()
    assert window.work_zip_progress.isHidden()
    window.close()


def test_work_zip_failure_reenables_controls(app, tmp_path, monkeypatch):
    project = tmp_path / "Project A"
    (project / "01_PM").mkdir(parents=True)
    (project / "06_Work").mkdir()
    (project / "07_Reports").mkdir()
    window = MainWindow()
    window.set_source_folder(tmp_path)
    window.project_list.item(0).setSelected(True)

    def fail_create(project_path, progress_callback=None):
        raise WorkZipCreationError("disk unavailable")

    monkeypatch.setattr(window.work_zip_service, "create", fail_create)
    window.create_work_zip_button.click()
    wait_for_zip(window)

    assert "disk unavailable" in window.work_zip_results_label.text()
    assert window.create_work_zip_button.isEnabled()
    assert window.validate_button.isEnabled()
    assert window.refresh_button.isEnabled()
    window.close()


def test_zip_worker_does_not_restore_validation_after_source_changes(
    app, tmp_path, monkeypatch
):
    source = tmp_path / "source"
    project = source / "Project A"
    (project / "01_PM").mkdir(parents=True)
    (project / "06_Work").mkdir()
    (project / "07_Reports").mkdir()
    window = MainWindow()
    window.set_source_folder(source)
    window.project_list.item(0).setSelected(True)
    started = threading.Event()
    release = threading.Event()

    def delayed_create(project_path, progress_callback=None):
        started.set()
        release.wait(5)
        raise WorkZipCreationError("test")

    monkeypatch.setattr(window.work_zip_service, "create", delayed_create)
    try:
        window.create_work_zip_button.click()
        assert started.wait(2)
        window.source_path_edit.setText(str(tmp_path / "different"))
    finally:
        release.set()
    wait_for_zip(window)

    assert not window.validation_snapshots
    assert window.validation_empty_label.text() == "No projects validated."
    assert window.validation_table.rowCount() == 0
    window.close()


def test_failed_replacement_keeps_active_zip_in_ui(app, tmp_path, monkeypatch):
    project = tmp_path / "Project A"
    (project / "01_PM").mkdir(parents=True)
    (project / "06_Work").mkdir()
    (project / "07_Reports").mkdir()
    window = MainWindow()
    window.set_source_folder(tmp_path)
    window.project_list.item(0).setSelected(True)
    window.create_work_zip_button.click()
    wait_for_zip(window)
    old = window.work_zip_service.active_zip
    assert old is not None
    old_label = window.active_zip_label.text()

    def fail_create(project_path, progress_callback=None):
        raise WorkZipCreationError("disk unavailable")

    monkeypatch.setattr(window.work_zip_service, "create", fail_create)
    window.create_work_zip_button.click()
    wait_for_zip(window)

    assert old.zip_path.exists()
    assert window.work_zip_service.active_zip == old
    assert window.active_zip_label.text() == old_label
    assert window.open_zip_location_button.isEnabled()
    assert "disk unavailable" in window.work_zip_results_label.text()
    window.close()


def test_qm_lookup_button_displays_backup_status(app, tmp_path):
    report_name = "10496940-A-79-A"
    matched_folder = tmp_path / report_name
    matched_folder.mkdir()
    (matched_folder / f"{report_name}.pdf").write_text("test", encoding="utf-8")
    (matched_folder / f"{report_name}.docx").write_text("test", encoding="utf-8")
    (matched_folder / "work.zip").write_text("test", encoding="utf-8")
    window = MainWindow()
    window.qm_root_edit.setText(str(tmp_path))
    window.refresh_qm_folder_cache()
    window.qm_report_name_edit.setText(report_name)

    result = window.investigate_qm_destination()

    assert result.status == "Already Backed Up"
    assert window.qm_status_label.text().startswith(
        "QM Status: Already Backed Up"
    )
    assert window.qm_matched_folder_label.text() == (
        "Matched Folder: 10496940-A-79-A"
    )
    assert window.qm_missing_files_label.text() == "Missing Files: None"
    assert window.qm_similar_matches_label.text() == "Similar Matches: None"
    window.close()


def test_qm_lookup_button_displays_missing_files(app, tmp_path):
    report_name = "10496940-A-79-A"
    matched_folder = tmp_path / report_name
    matched_folder.mkdir()
    (matched_folder / f"{report_name}.pdf").write_text("test", encoding="utf-8")
    window = MainWindow()
    window.qm_root_edit.setText(str(tmp_path))
    window.refresh_qm_folder_cache()
    window.qm_report_name_edit.setText(report_name)

    window.investigate_qm_destination()

    assert window.qm_status_label.text().startswith(
        "QM Status: Backup Incomplete"
    )
    assert window.qm_missing_files_label.text() == (
        f"Missing Files: {report_name}*.docx, work.zip or 06_Work.zip"
    )
    window.close()


def test_qm_lookup_button_displays_similar_matches(app, tmp_path):
    similar_folder = tmp_path / "10496940-A-79-B"
    similar_folder.mkdir()
    window = MainWindow()
    window.qm_root_edit.setText(str(tmp_path))
    window.refresh_qm_folder_cache()
    window.qm_report_name_edit.setText("10496940-A-79-A")

    result = window.investigate_qm_destination()

    assert result.status == "Possible Matches"
    assert window.qm_status_label.text().startswith(
        "QM Status: Possible Matches"
    )
    assert window.qm_similar_matches_label.text() == (
        f"Similar Matches: {similar_folder.name}"
    )
    window.close()


def test_main_window_displays_project_folders(app, tmp_path):
    (tmp_path / "Project B").mkdir()
    (tmp_path / "Project A").mkdir()
    (tmp_path / "Nested").mkdir()
    (tmp_path / "Nested" / "child").mkdir()

    window = MainWindow()
    projects = window.set_source_folder(tmp_path)

    assert projects == ["Nested", "Project A", "Project B"]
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


def test_single_project_selection(app, tmp_path):
    (tmp_path / "Project A").mkdir()
    (tmp_path / "Project B").mkdir()
    window = MainWindow()
    window.set_source_folder(tmp_path)

    window.project_list.item(0).setSelected(True)

    assert window.selection_label.text() == "Selected projects: 1"
    assert window.selected_names_label.text() == "Project A"

    window.close()


def test_multiple_project_selection(app, tmp_path):
    (tmp_path / "Project A").mkdir()
    (tmp_path / "Project B").mkdir()
    window = MainWindow()
    window.set_source_folder(tmp_path)

    window.project_list.item(0).setSelected(True)
    window.project_list.item(1).setSelected(True)

    assert window.selection_label.text() == "Selected projects: 2"
    assert window.selected_names_label.text() == "Project A\nProject B"

    window.close()


def test_clear_project_selection(app, tmp_path):
    (tmp_path / "Project A").mkdir()
    window = MainWindow()
    window.set_source_folder(tmp_path)
    window.project_list.item(0).setSelected(True)

    window.project_list.clearSelection()

    assert window.selection_label.text() == "Selected projects: 0"
    assert window.selected_names_label.text() == "No projects selected."

    window.close()


def test_exact_project_search(app, tmp_path):
    (tmp_path / "10496940_79_WLS7-3572_Vaisala").mkdir()
    (tmp_path / "10496941_Project").mkdir()
    window = MainWindow()
    window.set_source_folder(tmp_path)

    window.search_field.setText("10496940")

    assert window.project_list.count() == 1
    assert window.project_list.item(0).text() == "10496940_79_WLS7-3572_Vaisala"
    window.close()


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("wls7", "10496940_79_WLS7-3572_Vaisala"),
        ("vaisala", "10496940_79_WLS7-3572_Vaisala"),
        ("10496940", "10496940_79_WLS7-3572_Vaisala"),
    ],
)
def test_partial_and_case_insensitive_project_search(app, tmp_path, query, expected):
    (tmp_path / "10496940_79_WLS7-3572_Vaisala").mkdir()
    (tmp_path / "10496941_Project").mkdir()
    window = MainWindow()
    window.set_source_folder(tmp_path)

    window.search_field.setText(query)

    assert window.project_list.count() == 1
    assert window.project_list.item(0).text() == expected
    window.close()


def test_project_search_no_matches(app, tmp_path):
    (tmp_path / "10496940_79_WLS7-3572_Vaisala").mkdir()
    window = MainWindow()
    window.set_source_folder(tmp_path)

    window.search_field.setText("not-present")

    assert window.project_list.count() == 0
    window.close()


def test_clear_search_restores_cached_projects(app, tmp_path):
    (tmp_path / "Project A").mkdir()
    (tmp_path / "Project B").mkdir()
    window = MainWindow()
    window.set_source_folder(tmp_path)
    window.search_field.setText("Project A")

    assert window.project_list.count() == 1
    window.search_field.clear()

    assert window.project_list.count() == 2
    window.close()


def test_selection_preserved_across_project_search(app, tmp_path):
    (tmp_path / "10496940_79_WLS7-3572_Vaisala").mkdir()
    (tmp_path / "10496941_Project").mkdir()
    window = MainWindow()
    window.set_source_folder(tmp_path)
    window.project_list.item(0).setSelected(True)

    window.search_field.setText("10496941")
    assert window.project_list.count() == 1
    assert window.selection_label.text() == "Selected projects: 1"
    assert window.selected_names_label.text() == "10496940_79_WLS7-3572_Vaisala"

    window.search_field.clear()
    assert window.project_list.item(0).isSelected()
    window.close()


def test_search_does_not_rescan_filesystem(app, tmp_path, monkeypatch):
    window = MainWindow()
    window.discovery.project_folders = [
        "10496940_79_WLS7-3572_Vaisala",
        "10496941_Project",
    ]

    def unexpected_scan(*args, **kwargs):
        raise AssertionError("search must not scan the filesystem")

    monkeypatch.setattr(window.discovery, "scan", unexpected_scan)
    window.search_field.setText("vaisala")

    assert window.project_list.count() == 1
    assert window.project_list.item(0).text() == "10496940_79_WLS7-3572_Vaisala"
    window.close()


def test_validate_selected_project_displays_success(app, tmp_path):
    project = tmp_path / "Project A"
    project.mkdir()
    (project / "01_pm").mkdir()
    (project / "06_work").mkdir()
    (project / "07_reports").mkdir()

    window = MainWindow()
    window.set_source_folder(tmp_path)
    window.project_list.item(0).setSelected(True)

    results = window.validate_selected_projects()

    assert len(results) == 1
    assert results[0].status == "Success"
    assert "Warning: Project A - No MSG file found" in validation_messages(window)
    assert "Warning: Project A - No PDF or DOCX report files found" in validation_messages(window)
    window.close()


def test_validate_selected_project_displays_missing_folders(app, tmp_path):
    project = tmp_path / "Project A"
    project.mkdir()
    (project / "01_PM").mkdir()

    window = MainWindow()
    window.set_source_folder(tmp_path)
    window.project_list.item(0).setSelected(True)

    results = window.validate_selected_projects()

    assert len(results) == 1
    assert results[0].status == "Error"
    assert "Error: Project A - missing 06_Work, 07_Reports" in validation_messages(window)
    assert "Error: Project A - Reports folder missing" in validation_messages(window)
    window.close()


def test_validate_selected_project_displays_msg_success(app, tmp_path):
    project = tmp_path / "Project A"
    pm_folder = project / "01_pm"
    pm_folder.mkdir(parents=True)
    (pm_folder / "Validation.msg").write_text("test", encoding="utf-8")
    (project / "06_work").mkdir()
    (project / "07_reports").mkdir()

    window = MainWindow()
    window.set_source_folder(tmp_path)
    window.project_list.item(0).setSelected(True)

    results = window.validate_selected_projects()

    assert len(results) == 1
    assert results[0].status == "Success"
    assert "Success: Project A - MSG file found (1)" in validation_messages(window)
    assert "Warning: Project A - No PDF or DOCX report files found" in validation_messages(window)
    window.close()


def test_validate_selected_project_displays_report_files(app, tmp_path):
    project = tmp_path / "Project A"
    pm_folder = project / "01_PM"
    pm_folder.mkdir(parents=True)
    (pm_folder / "Validation.msg").write_text("test", encoding="utf-8")
    (project / "06_Work").mkdir()
    reports = project / "07_reports"
    reports.mkdir()
    (reports / "Validation Report.pdf").write_text("test", encoding="utf-8")
    (reports / "Validation Report.docx").write_text("test", encoding="utf-8")

    window = MainWindow()
    window.set_source_folder(tmp_path)
    window.project_list.item(0).setSelected(True)

    results = window.validate_selected_projects()

    assert len(results) == 1
    assert "Report files found: Validation Report.docx, Validation Report.pdf" in (
        validation_messages(window)
    )
    assert "Report name determined: Validation Report" in (
        validation_messages(window)
    )
    window.close()


def test_validate_selected_project_displays_no_report_name(app, tmp_path):
    project = tmp_path / "Project A"
    (project / "01_PM").mkdir(parents=True)
    (project / "06_Work").mkdir()
    (project / "07_Reports").mkdir()

    window = MainWindow()
    window.set_source_folder(tmp_path)
    window.project_list.item(0).setSelected(True)

    window.validate_selected_projects()

    assert (
        "Warning: Project A - No report name could be determined"
        in validation_messages(window)
    )
    window.close()


def test_validation_table_counts_selection_and_empty_state(app, tmp_path):
    complete = tmp_path / "Project A"
    pm = complete / "01_PM"
    pm.mkdir(parents=True)
    (pm / "notes.msg").write_text("msg")
    (complete / "06_Work").mkdir()
    reports = complete / "07_Reports"
    reports.mkdir()
    (reports / "Report A.pdf").write_text("pdf")
    (reports / "Report B.pdf").write_text("pdf")
    (tmp_path / "Project B").mkdir()

    window = MainWindow()
    assert window.validation_table.rowCount() == 0
    assert window.validation_empty_label.text() == "No projects validated."
    assert all(label.text().endswith(": 0") for label in window.validation_counts.values())
    assert window.validate_selected_projects() == []
    assert window.validation_empty_label.text() == "No projects selected."
    window.set_source_folder(tmp_path)
    for row in range(window.project_list.count()):
        window.project_list.item(row).setSelected(True)
    window.validate_selected_projects()
    table = window.validation_table
    assert [
        tuple(table.item(row, column).text() for column in range(4))
        for row in range(table.rowCount())
    ] == [
        ("Project A", "MSG File", "Success", "MSG file found (1)"),
        ("Project A", "Report Files", "Success", "Report files found: Report A.pdf, Report B.pdf"),
        ("Project A", "Report Name", "Warning", "Multiple candidate names found: Report A, Report B"),
        ("Project B", "Project Structure", "Error", "missing 01_PM, 06_Work, 07_Reports"),
        ("Project B", "Report Files", "Error", "Reports folder missing"),
    ]
    assert [window.validation_counts[status].text() for status in ("Success", "Warning", "Error")] == [
        "Success: 2", "Warning: 1", "Error: 2",
    ]
    table.selectRow(2)
    fields = window.validation_details_panel.fields
    assert fields["Project"].text() == "Project: Project A"
    assert fields["Validation Check"].text() == "Validation Check: Report Name"
    assert fields["Result"].text() == "Result: Warning"
    assert fields["Details"].text() == (
        "Details: Warning: Project A - Multiple candidate names found: Report A, Report B"
    )
    assert fields["Recommended Action"].text() == "Recommended Action: Review the validation details."
    table.selectRow(3)
    assert fields["Project"].text() == "Project: Project B"
    assert fields["Recommended Action"].text() == "Recommended Action: Correct the validation issues."
    table.clearSelection()
    assert all(not label.text() for label in fields.values())
    window.source_path_edit.setText(str(tmp_path / "other"))
    assert table.rowCount() == 0
    assert all(label.text().endswith(": 0") for label in window.validation_counts.values())
    window.close()


def test_validation_long_summary_full_details_and_table_interactions(app):
    from qm_automation_tool.ui.main_window import _ValidationDisplayRow

    window = MainWindow()
    window.show()
    summary = "Report files found: " + "file.pdf, " * 40
    window._display_validation_results([
        _ValidationDisplayRow("Project A", "Report Files", "Success", summary)
    ])
    table = window.validation_table
    assert table.item(0, 3).text().endswith("...")
    assert all(
        table.horizontalHeader().sectionResizeMode(i) == QHeaderView.ResizeMode.Interactive
        for i in range(table.columnCount())
    )
    table.selectRow(0)
    assert summary in window.validation_details_panel.fields["Details"].text()
    window.centralWidget().ensureWidgetVisible(table)
    for _ in range(3):
        app.processEvents()
    rect = table.visualItemRect(table.item(0, 3)).intersected(table.viewport().rect())
    assert not rect.isEmpty()
    QTest.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
    QTest.mouseDClick(table.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
    app.processEvents()
    dialog = window.findChild(QDialog)
    assert dialog is not None
    assert dialog.findChild(QPlainTextEdit).toPlainText() == summary
    dialog.close()
    window.close()
