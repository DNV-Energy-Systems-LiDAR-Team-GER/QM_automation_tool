from pathlib import Path


class ProjectDiscovery:
    def __init__(self) -> None:
        self.project_folders: list[Path] = []

    def scan(self, source_root: str | Path) -> list[Path]:
        root = Path(source_root).expanduser()
        if not root.is_dir():
            self.project_folders = []
            return []

        self.project_folders = sorted(
            (entry for entry in root.iterdir() if entry.is_dir()),
            key=lambda entry: entry.name.casefold(),
        )
        return list(self.project_folders)
