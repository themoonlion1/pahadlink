#!/usr/bin/env python3
"""
Kept so existing cron jobs and habits still work. It now runs the shared weather pipeline,
which covers every imported corridor, never duplicates an hour, and leaves missing values
missing (this script used to add a new row per run and record absent visibility as 10 km).

  python scripts/poll_open_meteo.py                 = python -m scripts.ingest weather
  python scripts/poll_open_meteo.py --backfill 14   = python -m scripts.ingest weather_history --days 14
  python scripts/poll_open_meteo.py --elevation     = python -m scripts.ingest roads
  --dry-run                                         print the equivalent command and stop

It writes pilot data only. For the demo dataset use scripts/repair_demo_db.py.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import ingest          # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backfill", type=int, metavar="DAYS")
    ap.add_argument("--elevation", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    command = (["roads"] if args.elevation else
               ["weather_history", "--days", str(args.backfill)] if args.backfill else ["weather"])
    print("python -m scripts.ingest " + " ".join(command))
    return 0 if args.dry_run else ingest.main(command)


if __name__ == "__main__":
    sys.exit(main())
