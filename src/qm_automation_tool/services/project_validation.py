import os
from dataclasses import dataclass
from pathlib import Path


REQUIRED_FOLDERS = ("01_PM", "06_Work", "07_Reports")


@dataclass(frozen=True)
class ProjectValidationResult:
    project_name: str
    status: str
    missing_folders: tuple[str, ...]


class ProjectStructureValidator:
    def validate(self, project_path: str | Path) -> ProjectValidationResult:
        project = Path(project_path)
        project_name = project.name

        existing_folders: set[str] = set()
        try:
            with os.scandir(project) as entries:
                existing_folders = {
                    entry.name.casefold()
                    for entry in entries
                    if entry.is_dir(follow_symlinks=False)
                }
        except (FileNotFoundError, NotADirectoryError, PermissionError, OSError):
            existing_folders = set()

        missing = tuple(
            folder
            for folder in REQUIRED_FOLDERS
            if folder.casefold() not in existing_folders
        )
        status = "Success" if not missing else "Error"
        return ProjectValidationResult(project_name, status, missing)
