"""Development-only synthetic signing controls, not production certificate handling."""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from django.db import connection
from .sdk_validation import SDKUnavailable, bundle_info


def sign_synthetic_control(xml, *, sdk_root, java, openssl, legacy_time_control=False):
    if connection.in_atomic_block:
        raise SDKUnavailable("Synthetic SDK signing is forbidden inside a database transaction.")
    root, version, files, hashes = bundle_info(sdk_root)
    if legacy_time_control:
        # Explicit isolated compatibility specimen, never the canonical UTC XML.
        from xml.etree import ElementTree as ET
        from .fiscal_xml import NS
        specimen = ET.fromstring(xml)
        time = specimen.find("cbc:IssueTime", NS)
        time.text = time.text.removesuffix("Z")
        # The SDK inserts prefixed ext nodes; preserve the otherwise unused binding.
        specimen.set("xmlns:ext", "urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2")
        xml = ET.tostring(specimen, encoding="utf-8", xml_declaration=True)
    if not Path(java).is_file() or not Path(openssl).is_file():
        raise SDKUnavailable("Java/OpenSSL missing; synthetic signing verification blocked.")
    with TemporaryDirectory(prefix="optics-synthetic-sign-") as directory:
        work = Path(directory)
        key, cert = work/"key.pem", work/"cert.pem"
        try:
            for args in (("ecparam", "-name", "secp256k1", "-genkey", "-noout", "-out", str(key)),
                ("req", "-new", "-x509", "-key", str(key), "-sha256", "-days", "1", "-subj", "/CN=Synthetic QA/O=Optics QA/C=SA", "-out", str(cert))):
                process = subprocess.run([str(Path(openssl).resolve()), *args], cwd=work, capture_output=True, timeout=30, check=False)
                if process.returncode:
                    raise SDKUnavailable("Synthetic key generation failed; process output suppressed.")
            for source, destination in ((key, work/"key.txt"), (cert, work/"certificate.txt")):
                destination.write_text("".join(line.strip() for line in source.read_text(encoding="ascii").splitlines() if not line.startswith("-----")), encoding="ascii")
            certificate = (work/"certificate.txt").read_text(encoding="ascii")
            config = dict(xsdPath=str(files["xsd"]), enSchematron=str(files["en"]), zatcaSchematron=str(files["ksa"]),
                certPath=str(work/"certificate.txt"), privateKeyPath=str(work/"key.txt"), certPassword="", pihPath=str(work/"pih.txt"), inputPath=str(work), usagePathFile=str(files["usage"]))
            (work/"config.json").write_text(json.dumps(config), encoding="utf-8")
            (work/"invoice.xml").write_bytes(xml)
            env = dict(os.environ, FATOORA_HOME=str(root), SDK_CONFIG=str(work/"config.json"))
            process = subprocess.run([str(Path(java).resolve()), "-jar", str(files["cli"]), "--globalVersion", version, "-sign", "-invoice", str(work/"invoice.xml"), "-signedInvoice", str(work/"signed.xml")],
                cwd=work, env=env, capture_output=True, timeout=45, check=False)
            if process.returncode or not (work/"signed.xml").is_file():
                raise SDKUnavailable("SDK synthetic signing did not produce a document; raw output suppressed.")
            signed = (work/"signed.xml").read_bytes()
            if not 1 <= len(signed) <= 2_000_000:
                raise SDKUnavailable("SDK synthetic signed document exceeded bounds.")
            return signed, certificate, hashlib.sha256(base64.b64decode(certificate, validate=True)).hexdigest()
        except (OSError, subprocess.TimeoutExpired):
            raise SDKUnavailable("Synthetic signing could not complete; raw process output suppressed.") from None
