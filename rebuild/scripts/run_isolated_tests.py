"""Run explicitly selected tests on a dedicated, bounded rebuild test database."""
import argparse
import os
from pathlib import Path
import re
import sys


def validate_database_name(value):
    if not isinstance(value, str) or not re.fullmatch(r"test_optics_rebuild_[a-z0-9_]{1,42}", value) or value == "test_optics_rebuild_dev":
        raise ValueError("Select a distinct test_optics_rebuild_* database, not the shared test database.")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True)
    parser.add_argument("labels", nargs="+")
    args = parser.parse_args()
    try:
        name = validate_database_name(args.database)
    except ValueError as exc:
        parser.error(str(exc))
    os.environ["OSM_REBUILD_DB_MODE"] = "migration"
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import django
    django.setup()
    from django.conf import settings
    from django.test.utils import get_runner
    settings.DATABASES["default"]["TEST"]["NAME"] = name
    failures = get_runner(settings)(verbosity=2, interactive=False, failfast=True).run_tests(args.labels)
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
