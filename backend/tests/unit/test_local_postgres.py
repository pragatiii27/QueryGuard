from pathlib import Path

from app.devtools.local_postgres import EXE, newest_supported


def install(root: Path, version: str) -> Path:
    folder = root / version
    (folder / "bin").mkdir(parents=True)
    (folder / "bin" / f"initdb{EXE}").touch()
    return folder


def test_picks_the_newest_supported_version(tmp_path: Path) -> None:
    for version in ("9.6", "15", "16"):
        install(tmp_path, version)
    newest = install(tmp_path, "18")
    (tmp_path / "19").mkdir()  # left behind by an uninstall, with no programs in it
    assert newest_supported(tmp_path.iterdir()) == newest


def test_old_versions_are_not_used(tmp_path: Path) -> None:
    install(tmp_path, "15")
    assert newest_supported(tmp_path.iterdir()) is None
