# Architecture

The project uses a small modular Python package:

- `src/main.py` starts the PyQt6 application.
- `src/qm_automation_tool/ui/` contains PyQt6 windows and widgets.
- The project list in `src/qm_automation_tool/ui/main_window.py` supports
  extended multi-selection and updates a text summary whenever selection
  changes. Selection state remains UI-only.
- `src/qm_automation_tool/services/project_discovery.py` scans only the
  immediate child directories of a selected source root using `os.scandir`.
  It caches plain project-name strings so later operations do not perform
  filesystem enumeration.
- `src/qm_automation_tool/services/project_validation.py` validates the three
  required first-level project folders with case-insensitive directory-name
  matching.
- `src/qm_automation_tool/services/report_detection.py` locates `07_Reports`
  with case-insensitive matching and detects PDF/DOCX report filenames within
  it.
- `src/qm_automation_tool/services/report_name.py` determines a report name from
  detected PDF/DOCX basenames, preferring one shared by both formats.
- `src/qm_automation_tool/services/work_zip.py` creates temporary local ZIP
  archives from selected projects' `06_Work` contents. It streams files to the
  archive and preserves relative paths without including the Work folder itself.
- `src/qm_automation_tool/services/qm_destination_lookup.py` caches the names
  from a read-only, first-level scan of the configured QM root. Lookups use
  that cache, find exact case-insensitive folder-name matches, and offer fuzzy
  suggestions (similarity cutoff 0.6) when no exact match exists. The cache is
  refreshed explicitly and invalidated when the configured root changes.
  Only a unique exact-match folder is inspected, and only its direct files are
  checked against the production naming rules below. The investigation
  utility never creates, copies, or modifies QM folders.
- PM validation runs only after structural validation succeeds. It uses a
  separate `PmFolderValidator` service to locate `01_PM` and search recursively
  within it for `.msg` files. Missing MSG files produce a warning; they do not
  convert project structure success into an error.
- `src/qm_automation_tool/services/pm_validation.py` locates the PM folder with
  case-insensitive matching and searches it for `.msg` files.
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

## UI Readability

The UI wraps long labels and result-table cells at word boundaries, while
report names remain on one line. All result columns are interactively resizable:
initial widths adapt to the window, but widths chosen by users are preserved
when the window or results change. Row heights adjust to the available width.
Double-clicking a table cell or QM detail opens its complete text in a
scrollable, read-only dialog. Action buttons retain their natural widths in
horizontal toolbars that wrap on narrower windows.

Each result table has a details panel that follows its single selected row.
It shows the existing investigation reason and a short status-based
recommendation without changing investigation or backup decisions. Clearing
the selection or invalidating the preview clears the panel.

Validation results use the same table and details pattern. Each row represents
an existing validation message; the success, warning, and error counters count
checks rather than projects. Full messages remain available in the details
panel, including when a table summary is shortened. ZIP-worker validation
updates the same presentation without changing validation rules.

Status text keeps its original wording and is also colored for readability:
green for ready or successful states, orange for review states, red for
blocked or error states, and blue for completed states. Colors adapt to the
existing light or dark palette; they do not influence workflow decisions.

Filesystem scan design:

- Project-root scans occur only when the user refreshes or changes the source
  path.
- Each scan is first-level-only and does not inspect project subfolders.
- `ProjectDiscovery.project_folders` is the cached project collection.
- Future search functionality must filter this in-memory cache and must not
  call `os.scandir` or enumerate the project root.
- Future validation must consume the cached project collection and must not
  re-enumerate the project root.
- Project search filters `ProjectDiscovery.project_folders` by partial,
  case-insensitive substring matching. It never invokes discovery or touches
  the filesystem.
- The UI project list is a filtered view of the cache. Selection state is
  maintained separately so filtering and clearing a search do not lose selected
  projects that are still present in the cache.
- Structure validation is triggered only for selected projects. It examines
  each selected project's direct child folders and does not scan project
  subfolders or re-enumerate the project cache.

## Observed Production Data Rules

Historical QM folders contain naming variations, so backup-file checks tolerate
documented variants rather than treating every historical folder as incomplete.
These allowances apply only to filenames within an exact, matched destination;
they do not loosen folder lookup or select a suggested destination.

- DOCX is accepted when its extension is `.docx` and its filename starts with
  the determined report name, using case-insensitive comparison. Historical
  suffixes such as `AhmEsm`, `AhmEsm_BScm`, and `_v2` are accepted.
- PDF matching remains strict: the filename must be exactly
  `<ReportName>.pdf`, ignoring case.
- ZIP matching accepts `work.zip` or `06_Work.zip`, ignoring case.
- All three file checks remain required. Checks inspect direct files in the
  exact matched folder only; similar folder names remain suggestions and are
  never selected automatically.

This tolerance supports known historical naming inconsistencies while keeping
the report identity, destination-folder match, and required file set controlled.

Work ZIP creation is allowed only after the selected project's required folder
structure passes validation. Archives are created locally in the system
temporary directory; this feature does not create, copy, or modify QM data.

## Long Running Operations

Work ZIP creation and its prerequisite project validation run in a background
worker so slow network-drive enumeration, reads, and compression do not block
the PyQt UI thread. ZIP files are written incrementally through `zipfile`;
source file contents are not loaded entirely into memory.

The worker reports the number of completed files as they are added to the
archive and displays an indeterminate activity indicator. A total and
percentage are not reported because determining them in advance would require
an additional traversal of the network folder. While the worker is active, the
Create Work ZIP, Validate Selected, and Refresh controls are disabled, and a
second ZIP request is ignored. These controls are restored when the worker
completes or reports an error.

Production Work folders are expected to range from 400 MB to 4 GB. Long
execution times are acceptable, but the window must remain responsive and
provide visible progress throughout the operation.

Cancellation is deferred: interrupting an active archive write is not exposed
as a user action. A future cancellation feature must stop at safe file
boundaries and remove any partial archive before it can report cancellation.

## ZIP Cache Management

Work ZIPs are temporary local artifacts, not permanent backups. They are stored
in a dedicated `qm_automation_tool_zip_cache` directory in the system Temp
directory. Only regular files named `qm_work_*.zip` in this directory are
eligible for replacement cleanup; unrelated Temp files and older loose ZIPs
are untouched.

The application streams a new archive to a `.part` file, closes it, and
renames it to `.zip` before making it the active ZIP and removing older
application cache ZIPs. A failed replacement leaves the previous active ZIP
intact. Cleanup failures are reported without discarding the new ZIP.

At startup, inactive cache ZIPs and interrupted `.part` files older than seven
days are removed. Active ZIP metadata (path, creation time, and size) is held
for the current session; the active ZIP and current in-progress file are
excluded from stale cleanup. For multiple selected projects, each successful
ZIP replaces the preceding one, so only the last successful ZIP remains active.
Users can open its location from the UI.

## Batch QM Investigation

Validation retains per-project structure and report-name results in memory.
The batch action reuses these snapshots and the existing cached QM folder list,
so users do not need to copy report names into the manual investigation field.
Unvalidated projects and missing or ambiguous report names are blocked. Manual
investigation remains available.

Batch lookup does not rescan source or QM roots. The existing lookup still
inspects the direct files of a uniquely matched QM folder to determine backup
status. Similar or multiple exact matches are suggestions only, and lookup
errors are surfaced without treating them as a missing destination.
Projects sharing a report name reuse one lookup result within the batch.

## QM State Classification

The batch result also displays a separate QM state; existing statuses and
preview decisions remain unchanged. Validation caches the paths of detected
reports, and the existing exact-folder lookup retains its inspected file names.
Classification does not rescan either root or select similar matches.

Detected PDF and DOCX names beginning with the report name are relevant;
names other than the exact base PDF and DOCX are treated as revisions.
The base PDF and an accepted work ZIP are required; a DOCX is required only
when the project contains one. Matching report filenames are compared
case-insensitively and their contents are read in bounded chunks. ZIP content
is not compared. Conflict takes precedence over missing revisions, which take
precedence over a partial backup. A folder without relevant reports or ZIPs
is empty; a valid report without an exact or similar folder is new.

Ambiguous matches, unavailable file information, duplicate matching names,
and read errors are shown as not classified, with an explanation. File
comparisons run during batch investigation and may take time on network
drives. Results reflect the observed files and do not authorize any writes.

## Backup Plan Preview

The preview shows each selected project's report, known destination, decision,
reason, and ZIP availability before any backup is attempted. Already-backed-up
projects are skipped; incomplete or not-found destinations are candidates for
backup; validation failures, ambiguous matches, and investigation errors are
blocked. A cached ZIP is available only for its original source project when
the active archive remains valid. The preview creates no ZIPs or QM folders
and performs no copying or QM modifications. Selection, source, validation,
QM cache, and active ZIP changes invalidate the displayed preview.
ZIP tracking is session-only; untracked archives left from earlier sessions
cannot be associated safely with a project and are treated as ZIP Required.
The preview is a snapshot, not an authorization to write: external filesystem
changes are not monitored, so a future backup operation must recheck its
inputs and destination before making changes.

The execution summary is computed from the same preview results without extra
filesystem access. It counts selected projects, Will Backup, Already Backed Up,
Backup Incomplete, and Blocked. Backup Incomplete is included in Will Backup,
not a separate mutually exclusive decision. Known destinations are counted per
project, even when projects share a folder; ZIP availability counts only
projects marked Will Backup. The summary is cleared whenever the preview is
invalidated and remains read-only.
