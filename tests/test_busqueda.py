import unittest

import busqueda


class FindTests(unittest.TestCase):
    def test_matches_each_kind_and_ignores_empty(self):
        result = busqueda.find("sod", {"a": "Survival", "b": "Sodium pack"}, [("a", "sodium-0.5.jar"), ("b", "lithium.jar")])
        self.assertEqual([kind for kind, *_ in result], ["instance", "mod"])
        self.assertEqual(result[1][3], "a")
        self.assertEqual(busqueda.find("  ", {"a": "x"}, []), [])
        self.assertEqual(busqueda.find("TEMA", {}, [])[0][:2], ("setting", "Tema"))


if __name__ == "__main__":
    unittest.main()
