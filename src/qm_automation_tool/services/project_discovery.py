import os
from pathlib import Path


class ProjectDiscovery:
    def __init__(self) -> None:
        self.project_folders: list[str] = []

    def scan(self, source_root: str | Path) -> list[str]:
        root = Path(source_root).expanduser()

        try:
            with os.scandir(root) as entries:
                project_names = sorted(
                    (
                        entry.name
                        for entry in entries
                        if entry.is_dir(follow_symlinks=False)
                    ),
                    key=str.casefold,
                )
        except (FileNotFoundError, NotADirectoryError, PermissionError, OSError):
            self.project_folders = []
            return []

        self.project_folders = project_names
        return list(self.project_folders)
