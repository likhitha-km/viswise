"""Standalone background worker. Run as many copies as needed: `python -m app.worker`."""
from __future__ import annotations

import logging
import signal
import threading

from .core.config import get_settings
from .main import init_db
from .services import jobs

log = logging.getLogger("viswise.worker")


def main() -> None:
    init_db()
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    n = max(1, int(get_settings().worker_concurrency // 3) or 1)
    threads = [threading.Thread(target=jobs.worker_loop, args=(stop,), daemon=True) for _ in range(n)]
    for t in threads:
        t.start()
    log.info("worker started with %d threads", n)
    stop.wait()
    for t in threads:
        t.join(timeout=30)


if __name__ == "__main__":
    main()
