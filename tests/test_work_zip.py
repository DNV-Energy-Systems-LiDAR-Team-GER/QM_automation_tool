import os
import tempfile
import time
import zipfile

import pytest

from qm_automation_tool.services.work_zip import (
    STALE_SECONDS,
    WorkZipCreationError,
    WorkZipService,
)


@pytest.fixture(autouse=True)
def temporary_zip_output(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))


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


def test_replacement_preserves_old_zip_until_new_zip_succeeds(tmp_path):
    project = tmp_path / "Project A"
    work = project / "06_Work"
    work.mkdir(parents=True)
    (work / "one.txt").write_text("one", encoding="utf-8")
    service = WorkZipService()
    old = service.create(project)

    def fail_during_creation(processed):
        assert old.zip_path.exists()
        raise RuntimeError("interrupted")

    with pytest.raises(WorkZipCreationError, match="interrupted"):
        service.create(project, progress_callback=fail_during_creation)
    assert old.zip_path.exists()
    assert service.active_zip == old

    observed = []
    new = service.create(
        project,
        progress_callback=lambda count: observed.append(old.zip_path.exists()),
    )
    assert all(observed)
    assert new.zip_path.exists()
    assert not old.zip_path.exists()
    assert service.active_zip == new
    assert new.size_bytes == new.zip_path.stat().st_size
    assert new.created_at.tzinfo is not None


def test_stale_cleanup_keeps_active_and_unrelated_files(tmp_path):
    project = tmp_path / "Project A"
    (project / "06_Work").mkdir(parents=True)
    service = WorkZipService()
    active = service.create(project)
    stale = service.cache_dir / "qm_work_stale.zip"
    fresh = service.cache_dir / "qm_work_fresh.zip"
    unrelated = service.cache_dir / "other.zip"
    outside = tmp_path / "qm_work_outside.zip"
    for path in (stale, fresh, unrelated, outside):
        path.write_bytes(b"test")
    old_time = time.time() - STALE_SECONDS - 100
    for path in (active.zip_path, stale, unrelated, outside):
        os.utime(path, (old_time, old_time))

    assert service.cleanup_stale() == ()

    assert not stale.exists()
    assert active.zip_path.exists()
    assert fresh.exists()
    assert unrelated.exists()
    assert outside.exists()


def test_cleanup_failure_is_reported_without_losing_new_zip(tmp_path, monkeypatch):
    project = tmp_path / "Project A"
    (project / "06_Work").mkdir(parents=True)
    service = WorkZipService()
    old = service.create(project)
    original_unlink = type(old.zip_path).unlink

    def fail_old_unlink(path, *args, **kwargs):
        if path == old.zip_path:
            raise PermissionError("locked")
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(type(old.zip_path), "unlink", fail_old_unlink)
    new = service.create(project)

    assert new.zip_path.exists()
    assert old.zip_path.exists()
    assert service.active_zip == new
    assert "locked" in new.cleanup_warnings[0]


def test_invalid_new_archive_does_not_replace_active_zip(tmp_path, monkeypatch):
    project = tmp_path / "Project A"
    (project / "06_Work").mkdir(parents=True)
    service = WorkZipService()
    old = service.create(project)
    monkeypatch.setattr(zipfile, "is_zipfile", lambda path: False)

    with pytest.raises(WorkZipCreationError, match="not a valid ZIP"):
        service.create(project)

    assert old.zip_path.exists()
    assert service.active_zip == old
    assert list(service.cache_dir.glob("*.part")) == []


def test_replacement_does_not_remove_zip_created_during_operation(tmp_path):
    project = tmp_path / "Project A"
    (project / "06_Work").mkdir(parents=True)
    service = WorkZipService()
    old = service.create(project)
    newer = service.cache_dir / "qm_work_newer.zip"

    def create_newer_file(processed):
        newer.write_bytes(b"other operation")
        future = time.time() + 10
        os.utime(newer, (future, future))

    result = service.create(project, progress_callback=create_newer_file)

    assert not old.zip_path.exists()
    assert newer.exists()
    assert result.zip_path.exists()
