from qm_automation_tool.services.report_detection import ReportDetectionService


def test_pdf_report_present(tmp_path):
    project = tmp_path / "Project A"
    reports = project / "07_Reports"
    reports.mkdir(parents=True)
    (reports / "Validation Report.pdf").write_text("test", encoding="utf-8")

    result = ReportDetectionService().detect(project)

    assert result.status == "Success"
    assert result.report_files == ("Validation Report.pdf",)


def test_docx_report_present(tmp_path):
    project = tmp_path / "Project A"
    reports = project / "07_Reports"
    reports.mkdir(parents=True)
    (reports / "Validation Report.DOCX").write_text("test", encoding="utf-8")

    result = ReportDetectionService().detect(project)

    assert result.status == "Success"
    assert result.report_files == ("Validation Report.DOCX",)


def test_multiple_report_files(tmp_path):
    project = tmp_path / "Project A"
    reports = project / "07_Reports"
    reports.mkdir(parents=True)
    (reports / "Validation Report.pdf").write_text("test", encoding="utf-8")
    (reports / "Validation Report.docx").write_text("test", encoding="utf-8")

    result = ReportDetectionService().detect(project)

    assert result.status == "Success"
    assert result.report_files == (
        "Validation Report.docx",
        "Validation Report.pdf",
    )


def test_empty_reports_folder(tmp_path):
    project = tmp_path / "Project A"
    (project / "07_Reports").mkdir(parents=True)

    result = ReportDetectionService().detect(project)

    assert result.status == "Warning"
    assert result.report_files == ()


def test_missing_reports_folder(tmp_path):
    project = tmp_path / "Project A"
    project.mkdir()

    result = ReportDetectionService().detect(project)

    assert result.status == "Error"
    assert result.report_files == ()


def test_reports_folder_matching_is_case_insensitive(tmp_path):
    project = tmp_path / "Project A"
    reports = project / "07_rEPORTS"
    reports.mkdir(parents=True)
    (reports / "Validation.pdf").write_text("test", encoding="utf-8")

    result = ReportDetectionService().detect(project)

    assert result.status == "Success"
    assert result.report_files == ("Validation.pdf",)
