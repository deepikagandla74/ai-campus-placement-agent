import json
from pathlib import Path

from scripts.clean_local_artifacts import (
    clean_workspace_artifacts,
    main,
    scan_workspace_artifacts,
)


def _seed_sample_workspace(tmp_path: Path) -> dict[str, Path]:
    # Active SQLite database (MUST NOT be deleted)
    instance_dir = tmp_path / "instance"
    instance_dir.mkdir()
    active_db = instance_dir / "placement.db"
    active_db.write_bytes(b"SQLite format 3\x00" + b"A" * 500)

    # Stale SQLite journal sidecars (SHOULD be inventoried & cleaned)
    wal_file = instance_dir / "placement.db-wal"
    shm_file = instance_dir / "placement.db-shm"
    wal_file.write_bytes(b"W" * 1024)
    shm_file.write_bytes(b"S" * 512)

    # Cache directories (SHOULD be inventoried & cleaned)
    pycache_dir = tmp_path / "utils" / "__pycache__"
    pycache_dir.mkdir(parents=True)
    pyc_file = pycache_dir / "engine.cpython-311.pyc"
    pyc_file.write_bytes(b"P" * 2048)

    pytest_cache_dir = tmp_path / ".pytest_cache" / "v"
    pytest_cache_dir.mkdir(parents=True)
    cache_leaf = pytest_cache_dir / "nodeids"
    cache_leaf.write_bytes(b"C" * 256)

    # Temporary export artifacts (SHOULD be inventoried & cleaned)
    export_ics = tmp_path / "weekly_placement_study_plan.ics"
    export_md = tmp_path / "Barclays_Drive_Notice.md"
    export_ics.write_text("BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n", encoding="utf-8")
    export_md.write_text("# Campus Drive Notice: Barclays\n", encoding="utf-8")

    # Protected virtualenv directory (MUST NEVER be touched)
    venv_pycache = tmp_path / ".venv" / "lib" / "__pycache__"
    venv_pycache.mkdir(parents=True)
    venv_pyc = venv_pycache / "site.pyc"
    venv_pyc.write_bytes(b"V" * 4096)

    return {
        "active_db": active_db,
        "wal_file": wal_file,
        "shm_file": shm_file,
        "pycache_dir": pycache_dir,
        "pytest_cache_root": tmp_path / ".pytest_cache",
        "export_ics": export_ics,
        "export_md": export_md,
        "venv_pyc": venv_pyc,
    }


def test_dry_run_inventories_bytes_without_deleting_anything(tmp_path: Path):
    paths = _seed_sample_workspace(tmp_path)

    dry_report = clean_workspace_artifacts(root_dir=tmp_path, apply=False)
    assert dry_report["mode"] == "DRY-RUN"
    assert dry_report["applied"] is False
    assert dry_report["deleted_count"] == 0
    assert dry_report["total_items"] == 6

    cats = dry_report["categories"]
    assert cats["sqlite_sidecars"]["item_count"] == 2
    assert cats["sqlite_sidecars"]["total_bytes"] == 1536
    assert cats["cache_dirs"]["item_count"] == 2
    assert cats["cache_dirs"]["total_bytes"] == 2304
    assert cats["temp_exports"]["item_count"] == 2
    assert cats["temp_exports"]["total_bytes"] > 0

    # Verify zero files or directories were deleted in dry-run mode
    assert paths["wal_file"].exists()
    assert paths["shm_file"].exists()
    assert paths["pycache_dir"].exists()
    assert paths["pytest_cache_root"].exists()
    assert paths["export_ics"].exists()
    assert paths["export_md"].exists()
    assert paths["active_db"].exists()
    assert paths["venv_pyc"].exists()


def test_apply_flag_deletes_matched_artifacts_and_preserves_db_and_venv(tmp_path: Path):
    paths = _seed_sample_workspace(tmp_path)

    apply_report = clean_workspace_artifacts(root_dir=tmp_path, apply=True)
    assert apply_report["mode"] == "APPLY"
    assert apply_report["applied"] is True
    assert apply_report["deleted_count"] == 6
    assert apply_report["reclaimed_bytes"] == apply_report["total_bytes"]
    assert apply_report["errors"] == []

    # Stale sidecars, caches, and temp exports are removed
    assert not paths["wal_file"].exists()
    assert not paths["shm_file"].exists()
    assert not paths["pycache_dir"].exists()
    assert not paths["pytest_cache_root"].exists()
    assert not paths["export_ics"].exists()
    assert not paths["export_md"].exists()

    # Active SQLite database and .venv internals remain untouched
    assert paths["active_db"].exists()
    assert paths["venv_pyc"].exists()


def test_skip_exports_flag_retains_exported_files(tmp_path: Path):
    paths = _seed_sample_workspace(tmp_path)

    inv = scan_workspace_artifacts(root_dir=tmp_path, include_exports=False)
    assert inv["categories"]["temp_exports"]["item_count"] == 0
    assert inv["total_items"] == 4

    clean_workspace_artifacts(root_dir=tmp_path, apply=True, include_exports=False)
    assert paths["export_ics"].exists()
    assert paths["export_md"].exists()
    assert not paths["wal_file"].exists()


def test_cli_entrypoint_dry_run_and_apply_json_output(tmp_path: Path, capsys):
    _seed_sample_workspace(tmp_path)

    # 1. Default CLI invocation runs in DRY-RUN mode
    rc_dry = main(["--root", str(tmp_path), "--json"])
    assert rc_dry == 0
    dry_json = json.loads(capsys.readouterr().out)
    assert dry_json["mode"] == "DRY-RUN"
    assert dry_json["deleted_count"] == 0
    assert dry_json["total_items"] == 6

    # 2. Explicit `--apply` removes matched artifacts
    rc_apply = main(["--root", str(tmp_path), "--apply", "--json"])
    assert rc_apply == 0
    apply_json = json.loads(capsys.readouterr().out)
    assert apply_json["mode"] == "APPLY"
    assert apply_json["deleted_count"] == 6