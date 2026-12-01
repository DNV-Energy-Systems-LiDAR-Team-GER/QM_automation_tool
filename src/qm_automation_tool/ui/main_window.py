from pathlib import Path

from PyQt6.QtWidgets import (
    QFileDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from qm_automation_tool.services.project_discovery import ProjectDiscovery


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("QM Automation Tool")
        self.resize(800, 600)

        self.discovery = ProjectDiscovery()

        central_widget = QWidget()
        layout = QVBoxLayout(central_widget)

        layout.addWidget(QLabel("Source project root"))
        self.source_path_edit = QLineEdit()
        layout.addWidget(self.source_path_edit)

        self.browse_button = QPushButton("Browse")
        self.refresh_button = QPushButton("Refresh")
        layout.addWidget(self.browse_button)
        layout.addWidget(self.refresh_button)

        layout.addWidget(QLabel("Discovered projects"))
        self.project_list = QListWidget()
        self.project_list.setSelectionMode(
            QListWidget.SelectionMode.ExtendedSelection
        )
        layout.addWidget(self.project_list)

        self.selection_label = QLabel("Selected projects: 0")
        layout.addWidget(self.selection_label)
        self.selected_names_label = QLabel("No projects selected.")
        layout.addWidget(self.selected_names_label)

        self.status_label = QLabel("Select a source project root.")
        layout.addWidget(self.status_label)

        self.setCentralWidget(central_widget)

        self.browse_button.clicked.connect(self.browse_source_folder)
        self.refresh_button.clicked.connect(self.refresh_project_folders)
        self.source_path_edit.editingFinished.connect(self.refresh_project_folders)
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

    def set_source_folder(self, folder: str | Path) -> list[Path]:
        self.source_path_edit.setText(str(folder))
        return self.refresh_project_folders()

    def refresh_project_folders(self) -> list[Path]:
        source_root = self.source_path_edit.text().strip()
        if not source_root:
            self.project_list.clear()
            self.status_label.setText("Enter or browse to a source project root.")
            return []

        projects = self.discovery.scan(source_root)
        self.project_list.clear()
        for project in projects:
            QListWidgetItem(project.name, self.project_list)

        if projects:
            self.status_label.setText(f"Found {len(projects)} project folder(s).")
        else:
            self.status_label.setText("No project folders found.")
        self.update_selection_summary()
        return projects

    def update_selection_summary(self) -> None:
        selected_items = self.project_list.selectedItems()
        names = [item.text() for item in selected_items]

        self.selection_label.setText(
            f"Selected projects: {len(selected_items)}"
        )
        if names:
            self.selected_names_label.setText("\n".join(names))
        else:
            self.selected_names_label.setText("No projects selected.")
