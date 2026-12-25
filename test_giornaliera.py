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

import fonti as tf
import giornaliera as g
import linkedin
import mail
import organizzazioni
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
            ("You are fluent both French and English - another European language is a strong plus", True),
            ("Strong written and verbal communication skills in both French and English", True),
            ("MUST HAVE: Excellent communication skills, verbal & written in French & and English.", True),
            ("with fluent English (essential, as much of our work is in English) and very good French fluency", True),
            ("French is a strong plus for our partner base.", False),
            ("Excellent oral and written communication skills in English (mandatory) and French (nice-to-have)", False),
            ("Professional proficiency in an additional language relevant to the markets covered, particularly French or Spanish .", False),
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
            offerta("Business Analyst"),
            offerta("Strategic Project Manager Italy"),
            offerta("People Onboarding Specialist"),
            offerta("Consultant", azienda="Novaspace", lista=True, open=True),
            offerta("Innovation Consultant", sede="Milan"),
            offerta("Innovation Consultant Berlin", sede="Berlin"),
            offerta("Software Engineer"),
            offerta("Partnerships Intern")])}
        self.assertEqual(r, {"Partnerships Manager": "parigi", "Account Manager Italian Market": "parigi",
                             "Strategy Analyst": "parigi", "Business Analyst": "dubbie",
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

    def test_ripubblicata_dopo_la_chiusura(self):
        viste = {}
        self.scegli([offerta("Account Manager - Italian Market", "Aircall.io, Inc.", "Paris Office")], viste)
        for titolo in ("Account Manager Italian Market (M/F/X)", "Account Manager, Italian Market - Paris"):
            self.assertEqual(self.scegli([offerta(titolo, "Aircall", url="https://linkedin.com/9")], viste), [], titolo)
        self.assertEqual(len(self.scegli([offerta("Partnerships Manager", "Aircall")], viste)), 1)

    def test_altra_citta_non_nasconde_parigi(self):
        viste = {}
        self.assertEqual(len(self.scegli([offerta("Innovation Consultant", sede="Milan")], viste)), 1)
        self.assertEqual(self.scegli([offerta("Innovation Consultant", sede="Milan", url="https://y.it/3")], viste), [])
        self.assertEqual(len(self.scegli([offerta("Innovation Consultant", url="https://y.it/4")], viste)), 1)
        self.assertEqual(self.scegli([offerta("Innovation Consultant", sede="Milan", url="https://y.it/5")], viste), [])

    def test_scelta_da_fra_in_cima_una_volta(self):
        o = {**offerta("Customer Operations Manager", "Streem Energy"), "scelta": ["energia"]}
        viste = {}
        r = self.scegli([offerta("Customer Operations Manager", "Streem Energy", url="https://y.it/mappa"), o], viste)
        self.assertEqual([(x["sezione"], x["ambiti"]) for x in r], [("parigi", ["energia"])])
        self.assertEqual(mail.dividi([{**r[0], "lingua": None, "letto": False}])[0][0]["titolo"], o["titolo"])
        self.assertEqual(self.scegli([o], viste), [])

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
        self.assertIn("French is a plus", mail.testo_lingua(tenute[0]))

    def test_troppa_esperienza_in_fondo(self):
        tenute, _ = self.prova(LUNGO + "\nYou bring 8+ years of experience in sales.")
        self.assertEqual((tenute[0]["sezione"], tenute[0]["anni"]), ("dubbie", 8))

    def test_vendita_in_fondo(self):
        quota = g.carica_filtro().par["quota_nel_testo"]
        def sezione(ambito, testo, dubbi=()):
            o = {**offerta("Ruolo", testo=LUNGO + testo), "sezione": "parigi", "ambiti": [ambito], "dubbi": list(dubbi)}
            return g.approfondisci([o], quota)[0][0]["sezione"]
        self.assertEqual(sezione("customer success", "You own a quota and close renewals."), "vendita")
        self.assertEqual(sezione("customer success", "You help clients adopt the product."), "parigi")
        self.assertEqual(sezione("progetti e fondi", "You track revenue targets across teams."), "parigi")
        self.assertEqual(sezione("mercato italiano", "", ["mercato italiano ma vendita diretta («sdr»): ripiego"]), "vendita")

    def test_testo_mancante_dichiarato(self):
        with mock.patch.object(g.tf, "descrizione", return_value=""):
            tenute, _ = self.prova("")
        self.assertEqual(mail.testo_lingua(tenute[0]), "non verificata")
        self.assertIn("non leggibile", mail.testo_debole(tenute[0]))


class TestEmail(unittest.TestCase):
    def test_html_e_oggetto(self):
        o = {**offerta("Partnerships <Manager>", testo=""), "sezione": "parigi", "ambiti": ["mercato italiano"],
             "dubbi": [], "lingua": ["Fluent in English"], "letto": True, "anni": 2}
        html = mail.genera_html([o], STAT)
        self.assertIn("Partnerships &lt;Manager&gt;", html)
        self.assertIn(">Inglese", html)
        self.assertIn(mail.NOME, html)
        self.assertEqual(mail.oggetto([o]), f"{mail.NOME}: 1 annuncio (Acme)")

    def test_ordine_e_motivi(self):
        base = {**offerta("X"), "anni": None, "letto": True, "lingua": [], "dubbi": []}
        spazio = {**base, "titolo": "Consultant", "ambiti": ["spazio"]}
        am = {**base, "titolo": "AM", "ambiti": ["mercato italiano"]}
        progetti = {**base, "titolo": "PM", "ambiti": ["bandi e fondi"]}
        self.assertEqual([o["titolo"] for o in sorted([am, spazio, progetti], key=mail.ordine)], ["PM", "Consultant", "AM"])
        self.assertEqual(mail.leggibile("pubblicata il 2026-10-12: annuncio vecchio?"), "annuncio vecchio")
        self.assertEqual(mail.leggibile("«enterprise»: verificare il livello"), "livello forse alto")

    def test_vuota(self):
        self.assertIn("Niente di nuovo oggi", mail.genera_html([], STAT))
        self.assertIn("niente di nuovo oggi", mail.oggetto([]))

    def test_lingua_breve(self):
        for frasi, atteso in [
            (None, ("Lingua da verificare", True)),
            ([], ("Lingua non indicata", True)),
            (["Fluency in Italian and English are mandatory.", "Fluency in French is a plus."],
             ("Italiano e inglese, francese gradito", False)),
            (["You are fully fluent in English (French would be a plus)"], ("Inglese, francese gradito", False)),
            (["Fluent in English, and professional French preferred"], ("Inglese, francese gradito", False)),
            (["Being an advanced English speaker is a must, and if you speak Spanish, French, Italian, or Portuguese, it will be a plus."],
             ("Inglese", False)),
            (["French lessons offered"], ("Lingua da verificare", True)),
        ]:
            self.assertEqual(mail.lingua_breve({"lingua": frasi}), atteso, frasi)

    def base(self, **k):
        return {**offerta(k.get("titolo", "X")), "sezione": "parigi", "ambiti": ["customer success"], "dubbi": [], "lingua": [],
                "letto": True, "anni": None, **k}

    def test_ordine_per_data(self):
        offerte = [self.base(titolo=d or "senza", data=d) for d in ("2026-10-01", "", "2026-12-20", "2025-11-30")]
        scelti, gruppi = mail.dividi(offerte)
        self.assertEqual([o["titolo"] for o in scelti], ["2026-12-20", "2026-10-01", "2025-11-30", "senza"])
        self.assertEqual(gruppi, [])
        with mock.patch.object(mail, "adesso", return_value=mail.datetime(2026, 12, 23)):
            self.assertEqual([mail.quando(o) for o in scelti],
                             ["pubblicato il 20/12", "pubblicato il 01/10", "pubblicato il 30/11/2025", "data non indicata"])
            self.assertEqual(mail.quando(self.base(data="2026-10-01", data_tipo="aggiornamento")), "aggiornato il 01/10")

    def test_pochi_nella_mail_gli_altri_nella_pagina(self):
        offerte = [self.base(titolo=f"Ruolo {i}") for i in range(14)] + [
            self.base(titolo="Consulente", ambiti=["innovation consulting"]), self.base(titolo="Project Manager", ambiti=["progetti e fondi"]),
            self.base(titolo="Altrove", sezione="ripiego", sede="Milan"), self.base(titolo="Venditore", sezione="vendita"),
            self.base(titolo="Incerto [x]", sezione="dubbie")]
        scelti, gruppi = mail.dividi(offerte)
        self.assertEqual(len(scelti), mail.MAX_ANNUNCI)
        self.assertIn("Consulente", [o["titolo"] for o in scelti])
        self.assertEqual(len(scelti) + sum(len(g) for _, g in gruppi), len(offerte))      # nessuno perso
        pagina = mail.pagina_altri(offerte)
        for titolo in ("Project Manager", "Altrove", "Venditore", "Incerto"):
            self.assertIn(titolo, pagina)
        html = mail.genera_html(offerte, STAT)
        self.assertIn("10 annunci per te e 9 poco probabili", html)
        for titolo in ("Project Manager", "Altrove", "Venditore", "Incerto [x]"):         # chiesto da Fra il 25/12: anche nella mail
            self.assertIn(titolo, html.split(">Poco probabili<")[1])
        self.assertNotIn("Vedi altri", html)
        molti = mail.genera_html([self.base(titolo=f"Ruolo {i} " + "x" * 60, sezione="dubbie", url="https://x.it/" + "u" * 150) for i in range(45)], STAT)
        self.assertIn("Vedi altri 15 annunci poco probabili", molti)
        self.assertLess(len(molti.encode()), 60_000)
        self.assertIn("solo annunci poco probabili", mail.oggetto(offerte[-1:]))
        self.assertEqual(mail.pagina_altri(offerte[:3]), "")

    def test_fatti_sotto_azienda_e_gruppi(self):
        """Chiesto da Fra il 25/12: criteri di scarto in alto, poco probabili per motivo e con la data."""
        o = self.base(titolo="Officer", azienda="Acme", anni=4, scadenza="2027-01-11", data="2026-12-20", data_tipo="pubblicazione",
                      dettagli={"compiti": ["Coordinate the grants"], "requisiti": ["4 years of experience"], "condizioni": []})
        dubbie = [self.base(titolo="Vecchio", sezione="dubbie", data="2026-11-30", data_tipo="pubblicazione", dubbi=["titolo generico («advisor»): ambito non chiaro"]),
                  self.base(titolo="Esperto", sezione="dubbie", anni=7), self.base(titolo="Onu", sezione="dubbie", dubbi=["livello P-3, all'ONU di norma 5 anni di esperienza"]),
                  self.base(titolo="Venditore", sezione="vendita"), self.base(titolo="Altrove", sezione="ripiego", sede="Milan", anni=8)]
        with mock.patch.object(mail, "adesso", return_value=mail.datetime(2026, 12, 25)):
            html = mail.genera_html([o] + dubbie, STAT)
        self.assertLess(html.index("almeno 4 anni di esperienza · scadenza 11/01/2027"), html.index("Cosa si fa"))
        self.assertEqual([(n, [x["titolo"] for x in g]) for n, g in mail.dividi([o] + dubbie)[1]],
                         [("Da verificare", ["Vecchio"]), ("Troppa esperienza", ["Onu", "Esperto"]), ("Vendita", ["Venditore"]), ("Fuori Parigi", ["Altrove"])])
        self.assertIn("pubblicato il 30/11", html)
        self.assertNotIn("non si capisce", html)
        self.assertNotIn("titolo generico", html.lower())

    def test_inglese_o_francese(self):
        for testo, atteso in [("Excellent English or French language skills and \nGood knowledge of the other language is an asset \nAPPLICATION", "Inglese o francese, l'altra gradita"),
                              ("Fluency in one of the two OECD official languages (English and French) and a knowledge of, or a willingness to learn, the other.", "Inglese o francese, l'altra da imparare"),
                              ("The working languages of the Agency are English and French. A good knowledge of one of these is required. Another", "Inglese o francese"),
                              ("Fluent in English and French.", ""), ("Working knowledge of both languages (English and French) would be an asset.", "")]:
            self.assertEqual(g.inglese_o_francese(testo), atteso, testo)
        self.assertEqual(organizzazioni.scadenza_nel_testo("Closing Date \nApplications will close on 24 January 2027 (23h59 CET)."), "2027-01-24")
        self.assertEqual(organizzazioni.scadenza_nel_testo("Start date: 1 February 2027"), "")

    def test_titoli_puliti(self):
        for grezzo, atteso in [("Campaign Program Manager (F/H/NB)", "Campaign Program Manager"), ("[Paris] Investment Analyst", "Investment Analyst"),
                               ("Strategy Consultant (entry-level) - Paris Office", "Strategy Consultant (entry-level)"),
                               ("Project Manager - Indirect Distribution F/M/X", "Project Manager - Indirect Distribution")]:
            self.assertEqual(mail.titolo_breve(grezzo), atteso)


class TestRun(unittest.TestCase):
    """Una mail al giorno; storico salvato solo se la mail è partita."""

    def lancia(self, seen, invio="ok", argv=(), parigi=None, mappa=None, enti=None):
        parigi = parigi or {"offerte": [{"titolo": "Partnerships Manager", "azienda": "Acme", "location": "Paris",
                                         "url": "https://x.it/1", "testo": LUNGO}], "conteggi": {}, "errori": {}}
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "seen.json")
            with open(f, "w") as h:
                json.dump(seen, h)
            filtro = g.carica_filtro()
            with mock.patch.object(nl, "SEEN_FILE", f), mock.patch.object(nl, "raccogli", return_value=[]), \
                 mock.patch.object(g, "leggi_parigi", return_value=parigi), \
                 mock.patch.object(g.promettenti, "leggi", return_value=(mappa or [], [], 0)), \
                 mock.patch.object(g.organizzazioni, "leggi", return_value=enti or ([], {}, {})), \
                 mock.patch.object(g.date_annunci, "dalla_pagina", return_value=("", "")), \
                 mock.patch.object(g, "carica_filtro", return_value=filtro), \
                 mock.patch.object(g, "ANTEPRIMA_FILE", os.path.join(d, "a.html")), \
                 mock.patch.object(g, "ULTIMA_FILE", os.path.join(d, "ultima.json")), \
                 mock.patch.object(g, "IN_ATTESA_FILE", os.path.join(d, "attesa.json")), \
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
        self.assertEqual((codice, invii, len(seen["proposte"])), (0, 1, 2))          # link + azienda e titolo
        self.assertEqual(self.lancia(seen)[1], 0)           # secondo avvio nello stesso giorno

    def test_due_giorni_nessuna_ripetizione(self):
        """Tutte le fonti, LinkedIn e annunci in attesa compresi: il secondo giorno la mail è vuota."""
        o = {"titolo": "Innovation Consultant", "azienda": "Beta", "location": "Paris", "url": "https://linkedin.com/2", "testo": LUNGO}
        attesa = {**o, "azienda": "Gamma", "url": "https://linkedin.com/3"}
        domani = g.adesso() + g.timedelta(days=1)
        with mock.patch.object(linkedin, "leggi", return_value=([o], "")), \
             mock.patch.object(g, "in_attesa", return_value=[attesa]), \
             mock.patch.object(mail, "genera_html", wraps=mail.genera_html) as html:
            mappa = [{**o, "azienda": "Delta", "url": "https://jobs.lever.co/delta/4", "azienda_id": "AZ-000001"}]
            fallito = self.lancia({"ids": {}}, invio="rete", mappa=mappa)[2]
            seen = self.lancia(fallito, mappa=mappa)[2]
            with mock.patch.object(g, "adesso", return_value=domani):
                self.assertEqual(self.lancia(seen, mappa=mappa)[:2], (0, 1))
        self.assertEqual([len(c.args[0]) for c in html.call_args_list], [4, 4, 0])

    def test_mappa_rotta_o_azienda_tolta(self):
        with mock.patch.object(mail, "genera_html", wraps=mail.genera_html) as html:
            with mock.patch.object(g.promettenti, "tolte", return_value={"acme"}):
                self.assertEqual(self.lancia({"ids": {}})[:2], (0, 1))
        self.assertEqual(len(html.call_args.args[0]), 0)

    def test_pagina_scritta_solo_se_la_mail_parte(self):
        tante = {"offerte": [{"titolo": f"Partnerships Manager {i}", "azienda": f"Acme{i}", "location": "Paris",
                              "url": f"https://x.it/{i}", "testo": LUNGO} for i in range(200)], "conteggi": {}, "errori": {}}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(g, "PAGINE_DIR", os.path.join(d, "annunci")):
            self.lancia({"ids": {}}, invio="rete", parigi=tante)
            self.assertFalse(os.path.exists(g.PAGINE_DIR))
            self.lancia({"ids": {}}, parigi=tante)
            with open(os.path.join(g.PAGINE_DIR, os.listdir(g.PAGINE_DIR)[0])) as f:
                self.assertEqual(f.read().count("https://x.it/"), 190)

    def test_rimanda_stessi_annunci(self):
        o = {**offerta("Consulente"), "sezione": "parigi", "ambiti": ["spazio"], "dubbi": [], "lingua": [], "letto": True, "anni": None}
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "ultima.json")
            with open(f, "w") as h:
                json.dump({"offerte": [o], "stat": STAT}, h)
            with mock.patch.object(g, "ULTIMA_FILE", f), mock.patch.object(nl, "salva_seen") as salva, \
                 mock.patch.object(nl, "invia_email", return_value="ok") as invia, mock.patch.object(g.sys, "argv", ["x", "--rimanda"]):
                g.main()
        self.assertIn("Consulente", invia.call_args.args[0])
        salva.assert_not_called()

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


class TestDate(unittest.TestCase):
    def completa(self, pagina, **o):
        o = {"url": "https://x.it/1", "data": "", **o}
        with mock.patch.object(g.date_annunci.tf, "_get", return_value=mock.Mock(text=pagina)):
            g.date_annunci.completa([o], "2026-12-23")
        return o["data"], o["data_tipo"]

    def test_vecchio(self):
        o = {"url": "", "data": "2026-09-01", "dubbi": ["x", "pubblicata il 2026-08-01: annuncio vecchio?"]}
        g.date_annunci.completa([o], "2026-12-23")
        self.assertEqual(o["dubbi"], ["x", "pubblicata il 2026-09-01: annuncio vecchio?"])

    def test_date(self):
        ld = '<script type="application/ld+json">{"@type":"JobPosting","datePosted":"%s"}</script>'
        self.assertEqual(self.completa(ld % "2026-12-01T10:00:00Z"), ("2026-12-01", "pubblicazione"))
        self.assertEqual(self.completa('<meta itemprop="datePosted" content="2026-11-30">'), ("2026-11-30", "pubblicazione"))
        self.assertEqual(self.completa(ld % "2026-12-23"), ("2026-12-23", "aggiornamento"))    # rinnovata a ogni visita?
        self.assertEqual(self.completa(ld % "2027-01-01"), ("", ""))
        self.assertEqual(self.completa("niente"), ("", ""))
        self.assertEqual(self.completa("", data="2026-12-20"), ("2026-12-20", "pubblicazione"))
        self.assertEqual(self.completa("niente", data="2026-12-20", data_tipo="aggiornamento"), ("2026-12-20", "aggiornamento"))


class TestPromettenti(unittest.TestCase):
    def test_lettura(self):
        from mappa import leggi_bacheche as lb
        o = lambda sede, url: {"titolo": "Consultant", "location": sede, "paese": "FR", "url": url, "data": ""}
        elenco = [{"id": "AZ-000001", "nome": "Delta", "bacheche": [{"ats": "lever", "slug": "delta"}]},
                  {"id": "AZ-000002", "nome": "Rotta", "bacheche": [{"ats": "ashby", "slug": "rotta"}]}]

        def aperti(ats, slug):
            if slug == "rotta":
                raise lb.tf.FonteErrore("HTTP 500")
            return [o("Massy, France", "u1"), o("Lyon, France", "u2")]
        with mock.patch.object(g.promettenti, "elenco", return_value=elenco), mock.patch.object(lb, "annunci_aperti", aperti):
            offerte, mancate, lette = g.promettenti.leggi()
        self.assertEqual([(x["azienda"], x["url"], x["location"]) for x in offerte], [("Delta", "u1", "Massy, France, Paris")])
        self.assertEqual((mancate, lette), (["Rotta"], 1))

    def test_link_workable(self):
        from mappa import leggi_bacheche as lb
        o = {"titolo": "Consultant", "location": "Paris", "paese": "FR", "url": "https://apply.workable.com/j/AB12", "data": ""}
        elenco = [{"id": "AZ-000001", "nome": "Homa", "bacheche": [{"ats": "workable", "slug": "homa-games"}]}]
        with mock.patch.object(g.promettenti, "elenco", return_value=elenco), \
                mock.patch.object(lb, "annunci_aperti", return_value=[o]):
            self.assertEqual(g.promettenti.leggi()[0][0]["url"], "https://apply.workable.com/homa-games/j/AB12")

    def test_valido(self):
        v = lambda titolo, data="2026-12-01": g.promettenti.valido(titolo, data, "2026-12-23")
        self.assertTrue(v("Business Developer"))
        self.assertTrue(v("Business Developer", ""))
        self.assertFalse(v("Venture Capital Event Volunteer"))
        self.assertFalse(v("Business Developer", "2025-12-01"))


class TestOrganizzazioni(unittest.TestCase):
    """OCSE, ESA, agenzie UE e ONU a Parigi. Titoli e gradi veri del 24/12/2026."""

    def offerta(self, titolo, grado="", contratto="", scadenza="", ente="UNESCO"):
        return organizzazioni._offerta(ente, titolo, "https://x.org/" + titolo, "Paris, France", scadenza=scadenza, grado=grado, contratto=contratto)

    def test_date(self):
        for testo, prima, attesa in [("21/1/2027", False, "2027-01-21"), ("Dec 30, 2026", False, "2026-12-30"),
                                     ("1/25/2027 (MM/DD/YYYY) at 11:59pm UTC", True, "2027-01-25"), ("3/1/2027", False, "2027-01-03"),
                                     ("2027-01-22T12:00:00Z", False, "2027-01-22"), ("until filled", False, "")]:
            self.assertEqual(organizzazioni.data_iso(testo, prima), attesa, testo)

    def test_livello(self):
        si = [("Associate Grants Officer - EU", "P-1/P-2"), ("PROGRAMME MANAGEMENT OFFICER, P3", "P-3"),
              ("Consultant: Partnerships & Visibility", "Level 1 - Junior"), ("Communication Officer", "FG III"), ("Programme Officer", "")]
        no = [("Executive Assistant", "G-6"), ("Legal Adviser / Director", "D-2"), ("Senior Programme Specialist", "P-5"),
              ("Environmental Affairs Intern", "I-1"), ("Regional Industry Manager", "GH"), ("Internship Programme", ""),
              ("Seconded national expert (SNE)", "")]
        for titolo, grado in si:
            self.assertTrue(organizzazioni.adatto(self.offerta(titolo, grado), "2026-12-24"), titolo)
        for titolo, grado in no:
            self.assertFalse(organizzazioni.adatto(self.offerta(titolo, grado), "2026-12-24"), titolo)
        self.assertFalse(organizzazioni.adatto(self.offerta("Programme Officer", scadenza="2026-12-23"), "2026-12-24"))

    def test_sezioni_e_doppioni(self):
        """Titolo tipico di questi enti ma senza ambito: tra i meno adatti. Lo stesso posto su LinkedIn non torna."""
        enti = [self.offerta("Associate Grants Officer - EU", "P-1/P-2"), self.offerta("Supervision Officer", ente="ESMA"),
                self.offerta("Programme Manager – Partnerships", ente="OCSE"), self.offerta("Head of Division", ente="OCSE")]
        social = {"titolo": "Programme Manager – Partnerships", "azienda": "OECD - OCDE", "location": "Paris", "url": "https://linkedin.com/9"}
        nuove = g.scegli(g.candidate_parigi({"offerte": enti + [social]}), g.carica_filtro(), {}, "2026-12-24")
        self.assertEqual({o["azienda"] + ":" + o["sezione"] for o in nuove}, {"UNESCO:parigi", "ESMA:dubbie", "OCSE:parigi"})

    def test_francese_implicito(self):
        for frase, atteso in [("Excellent English or French language skills and good knowledge of the other language.", True),
                              ("Excellent English or French language skills and\nvery good working knowledge of the other", True),
                              ("Fluency in one of the two OECD official languages (English and French) and a knowledge of, or a willingness to learn, the other.", False),
                              ("Fluency in one of the two OECD official languages (English and French) and knowledge of the other, with a commitment to reach a good working level.", False),
                              ("Working knowledge of both OECD official languages (English and French) would be an asset.", False),
                              ("Excellent knowledge of English (spoken and written)", False)]:
            self.assertEqual(bool(organizzazioni.altra_lingua(frase)), atteso, frase)

    def test_esperienza(self):
        self.assertEqual(g.anni_richiesti("At least five to seven to years' of relevant professional experience in climate."), 5)
        self.assertEqual(g.anni_richiesti("A minimum of two (2) years of relevant professional experience."), 2)
        o = {**g.candidate_parigi({"offerte": [self.offerta("Programme Management Officer", "P-3")]})[0], "sezione": "parigi",
             "ambiti": ["progetti e fondi"], "dubbi": [], "testo": LUNGO}
        self.assertEqual(g.approfondisci([o])[0][0]["sezione"], "dubbie")

    def test_mail(self):
        o = self.offerta("Associate Grants Officer - EU", "P-1/P-2", scadenza="2027-01-21")
        with mock.patch.object(mail, "genera_html", wraps=mail.genera_html) as html, mock.patch.object(tf, "descrizione", return_value=LUNGO):
            TestRun().lancia({"ids": {}}, enti=([o], {"ESA": "HTTP 500"}, {"ONU": 1}))
        testo = mail.genera_html(*html.call_args.args)
        self.assertIn("livello P-1/P-2", testo)
        self.assertIn("Associate Grants Officer", testo)
        self.assertIn("scadenza 21/01/2027", testo)
        self.assertIn("ESA", html.call_args.args[1]["problemi"])

    def test_letture(self):
        pagina = lambda t: mock.Mock(text=t)
        esa = ('<b>1 – 2</b> of <b>2</b><tr class="data-row"><td><a href="/job/Paris-Coordinator/1/" class="jobTitle-link">Coordinator</a>'
               '<span class="jobLocation">Paris, FR</span></td></tr><tr class="data-row"><a href="/job/Noordwijk-X/2/" class="jobTitle-link">X</a></tr>')
        with mock.patch.object(tf, "_get", return_value=pagina(esa)):
            self.assertEqual([(o["titolo"], o["url"]) for o in organizzazioni.esa()], [("Coordinator", "https://jobs.esa.int/job/Paris-Coordinator/1/")])
        ue = ('<ul class="eujmp-vacancy-result__top-meta"><li>European Banking Authority (EBA)</li><li>All departments</li></ul>'
              '<a href="/jobs/x_en">Policy Expert</a><ul><li><i class="location-icon"></i>Paris, France</li></ul>'
              '<ul class="bottom-meta"><li>AD 5</li><li>Temporary staff</li><li>Application deadline <time datetime="2027-01-22T12:00:00Z"></time></li></ul>')
        with mock.patch.object(tf, "_get", side_effect=[pagina(ue), pagina("")]):
            o = organizzazioni.agenzie_ue()[0]
        self.assertEqual((o["azienda"], o["grado"], o["scadenza"], o["url"]),
                         ("European Banking Authority (EBA)", "AD 5", "2027-01-22", "https://eu-careers.europa.eu/jobs/x_en"))
        with mock.patch.object(tf, "_get", return_value=pagina("manutenzione")):       # pagina cambiata: errore, non "zero annunci"
            offerte, errori, _ = organizzazioni.leggi("2026-12-24")
        self.assertEqual(offerte, [])
        self.assertTrue({"ESA", "Agenzie UE"} <= set(errori))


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
        self.assertIn("credito Apify finito", mail.genera_html([], {**STAT, "linkedin": "credito Apify finito"}))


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


class TestDettagli(unittest.TestCase):
    """Dal 23/12: che azienda è, compiti, requisiti, condizioni. Solo parole dell'annuncio."""

    TESTO = """Acme is a global consulting firm helping cities to save energy across Europe.
What you'll do
Manage European funding proposals from the first idea to the final submission.
Coordinate partners in five countries and keep every deadline under control.
Requirements
Curious and proactive person with a positive attitude every day.
2 to 4 years of experience in project management or consulting.
Fluent English, written and spoken, with experience in reports.
What we offer
Total compensation: 38,000 - 45,000 EUR and 500€ stipend for your desk.
A permanent contract and three days per week in our Paris office, in a company with over 500 employees.
Acme is an equal opportunity employer and welcomes experience of any kind.
""" + "Altro testo di riempimento. " * 10

    def test_estrai(self):
        import dettagli
        d = dettagli.estrai({"azienda": "Acme SAS"}, self.TESTO)
        self.assertIn("global consulting firm", d["azienda"])
        self.assertEqual(d["persone"], "oltre 500 persone")
        self.assertEqual(len(d["compiti"]), 2)
        self.assertEqual(d["requisiti"], ["2 to 4 years of experience in project management or consulting."])
        self.assertEqual(d["condizioni"], ["contratto a tempo indeterminato", "3 giorni a settimana in ufficio",
                                           "stipendio dichiarato 38,000 - 45,000 EUR"])
        for frase in [d["azienda"], *d["compiti"], *d["requisiti"]]:
            self.assertIn(frase.rstrip("…"), self.TESTO)

    def test_senza_testo_non_inventa(self):
        import dettagli
        self.assertEqual(dettagli.estrai({"azienda": "Acme"}, "Breve"), {})
        self.assertEqual(dettagli.stipendio("Hybrid working and 500€ stipend, 10,000 market professionals"), "")

    def test_vantaggi_e_dati_dei_clienti(self):
        import dettagli
        d = dettagli.estrai({"azienda": "Acme"}, "Missions\nGrowth opportunities in a dynamic team with an outstanding network\n"
                            "1. Prepare market studies for space agencies and operators\nDesired skills & experience\n"
                            "Master's degree or higher in engineering or business\n"
                            "Data retention: experience shows that we keep your personal data\n"
                            "We protect over 2,000,000 employees in Europe\n" + "Riempimento. " * 50)
        self.assertEqual(d["compiti"], ["Prepare market studies for space agencies and operators"])
        self.assertEqual(d["requisiti"], ["Master's degree or higher in engineering or business"])
        self.assertEqual(d["persone"], "")

    def test_scheda_della_pagina(self):
        html = '<script type="application/ld+json">{"@type":"JobPosting","employmentType":"CONTRACTOR"}</script>'
        self.assertEqual(tf.scheda_annuncio(html)["employmentType"], "CONTRACTOR")
        self.assertEqual(tf.scheda_annuncio('<script type="application/ld+json">{rotto</script>'), {})


if __name__ == "__main__":
    unittest.main()
