from django.test import SimpleTestCase
from scripts.run_isolated_tests import validate_database_name


class IsolatedRunnerTests(SimpleTestCase):
    def test_requires_distinct_bounded_rebuild_test_database(self):
        self.assertEqual(validate_database_name("test_optics_rebuild_egs_registry"), "test_optics_rebuild_egs_registry")
        for value in ("optics_rebuild_dev", "test_optics_rebuild_dev", "legacy", "test_optics_rebuild_x;DROP", "test_optics_rebuild_"+"x"*43, "test_optics_rebuild_", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_database_name(value)
