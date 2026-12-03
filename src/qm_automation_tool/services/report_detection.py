import os
from dataclasses import dataclass
from pathlib import Path


REPORT_FOLDER_NAME = "07_Reports"
REPORT_EXTENSIONS = (".pdf", ".docx")


@dataclass(frozen=True)
class ReportDetectionResult:
    project_name: str
    status: str
    report_files: tuple[str, ...]
    report_paths: tuple[Path, ...] = ()


class ReportDetectionService:
    def find_reports_folder(self, project_path: str | Path) -> Path | None:
        project = Path(project_path)
        try:
            with os.scandir(project) as entries:
                for entry in entries:
                    if (
                        entry.is_dir(follow_symlinks=False)
                        and entry.name.casefold() == REPORT_FOLDER_NAME.casefold()
                    ):
                        return project / entry.name
        except (FileNotFoundError, NotADirectoryError, PermissionError, OSError):
            return None
        return None

    def detect(self, project_path: str | Path) -> ReportDetectionResult:
        project = Path(project_path)
        reports_folder = self.find_reports_folder(project)
        if reports_folder is None:
            return ReportDetectionResult(project.name, "Error", ())

        report_files: list[str] = []
        report_paths: list[Path] = []
        try:
            for folder, _, files in os.walk(reports_folder):
                for file_name in files:
                    if Path(file_name).suffix.casefold() in REPORT_EXTENSIONS:
                        report_files.append(file_name)
                        report_paths.append(Path(folder) / file_name)
        except (PermissionError, OSError):
            report_files = []
            report_paths = []

        report_files.sort(key=str.casefold)
        report_paths.sort(key=lambda path: str(path).casefold())
        if report_files:
            status = "Success"
        else:
            status = "Warning"
        return ReportDetectionResult(
            project.name, status, tuple(report_files), tuple(report_paths)
        )

    def validate(self, project_path: str | Path) -> ReportDetectionResult:
        return self.detect(project_path)


ReportFolderValidator = ReportDetectionService
