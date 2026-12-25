# ============================================================
#  🎯 MAIL GIORNALIERA: offerte nuove per lavorare a Parigi
#
#  Cinque bacini di annunci:
#   1. le aziende della lista "Aziende Target Europa" (newsletter.py, fonti.py)
#   2. le altre aziende di Parigi (raccolta_parigi.py, codice di Paris Jobs)
#   3. le aziende promettenti della mappa di Parigi (promettenti.py)
#   4. le organizzazioni internazionali con sede a Parigi (organizzazioni.py)
#   5. LinkedIn, ultime 24 ore, se c'è il secret APIFY_TOKEN (linkedin.py)
#  Un solo filtro: quello di jobs-aggregator (config.yaml), per non averne due copie.
#
#  python giornaliera.py              → invia la mail del giorno
#  python giornaliera.py --anteprima  → scrive anteprima.html, nessuna mail, nessuno storico
#
#  Cartelle dei repo pubblici accanto a questo (scaricate dal workflow):
#   FILTRO_DIR (jobs-aggregator), PARIGI_DIR (francyrussotti-paris)
# ============================================================

import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import date_annunci
import dettagli
import fonti as tf
import lingue
import linkedin
import mail
import newsletter as nl
import organizzazioni
import promettenti

FILTRO_DIR = os.environ.get("FILTRO_DIR", "jobs-aggregator")
PARIGI_DIR = os.environ.get("PARIGI_DIR", "francyrussotti-paris")
ANTEPRIMA_FILE = "anteprima.html"
PAGINE_DIR = "annunci"
ULTIMA_FILE = os.path.join(nl.DIR, "ultima_mail.json")     # per rimandare l'ultima mail su richiesta
IN_ATTESA_FILE = os.path.join(nl.DIR, "in_attesa.json")
TIMEOUT_PARIGI = 25 * 60

# Anni di esperienza richiesti: da ANNI_TROPPI in su l'annuncio non è junior/mid e
# finisce nell'elenco breve in fondo; da ANNI_ALTI è un punto debole.
ANNI_ALTI, ANNI_TROPPI = mail.ANNI_ALTI, mail.ANNI_TROPPI

adesso = mail.adesso


# ------------------------------------------------------------
#  Lettura della descrizione
# ------------------------------------------------------------

_NUMERI = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "ten": 10}
_N = r"(\d{1,2}|" + "|".join(_NUMERI) + r")"
RE_ANNI = re.compile(rf"(?i)\b{_N}\s*(?:\(\d{{1,2}}\)\s*)?(?:\+|plus\b)?\s*(?:(?:-|–|to|à|or|/)\s*(?:\d{{1,2}}|{'|'.join(_NUMERI)})\s*\+?\s*(?:to\s+)?)?"
                     r"(?:years?|yrs?|ans|anni)\b['’]?")
RE_ESPERIENZA = re.compile(r"(?i)\b(experience|exp[ée]rience|esperienza|track record|background|worked|working)\b")
# "5–8 years in partner success", "5+ years closing SaaS deals": esperienza senza dirlo
RE_ANNI_DI = re.compile(r"(?i)\s*(?:in|as|\w+ing)\b")
# "Over the past 10 years", "we have 15 years of experience": parla dell'azienda
RE_AZIENDA = re.compile(r"(?i)\b(we|we've|our|company|founded|past|last|next|history|since|over the)\b")


def anni_richiesti(testo):
    """Anni di esperienza chiesti (il valore più alto tra i minimi citati), None se non indicati."""
    trovati = []
    for frase in lingue._frasi(testo):
        for m in RE_ANNI.finditer(frase):
            prima, dopo = frase[max(0, m.start() - 50):m.start()], frase[m.end():m.end() + 80]
            if not (RE_ESPERIENZA.search(prima + " " + dopo) or RE_ANNI_DI.match(dopo)) or RE_AZIENDA.search(prima):
                continue
            n = _NUMERI.get(m.group(1).lower()) or int(m.group(1))
            if 0 < n <= 15:
                trovati.append(n)
    return max(trovati, default=None)


RE_LINGUA = re.compile(r"(?i)\b(english|anglais|inglese|french|fran[cç]ais|francese|italian[oa]?|italien|"
                       r"spanish|espagnol|spagnolo|german|allemand|tedesco|dutch|portuguese)\b")
RE_REQUISITO = re.compile(r"(?i)\b(fluen\w*|nativ\w*|bilingual|bilingue|proficien\w*|speak\w*|spoken|written|"
                          r"languages?|langues?|lingu[ae]|mother tongue|command|courant|madrelingua|c1|c2|b2|"
                          r"(?:is|are|would be|as) an? (?:strong )?(?:plus|bonus|asset)|a plus|required|mandatory)\b")


def requisito_lingua(testo, quante=2):
    """Le frasi dell'annuncio sulle lingue, citate com'è scritto. [] se non ce ne sono."""
    citate = []
    for frase in lingue._frasi(testo):
        frase = re.sub(r"\s+", " ", frase).strip(" -*–·")
        for m in RE_LINGUA.finditer(frase):
            if RE_REQUISITO.search(frase[max(0, m.start() - 60):m.end() + 60]):
                if len(frase) > 170:
                    a = max(0, m.start() - 80)
                    frase = ("…" if a else "") + frase[a:a + 165].strip() + "…"
                if frase not in citate:
                    citate.append(frase)
                break
        if len(citate) == quante:
            break
    return citate


RE_INGLESE_O_FRANCESE = re.compile(r"(?i)\b(?:english or french|french or english|one of the two\b[^.\n]{0,60}english and french\)?|"
                                   r"english and french\. [^.\n]{0,40}\bone of these)\b")


def inglese_o_francese(testo):
    """Etichetta se basta una delle due lingue, "" altrimenti. Va letta sul testo intero: l'UNESCO va a capo tra
    "English or French language skills and" e "Good knowledge of the other language is an asset" (24/12/2026)."""
    m = RE_INGLESE_O_FRANCESE.search(testo or "")
    if not m:
        return ""
    altra = re.search(r"(?i)^[^.;]{0,120}\bthe other\b(?! than)[^.;\n]{0,60}", testo[m.end():])
    # "willingness to learn, the other": anche ciò che precede
    coda = altra.group(0) if altra else ""
    if re.search(r"(?i)willing|commitment|learn", coda):
        return "Inglese o francese, l'altra da imparare"
    if re.search(r"(?i)asset|desirable|advantage|\bplus\b|prefer", coda):
        return "Inglese o francese, l'altra gradita"
    return "Inglese o francese"


_FR = r"\b(?:french|fran[cç]ais|francese)\b(?!\s+(?:market|compan\w+|customers?|clients?|ecosystem|start-?ups?|law|offices?|teams?|tax|speaking customers))"
RE_FR = re.compile(rf"(?i){_FR}")
RE_FR_CHIESTO = re.compile(r"(?i)\b(fluen\w*|nativ\w*|bilingual|bilingue|proficien\w*|professional|essential|required|"
                           r"mandatory|must|courant|c1|c2|b2|excellent|strong|very good|perfect|written|spoken|verbal)\b")
RE_FR_FACOLTATIVO = re.compile(r"(?i)\b(plus|bonus|asset|advantage\w*|prefer\w*|nice[- ]to[- ]have|appreciated|ideally|"
                               r"desirable|optional|helpful|welcome|not (?:required|mandatory|necessary)|or french|french (?:and/)?or)\b")


def francese_obbligatorio(testo):
    """Frase che chiede il francese, "" se manca o è solo gradito. Si guarda la proposizione, non la
    frase intera: in "fluent in English and French, other languages are a plus" il "plus" è d'altro."""
    for frase in lingue._frasi(testo):
        for parte in re.split(r"[,;:.()]| [-–—] ", frase):
            if RE_FR.search(parte) and RE_FR_CHIESTO.search(parte) and not RE_FR_FACOLTATIVO.search(parte):
                # "Professional French, which is a plus" / "… French, preferred"
                dopo = frase[frase.find(parte) + len(parte):][:40]
                if not re.match(r"(?i)[,;:.( ]*(?:which |this |it )?(?:is |would be |will be )?(?:a |an )?(?:strong )?"
                                r"(?:plus|bonus|asset|preferred|nice)", dopo):
                    return re.sub(r"\s+", " ", frase).strip()[:160]
    return ""


# ------------------------------------------------------------
#  Raccolta e filtro
# ------------------------------------------------------------

def carica_filtro(cartella=None):
    cartella = cartella or FILTRO_DIR
    if cartella not in sys.path:
        sys.path.append(cartella)
    import yaml
    from aggregator.filters import Filtro
    with open(os.path.join(cartella, "config.yaml"), encoding="utf-8") as f:
        return Filtro(yaml.safe_load(f))


def leggi_parigi(cartella=None):
    """→ {"offerte", "conteggi", "errori"}; se la lettura fallisce, solo l'errore."""
    with tempfile.TemporaryDirectory() as tmp:
        uscita = os.path.join(tmp, "parigi.json")
        try:
            subprocess.run([sys.executable, "-u", os.path.abspath("raccolta_parigi.py"),
                            cartella or PARIGI_DIR, uscita], check=True, timeout=TIMEOUT_PARIGI,
                           env={k: v for k, v in os.environ.items() if not k.startswith(("GMAIL_", "EMAIL_", "APIFY_"))})
            with open(uscita, encoding="utf-8") as f:
                return json.load(f)
        except (subprocess.SubprocessError, OSError, ValueError) as e:
            return {"offerte": [], "conteggi": {}, "errori": {"Aziende di Parigi": e.__class__.__name__}}


def candidate_target(aziende, risultati):
    """Offerte delle aziende della lista, nel formato comune."""
    out = []
    for aid, f, offerte, _ in risultati:
        for o in offerte or []:
            luogo = tf.luogo(o)
            if luogo not in nl.SEZIONI_MOSTRATE or (luogo == "ND" and not aziende[aid].get("k")):
                continue
            sede = o.get("location") or ""
            if luogo == "PAR" and not re.search(r"(?i)\bparis\b", sede):
                sede = f"{sede}, Paris" if sede else "Paris"      # comuni dell'Île-de-France
            elif luogo == "FR" and not sede:
                sede = "France"
            out.append({**o, "id": nl.job_id(aid, o), "azienda": aziende[aid]["n"], "sede": sede,
                        "lista": True, "open": bool(aziende[aid].get("o"))})
    return out


# I portali dei fondi usano il nome della startup comprata: vale chi pubblica l'annuncio
NOMI_DA_SITO = {"salesforce.com": "Salesforce", "databricks.com": "Databricks", "paloaltonetworks.com": "Palo Alto Networks",
                "lever.co/insiderone": "Insider One", "visa.wd5.myworkdayjobs.com": "Visa", "smartrecruiters.com/AccorCorpo": "Accor", "smartrecruiters.com/MAZARS": "Forvis Mazars"}


def nome_vero(o):
    return next((n for sito, n in NOMI_DA_SITO.items() if sito in o["url"]), o["azienda"])


def in_attesa():
    """Annunci letti fuori dalla lettura del giorno (dati/in_attesa.json), da proporre una volta: dopo
    l'invio restano nello storico come gli altri. LinkedIn non permette la rilettura automatica della
    pagina, quindi la mail dice di controllare che siano ancora aperti."""
    return nl._leggi_json(IN_ATTESA_FILE, [])


def candidate_parigi(dati):
    return [{**o, "azienda": nome_vero(o), "id": nl.job_id(o.get("azienda_id") or o["azienda"], o), "sede": o.get("location") or "",
             "lista": False, "open": False} for o in dati["offerte"] if o.get("titolo")]


# Su LinkedIn gli stessi enti hanno un nome diverso da quello dei loro siti
ENTI = {"ocse": "oecd", "oecd ocde": "oecd", "european space agency esa": "european space agency", "esa": "european space agency"}


def _chiave(o):
    """Stessa azienda e stesso titolo = stesso annuncio, anche da un'altra fonte o ripubblicato."""
    def pulisci(t):
        return re.sub(r"[^a-z0-9]+", " ", normalizza_titolo(t).replace("&", " and ")).strip()
    azienda = re.sub(r"\b(sas|sa|inc|gmbh|srl|spa|ltd|io|com)\b", " ", pulisci(o["azienda"]))
    azienda = ENTI.get(" ".join(azienda.split()), azienda)
    titolo = re.sub(r"\b(paris|france|cdi|[hmfwdx](?: [hmfwdx]){1,3})\b", " ", pulisci(o["titolo"]))
    return " ".join(azienda.split()) + "|" + " ".join(titolo.split())


def scegli(candidate, filtro, viste, oggi):
    """Filtro sul titolo e sulla sede. Segna in `viste` tutto ciò che passa, per link e per
    azienda+titolo: chi è già stato proposto non torna, nemmeno con un altro link.
    → offerte nuove con "sezione" (parigi, ripiego, dubbie), "ambiti", "dubbi"."""
    from aggregator.models import Offerta
    passate, nuove, gia_viste = [], [], set()
    for o in candidate:
        e = filtro.valuta(Offerta(oggi, o["azienda"], o["titolo"], o["sede"], o["url"], "", o.get("data", "")))
        if o.get("scelta"):                # chiesto da Fra (dati/in_attesa.json): non passa dal filtro
            e.sezione, e.motivo = "Match", "ambito: " + ", ".join(o["scelta"])
        if o.get("ente") and e.motivo == "nessun ambito cercato nel titolo" and organizzazioni.RE_TITOLO_ENTE.search(o["titolo"]):
            e.sezione, e.motivo = "Da controllare", "titolo generico (ente internazionale)"
        a_parigi = e.citta == "Parigi" or "Parigi" in e.motivo or \
            bool(re.search(r"(?i)\bfranc(e|ia)\b", o["sede"]))
        if e.sezione == "Match" or (e.sezione != "Escluso" and a_parigi):   # il ripiego solo se è un match pieno
            passate.append((o, e, a_parigi))
    # Prima Parigi, poi le aziende della lista: a parità di annuncio vince la prima fonte.
    # Un ruolo già proposto altrove non nasconde lo stesso ruolo aperto poi a Parigi.
    for o, e, a_parigi in sorted(passate, key=lambda x: (not x[2], not x[0]["lista"])):
        base = _chiave(o)
        k = base if a_parigi else base + "|altrove"
        gia, doppione = o["id"] in viste, k in viste or base in viste
        viste[o["id"]] = viste[k] = oggi
        if gia:
            gia_viste.add(k)
        if gia or doppione:
            continue
        if e.sezione == "Match":
            ambiti, dubbi = e.motivo.replace("ambito: ", "").split(", "), []
        else:
            dubbi = e.motivo.split("; ")
            titolo = normalizza_titolo(o["titolo"])
            ambiti = [a for a, rx in {**filtro.includi, **filtro.par_includi}.items() if rx.search(titolo)]
            if filtro.par["mercato_italiano"].search(titolo):
                ambiti.append("mercato italiano")
        generico = any(d.startswith("titolo generico") for d in dubbi)
        altra_area = any(" ma area «" in d for d in dubbi)
        incerta = (generico and not o["open"] and "mercato italiano" not in ambiti) or altra_area
        sezione = "ripiego" if not a_parigi else "dubbie" if incerta else "parigi"
        nuove.append({**o, "sezione": sezione, "ambiti": list(dict.fromkeys(ambiti)), "dubbi": dubbi, "chiave": k})
    return [o for o in nuove if o["chiave"] not in gia_viste]


def normalizza_titolo(t):
    from aggregator.filters import normalizza
    return normalizza(t)


RUOLI_CLIENTI = {"partnership e business development", "business development", "customer success", "mercato italiano"}


def approfondisci(nuove, quota=None):
    """Legge le descrizioni: toglie chi chiede il francese o una lingua non parlata, sposta
    tra le poco probabili chi chiede troppa esperienza. → (tenute, escluse)"""
    def leggi(o):
        if not o.get("testo") and "linkedin.com" not in o["url"]:
            o.pop("testo", None)
            o["testo"] = tf.descrizione(o)
        elif ".teamtailor.com" in o["url"]:       # il contratto sta solo nella pagina, non nell'elenco
            pagina = {"url": o["url"]}
            tf.descrizione(pagina)
            if pagina.get("contratto"):
                o["contratto"] = pagina["contratto"]

    with ThreadPoolExecutor(max_workers=6) as ex:
        list(ex.map(leggi, nuove))
    tenute, escluse = [], []
    for o in nuove:
        testo = o.pop("testo", "") or ""
        # Una pagina vuota o costruita in JavaScript non prova nulla sulle lingue
        letto = len(testo) >= 600
        escludi, motivo, francese = lingue.valuta(o["titolo"], testo)
        frase = francese_obbligatorio(testo) or (organizzazioni.altra_lingua(testo) if o.get("ente") else "")
        if escludi or francese or frase:
            escluse.append((o, motivo or f"francese richiesto {f'«{frase}»' if frase else ''}".strip()))
            continue
        o["anni"] = anni_richiesti(testo)
        o["dettagli"] = dettagli.estrai(o, testo)
        titolo = o["titolo"].lower()[:25]      # il titolo ripetuto non è un requisito
        o["lingua"] = [f for f in requisito_lingua(testo, 4) if titolo not in f.lower()][:2] if letto else None
        if o.get("lingua_letta"):         # citazione già verificata a mano (dati/in_attesa.json)
            o["lingua"], letto = o["lingua_letta"], True
        o["letto"] = letto
        o["alternativa"] = inglese_o_francese(testo)
        if o.get("ente") and not o["scadenza"]:
            o["scadenza"] = organizzazioni.scadenza_nel_testo(testo)
        o["frasi_anni"] = [f.strip()[:140] for f in lingue._frasi(testo) if re.search(r"(?i)\byears?\b", f)]
        # Fra non vuole vendere con obiettivi numerici: quei ruoli restano, ma in fondo
        m = quota.search(testo) if quota and RUOLI_CLIENTI & set(o["ambiti"]) else None
        if m:
            o["dubbi"].insert(0, f"obiettivi di vendita nel testo («{m.group(0).lower()}»)")
        if o["sezione"] == "parigi" and (m or any("vendita diretta" in d for d in o["dubbi"])):
            o["sezione"] = "vendita"
        if o.get("ente") and not o["anni"] and organizzazioni.RE_P3.search(f"{o.get('grado')} {o['titolo']}"):
            o["dubbi"].append("livello P-3, all'ONU di norma 5 anni di esperienza")
            o["sezione"] = "dubbie"
        if o["anni"] and o["anni"] >= ANNI_TROPPI and o["sezione"] != "dubbie":
            o["sezione"] = "dubbie"
        tenute.append(o)
    return tenute, escluse


# ------------------------------------------------------------
#  Main
# ------------------------------------------------------------

def gia_inviata(seen, oggi, forza=False):
    return not forza and seen.get("ultimo_invio") == oggi


def scrivi_pagina(offerte, oggi):
    """La mail la collega: il workflow la pubblica subito dopo l'invio."""
    altri = mail.pagina_altri(offerte)
    if altri:
        os.makedirs(PAGINE_DIR, exist_ok=True)
        with open(os.path.join(PAGINE_DIR, f"{oggi}.md"), "w", encoding="utf-8") as f:
            f.write(altri)


def rimanda(oggi):
    """Rispedisce gli annunci dell'ultima mail con la grafica attuale. Lo storico non cambia."""
    with open(ULTIMA_FILE, encoding="utf-8") as f:
        ultima = json.load(f)
    offerte = ultima["offerte"]
    print(f"🔁 Rimando l'ultima mail: {mail.oggetto(offerte)}")
    stato = nl.invia_email(mail.genera_html(offerte, ultima["stat"]), mail.oggetto(offerte), mail.NOME)
    if stato != "ok":
        print(f"❌ Run FALLITA: invio email: {stato}")
        sys.exit(1)
    scrivi_pagina(offerte, oggi)


def main():
    anteprima = "--anteprima" in sys.argv
    oggi = f"{adesso():%Y-%m-%d}"
    if "--rimanda" in sys.argv:
        return rimanda(oggi)
    print(f"\n🎯 LAVORO A PARIGI  {adesso():%d/%m/%Y %H:%M}{'  (anteprima, nessun invio)' if anteprima else ''}\n")
    try:
        seen = nl.carica_seen()
    except nl.SeenIlleggibile as e:
        print(f"❌ {e}\n   Run interrotta: senza storico tutte le offerte risulterebbero nuove.")
        sys.exit(1)
    forza = os.environ.get("NEWSLETTER_FORZA", "").strip().lower() in ("1", "true", "yes", "si", "sì")
    if not anteprima and gia_inviata(seen, oggi, forza):
        print(f"✅ Mail di oggi ({oggi}) già inviata: niente da fare.")
        return

    filtro = carica_filtro()
    aziende = nl.carica_aziende()
    risultati = nl.raccogli(aziende, nl.carica_fonti(aziende))
    parigi = leggi_parigi()
    lista, altre = candidate_target(aziende, risultati), candidate_parigi(parigi)
    try:
        dalla_mappa, mappa_mancate, mappa_lette = promettenti.leggi()
    except Exception as e:              # la mappa è un di più: la mail parte comunque
        dalla_mappa, mappa_mancate, mappa_lette = [], [f"mappa di Parigi ({e.__class__.__name__})"], 0
    della_mappa = candidate_parigi({"offerte": dalla_mappa})
    print(f"🗺️  Mappa di Parigi: {len(della_mappa)} annunci da {mappa_lette} bacheche, {len(mappa_mancate)} non lette")
    da_enti, enti_mancati, enti_letti = organizzazioni.leggi(oggi)
    enti = candidate_parigi({"offerte": da_enti})
    print(f"🏛️  Organizzazioni internazionali a Parigi: {enti_letti}, adatti per livello {len(enti)} · errori: {enti_mancati}")
    # In fondo: a parità di annuncio vince il link dell'azienda, non quello di LinkedIn
    da_linkedin, errore_linkedin = linkedin.leggi()
    social = candidate_parigi({"offerte": in_attesa() + (da_linkedin or [])})
    for aid, f, offerte, err in risultati:
        print(f"   {aziende[aid]['n'][:40]:40s} {tf.chiave_fonte(f)[:45]:45s} "
              + (f"❌ {err}" if err else f"{len(offerte)} offerte"))

    # L'anteprima parte da zero, altrimenti dopo l'invio del giorno sarebbe sempre vuota
    viste = {} if anteprima else dict(seen.get("proposte") or {})
    # Aziende tolte da Fra (dati/promettenti_tolte.txt): via da ogni fonte
    via = promettenti.tolte()
    tutte = [o for o in lista + enti + altre + della_mappa + social if promettenti.norma(o["azienda"]) not in via]
    nuove, escluse = approfondisci(scegli(tutte, filtro, viste, oggi), filtro.par["quota_nel_testo"])
    date_annunci.completa(nuove, oggi, filtro.giorni_vecchio or 60)
    for o, motivo in escluse:
        print(f"   ✂️  {o['azienda'][:30]} · {o['titolo'][:60]} → {motivo}")
    for o in nuove:
        print(f"   • [{o['sezione']}] {o['azienda']} | {o['titolo']} | {o['sede']} | {mail.testo_lingua(o)} | "
              f"{mail.testo_debole(o)} | {o['data'] or 'senza data'} {o['data_tipo']} | {o['url']}")
        if o["letto"] and not o["anni"] and o["frasi_anni"]:
            print(f"       anni citati ma non riconosciuti come requisito: {o['frasi_anni'][:3]}")

    errori = [aziende[r[0]]["n"] for r in risultati if r[3]]
    lette_lista = sum(len(r[2] or []) for r in risultati)
    stat = {"letti": lette_lista + len(altre) + len(della_mappa) + len(enti) + len(social), "letti_linkedin": len(da_linkedin or []),
            "linkedin": errore_linkedin, "letti_lista": lette_lista, "letti_parigi": len(altre),
            "escluse": len(escluse), "problemi": list(dict.fromkeys(list(parigi["errori"]) + list(enti_mancati) + errori + mappa_mancate))}
    # Rete caduta: "nessuna offerta nuova" sarebbe falso, quindi la run fallisce senza inviare
    rete_ko = len(errori) > len(risultati) / 2 or not altre
    print(f"\n📊 {stat['letti']} annunci · {len(nuove)} nuovi · {len(escluse)} esclusi per lingua · "
          f"{len(stat['problemi'])} fonti non lette · Parigi: {parigi['conteggi']} {parigi['errori']} · "
          f"LinkedIn: {'saltato, manca APIFY_TOKEN' if da_linkedin is None else errore_linkedin or len(social)}")

    html = mail.genera_html(nuove, stat)
    if anteprima:
        # Seconda esecuzione sugli stessi annunci e confronto con le mail già partite
        ripetuti = scegli(tutte, filtro, dict(viste), oggi)
        dopo_invio = scegli(tutte, filtro, dict(seen.get("proposte") or {}), oggi)
        print(f"🔁 Seconda esecuzione: {len(ripetuti)} ripetuti · nuovi rispetto alle mail già inviate: {len(dopo_invio)}")
        for o in dopo_invio:
            print(f"   🆕 {o['azienda']} | {o['titolo']} | {o['url']}")
        with open(ANTEPRIMA_FILE, "w", encoding="utf-8") as f:
            f.write(html)
        with open(ANTEPRIMA_FILE.replace(".html", ".json"), "w", encoding="utf-8") as f:
            json.dump({"offerte": nuove, "stat": stat}, f, ensure_ascii=False)
        print(f"📝 {ANTEPRIMA_FILE} · oggetto: {mail.oggetto(nuove)}")
        return
    if rete_ko and not nuove:
        print("❌ Run FALLITA: troppe fonti non raggiungibili, mail non inviata")
        sys.exit(1)
    stato = nl.invia_email(html, mail.oggetto(nuove), mail.NOME)
    if stato != "ok":
        print(f"❌ Run FALLITA: invio email: {stato}. Storico non aggiornato, si riprova alla prossima run")
        sys.exit(1)

    scrivi_pagina(nuove, oggi)
    with open(ULTIMA_FILE, "w", encoding="utf-8") as f:
        json.dump({"offerte": nuove, "stat": stat}, f, ensure_ascii=False)
    limite = f"{adesso() - timedelta(days=nl.GIORNI_OBLIO):%Y-%m-%d}"
    seen["proposte"] = {i: g for i, g in sorted(viste.items()) if g >= limite}
    # "storico" serve anche al riepilogo del lunedì di jobs-aggregator
    seen["ids"].update({o["id"]: oggi for o in lista})
    seen["ids"] = {i: g for i, g in seen["ids"].items() if g >= limite}
    seen["storico"].append({"data": oggi, "conteggi": {
        tf.chiave_fonte(f): (len(x) if x is not None else None) for _, f, x, _ in risultati}})
    seen["ultima_run"] = seen["ultimo_invio"] = oggi
    nl.salva_seen(seen)
    if os.path.exists(IN_ATTESA_FILE):
        with open(IN_ATTESA_FILE, "w", encoding="utf-8") as f:
            f.write("[]\n")
    print(f"💾 Storico salvato ({len(seen['proposte'])} offerte proposte)")


if __name__ == "__main__":
    main()
