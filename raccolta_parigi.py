"""Annunci di Parigi delle altre aziende (startup e scale-up), letti con il codice della
newsletter Paris Jobs (repo pubblico francyrussotti/francyrussotti-paris).

    python raccolta_parigi.py <cartella del repo Paris> <file json di uscita>

Gira in un processo a parte perché quel modulo legge i suoi file dalla cartella
corrente. Non invia email e non scrive nulla nel repo Paris. I suoi filtri scartano già
stage, senior, annunci in francese e francese obbligatorio. Welcome to the Jungle non
si legge: dal 29/10/2026 risponde 403 agli accessi automatici.
"""
import json
import os
import re
import sys
import threading
import time

import requests

import lingue

FONTI = [("Greenhouse", "scrape_greenhouse"), ("Lever", "scrape_lever"), ("Ashby", "scrape_ashby"),
         ("SmartRecruiters", "scrape_smartrecruiters"), ("Portfolio VC", "scrape_portfolio_vc")]


# Aziende con ruoli sul mercato italiano a Parigi che l'auto-discovery di Paris Jobs non ha
# (Partoo e Riot provate il 23/12/2026: bacheca Lever non più pubblica, 404)
AZIENDE_IN_PIU = {"LEVER_SLUGS": ["insiderone"]}

RE_DA_SPIEGARE = re.compile(r"(?i)\b(ital(y|ian|ia|ien)|partnerships?)\b")


def conserva_descrizioni(modulo, scartati):
    """Il modulo scarta la descrizione dopo il filtro; qui serve per lingua e anni di
    esperienza. passa_filtri e _con_azienda si susseguono nello stesso thread."""
    ultimo = threading.local()
    filtri, con_azienda = modulo.passa_filtri, modulo._con_azienda

    def passa_filtri(titolo, location, descrizione):
        ultimo.testo = modulo.pulisci_html(descrizione) if descrizione else ""
        ok = filtri(titolo, location, descrizione)
        # Il controllo di lingua di Paris Jobs scarta gli annunci in italiano e qualcuno in inglese
        # (Aircall "Account Manager Italian Market", 23/12/2026): qui decide lingue.py
        if not ok and modulo.is_paris_location(location) and lingue.lingua_testo(ultimo.testo) in ("it", "en"):
            ok = not (modulo._FRANCESE_NEL_TITOLO.search(titolo or "") or modulo._TITOLO_ESCLUSO.search(titolo or "") or modulo.requires_french_hard(ultimo.testo))
        # Scarti da poter ricontrollare nel log: proprio i ruoli più cercati
        if not ok and RE_DA_SPIEGARE.search(titolo or "") and \
                (modulo.is_paris_location(location) or "ital" in titolo.lower()):
            scartati.append(f"{titolo} | {location}"
                            + f" | testo: {lingue.lingua_testo(ultimo.testo) or '?'}"
                            + (" | francese richiesto" if modulo.requires_french_hard(ultimo.testo) else ""))
        return ok

    def _con_azienda(offerta, slug, nome):
        o = con_azienda(offerta, slug, nome)
        if getattr(ultimo, "testo", ""):
            o["testo"] = ultimo.testo
        ultimo.testo = ""
        return o

    modulo.passa_filtri, modulo._con_azienda = passa_filtri, _con_azienda


def con_riprove(get, attese=(2, 6)):
    """Paris Jobs non riprova: un timeout e gli annunci di un'azienda mancano per un giorno."""
    def riprova(url, **kw):
        for attesa in attese:
            try:
                return get(url, **kw)
            except (requests.Timeout, requests.ConnectionError):
                time.sleep(attesa)
        return get(url, **kw)
    return riprova


def raccogli(modulo):
    offerte, conteggi, errori, scartati = [], {}, {}, []
    conserva_descrizioni(modulo, scartati)
    for elenco, slug in AZIENDE_IN_PIU.items():
        setattr(modulo, elenco, sorted(set(getattr(modulo, elenco)) | set(slug)))
    for nome, funzione in FONTI:
        try:
            trovate = getattr(modulo, funzione)()
        except Exception as e:      # una fonte rotta non deve fermare le altre
            errori[nome] = f"{e.__class__.__name__}: {e}"[:200]
            continue
        conteggi[nome] = len(trovate)
        offerte += [{**o, "fonte": nome} for o in trovate]
    return {"offerte": offerte, "conteggi": conteggi, "errori": errori, "scartati": sorted(set(scartati))}


def main():
    cartella, uscita = sys.argv[1], os.path.abspath(sys.argv[2])
    os.chdir(cartella)
    sys.path.insert(0, os.getcwd())
    import paris_job_newsletter as modulo
    requests.get = con_riprove(requests.get)
    risultato = raccogli(modulo)
    with open(uscita, "w", encoding="utf-8") as f:
        json.dump(risultato, f, ensure_ascii=False)
    print(f"🗼 {len(risultato['offerte'])} annunci a Parigi · {risultato['conteggi']} · errori: {risultato['errori']}")
    for riga in risultato["scartati"]:
        print(f"   ✂️  Paris Jobs scarta: {riga}")


if __name__ == "__main__":
    main()
