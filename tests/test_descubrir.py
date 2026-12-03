import unittest
from datetime import datetime, timezone

import descubrir


class DiscoverTests(unittest.TestCase):
    def test_interleave_alternates_and_keeps_leftovers(self):
        self.assertEqual(descubrir.interleave([1, 2, 3], ["a"]), [1, "a", 2, 3])
        self.assertEqual(descubrir.interleave([], []), [])
        self.assertEqual(descubrir.interleave([1]), [1])

    def test_modrinth_hit_maps_known_tags_only(self):
        item = descubrir.from_modrinth({"project_id": "x", "title": "T", "categories": ["fabric", "utility", "optimization"]})
        self.assertEqual(item["tags"], ["Utilidad", "Optimización"])
        self.assertEqual(item["source"], "modrinth")

    def test_age(self):
        now = datetime(2026, 12, 3, tzinfo=timezone.utc)
        self.assertEqual(descubrir.age_seconds("2026-12-02T00:00:00Z", now), 86400)
        self.assertIsNone(descubrir.age_seconds("nope"))


if __name__ == "__main__":
    unittest.main()
