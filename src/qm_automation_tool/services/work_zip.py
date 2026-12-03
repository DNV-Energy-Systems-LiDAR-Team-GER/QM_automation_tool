import os
import tempfile
import time
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable


WORK_FOLDER_NAME = "06_work"
CACHE_FOLDER_NAME = "qm_automation_tool_zip_cache"
CACHE_PREFIX = "qm_work_"
STALE_SECONDS = 7 * 24 * 60 * 60


class WorkZipCreationError(RuntimeError):
    pass


@dataclass(frozen=True)
class WorkZipResult:
    project_name: str
    zip_path: Path
    size_bytes: int
    created_at: datetime
    source_project_path: Path
    cleanup_warnings: tuple[str, ...] = ()


class WorkZipService:
    def __init__(self) -> None:
        self.cache_dir = Path(tempfile.gettempdir()) / CACHE_FOLDER_NAME
        self.active_zip: WorkZipResult | None = None
        self._in_progress_zip: Path | None = None

    def cleanup_stale(self) -> tuple[str, ...]:
        return self._cleanup_cache(
            older_than=time.time() - STALE_SECONDS,
            include_partial=True,
        )

    def _cleanup_cache(
        self,
        older_than: float,
        include_partial: bool = False,
    ) -> tuple[str, ...]:
        warnings: list[str] = []
        try:
            with os.scandir(self.cache_dir) as entries:
                for entry in entries:
                    if not (
                        entry.name.startswith(CACHE_PREFIX)
                        and (
                            entry.name.endswith(".zip")
                            or (include_partial and entry.name.endswith(".part"))
                        )
                    ):
                        continue
                    path = self.cache_dir / entry.name
                    if path == self._in_progress_zip or (
                        self.active_zip is not None and path == self.active_zip.zip_path
                    ):
                        continue
                    try:
                        if not entry.is_file(follow_symlinks=False):
                            continue
                        if entry.stat(follow_symlinks=False).st_mtime >= older_than:
                            continue
                        path.unlink()
                    except OSError as error:
                        warnings.append(f"Could not remove cached ZIP '{path}': {error}")
        except FileNotFoundError:
            pass
        except OSError as error:
            warnings.append(f"Could not inspect ZIP cache '{self.cache_dir}': {error}")
        return tuple(warnings)

    def find_work_folder(self, project_path: str | Path) -> Path | None:
        project = Path(project_path)
        try:
            with os.scandir(project) as entries:
                for entry in entries:
                    if (
                        entry.is_dir(follow_symlinks=False)
                        and entry.name.casefold() == WORK_FOLDER_NAME
                    ):
                        return project / entry.name
        except OSError as error:
            raise WorkZipCreationError(
                f"Unable to locate the Work folder in '{project}': {error}"
            ) from error
        return None

    def create(
        self,
        project_path: str | Path,
        progress_callback: Callable[[int], None] | None = None,
    ) -> WorkZipResult:
        project = Path(project_path)
        work_folder = self.find_work_folder(project)
        if work_folder is None:
            raise WorkZipCreationError(
                f"Required Work folder was not found in '{project}'."
            )

        replacement_cutoff = time.time()
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            file_descriptor, zip_path_string = tempfile.mkstemp(
                prefix=CACHE_PREFIX,
                suffix=".part",
                dir=self.cache_dir,
            )
        except OSError as error:
            raise WorkZipCreationError(
                f"Unable to create a temporary ZIP file: {error}"
            ) from error

        zip_path = Path(zip_path_string)
        self._in_progress_zip = zip_path
        try:
            os.close(file_descriptor)
            with zipfile.ZipFile(
                zip_path,
                mode="w",
                compression=zipfile.ZIP_DEFLATED,
            ) as archive:
                files_processed = 0
                if progress_callback is not None:
                    progress_callback(files_processed)

                for current_root, directories, files in os.walk(
                    work_folder,
                    onerror=self._raise_walk_error,
                ):
                    directories.sort(key=str.casefold)
                    files.sort(key=str.casefold)
                    current_path = Path(current_root)

                    for directory in directories:
                        directory_path = current_path / directory
                        archive.write(
                            directory_path,
                            directory_path.relative_to(work_folder).as_posix(),
                        )

                    for file_name in files:
                        file_path = current_path / file_name
                        archive.write(
                            file_path,
                            file_path.relative_to(work_folder).as_posix(),
                        )
                        files_processed += 1
                        if progress_callback is not None:
                            progress_callback(files_processed)

            if not zipfile.is_zipfile(zip_path):
                raise WorkZipCreationError("The created archive is not a valid ZIP file.")
            completed_path = zip_path.with_suffix(".zip")
            zip_path.rename(completed_path)
            zip_path = completed_path
            stat = zip_path.stat()
            result = WorkZipResult(
                project.name,
                zip_path,
                stat.st_size,
                datetime.fromtimestamp(stat.st_mtime, timezone.utc),
                Path(os.path.abspath(project)),
            )
            self.active_zip = result
            warnings = self._cleanup_cache(older_than=replacement_cutoff)
            if warnings:
                result = WorkZipResult(
                    result.project_name,
                    result.zip_path,
                    result.size_bytes,
                    result.created_at,
                    result.source_project_path,
                    warnings,
                )
                self.active_zip = result
            return result
        except (OSError, RuntimeError, ValueError, zipfile.LargeZipFile) as error:
            zip_path.unlink(missing_ok=True)
            raise WorkZipCreationError(
                f"Unable to create ZIP for '{project}': {error}"
            ) from error
        finally:
            self._in_progress_zip = None

    @staticmethod
    def _raise_walk_error(error: OSError) -> None:
        raise error
