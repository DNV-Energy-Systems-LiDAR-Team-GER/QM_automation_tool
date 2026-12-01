# Architecture

The project uses a small modular Python package:

- `src/main.py` starts the PyQt6 application.
- `src/qm_automation_tool/main_window.py` contains the initial main window.
- `tests/` contains focused pytest coverage.
- `docs/` contains project documentation.

The application may later separate project discovery, validation, packaging,
QM copying, database access, and UI concerns into modules. SQLite is available
for future local configuration or activity data, without requiring a third-party
database package.
