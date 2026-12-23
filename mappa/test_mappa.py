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


class Unione(unittest.TestCase):
    """Un giro parziale non perde i portali letti prima."""
    def test_giro_parziale(self):
        import gzip, json, os, tempfile
        from pathlib import Path
        from unittest import mock
        import giornaliera as g
        from mappa import leggi_bacheche as lb
        testo = "We are looking for a person to join the team and you will work with our partners. " * 12
        o = {"titolo": "Innovation Consultant", "location": "Paris, France", "paese": "FR", "remoto": False, "data": "2026-12-20", "testo": testo}
        def giro(d, ats, uscita, precedente):
            b = {"ats": ats, "slug": "a", "nome": "Acme " + ats, "origine": "x", "esito": "ok", "totale": 1,
                 "parigi": [{**o, "url": f"https://x/{ats}"}], "francia": []}
            os.makedirs(f"{d}/l-{ats}")
            with gzip.open(f"{d}/l-{ats}/{ats}.json.gz", "wt") as f:
                json.dump([b], f)
            lb.filtra(f"{d}/l-{ats}", f"{d}/{uscita}", f"{d}/{precedente}")
        if not os.path.exists(os.path.join(g.FILTRO_DIR, "config.yaml")):
            self.skipTest("manca jobs-aggregator")
        with tempfile.TemporaryDirectory() as d:
            giro(d, "lever", "uno", "niente")
            giro(d, "ashby", "due", "uno")
            self.assertEqual({r["ats"] for r in lb.leggi_csv(Path(d) / "due/bacheche_lette.csv")}, {"lever", "ashby"})
            self.assertEqual({r["ats"] for r in lb.leggi_csv(Path(d) / "due/annunci.csv.gz")}, {"lever", "ashby"})
            self.assertEqual({x["ats"] for x in json.loads((Path(d) / "due/annunci_adatti.json").read_text())}, {"lever", "ashby"})


if __name__ == "__main__":
    unittest.main()
