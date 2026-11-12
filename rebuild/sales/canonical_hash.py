"""Bounded ZATCA transform and C14N1.1 hashing, not signature or schema validation."""
import base64
from dataclasses import dataclass, field
import hashlib
from io import BytesIO
import re
from pathlib import Path
import subprocess
from xml.dom import Node
from xml.parsers.expat import ExpatError
from xml.etree.ElementTree import ParseError
from defusedxml.minidom import parseString
from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import iterparse
from django.db import connection
from .fiscal_xml import NS


C14N11 = "http://www.w3.org/2006/12/xml-c14n11"
EXT = "urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2"
MAX_XML = 2_000_000


class CanonicalizerUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class InvoiceHash:
    source_sha256: str
    canonical_sha256: str
    invoice_hash: str
    canonical_size: int
    engine_version: str
    engine_sha256: str
    algorithm: str = field(default=C14N11, init=False)
    production_ready: bool = field(default=False, init=False)


def _parse(xml, expected_root=None):
    if not isinstance(xml, bytes) or not 1 <= len(xml) <= MAX_XML:
        raise ValueError("Bounded UTF-8 XML bytes are required.")
    try:
        xml.decode("utf-8")
        depth, elements = 0, 0
        for event, element in iterparse(BytesIO(xml), events=("start", "end"), forbid_dtd=True, forbid_entities=True, forbid_external=True):
            if event == "start":
                depth += 1
                elements += 1
                if depth > 64 or elements > 10_000:
                    raise ValueError("XML structure exceeds supported bounds.")
            else:
                depth -= 1
                element.clear()
        document = parseString(xml, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except (UnicodeError, ExpatError, ParseError, DefusedXmlException, ValueError):
        raise ValueError("Invalid or forbidden XML; raw parser details suppressed.") from None
    try:
        if document.version not in (None, "1.0") or (document.encoding and document.encoding.upper().replace("-", "") != "UTF8"):
            raise ValueError("Only XML1.0 and UTF-8 are supported.")
        root = document.documentElement
        if (root.namespaceURI, root.localName) != (expected_root or (NS[""], "Invoice")):
            raise ValueError("The explicitly supported XML root is required.")
        stack, count = [(document, 0)], 0
        while stack:
            node, depth = stack.pop()
            count += 1
            if depth > 64 or count > 30_000:
                raise ValueError("XML structure exceeds supported bounds.")
            stack.extend((child, depth+1) for child in node.childNodes)
        return document
    except Exception:
        document.unlink()
        raise


def _text(node):
    result, stack = [], [node]
    while stack:
        current = stack.pop()
        if current.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE):
            result.append(current.data)
        stack.extend(reversed(current.childNodes))
    return "".join(result)


def _excluded(node):
    if node.nodeType == Node.COMMENT_NODE:
        return True
    if node.nodeType != Node.ELEMENT_NODE:
        return False
    if (node.namespaceURI, node.localName) in ((EXT, "UBLExtensions"), (NS["cac"], "Signature")):
        return True
    return (node.namespaceURI, node.localName) == (NS["cac"], "AdditionalDocumentReference") and any(
        child.nodeType == Node.ELEMENT_NODE and (child.namespaceURI, child.localName) == (NS["cbc"], "ID") and _text(child) == "QR"
        for child in node.childNodes)


def filtered_invoice_xml(xml):
    document = _parse(xml)
    try:
        stack = [document]
        while stack:
            parent = stack.pop()
            for child in list(parent.childNodes):
                if _excluded(child):
                    parent.removeChild(child)
                    child.unlink()
                else:
                    stack.append(child)
        return document.toxml(encoding="utf-8")
    finally:
        document.unlink()


def _canonical_bytes(xml, *, executable="/usr/bin/xmllint", timeout=10):
    if connection.in_atomic_block:
        raise CanonicalizerUnavailable("Canonicalization is forbidden inside a database transaction.")
    if type(timeout) is not int or not 1 <= timeout <= 30:
        raise ValueError("A bounded canonicalization timeout is required.")
    filtered = filtered_invoice_xml(xml)
    return _run_canonicalizer(filtered, executable=executable, timeout=timeout)


def canonical_signed_info(xml, *, executable="/usr/bin/xmllint", timeout=10):
    """C14N1.1 for a bounded standalone, context-bound ds:SignedInfo only."""
    return _canonical_signature_element(xml, executable=executable, timeout=timeout,
        root_name=("http://www.w3.org/2000/09/xmldsig#", "SignedInfo"))


def canonical_signed_properties(xml, *, executable="/usr/bin/xmllint", timeout=10):
    return _canonical_signature_element(xml, executable=executable, timeout=timeout,
        root_name=("http://uri.etsi.org/01903/v1.3.2#", "SignedProperties"))


def _canonical_signature_element(xml, *, executable, timeout, root_name):
    if connection.in_atomic_block:
        raise CanonicalizerUnavailable("Canonicalization is forbidden inside a database transaction.")
    if type(timeout) is not int or not 1 <= timeout <= 30:
        raise ValueError("A bounded canonicalization timeout is required.")
    document = _parse(xml, expected_root=root_name)
    try:
        stack = [document.documentElement]
        while stack:
            parent = stack.pop()
            for child in list(parent.childNodes):
                if child.nodeType == Node.COMMENT_NODE:
                    parent.removeChild(child)
                    child.unlink()
                else:
                    stack.append(child)
        fragment = document.documentElement.toxml(encoding="utf-8")
    finally:
        document.unlink()
    return _run_canonicalizer(fragment, executable=executable, timeout=timeout, expected_root=root_name)


def _run_canonicalizer(filtered, *, executable, timeout, expected_root=None):
    if connection.in_atomic_block:
        raise CanonicalizerUnavailable("Canonicalization is forbidden inside a database transaction.")
    if type(timeout) is not int or not 1 <= timeout <= 30:
        raise ValueError("A bounded canonicalization timeout is required.")
    engine = Path(executable)
    if not engine.is_file():
        raise CanonicalizerUnavailable("C14N1.1 engine missing; verification blocked.")
    try:
        version = subprocess.run([str(engine), "--version"], capture_output=True, timeout=timeout, check=False)
        match = re.search(rb"using libxml version ([0-9]{3,8})\b", version.stdout+version.stderr)
        if version.returncode or not match:
            raise CanonicalizerUnavailable("Canonicalization engine version could not be verified.")
        result = subprocess.run([str(engine), "--nonet", "--c14n11", "-"], input=filtered, capture_output=True, timeout=timeout, check=False)
        if result.returncode or not 1 <= len(result.stdout) <= MAX_XML or result.stdout.startswith(b"<?xml "):
            raise CanonicalizerUnavailable("C14N1.1 engine did not return bounded canonical XML; raw output suppressed.")
        checked = _parse(result.stdout, expected_root=expected_root)
        checked.unlink()
        return result.stdout, match[1].decode("ascii"), hashlib.sha256(engine.read_bytes()).hexdigest()
    except (OSError, subprocess.TimeoutExpired, ValueError):
        raise CanonicalizerUnavailable("Canonicalization could not complete; raw output suppressed.") from None


def canonical_invoice_hash(xml, *, executable="/usr/bin/xmllint", timeout=10):
    canonical, version, engine_hash = _canonical_bytes(xml, executable=executable, timeout=timeout)
    digest = hashlib.sha256(canonical).digest()
    return InvoiceHash(hashlib.sha256(xml).hexdigest(), digest.hex(), base64.b64encode(digest).decode("ascii"), len(canonical), version, engine_hash)
