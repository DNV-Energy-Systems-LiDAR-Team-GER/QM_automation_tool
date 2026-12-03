import os
import tempfile
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QApplication
from PyQt6.QtWidgets import QHeaderView, QLabel, QPushButton, QSizePolicy
from PyQt6.QtGui import QColor, QPalette, QTextDocument

import qm_automation_tool.ui.main_window as main_window_module
from qm_automation_tool.services.batch_qm_investigation import BatchInvestigationResult
from qm_automation_tool.services.qm_destination_lookup import QmDestinationLookupResult
from qm_automation_tool.ui.main_window import MainWindow


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def isolate_zip_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))


def make_project(root, project_name, report_names):
    project = root / project_name
    (project / "01_PM").mkdir(parents=True)
    (project / "06_Work").mkdir()
    reports = project / "07_Reports"
    reports.mkdir()
    for report_name in report_names:
        (reports / f"{report_name}.pdf").write_text("report", encoding="utf-8")
    return project


def table_rows(table):
    return [
        [table.item(row, column).text() for column in range(table.columnCount())]
        for row in range(table.rowCount())
    ]


def test_batch_uses_cached_validation_and_qm_names_for_preview(
    app, tmp_path, monkeypatch
):
    source = tmp_path / "source"
    qm = tmp_path / "qm"
    qm.mkdir()
    make_project(source, "A complete", ["Red-111"])
    incomplete = make_project(source, "B incomplete", ["Blue-222"])
    make_project(source, "C absent", ["Green-333"])
    make_project(source, "D similar", ["Purple-444"])
    (source / "E invalid").mkdir()
    make_project(source, "F ambiguous", ["Name-one", "Name-two"])
    complete_folder = qm / "Red-111"
    complete_folder.mkdir()
    for name in ("Red-111.pdf", "Red-111.docx", "work.zip"):
        (complete_folder / name).write_text("data", encoding="utf-8")
    incomplete_folder = qm / "Blue-222"
    incomplete_folder.mkdir()
    (incomplete_folder / "Blue-222.pdf").write_text("data", encoding="utf-8")
    (qm / "Purple-445").mkdir()

    window = MainWindow()
    window.set_source_folder(source)
    for index in range(window.project_list.count()):
        window.project_list.item(index).setSelected(True)
    window.qm_root_edit.setText(str(qm))
    window.refresh_qm_folder_cache()
    window.validate_selected_projects()
    window.work_zip_service.create(incomplete)

    def unexpected(*args, **kwargs):
        raise AssertionError("batch must reuse cached data")

    monkeypatch.setattr(window.discovery, "scan", unexpected)
    monkeypatch.setattr(window.qm_destination_lookup, "scan_root", unexpected)
    monkeypatch.setattr(window.validator, "validate", unexpected)
    monkeypatch.setattr(window.report_detector, "detect", unexpected)
    monkeypatch.setattr(window.work_zip_service, "create", unexpected)
    scanned = []
    real_scandir = os.scandir

    def tracked_scandir(path):
        scanned.append(Path(path))
        assert Path(path) not in (source, qm)
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", tracked_scandir)
    window.batch_qm_button.click()

    batch = {row[0]: row for row in table_rows(window.batch_qm_table)}
    plan = {row[0]: row for row in table_rows(window.backup_plan_table)}
    assert len(batch) == len(plan) == 6
    assert batch["A complete"][2] == "Already Backed Up"
    assert batch["B incomplete"][2] == "Backup Incomplete"
    assert batch["C absent"][2] == "Not Found"
    assert batch["D similar"][2] == "Possible Matches"
    assert batch["E invalid"][2] == "Validation Failed"
    assert batch["F ambiguous"][2] == "Validation Failed"
    assert plan["A complete"][3] == "Skip"
    assert plan["B incomplete"][3] == "Will Backup"
    assert Path(plan["B incomplete"][2]) == incomplete_folder
    assert "Missing:" in plan["B incomplete"][4]
    assert plan["B incomplete"][5] == "ZIP Available"
    assert plan["C absent"][2:4] == ["Unknown", "Will Backup"]
    assert plan["D similar"][2:4] == ["Unknown", "Blocked"]
    assert "Purple-445" in plan["D similar"][4]
    assert plan["E invalid"][3] == "Blocked"
    assert plan["F ambiguous"][3] == "Blocked"
    assert "Ambiguous report names" in plan["F ambiguous"][4]
    assert plan["A complete"][5] == "ZIP Required"
    assert set(scanned) == {complete_folder, incomplete_folder}
    assert window.backup_summary_label.text() == (
        "Total selected projects: 6\n"
        "Will Backup: 2 | Already Backed Up: 1 | "
        "Backup Incomplete (included in Will Backup): 1 | Blocked: 3\n"
        "Known destinations (projects): 2 | ZIP available for Will Backup: 1 / 2"
    )
    window.close()


def test_lookup_errors_and_multiple_exact_matches_are_blocked(app, tmp_path, monkeypatch):
    source = tmp_path / "source"
    make_project(source, "Project", ["report"])
    window = MainWindow()
    window.set_source_folder(source)
    window.project_list.item(0).setSelected(True)
    window.validate_selected_projects()

    window.batch_qm_button.click()
    assert table_rows(window.batch_qm_table)[0][2] == "Investigation Error"
    assert table_rows(window.backup_plan_table)[0][3] == "Blocked"
    assert "Refresh the QM folder cache" in table_rows(window.backup_plan_table)[0][4]

    monkeypatch.setattr(
        window.qm_destination_lookup,
        "lookup",
        lambda name: QmDestinationLookupResult(
            "Multiple Exact Matches",
            matched_folders=("Report", "report"),
            message="Multiple exact folder matches found.",
        ),
    )
    window.batch_qm_button.click()
    assert table_rows(window.batch_qm_table)[0][2] == "Possible Matches"
    assert table_rows(window.backup_plan_table)[0][2:4] == ["Unknown", "Blocked"]
    window.close()


def test_zip_must_belong_to_current_source_project(app, tmp_path):
    source = tmp_path / "source"
    other = tmp_path / "other"
    make_project(source, "Project", ["report"])
    other_project = make_project(other, "Project", ["report"])
    window = MainWindow()
    window.set_source_folder(source)
    window.project_list.item(0).setSelected(True)
    window.validate_selected_projects()
    window.work_zip_service.create(other_project)

    window.batch_qm_button.click()

    assert table_rows(window.backup_plan_table)[0][5] == "ZIP Required"
    window.close()


def test_missing_or_damaged_cached_zip_is_required(app, tmp_path):
    source = tmp_path / "source"
    project = make_project(source, "Project", ["report"])
    window = MainWindow()
    window.set_source_folder(source)
    window.project_list.item(0).setSelected(True)
    window.validate_selected_projects()
    active = window.work_zip_service.create(project)
    active.zip_path.write_bytes(b"x" * active.size_bytes)

    window.batch_qm_button.click()
    assert table_rows(window.backup_plan_table)[0][5] == "ZIP Required"

    active.zip_path.unlink()
    window.batch_qm_button.click()
    assert table_rows(window.backup_plan_table)[0][5] == "ZIP Required"
    window.close()


def test_missing_report_name_is_blocked_without_qm_lookup(app, tmp_path, monkeypatch):
    source = tmp_path / "source"
    make_project(source, "Project", [])
    window = MainWindow()
    window.set_source_folder(source)
    window.project_list.item(0).setSelected(True)
    window.validate_selected_projects()

    def unexpected_lookup(name):
        raise AssertionError("a missing report name must not trigger lookup")

    monkeypatch.setattr(window.qm_destination_lookup, "lookup", unexpected_lookup)
    window.batch_qm_button.click()

    assert table_rows(window.batch_qm_table)[0][2] == "Validation Failed"
    plan = table_rows(window.backup_plan_table)[0]
    assert plan[3] == "Blocked"
    assert "No report name" in plan[4]
    window.close()


def test_preview_is_invalidated_by_selection_and_source_change(app, tmp_path):
    source = tmp_path / "source"
    make_project(source, "A", ["report"])
    make_project(source, "B", ["report-b"])
    window = MainWindow()
    window.set_source_folder(source)
    window.project_list.item(0).setSelected(True)
    window.validate_selected_projects()
    window.batch_qm_button.click()
    assert window.backup_plan_table.rowCount() == 1

    window.project_list.item(1).setSelected(True)
    assert window.backup_plan_table.rowCount() == 0
    assert window.backup_summary_label.text().startswith("No backup summary.")
    window.batch_qm_button.click()
    assert table_rows(window.batch_qm_table)[1][2] == "Validation Failed"
    assert "not been validated" in table_rows(window.backup_plan_table)[1][4]

    window.source_path_edit.setText(str(tmp_path / "other"))
    assert window.backup_plan_table.rowCount() == 0
    assert not window.validation_snapshots
    window.close()


def test_qm_cache_change_invalidates_preview(app, tmp_path):
    source = tmp_path / "source"
    make_project(source, "Project", ["report"])
    window = MainWindow()
    window.set_source_folder(source)
    window.project_list.item(0).setSelected(True)
    window.validate_selected_projects()
    window.batch_qm_button.click()
    assert window.backup_plan_table.rowCount() == 1

    window.qm_root_edit.setText(str(tmp_path / "new-qm"))

    assert window.backup_plan_table.rowCount() == 0
    window.close()


def test_shared_report_name_is_looked_up_only_once(app, tmp_path, monkeypatch):
    source = tmp_path / "source"
    make_project(source, "A", ["report"])
    make_project(source, "B", ["report"])
    window = MainWindow()
    window.set_source_folder(source)
    window.project_list.item(0).setSelected(True)
    window.project_list.item(1).setSelected(True)
    window.validate_selected_projects()
    calls = []

    def lookup(name):
        calls.append(name)
        return QmDestinationLookupResult("Not Found", message="Not found.")

    monkeypatch.setattr(window.qm_destination_lookup, "lookup", lookup)
    window.batch_qm_button.click()

    assert calls == ["report"]
    assert [row[3] for row in table_rows(window.backup_plan_table)] == [
        "Will Backup",
        "Will Backup",
    ]
    window.close()


def test_summary_counts_shared_destinations_per_project_and_excludes_skipped_zip(
    app, tmp_path, monkeypatch
):
    source = tmp_path / "source"
    first = make_project(source, "A", ["report"])
    make_project(source, "B", ["report"])
    window = MainWindow()
    window.set_source_folder(source)
    window.project_list.item(0).setSelected(True)
    window.project_list.item(1).setSelected(True)
    window.validate_selected_projects()
    window.work_zip_service.create(first)
    window.qm_destination_lookup.cached_qm_root = str(tmp_path)
    monkeypatch.setattr(
        window.qm_destination_lookup,
        "lookup",
        lambda name: QmDestinationLookupResult(
            "Already Backed Up", matched_folders=("report",)
        ),
    )

    window.batch_qm_button.click()

    assert window.backup_summary_label.text() == (
        "Total selected projects: 2\n"
        "Will Backup: 0 | Already Backed Up: 2 | "
        "Backup Incomplete (included in Will Backup): 0 | Blocked: 0\n"
        "Known destinations (projects): 2 | ZIP available for Will Backup: 0 / 0"
    )
    window.close()


def test_readability_layout_resizes_and_wraps_results(app, monkeypatch):
    window = MainWindow()
    window.show()
    window.selected_project_names = {"Project A"}
    long_reason = (
        "The matched folder is missing required backup files and needs review. " * 8
    )
    result = BatchInvestigationResult(
        "A long project name for a wind measurement campaign",
        "Report-123",
        "Backup Incomplete",
        r"J:\QM\Report-123",
        "Will Backup",
        long_reason,
        "ZIP Available",
    )
    monkeypatch.setattr(
        main_window_module, "investigate_selected_projects", lambda *args: [result]
    )
    window.resize(1500, 800)
    window.investigate_selected_in_qm()
    for _ in range(3):
        app.processEvents()

    plan = window.backup_plan_table
    header = plan.horizontalHeader()
    assert header.sectionResizeMode(0) == QHeaderView.ResizeMode.Stretch
    assert header.sectionResizeMode(4) == QHeaderView.ResizeMode.Stretch
    assert header.sectionResizeMode(1) == QHeaderView.ResizeMode.ResizeToContents
    assert header.sectionResizeMode(2) == QHeaderView.ResizeMode.ResizeToContents
    assert header.sectionResizeMode(3) == QHeaderView.ResizeMode.Fixed
    assert header.sectionResizeMode(5) == QHeaderView.ResizeMode.Fixed
    assert window.batch_qm_table.horizontalHeader().sectionResizeMode(2) == (
        QHeaderView.ResizeMode.Fixed
    )
    assert plan.wordWrap()
    assert all(label.wordWrap() for label in window.findChildren(QLabel))
    for button in window.findChildren(QPushButton):
        assert button.minimumWidth() >= 90
        assert button.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Maximum

    wide_reason_width = plan.columnWidth(4)
    wide_row_height = plan.rowHeight(0)
    window.resize(900, 700)
    for _ in range(3):
        app.processEvents()
    assert plan.columnWidth(4) < wide_reason_width
    assert plan.rowHeight(0) > wide_row_height
    assert plan.item(0, 4).text() == long_reason
    assert plan.horizontalScrollBar().maximum() == 0
    window.resize(720, 600)
    for _ in range(3):
        app.processEvents()
    assert plan.horizontalScrollBar().maximum() == 0
    window.showMaximized()
    app.processEvents()
    assert window.isMaximized()
    window.close()


@pytest.mark.parametrize("dark", [False, True])
def test_status_colors_preserve_text_and_follow_status_categories(app, monkeypatch, dark):
    window = MainWindow()
    palette = QPalette(window.palette())
    palette.setColor(QPalette.ColorRole.Base, QColor("#202020" if dark else "#ffffff"))
    window.setPalette(palette)
    window.selected_project_names = {"A", "B", "C", "D"}
    results = [
        BatchInvestigationResult("A", "R1", "Already Backed Up", None, "Skip", "", "ZIP Required"),
        BatchInvestigationResult("B", "R2", "Backup Incomplete", None, "Will Backup", "", "ZIP Available"),
        BatchInvestigationResult("C", "R3", "Possible Matches", None, "Blocked", "", "ZIP Required"),
        BatchInvestigationResult("D", "R4", "Validation Failed", None, "Blocked", "", "ZIP Required"),
    ]
    monkeypatch.setattr(
        main_window_module, "investigate_selected_projects", lambda *args: results
    )
    window.investigate_selected_in_qm()
    batch = window.batch_qm_table
    plan = window.backup_plan_table

    blue = batch.item(0, 2).foreground().color()
    orange = batch.item(1, 2).foreground().color()
    red = batch.item(3, 2).foreground().color()
    green = plan.item(1, 3).foreground().color()
    assert blue.blue() > blue.red()
    assert orange.red() > orange.green() > orange.blue()
    assert red.red() > red.green() and red.red() > red.blue()
    assert green.green() > green.red() and green.green() > green.blue()
    assert batch.item(2, 2).text() == "Possible Matches"
    assert plan.item(2, 3).text() == "Blocked"
    assert plan.item(1, 5).text() == "ZIP Available"

    monkeypatch.setattr(
        window.qm_destination_lookup,
        "lookup",
        lambda name: QmDestinationLookupResult("Already Backed Up", message="Done"),
    )
    window.investigate_qm_destination()
    manual = window.qm_status_label.palette().color(QPalette.ColorRole.WindowText)
    assert manual.blue() > manual.red()
    assert window.qm_status_label.text() == "QM Status: Already Backed Up - Done"
    window.close()


def test_validation_status_colors_preserve_plain_text_and_escape_markup(app):
    window = MainWindow()
    text = (
        "Success: Project <A> & B - MSG file found\n"
        "Warning: Project A - No MSG file found\n"
        "Error: Project B - missing 06_Work"
    )
    window.validation_label.setText(text)

    def rendered_document():
        document = QTextDocument()
        document.setHtml(QLabel.text(window.validation_label))
        return document

    document = rendered_document()
    assert window.validation_label.text() == text
    assert document.toPlainText() == text
    green = document.find("Success").charFormat().foreground().color()
    orange = document.find("Warning").charFormat().foreground().color()
    red = document.find("Error").charFormat().foreground().color()
    assert green.green() > green.red()
    assert orange.red() > orange.green() > orange.blue()
    assert red.red() > red.green()

    palette = QPalette(window.palette())
    palette.setColor(QPalette.ColorRole.Base, QColor("#202020"))
    window.setPalette(palette)
    dark_green = rendered_document().find("Success").charFormat().foreground().color()
    assert dark_green != green
    assert window.validation_label.text() == text
    window.close()
