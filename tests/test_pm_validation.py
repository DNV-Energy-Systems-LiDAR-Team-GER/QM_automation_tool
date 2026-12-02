from qm_automation_tool.services.pm_validation import PmFolderValidator


def test_msg_present_in_pm_folder(tmp_path):
    project = tmp_path / "Project A"
    pm_folder = project / "01_PM"
    pm_folder.mkdir(parents=True)
    (pm_folder / "Validation.MSG").write_text("test", encoding="utf-8")

    result = PmFolderValidator().validate(project)

    assert result.status == "Success"
    assert result.msg_count == 1


def test_msg_missing_from_pm_folder(tmp_path):
    project = tmp_path / "Project A"
    (project / "01_PM").mkdir(parents=True)

    result = PmFolderValidator().validate(project)

    assert result.status == "Warning"
    assert result.msg_count == 0


def test_multiple_msg_files_in_pm_folder(tmp_path):
    project = tmp_path / "Project A"
    pm_folder = project / "01_PM"
    pm_folder.mkdir(parents=True)
    (pm_folder / "One.msg").write_text("test", encoding="utf-8")
    (pm_folder / "Two.Msg").write_text("test", encoding="utf-8")

    result = PmFolderValidator().validate(project)

    assert result.status == "Success"
    assert result.msg_count == 2


def test_pm_folder_matching_is_case_insensitive(tmp_path):
    project = tmp_path / "Project A"
    pm_folder = project / "01_pM"
    pm_folder.mkdir(parents=True)
    (pm_folder / "Validation.msg").write_text("test", encoding="utf-8")

    result = PmFolderValidator().validate(project)

    assert result.status == "Success"
    assert result.msg_count == 1


def test_msg_in_nested_pm_subfolder(tmp_path):
    project = tmp_path / "Project A"
    nested = project / "01_PM" / "Nested"
    nested.mkdir(parents=True)
    (nested / "Validation.msg").write_text("test", encoding="utf-8")

    result = PmFolderValidator().validate(project)

    assert result.status == "Success"
    assert result.msg_count == 1
