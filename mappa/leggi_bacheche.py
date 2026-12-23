"""Quali aziende hanno annunci aperti a Parigi o in Île-de-France, e quali annunci.

    python mappa/leggi_bacheche.py leggi <portale> <uscita.json.gz>   una lettura per bacheca
    python mappa/leggi_bacheche.py filtra <cartella letture> <cartella uscita>

Elenco delle bacheche: mappa/bacheche.csv (origini e licenze in mappa/README.md). Si
usano solo gli endpoint pubblici che i portali offrono per incorporare gli annunci, con
una frequenza fissa e bassa; se un portale continua a rispondere 429 la lettura si ferma.
Il filtro è quello della mail giornaliera (giornaliera.py + config.yaml di jobs-aggregator).
"""
import csv
import gzip
import json
import re
import sys
import threading
import time
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

QUI = Path(__file__).resolve().parent
sys.path.insert(0, str(QUI.parent))
import fonti as tf  # noqa: E402

# Richieste al secondo per portale. Workable respinge le raffiche.
# Workable e Personio si fermano dopo 500-700 letture: ritmo lento e, a ogni giro, prima le
# bacheche mai lette (vedi ordine_di_lettura).
FREQUENZA = {"workable": 0.33, "personio": 0.7, "bamboohr": 3.0, "greenhouse": 4.0, "lever": 4.0, "ashby": 4.0}
FREQUENZA_BASE = 3.0
MAX_429_DI_FILA = 5
MINUTI = 85                 # oltre, si salva quello che c'è (il resto è "non letto")

RE_PARIS = re.compile(r"(?i)\b(paris|parigi|[iî]le[- ]de[- ]france|la d[ée]fense)\b")
RE_PARIS_USA = re.compile(r"(?i)\bparis\b[ ,(-]*(tx|texas|ky|kentucky|tn|tennessee|il|illinois|mo|ar|me|maine|"
                          r"on|ontario|canada|united states|usa?)\b")
RE_AMERICA = re.compile(r"(?i)\b(united states|usa|u\.s\.?|canada|qu[ée]bec|r[ée]union|martinique|guadeloupe)\b|,\s*[A-Z]{2}\b(?<!FR)")


def a_parigi(o):
    """Parigi o Île-de-France, con prudenza: "Paris, TX", "St Cloud, MN" e i CAP americani
    a 5 cifre non contano. I comuni della regione valgono solo se il testo non indica altri paesi."""
    loc, paese = o.get("location") or "", o.get("paese") or ""
    for pezzo in re.split(r"\s*[/;|]\s*", loc):
        if RE_PARIS.search(pezzo):
            if not RE_PARIS_USA.search(pezzo) and (paese in ("", "FR") or "/" in loc or tf.RE_FRANCIA.search(pezzo)):
                return True
            continue
        francia = paese == "FR" or tf.RE_FRANCIA.search(pezzo)
        m = tf.RE_PARIGI.search(pezzo)
        if m and francia and not RE_AMERICA.search(pezzo):
            return True
    return False


def solo_francia(o):
    return tf.luogo(o) == "FR"


# ---------------------------------------------------------------- lettori che fonti.py non ha

def _figlio(nodo, nome):
    """Testo del primo discendente con quel nome, qualunque sia il namespace."""
    return next(((x.text or "").strip() for x in nodo.iter() if x.tag.rsplit("}", 1)[-1] == nome and (x.text or "").strip()), "")


def smartrecruiters(slug):
    """Solo gli annunci in Francia: una richiesta basta per quasi tutte le aziende."""
    out, offset = [], 0
    while True:
        d = tf._json(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings",
                     params={"limit": 100, "offset": offset, "country": "fr"})
        for j in d.get("content") or []:
            l = j.get("location") or {}
            o = tf._offerta(j.get("name"), f"https://jobs.smartrecruiters.com/{slug}/{j.get('id')}",
                            l.get("fullLocation") or ", ".join(x for x in (l.get("city"), l.get("region"), "France") if x),
                            "FR", l.get("remote"), tf._iso(j.get("releasedDate")),
                            dettaglio=f"https://api.smartrecruiters.com/v1/companies/{slug}/postings/{j.get('id')}")
            o["nome"] = (j.get("company") or {}).get("name") or ""
            # Lo Stato/dipartimento distingue i comuni omonimi: 75, 77, 78, 91-95
            if re.match(r"(75|77|78|9[1-5])\d{3}$", str(l.get("postalCode") or "")):
                o["location"] += ", Île-de-France"
            out.append(o)
        offset += 100
        if offset >= (d.get("totalFound") or 0) or offset >= 2000:
            return out
        FRENI["smartrecruiters"].aspetta()


def teamtailor(slug):
    radice = ET.fromstring(tf._get(f"https://{slug}.teamtailor.com/jobs.rss").content)
    out = []
    for i in radice.iter("item"):
        sedi = [", ".join(x for x in (_figlio(l, "city") or _figlio(l, "name"), _figlio(l, "country")) if x)
                for l in i.iter() if l.tag.rsplit("}", 1)[-1] == "location"]
        data = _figlio(i, "pubDate")
        m = re.search(r"(\d{1,2}) (\w{3}) (\d{4})", data)
        mesi = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
        iso = f"{m[3]}-{mesi.index(m[2]) + 1:02d}-{int(m[1]):02d}" if m and m[2] in mesi else ""
        o = tf._offerta(_figlio(i, "title"), _figlio(i, "link"), " / ".join(dict.fromkeys(sedi)),
                        remoto=_figlio(i, "remoteStatus") == "fully", data=iso, testo=i.findtext("description") or "")
        out.append(o)
    return out


def breezy(slug):
    out = []
    for j in tf._json(f"https://{slug}.breezy.hr/json", params={"verbose": "true"}):
        l = j.get("location") or {}
        paese = l.get("country") or {}
        out.append(tf._offerta(j.get("name"), j.get("url"),
                               ", ".join(x for x in (l.get("city") or l.get("name"), paese.get("name")) if x),
                               paese.get("id"), l.get("is_remote"), tf._iso(j.get("published_date")), j.get("description")))
    return out


def pinpoint(slug):
    out = []
    for j in tf._json(f"https://{slug}.pinpointhq.com/postings.json").get("data") or []:
        l = j.get("location") or {}
        out.append(tf._offerta(j.get("title"), j.get("url"), ", ".join(dict.fromkeys(
            x for x in (l.get("city"), l.get("province"), l.get("name")) if x)),
            remoto=j.get("workplace_type") == "remote", testo=j.get("description")))
    return out


def rippling(slug):
    d = tf._json(f"https://api.rippling.com/platform/api/ats/v1/board/{slug}/jobs")
    gruppi = {}
    for j in d if isinstance(d, list) else d.get("items") or []:
        l = j.get("workLocation") or {}
        o = gruppi.setdefault(j.get("url"), tf._offerta(j.get("name"), j.get("url")))
        o["location"] = " / ".join(x for x in (o["location"], l.get("label") or "") if x)
    return list(gruppi.values())


def bamboohr(slug):
    r = tf._get(f"https://{slug}.bamboohr.com/careers/list", allow_redirects=False)
    if r.status_code != 200:
        raise tf.NonTrovata(slug)
    out = []
    for j in r.json().get("result") or []:
        a, l = j.get("atsLocation") or {}, j.get("location") or {}
        citta, paese = a.get("city") or l.get("city"), a.get("country") or ""
        out.append(tf._offerta(j.get("jobOpeningName"), f"https://{slug}.bamboohr.com/careers/{j.get('id')}",
                               ", ".join(x for x in (citta, a.get("state") or a.get("province") or l.get("state"), paese) if x)))
    return out


LETTORI = {**{t: tf.LETTORI[t] for t in ("greenhouse", "lever", "ashby", "workable", "recruitee", "personio")},
           "smartrecruiters": smartrecruiters, "teamtailor": teamtailor, "breezy": breezy,
           "pinpoint": pinpoint, "rippling": rippling, "bamboohr": bamboohr}


class Freno:
    """Distanza minima tra due richieste, comune a tutti i thread."""
    def __init__(self, al_secondo):
        self.passo, self.prossimo, self.lucchetto = 1 / al_secondo, 0.0, threading.Lock()

    def aspetta(self):
        with self.lucchetto:
            ora = time.monotonic()
            self.prossimo = max(ora, self.prossimo) + self.passo
            attesa = self.prossimo - self.passo - ora
        if attesa > 0:
            time.sleep(attesa)


FRENI = {p: Freno(FREQUENZA.get(p, FREQUENZA_BASE)) for p in LETTORI}


def annunci_aperti(portale, slug):
    """Annunci di una bacheca, rispettando la frequenza del portale. Solleva fonti.FonteErrore."""
    FRENI[portale].aspetta()
    return [o for o in LETTORI[portale](slug)
            if o["titolo"] and not tf.RE_CANDIDATURA_GENERICA.search(o["titolo"])]


def ordine_di_lettura(righe, precedente):
    """Prima le bacheche mai lette con il nome nel registro di Parigi, poi le altre mai lette,
    infine quelle già lette: i portali che ci fermano si completano in più giri."""
    lette = {(r["ats"], r["slug"].lower()) for r in precedente if r["esito"] in ("ok", "inesistente")}
    return sorted(righe, key=lambda r: ((r["ats"], r["slug"].lower()) in lette, r.get("nel_registro") != "1"))


def leggi_csv(p):
    if not Path(p).exists():
        return []
    ap = gzip.open if str(p).endswith(".gz") else open
    with ap(p, "rt", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def leggi(portale, uscita, precedente="precedente"):
    righe = ordine_di_lettura([r for r in leggi_csv(QUI / "bacheche.csv") if r["ats"] == portale],
                              leggi_csv(Path(precedente) / "bacheche_lette.csv"))
    fine, stop, di_fila = time.monotonic() + MINUTI * 60, threading.Event(), [0]
    esiti = Counter()

    def una(r):
        if stop.is_set() or time.monotonic() > fine:
            return {**r, "esito": "non letta"}
        try:
            offerte = annunci_aperti(portale, r["slug"])
            di_fila[0] = 0
        except tf.NonTrovata:
            return {**r, "esito": "inesistente"}
        except Exception as e:                      # una bacheca rotta non ferma le altre
            if "HTTP 429" in str(e):
                di_fila[0] += 1
                time.sleep(60)
                if di_fila[0] >= MAX_429_DI_FILA:
                    stop.set()
                return {**r, "esito": "non letta"}
            return {**r, "esito": "errore", "errore": f"{e.__class__.__name__}: {e}"[:120]}
        parigi = [o for o in offerte if a_parigi(o)]
        francia = [o for o in offerte if not a_parigi(o) and solo_francia(o)]
        nome = r["nome"] or next((o.get("nome") for o in offerte if o.get("nome")), "")
        return {**r, "nome": nome, "esito": "ok", "totale": len(offerte), "parigi": parigi, "francia": francia}

    risultati = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        for n, x in enumerate(ex.map(una, righe), 1):
            esiti[x["esito"]] += 1
            risultati.append(x)
            if n % 500 == 0:
                print(n, "/", len(righe), dict(esiti), flush=True)
    con = [x for x in risultati if x.get("parigi")]
    print(f"{portale}: {len(righe)} bacheche {dict(esiti)} · {sum(x.get('totale', 0) for x in risultati)} annunci · "
          f"{len(con)} con Parigi/IDF, {sum(len(x['parigi']) for x in con)} annunci")
    for x in [x for x in risultati if x["esito"] == "errore"][:8]:
        print("   errore", x["slug"], x["errore"])
    for x in con[:8]:
        print("   esempio", x["slug"], "|", x["parigi"][0]["titolo"], "|", x["parigi"][0]["location"])
    with gzip.open(uscita, "wt", encoding="utf-8") as f:
        json.dump([x if x["esito"] != "ok" or x["parigi"] or x["francia"] else
                   {k: v for k, v in x.items() if k not in ("parigi", "francia")} for x in risultati], f, ensure_ascii=False)


def filtra(cartella, uscita, precedente="precedente"):
    import giornaliera as g
    import mail as m
    import lingue
    out = Path(uscita)
    out.mkdir(parents=True, exist_ok=True)
    bacheche, annunci = [], []
    for f in sorted(Path(cartella).rglob("*.json.gz")):
        with gzip.open(f, "rt", encoding="utf-8") as h:
            for x in json.load(h):
                parigi, francia = x.pop("parigi", []), x.pop("francia", [])
                x.pop("errore", None)
                bacheche.append({**x, "n_parigi": len(parigi), "n_francia": len(francia)})
                for zona, elenco in (("parigi", parigi), ("francia", francia)):
                    for o in elenco:
                        sede = o["location"]
                        if zona == "parigi" and not re.search(r"(?i)\bparis\b", sede):
                            sede = f"{sede}, Paris"
                        annunci.append({**o, "azienda": x["nome"] or x["slug"], "sede": sede or "France", "zona": zona,
                                        "ats": x["ats"], "slug": x["slug"], "id": f"{x['ats']}:{x['slug']}:{o['url']}",
                                        "lista": x["origine"].startswith("lista:"), "open": False,
                                        "lingua_testo": lingue.lingua_testo(o["testo"]) if o.get("testo") else ""})
    # Bacheche non lette in questo giro: vale l'ultima lettura buona, con la sua data
    prima = {(r["ats"], r["slug"].lower()): r for r in leggi_csv(Path(precedente) / "bacheche_lette.csv")}
    riprese = set()
    for n, b in enumerate(bacheche):
        k = (b["ats"], b["slug"].lower())
        b["letta_il"] = f"{date.today()}" if b["esito"] == "ok" else ""
        if b["esito"] in ("non letta", "errore") and prima.get(k, {}).get("esito") == "ok":
            bacheche[n] = prima[k]
            riprese.add(k)
    lette_ora = {(b["ats"], b["slug"].lower()) for b in bacheche}
    for k, b in prima.items():                      # portali non scelti in questo giro
        if k not in lette_ora:
            bacheche.append(b)
            riprese.add(k)
    vecchi = [r for r in leggi_csv(Path(precedente) / "annunci.csv.gz") if (r["ats"], r["slug"].lower()) in riprese]
    # Prima di scegli/approfondisci, che tolgono il testo dagli annunci
    for a in annunci:
        a["francese_richiesto"] = bool(a.get("testo") and g.francese_obbligatorio(a["testo"]))
    print(len(bacheche), "bacheche ·", len(annunci), "annunci Parigi/IDF o solo «France»")
    filtro = g.carica_filtro()
    tenute, escluse = g.approfondisci(g.scegli(annunci, filtro, {}, f"{date.today()}"), filtro.par["quota_nel_testo"])
    esito = {o["id"]: ("passa: " + o["sezione"], "") for o in tenute}
    esito.update({o["id"]: ("escluso per lingua", m) for o, m in escluse})
    dettagli = [{**{k: o.get(k) for k in ("id", "azienda", "titolo", "sede", "zona", "url", "data", "ats", "slug", "sezione",
                                         "ambiti", "dubbi", "anni", "lingua", "letto")},
                 "fit": m.testo_fit(o), "debole": m.testo_debole(o), "lingua_txt": m.testo_lingua(o), "ordine": n}
                for n, o in enumerate(sorted(tenute, key=lambda o: (o["sezione"] != "parigi", m.ordine(o))), 1)]
    f = Path(precedente) / "annunci_adatti.json"
    dettagli += [o for o in (json.loads(f.read_text()) if f.exists() else []) if (o["ats"], o["slug"].lower()) in riprese]
    with open(out / "annunci_adatti.json", "w", encoding="utf-8") as f:
        json.dump(dettagli, f, ensure_ascii=False, indent=1)
    with gzip.open(out / "annunci.csv.gz", "wt", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "ats", "slug", "azienda", "titolo", "sede", "zona", "data", "url", "lingua_testo",
                    "francese_richiesto", "esito", "motivo"])
        for a in annunci:
            e = esito.get(a["id"], ("fuori ruolo o doppione", ""))
            w.writerow([a["id"], a["ats"], a["slug"], a["azienda"], a["titolo"], a["location"], a["zona"], a["data"],
                        a["url"], a["lingua_testo"], int(a["francese_richiesto"]), *e])
        w.writerows([r[k] for k in r] for r in vecchi)
    campi = ["ats", "slug", "nome", "origine", "esito", "totale", "n_parigi", "n_francia", "letta_il"]
    with open(out / "bacheche_lette.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, campi, extrasaction="ignore")
        w.writeheader()
        w.writerows(bacheche)
    print("passano:", Counter(o["sezione"] for o in tenute), "· esclusi per lingua:", len(escluse))
    for o in dettagli[:400]:
        print(f"  [{o['sezione']}] {o['azienda']} | {o['titolo']} | {o['sede'][:50]} | {o['data']} | {o['url']}")


if __name__ == "__main__":
    {"leggi": leggi, "filtra": filtra}[sys.argv[1]](*sys.argv[2:5])
