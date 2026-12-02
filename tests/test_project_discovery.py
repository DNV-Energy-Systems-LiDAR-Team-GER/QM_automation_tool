from qm_automation_tool.services.project_discovery import ProjectDiscovery


def test_scan_returns_only_first_level_directories(tmp_path):
    (tmp_path / "10496940 Project").mkdir()
    (tmp_path / "10496941 Project").mkdir()
    (tmp_path / "not-a-project.txt").write_text("test", encoding="utf-8")
    (tmp_path / "10496940 Project" / "nested").mkdir()

    projects = ProjectDiscovery().scan(tmp_path)

    assert projects == [
        "10496940 Project",
        "10496941 Project",
    ]


def test_scan_caches_discovered_folders(tmp_path):
    (tmp_path / "Project A").mkdir()
    discovery = ProjectDiscovery()

    projects = discovery.scan(tmp_path)

    assert discovery.project_folders == projects


def test_scan_missing_root_returns_empty_list(tmp_path):
    missing_root = tmp_path / "missing"

    projects = ProjectDiscovery().scan(missing_root)

    assert projects == []


def test_scan_returns_name_strings_for_many_first_level_folders(tmp_path):
    for index in range(100):
        (tmp_path / f"{index:05d} Project").mkdir()

    projects = ProjectDiscovery().scan(tmp_path)

    assert len(projects) == 100
    assert all(isinstance(project, str) for project in projects)
