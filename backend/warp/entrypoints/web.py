"""Process group 'web' (Fly process 'api', §11): serves the FastAPI app with uvicorn."""

from __future__ import annotations

import argparse
import logging
import os
import sys

from warp.core.logging import configure_logging
from warp.core.safety import assert_signals_only
from warp.core.settings import get_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="warp-web")
    parser.add_argument("--dry-run", action="store_true", help="validate settings, build the app and exit")
    args = parser.parse_args(argv)
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    assert_signals_only(settings)

    from warp.api.app import create_app

    app = create_app(settings)
    log = logging.getLogger("warp.web")
    log.info("process group start", extra={"group": "web", "dry_run": args.dry_run})
    if args.dry_run:
        return 0

    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8080")), log_config=None)  # noqa: S104
    return 0


if __name__ == "__main__":
    sys.exit(main())
