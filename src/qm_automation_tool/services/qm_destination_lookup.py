import os
from dataclasses import dataclass
from pathlib import Path


DEFAULT_QM_ROOT = r"J:\_Daten_zu_erstellten_GLGH-Dokumenten_"


@dataclass(frozen=True)
class QmDestinationLookupResult:
    status: str
    matches: tuple[str, ...]
    message: str


class QmDestinationLookupService:
    def lookup(
        self,
        qm_root: str | Path,
        report_name: str,
    ) -> QmDestinationLookupResult:
        normalized_report_name = report_name.strip().casefold()
        if not normalized_report_name:
            return QmDestinationLookupResult(
                "Error",
                (),
                "Enter a report name to investigate.",
            )

        root = Path(qm_root).expanduser()
        try:
            with os.scandir(root) as entries:
                matches = tuple(
                    sorted(
                        (
                            entry.name
                            for entry in entries
                            if entry.is_dir(follow_symlinks=False)
                            and entry.name.casefold() == normalized_report_name
                        ),
                        key=str.casefold,
                    )
                )
        except (FileNotFoundError, NotADirectoryError, PermissionError, OSError):
            return QmDestinationLookupResult(
                "Error",
                (),
                f"Unable to scan QM root: {root}",
            )

        if not matches:
            return QmDestinationLookupResult(
                "No matches",
                (),
                f"No exact folder match found for '{report_name}'.",
            )
        if len(matches) > 1:
            return QmDestinationLookupResult(
                "Multiple matches",
                matches,
                f"Found {len(matches)} exact folder matches.",
            )
        return QmDestinationLookupResult(
            "Exact match",
            matches,
            f"Exact folder match found: {matches[0]}",
        )
