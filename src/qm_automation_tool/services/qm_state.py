from pathlib import Path

from qm_automation_tool.services.qm_destination_lookup import (
    ACCEPTED_ZIP_NAMES,
    QmDestinationLookupResult,
)


def _same_contents(source: Path, destination: Path) -> bool:
    with source.open("rb") as left, destination.open("rb") as right:
        while True:
            left_chunk = left.read(1024 * 1024)
            right_chunk = right.read(1024 * 1024)
            if left_chunk != right_chunk:
                return False
            if not left_chunk:
                return True


def classify_qm_state(
    status: str,
    report_name: str | None,
    report_paths: tuple[Path, ...] | None,
    lookup: QmDestinationLookupResult | None,
    destination: Path | None,
) -> tuple[str | None, str]:
    if status == "Validation Failed":
        return "INVALID_PROJECT", "Validation failed or required report information is unavailable."
    if status == "Not Found":
        return "NEW_REPORT", "No exact or similar QM folder was found."
    if status not in ("Already Backed Up", "Backup Incomplete"):
        reason = lookup.message if lookup is not None else "QM investigation is unavailable."
        return None, reason
    if not report_name or report_paths is None or lookup is None or lookup.existing_files is None or destination is None:
        return None, "The report or QM file information needed for classification is unavailable."

    prefix = report_name.casefold()
    source_files: dict[str, Path] = {}
    for path in report_paths:
        name = path.name.casefold()
        if not name.startswith(prefix) or path.suffix.casefold() not in (".pdf", ".docx"):
            continue
        if name in source_files:
            return None, f"Multiple source reports have the same name: {path.name}"
        source_files[name] = path
    if not source_files:
        return None, "No detected project reports match the report name."

    qm_files: dict[str, str] = {}
    for file_name in lookup.existing_files:
        name = file_name.casefold()
        is_report = name.startswith(prefix) and Path(name).suffix in (".pdf", ".docx")
        if is_report and name in qm_files:
            return None, f"Multiple QM files have the same name: {file_name}"
        qm_files[name] = file_name

    base_pdf = f"{prefix}.pdf"
    base_docx = f"{prefix}.docx"
    relevant = {
        name for name in qm_files
        if name.startswith(prefix) and Path(name).suffix in (".pdf", ".docx")
    }
    zip_present = bool(ACCEPTED_ZIP_NAMES.intersection(qm_files))
    if not relevant and not zip_present:
        return "EMPTY_QM_FOLDER", "The QM folder contains no relevant report files or work ZIP."

    for name, source in source_files.items():
        if name not in qm_files:
            continue
        try:
            if not _same_contents(source, destination / qm_files[name]):
                return "CONFLICT", f"Matching report files differ: {source.name}"
        except OSError as error:
            return None, f"Unable to compare report '{source.name}': {error}"

    revisions = {
        name for name in source_files if name not in (base_pdf, base_docx)
    }
    missing_revisions = sorted(revisions.difference(qm_files))
    if base_pdf in qm_files and missing_revisions:
        names = ", ".join(source_files[name].name for name in missing_revisions)
        return "MISSING_REVISIONS", f"Detected report revisions are missing from QM: {names}"

    missing = []
    if base_pdf not in qm_files:
        missing.append(f"{report_name}.pdf")
    if any(name.endswith(".docx") for name in source_files) and not any(
        name.endswith(".docx") for name in relevant
    ):
        missing.append("report DOCX")
    if not zip_present:
        missing.append("work ZIP")
    if missing or missing_revisions:
        missing.extend(source_files[name].name for name in missing_revisions)
        return "PARTIAL_BACKUP", "Missing: " + ", ".join(missing)
    return "COMPLETE_BACKUP", "All required files and detected revisions are present."
