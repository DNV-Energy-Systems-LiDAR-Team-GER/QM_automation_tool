import difflib
import os
from dataclasses import dataclass
from pathlib import Path


DEFAULT_QM_ROOT = r"J:\_Daten_zu_erstellten_GLGH-Dokumenten_"
ACCEPTED_ZIP_NAMES = frozenset(("work.zip", "06_work.zip"))
SIMILAR_MATCH_CUTOFF = 0.6


@dataclass(frozen=True)
class QmFolderScanResult:
    status: str
    folder_count: int
    message: str


@dataclass(frozen=True)
class QmDestinationLookupResult:
    status: str
    matched_folders: tuple[str, ...] = ()
    missing_files: tuple[str, ...] = ()
    similar_matches: tuple[str, ...] = ()
    message: str = ""
    existing_files: tuple[str, ...] | None = None

    @property
    def matched_folder(self) -> str | None:
        if len(self.matched_folders) == 1:
            return self.matched_folders[0]
        return None


class QmDestinationLookupService:
    def __init__(self) -> None:
        self.qm_folder_names: tuple[str, ...] = ()
        self.cached_qm_root: str | None = None

    def invalidate_cache(self) -> None:
        self.qm_folder_names = ()
        self.cached_qm_root = None

    def scan_root(self, qm_root: str | Path) -> QmFolderScanResult:
        root = Path(qm_root).expanduser()
        try:
            with os.scandir(root) as entries:
                folder_names = tuple(
                    sorted(
                        (
                            entry.name
                            for entry in entries
                            if entry.is_dir(follow_symlinks=False)
                        ),
                        key=str.casefold,
                    )
                )
        except OSError as error:
            self.invalidate_cache()
            return QmFolderScanResult(
                "Error",
                0,
                f"Unable to scan QM root '{root}': {error}",
            )

        self.qm_folder_names = folder_names
        self.cached_qm_root = os.path.normcase(os.path.abspath(root))
        return QmFolderScanResult(
            "Success",
            len(folder_names),
            f"Cached {len(folder_names)} QM folder name(s).",
        )

    def lookup(self, report_name: str) -> QmDestinationLookupResult:
        normalized_report_name = report_name.strip().casefold()
        if not normalized_report_name:
            return QmDestinationLookupResult(
                "Error",
                message="Enter a report name to investigate.",
            )
        if self.cached_qm_root is None:
            return QmDestinationLookupResult(
                "Error",
                message="Refresh the QM folder cache before lookup.",
            )

        exact_matches = tuple(
            folder_name
            for folder_name in self.qm_folder_names
            if folder_name.casefold() == normalized_report_name
        )
        if len(exact_matches) > 1:
            return QmDestinationLookupResult(
                "Multiple Exact Matches",
                matched_folders=exact_matches,
                message="Multiple exact folder matches found; no folder inspected.",
            )
        if len(exact_matches) == 1:
            return self._inspect_exact_match(
                exact_matches[0],
                report_name.strip(),
            )

        similar_matches = tuple(
            difflib.get_close_matches(
                report_name.strip(),
                self.qm_folder_names,
                n=10,
                cutoff=SIMILAR_MATCH_CUTOFF,
            )
        )
        if similar_matches:
            return QmDestinationLookupResult(
                "Possible Matches",
                similar_matches=similar_matches,
                message="No exact folder match found; similar names are suggestions only.",
            )
        return QmDestinationLookupResult(
            "Not Found",
            message="No exact or similar QM folder matches found.",
        )

    def _inspect_exact_match(
        self,
        matched_folder: str,
        report_name: str,
    ) -> QmDestinationLookupResult:
        assert self.cached_qm_root is not None
        folder_path = Path(self.cached_qm_root) / matched_folder
        try:
            with os.scandir(folder_path) as entries:
                file_names = tuple(
                    entry.name
                    for entry in entries
                    if entry.is_file(follow_symlinks=False)
                )
                existing_files = {name.casefold() for name in file_names}
        except OSError as error:
            return QmDestinationLookupResult(
                "Error",
                matched_folders=(matched_folder,),
                message=f"Unable to inspect matched folder '{folder_path}': {error}",
            )

        report_prefix = report_name.casefold()
        missing: list[str] = []
        expected_pdf = f"{report_name}.pdf"
        if expected_pdf.casefold() not in existing_files:
            missing.append(expected_pdf)

        has_report_docx = any(
            file_name.startswith(report_prefix) and file_name.endswith(".docx")
            for file_name in existing_files
        )
        if not has_report_docx:
            missing.append(f"{report_name}*.docx")

        if not ACCEPTED_ZIP_NAMES.intersection(existing_files):
            missing.append("work.zip or 06_Work.zip")

        missing_files = tuple(missing)
        if missing_files:
            return QmDestinationLookupResult(
                "Backup Incomplete",
                matched_folders=(matched_folder,),
                missing_files=missing_files,
                message="The matched folder is missing required backup files.",
                existing_files=file_names,
            )
        return QmDestinationLookupResult(
            "Already Backed Up",
            matched_folders=(matched_folder,),
            message="All required backup files are present.",
            existing_files=file_names,
        )
