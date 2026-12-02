from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ReportNameResult:
    status: str
    report_name: str | None
    candidates: tuple[str, ...]


class ReportNameService:
    def determine(self, report_files: tuple[str, ...] | list[str]) -> ReportNameResult:
        pdf_names: dict[str, str] = {}
        docx_names: dict[str, str] = {}

        for report_file in report_files:
            path = Path(report_file)
            suffix = path.suffix.casefold()
            stem = path.stem
            if suffix == ".pdf":
                pdf_names.setdefault(stem.casefold(), stem)
            elif suffix == ".docx":
                docx_names.setdefault(stem.casefold(), stem)

        shared_keys = set(pdf_names).intersection(docx_names)
        if shared_keys:
            candidates = tuple(
                sorted(
                    (pdf_names[key] for key in shared_keys),
                    key=str.casefold,
                )
            )
            if len(candidates) == 1:
                return ReportNameResult("Success", candidates[0], candidates)
            return ReportNameResult("Warning", None, candidates)

        all_names = {
            key: names
            for names in (pdf_names, docx_names)
            for key, names in names.items()
        }
        candidates = tuple(
            sorted(all_names.values(), key=str.casefold)
        )
        if len(candidates) == 1:
            return ReportNameResult("Success", candidates[0], candidates)
        if candidates:
            return ReportNameResult("Warning", None, candidates)
        return ReportNameResult("Warning", None, ())
