import tempfile
import zipfile

import pytest

from qm_automation_tool.services.work_zip import WorkZipService


@pytest.fixture(autouse=True)
def temporary_zip_output(tmp_path, monkeypatch):
    original_mkstemp = tempfile.mkstemp

    def mkstemp(*args, **kwargs):
        return original_mkstemp(*args, dir=tmp_path, **kwargs)

    monkeypatch.setattr(tempfile, "mkstemp", mkstemp)


def test_create_zip_from_empty_work_folder(tmp_path):
    project = tmp_path / "Project A"
    (project / "06_Work").mkdir(parents=True)

    result = WorkZipService().create(project)

    assert result.zip_path.is_file()
    assert result.zip_path.suffix == ".zip"
    assert result.size_bytes == result.zip_path.stat().st_size
    with zipfile.ZipFile(result.zip_path) as archive:
        assert archive.namelist() == []


def test_create_zip_from_small_work_folder(tmp_path):
    project = tmp_path / "Project A"
    work = project / "06_Work"
    work.mkdir(parents=True)
    (work / "notes.txt").write_text("project notes", encoding="utf-8")

    result = WorkZipService().create(project)

    with zipfile.ZipFile(result.zip_path) as archive:
        assert archive.namelist() == ["notes.txt"]
        assert archive.read("notes.txt") == b"project notes"


def test_create_zip_preserves_nested_directories_and_files(tmp_path):
    project = tmp_path / "Project A"
    work = project / "06_Work"
    nested = work / "Nested" / "Inner"
    nested.mkdir(parents=True)
    (nested / "data.bin").write_bytes(b"sample-data")
    (work / "Empty").mkdir()

    result = WorkZipService().create(project)

    with zipfile.ZipFile(result.zip_path) as archive:
        assert "Nested/" in archive.namelist()
        assert "Nested/Inner/" in archive.namelist()
        assert "Nested/Inner/data.bin" in archive.namelist()
        assert "Empty/" in archive.namelist()
        assert archive.read("Nested/Inner/data.bin") == b"sample-data"


def test_work_folder_lookup_is_case_insensitive(tmp_path):
    project = tmp_path / "Project A"
    work = project / "06_wOrK"
    work.mkdir(parents=True)
    (work / "notes.txt").write_text("notes", encoding="utf-8")

    result = WorkZipService().create(project)

    with zipfile.ZipFile(result.zip_path) as archive:
        assert archive.read("notes.txt") == b"notes"


def test_create_reports_progress_for_files(tmp_path):
    project = tmp_path / "Project A"
    work = project / "06_Work"
    work.mkdir(parents=True)
    (work / "first.txt").write_text("one", encoding="utf-8")
    (work / "second.txt").write_text("two", encoding="utf-8")
    progress = []

    WorkZipService().create(project, progress_callback=progress.append)

    assert progress == [0, 1, 2]
