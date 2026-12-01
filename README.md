# QM Automation Tool

Internal desktop application for validating completed validation projects, creating backup packages, and uploading them to the QM server.

## Architecture

The application is implemented in Python with a PyQt6 desktop interface.
SQLite is used for local application data, and pytest provides automated tests.

The initial skeleton is organized as follows:

- `src/main.py` - application entry point
- `src/qm_automation_tool/ui/` - PyQt6 windows and widgets
- `src/qm_automation_tool/services/` - application workflow orchestration
- `src/qm_automation_tool/models/` - project and result domain types
- `src/qm_automation_tool/storage/` - local SQLite persistence
- `tests/` - pytest test suite
- `docs/` - architecture and project documentation

Install dependencies with `python -m pip install -r requirements.txt`, then
start the application with `python src/main.py`.
