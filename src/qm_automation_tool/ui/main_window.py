from pathlib import Path

from PyQt6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from qm_automation_tool.services.project_discovery import ProjectDiscovery
from qm_automation_tool.services.project_validation import ProjectStructureValidator
from qm_automation_tool.services.pm_validation import PmFolderValidator
from qm_automation_tool.services.report_detection import ReportDetectionService
from qm_automation_tool.services.report_name import ReportNameService
from qm_automation_tool.services.qm_destination_lookup import (
    DEFAULT_QM_ROOT,
    QmDestinationLookupService,
)
from qm_automation_tool.services.work_zip import (
    WorkZipCreationError,
    WorkZipResult,
    WorkZipService,
)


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

        content_widget = QWidget()
        layout = QVBoxLayout(content_widget)

        source_group = QGroupBox("Source Project Validation")
        source_layout = QVBoxLayout(source_group)
        source_layout.addWidget(QLabel("Source project root"))
        self.source_path_edit = QLineEdit()
        source_layout.addWidget(self.source_path_edit)

        self.browse_button = QPushButton("Browse")
        self.refresh_button = QPushButton("Refresh")
        source_actions_layout = QHBoxLayout()
        source_actions_layout.addWidget(self.browse_button)
        source_actions_layout.addWidget(self.refresh_button)
        source_layout.addLayout(source_actions_layout)

        self.validate_button = QPushButton("Validate Selected")
        source_layout.addWidget(self.validate_button)
        self.create_work_zip_button = QPushButton("Create Work ZIP")
        source_layout.addWidget(self.create_work_zip_button)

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
        self.validation_label = QLabel("No projects validated.")
        source_layout.addWidget(self.validation_label)
        source_layout.addWidget(QLabel("Work ZIP results"))
        self.work_zip_results_label = QLabel("No ZIP packages created.")
        self.work_zip_results_label.setWordWrap(True)
        source_layout.addWidget(self.work_zip_results_label)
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
        qm_layout.addWidget(self.qm_cache_refresh_button)
        self.qm_cache_status_label = QLabel("QM folder cache has not been loaded.")
        qm_layout.addWidget(self.qm_cache_status_label)

        qm_layout.addWidget(QLabel("Report name to investigate"))
        self.qm_report_name_edit = QLineEdit()
        self.qm_report_name_edit.setPlaceholderText("Enter an exact report name")
        qm_layout.addWidget(self.qm_report_name_edit)
        self.qm_lookup_button = QPushButton("Investigate QM Destination")
        qm_layout.addWidget(self.qm_lookup_button)
        qm_layout.addWidget(QLabel("QM investigation results"))
        self.qm_status_label = QLabel("QM Status: Not investigated")
        self.qm_matched_folder_label = QLabel("Matched Folder: None")
        self.qm_missing_files_label = QLabel("Missing Files: None")
        self.qm_similar_matches_label = QLabel("Similar Matches: None")
        qm_layout.addWidget(self.qm_status_label)
        qm_layout.addWidget(self.qm_matched_folder_label)
        qm_layout.addWidget(self.qm_missing_files_label)
        qm_layout.addWidget(self.qm_similar_matches_label)
        layout.addWidget(qm_group)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setWidget(content_widget)
        self.setCentralWidget(scroll_area)

        self.browse_button.clicked.connect(self.browse_source_folder)
        self.refresh_button.clicked.connect(self.refresh_project_folders)
        self.qm_root_browse_button.clicked.connect(self.browse_qm_root)
        self.qm_cache_refresh_button.clicked.connect(self.refresh_qm_folder_cache)
        self.qm_lookup_button.clicked.connect(self.investigate_qm_destination)
        self.qm_root_edit.textChanged.connect(self.invalidate_qm_folder_cache)
        self.validate_button.clicked.connect(self.validate_selected_projects)
        self.create_work_zip_button.clicked.connect(
            self.create_work_zips_for_selected
        )
        self.source_path_edit.editingFinished.connect(self.refresh_project_folders)
        self.search_field.textChanged.connect(self.filter_project_folders)
        self.project_list.itemSelectionChanged.connect(
            self.update_selection_summary
        )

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
        self.qm_destination_lookup.invalidate_cache()
        self.qm_cache_status_label.setText(
            "QM root changed; refresh the folder cache."
        )

    def refresh_qm_folder_cache(self):
        result = self.qm_destination_lookup.scan_root(
            self.qm_root_edit.text().strip()
        )
        self.qm_cache_status_label.setText(result.message)
        return result

    def investigate_qm_destination(self):
        result = self.qm_destination_lookup.lookup(
            self.qm_report_name_edit.text(),
        )
        self.qm_status_label.setText(
            f"QM Status: {result.status} - {result.message}"
        )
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
            self.validation_label.setText("No projects selected.")
            return []

        source_root = Path(self.source_path_edit.text().strip())
        results = []
        for project_name in sorted(
            self.selected_project_names,
            key=str.casefold,
        ):
            project_path = source_root / project_name
            results.append(self.validator.validate(project_path))

        lines = []
        for result in results:
            project_path = source_root / result.project_name
            report_result = self.report_detector.detect(project_path)

            if result.status == "Success":
                pm_result = self.pm_validator.validate(project_path)
                if pm_result.status == "Success":
                    lines.append(
                        f"Success: {result.project_name} - "
                        f"MSG file found ({pm_result.msg_count})"
                    )
                else:
                    lines.append(
                        f"Warning: {result.project_name} - "
                        "No MSG file found"
                    )
            else:
                missing = ", ".join(result.missing_folders)
                lines.append(
                    f"Error: {result.project_name} - missing {missing}"
                )

            if report_result.status == "Success":
                report_names = ", ".join(report_result.report_files)
                lines.append(
                    f"Success: {result.project_name} - "
                    f"Report files found: {report_names}"
                )
                name_result = self.report_name_service.determine(
                    report_result.report_files
                )
                if name_result.status == "Success":
                    lines.append(
                        f"Success: {result.project_name} - "
                        f"Report name determined: {name_result.report_name}"
                    )
                else:
                    candidate_names = ", ".join(name_result.candidates)
                    lines.append(
                        f"Warning: {result.project_name} - "
                        f"Multiple candidate names found: {candidate_names}"
                    )
            elif report_result.status == "Warning":
                lines.append(
                    f"Warning: {result.project_name} - "
                    "No PDF or DOCX report files found"
                )
                lines.append(
                    f"Warning: {result.project_name} - "
                    "No report name could be determined"
                )
            else:
                lines.append(
                    f"Error: {result.project_name} - "
                    "Reports folder missing"
                )

        self.validation_label.setText("\n".join(lines))
        return results

    def create_work_zips_for_selected(self) -> list[WorkZipResult]:
        validation_results = self.validate_selected_projects()
        if not validation_results:
            self.work_zip_results_label.setText(
                "No ZIP packages created. Select projects and validate them first."
            )
            return []

        source_root = Path(self.source_path_edit.text().strip())
        zip_results: list[WorkZipResult] = []
        messages: list[str] = []
        for validation_result in validation_results:
            if validation_result.status != "Success":
                messages.append(
                    f"ZIP not created for {validation_result.project_name}: "
                    "project structure validation failed."
                )
                continue

            project_path = source_root / validation_result.project_name
            try:
                zip_result = self.work_zip_service.create(project_path)
            except WorkZipCreationError as error:
                messages.append(
                    f"ZIP creation failed for {validation_result.project_name}: "
                    f"{error}"
                )
                continue

            zip_results.append(zip_result)
            messages.extend(
                (
                    f"ZIP created successfully: {zip_result.project_name}",
                    f"ZIP path: {zip_result.zip_path}",
                    f"ZIP size: {zip_result.size_bytes:,} bytes",
                )
            )

        if not messages:
            messages.append("No ZIP packages created.")
        self.work_zip_results_label.setText("\n".join(messages))
        return zip_results
