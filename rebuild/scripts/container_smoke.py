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


def detached_crypto_control():
    """Ephemeral synthetic primitive only; no supplied keys, files or issuance."""
    import base64
    from datetime import datetime, timedelta, timezone
    import hashlib
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    from sales.stamp_crypto import sign_digest, verify_digest
    now = datetime.now(timezone.utc)
    digest = hashlib.sha256(b"Synthetic container primitive only").digest()
    for curve in (ec.SECP256K1(), ec.SECP256R1()):
        key = ec.generate_private_key(curve)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Synthetic container primitive")])
        cert = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(days=1)).not_valid_after(now+timedelta(days=1)).add_extension(x509.BasicConstraints(ca=False, path_length=None), True).add_extension(x509.KeyUsage(True, False, False, False, False, False, False, False, False), True).sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.DER)
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        stamp = sign_digest(digest, private_key_pem=pem, certificate_der=cert, at=now, expected_curve=curve.name)
        proof = verify_digest(digest, base64.b64decode(stamp.signature_base64), certificate_der=cert, at=now, expected_curve=curve.name)
        assert stamp == proof and not stamp.certificate_trust_verified and not stamp.can_finalize and not stamp.production_ready
    print("PASS: two-curve detached crypto roundtrip; no certificate trust or issuance authority")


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
    detached_crypto_control()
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
