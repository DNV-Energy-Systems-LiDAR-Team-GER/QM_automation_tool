from qm_automation_tool.services.project_validation import (
    ProjectStructureValidator,
)


def test_valid_project_structure(tmp_path):
    project = tmp_path / "10496940_Project"
    project.mkdir()
    (project / "01_PM").mkdir()
    (project / "06_Work").mkdir()
    (project / "07_Reports").mkdir()

    result = ProjectStructureValidator().validate(project)

    assert result.status == "Success"
    assert result.missing_folders == ()


def test_missing_pm_folder(tmp_path):
    project = tmp_path / "10496940_Project"
    project.mkdir()
    (project / "06_Work").mkdir()
    (project / "07_Reports").mkdir()

    result = ProjectStructureValidator().validate(project)

    assert result.status == "Error"
    assert result.missing_folders == ("01_PM",)


def test_missing_work_folder(tmp_path):
    project = tmp_path / "10496940_Project"
    project.mkdir()
    (project / "01_PM").mkdir()
    (project / "07_Reports").mkdir()

    result = ProjectStructureValidator().validate(project)

    assert result.status == "Error"
    assert result.missing_folders == ("06_Work",)


def test_missing_reports_folder(tmp_path):
    project = tmp_path / "10496940_Project"
    project.mkdir()
    (project / "01_PM").mkdir()
    (project / "06_Work").mkdir()

    result = ProjectStructureValidator().validate(project)

    assert result.status == "Error"
    assert result.missing_folders == ("07_Reports",)


def test_required_folder_matching_is_case_insensitive(tmp_path):
    project = tmp_path / "10496940_Project"
    project.mkdir()
    (project / "01_pM").mkdir()
    (project / "06_wORK").mkdir()
    (project / "07_rEPORTS").mkdir()

    result = ProjectStructureValidator().validate(project)

    assert result.status == "Success"
    assert result.missing_folders == ()
