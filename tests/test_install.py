"""Packaging / install helpers: data-dir resolution, Stockfish lookup and extraction, service files, CLI parsing."""

import io
import os
import plistlib
import stat
import tarfile
from pathlib import Path

import pytest

from coach import cli, paths


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    for var in ("SECOND_DATA_DIR", "SECOND_DB", "COACH_DB", "XDG_DATA_HOME"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(paths, "REPO_ROOT", tmp_path / "checkout")  # no legacy data/ unless a test makes one
    monkeypatch.setattr(paths.Path, "home", classmethod(lambda _cls: tmp_path / "home"))
    return tmp_path


def test_data_dir_env_wins(clean_env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SECOND_DATA_DIR", str(clean_env / "custom"))
    assert paths.data_dir() == clean_env / "custom"
    assert paths.db_path() == clean_env / "custom" / "coach.db"
    assert paths.bin_dir() == clean_env / "custom" / "bin"


def test_data_dir_legacy_checkout(clean_env: Path) -> None:
    legacy = clean_env / "checkout" / "data"
    legacy.mkdir(parents=True)
    assert paths.data_dir() != legacy  # an empty data/ isn't an existing install
    (legacy / "coach.db").write_bytes(b"")
    assert paths.data_dir() == legacy


def test_data_dir_platform_default(clean_env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths.sys, "platform", "linux")
    assert paths.data_dir() == clean_env / "home" / ".local" / "share" / "second"
    monkeypatch.setenv("XDG_DATA_HOME", str(clean_env / "xdg"))
    assert paths.data_dir() == clean_env / "xdg" / "second"
    monkeypatch.setattr(paths.sys, "platform", "darwin")
    assert paths.data_dir() == clean_env / "home" / "Library" / "Application Support" / "Second"


def test_db_path_overrides(clean_env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COACH_DB", str(clean_env / "legacy.db"))
    assert paths.db_path() == clean_env / "legacy.db"
    monkeypatch.setenv("SECOND_DB", str(clean_env / "new.db"))
    assert paths.db_path() == clean_env / "new.db"


def test_db_path_second_data_dir_beats_coach_db(clean_env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # SECOND_DB > SECOND_DATA_DIR/coach.db > COACH_DB > default
    monkeypatch.setenv("COACH_DB", str(clean_env / "legacy.db"))
    monkeypatch.setenv("SECOND_DATA_DIR", str(clean_env / "data"))
    assert paths.db_path() == clean_env / "data" / "coach.db"
    monkeypatch.setenv("SECOND_DB", str(clean_env / "new.db"))
    assert paths.db_path() == clean_env / "new.db"


def _exe(p: Path) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("#!/bin/sh\n")
    p.chmod(0o755)
    return p


def test_stockfish_lookup_order(clean_env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SECOND_DATA_DIR", str(clean_env / "data"))
    monkeypatch.setenv("PATH", str(clean_env / "empty"))
    assert paths.find_stockfish() is None
    on_path = _exe(clean_env / "sys" / "stockfish")
    monkeypatch.setenv("PATH", str(on_path.parent))
    assert paths.find_stockfish() == str(on_path)
    legacy = _exe(clean_env / "checkout" / "bin" / "stockfish")
    assert paths.find_stockfish() == str(legacy)
    downloaded = _exe(clean_env / "data" / "bin" / "stockfish")
    assert paths.find_stockfish() == str(downloaded)
    configured = _exe(clean_env / "mine" / "sf")
    assert paths.find_stockfish(str(configured)) == str(configured)
    assert paths.find_stockfish(str(clean_env / "missing")) == str(downloaded)


def test_stockfish_from_the_default_data_dir_when_another_is_set(clean_env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The installer downloads Stockfish into the default data dir; a server with SECOND_DATA_DIR elsewhere uses it."""
    monkeypatch.setattr(paths.sys, "platform", "linux")
    monkeypatch.setenv("PATH", str(clean_env / "empty"))
    default = _exe(clean_env / "home" / ".local" / "share" / "second" / "bin" / "stockfish")
    monkeypatch.setenv("SECOND_DATA_DIR", str(clean_env / "profile"))
    assert paths.find_stockfish() == str(default)
    own = _exe(clean_env / "profile" / "bin" / "stockfish")
    assert paths.find_stockfish() == str(own)  # the profile's own copy still comes first


def test_custom_data_dir_finds_the_installer_stockfish(clean_env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # The installer puts Stockfish in the default data dir; SECOND_DATA_DIR elsewhere must still find it.
    monkeypatch.setattr(paths.sys, "platform", "darwin")
    monkeypatch.setenv("PATH", str(clean_env / "empty"))
    shared = _exe(clean_env / "home" / "Library" / "Application Support" / "Second" / "bin" / "stockfish")
    monkeypatch.setenv("SECOND_DATA_DIR", str(clean_env / "svc"))
    assert paths.find_stockfish() == str(shared)
    legacy = _exe(clean_env / "checkout" / "bin" / "stockfish")
    assert paths.find_stockfish() == str(shared)  # the installed copy beats a stray checkout binary
    own = _exe(clean_env / "svc" / "bin" / "stockfish")
    assert paths.find_stockfish() == str(own)  # the data dir's own copy wins
    monkeypatch.delenv("SECOND_DATA_DIR")
    assert paths.stockfish_candidates().count(shared) == 1  # no duplicate when the data dir is the default
    assert legacy in paths.stockfish_candidates()


def test_weights_ship_inside_the_package() -> None:
    assert paths.weights_ok()
    from coach.pawn_model import DEFAULT_WEIGHTS

    assert DEFAULT_WEIGHTS.parent == paths.WEIGHTS_DIR
    assert (paths.WEIGHTS_DIR / "LICENSE-pawn").is_file()


@pytest.mark.parametrize(
    ("system", "machine", "asset"),
    [
        ("Linux", "x86_64", "stockfish-linux-x86-64-universal.tar.gz"),
        ("Linux", "aarch64", "stockfish-linux-arm64-universal.tar.gz"),
        ("Darwin", "arm64", "stockfish-macos-universal.tar.gz"),
        ("Darwin", "x86_64", "stockfish-macos-universal.tar.gz"),
        ("Windows", "AMD64", None),
        ("Linux", "riscv64", None),
    ],
)
def test_stockfish_asset(system: str, machine: str, asset: str | None) -> None:
    assert cli.stockfish_asset(system, machine) == asset


def _tarball(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def test_extract_stockfish(tmp_path: Path) -> None:
    archive = _tarball(
        {
            "stockfish/Copying.txt": b"GPL",
            "stockfish/wiki/Home.md": b"#",
            "stockfish/stockfish-linux-x86-64-universal": b"\x7fELF engine",
        }
    )
    out = cli.extract_stockfish(archive, tmp_path / "bin")
    assert out == tmp_path / "bin" / "stockfish"
    assert out.read_bytes() == b"\x7fELF engine"
    assert out.stat().st_mode & stat.S_IXUSR


def test_extract_stockfish_rejects_archive_without_binary(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError):
        cli.extract_stockfish(_tarball({"stockfish/README.md": b"x"}), tmp_path)


def test_stockfish_version_parses_uci(tmp_path: Path) -> None:
    fake = tmp_path / "sf"
    fake.write_text("#!/bin/sh\necho 'id name Stockfish 99'\necho uciok\n")
    fake.chmod(0o755)
    assert cli.stockfish_version(str(fake)) == "Stockfish 99"
    assert cli.stockfish_version(str(tmp_path / "missing")) is None


def test_systemd_unit() -> None:
    unit = cli.systemd_unit(["/home/u/.local/bin/second", "serve", "--port", "8765"], "/home/u/.local/bin:/usr/bin", {"SECOND_DATA_DIR": "/srv/d"})
    assert "ExecStart=/home/u/.local/bin/second serve --port 8765\n" in unit
    assert 'Environment="PATH=/home/u/.local/bin:/usr/bin"' in unit
    assert 'Environment="SECOND_DATA_DIR=/srv/d"' in unit
    assert "WantedBy=default.target" in unit
    spaced = cli.systemd_unit(["/opt/my apps/second", "serve"], "/usr/bin")
    assert 'ExecStart="/opt/my apps/second" serve' in spaced


def test_launchd_plist(tmp_path: Path) -> None:
    data = plistlib.loads(cli.launchd_plist(["/u/second", "serve"], "/u/.local/bin:/usr/bin", tmp_path / "second.log"))
    assert data["Label"] == "dev.second"
    assert data["ProgramArguments"] == ["/u/second", "serve"]
    assert data["EnvironmentVariables"]["PATH"].startswith("/u/.local/bin")
    assert data["RunAtLoad"] and data["KeepAlive"]


def test_service_path_env_puts_local_bin_first(clean_env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tool = "/usr/sbin"  # a real directory outside the temp dirs (pytest's own tmp_path is filtered out)
    monkeypatch.setenv("PATH", os.pathsep.join([tool, "/usr/bin", tool]))
    parts = cli._service_path_env().split(os.pathsep)
    assert parts[0] == str(clean_env / "home" / ".local" / "bin")
    assert parts.count(tool) == 1 and parts.count("/usr/bin") == 1


def test_service_path_env_drops_temporary_and_missing_dirs(clean_env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import tempfile

    sandbox = Path(tempfile.mkdtemp())  # like a tool's sandbox dir: gone by the next login
    try:
        monkeypatch.setenv("PATH", os.pathsep.join([str(sandbox), "/no/such/dir", "relative/bin", "/usr/bin"]))
        parts = cli._service_path_env().split(os.pathsep)
        assert str(sandbox) not in parts and "/no/such/dir" not in parts and "relative/bin" not in parts
        assert "/usr/bin" in parts
    finally:
        sandbox.rmdir()


def test_cli_defaults_to_serve(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list = []
    monkeypatch.setattr(cli, "cmd_serve", lambda a: seen.append(a) or 0)
    assert cli.main(["--open", "--port", "9000"]) == 0
    assert seen[0].open and seen[0].port == 9000 and seen[0].host == "127.0.0.1"
    assert cli.main([]) == 0
    assert seen[1].command == "serve"


def test_cli_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as e:
        cli.main(["--version"])
    assert e.value.code == 0
    assert capsys.readouterr().out.startswith("second ")


def test_setup_stockfish_skips_when_present(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(cli.paths, "find_stockfish", lambda configured="": "/usr/bin/stockfish")
    monkeypatch.setattr(cli, "stockfish_version", lambda _p: "Stockfish 19")
    monkeypatch.setattr(cli, "install_stockfish", lambda *a, **k: pytest.fail("should not download"))
    assert cli.main(["setup", "stockfish"]) == 0
    assert "already available" in capsys.readouterr().out


@pytest.mark.parametrize("tty", [False, True])
def test_doctor_plain_output(tty: bool, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(cli.sys.stdout, "isatty", lambda: tty)
    monkeypatch.delenv("NO_COLOR", raising=False)
    if tty:
        monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setattr(cli, "doctor_checks", lambda: ([(True, "Python", "3.13")], True))

    result = cli.main(["doctor"])
    output = capsys.readouterr().out

    assert result == 0
    assert output.startswith(f"Second {cli.version()}\n")
    assert "Python" in output and "Ready." in output
    assert "\x1b" not in output
