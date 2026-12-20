import base64
from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase
from scripts import verification_resources as resources


class VerificationResourceTests(SimpleTestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.file = self.root/'tool'; self.file.write_bytes(b'synthetic executable placeholder')

    def test_explicit_invalid_tool_or_root_never_falls_back_and_is_redacted(self):
        for key, call in (
            ('OSM_REBUILD_QA_OPENSSL', lambda: resources.tool('openssl')),
            ('OSM_REBUILD_QA_JAVA', lambda: resources.tool('java')),
            ('OSM_REBUILD_QA_SDK_ROOT', resources.sdk_root),
            ('OSM_REBUILD_QA_REFERENCE_ROOT', resources.reference_root),
        ):
            for invalid in ('', 'relative-sensitive-path', str(self.root/'absent-sensitive-path')):
                with self.subTest(key=key, value=invalid), patch.dict(resources.os.environ, {key: invalid}, clear=True), patch.object(resources.shutil, 'which') as fallback:
                    with self.assertRaises(resources.ResourceUnavailable) as caught:
                        call()
                    self.assertEqual(str(caught.exception), key)
                    fallback.assert_not_called()

    def test_explicit_tools_and_directories_and_missing_path_resolution(self):
        with patch.dict(resources.os.environ, {'OSM_REBUILD_QA_JAVA': str(self.file), 'OSM_REBUILD_QA_SDK_ROOT': str(self.root)}, clear=True):
            self.assertEqual(resources.tool('java'), self.file.resolve())
            self.assertEqual(resources.sdk_root(), self.root.resolve())
        with patch.object(resources, 'os', SimpleNamespace(environ={}, name='posix')), patch.object(resources.shutil, 'which', return_value=None):
            with self.assertRaises(resources.ResourceUnavailable): resources.tool('openssl')
        with self.assertRaises(resources.ResourceUnavailable): resources.tool('unknown-sensitive-value')

    def test_native_command_preserves_argument_boundaries_and_has_no_docker_dependency(self):
        with patch.dict(resources.os.environ, {'OSM_REBUILD_QA_ENGINE': 'native'}, clear=True), patch.object(resources.shutil, 'which') as which:
            self.assertEqual(resources.engine_command('pdm', 'run', 'python', 'manage.py', 'canonical_signed_info'),
                             [sys.executable, str(resources.APP_ROOT/'manage.py'), 'canonical_signed_info'])
            script = "print('literal; $not-a-shell')"
            self.assertEqual(resources.engine_command('pdm', 'run', 'python', '-c', script), [sys.executable, '-c', script])
            self.assertEqual(resources.engine_command('/usr/bin/xmlsec1', '--version'), ['/usr/bin/xmlsec1', '--version'])
            with self.assertRaises(resources.ResourceUnavailable): resources.engine_command('arbitrary-command')
            which.assert_not_called()

    def test_compose_requires_explicit_valid_env_file_and_docker(self):
        values = {'OSM_REBUILD_QA_ENGINE': 'compose', 'OSM_REBUILD_QA_COMPOSE_ENV': str(self.file)}
        with patch.dict(resources.os.environ, values, clear=True), patch.object(resources.shutil, 'which', return_value='docker-test'):
            args = resources.engine_command('pdm', 'run', 'python', '-c', 'literal payload')
            self.assertEqual(args[:4], ['docker-test', 'compose', '--env-file', str(self.file.resolve())])
            self.assertEqual(args[-6:], ['web', 'pdm', 'run', 'python', '-c', 'literal payload'])
        with patch.dict(resources.os.environ, values, clear=True), patch.object(resources.shutil, 'which', return_value=None):
            with self.assertRaisesMessage(resources.ResourceUnavailable, 'QA_DOCKER'): resources.engine_command('x')
        for mode in ('', 'sensitive-invalid-mode'):
            with patch.dict(resources.os.environ, {'OSM_REBUILD_QA_ENGINE': mode}, clear=True):
                with self.assertRaisesMessage(resources.ResourceUnavailable, 'OSM_REBUILD_QA_ENGINE'): resources.engine_command('x')

    def fixture_contract(self):
        contract = json.loads(resources.CONTRACT.read_text())
        for name in contract['references']:
            data = ('synthetic-public-' + name).encode()
            (self.root/name).write_bytes(data)
            contract['references'][name] = hashlib.sha256(data).hexdigest()
        path = self.root/'contract.json'; path.write_text(json.dumps(contract))
        return path, contract

    def test_pins_detect_changed_sdk_reference_missing_files_and_bad_contract(self):
        contract_path, contract = self.fixture_contract()
        metadata = (self.root, contract['sdk']['version'], {}, contract['sdk']['sha256'])
        with patch.object(resources, 'CONTRACT', contract_path), patch.object(resources, 'sdk_root', return_value=self.root), patch.object(resources, 'reference_root', return_value=self.root), patch('sales.sdk_validation.bundle_info', return_value=metadata) as bundle:
            resources.check_files()
            bundle.return_value = (self.root, 'changed', {}, {})
            with self.assertRaisesMessage(resources.ResourceUnavailable, 'QA_SDK_PIN'): resources.check_files()
            bundle.return_value = metadata
            target = self.root/'xmldsig-2008.xsd'; target.write_bytes(b'changed')
            with self.assertRaisesMessage(resources.ResourceUnavailable, 'QA_REFERENCE_PIN'): resources.check_files()
            target.unlink()
            with self.assertRaisesMessage(resources.ResourceUnavailable, 'QA_REFERENCE_PIN'): resources.check_files()
            contract['references'] = {}; contract_path.write_text(json.dumps(contract))
            with self.assertRaisesMessage(resources.ResourceUnavailable, 'QA_RESOURCE_CONTRACT'): resources.check_files()
            contract_path.write_text('not json')
            with self.assertRaisesMessage(resources.ResourceUnavailable, 'QA_RESOURCE_CONTRACT'): resources.check_files()

    def test_process_failure_timeout_and_oversized_output_are_suppressed(self):
        for outcome in (OSError('sensitive path'), subprocess.TimeoutExpired('sensitive command', 30),
                        SimpleNamespace(returncode=1, stdout=b'sensitive output', stderr=b'secret'),
                        SimpleNamespace(returncode=0, stdout=b'x'*100001, stderr=b'')):
            options = {'side_effect': outcome} if isinstance(outcome, Exception) else {'return_value': outcome}
            with patch.object(resources.subprocess, 'run', **options) as run:
                with self.assertRaisesMessage(resources.ResourceUnavailable, 'QA_PROCESS'):
                    resources._run(['tool', 'argument'])
                self.assertEqual(run.call_args.kwargs['timeout'], 30)
                self.assertNotIn('shell', run.call_args.kwargs)

    def test_preflight_vector_and_tool_versions_cannot_grant_authority(self):
        expected = b'<ds:SignedInfo xmlns:ds="http://www.w3.org/2000/09/xmldsig#" a="1" b="2"><ds:X></ds:X></ds:SignedInfo>'
        report = json.dumps({'canonical_base64': base64.b64encode(expected).decode(), 'sha256': hashlib.sha256(expected).hexdigest()}).encode()
        outputs = [b'openjdk version "11.0.33"', b'OpenSSL 3.5.7', b'using libxml version 20914', b'xmlsec1 1.2.37', report]
        with patch.object(resources, 'check_files'), patch.object(resources, 'tool', return_value=self.file), patch.object(resources, 'engine_command', return_value=['synthetic']), patch.object(resources, '_run', side_effect=outputs):
            result = resources.preflight()
            self.assertEqual(result['status'], 'prerequisites_passed')
            self.assertFalse(result['can_issue_invoice'] or result['production_ready'])
        for index, bad, code in ((0, b'openjdk version "17"', 'QA_JAVA11'), (1, b'wrong', 'QA_OPENSSL'),
                                 (2, b'wrong', 'QA_XMLLINT'), (3, b'wrong', 'QA_XMLSEC'), (4, b'{}', 'QA_C14N_VECTOR')):
            values = list(outputs); values[index] = bad
            with self.subTest(code=code), patch.object(resources, 'check_files'), patch.object(resources, 'tool', return_value=self.file), patch.object(resources, 'engine_command', return_value=['synthetic']), patch.object(resources, '_run', side_effect=values):
                with self.assertRaisesMessage(resources.ResourceUnavailable, code): resources.preflight()

    def test_cli_exits_nonzero_for_blocked_resources_and_suppresses_configuration_values(self):
        for failure in (resources.ResourceUnavailable('QA_PROCESS'), ImproperlyConfigured('sensitive environment value')):
            output = StringIO()
            with patch.object(resources, 'preflight', side_effect=failure), redirect_stdout(output):
                self.assertEqual(resources.main(), 1)
            parsed = json.loads(output.getvalue())
            self.assertEqual(parsed['status'], 'blocked')
            self.assertFalse(parsed['production_ready'])
            self.assertNotIn('sensitive', output.getvalue())
