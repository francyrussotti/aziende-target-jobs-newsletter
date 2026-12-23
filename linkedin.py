"""Annunci LinkedIn di Parigi delle ultime 24 ore, letti con Apify
(curious_coder/linkedin-jobs-scraper). Chiesto da Fra il 23/12/2026.

Il conto Apify è gratuito (5 $ al mese) e serve anche ad altri progetti: al massimo
MAX_ANNUNCI al giorno e MAX_SPESA per lettura, imposti anche nella chiamata.
Senza il secret APIFY_TOKEN la fonte è saltata. Dei risultati si tengono solo i dati
dell'annuncio, mai quelli della persona che lo pubblica.
"""
import os
import re
import time
from urllib.parse import urlencode

import requests

ATTORE = "curious_coder~linkedin-jobs-scraper"
MAX_ANNUNCI = 15
MAX_SPESA = 0.04       # dollari: 15 annunci a 0,002 più l'avvio
RICERCHE = ['italian speaker', 'innovation consultant', 'partnerships manager english']


def url_ricerca(parole):
    return "https://www.linkedin.com/jobs/search/?" + urlencode(
        {"keywords": parole, "location": "Paris, Île-de-France, France", "f_TPR": "r86400", "sortBy": "DD"})


def _offerta(j):
    url = re.sub(r"[?#].*$", "", j.get("link") or "")
    titolo = (j.get("title") or "").strip()
    if not url.startswith("https://") or not titolo:
        return None
    return {"titolo": titolo, "azienda": (j.get("companyName") or "Azienda non indicata").strip(),
            "location": j.get("location") or "", "url": url, "data": (j.get("postedAt") or "")[:10],
            "testo": j.get("descriptionText") or "", "fonte": "LinkedIn"}


def leggi(token=None, massimo=MAX_ANNUNCI):
    """→ (offerte, errore). (None, "") se il token non c'è. Non solleva mai: la mail parte comunque."""
    token = (os.environ.get("APIFY_TOKEN", "") if token is None else token).strip()
    if not token:
        return None, ""
    try:
        r = requests.post(
            f"https://api.apify.com/v2/acts/{ATTORE}/run-sync-get-dataset-items",
            params={"maxItems": massimo, "maxTotalChargeUsd": MAX_SPESA, "timeout": 240},
            headers={"Authorization": f"Bearer {token}"},      # mai nell'indirizzo: finirebbe nei log
            json={"urls": [url_ricerca(p) for p in RICERCHE], "scrapeCompany": False,
                  "limitPerSource": max(1, massimo // len(RICERCHE))},
            timeout=300)
        if r.status_code == 402:
            return [], "credito Apify finito"
        if r.status_code == 401:
            return [], "chiave Apify non valida"
        if not r.ok:
            return [], f"Apify risponde {r.status_code}"
        dati = r.json()
        if not isinstance(dati, list):
            return [], "risposta di Apify non riconosciuta"
        offerte = [o for o in (_offerta(j) for j in dati[:massimo] if isinstance(j, dict)) if o]
        if dati and not offerte:
            return [], "risposta di Apify non riconosciuta"
        return offerte, ""
    except (requests.RequestException, ValueError) as e:
        return [], f"Apify non raggiungibile ({e.__class__.__name__})"


def prova(massimo):
    """Legge pochi annunci e stampa titoli e costo dell'ultima lettura. Nessuna email."""
    offerte, errore = leggi(massimo=massimo)
    if offerte is None:
        raise SystemExit("❌ Manca il secret APIFY_TOKEN")
    print(f"🔗 {len(offerte)} annunci · errore: {errore or 'nessuno'}")
    import giornaliera as g
    import mail
    filtro = g.carica_filtro()
    scelte = g.scegli(g.candidate_parigi({"offerte": offerte}), filtro, {}, f"{g.adesso():%Y-%m-%d}")
    tenute, escluse = g.approfondisci(scelte, filtro.par["quota_nel_testo"])
    esito = {o["url"]: f"✅ {o['sezione']} · {mail.testo_lingua(o)} · {mail.testo_debole(o)}" for o in tenute}
    esito.update({o["url"]: f"✂️ {motivo}" for o, motivo in escluse})
    for o in offerte:
        print(f"   • {o['titolo']} | {o['azienda']} | {o['location']} | {o['data']} | {o['url']}\n"
              f"       {esito.get(o['url'], '✂️ titolo o sede fuori dal filtro')}")
    time.sleep(20)          # il costo degli annunci viene contato con qualche secondo di ritardo
    r = requests.get(f"https://api.apify.com/v2/acts/{ATTORE}/runs/last", timeout=30,
                     headers={"Authorization": f"Bearer {os.environ['APIFY_TOKEN'].strip()}"})
    if r.ok:
        d = r.json()["data"]
        print(f"   stato {d.get('status')} · costo {d.get('usageTotalUsd')} $ · eventi {d.get('chargedEventCounts')} · "
              f"tetti {({k: v for k, v in (d.get('options') or {}).items() if k.startswith('max')})}")
    if errore:
        raise SystemExit(1)


if __name__ == "__main__":
    import sys
    prova(min(int(sys.argv[1]) if len(sys.argv) > 1 else len(RICERCHE), MAX_ANNUNCI))
