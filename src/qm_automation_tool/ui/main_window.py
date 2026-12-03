from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtCore import (
    QEvent,
    QObject,
    Qt,
    QThread,
    QTimer,
    QUrl,
    pyqtSignal,
    pyqtSlot,
)
from PyQt6.QtGui import QColor, QCloseEvent, QDesktopServices, QMouseEvent, QPalette
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QGroupBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QProgressBar,
    QPlainTextEdit,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from qm_automation_tool.services.project_discovery import ProjectDiscovery
from qm_automation_tool.services.project_validation import (
    ProjectStructureValidator,
    ProjectValidationResult,
)
from qm_automation_tool.services.pm_validation import PmFolderValidator
from qm_automation_tool.services.report_detection import ReportDetectionService
from qm_automation_tool.services.report_name import ReportNameResult, ReportNameService
from qm_automation_tool.services.batch_qm_investigation import (
    BatchInvestigationResult,
    ProjectValidationSnapshot,
    investigate_selected_projects,
)
from qm_automation_tool.services.qm_destination_lookup import (
    DEFAULT_QM_ROOT,
    QmDestinationLookupService,
)
from qm_automation_tool.services.work_zip import (
    WorkZipCreationError,
    WorkZipResult,
    WorkZipService,
)
from qm_automation_tool.ui.layout_helpers import FlowLayout, WordWrapDelegate

_STATUS_COLORS = {
    "Success": ("#176b38", "#6fdc97"),
    "Will Backup": ("#176b38", "#6fdc97"),
    "ZIP Available": ("#176b38", "#6fdc97"),
    "Backup Incomplete": ("#975000", "#ffca70"),
    "Warning": ("#975000", "#ffca70"),
    "Not Found": ("#975000", "#ffca70"),
    "Possible Matches": ("#975000", "#ffca70"),
    "Multiple Exact Matches": ("#975000", "#ffca70"),
    "ZIP Required": ("#975000", "#ffca70"),
    "Validation Failed": ("#a01824", "#ff8383"),
    "Investigation Error": ("#a01824", "#ff8383"),
    "Error": ("#a01824", "#ff8383"),
    "Blocked": ("#a01824", "#ff8383"),
    "Already Backed Up": ("#125a9c", "#8dc8ff"),
    "Skip": ("#125a9c", "#8dc8ff"),
}


def _status_color(widget: QWidget, status: str) -> QColor | None:
    key = "ZIP Required" if status.startswith("ZIP Required") else status
    pair = _STATUS_COLORS.get(key)
    if pair is None:
        return None
    dark = widget.palette().color(QPalette.ColorRole.Base).lightness() < 128
    return QColor(pair[1] if dark else pair[0])


@dataclass(frozen=True)
class _ValidationDisplayRow:
    project: str
    check: str
    status: str
    summary: str

    @property
    def details(self) -> str:
        return f"{self.status}: {self.project} - {self.summary}"


class _StatusCountLabel(QLabel):
    def __init__(self, status: str) -> None:
        super().__init__(f"{status}: 0")
        self._status = status
        self._update_color()

    def _update_color(self) -> None:
        color = _status_color(self, self._status)
        if color is not None:
            palette = self.palette()
            palette.setColor(QPalette.ColorRole.WindowText, color)
            self.setPalette(palette)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "_status"):
            color = _status_color(self, self._status)
            if color is not None and self.palette().color(QPalette.ColorRole.WindowText) != color:
                self._update_color()


class _DetailLabel(QLabel):
    double_clicked = pyqtSignal()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        self.double_clicked.emit()
        super().mouseDoubleClickEvent(event)


class _DetailsPanel(QGroupBox):
    def __init__(self, title: str, fields: list[str]) -> None:
        super().__init__(title)
        layout = QVBoxLayout(self)
        self.placeholder = QLabel("Select a row to see details.")
        layout.addWidget(self.placeholder)
        self.fields: dict[str, QLabel] = {}
        for field in fields:
            label = QLabel()
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            label.hide()
            layout.addWidget(label)
            self.fields[field] = label

    def set_values(self, values: dict[str, str] | None) -> None:
        self.placeholder.setVisible(values is None)
        if values is None:
            for label in self.fields.values():
                label.clear()
                label.hide()
            return
        for field, label in self.fields.items():
            separator = " " if field == "Why?" else ": "
            label.setText(f"{field}{separator}{values[field]}")
            label.show()


class _ResultDetailsPanel(_DetailsPanel):
    def __init__(self, *, backup_plan: bool) -> None:
        fields = ["Project Name", "Report Name"]
        fields += ["Destination", "Decision", "ZIP Status"] if backup_plan else ["QM Status"]
        fields += ["QM State", "QM State Explanation", "Why?", "Recommended Action"]
        super().__init__("Why? Selected Project Details", fields)

    def set_result(self, result: BatchInvestigationResult | None) -> None:
        if result is None:
            self.set_values(None)
            return
        values = {
            "Project Name": result.project_name,
            "Report Name": result.report_name or "None",
            "QM Status": result.status,
            "Destination": result.destination or "Unknown",
            "Decision": result.decision,
            "ZIP Status": result.zip_status,
            "QM State": result.qm_state or "Not classified",
            "QM State Explanation": result.qm_state_reason,
            "Why?": result.reason,
            "Recommended Action": {
                "NEW_REPORT": "Review the new report for backup.",
                "EMPTY_QM_FOLDER": "Review the empty QM folder.",
                "COMPLETE_BACKUP": "No backup needed.",
                "PARTIAL_BACKUP": "Review missing files.",
                "MISSING_REVISIONS": "Review missing report revisions.",
                "CONFLICT": "Review differing report files.",
                "INVALID_PROJECT": "Correct validation issues.",
            }.get(result.qm_state or "", (
                "Review investigation details before proceeding."
                if result.qm_state_reason else {
                "Validation Failed": "Correct validation issues.",
                "Already Backed Up": "No backup needed.",
                "Backup Incomplete": "Review missing files.",
                "Not Found": "Ready for backup.",
                "Possible Matches": "Review suggested matches.",
                "Investigation Error": (
                    "Review the investigation details; refresh the QM cache if needed."
                ),
                }.get(result.status, "Review the investigation details.")
            )),
        }
        self.set_values(values)


class _ValidationDetailsPanel(_DetailsPanel):
    def __init__(self) -> None:
        super().__init__(
            "Validation Details",
            ["Project", "Validation Check", "Result", "Details", "Recommended Action"],
        )

    def set_result(self, result: _ValidationDisplayRow | None) -> None:
        if result is None:
            self.set_values(None)
            return
        self.set_values({
            "Project": result.project,
            "Validation Check": result.check,
            "Result": result.status,
            "Details": result.details,
            "Recommended Action": {
                "Success": "No action needed.",
                "Warning": "Review the validation details.",
                "Error": "Correct the validation issues.",
            }[result.status],
        })


def _validate_projects(
    project_names: list[str],
    source_root: Path,
    validator: ProjectStructureValidator,
    pm_validator: PmFolderValidator,
    report_detector: ReportDetectionService,
    report_name_service: ReportNameService,
) -> tuple[list[ProjectValidationResult], list[_ValidationDisplayRow], dict[str, ProjectValidationSnapshot]]:
    results = []
    for project_name in sorted(project_names, key=str.casefold):
        project_path = source_root / project_name
        results.append(validator.validate(project_path))

    rows = []
    snapshots = {}
    for result in results:
        project_path = source_root / result.project_name
        report_result = report_detector.detect(project_path)
        name_result: ReportNameResult | None = None

        if result.status == "Success":
            pm_result = pm_validator.validate(project_path)
            if pm_result.status == "Success":
                rows.append(_ValidationDisplayRow(
                    result.project_name, "MSG File", "Success",
                    f"MSG file found ({pm_result.msg_count})",
                ))
            else:
                rows.append(_ValidationDisplayRow(
                    result.project_name, "MSG File", "Warning", "No MSG file found",
                ))
        else:
            missing = ", ".join(result.missing_folders)
            rows.append(_ValidationDisplayRow(
                result.project_name, "Project Structure", "Error", f"missing {missing}",
            ))

        if report_result.status == "Success":
            report_names = ", ".join(report_result.report_files)
            rows.append(_ValidationDisplayRow(
                result.project_name, "Report Files", "Success",
                f"Report files found: {report_names}",
            ))
            name_result = report_name_service.determine(
                report_result.report_files
            )
            if name_result.status == "Success":
                rows.append(_ValidationDisplayRow(
                    result.project_name, "Report Name", "Success",
                    f"Report name determined: {name_result.report_name}",
                ))
            else:
                candidate_names = ", ".join(name_result.candidates)
                rows.append(_ValidationDisplayRow(
                    result.project_name, "Report Name", "Warning",
                    f"Multiple candidate names found: {candidate_names}",
                ))
        elif report_result.status == "Warning":
            rows.append(_ValidationDisplayRow(
                result.project_name, "Report Files", "Warning",
                "No PDF or DOCX report files found",
            ))
            rows.append(_ValidationDisplayRow(
                result.project_name, "Report Name", "Warning",
                "No report name could be determined",
            ))
        else:
            rows.append(_ValidationDisplayRow(
                result.project_name, "Report Files", "Error", "Reports folder missing",
            ))

        snapshots[result.project_name] = ProjectValidationSnapshot(
            result, name_result, report_result.report_paths
        )
    return results, rows, snapshots


class WorkZipWorker(QObject):
    progress = pyqtSignal(str, int)
    validation_completed = pyqtSignal(object, object)
    zip_created = pyqtSignal(object)
    completed = pyqtSignal(str)
    failed = pyqtSignal(str)
    finished = pyqtSignal()

    def __init__(
        self,
        project_names: list[str],
        source_root: Path,
        validator: ProjectStructureValidator,
        pm_validator: PmFolderValidator,
        report_detector: ReportDetectionService,
        report_name_service: ReportNameService,
        zip_service: WorkZipService,
    ) -> None:
        super().__init__()
        self.project_names = project_names
        self.source_root = source_root
        self.validator = validator
        self.pm_validator = pm_validator
        self.report_detector = report_detector
        self.report_name_service = report_name_service
        self.zip_service = zip_service

    @pyqtSlot()
    def run(self) -> None:
        try:
            validation_results, validation_rows, snapshots = _validate_projects(
                self.project_names,
                self.source_root,
                self.validator,
                self.pm_validator,
                self.report_detector,
                self.report_name_service,
            )
            self.validation_completed.emit(validation_rows, snapshots)
            messages: list[str] = []
            created_count = 0

            if not validation_results:
                messages.append("No ZIP packages created.")

            for validation_result in validation_results:
                if validation_result.status != "Success":
                    messages.append(
                        f"ZIP not created for {validation_result.project_name}: "
                        "project structure validation failed."
                    )
                    continue

                project_path = self.source_root / validation_result.project_name
                try:
                    zip_result = self.zip_service.create(
                        project_path,
                        progress_callback=lambda processed, name=validation_result.project_name: (
                            self.progress.emit(name, processed)
                        ),
                    )
                except WorkZipCreationError as error:
                    messages.append(
                        f"ZIP creation failed for "
                        f"{validation_result.project_name}: {error}"
                    )
                    continue

                self.zip_created.emit(zip_result)
                created_count += 1
                messages.append(
                    f"ZIP created successfully: {zip_result.project_name}"
                )
                messages.extend(zip_result.cleanup_warnings)

            if created_count > 1:
                messages.append("Only the last successful ZIP remains active.")
            self.completed.emit("\n".join(messages))
        except Exception as error:
            self.failed.emit(f"ZIP creation failed: {error}")
        finally:
            self.finished.emit()


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("QM Automation Tool")
        self.resize(900, 750)

        self.discovery = ProjectDiscovery()
        self.validator = ProjectStructureValidator()
        self.pm_validator = PmFolderValidator()
        self.report_detector = ReportDetectionService()
        self.report_name_service = ReportNameService()
        self.qm_destination_lookup = QmDestinationLookupService()
        self.work_zip_service = WorkZipService()
        self.selected_project_names: set[str] = set()
        self.validation_snapshots: dict[str, ProjectValidationSnapshot] = {}
        self._source_generation = 0
        self._zip_validation_generation = 0
        self._zip_operation_active = False
        self._zip_thread: QThread | None = None
        self._zip_worker: WorkZipWorker | None = None

        content_widget = QWidget()
        layout = QVBoxLayout(content_widget)

        source_group = QGroupBox("Source Project Validation")
        source_layout = QVBoxLayout(source_group)
        source_layout.addWidget(QLabel("Source project root"))
        self.source_path_edit = QLineEdit()
        source_layout.addWidget(self.source_path_edit)

        self.browse_button = QPushButton("Browse")
        self.refresh_button = QPushButton("Refresh")
        self.validate_button = QPushButton("Validate Selected")
        self.create_work_zip_button = QPushButton("Create Work ZIP")
        source_actions_layout = FlowLayout()
        source_actions_layout.addWidget(self.browse_button)
        source_actions_layout.addWidget(self.refresh_button)
        source_actions_layout.addWidget(self.validate_button)
        source_actions_layout.addWidget(self.create_work_zip_button)
        source_layout.addLayout(source_actions_layout)

        source_layout.addWidget(QLabel("Search projects"))
        self.search_field = QLineEdit()
        self.search_field.setPlaceholderText("Search by project number or name")
        source_layout.addWidget(self.search_field)

        source_layout.addWidget(QLabel("Discovered projects"))
        self.project_list = QListWidget()
        self.project_list.setSelectionMode(
            QListWidget.SelectionMode.ExtendedSelection
        )
        source_layout.addWidget(self.project_list)

        self.selection_label = QLabel("Selected projects: 0")
        source_layout.addWidget(self.selection_label)
        self.selected_names_label = QLabel("No projects selected.")
        source_layout.addWidget(self.selected_names_label)
        self.status_label = QLabel("Select a source project root.")
        source_layout.addWidget(self.status_label)
        source_layout.addWidget(QLabel("Validation results"))
        validation_counts_layout = QHBoxLayout()
        self.validation_counts = {
            status: _StatusCountLabel(status) for status in ("Success", "Warning", "Error")
        }
        for label in self.validation_counts.values():
            validation_counts_layout.addWidget(label)
        validation_counts_layout.addStretch()
        source_layout.addLayout(validation_counts_layout)
        self.validation_empty_label = QLabel("No projects validated.")
        source_layout.addWidget(self.validation_empty_label)
        self.validation_table = QTableWidget(0, 4)
        self.validation_table.setHorizontalHeaderLabels(
            ["Project", "Validation Check", "Result", "Short Summary"]
        )
        self.validation_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        source_layout.addWidget(self.validation_table)
        self.validation_details_panel = _ValidationDetailsPanel()
        source_layout.addWidget(self.validation_details_panel)
        source_layout.addWidget(QLabel("Work ZIP results"))
        self.work_zip_results_label = QLabel("No ZIP packages created.")
        self.work_zip_results_label.setWordWrap(True)
        source_layout.addWidget(self.work_zip_results_label)
        self.active_zip_label = QLabel("Active ZIP: None")
        self.active_zip_label.setWordWrap(True)
        source_layout.addWidget(self.active_zip_label)
        self.open_zip_location_button = QPushButton("Open ZIP Location")
        self.open_zip_location_button.setEnabled(False)
        source_layout.addWidget(self.open_zip_location_button)
        self.work_zip_progress = QProgressBar()
        self.work_zip_progress.setRange(0, 0)
        self.work_zip_progress.hide()
        source_layout.addWidget(self.work_zip_progress)
        layout.addWidget(source_group)

        qm_group = QGroupBox("QM Destination Investigation")
        qm_layout = QVBoxLayout(qm_group)
        qm_layout.addWidget(QLabel("QM server root"))
        qm_root_layout = QHBoxLayout()
        self.qm_root_edit = QLineEdit(DEFAULT_QM_ROOT)
        self.qm_root_browse_button = QPushButton("Browse")
        qm_root_layout.addWidget(self.qm_root_edit)
        qm_root_layout.addWidget(self.qm_root_browse_button)
        qm_layout.addLayout(qm_root_layout)
        self.qm_cache_refresh_button = QPushButton("Refresh QM Folder Cache")
        self.qm_cache_status_label = QLabel("QM folder cache has not been loaded.")

        qm_layout.addWidget(QLabel("Report name to investigate"))
        self.qm_report_name_edit = QLineEdit()
        self.qm_report_name_edit.setPlaceholderText("Enter an exact report name")
        qm_layout.addWidget(self.qm_report_name_edit)
        self.qm_lookup_button = QPushButton("Investigate QM Destination")
        self.batch_qm_button = QPushButton("Investigate Selected Projects in QM")
        qm_actions_layout = FlowLayout()
        qm_actions_layout.addWidget(self.qm_cache_refresh_button)
        qm_actions_layout.addWidget(self.qm_lookup_button)
        qm_actions_layout.addWidget(self.batch_qm_button)
        qm_layout.addLayout(qm_actions_layout)
        qm_layout.addWidget(self.qm_cache_status_label)
        qm_layout.addWidget(QLabel("QM investigation results"))
        self.qm_status_label = QLabel("QM Status: Not investigated")
        self.qm_matched_folder_label = _DetailLabel("Matched Folder: None")
        self.qm_missing_files_label = _DetailLabel("Missing Files: None")
        self.qm_similar_matches_label = _DetailLabel("Similar Matches: None")
        qm_layout.addWidget(self.qm_status_label)
        qm_layout.addWidget(self.qm_matched_folder_label)
        qm_layout.addWidget(self.qm_missing_files_label)
        qm_layout.addWidget(self.qm_similar_matches_label)
        self.batch_qm_status_label = QLabel("No batch investigation performed.")
        qm_layout.addWidget(self.batch_qm_status_label)
        self.batch_qm_table = QTableWidget(0, 4)
        self.batch_qm_table.setHorizontalHeaderLabels(
            ["Project Name", "Report Name", "QM Status", "QM State"]
        )
        self.batch_qm_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        qm_layout.addWidget(self.batch_qm_table)
        self.batch_details_panel = _ResultDetailsPanel(backup_plan=False)
        qm_layout.addWidget(self.batch_details_panel)
        layout.addWidget(qm_group)

        preview_group = QGroupBox("Backup Plan Preview")
        preview_layout = QVBoxLayout(preview_group)
        self.backup_summary_label = QLabel(
            "No backup summary. Investigate selected projects first."
        )
        self.backup_summary_label.setWordWrap(True)
        preview_layout.addWidget(self.backup_summary_label)
        self.backup_plan_table = QTableWidget(0, 6)
        self.backup_plan_table.setHorizontalHeaderLabels(
            ["Project Name", "Report Name", "Destination", "Decision", "Reason", "ZIP"]
        )
        self.backup_plan_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        preview_layout.addWidget(self.backup_plan_table)
        self.backup_details_panel = _ResultDetailsPanel(backup_plan=True)
        preview_layout.addWidget(self.backup_details_panel)
        layout.addWidget(preview_group)

        self._configure_result_tables()
        for label in content_widget.findChildren(QLabel):
            label.setWordWrap(True)
        buttons = content_widget.findChildren(QPushButton)
        button_height = max(button.sizeHint().height() for button in buttons)
        for button in buttons:
            button.setMinimumWidth(90)
            button.setFixedHeight(button_height)
            button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        for label in (
            self.qm_matched_folder_label,
            self.qm_missing_files_label,
            self.qm_similar_matches_label,
        ):
            label.setToolTip("Double-click to view full details.")
            label.double_clicked.connect(
                lambda detail=label: self._show_details("QM investigation details", detail.text())
            )

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setWidget(content_widget)
        self.setCentralWidget(scroll_area)

        self.browse_button.clicked.connect(self.browse_source_folder)
        self.refresh_button.clicked.connect(self.refresh_project_folders)
        self.qm_root_browse_button.clicked.connect(self.browse_qm_root)
        self.qm_cache_refresh_button.clicked.connect(self.refresh_qm_folder_cache)
        self.qm_lookup_button.clicked.connect(self.investigate_qm_destination)
        self.batch_qm_button.clicked.connect(self.investigate_selected_in_qm)
        self.qm_root_edit.textChanged.connect(self.invalidate_qm_folder_cache)
        self.validate_button.clicked.connect(self.validate_selected_projects)
        self.create_work_zip_button.clicked.connect(
            self.create_work_zips_for_selected
        )
        self.open_zip_location_button.clicked.connect(self.open_zip_location)
        self.source_path_edit.editingFinished.connect(self.refresh_project_folders)
        self.source_path_edit.textChanged.connect(self.invalidate_source_validation)
        self.search_field.textChanged.connect(self.filter_project_folders)
        self.project_list.itemSelectionChanged.connect(
            self.update_selection_summary
        )
        cleanup_warnings = self.work_zip_service.cleanup_stale()
        if cleanup_warnings:
            self.work_zip_results_label.setText("\n".join(cleanup_warnings))

    def browse_source_folder(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self,
            "Select Source Project Root",
            self.source_path_edit.text(),
        )
        if selected:
            self.source_path_edit.setText(selected)
            self.refresh_project_folders()

    def browse_qm_root(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self,
            "Select QM Server Root",
            self.qm_root_edit.text(),
        )
        if selected:
            self.qm_root_edit.setText(selected)

    def invalidate_qm_folder_cache(self) -> None:
        self.clear_batch_preview()
        self.qm_destination_lookup.invalidate_cache()
        self.qm_cache_status_label.setText(
            "QM root changed; refresh the folder cache."
        )

    def refresh_qm_folder_cache(self):
        self.clear_batch_preview()
        result = self.qm_destination_lookup.scan_root(
            self.qm_root_edit.text().strip()
        )
        self.qm_cache_status_label.setText(result.message)
        return result

    def clear_batch_preview(self) -> None:
        self.batch_qm_table.setRowCount(0)
        self.backup_plan_table.setRowCount(0)
        self.batch_details_panel.set_result(None)
        self.backup_details_panel.set_result(None)
        self.batch_qm_status_label.setText("Batch investigation not current.")
        self.backup_summary_label.setText(
            "No backup summary. Investigate selected projects first."
        )

    def _configure_result_tables(self) -> None:
        self._row_resize_timer = QTimer(self)
        self._row_resize_timer.setSingleShot(True)
        self._row_resize_timer.timeout.connect(self._resize_result_rows)
        self._column_fit_timer = QTimer(self)
        self._column_fit_timer.setSingleShot(True)
        self._column_fit_timer.timeout.connect(self._fit_default_columns)
        self._adjusting_columns = False
        self._custom_columns: dict[QTableWidget, set[int]] = {
            self.validation_table: set(),
            self.batch_qm_table: set(),
            self.backup_plan_table: set(),
        }
        for table in self._custom_columns:
            table.setWordWrap(True)
            table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            table.setTextElideMode(Qt.TextElideMode.ElideNone)
            table.setItemDelegate(
                WordWrapDelegate(set() if table is self.validation_table else {1}, table)
            )
            table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
            header = table.horizontalHeader()
            header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
            header.setStretchLastSection(False)
            header.sectionResized.connect(
                lambda index, *_, current=table: self._on_column_resized(current, index)
            )
            table.viewport().installEventFilter(self)
            table.cellDoubleClicked.connect(
                lambda row, column, current=table: self._show_cell_details(current, row, column)
            )
        self.validation_table.installEventFilter(self)
        for table, panel in (
            (self.batch_qm_table, self.batch_details_panel),
            (self.backup_plan_table, self.backup_details_panel),
        ):
            table.itemSelectionChanged.connect(
                lambda current=table, details=panel: self._update_result_details(current, details)
            )
        self.validation_table.itemSelectionChanged.connect(self._update_validation_details)
        self._column_fit_timer.start(0)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Resize and any(
            watched is table.viewport() for table in self._custom_columns
        ):
            self._column_fit_timer.start(0)
        if watched is self.validation_table and event.type() == QEvent.Type.PaletteChange:
            for row in range(self.validation_table.rowCount()):
                item = self.validation_table.item(row, 2)
                if item is not None:
                    color = _status_color(self.validation_table, item.text())
                    if color is not None:
                        item.setForeground(color)
        return super().eventFilter(watched, event)

    def _on_column_resized(self, table: QTableWidget, column: int) -> None:
        if not self._adjusting_columns:
            self._custom_columns[table].add(column)
        self._row_resize_timer.start(0)

    def _fit_default_columns(self) -> None:
        self._adjusting_columns = True
        try:
            for table, weights in (
                (self.validation_table, (4, 3, 2, 6)),
                (self.batch_qm_table, (5, 3, 2, 3)),
                (self.backup_plan_table, (4, 3, 3, 2, 6, 2)),
            ):
                metrics = table.fontMetrics()
                report_width = metrics.horizontalAdvance("10379936-A-15-A") + 16
                if table is self.validation_table:
                    minimums = (45, 70, 60, 90)
                elif table is self.batch_qm_table:
                    minimums = (45, report_width, 85, 100)
                else:
                    minimums = (45, report_width, 45, 65, 60, 65)
                custom = self._custom_columns[table]
                remaining_columns = [i for i in range(len(weights)) if i not in custom]
                if not remaining_columns:
                    continue
                available = table.viewport().width() - sum(
                    table.columnWidth(i) for i in custom
                )
                minimum_total = sum(minimums[i] for i in remaining_columns)
                use_minimums = minimum_total <= available
                if use_minimums:
                    available -= minimum_total
                remaining_weight = sum(weights[i] for i in remaining_columns)
                for column in remaining_columns:
                    share = round(available * weights[column] / remaining_weight)
                    width = minimums[column] + share if use_minimums else max(40, share)
                    table.setColumnWidth(column, width)
                    available -= share if use_minimums else width
                    remaining_weight -= weights[column]
        finally:
            self._adjusting_columns = False
        self._row_resize_timer.start(0)

    def _resize_result_rows(self) -> None:
        self.validation_table.resizeRowsToContents()
        self.batch_qm_table.resizeRowsToContents()
        self.backup_plan_table.resizeRowsToContents()

    def _update_result_details(
        self, table: QTableWidget, panel: _ResultDetailsPanel
    ) -> None:
        selected = table.selectionModel().selectedRows()
        item = table.item(selected[0].row(), 0) if selected else None
        result = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        panel.set_result(result if isinstance(result, BatchInvestigationResult) else None)

    def _show_cell_details(self, table: QTableWidget, row: int, column: int) -> None:
        item = table.item(row, column)
        heading = table.horizontalHeaderItem(column)
        if item is not None and heading is not None:
            text = item.text()
            if table is self.validation_table and column == 3:
                first = table.item(row, 0)
                result = first.data(Qt.ItemDataRole.UserRole) if first is not None else None
                if isinstance(result, _ValidationDisplayRow):
                    text = result.summary
            self._show_details(heading.text(), text)

    def _show_details(self, title: str, text: str) -> None:
        dialog = QDialog(self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setWindowTitle(title)
        dialog.resize(700, 400)
        layout = QVBoxLayout(dialog)
        detail = QPlainTextEdit()
        detail.setReadOnly(True)
        detail.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        detail.setPlainText(text)
        layout.addWidget(detail)
        dialog.open()

    def invalidate_source_validation(self) -> None:
        self._source_generation += 1
        self.validation_snapshots.clear()
        self._display_validation_results([], "No projects validated.")
        self.clear_batch_preview()

    def _display_validation_results(
        self, rows: list[_ValidationDisplayRow], empty_message: str = "No projects validated."
    ) -> None:
        self.validation_table.setRowCount(0)
        self.validation_details_panel.set_result(None)
        self.validation_empty_label.setText(empty_message)
        self.validation_empty_label.setVisible(not rows)
        for status, label in self.validation_counts.items():
            label.setText(f"{status}: {sum(row.status == status for row in rows)}")
        self.validation_table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            summary = row.summary if len(row.summary) <= 120 else row.summary[:117] + "..."
            for column, value in enumerate((row.project, row.check, row.status, summary)):
                item = QTableWidgetItem(value)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, row)
                if column == 2:
                    color = _status_color(self.validation_table, value)
                    if color is not None:
                        item.setForeground(color)
                self.validation_table.setItem(index, column, item)
        self._row_resize_timer.start(0)

    def _update_validation_details(self) -> None:
        selected = self.validation_table.selectionModel().selectedRows()
        item = self.validation_table.item(selected[0].row(), 0) if selected else None
        row = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        self.validation_details_panel.set_result(
            row if isinstance(row, _ValidationDisplayRow) else None
        )

    def investigate_selected_in_qm(self) -> None:
        self.clear_batch_preview()
        if not self.selected_project_names:
            self.batch_qm_status_label.setText("No projects selected.")
            return
        results = investigate_selected_projects(
            self.selected_project_names,
            Path(self.source_path_edit.text().strip()),
            self.validation_snapshots,
            self.qm_destination_lookup,
            self.work_zip_service.active_zip,
        )
        self.batch_qm_table.setRowCount(len(results))
        self.backup_plan_table.setRowCount(len(results))
        for row, result in enumerate(results):
            batch_values = (
                result.project_name, result.report_name or "None",
                result.status, result.qm_state or "Not classified",
            )
            plan_values = (
                result.project_name,
                result.report_name or "None",
                result.destination or "Unknown",
                result.decision,
                result.reason,
                result.zip_status,
            )
            for column, value in enumerate(batch_values):
                item = QTableWidgetItem(value)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, result)
                if column == 2:
                    color = _status_color(self.batch_qm_table, value)
                    if color is not None:
                        item.setForeground(color)
                self.batch_qm_table.setItem(row, column, item)
            for column, value in enumerate(plan_values):
                item = QTableWidgetItem(value)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, result)
                if column in (3, 5):
                    color = _status_color(self.backup_plan_table, value)
                    if color is not None:
                        item.setForeground(color)
                self.backup_plan_table.setItem(row, column, item)
        self._row_resize_timer.start(0)
        will_backup = sum(result.decision == "Will Backup" for result in results)
        already_backed_up = sum(
            result.status == "Already Backed Up" for result in results
        )
        incomplete = sum(result.status == "Backup Incomplete" for result in results)
        blocked = sum(result.decision == "Blocked" for result in results)
        known_destinations = sum(result.destination is not None for result in results)
        available_zips = sum(
            result.decision == "Will Backup" and result.zip_status == "ZIP Available"
            for result in results
        )
        self.backup_summary_label.setText(
            f"Total selected projects: {len(results)}\n"
            f"Will Backup: {will_backup} | Already Backed Up: {already_backed_up} | "
            f"Backup Incomplete (included in Will Backup): {incomplete} | "
            f"Blocked: {blocked}\n"
            f"Known destinations (projects): {known_destinations} | "
            f"ZIP available for Will Backup: {available_zips} / {will_backup}"
        )
        self.batch_qm_status_label.setText(
            f"Batch results for {len(results)} selected project(s). Preview only."
        )

    def investigate_qm_destination(self):
        result = self.qm_destination_lookup.lookup(
            self.qm_report_name_edit.text(),
        )
        self.qm_status_label.setText(
            f"QM Status: {result.status} - {result.message}"
        )
        palette = QPalette(self.palette())
        color = _status_color(self.qm_status_label, result.status)
        if color is not None:
            palette.setColor(QPalette.ColorRole.WindowText, color)
        self.qm_status_label.setPalette(palette)
        matched_folders = ", ".join(result.matched_folders) or "None"
        missing_files = ", ".join(result.missing_files) or "None"
        similar_matches = ", ".join(result.similar_matches) or "None"
        self.qm_matched_folder_label.setText(
            f"Matched Folder: {matched_folders}"
        )
        self.qm_missing_files_label.setText(
            f"Missing Files: {missing_files}"
        )
        self.qm_similar_matches_label.setText(
            f"Similar Matches: {similar_matches}"
        )
        return result

    def set_source_folder(self, folder: str | Path) -> list[str]:
        self.source_path_edit.setText(str(folder))
        return self.refresh_project_folders()

    def refresh_project_folders(self) -> list[str]:
        self.invalidate_source_validation()
        source_root = self.source_path_edit.text().strip()
        if not source_root:
            self.project_list.clear()
            self.discovery.project_folders = []
            self.selected_project_names.clear()
            self.search_field.clear()
            self.status_label.setText("Enter or browse to a source project root.")
            return []

        projects = self.discovery.scan(source_root)
        self.selected_project_names.intersection_update(projects)
        self.filter_project_folders(self.search_field.text())

        if projects:
            self.status_label.setText(f"Found {len(projects)} project folder(s).")
        else:
            self.status_label.setText("No project folders found.")
        self.update_selection_summary()
        return projects

    def filter_project_folders(self, search_text: str) -> None:
        query = search_text.strip().casefold()
        cached_projects = self.discovery.project_folders

        if not query:
            visible_projects = list(cached_projects)
        else:
            visible_projects = [
                project
                for project in cached_projects
                if query in project.casefold()
            ]

        self._populate_project_list(visible_projects)
        self.update_selection_summary()

    def _populate_project_list(self, projects: list[str]) -> None:
        self.project_list.blockSignals(True)
        self.project_list.clear()
        for project in projects:
            item = QListWidgetItem(project)
            self.project_list.addItem(item)
            if project in self.selected_project_names:
                item.setSelected(True)
        self.project_list.blockSignals(False)

    def update_selection_summary(self) -> None:
        self.clear_batch_preview()
        visible_names = {
            item.text(): item
            for item in (
                self.project_list.item(index)
                for index in range(self.project_list.count())
            )
        }
        for name, item in visible_names.items():
            if item.isSelected():
                self.selected_project_names.add(name)
            else:
                self.selected_project_names.discard(name)

        names = [
            project
            for project in self.discovery.project_folders
            if project in self.selected_project_names
        ]

        self.selection_label.setText(
            f"Selected projects: {len(self.selected_project_names)}"
        )
        if names:
            self.selected_names_label.setText("\n".join(names))
        else:
            self.selected_names_label.setText("No projects selected.")

    def validate_selected_projects(self) -> list:
        if not self.selected_project_names:
            self._display_validation_results([], "No projects selected.")
            return []

        source_root = Path(self.source_path_edit.text().strip())
        results, rows, snapshots = _validate_projects(
            list(self.selected_project_names),
            source_root,
            self.validator,
            self.pm_validator,
            self.report_detector,
            self.report_name_service,
        )
        self._source_generation += 1
        self.validation_snapshots.update(snapshots)
        self.clear_batch_preview()

        self._display_validation_results(rows)
        return results

    def create_work_zips_for_selected(self) -> None:
        if self._zip_operation_active:
            return
        if not self.selected_project_names:
            self._display_validation_results([], "No projects selected.")
            self.work_zip_results_label.setText(
                "No ZIP packages created. Select projects and validate them first."
            )
            return

        source_root = Path(self.source_path_edit.text().strip())
        self._zip_operation_active = True
        self.create_work_zip_button.setEnabled(False)
        self.validate_button.setEnabled(False)
        self.refresh_button.setEnabled(False)
        self.batch_qm_button.setEnabled(False)
        self._zip_validation_generation = self._source_generation
        self.open_zip_location_button.setEnabled(False)
        self.work_zip_progress.show()
        self.status_label.setText("ZIP creation is running.")
        self.work_zip_results_label.setText(
            "Validating selected projects and preparing ZIP files..."
        )

        thread = QThread(self)
        worker = WorkZipWorker(
            list(self.selected_project_names),
            source_root,
            self.validator,
            self.pm_validator,
            self.report_detector,
            self.report_name_service,
            self.work_zip_service,
        )
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(self._on_work_zip_progress)
        worker.validation_completed.connect(self._on_worker_validation)
        worker.zip_created.connect(self._on_zip_created)
        worker.completed.connect(self._on_work_zip_completed)
        worker.failed.connect(self._on_work_zip_failed)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(self._on_work_zip_thread_finished)

        self._zip_thread = thread
        self._zip_worker = worker
        thread.start()

    def _on_work_zip_progress(self, project_name: str, files_processed: int) -> None:
        self.work_zip_results_label.setText(
            f"Creating ZIP for {project_name}... "
            f"{files_processed:,} file(s) processed"
        )

    def _on_zip_created(self, result: WorkZipResult) -> None:
        self.clear_batch_preview()
        self.active_zip_label.setText(
            f"Active ZIP: {result.project_name}\n"
            f"ZIP path: {result.zip_path}\n"
            f"ZIP created: {result.created_at.astimezone():%Y-%m-%d %H:%M:%S %Z}\n"
            f"ZIP size: {result.size_bytes:,} bytes"
        )

    def _on_worker_validation(
        self, rows: list[_ValidationDisplayRow], snapshots: dict[str, ProjectValidationSnapshot]
    ) -> None:
        if self._zip_validation_generation == self._source_generation:
            self._display_validation_results(rows)
            self.validation_snapshots.update(snapshots)
            self.clear_batch_preview()

    def open_zip_location(self) -> None:
        active_zip = self.work_zip_service.active_zip
        if active_zip is None or not active_zip.zip_path.is_file():
            self.work_zip_results_label.setText("Active ZIP is no longer available.")
            self.open_zip_location_button.setEnabled(False)
            return
        if not QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(active_zip.zip_path.parent))
        ):
            self.work_zip_results_label.setText("Unable to open the ZIP location.")

    def _on_work_zip_completed(self, message: str) -> None:
        self.work_zip_results_label.setText(
            message or "No ZIP packages created."
        )

    def _on_work_zip_failed(self, message: str) -> None:
        self.work_zip_results_label.setText(message)

    def _on_work_zip_thread_finished(self) -> None:
        self._zip_operation_active = False
        self._zip_worker = None
        thread = self._zip_thread
        self._zip_thread = None
        self.create_work_zip_button.setEnabled(True)
        self.validate_button.setEnabled(True)
        self.refresh_button.setEnabled(True)
        self.batch_qm_button.setEnabled(True)
        self.open_zip_location_button.setEnabled(
            self.work_zip_service.active_zip is not None
        )
        self.work_zip_progress.hide()
        self.status_label.setText("ZIP operation finished.")
        if thread is not None:
            thread.deleteLater()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._zip_operation_active:
            self.status_label.setText(
                "ZIP creation is still running; wait for it to finish."
            )
            event.ignore()
            return
        super().closeEvent(event)
