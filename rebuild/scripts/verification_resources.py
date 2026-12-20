"""QA-only tool/resource resolution. Never enables fiscal or production gates."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

APP_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = APP_ROOT.parent
CONTRACT = REPO_ROOT / 'docs/rebuild/verification/RESOURCES.json'


class ResourceUnavailable(RuntimeError):
    """Only a fixed code is exposed; no paths, env values or child output."""


def _path(value, code, *, directory=False):
    try:
        path = Path(value)
        if not value or not path.is_absolute():
            raise ValueError
        path = path.resolve(strict=True)
        if not (path.is_dir() if directory else path.is_file()):
            raise ValueError
        return path
    except (OSError, ValueError, TypeError):
        raise ResourceUnavailable(code) from None


def _resource(key, default):
    return _path(os.environ.get(key, str(default)), key, directory=True)


def sdk_root():
    return _resource('OSM_REBUILD_QA_SDK_ROOT', REPO_ROOT/'zatca-envoice-sdk-203/zatca-envoice-sdk-203')


def reference_root():
    return _resource('OSM_REBUILD_QA_REFERENCE_ROOT', APP_ROOT/'.tools/zatca-reference')


def tool(name):
    if name not in ('java', 'openssl'):
        raise ResourceUnavailable('QA_TOOL_UNKNOWN')
    key = 'OSM_REBUILD_QA_' + name.upper()
    if key in os.environ:
        return _path(os.environ[key], key)
    found = shutil.which(name)
    if found:
        return _path(found, key)
    if os.name == 'nt':
        candidates = (sorted((APP_ROOT/'.tools/java11').glob('*/bin/java.exe')) if name == 'java'
                      else [Path('C:/Program Files/Git/usr/bin/openssl.exe')])
        candidates = [p for p in candidates if p.is_file()]
        if len(candidates) == 1:
            return _path(str(candidates[0]), key)
    raise ResourceUnavailable(key)


def engine_command(*args):
    mode = os.environ.get('OSM_REBUILD_QA_ENGINE', 'compose' if os.name == 'nt' else 'native')
    if mode == 'native':
        if args[:3] == ('pdm', 'run', 'python'):
            rest = list(args[3:])
            if rest and rest[0] == 'manage.py':
                rest[0] = str(APP_ROOT/'manage.py')
            return [sys.executable, *rest]
        if args and args[0] in ('/usr/bin/xmllint', '/usr/bin/xmlsec1'):
            return list(args)
        raise ResourceUnavailable('QA_NATIVE_COMMAND')
    if mode != 'compose':
        raise ResourceUnavailable('OSM_REBUILD_QA_ENGINE')
    docker = shutil.which('docker')
    if not docker:
        raise ResourceUnavailable('QA_DOCKER')
    env_file = _path(os.environ.get('OSM_REBUILD_QA_COMPOSE_ENV', str(APP_ROOT/'.env')), 'QA_COMPOSE_ENV')
    return [docker, 'compose', '--env-file', str(env_file), '-f', str(APP_ROOT/'compose.yaml'), 'exec', '-T', 'web', *args]


def check_files():
    from sales.sdk_validation import bundle_info, SDKUnavailable
    try:
        contract = json.loads(CONTRACT.read_text(encoding='utf-8'))
        if contract['version'] != 1 or set(contract['references']) != {
            'xades132-201601.xsd', 'xmldsig-2008.xsd', 'security-standard-20230519.pdf'
        }:
            raise ValueError
        _, version, _, hashes = bundle_info(sdk_root())
        if dict(version=version, sha256=hashes) != contract['sdk']:
            raise ResourceUnavailable('QA_SDK_PIN')
        references = reference_root()
        for name, expected in contract['references'].items():
            path = _path(str(references/name), 'QA_REFERENCE_PIN')
            if path.stat().st_size > 4_000_000 or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ResourceUnavailable('QA_REFERENCE_PIN')
    except ResourceUnavailable:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError, SDKUnavailable):
        raise ResourceUnavailable('QA_RESOURCE_CONTRACT') from None


def _run(command, *, data=None):
    try:
        result = subprocess.run([str(x) for x in command], input=data, capture_output=True, timeout=30, check=False)
        if result.returncode or len(result.stdout) + len(result.stderr) > 100_000:
            raise ValueError
        return result.stdout + result.stderr
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise ResourceUnavailable('QA_PROCESS') from None


def preflight():
    check_files()
    if not re.search(rb'version "11(?:\.|\")', _run([tool('java'), '-version'])):
        raise ResourceUnavailable('QA_JAVA11')
    if not _run([tool('openssl'), 'version']).startswith(b'OpenSSL '):
        raise ResourceUnavailable('QA_OPENSSL')
    if b'libxml' not in _run(engine_command('/usr/bin/xmllint', '--version')):
        raise ResourceUnavailable('QA_XMLLINT')
    if b'xmlsec1' not in _run(engine_command('/usr/bin/xmlsec1', '--version')):
        raise ResourceUnavailable('QA_XMLSEC')
    source = b'<ds:SignedInfo xmlns:ds="http://www.w3.org/2000/09/xmldsig#" b="2" a="1"><!--removed--><ds:X/></ds:SignedInfo>'
    expected = b'<ds:SignedInfo xmlns:ds="http://www.w3.org/2000/09/xmldsig#" a="1" b="2"><ds:X></ds:X></ds:SignedInfo>'
    try:
        report = json.loads(_run(engine_command('pdm', 'run', 'python', 'manage.py', 'canonical_signed_info'), data=source))
        if base64.b64decode(report['canonical_base64'], validate=True) != expected or report['sha256'] != hashlib.sha256(expected).hexdigest():
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise ResourceUnavailable('QA_C14N_VECTOR') from None
    return {'status': 'prerequisites_passed', 'sdk_version': '3.0.8', 'can_issue_invoice': False, 'production_ready': False}


def main():
    from django.core.exceptions import ImproperlyConfigured
    try:
        os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
        import django
        django.setup()
        print(json.dumps(preflight()))
        return 0
    except ResourceUnavailable as error:
        print(json.dumps({'status': 'blocked', 'code': str(error), 'production_ready': False}))
        return 1
    except (ImproperlyConfigured, ValueError):
        print(json.dumps({'status': 'blocked', 'code': 'QA_APP_CONFIGURATION', 'production_ready': False}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
