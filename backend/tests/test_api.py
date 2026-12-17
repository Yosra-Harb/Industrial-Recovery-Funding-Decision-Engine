from __future__ import annotations

import unittest

from iroe.api import app
from iroe.catalog import get_policy_template, list_policy_templates


class ApiSurfaceTests(unittest.TestCase):
    def test_preview_only_surface_is_explicit(self) -> None:
        paths = {route.path for route in app.routes}
        self.assertIn("/v1/evaluations/preview", paths)
        self.assertNotIn("/v1/evaluations/official", paths)
        self.assertNotIn("/v1/decisions/approve", paths)
        self.assertNotIn("/v1/budgets/commit", paths)

    def test_bundled_policy_templates_are_valid(self) -> None:
        templates = list_policy_templates()
        self.assertEqual(2, len(templates))
        for item in templates:
            definition = get_policy_template(item["programme_code"])
            self.assertEqual(item["policy_version"], definition.policy_version)


if __name__ == "__main__":
    unittest.main()

