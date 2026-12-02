import os
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


WORK_FOLDER_NAME = "06_work"


class WorkZipCreationError(RuntimeError):
    pass


@dataclass(frozen=True)
class WorkZipResult:
    project_name: str
    zip_path: Path
    size_bytes: int


class WorkZipService:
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

        try:
            file_descriptor, zip_path_string = tempfile.mkstemp(
                prefix="qm_work_",
                suffix=".zip",
            )
        except OSError as error:
            raise WorkZipCreationError(
                f"Unable to create a temporary ZIP file: {error}"
            ) from error

        zip_path = Path(zip_path_string)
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

            return WorkZipResult(
                project.name,
                zip_path,
                zip_path.stat().st_size,
            )
        except (OSError, RuntimeError, ValueError, zipfile.LargeZipFile) as error:
            zip_path.unlink(missing_ok=True)
            raise WorkZipCreationError(
                f"Unable to create ZIP for '{project}': {error}"
            ) from error

    @staticmethod
    def _raise_walk_error(error: OSError) -> None:
        raise error
