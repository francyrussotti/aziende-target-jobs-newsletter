"""Test offline: python -m unittest mappa.test_mappa"""
import unittest

from mappa.leggi_bacheche import a_parigi


class Parigi(unittest.TestCase):
    def caso(self, atteso, location, paese=""):
        self.assertEqual(a_parigi({"location": location, "paese": paese}), atteso, (location, paese))

    def test_si(self):
        for loc, p in [("Paris", ""), ("Paris, France", ""), ("Paris, FR", ""), ("London / Paris", "GB"), ("Paris", "FR"),
                       ("Levallois-Perret, France", ""), ("Massy", "FR"), ("New York; Paris", ""), ("Île-de-France", ""),
                       ("Courbevoie, Île-de-France, France", "FR"), ("La Défense", "FR")]:
            self.caso(True, loc, p)

    def test_no(self):
        for loc, p in [("Paris, TX", ""), ("Paris, Texas, United States", "US"), ("San Francisco, CA 94107", ""),
                       ("Saint-Denis, Réunion, France", "FR"), ("Versailles, KY", ""), ("Lyon, France", "FR"),
                       ("Remote", ""), ("", ""), ("Dallas 75201", "US"), ("Paris", "US"), ("Vincennes", "US")]:
            self.caso(False, loc, p)


if __name__ == "__main__":
    unittest.main()
