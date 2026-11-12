"""Independent local SDK hash comparison boundary; no keys or certificates loaded."""
import base64
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from django.db import connection
from .canonical_hash import filtered_invoice_xml
from .sdk_validation import SDKUnavailable, bundle_info


def parse_sdk_hash(output, exit_code):
    if not isinstance(output, str) or len(output) > 2_000_000 or type(exit_code) is not int or exit_code != 0:
        raise SDKUnavailable("SDK hash result unavailable; raw output suppressed.")
    matches = re.findall(r"^.*\bHashGenerationService\s+-\s+\*+\s+INVOICE HASH\s*=\s*([A-Za-z0-9+/]{43}=)\s*$", output, re.M)
    if len(matches) != 1 or re.search(r"\b(?:ERROR|Exception|FAILED)\b", output):
        raise SDKUnavailable("SDK hash protocol failed; raw output suppressed.")
    try:
        value = base64.b64decode(matches[0], validate=True)
    except ValueError:
        raise SDKUnavailable("SDK hash encoding invalid.") from None
    if len(value) != 32 or base64.b64encode(value).decode("ascii") != matches[0]:
        raise SDKUnavailable("SDK hash is not a canonical SHA256 digest.")
    return matches[0]


def sdk_invoice_hash(xml, *, sdk_root, java, timeout=45):
    if connection.in_atomic_block:
        raise SDKUnavailable("SDK hash execution is forbidden inside a database transaction.")
    if type(timeout) is not int or not 1 <= timeout <= 60:
        raise ValueError("A bounded SDK timeout is required.")
    filtered_invoice_xml(xml)  # Security/bounds check; the SDK receives original bytes unchanged.
    root, version, files, hashes = bundle_info(sdk_root)
    java = Path(java).resolve()
    if not java.is_file():
        raise SDKUnavailable("Java runtime missing; hash comparison blocked.")
    with TemporaryDirectory(prefix="optics-sdk-hash-") as directory:
        work = Path(directory)
        (work/"invoice.xml").write_bytes(xml)
        config = dict(xsdPath=str(files["xsd"]), enSchematron=str(files["en"]), zatcaSchematron=str(files["ksa"]),
            certPath="", privateKeyPath="", certPassword="", pihPath=str(work/"pih.txt"), inputPath=str(work), usagePathFile=str(files["usage"]))
        (work/"config.json").write_text(json.dumps(config), encoding="utf-8")
        (work/"pih.txt").write_text("", encoding="ascii")
        try:
            result = subprocess.run([str(java), "-jar", str(files["cli"]), "--globalVersion", version, "-generateHash", "-invoice", str(work/"invoice.xml")],
                cwd=work, env=dict(os.environ, FATOORA_HOME=str(root), SDK_CONFIG=str(work/"config.json")), capture_output=True,
                text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)
        except (OSError, subprocess.TimeoutExpired):
            raise SDKUnavailable("SDK hash execution could not complete; raw output suppressed.") from None
    return parse_sdk_hash(result.stdout+result.stderr, result.returncode), dict(version=version, sha256=hashes)
