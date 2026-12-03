from pathlib import Path

import pytest

from qm_automation_tool.services.batch_qm_investigation import (
    ProjectValidationSnapshot,
    investigate_selected_projects,
)
from qm_automation_tool.services.project_validation import ProjectStructureValidator
from qm_automation_tool.services.qm_destination_lookup import QmDestinationLookupService
from qm_automation_tool.services.report_detection import ReportDetectionService
from qm_automation_tool.services.report_name import ReportNameService


REPORT = "10189145-R-9-A"


def investigate(tmp_path: Path, source_files: dict[str, bytes], qm_files: dict[str, bytes] | None):
    source = tmp_path / "source"
    project = source / "Project A"
    for folder in ("01_PM", "06_Work", "07_Reports"):
        (project / folder).mkdir(parents=True)
    for name, contents in source_files.items():
        path = project / "07_Reports" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)
    qm = tmp_path / "qm"
    qm.mkdir()
    if qm_files is not None:
        destination = qm / REPORT
        destination.mkdir()
        for name, contents in qm_files.items():
            (destination / name).write_bytes(contents)
    detection = ReportDetectionService().detect(project)
    snapshot = ProjectValidationSnapshot(
        ProjectStructureValidator().validate(project),
        ReportNameService().determine(detection.report_files),
        detection.report_paths,
    )
    lookup = QmDestinationLookupService()
    lookup.scan_root(qm)
    return investigate_selected_projects(
        {"Project A"}, source, {"Project A": snapshot}, lookup, None
    )[0]


@pytest.mark.parametrize(
    ("source_files", "qm_files", "state"),
    [
        ({f"{REPORT}.pdf": b"pdf"}, None, "NEW_REPORT"),
        ({f"{REPORT}.pdf": b"pdf"}, {"unrelated.txt": b"x"}, "EMPTY_QM_FOLDER"),
        (
            {f"{REPORT}.pdf": b"pdf", f"{REPORT}.docx": b"doc"},
            {f"{REPORT}.pdf": b"pdf", f"{REPORT}.docx": b"doc", "work.zip": b"zip"},
            "COMPLETE_BACKUP",
        ),
        (
            {f"{REPORT}.pdf": b"pdf", f"{REPORT}.docx": b"doc"},
            {f"{REPORT}.pdf": b"pdf", f"{REPORT}.docx": b"doc"},
            "PARTIAL_BACKUP",
        ),
        (
            {f"{REPORT}.pdf": b"pdf", f"{REPORT}.docx": b"doc",
             f"nested/{REPORT}_v2.pdf": b"revision"},
            {f"{REPORT}.pdf": b"pdf", f"{REPORT}.docx": b"doc", "work.zip": b"zip"},
            "MISSING_REVISIONS",
        ),
        (
            {f"{REPORT}.pdf": b"old", f"{REPORT}.docx": b"doc"},
            {f"{REPORT}.pdf": b"new", f"{REPORT}.docx": b"doc", "work.zip": b"zip"},
            "CONFLICT",
        ),
        ({}, {}, "INVALID_PROJECT"),
    ],
)
def test_classifies_real_project_and_qm_files(tmp_path, source_files, qm_files, state):
    result = investigate(tmp_path, source_files, qm_files)
    assert result.qm_state == state
    assert result.qm_state_reason


def test_pdf_only_source_can_be_complete_without_changing_existing_decision(tmp_path):
    result = investigate(
        tmp_path, {f"{REPORT}.pdf": b"pdf"},
        {f"{REPORT}.PDF": b"pdf", "06_Work.zip": b"zip"},
    )
    assert result.qm_state == "COMPLETE_BACKUP"
    assert result.status == "Backup Incomplete"
    assert result.decision == "Will Backup"


@pytest.mark.parametrize(
    ("qm_files", "missing"),
    [
        ({f"{REPORT}.docx": b"doc", "work.zip": b"zip"}, f"{REPORT}.pdf"),
        ({f"{REPORT}.pdf": b"pdf", "work.zip": b"zip"}, "report DOCX"),
        ({"work.zip": b"zip"}, f"{REPORT}.pdf"),
    ],
)
def test_partial_backup_identifies_missing_base_files(tmp_path, qm_files, missing):
    result = investigate(
        tmp_path, {f"{REPORT}.pdf": b"pdf", f"{REPORT}.docx": b"doc"}, qm_files
    )
    assert result.qm_state == "PARTIAL_BACKUP"
    assert missing in result.qm_state_reason


def test_conflict_precedes_missing_revisions_and_partial_backup(tmp_path):
    result = investigate(
        tmp_path,
        {f"{REPORT}.pdf": b"old", f"{REPORT}.docx": b"doc", f"{REPORT}_final.pdf": b"v2"},
        {f"{REPORT}.pdf": b"new", f"{REPORT}.docx": b"doc"},
    )
    assert result.qm_state == "CONFLICT"


def test_missing_revisions_precede_missing_zip(tmp_path):
    result = investigate(
        tmp_path,
        {f"{REPORT}.pdf": b"pdf", f"{REPORT}.docx": b"doc", f"{REPORT}_v2.pdf": b"v2"},
        {f"{REPORT}.pdf": b"pdf", f"{REPORT}.docx": b"doc"},
    )
    assert result.qm_state == "MISSING_REVISIONS"
    assert f"{REPORT}_v2.pdf" in result.qm_state_reason


def test_comparison_read_failure_is_not_classified(tmp_path, monkeypatch):
    def fail(*args):
        raise PermissionError("access denied")

    monkeypatch.setattr("qm_automation_tool.services.qm_state._same_contents", fail)
    result = investigate(
        tmp_path, {f"{REPORT}.pdf": b"pdf"},
        {f"{REPORT}.pdf": b"pdf", "work.zip": b"zip"},
    )
    assert result.qm_state is None
    assert "access denied" in result.qm_state_reason


def test_ambiguous_source_report_names_are_not_classified(tmp_path):
    result = investigate(
        tmp_path,
        {f"{REPORT}.pdf": b"pdf", f"nested/{REPORT}.pdf": b"other"},
        {f"{REPORT}.pdf": b"pdf", "work.zip": b"zip"},
    )
    assert result.qm_state is None
    assert "Multiple source reports" in result.qm_state_reason


def test_similar_folder_is_not_classified_as_new(tmp_path):
    source = tmp_path / "source"
    project = source / "Project A"
    for folder in ("01_PM", "06_Work", "07_Reports"):
        (project / folder).mkdir(parents=True)
    (project / "07_Reports" / f"{REPORT}.pdf").write_bytes(b"pdf")
    qm = tmp_path / "qm"
    qm.mkdir()
    (qm / "10189145-R-9-B").mkdir()
    detection = ReportDetectionService().detect(project)
    snapshot = ProjectValidationSnapshot(
        ProjectStructureValidator().validate(project),
        ReportNameService().determine(detection.report_files),
        detection.report_paths,
    )
    lookup = QmDestinationLookupService()
    lookup.scan_root(qm)
    result = investigate_selected_projects(
        {"Project A"}, source, {"Project A": snapshot}, lookup, None
    )[0]
    assert result.status == "Possible Matches"
    assert result.decision == "Blocked"
    assert result.qm_state is None
    assert "suggestions only" in result.qm_state_reason
