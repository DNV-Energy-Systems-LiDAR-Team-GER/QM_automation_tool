import os

import pytest

from qm_automation_tool.services.qm_destination_lookup import (
    QmDestinationLookupService,
)


REPORT_NAME = "10496940-A-79-A"


def create_qm_folder(root, folder_name=REPORT_NAME, files=()):
    folder = root / folder_name
    folder.mkdir()
    for file_name in files:
        (folder / file_name).write_text("test", encoding="utf-8")
    return folder


@pytest.mark.parametrize(
    ("existing_files", "missing_file"),
    [
        (
            (f"{REPORT_NAME}.docx", "work.zip"),
            f"{REPORT_NAME}.pdf",
        ),
        (
            (f"{REPORT_NAME}.pdf", "work.zip"),
            f"{REPORT_NAME}*.docx",
        ),
        (
            (f"{REPORT_NAME}.pdf", f"{REPORT_NAME}.docx"),
            "work.zip or 06_Work.zip",
        ),
    ],
)
def test_backup_incomplete_reports_each_missing_required_file(
    tmp_path,
    existing_files,
    missing_file,
):
    folder = create_qm_folder(tmp_path, files=existing_files)
    service = QmDestinationLookupService()

    scan_result = service.scan_root(tmp_path)
    result = service.lookup(REPORT_NAME)

    assert scan_result.status == "Success"
    assert result.status == "Backup Incomplete"
    assert result.matched_folder == folder.name
    assert result.missing_files == (missing_file,)


def test_already_backed_up_when_all_required_files_exist(tmp_path):
    folder = create_qm_folder(
        tmp_path,
        files=(
            f"{REPORT_NAME}.pdf",
            f"{REPORT_NAME}.docx",
            "work.zip",
        ),
    )
    service = QmDestinationLookupService()
    service.scan_root(tmp_path)

    result = service.lookup(REPORT_NAME)

    assert result.status == "Already Backed Up"
    assert result.matched_folder == folder.name
    assert result.missing_files == ()


def test_backup_file_matching_is_case_insensitive(tmp_path):
    create_qm_folder(
        tmp_path,
        files=(
            f"{REPORT_NAME}.PDF",
            f"{REPORT_NAME}.Docx",
            "WORK.ZIP",
        ),
    )
    service = QmDestinationLookupService()
    service.scan_root(tmp_path)

    result = service.lookup(REPORT_NAME)

    assert result.status == "Already Backed Up"


@pytest.mark.parametrize(
    "docx_name",
    [
        f"{REPORT_NAME}.docx",
        "10496940-A-79-AhmEsm.docx",
        "10496940-A-79-AhmEsm_BScm.docx",
        "10496940-A-79-A_v2.docx",
        "10496940-a-79-a.docx",
    ],
)
def test_docx_report_name_prefix_variations_are_accepted(
    tmp_path,
    docx_name,
):
    create_qm_folder(
        tmp_path,
        files=(
            f"{REPORT_NAME}.pdf",
            docx_name,
            "work.zip",
        ),
    )
    service = QmDestinationLookupService()
    service.scan_root(tmp_path)

    result = service.lookup(REPORT_NAME)

    assert result.status == "Already Backed Up"


def test_unrelated_docx_does_not_match_report_name(tmp_path):
    create_qm_folder(
        tmp_path,
        files=(
            f"{REPORT_NAME}.pdf",
            "completely_different_document.docx",
            "work.zip",
        ),
    )
    service = QmDestinationLookupService()
    service.scan_root(tmp_path)

    result = service.lookup(REPORT_NAME)

    assert result.status == "Backup Incomplete"
    assert result.missing_files == (f"{REPORT_NAME}*.docx",)


@pytest.mark.parametrize(
    "zip_name",
    ["work.zip", "06_Work.zip", "06_work.zip", "WORK.zip"],
)
def test_historical_zip_names_are_accepted(tmp_path, zip_name):
    create_qm_folder(
        tmp_path,
        files=(
            f"{REPORT_NAME}.pdf",
            f"{REPORT_NAME}.docx",
            zip_name,
        ),
    )
    service = QmDestinationLookupService()
    service.scan_root(tmp_path)

    result = service.lookup(REPORT_NAME)

    assert result.status == "Already Backed Up"


def test_pdf_match_remains_exact(tmp_path):
    create_qm_folder(
        tmp_path,
        files=(
            f"{REPORT_NAME}_v2.pdf",
            f"{REPORT_NAME}.docx",
            "work.zip",
        ),
    )
    service = QmDestinationLookupService()
    service.scan_root(tmp_path)

    result = service.lookup(REPORT_NAME)

    assert result.status == "Backup Incomplete"
    assert result.missing_files == (f"{REPORT_NAME}.pdf",)


def test_folder_not_found(tmp_path):
    (tmp_path / "Unrelated destination").mkdir()
    service = QmDestinationLookupService()
    service.scan_root(tmp_path)

    result = service.lookup(REPORT_NAME)

    assert result.status == "Not Found"
    assert result.matched_folders == ()
    assert result.missing_files == ()


def test_similar_match_suggestions(tmp_path):
    similar_folder = "10496940-A-79-B"
    (tmp_path / similar_folder).mkdir()
    service = QmDestinationLookupService()
    service.scan_root(tmp_path)

    result = service.lookup(REPORT_NAME)

    assert result.status == "Possible Matches"
    assert result.matched_folders == ()
    assert result.similar_matches == (similar_folder,)


def test_qm_folder_names_are_cached_and_lookup_does_not_rescan_root(
    tmp_path,
    monkeypatch,
):
    folder = create_qm_folder(
        tmp_path,
        files=(
            f"{REPORT_NAME}.pdf",
            f"{REPORT_NAME}.docx",
            "work.zip",
        ),
    )
    original_scandir = os.scandir
    scanned_paths = []

    def tracking_scandir(path):
        scanned_paths.append(os.path.normcase(os.path.abspath(path)))
        return original_scandir(path)

    monkeypatch.setattr(
        "qm_automation_tool.services.qm_destination_lookup.os.scandir",
        tracking_scandir,
    )
    service = QmDestinationLookupService()
    service.scan_root(tmp_path)
    scanned_paths.clear()

    service.lookup(REPORT_NAME)
    service.lookup("another-report")

    assert scanned_paths == [os.path.normcase(os.path.abspath(folder))]


def test_only_unique_exact_match_folder_is_inspected(tmp_path, monkeypatch):
    folder = create_qm_folder(tmp_path)
    original_scandir = os.scandir
    scanned_paths = []

    def tracking_scandir(path):
        scanned_paths.append(os.path.normcase(os.path.abspath(path)))
        return original_scandir(path)

    monkeypatch.setattr(
        "qm_automation_tool.services.qm_destination_lookup.os.scandir",
        tracking_scandir,
    )
    service = QmDestinationLookupService()

    service.scan_root(tmp_path)
    assert scanned_paths == [os.path.normcase(os.path.abspath(tmp_path))]

    service.lookup(REPORT_NAME)

    assert scanned_paths == [
        os.path.normcase(os.path.abspath(tmp_path)),
        os.path.normcase(os.path.abspath(folder)),
    ]


def test_multiple_exact_matches_are_not_inspected(tmp_path, monkeypatch):
    import qm_automation_tool.services.qm_destination_lookup as lookup_module

    class FakeEntry:
        def __init__(self, name):
            self.name = name

        def is_dir(self, follow_symlinks=False):
            return True

    class FakeScandir:
        def __enter__(self):
            return iter((FakeEntry("Report-A"), FakeEntry("report-a")))

        def __exit__(self, exc_type, exc_value, traceback):
            return False

    monkeypatch.setattr(
        lookup_module.os,
        "scandir",
        lambda root: FakeScandir(),
    )
    service = QmDestinationLookupService()
    service.scan_root(tmp_path)

    result = service.lookup("REPORT-A")

    assert result.status == "Multiple Exact Matches"
    assert result.matched_folders == ("Report-A", "report-a")
    assert result.missing_files == ()
