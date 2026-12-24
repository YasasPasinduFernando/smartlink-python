"""Application bootstrap."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import time

from smartlink import __app_name__, __version__
from smartlink.config import ENV_DRY_RUN, ENV_SIMULATION, ensure_dirs, env_flag
from smartlink.models.settings import AppSettings
from smartlink.workers.controller import SmartLinkController
from smartlink.workers.ipc import clear_pid, is_daemon_alive, read_status, write_pid


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="smartlink", description=__app_name__)
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--simulate", action="store_true", help="Run with the demo simulation backend")
    p.add_argument(
        "--live",
        action="store_true",
        help="Allow live NetworkManager changes (disables dry-run). Use with care.",
    )
    p.add_argument("--dry-run", action="store_true", help="Plan switches without applying them")
    p.add_argument("--headless", action="store_true", help="Run monitor loop without GUI")
    p.add_argument(
        "--daemon",
        action="store_true",
        help="Run background monitor as a daemon (writes pid/status; no GUI)",
    )
    p.add_argument(
        "--gui-only",
        action="store_true",
        help="Open GUI attached to a running daemon (does not start monitoring)",
    )
    p.add_argument("--once", action="store_true", help="Run a single monitor cycle and exit")
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def configure_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )


def create_controller(args: argparse.Namespace, *, write_ipc: bool = False) -> SmartLinkController:
    ensure_dirs()
    settings = AppSettings()
    settings.simulation_mode = bool(args.simulate or env_flag(ENV_SIMULATION))
    if args.live:
        settings.dry_run = False
    elif args.dry_run or env_flag(ENV_DRY_RUN, default=True):
        settings.dry_run = True
    if not settings.simulation_mode and not args.live:
        settings.dry_run = True
    return SmartLinkController(settings, write_ipc_status=write_ipc)


def run_gui(controller: SmartLinkController | None = None, *, gui_only: bool = False) -> int:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from smartlink.ui.main_window import MainWindow
    from smartlink.ui.tray import SmartLinkTray

    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setOrganizationName("SmartLink")
    app.setQuitOnLastWindowClosed(False)

    if gui_only:
        if not is_daemon_alive():
            QMessageBox.critical(
                None,
                "SmartLink",
                "No running SmartLink daemon found.\n"
                "Start one with: smartlink --daemon\n"
                "Or run the full app without --gui-only.",
            )
            return 1
        # Lightweight window that polls daemon status; no local monitor thread.
        window = MainWindow(controller=None, gui_only=True)
        tray = SmartLinkTray(window)
        tray.action_open.triggered.connect(window.show)
        tray.action_quit.triggered.connect(window.request_quit)

        def poll() -> None:
            st = read_status()
            if st:
                window.apply_daemon_status(st)
                tray.update_tooltip(
                    st.active_name or "—",
                    f"{st.capacity_mbps:.1f} Mbps" if st.capacity_mbps is not None else "—",
                    "daemon",
                )

        timer = QTimer()
        timer.timeout.connect(poll)
        timer.start(1000)
        poll()
        window.show()
        code = app.exec()
        # Closing GUI must NOT stop the daemon
        return code

    assert controller is not None
    window = MainWindow(controller)
    tray = SmartLinkTray(window)
    tray.action_open.triggered.connect(window.show)
    tray.action_quit.triggered.connect(window.request_quit)
    tray.connect_requested.connect(window._connect)

    def on_pause() -> None:
        if controller.engine.paused:
            controller.engine.resume()
            tray.action_pause.setText("Pause auto-switch")
        else:
            controller.engine.pause()
            tray.action_pause.setText("Resume auto-switch")
        controller.refresh_status()

    def on_status(status) -> None:
        active = status.active_connection
        name = active.name if active else "Not connected"
        m = status.latest_measurement
        speed = (
            f"{m.download_mbps:.1f} Mbps"
            if m and m.download_mbps is not None
            else "sampling…"
        )
        budget = (
            f"rem {status.remaining_budget_bytes / 1_000_000:.0f} MB"
            if status.remaining_budget_bytes is not None
            else "budget n/a"
        )
        tray.update_tooltip(name, speed, budget)
        tray.set_networks([(p.id, f"{p.name} [{p.category.value}]") for p in status.available])

    tray.action_pause.triggered.connect(on_pause)
    tray.activated.connect(
        lambda reason: window.show()
        if reason == tray.ActivationReason.Trigger
        else None
    )
    controller.add_listener(on_status)

    controller.start()
    controller.refresh_status()
    if not controller.settings.start_minimized:
        window.show()

    def on_about_to_quit() -> None:
        # Embedded mode: quitting tray exits monitor. Window close only hides.
        controller.remove_listener(on_status)

    app.aboutToQuit.connect(on_about_to_quit)
    code = app.exec()
    controller.shutdown()
    return code


def run_daemon(controller: SmartLinkController) -> int:
    log = logging.getLogger(__name__)
    if is_daemon_alive():
        log.error("SmartLink daemon already running (pid file present and alive)")
        return 1
    write_pid()
    controller.write_ipc_status = True
    controller.start()
    controller.refresh_status()
    log.info("SmartLink daemon running (pid %s) — Ctrl+C / SIGTERM to stop", write_pid().read_text().strip())

    stopping = {"flag": False}

    def _stop(*_args) -> None:
        stopping["flag"] = True

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    try:
        while not stopping["flag"]:
            time.sleep(0.5)
    finally:
        controller.shutdown()
        clear_pid()
        log.info("SmartLink daemon stopped")
    return 0


def run_headless(controller: SmartLinkController, once: bool = False) -> int:
    if once:
        status = controller.monitor_once()
        active = status.active_connection
        print(f"active={active.name if active else None} decision={status.message}")
        if status.leak_warning:
            print(f"leak_warning={status.leak_warning}")
        if status.probe_bytes_estimate_per_day is not None:
            print(
                f"estimated_probe_MB_per_day={status.probe_bytes_estimate_per_day / 1_000_000:.2f}"
            )
        controller.shutdown()
        return 0
    return run_daemon(controller)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    configure_logging(args.verbose)
    if args.gui_only:
        return run_gui(gui_only=True)
    controller = create_controller(args, write_ipc=bool(args.daemon or args.headless))
    if args.daemon:
        return run_daemon(controller)
    if args.headless or args.once:
        return run_headless(controller, once=args.once)
    # If a daemon is already running, prefer attaching GUI-only to avoid dual monitors
    if is_daemon_alive():
        logging.getLogger(__name__).info(
            "Existing daemon detected — opening GUI-only (monitoring stays in daemon)"
        )
        controller.shutdown()
        return run_gui(gui_only=True)
    return run_gui(controller)
