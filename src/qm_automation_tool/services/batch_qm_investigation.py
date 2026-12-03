import os
import zipfile
from dataclasses import dataclass
from pathlib import Path

from qm_automation_tool.services.project_validation import ProjectValidationResult
from qm_automation_tool.services.qm_destination_lookup import (
    QmDestinationLookupResult,
    QmDestinationLookupService,
)
from qm_automation_tool.services.report_name import ReportNameResult
from qm_automation_tool.services.qm_state import classify_qm_state
from qm_automation_tool.services.work_zip import WorkZipResult


@dataclass(frozen=True)
class ProjectValidationSnapshot:
    structure: ProjectValidationResult
    report_name: ReportNameResult | None
    report_paths: tuple[Path, ...] | None = None


@dataclass(frozen=True)
class BatchInvestigationResult:
    project_name: str
    report_name: str | None
    status: str
    destination: str | None
    decision: str
    reason: str
    zip_status: str
    qm_state: str | None = None
    qm_state_reason: str = ""


def investigate_selected_projects(
    project_names: set[str],
    source_root: Path,
    validations: dict[str, ProjectValidationSnapshot],
    lookup_service: QmDestinationLookupService,
    active_zip: WorkZipResult | None,
) -> list[BatchInvestigationResult]:
    zip_valid = False
    zip_error = None
    if active_zip is not None:
        try:
            if active_zip.zip_path.stat().st_size == active_zip.size_bytes:
                with zipfile.ZipFile(active_zip.zip_path):
                    zip_valid = True
        except FileNotFoundError:
            pass
        except zipfile.BadZipFile:
            pass
        except OSError as error:
            zip_error = str(error)
    results: list[BatchInvestigationResult] = []
    lookups: dict[str, QmDestinationLookupResult] = {}
    for project_name in sorted(project_names, key=str.casefold):
        project_path = os.path.normcase(os.path.abspath(source_root / project_name))
        zip_for_project = active_zip is not None and project_path == os.path.normcase(
            os.path.abspath(active_zip.source_project_path)
        )
        zip_available = zip_valid and zip_for_project
        zip_status = "ZIP Available" if zip_available else "ZIP Required"
        if zip_for_project and zip_error:
            zip_status += f" (unable to inspect cache: {zip_error})"
        validation = validations.get(project_name)
        report_name = (
            validation.report_name.report_name
            if validation is not None and validation.report_name is not None
            else None
        )
        status = "Validation Failed"
        destination = None
        decision = "Blocked"
        lookup = None
        if validation is None:
            reason = "Project has not been validated; validate it first."
        elif validation.structure.status != "Success":
            reason = "Missing required folders: " + ", ".join(
                validation.structure.missing_folders
            )
        elif report_name is None:
            if validation.report_name and validation.report_name.candidates:
                reason = "Ambiguous report names: " + ", ".join(
                    validation.report_name.candidates
                )
            else:
                reason = "No report name could be determined."
        else:
            report_key = report_name.casefold()
            if report_key not in lookups:
                lookups[report_key] = lookup_service.lookup(report_name)
            lookup = lookups[report_key]
            status = lookup.status
            reason = lookup.message
            if lookup.matched_folder is not None and lookup_service.cached_qm_root:
                destination = str(
                    Path(lookup_service.cached_qm_root) / lookup.matched_folder
                )
            if status in ("Not Found", "Backup Incomplete"):
                decision = "Will Backup"
                if lookup.missing_files:
                    reason += " Missing: " + ", ".join(lookup.missing_files)
            elif status == "Already Backed Up":
                decision = "Skip"
            elif status in ("Possible Matches", "Multiple Exact Matches"):
                status = "Possible Matches"
                candidates = lookup.similar_matches or lookup.matched_folders
                reason += " Candidates: " + ", ".join(candidates)
            else:
                status = "Investigation Error"

        qm_state, qm_state_reason = classify_qm_state(
            status, report_name, validation.report_paths if validation else None,
            lookup, Path(destination) if destination else None,
        )
        results.append(
            BatchInvestigationResult(
                project_name,
                report_name,
                status,
                destination,
                decision,
                reason,
                zip_status,
                qm_state,
                qm_state_reason,
            )
        )
    return results
