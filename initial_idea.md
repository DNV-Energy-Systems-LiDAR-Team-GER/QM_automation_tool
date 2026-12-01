

Your tool is basically:

Find projects → Validate a few things → Create zip → Copy to QM folder → Show warnings.

Everything else should support that workflow, not dominate it.

If I were writing the project specification for myself or another colleague in your team, I'd keep it closer to this:

QM Project Backup Tool
Purpose

The purpose of this tool is to simplify and standardize the process of backing up completed validation projects to the QM server.

The application should reduce manual work, detect common mistakes, and provide a simple workflow for users.

This is an internal desktop application and will be extended over time as new requirements arise.

Main Workflow

The user:

Selects a source project root folder.
Searches for one or more projects.
Selects the projects.
Presses "Backup to QM Server".
The application validates the project.
The application creates the required ZIP package.
The application copies the package to the QM server location.
The application reports any warnings or errors.
Project Structure Rules

Example project:

10496940 _79_WLS7-3572_Vaisala


Typical structure:

10496940 _79_WLS7-3572_Vaisala

├── 01_PM
├── 06_Work
├── 07_Reports


Other folders may exist but are currently ignored.

Folder names should be treated as case-insensitive.

Examples:

06_Work
06_work
06_WORK


All should be accepted.

Required Validation
PM Folder

The PM folder should contain at least one:

*.msg


file.

Example:

10496940 - AM CTR-00147547 - ....msg


If no MSG file is found:

Generate a warning.
Flag the project.
Future versions may automatically notify:
Richard
Mikela
Ahmed
Emine
Work Folder

The Work folder must exist.

This folder will later be compressed into:

work.zip

Reports Folder

The Reports folder must exist.

The application should determine the report name from this folder.

The report name will later be used to identify the QM destination folder.

Source Folder Handling

Default locations:

P:\RA-DE\RS\04.Validierungen\12.Hannover 200m\03.Projects\2026\01_Finished Projects

P:\RA-DE\RS\04.Validierungen\12.Hannover 200m\03.Projects\2025\01_Finished Projects


The user should also be able to:

Paste a path manually.
Browse for a folder using Windows Explorer.

After selecting a source root:

Only the first level of folders should be scanned.
Folder names should be cached internally.
Subfolders should not be scanned at this stage.
Project Search

The user should be able to search by project number.

Example:

10496940


The application searches the cached list and displays matching projects.

Multiple projects can be selected.

QM Server Handling

QM root:

J:\_Daten_zu_erstellten_GLGH-Dokumenten_


Example structure:

10496940-A-79-A

├── 10496940-A-79-A.pdf
├── 10496940-A-79-A.docx
└── work.zip


The application should:

Scan only the first level of QM folders.
Check whether the destination folder already exists.
Warn the user if it already exists.
Continue processing unless blocked by a future rule.
Backup Process

For every selected project:

Validate project structure.
Validate PM folder.
Validate Reports folder.
Determine report name.
Check QM destination.
Create ZIP package.
Create QM folder if required.
Copy ZIP package.
Return result status.
User Interface

The interface should remain simple and focused.

Inputs
Source folder path
Browse button
Search field
Results
Matching project list
Multi-selection support
Actions
Refresh
Backup to QM Server
Status

Each project should display:

Success
Warning
Error


with a short explanation.

Future Improvements

Potential future features include:

Automatic Outlook email notifications.
Better report detection.
Activity logging.
Configuration screen.
Additional validation rules.
Automatic PDF/DOCX verification.
User-specific settings.
Development Principles

Keep the application:

Simple.
Modular.
Easy to read.
Easy to maintain.
Easy to extend.

Avoid overengineering.

New functionality should be added only when there is a real business need.

For now, the goal is simply to automate a repetitive manual task and reduce common mistakes.

