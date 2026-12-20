"""Local SDK process boundary. Reports are semantic and redact provider output."""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from django.db import connection
from .fiscal_xml import _binary


class SDKUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class SDKResult:
    exit_code: int
    global_result: str | None
    stages: dict
    codes: tuple
    protocol_valid: bool

    @property
    def passed(self):
        return self.protocol_valid and self.exit_code == 0 and self.global_result == "PASSED" and all(
            self.stages.get(stage) == "PASSED" for stage in ("XSD", "EN", "KSA", "PIH")) and all(value == "PASSED" for value in self.stages.values()) and not self.codes


def parse_sdk_output(output, exit_code):
    if not isinstance(output, str) or len(output) > 2_000_000 or type(exit_code) is not int:
        return SDKResult(-1, None, {}, (), False)
    globals_ = re.findall(r"^.*\bInvoiceValidationService\s+-\s+\*+\s+GLOBAL VALIDATION RESULT\s*=\s*(PASSED|FAILED)\s*$", output, re.M)
    matches = re.findall(r"^.*\bValidationProcessorImpl\s+-\s+\[([A-Z][A-Z0-9_-]{0,30})\]\s+validation result\s*:\s*(PASSED|FAILED)\s*$", output, re.M)
    stages = dict(matches)
    codes = tuple(dict.fromkeys(re.findall(r"\bCODE\s*:\s*([A-Za-z][A-Za-z0-9_-]{0,79})(?=,|\s|$)", output)))[:128]
    return SDKResult(exit_code, globals_[0] if len(globals_) == 1 else None, stages, codes,
        len(globals_) == 1 and len(matches) == len(stages) and bool(matches))


def bundle_info(sdk_root):
    root = Path(sdk_root).resolve()
    try:
        version = json.loads((root/"Apps/global.json").read_text(encoding="utf-8-sig"))["version"]
        if not isinstance(version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
            raise ValueError
        files = dict(cli=root/f"Apps/cli-{version}-jar-with-dependencies.jar", xsd=root/"Data/Schemas/xsds/UBL2.1/xsd/maindoc/UBL-Invoice-2.1.xsd",
            en=root/"Data/Rules/schematrons/CEN-EN16931-UBL.xsl", ksa=root/"Data/Rules/schematrons/20210819_ZATCA_E-invoice_Validation_Rules.xsl", usage=root/"Configuration/usage.txt")
        hashes = {key: hashlib.sha256(path.read_bytes()).hexdigest() for key, path in files.items()}
        schemas = root/"Data/Schemas"
        tree = [(path.relative_to(schemas).as_posix(), hashlib.sha256(path.read_bytes()).hexdigest()) for path in sorted(schemas.rglob("*.xsd"))]
        hashes["xsd_tree"] = hashlib.sha256(json.dumps(tree, separators=(",", ":")).encode()).hexdigest()
    except (OSError, ValueError, TypeError, KeyError):
        raise SDKUnavailable("SDK bundle missing, incomplete or unsupported; verification blocked.") from None
    return root, version, files, hashes


def validate_xml(xml, *, sdk_root, java, previous_hash, certificate=None, timeout=45):
    if connection.in_atomic_block:
        raise SDKUnavailable("SDK execution is forbidden inside a database transaction.")
    if not isinstance(xml, bytes) or not 1 <= len(xml) <= 2_000_000 or type(timeout) is not int or not 1 <= timeout <= 60:
        raise ValueError("Bounded XML bytes and timeout are required.")
    try:
        content = xml.decode("utf-8")
    except UnicodeError:
        raise ValueError("Only UTF-8 XML is supported.") from None
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", content, re.I):
        raise ValueError("DTD and entity declarations are forbidden.")
    _binary(previous_hash, hash_value=True)
    if certificate is not None and (not isinstance(certificate, str) or not 1 <= len(certificate) <= 100_000 or not re.fullmatch(r"[A-Za-z0-9+/=\r\n]+", certificate)):
        raise ValueError("A bounded base64 public certificate is required.")
    root, version, files, hashes = bundle_info(sdk_root)
    java = Path(java).resolve()
    if not java.is_file():
        raise SDKUnavailable("Java runtime missing; SDK verification blocked.")
    with TemporaryDirectory(prefix="optics-sdk-") as directory:
        work = Path(directory)
        (work/"invoice.xml").write_bytes(xml)
        (work/"pih.txt").write_text(previous_hash, encoding="utf-8")
        if certificate is not None:
            (work/"certificate.txt").write_text(certificate, encoding="ascii")
        config = dict(xsdPath=str(files["xsd"]), enSchematron=str(files["en"]), zatcaSchematron=str(files["ksa"]), certPath=str(work/"certificate.txt") if certificate else "", privateKeyPath="", certPassword="",
            pihPath=str(work/"pih.txt"), inputPath=str(work), usagePathFile=str(files["usage"]))
        (work/"config.json").write_text(json.dumps(config), encoding="utf-8")
        env = dict(os.environ, FATOORA_HOME=str(root), SDK_CONFIG=str(work/"config.json"))
        try:
            process = subprocess.run([str(java), "-jar", str(files["cli"]), "--globalVersion", version, "-validate", "-invoice", str(work/"invoice.xml")],
                cwd=work, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)
        except (OSError, subprocess.TimeoutExpired):
            raise SDKUnavailable("SDK process could not complete; verification blocked. Raw process output suppressed.") from None
        result = parse_sdk_output(process.stdout+process.stderr, process.returncode)
    return result, dict(version=version, sha256=hashes)
