from qm_automation_tool.services.qm_destination_lookup import (
    QmDestinationLookupService,
)


def test_exact_first_level_folder_match(tmp_path):
    (tmp_path / "10496940-A-79-A").mkdir()
    (tmp_path / "unrelated").mkdir()
    (tmp_path / "unrelated" / "Nested").mkdir()

    result = QmDestinationLookupService().lookup(
        tmp_path,
        "10496940-A-79-A",
    )

    assert result.status == "Exact match"
    assert result.matches == ("10496940-A-79-A",)


def test_no_folder_match(tmp_path):
    (tmp_path / "10496940-A-79-B").mkdir()

    result = QmDestinationLookupService().lookup(
        tmp_path,
        "10496940-A-79-A",
    )

    assert result.status == "No matches"
    assert result.matches == ()


def test_multiple_exact_matches_reported_for_case_variants(
    tmp_path,
    monkeypatch,
):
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

    monkeypatch.setattr(lookup_module.os, "scandir", lambda root: FakeScandir())

    result = QmDestinationLookupService().lookup(tmp_path, "REPORT-A")

    assert result.status == "Multiple matches"
    assert result.matches == ("Report-A", "report-a")


def test_invalid_qm_root_is_reported(tmp_path):
    result = QmDestinationLookupService().lookup(
        tmp_path / "missing",
        "10496940-A-79-A",
    )

    assert result.status == "Error"
    assert "Unable to scan QM root" in result.message


def test_blank_report_name_is_rejected_without_scanning(tmp_path, monkeypatch):
    import qm_automation_tool.services.qm_destination_lookup as lookup_module

    def unexpected_scan(root):
        raise AssertionError("blank report name should not scan the root")

    monkeypatch.setattr(lookup_module.os, "scandir", unexpected_scan)

    result = QmDestinationLookupService().lookup(tmp_path, "  ")

    assert result.status == "Error"
    assert "Enter a report name" in result.message
