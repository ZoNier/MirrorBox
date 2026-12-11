"""Точка входу: ``python -m app.run`` (використовується systemd)."""

from __future__ import annotations

import sys

EXIT_CONFIG_ERROR = 2  # systemd: RestartPreventExitStatus=2 — без циклу перезапусків


def main() -> int:
    from app.config import ConfigError, load_settings
    from app.logging_setup import setup_logging

    try:
        settings = load_settings()
    except ConfigError as exc:
        print(f"mirrorbox: configuration error: {exc}", file=sys.stderr)
        return EXIT_CONFIG_ERROR

    setup_logging(settings.app.log_level)

    import uvicorn

    from app.main import create_app

    application = create_app(settings)
    uvicorn.run(
        application,
        host=settings.app.host,
        port=settings.app.port,
        log_level=settings.app.log_level,
        log_config=None,
        server_header=False,
        date_header=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
