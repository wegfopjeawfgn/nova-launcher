import unittest

import estado


class VersionTests(unittest.TestCase):
    def test_split(self):
        self.assertEqual(estado.split_version("Paper 1.21.11"), ("Paper", "1.21.11"))
        self.assertEqual(estado.split_version("1.20.4"), ("", "1.20.4"))
        self.assertEqual(estado.split_version("Spigot"), ("Spigot", ""))
        self.assertEqual(estado.split_version(""), ("", ""))

    def test_compatible(self):
        self.assertTrue(estado.compatible("Paper 1.21.11", "1.21.11"))
        self.assertFalse(estado.compatible("Spigot 1.20.4", "1.21.11"))
        self.assertIsNone(estado.compatible("Velocity", "1.21.11"))


if __name__ == "__main__":
    unittest.main()
