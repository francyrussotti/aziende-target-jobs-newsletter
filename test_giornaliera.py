"""Test offline della mail giornaliera: nessuna rete, nessuna email.
Il filtro è quello vero: serve la cartella di jobs-aggregator (FILTRO_DIR).
Avvio:  python -m unittest -v test_giornaliera
"""
import json
import os
import re
import tempfile
import types
import unittest
from unittest import mock

import giornaliera as g
import linkedin
import newsletter as nl
import raccolta_parigi as rp

OGGI = "2026-12-23"
STAT = {"letti": 10, "letti_lista": 4, "letti_parigi": 6, "escluse": 0, "problemi": []}
LUNGO = "We build great products for our customers across Europe and we are growing fast. " * 12


def offerta(titolo, azienda="Acme", sede="Paris", testo=None, lista=False, open=False, url=None):
    o = {"titolo": titolo, "azienda": azienda, "sede": sede, "url": url or f"https://x.it/{azienda}/{titolo}",
         "data": "", "lista": lista, "open": open}
    o["id"] = nl.job_id(azienda, o)
    if testo is not None:
        o["testo"] = testo
    return o


class TestDescrizione(unittest.TestCase):
    def test_anni_richiesti(self):
        for testo, atteso in [
            ("You have 2+ years of experience in customer success", 2),
            ("3-5 years of experience in partnerships", 3),
            ("Minimum 8 years' experience in sales", 8),
            ("At least five years of relevant experience", 5),
            ("Experience: 4 to 6 years in SaaS", 4),
            ("Over the past 10 years our company gained experience", None),
            ("We have 15 years of experience in space", None),
            ("A 2 years contract in Paris", None),
            ("5–8 years in partner success or consulting delivery", 5),
            ("You have 4 to 6 years in B2B SaaS, including at least 3 in partnerships", 4),
            ("5+ years closing complex SaaS deals", 5),
            ("800 MW remain to be secured over the next five years.", None),
            ("your data may be retained for 2 years from our last exchange", None),
            ("Fluent in Italian", None),
        ]:
            self.assertEqual(g.anni_richiesti(testo), atteso, testo)

    def test_requisito_lingua_citato(self):
        r = g.requisito_lingua("Join us.\nYou are fluent in English and Italian.\nFrench is a plus.\nParis office")
        self.assertEqual(r, ["You are fluent in English and Italian.", "French is a plus."])
        self.assertEqual(g.requisito_lingua("We serve the Italian market from Paris"), [])

    def test_francese_obbligatorio(self):
        for frase, atteso in [
            ("Fluency in English and French are essential, other languages would be advantages for example Spanish", True),
            ("You’re fluent in English and French, other languages are a plus.", True),
            ("Native or bilingual level fluency French business-level English proficiency.", True),
            ("Fluent English, and professional French preferred.", False),
            ("professional French strongly preferred (a significant share of our base is French-speaking).", False),
            ("Being an advanced English speaker is a must, and if you speak Spanish, French, Italian, or Portuguese, it will be a plus.", False),
            ("Fluent in English; French is a plus", False),
            ("Fluent in English and/or French", False),
            ("Professional experience in the French market", False),
        ]:
            self.assertEqual(bool(g.francese_obbligatorio(frase)), atteso, frase)


class TestScelta(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.filtro = g.carica_filtro()

    def scegli(self, offerte, viste=None):
        return g.scegli(offerte, self.filtro, {} if viste is None else viste, OGGI)

    def test_sezioni(self):
        r = {o["titolo"]: o["sezione"] for o in self.scegli([
            offerta("Partnerships Manager"),
            offerta("Account Manager Italian Market"),
            offerta("Strategy Analyst"),
            offerta("Strategic Project Manager Italy"),
            offerta("People Onboarding Specialist"),
            offerta("Consultant", azienda="Novaspace", lista=True, open=True),
            offerta("Innovation Consultant", sede="Milan"),
            offerta("Innovation Consultant Berlin", sede="Berlin"),
            offerta("Software Engineer"),
            offerta("Partnerships Intern")])}
        self.assertEqual(r, {"Partnerships Manager": "parigi", "Account Manager Italian Market": "parigi",
                             "Strategy Analyst": "dubbie",
                             "Strategic Project Manager Italy": "parigi", "People Onboarding Specialist": "dubbie",
                             "Consultant": "parigi",
                             "Innovation Consultant": "ripiego"})

    def test_una_volta_sola(self):
        viste = {}
        o = offerta("Partnerships Manager")
        self.assertEqual(len(self.scegli([o], viste)), 1)
        self.assertEqual(self.scegli([o], viste), [])
        # Ripubblicata con un altro link mentre la prima è ancora aperta
        self.assertEqual(self.scegli([o, offerta("Partnerships Manager", url="https://y.it/2")], viste), [])

    def test_doppione_tra_bacini_vince_la_lista(self):
        r = self.scegli([offerta("Partnerships Manager", "Aircall"),
                         offerta("Partnerships Manager", "Aircall SAS", lista=True, url="https://z.it/1")])
        self.assertEqual([o["lista"] for o in r], [True])


class TestApprofondisci(unittest.TestCase):
    def prova(self, testo):
        o = {**offerta("Partnerships Manager", testo=testo), "sezione": "parigi", "ambiti": ["x"], "dubbi": []}
        return g.approfondisci([o])

    def test_francese_obbligatorio_fuori(self):
        tenute, escluse = self.prova(LUNGO + "\nYou are fluent in French and English.")
        self.assertEqual((len(tenute), len(escluse)), (0, 1))

    def test_francese_gradito_resta(self):
        tenute, _ = self.prova(LUNGO + "\nFluent in English. French is a plus.")
        self.assertIn("French is a plus", g.testo_lingua(tenute[0]))

    def test_troppa_esperienza_in_fondo(self):
        tenute, _ = self.prova(LUNGO + "\nYou bring 8+ years of experience in sales.")
        self.assertEqual((tenute[0]["sezione"], tenute[0]["anni"]), ("dubbie", 8))

    def test_testo_mancante_dichiarato(self):
        with mock.patch.object(g.tf, "descrizione", return_value=""):
            tenute, _ = self.prova("")
        self.assertEqual(g.testo_lingua(tenute[0]), "non verificata")
        self.assertIn("non leggibile", g.testo_debole(tenute[0]))


class TestEmail(unittest.TestCase):
    def test_html_e_oggetto(self):
        o = {**offerta("Partnerships <Manager>", testo=""), "sezione": "parigi", "ambiti": ["mercato italiano"],
             "dubbi": [], "lingua": ["Fluent in English"], "letto": True, "anni": 2}
        html = g.genera_html([o], STAT)
        self.assertIn("Partnerships &lt;Manager&gt;", html)
        self.assertIn("«Fluent in English»", html)
        self.assertIn("1 nuova offerta", g.oggetto([o]))

    def test_ordine_e_motivi(self):
        base = {**offerta("X"), "anni": None, "letto": True, "dubbi": []}
        bdr = {**base, "titolo": "BDR", "ambiti": ["mercato italiano"], "dubbi": ["mercato italiano ma vendita diretta («bdr»): ripiego"]}
        spazio = {**base, "titolo": "Consultant", "ambiti": ["spazio"]}
        am = {**base, "titolo": "AM", "ambiti": ["mercato italiano"]}
        self.assertEqual([o["titolo"] for o in sorted([bdr, am, spazio], key=g.ordine)], ["Consultant", "AM", "BDR"])
        self.assertEqual(g.leggibile("pubblicata il 2026-10-12: annuncio vecchio?"), "pubblicata il 12/10/2026, forse vecchia")
        self.assertEqual(g.leggibile("«enterprise»: verificare il livello"), "livello forse alto («enterprise»)")

    def test_vuota(self):
        self.assertIn("Nessuna offerta nuova oggi", g.genera_html([], STAT))
        self.assertIn("nessuna offerta nuova", g.oggetto([]))


class TestRun(unittest.TestCase):
    """Una mail al giorno; storico salvato solo se la mail è partita."""

    def lancia(self, seen, invio="ok", argv=(), parigi=None):
        parigi = parigi or {"offerte": [{"titolo": "Partnerships Manager", "azienda": "Acme", "location": "Paris",
                                         "url": "https://x.it/1", "testo": LUNGO}], "conteggi": {}, "errori": {}}
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "seen.json")
            with open(f, "w") as h:
                json.dump(seen, h)
            filtro = g.carica_filtro()
            with mock.patch.object(nl, "SEEN_FILE", f), mock.patch.object(nl, "raccogli", return_value=[]), \
                 mock.patch.object(g, "leggi_parigi", return_value=parigi), \
                 mock.patch.object(g, "carica_filtro", return_value=filtro), \
                 mock.patch.object(g, "ANTEPRIMA_FILE", os.path.join(d, "a.html")), \
                 mock.patch.object(nl, "invia_email", return_value=invio) as invia, \
                 mock.patch.object(g.sys, "argv", ["giornaliera.py", *argv]):
                try:
                    g.main()
                    codice = 0
                except SystemExit as e:
                    codice = e.code
            with open(f) as h:
                return codice, invia.call_count, json.load(h)

    def test_invia_e_salva(self):
        codice, invii, seen = self.lancia({"ids": {}})
        self.assertEqual((codice, invii, len(seen["proposte"])), (0, 1, 1))
        self.assertEqual(self.lancia(seen)[1], 0)           # secondo avvio nello stesso giorno

    def test_invio_fallito_non_salva(self):
        codice, _, seen = self.lancia({"ids": {}}, invio="auth")
        self.assertEqual(codice, 1)
        self.assertNotIn("proposte", seen)

    def test_anteprima_non_invia(self):
        codice, invii, seen = self.lancia({"ids": {}}, argv=["--anteprima"])
        self.assertEqual((codice, invii), (0, 0))
        self.assertNotIn("ultimo_invio", seen)

    def test_linkedin_rotto_la_mail_parte(self):
        with mock.patch.object(linkedin, "leggi", return_value=([], "credito Apify finito")):
            codice, invii, _ = self.lancia({"ids": {}})
        self.assertEqual((codice, invii), (0, 1))

    def test_linkedin_doppione_vince_il_sito(self):
        o = {"titolo": "Partnerships Manager", "azienda": "Acme", "location": "Paris",
             "url": "https://linkedin.com/1", "testo": LUNGO}
        with mock.patch.object(linkedin, "leggi", return_value=([o], "")):
            self.assertEqual(self.lancia({"ids": {}})[:2], (0, 1))
        r = g.scegli(g.candidate_parigi({"offerte": [{**o, "url": "https://x.it/1"}, o]}), g.carica_filtro(), {}, OGGI)
        self.assertEqual([x["url"] for x in r], ["https://x.it/1"])

    def test_rete_caduta(self):
        codice, invii, _ = self.lancia({"ids": {}}, parigi={"offerte": [], "conteggi": {}, "errori": {"x": "y"}})
        self.assertEqual((codice, invii), (1, 0))


class TestLinkedin(unittest.TestCase):
    ANNUNCIO = {"title": "Partnerships Manager", "companyName": "Acme", "location": "Paris, Île-de-France, France",
                "link": "https://fr.linkedin.com/jobs/view/123?trk=x", "postedAt": "2026-12-23",
                "descriptionText": "Testo", "jobPosterName": "Nome Privato", "jobPosterProfileUrl": "https://x"}

    def leggi(self, status=200, dati=None, errore=None):
        r = mock.Mock(status_code=status, ok=status < 400, json=lambda: dati)
        with mock.patch.object(linkedin.requests, "post", return_value=r, side_effect=errore) as post:
            return linkedin.leggi("chiave-finta"), post

    def test_senza_token_saltato(self):
        with mock.patch.object(linkedin.requests, "post") as post:
            self.assertEqual(linkedin.leggi(""), (None, ""))
        post.assert_not_called()

    def test_tetti_e_niente_dati_personali(self):
        (offerte, errore), post = self.leggi(201, [self.ANNUNCIO] * 40)
        self.assertEqual((len(offerte), errore), (15, ""))
        self.assertNotIn("Nome Privato", json.dumps(offerte))
        self.assertEqual(offerte[0]["url"], "https://fr.linkedin.com/jobs/view/123")
        k = post.call_args.kwargs
        self.assertEqual((k["params"]["maxItems"], k["params"]["maxTotalChargeUsd"]), (15, 0.04))
        self.assertLessEqual(k["json"]["limitPerSource"] * len(k["json"]["urls"]), 15)
        self.assertNotIn("chiave-finta", post.call_args.args[0] + str(k["params"]))

    def test_errori_dichiarati(self):
        self.assertEqual(self.leggi(402)[0], ([], "credito Apify finito"))
        self.assertEqual(self.leggi(401)[0], ([], "chiave Apify non valida"))
        self.assertIn("Timeout", self.leggi(errore=linkedin.requests.Timeout())[0][1])
        self.assertIn("non riconosciuta", self.leggi(200, [{"altro": 1}])[0][1])
        self.assertIn("credito Apify finito", g.genera_html([], {**STAT, "linkedin": "credito Apify finito"}))


class TestRaccoltaParigi(unittest.TestCase):
    def test_timeout_riprovato(self):
        get = mock.Mock(side_effect=[rp.requests.Timeout(), "ok"])
        self.assertEqual(rp.con_riprove(get, attese=(0, 0))("https://x.it", timeout=1), "ok")
        get = mock.Mock(side_effect=rp.requests.Timeout())
        with self.assertRaises(rp.requests.Timeout):
            rp.con_riprove(get, attese=(0, 0))("https://x.it")

    def test_descrizione_conservata_e_fonte_rotta(self):
        m = types.SimpleNamespace(pulisci_html=lambda t: t, passa_filtri=lambda t, l, d: d == "testo lungo",
                                  _TITOLO_ESCLUSO=re.compile("senior", re.I),
                                  _FRANCESE_NEL_TITOLO=re.compile("french", re.I),
                                  _con_azienda=lambda o, s, n: {**o, "azienda": n, "azienda_id": s},
                                  is_paris_location=lambda l: True, requires_french_hard=lambda t: False,
                                  LEVER_SLUGS=["acme"])

        def buona():
            m.passa_filtri("T", "Paris", "testo lungo")
            return [m._con_azienda({"titolo": "T"}, "acme", "Acme")]

        def rotta():
            raise ValueError("x")
        for _, f in rp.FONTI:
            setattr(m, f, buona if f == "scrape_lever" else rotta)
        r = rp.raccogli(m)
        self.assertEqual(r["offerte"][0]["testo"], "testo lungo")
        self.assertEqual((r["conteggi"], len(r["errori"])), ({"Lever": 1}, len(rp.FONTI) - 1))
        self.assertIn("insiderone", m.LEVER_SLUGS)
        italiano = "Siamo alla ricerca di una persona che si occupi dei nostri clienti in Italia e della crescita. " * 6
        self.assertTrue(m.passa_filtri("Account Manager Italian Market", "Paris", italiano))
        self.assertFalse(m.passa_filtri("Senior Account Manager Italian Market", "Paris", italiano))
        self.assertFalse(m.passa_filtri("Account Manager", "Paris", "Wir suchen " * 60))


if __name__ == "__main__":
    unittest.main()
