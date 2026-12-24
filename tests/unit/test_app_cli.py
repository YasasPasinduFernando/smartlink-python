"""CLI smoke tests."""

from smartlink.app import build_parser, create_controller, main


def test_parser_flags():
    args = build_parser().parse_args(["--simulate", "--headless", "--once"])
    assert args.simulate
    assert args.headless
    assert args.once


def test_once_exit_code(tmp_path, monkeypatch):
    monkeypatch.setenv("SMARTLINK_DB_PATH", str(tmp_path / "cli.db"))
    code = main(["--simulate", "--headless", "--once"])
    assert code == 0


def test_create_controller_dry_run_default(tmp_path, monkeypatch):
    monkeypatch.setenv("SMARTLINK_DB_PATH", str(tmp_path / "cli2.db"))
    monkeypatch.delenv("SMARTLINK_SIMULATION", raising=False)
    args = build_parser().parse_args([])
    # without --simulate, still safe dry-run
    ctrl = create_controller(args)
    assert ctrl.settings.dry_run is True
    ctrl.shutdown()
