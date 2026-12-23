"""Data di pubblicazione degli annunci che passano il filtro.

Ogni offerta esce con "data" (AAAA-MM-GG o "") e "data_tipo":
  "pubblicazione"  data data dal portale o dalla pagina dell'annuncio
  "aggiornamento"  il portale dà solo l'ultima modifica, oppure la pagina riporta la data di oggi
                   (molti siti la rinnovano a ogni visita)
  ""               data non trovata: non si usa mai quella di lettura al suo posto
"""
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import fonti as tf

RE_DATE_POSTED = re.compile(r"""["']?datePosted["']?\s*(?:["']?\s*[:=]\s*|["']\s+content=)\\?["'](\d{4}-\d{2}-\d{2})""")
RE_GH_ID = re.compile(r"(?:gh_jid=|/jobs/)(\d{6,})")


def dalla_pagina(o):
    """→ (data, tipo) dalla scheda del singolo annuncio, ("", "") se non c'è."""
    url = o.get("url") or ""
    gh = RE_GH_ID.search(url)
    if o.get("fonte") == "Greenhouse" and o.get("azienda_id") and gh:
        j = tf._json(f"https://boards-api.greenhouse.io/v1/boards/{o['azienda_id']}/jobs/{gh.group(1)}", rapida=True)
        return (tf._iso(j.get("first_published")), "pubblicazione") if j.get("first_published") else ("", "")
    if ".bamboohr.com/careers/" in url:
        j = (tf._json(url.rstrip("/") + "/detail", rapida=True).get("result") or {}).get("jobOpening") or {}
        return tf._iso(j.get("datePosted")), "pubblicazione"
    w = re.search(r"apply\.workable\.com/([\w-]+)/j/(\w+)", url)
    if w:                                       # la pagina è in JavaScript: la data sta nell'elenco pubblico
        j = next((j for j in tf._json(f"https://apply.workable.com/api/v1/widget/accounts/{w.group(1)}", rapida=True).get("jobs", [])
                  if j.get("shortcode") == w.group(2)), {})
        return tf._iso(j.get("published_on") or j.get("created_at")), "pubblicazione"
    if not url.startswith("http") or "linkedin.com" in url or "welcometothejungle.com" in url:
        return "", ""
    m = RE_DATE_POSTED.search(tf._get(url, rapida=True, headers={"Accept": "text/html"}).text)
    return (m.group(1), "pubblicazione") if m else ("", "")


def completa(offerte, oggi, giorni_vecchio=60):
    """giorni_vecchio: la soglia del filtro. Il dubbio "annuncio vecchio?" nasce prima di sapere
    la data vera, quindi qui si ricalcola."""
    def una(o):
        tipo = o.get("data_tipo") or ("" if not o.get("data") else
                                      # Paris Jobs legge da Greenhouse solo updated_at
                                      "aggiornamento" if o.get("fonte") == "Greenhouse" else "pubblicazione")
        if tipo != "pubblicazione":
            try:
                data, trovato = dalla_pagina(o)
            except Exception:                   # senza data l'annuncio resta comunque valido
                data = trovato = ""
            if data and data <= oggi:
                o["data"], tipo = data, "aggiornamento" if data == oggi else trovato
        o["data"] = o.get("data") or ""
        o["data_tipo"] = tipo if o["data"] else ""
        if "dubbi" in o:
            o["dubbi"] = [d for d in o["dubbi"] if not d.startswith("pubblicata il ")]
            if o["data"] and (date.fromisoformat(oggi) - date.fromisoformat(o["data"])).days > giorni_vecchio:
                o["dubbi"].append(f"pubblicata il {o['data']}: annuncio vecchio?")

    with ThreadPoolExecutor(max_workers=6) as ex:
        list(ex.map(una, offerte))
    return offerte
