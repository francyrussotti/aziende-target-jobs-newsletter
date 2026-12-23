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
import sys
import threading

FONTI = [("Greenhouse", "scrape_greenhouse"), ("Lever", "scrape_lever"), ("Ashby", "scrape_ashby"),
         ("SmartRecruiters", "scrape_smartrecruiters"), ("Portfolio VC", "scrape_portfolio_vc")]


def conserva_descrizioni(modulo):
    """Il modulo scarta la descrizione dopo il filtro; qui serve per lingua e anni di
    esperienza. passa_filtri e _con_azienda si susseguono nello stesso thread."""
    ultimo = threading.local()
    filtri, con_azienda = modulo.passa_filtri, modulo._con_azienda

    def passa_filtri(titolo, location, descrizione):
        ultimo.testo = modulo.pulisci_html(descrizione) if descrizione else ""
        return filtri(titolo, location, descrizione)

    def _con_azienda(offerta, slug, nome):
        o = con_azienda(offerta, slug, nome)
        if getattr(ultimo, "testo", ""):
            o["testo"] = ultimo.testo
        ultimo.testo = ""
        return o

    modulo.passa_filtri, modulo._con_azienda = passa_filtri, _con_azienda


def raccogli(modulo):
    conserva_descrizioni(modulo)
    offerte, conteggi, errori = [], {}, {}
    for nome, funzione in FONTI:
        try:
            trovate = getattr(modulo, funzione)()
        except Exception as e:      # una fonte rotta non deve fermare le altre
            errori[nome] = f"{e.__class__.__name__}: {e}"[:200]
            continue
        conteggi[nome] = len(trovate)
        offerte += [{**o, "fonte": nome} for o in trovate]
    return {"offerte": offerte, "conteggi": conteggi, "errori": errori}


def main():
    cartella, uscita = sys.argv[1], os.path.abspath(sys.argv[2])
    os.chdir(cartella)
    sys.path.insert(0, os.getcwd())
    import paris_job_newsletter as modulo
    risultato = raccogli(modulo)
    with open(uscita, "w", encoding="utf-8") as f:
        json.dump(risultato, f, ensure_ascii=False)
    print(f"🗼 {len(risultato['offerte'])} annunci a Parigi · {risultato['conteggi']} · errori: {risultato['errori']}")


if __name__ == "__main__":
    main()
