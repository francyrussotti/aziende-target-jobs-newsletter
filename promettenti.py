"""Aziende promettenti trovate dalla mappa di Parigi, lette ogni giorno per la mail.

dati/promettenti.json     elenco generato da mappa/crea_excel.py (criteri lì, in PROMETTENTI):
                          si rinnova da solo ogni settimana, non va modificato a mano
dati/promettenti_tolte.txt  aziende che Fra non vuole più: una per riga, nome o ID (AZ-…).
                          Vale per tutta la mail, anche se l'azienda arriva da un'altra fonte
"""
import json
import os
import re
import unicodedata
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import newsletter as nl

FILE = os.path.join(nl.DIR, "promettenti.json")
FILE_TOLTE = os.path.join(nl.DIR, "promettenti_tolte.txt")


def norma(nome):
    t = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", t)


# Volontariato e lavoro occasionale: il filtro comune non li conosce, su queste bacheche abbondano
RE_NON_LAVORO = re.compile(r"(?i)\b(volunteer\w*|b[ée]n[ée]vol\w*|volontari\w*|vacataires?)\b")


def valido(titolo, pubblicata, oggi=None):
    """Falso per volontariato e lavoro occasionale e per gli annunci più vecchi di un anno (bacheche mai ripulite)."""
    if RE_NON_LAVORO.search(titolo or ""):
        return False
    try:
        eta = (date.fromisoformat(oggi or f"{date.today()}") - date.fromisoformat((pubblicata or "")[:10])).days
    except ValueError:
        return True                                     # senza data: resta, la data si cerca dopo
    return eta <= nl.MAX_GIORNI_GIA_APERTA


def tolte():
    if not os.path.exists(FILE_TOLTE):
        return set()
    with open(FILE_TOLTE, encoding="utf-8") as f:
        return {norma(r.split("#")[0]) for r in f} - {""}


def elenco():
    if not os.path.exists(FILE):
        return []
    with open(FILE, encoding="utf-8") as f:
        aziende = json.load(f)["aziende"]
    via = tolte()
    return [a for a in aziende if norma(a["nome"]) not in via and norma(a["id"]) not in via]


def leggi():
    """→ (offerte a Parigi/IDF nel formato di candidate_parigi, bacheche non lette, bacheche lette).
    Un thread per portale: ogni portale ha la sua frequenza (mappa/leggi_bacheche.py)."""
    from mappa import leggi_bacheche as lb
    per_portale = defaultdict(list)
    for a in elenco():
        for b in a["bacheche"]:
            per_portale[b["ats"]].append((a, b["slug"]))

    def portale(voce):
        ats, aziende = voce
        offerte, mancate, di_fila = [], [], 0
        for a, slug in aziende:
            if di_fila >= lb.MAX_429_DI_FILA:           # il portale ci sta fermando: basta per oggi
                mancate.append(a["nome"])
                continue
            try:
                trovate = lb.annunci_aperti(ats, slug)
                di_fila = 0
            except Exception as e:                      # una bacheca rotta non ferma le altre
                di_fila = di_fila + 1 if "HTTP 429" in str(e) else 0
                mancate.append(a["nome"])
                continue
            for o in trovate:
                if lb.a_parigi(o) and valido(o["titolo"], o.get("data")):
                    sede = o["location"]
                    if not re.search(r"(?i)\bparis\b", sede):
                        sede = f"{sede}, Paris"
                    # Workable: stesso link usato dalle altre fonti, altrimenti l'annuncio torna due volte
                    if ats == "workable":
                        o = {**o, "url": o["url"].replace("apply.workable.com/j/", f"apply.workable.com/{slug}/j/")}
                    offerte.append({**o, "location": sede, "azienda": a["nome"], "azienda_id": a["id"], "startup": a.get("startup") == "sì",
                                    "fonte": "Mappa di Parigi"})
        return offerte, mancate, len(aziende) - len(mancate)

    with ThreadPoolExecutor(max_workers=max(1, len(per_portale))) as ex:
        esiti = list(ex.map(portale, per_portale.items()))
    return [o for e in esiti for o in e[0]], [m for e in esiti for m in e[1]], sum(e[2] for e in esiti)
