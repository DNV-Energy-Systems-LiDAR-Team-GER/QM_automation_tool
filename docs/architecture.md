# Architecture

The project uses a small modular Python package:

- `src/main.py` starts the PyQt6 application.
- `src/qm_automation_tool/ui/` contains PyQt6 windows and widgets.
- The project list in `src/qm_automation_tool/ui/main_window.py` supports
  extended multi-selection and updates a text summary whenever selection
  changes. Selection state remains UI-only.
- `src/qm_automation_tool/services/project_discovery.py` scans only the
  immediate child directories of a selected source root and caches that list.
- `src/qm_automation_tool/services/` will later coordinate discovery, validation,
  packaging, copying, and status reporting.
- `src/qm_automation_tool/models/` will hold project and result domain types.
- `src/qm_automation_tool/storage/` will contain local SQLite persistence.
- `tests/` contains focused pytest coverage.
- `docs/` contains project documentation.

These boundaries keep filesystem, backup, and UI concerns separate while
preserving a compact package layout. SQLite remains standard-library-based
through Python's `sqlite3` module; no database implementation is included in
the skeleton.
