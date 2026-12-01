# Architecture

The project uses a small modular Python package:

- `src/main.py` starts the PyQt6 application.
- `src/qm_automation_tool/ui/` contains PyQt6 windows and widgets.
- `src/qm_automation_tool/services/` will coordinate discovery, validation,
  packaging, copying, and status reporting.
- `src/qm_automation_tool/models/` will hold project and result domain types.
- `src/qm_automation_tool/storage/` will contain local SQLite persistence.
- `tests/` contains focused pytest coverage.
- `docs/` contains project documentation.

These boundaries keep filesystem, backup, and UI concerns separate while
preserving a compact package layout. SQLite remains standard-library-based
through Python's `sqlite3` module; no database implementation is included in
the skeleton.
