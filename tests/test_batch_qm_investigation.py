import os
import tempfile
from pathlib import Path

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication
from PyQt6.QtWidgets import (
    QDialog, QHeaderView, QLabel, QPlainTextEdit, QPushButton, QSizePolicy,
    QStyleOptionViewItem,
)
from PyQt6.QtGui import QColor, QPalette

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
        "10379936-A-15-A",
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
    for table in (window.batch_qm_table, plan):
        assert all(
            table.horizontalHeader().sectionResizeMode(i)
            == QHeaderView.ResizeMode.Interactive
            for i in range(table.columnCount())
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
    assert plan.columnWidth(1) >= plan.fontMetrics().horizontalAdvance("10379936-A-15-A")
    old_width = plan.columnWidth(4)
    drag_start = QPoint(
        header.sectionViewportPosition(4) + header.sectionSize(4) - 1,
        header.height() // 2,
    )
    QTest.mousePress(header.viewport(), Qt.MouseButton.LeftButton, pos=drag_start)
    QTest.mouseMove(header.viewport(), drag_start + QPoint(40, 0), 50)
    QTest.mouseRelease(
        header.viewport(), Qt.MouseButton.LeftButton, pos=drag_start + QPoint(40, 0)
    )
    customized_width = plan.columnWidth(4)
    assert customized_width > old_width
    assert 4 in window._custom_columns[plan]
    window.resize(1100, 700)
    for _ in range(3):
        app.processEvents()
    assert plan.columnWidth(4) == customized_width
    window.investigate_selected_in_qm()
    for _ in range(3):
        app.processEvents()
    assert plan.columnWidth(4) == customized_width
    window.showMaximized()
    app.processEvents()
    assert window.isMaximized()
    window.close()


@pytest.mark.parametrize(
    ("table_name", "panel_name"),
    [
        ("batch_qm_table", "batch_details_panel"),
        ("backup_plan_table", "backup_details_panel"),
    ],
)
def test_selected_row_details_update_and_clear(app, monkeypatch, table_name, panel_name):
    window = MainWindow()
    window.show()
    window.selected_project_names = {"A", "B"}
    long_reason = "The matched folder is missing required backup files. " * 20 + "Missing: work.zip"
    results = [
        BatchInvestigationResult(
            "Project A", "10379936-A-15-A", "Backup Incomplete",
            r"J:\QM\10379936-A-15-A", "Will Backup", long_reason, "ZIP Available",
        ),
        BatchInvestigationResult(
            "Project B", None, "Validation Failed", None, "Blocked",
            "Missing required folders: 06_Work", "ZIP Required",
        ),
    ]
    monkeypatch.setattr(
        main_window_module, "investigate_selected_projects", lambda *args: results
    )
    window.investigate_selected_in_qm()
    table = getattr(window, table_name)
    panel = getattr(window, panel_name)
    assert panel.placeholder.text() == "Select a row to see details."
    assert all(not label.text() for label in panel.fields.values())

    window.centralWidget().ensureWidgetVisible(table)
    app.processEvents()
    rect = table.visualItemRect(table.item(0, 0)).intersected(table.viewport().rect())
    QTest.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
    assert panel.fields["Project Name"].text() == "Project Name: Project A"
    assert panel.fields["Report Name"].text() == "Report Name: 10379936-A-15-A"
    assert panel.fields["Why?"].text() == f"Why? {long_reason}"
    assert panel.fields["Recommended Action"].text() == "Recommended Action: Review missing files."
    if table_name == "backup_plan_table":
        assert panel.fields["Destination"].text() == r"Destination: J:\QM\10379936-A-15-A"
        assert panel.fields["Decision"].text() == "Decision: Will Backup"
        assert panel.fields["ZIP Status"].text() == "ZIP Status: ZIP Available"
    else:
        assert panel.fields["QM Status"].text() == "QM Status: Backup Incomplete"
    assert all(label.wordWrap() for label in panel.fields.values())

    table.selectRow(1)
    assert panel.fields["Project Name"].text() == "Project Name: Project B"
    assert panel.fields["Why?"].text() == "Why? Missing required folders: 06_Work"
    assert panel.fields["Recommended Action"].text() == (
        "Recommended Action: Correct validation issues."
    )
    table.clearSelection()
    assert all(not label.text() for label in panel.fields.values())
    table.selectRow(0)
    window.clear_batch_preview()
    assert all(not label.text() for label in panel.fields.values())
    window.close()


def test_qm_state_is_shown_without_changing_legacy_status_or_decision(app, monkeypatch):
    window = MainWindow()
    window.selected_project_names = {"A"}
    result = BatchInvestigationResult(
        "A", "Report", "Already Backed Up", r"J:\QM\Report", "Skip",
        "All required backup files are present.", "ZIP Required",
        "CONFLICT", "Matching report files differ: Report.pdf",
    )
    monkeypatch.setattr(
        main_window_module, "investigate_selected_projects", lambda *args: [result]
    )
    window.investigate_selected_in_qm()
    assert table_rows(window.batch_qm_table)[0][2:] == ["Already Backed Up", "CONFLICT"]
    assert table_rows(window.backup_plan_table)[0][3] == "Skip"
    for table, panel in (
        (window.batch_qm_table, window.batch_details_panel),
        (window.backup_plan_table, window.backup_details_panel),
    ):
        table.selectRow(0)
        assert panel.fields["QM State"].text() == "QM State: CONFLICT"
        assert "Matching report files differ" in panel.fields["QM State Explanation"].text()
        assert panel.fields["Recommended Action"].text() == (
            "Recommended Action: Review differing report files."
        )
    window.close()


@pytest.mark.parametrize(
    ("status", "reason", "action"),
    [
        ("Already Backed Up", "All required backup files are present.", "No backup needed."),
        ("Not Found", "No exact or similar QM folder matches found.", "Ready for backup."),
        ("Possible Matches", "No exact match. Candidates: R2", "Review suggested matches."),
        ("Investigation Error", "Refresh the QM folder cache before lookup.",
         "Review the investigation details; refresh the QM cache if needed."),
    ],
)
def test_details_show_existing_reason_and_recommendation(app, monkeypatch, status, reason, action):
    window = MainWindow()
    window.selected_project_names = {"A"}
    result = BatchInvestigationResult("A", "R1", status, None, "Blocked", reason, "ZIP Required")
    monkeypatch.setattr(
        main_window_module, "investigate_selected_projects", lambda *args: [result]
    )
    window.investigate_selected_in_qm()
    for table, panel in (
        (window.batch_qm_table, window.batch_details_panel),
        (window.backup_plan_table, window.backup_details_panel),
    ):
        table.selectRow(0)
        assert panel.fields["Why?"].text() == f"Why? {reason}"
        assert panel.fields["Recommended Action"].text() == f"Recommended Action: {action}"
    window.close()


def test_details_wrap_long_unbroken_content_without_horizontal_scroll(app, monkeypatch):
    window = MainWindow()
    window.show()
    window.resize(600, 750)
    window.selected_project_names = {"A"}
    long_value = "UnbrokenFilename" * 30
    result = BatchInvestigationResult(
        "A", "R1", "Backup Incomplete", long_value, "Will Backup", long_value, "ZIP Required"
    )
    monkeypatch.setattr(
        main_window_module, "investigate_selected_projects", lambda *args: [result]
    )
    window.investigate_selected_in_qm()
    window.backup_plan_table.selectRow(0)
    for _ in range(10):
        app.processEvents()
    panel = window.backup_details_panel
    for field in ("Destination", "Why?"):
        label = panel.fields[field]
        assert label.height() >= label.heightForWidth(label.width())
        assert label.height() > label.fontMetrics().height()
        assert long_value in label.text()
    assert window.centralWidget().horizontalScrollBar().maximum() == 0
    window.close()


def test_result_text_wraps_at_word_boundaries_and_preserves_report_names(app):
    window = MainWindow()
    delegate = window.backup_plan_table.itemDelegate()
    option = QStyleOptionViewItem()
    option.font = window.backup_plan_table.font()
    option.fontMetrics = window.backup_plan_table.fontMetrics()

    text = "alpha bravo charlie delta"
    layout, _ = delegate._layout(text, option, 55, 4)
    lines = [
        text[layout.lineAt(i).textStart():][:layout.lineAt(i).textLength()].strip()
        for i in range(layout.lineCount())
    ]
    assert len(lines) > 1
    assert all(word in text.split() for line in lines for word in line.split())
    assert " ".join(lines) == text
    report, _ = delegate._layout("10379936-A-15-A", option, 20, 1)
    assert report.lineCount() == 1
    multiline, _ = delegate._layout("alpha\nbravo", option, 200, 4)
    assert multiline.lineCount() == 2
    window.close()


@pytest.mark.parametrize("column", [2, 4])
def test_double_click_opens_scrollable_full_cell_details(app, monkeypatch, column):
    window = MainWindow()
    window.show()
    window.selected_project_names = {"A"}
    destination = "A very long destination " * 20
    reason = "A long reason with details. " * 20
    result = BatchInvestigationResult(
        "A", "10379936-A-15-A", "Backup Incomplete", destination,
        "Will Backup", reason, "ZIP Required",
    )
    monkeypatch.setattr(
        main_window_module, "investigate_selected_projects", lambda *args: [result]
    )
    window.investigate_selected_in_qm()
    for _ in range(3):
        app.processEvents()
    table = window.backup_plan_table
    item = table.item(0, column)
    window.centralWidget().ensureWidgetVisible(table)
    app.processEvents()
    visible_cell = table.visualItemRect(item).intersected(table.viewport().rect())
    assert not visible_cell.isEmpty()
    QTest.mouseClick(
        table.viewport(), Qt.MouseButton.LeftButton, pos=visible_cell.center()
    )
    QTest.mouseDClick(
        table.viewport(), Qt.MouseButton.LeftButton, pos=visible_cell.center()
    )
    app.processEvents()
    dialog = window.findChild(QDialog)
    assert dialog is not None
    detail = dialog.findChild(QPlainTextEdit)
    assert detail.isReadOnly()
    assert detail.toPlainText() == (destination if column == 2 else reason)
    dialog.close()
    window.close()


def test_double_click_opens_missing_file_details(app):
    window = MainWindow()
    window.qm_missing_files_label.setText("Missing Files: report.pdf, work.zip")
    window.show()
    QTest.mouseDClick(window.qm_missing_files_label, Qt.MouseButton.LeftButton)
    app.processEvents()
    dialog = window.findChild(QDialog)
    assert dialog is not None
    assert dialog.findChild(QPlainTextEdit).toPlainText() == (
        "Missing Files: report.pdf, work.zip"
    )
    dialog.close()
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


def test_validation_status_colors_and_plain_text(app):
    window = MainWindow()
    row_type = main_window_module._ValidationDisplayRow
    window._display_validation_results([
        row_type("Project <A> & B", "MSG File", "Success", "MSG file found"),
        row_type("Project A", "MSG File", "Warning", "No MSG file found"),
        row_type("Project B", "Project Structure", "Error", "missing 06_Work"),
    ])
    table = window.validation_table
    table.selectRow(0)
    assert window.validation_details_panel.fields["Details"].text() == (
        "Details: Success: Project <A> & B - MSG file found"
    )
    green = table.item(0, 2).foreground().color()
    orange = table.item(1, 2).foreground().color()
    red = table.item(2, 2).foreground().color()
    assert green.green() > green.red()
    assert orange.red() > orange.green() > orange.blue()
    assert red.red() > red.green()

    palette = QPalette(window.palette())
    palette.setColor(QPalette.ColorRole.Base, QColor("#202020"))
    window.setPalette(palette)
    dark_green = window.validation_counts["Success"].palette().color(
        QPalette.ColorRole.WindowText
    )
    assert dark_green != green
    assert table.item(0, 2).foreground().color() == dark_green
    window.close()
