"""Download the sample road footage used by the demo.

The clips are hosted by Roboflow as public sample data for their `supervision`
library. They are not redistributed in this repository -- this script fetches
them into `assets/`, which is gitignored.

    python scripts/fetch_demo_assets.py
    python scripts/fetch_demo_assets.py --only vehicles
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import urllib.request

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.logging_config import configure_logging, get_logger  # noqa: E402

log = get_logger("fetch_demo_assets")

BASE = "https://media.roboflow.com/supervision/video-examples"

ASSETS = {
    # Forward-facing dashcam footage -- the closest match to the intended
    # deployment, and the clip the README's demo numbers come from.
    # Wikimedia Commons, CC0 public domain dedication.
    "dashcam": (
        "https://upload.wikimedia.org/wikipedia/commons/e/eb/"
        "Dashcam_recording_example_-_Panorama_II_BlackBox_Dashcam_daylight.mp4.ogv",
        "assets/dashcam.ogv",
        "Forward-facing dashcam drive (CC0) - cars, traffic lights, pedestrians",
    ),
    "vehicles": (
        f"{BASE}/vehicles-2.mp4",
        "assets/vehicles-2.mp4",
        "Elevated multi-lane traffic - cars, trucks and buses",
    ),
    "people": (
        f"{BASE}/people-walking.mp4",
        "assets/people-walking.mp4",
        "Street scene with pedestrians",
    ),
}

ASSETS_DIR = "assets"


def _progress(label: str):
    def hook(block_num: int, block_size: int, total_size: int) -> None:
        if total_size <= 0:
            return
        done = min(block_num * block_size, total_size)
        pct = done * 100 // total_size
        if pct % 20 == 0 and block_num % 50 == 0:
            log.info("  %s ... %d%%", label, pct)

    return hook


def fetch(name: str, url: str, dest: str, description: str, force: bool = False) -> bool:
    if os.path.exists(dest) and not force:
        size_mb = os.path.getsize(dest) / (1024 * 1024)
        log.info("%-9s already present (%.1f MB) - %s", name, size_mb, dest)
        return True

    log.info("%-9s downloading: %s", name, description)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "vision-zero-demo/1.0"})
        with urllib.request.urlopen(req) as resp, open(dest, "wb") as fh:
            shutil.copyfileobj(resp, fh)
    except Exception as exc:
        log.error("  failed: %s", exc)
        return False

    size_mb = os.path.getsize(dest) / (1024 * 1024)
    log.info("%-9s saved %s (%.1f MB)", name, dest, size_mb)
    return True


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch demo video assets")
    parser.add_argument("--only", choices=sorted(ASSETS), help="Fetch just one clip")
    parser.add_argument("--force", action="store_true", help="Re-download if present")
    return parser.parse_args()


def main() -> int:
    configure_logging()
    args = parse_args()

    os.makedirs(ASSETS_DIR, exist_ok=True)
    wanted = [args.only] if args.only else sorted(ASSETS)

    ok = True
    for name in wanted:
        url, dest, description = ASSETS[name]
        ok &= fetch(name, url, dest, description, force=args.force)

    if ok:
        log.info("Done. Try:")
        log.info("  python scripts/run_video.py assets/dashcam.ogv --start 2650 --max-frames 500")
        log.info("  python src/dashboard_server.py --video assets/dashcam.ogv --no-kafka")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
