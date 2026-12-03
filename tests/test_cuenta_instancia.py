from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cuenta_instancia as ci  # noqa: E402


class AccountPerInstanceTests(unittest.TestCase):
    def test_options(self):
        self.assertEqual(ci.options(["Sofi"], "Alex"), [("", "Predeterminada"), ("microsoft", "Alex · Microsoft"),
                                                      ("offline:Sofi", "Sofi · Offline")])
        self.assertEqual(ci.options([], None), [("", "Predeterminada")])

    def test_resolve(self):
        self.assertEqual(ci.resolve("", ["Sofi"], True, True, "Mati"), (True, "Mati"))
        self.assertEqual(ci.resolve("offline:Sofi", ["Sofi"], True, True, "Mati"), (False, "Sofi"))
        self.assertEqual(ci.resolve("microsoft", [], True, False, "Mati"), (True, "Mati"))

    def test_missing_account_falls_back_to_default(self):
        self.assertEqual(ci.resolve("offline:Borrada", ["Sofi"], True, False, "Mati"), (False, "Mati"))
        self.assertEqual(ci.resolve("microsoft", [], False, False, "Mati"), (False, "Mati"))


if __name__ == "__main__":
    unittest.main()
