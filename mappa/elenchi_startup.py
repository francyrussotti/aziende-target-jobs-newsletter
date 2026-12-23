"""Nomi di startup da elenchi pubblici: Station F, Y Combinator (Francia), portafogli dei fondi.

    python mappa/elenchi_startup.py <cartella repo Paris Jobs> <uscita.csv>

Usa i lettori di Paris Jobs, che rispettano robots.txt. I fondi danno solo le aziende con un
annuncio a Parigi, comprese quelle ormai grandi: da soli non bastano per dire "startup".
Gli elenchi French Tech, fissi per un anno, stanno in mappa/startup_frenchtech.csv.
"""
import csv
import os
import sys

import requests


def main(cartella, uscita):
    uscita = os.path.abspath(uscita)
    os.chdir(cartella)
    sys.path.insert(0, os.getcwd())
    import discover_companies as dc
    import paris_job_newsletter as pjn
    righe = [(n, "Station F") for n in dc.nomi_da_stationf()]
    try:
        tutte = requests.get("https://yc-oss.github.io/api/companies/all.json", headers=dc.HEADERS, timeout=60).json()
        righe += [(c["name"], "Y Combinator") for c in tutte if "france" in (c.get("all_locations") or "").lower()]
    except Exception as e:
        print("Y Combinator non letto:", e)
    for dominio, (fondo, collezione) in pjn.VC_GETRO.items():
        righe += [(o["azienda"], f"fondo {fondo}") for o in pjn._getro_board(dominio, fondo, collezione, grezzi=True)]
    for dominio, fondo in pjn.VC_CONSIDER.items():
        righe += [(o["azienda"], f"fondo {fondo}") for o in pjn._consider_board(dominio, fondo, grezzi=True)]
    righe = sorted({(n.strip(), f) for n, f in righe if n and n.strip()}, key=lambda r: (r[1], r[0].lower()))
    with open(uscita, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["nome", "fonte"])
        w.writerows(righe)
    conta = {}
    for _, f in righe:
        conta[f] = conta.get(f, 0) + 1
    print(len(righe), conta)


if __name__ == "__main__":
    main(*sys.argv[1:3])
