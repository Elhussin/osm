"""Executed inside the running web container; never prints environment values."""
import os
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError


def status(path, host="127.0.0.1"):
    try:
        with urlopen(Request("http://127.0.0.1:8100"+path, headers={"Host": host}), timeout=10) as response:
            return response.status
    except HTTPError as exc:
        return exc.code


def main():
    assert os.getuid() != 0, "Web must not run as root"
    assert os.environ.get("OSM_REBUILD_DB_MODE") == "runtime"
    assert not any(key in os.environ for key in ("OSM_REBUILD_DB_PASSWORD", "OSM_REBUILD_DB_USER", "OSM_REBUILD_OWNER_PASSWORD")), "Owner credentials must be absent from web"
    assert not any(Path(path).exists() for path in ("/app/.env", "/app/.tools", "/app/osmBack", "/app/osmFront")), "Host secrets/artifacts must be absent"
    assert status("/health/live/") == 200
    assert status("/health/ready/") == 200
    assert status("/health/live/", "unregistered.example.invalid") == 400
    print("PASS: non-root runtime-only web, excluded secrets/artifacts, live/ready and invalid-host rejection")
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django
    django.setup()
    from directory.models import CompanyDomain
    from django.conf import settings
    domain = CompanyDomain.objects.filter(domain__in=settings.ALLOWED_HOSTS, tenant__state="ready").first()
    if domain:
        assert status("/auth/login/", domain.domain) == 200
        print("PASS: existing tenant login page accessible; no credentials printed")
    else:
        print("LIMIT: no ready local tenant; create one interactively to test login/workflows")


if __name__ == "__main__":
    main()
