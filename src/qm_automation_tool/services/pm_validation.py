import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PmValidationResult:
    status: str
    msg_count: int


class PmFolderValidator:
    def find_pm_folder(self, project_path: str | Path) -> Path | None:
        project = Path(project_path)
        try:
            with os.scandir(project) as entries:
                for entry in entries:
                    if (
                        entry.is_dir(follow_symlinks=False)
                        and entry.name.casefold() == "01_pm"
                    ):
                        return project / entry.name
        except (FileNotFoundError, NotADirectoryError, PermissionError, OSError):
            return None
        return None

    def validate(self, project_path: str | Path) -> PmValidationResult:
        pm_folder = self.find_pm_folder(project_path)
        if pm_folder is None:
            return PmValidationResult("Warning", 0)

        msg_count = 0
        try:
            for root, _, files in os.walk(pm_folder):
                msg_count += sum(
                    1
                    for file_name in files
                    if file_name.casefold().endswith(".msg")
                )
        except (PermissionError, OSError):
            return PmValidationResult("Warning", 0)

        if msg_count:
            return PmValidationResult("Success", msg_count)
        return PmValidationResult("Warning", 0)
