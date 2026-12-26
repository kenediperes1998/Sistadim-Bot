#!/usr/bin/env python3
"""Entry point TunnelingService untuk systemd.

python -m scripts.run_tunneling_service
        [--once | --push-only | --pull-once | --recover-dead | --snapshot]
        [--pull-only (deprecated)]

[FIX-PUSH-NOT-ACTIVE]
    `--pull-only` sebelumnya menjalankan `svc.pull_once()` satu kali
    lalu `return`. Perbaikan:
      * `--pull-only` = alias mode foreground (service loop).
      * `--pull-once` untuk one-shot pull (testing manual).
      * Mode foreground (tanpa flag) cara resmi.

[FIX-DEAD-PUSH-RECOVERY]
    Flag baru `--recover-dead`: reset baris DEAD push pembayaran
    (payload `_push_target='pembayaran_column_J'`) → PENDING agar
    dapat diretry oleh `push_pembayaran()` tick berikutnya.
    Wajib dijalankan SETELAH data sumber (sheet/nilai) diperbaiki.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import sys
import threading

from src.services.tunneling_service import TunnelingService

logger = logging.getLogger("tunneling_service")

EX_CONFIG = 78


def _run_service_loop(svc: TunnelingService) -> int:
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())

    if not svc.start():
        logger.error(
            "TunnelingService gagal start (OpenWA/Sheets/PG belum "
            "dikonfigurasi). Cek EnvironmentFile & .env."
        )
        return EX_CONFIG

    logger.info(
        "TunnelingService berjalan. Interval=%ds, delay=%ds.",
        svc._interval, svc._startup_delay,
    )
    try:
        stop.wait()
    finally:
        logger.info("Menghentikan TunnelingService…")
        try:
            svc.stop()
        except Exception as exc:
            logger.warning("Stop gagal: %s", exc)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="run_tunneling_service")
    p.add_argument(
        "--once", action="store_true",
        help="Satu tick: push lalu pull (bila tidak ada push aktif).",
    )
    p.add_argument(
        "--push-only", action="store_true",
        help="Satu kali push pembayaran, lalu keluar.",
    )
    p.add_argument(
        "--pull-once", action="store_true",
        help="Satu kali pull Spreadsheet B → staging_master, lalu keluar.",
    )
    p.add_argument(
        "--recover-dead", action="store_true",
        help=(
            "Reset baris DEAD push pembayaran → PENDING agar diretry "
            "oleh tick push berikutnya. Jalankan setelah data sumber "
            "(sheet/nilai) diperbaiki."
        ),
    )
    p.add_argument(
        "--pull-only", action="store_true",
        help=(
            "DEPRECATED. Gunakan mode foreground (tanpa flag). "
            "Flag ini kini menjalankan service loop (push + pull)."
        ),
    )
    p.add_argument("--snapshot", action="store_true")
    p.add_argument("--interval", type=int, default=None)
    p.add_argument("--startup-delay", type=int, default=None)
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args(argv if argv is not None else sys.argv[1:])

    logging.basicConfig(
        level=logging.DEBUG if args.verbose
              else os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stdout, force=True,
    )

    svc = TunnelingService(
        interval_seconds=args.interval,
        startup_delay_seconds=args.startup_delay,
    )

    if args.snapshot:
        print(json.dumps(svc.status(), indent=2, default=str))
        return 0

    if args.recover_dead:
        r = svc.recover_dead_pembayaran()
        print(json.dumps(r, indent=2, default=str))
        return 0 if r.get("status") == "SUCCESS" else 1

    if args.pull_once:
        r = svc.pull_once()
        print(json.dumps(r, indent=2, default=str))
        return 0 if r.get("status") == "SUCCESS" else 1

    if args.push_only:
        r = svc.push_pembayaran()
        print(json.dumps(r, indent=2, default=str))
        return 0

    if args.once:
        active, _dead = svc._count_pembayaran_pushes()
        push_r = svc.push_pembayaran()
        pull_r = svc.pull_once() if active == 0 else {"status": "SKIPPED"}
        print(json.dumps({"push": push_r, "pull": pull_r},
                         indent=2, default=str))
        return 0

    if args.pull_only:
        logger.warning(
            "DEPRECATED: --pull-only kini menjalankan service loop "
            "(push + pull). Hapus flag ini dari unit systemd; "
            "mode foreground (tanpa flag) adalah cara resmi. "
            "Untuk one-shot pull (test), gunakan --pull-once."
        )
        return _run_service_loop(svc)

    return _run_service_loop(svc)


if __name__ == "__main__":
    raise SystemExit(main())