from qm_automation_tool.services.report_name import ReportNameService


def test_prefers_shared_pdf_and_docx_basename():
    result = ReportNameService().determine(
        ("10496940-A-79-A.pdf", "10496940-A-79-A.docx")
    )

    assert result.status == "Success"
    assert result.report_name == "10496940-A-79-A"
    assert result.candidates == ("10496940-A-79-A",)


def test_pdf_report_name_determined():
    result = ReportNameService().determine(("10496940-A-79-A.PDF",))

    assert result.status == "Success"
    assert result.report_name == "10496940-A-79-A"


def test_docx_report_name_determined():
    result = ReportNameService().determine(("10496940-A-79-A.docx",))

    assert result.status == "Success"
    assert result.report_name == "10496940-A-79-A"


def test_multiple_candidate_names():
    result = ReportNameService().determine(
        ("Report-A.pdf", "Report-B.docx")
    )

    assert result.status == "Warning"
    assert result.report_name is None
    assert result.candidates == ("Report-A", "Report-B")


def test_no_report_name_for_empty_list():
    result = ReportNameService().determine(())

    assert result.status == "Warning"
    assert result.report_name is None
    assert result.candidates == ()


def test_multiple_shared_basenames_are_ambiguous():
    result = ReportNameService().determine(
        ("Report-A.pdf", "Report-A.docx", "Report-B.pdf", "Report-B.docx")
    )

    assert result.status == "Warning"
    assert result.report_name is None
    assert result.candidates == ("Report-A", "Report-B")
