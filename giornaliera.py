# ============================================================
#  🎯 MAIL GIORNALIERA: offerte nuove per lavorare a Parigi
#
#  Tre bacini di annunci:
#   1. le aziende della lista "Aziende Target Europa" (newsletter.py, fonti.py)
#   2. le altre aziende di Parigi (raccolta_parigi.py, codice di Paris Jobs)
#   3. LinkedIn, ultime 24 ore, se c'è il secret APIFY_TOKEN (linkedin.py)
#  Un solo filtro: quello di jobs-aggregator (config.yaml), per non averne due copie.
#
#  python giornaliera.py              → invia la mail del giorno
#  python giornaliera.py --anteprima  → scrive anteprima.html, nessuna mail, nessuno storico
#
#  Cartelle dei repo pubblici accanto a questo (scaricate dal workflow):
#   FILTRO_DIR (jobs-aggregator), PARIGI_DIR (francyrussotti-paris)
# ============================================================

import html as html_lib
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import fonti as tf
import lingue
import linkedin
import newsletter as nl

FILTRO_DIR = os.environ.get("FILTRO_DIR", "jobs-aggregator")
PARIGI_DIR = os.environ.get("PARIGI_DIR", "francyrussotti-paris")
ANTEPRIMA_FILE = "anteprima.html"
TIMEOUT_PARIGI = 25 * 60

# Anni di esperienza richiesti: da ANNI_TROPPI in su l'annuncio non è junior/mid e
# finisce nell'elenco breve in fondo; da ANNI_ALTI è un punto debole.
ANNI_ALTI, ANNI_TROPPI = 3, 5
SEZIONI = [("parigi", "Parigi e Île-de-France"), ("ripiego", "Altre sedi (ripiego)"),
           ("dubbie", "Poco probabili, solo link")]
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
        "settembre", "ottobre", "novembre", "dicembre"]
GIORNI = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]


def adesso():
    return datetime.now(ZoneInfo("Europe/Rome"))


# ------------------------------------------------------------
#  Lettura della descrizione
# ------------------------------------------------------------

_NUMERI = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "ten": 10}
_N = r"(\d{1,2}|" + "|".join(_NUMERI) + r")"
RE_ANNI = re.compile(rf"(?i)\b{_N}\s*(?:\+|plus\b)?\s*(?:(?:-|–|to|à|or|/)\s*(?:\d{{1,2}}|{'|'.join(_NUMERI)})\s*\+?\s*)?"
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


_FR = r"\b(?:french|fran[cç]ais|francese)\b(?!\s+(?:market|compan\w+|customers?|clients?|ecosystem|start-?ups?|law|offices?|teams?|tax|speaking customers))"
RE_FR = re.compile(rf"(?i){_FR}")
RE_FR_CHIESTO = re.compile(r"(?i)\b(fluen\w*|nativ\w*|bilingual|bilingue|proficien\w*|professional|essential|required|"
                           r"mandatory|must|courant|c1|c2|b2)\b")
RE_FR_FACOLTATIVO = re.compile(r"(?i)\b(plus|bonus|asset|advantage\w*|prefer\w*|nice[- ]to[- ]have|appreciated|ideally|"
                               r"desirable|optional|helpful|welcome|not (?:required|mandatory|necessary)|or french|french (?:and/)?or)\b")


def francese_obbligatorio(testo):
    """Frase che chiede il francese, "" se manca o è solo gradito. Si guarda la proposizione, non la
    frase intera: in "fluent in English and French, other languages are a plus" il "plus" è d'altro."""
    for frase in lingue._frasi(testo):
        for parte in re.split(r"[,;:.()]", frase):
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
                "lever.co/insiderone": "Insider One", "visa.wd5.myworkdayjobs.com": "Visa"}


def nome_vero(o):
    return next((n for sito, n in NOMI_DA_SITO.items() if sito in o["url"]), o["azienda"])


def sede_breve(sede):
    """"France - Remote, …, Paris, …" con dieci città diventa "Paris e altre sedi"."""
    return sede if len(sede) <= 60 else "Paris e altre sedi" if "paris" in sede.lower() else sede[:57] + "…"


def candidate_parigi(dati):
    return [{**o, "azienda": nome_vero(o), "id": nl.job_id(o.get("azienda_id") or o["azienda"], o), "sede": o.get("location") or "",
             "lista": False, "open": False} for o in dati["offerte"] if o.get("titolo")]


def _chiave(o):
    """Stessa azienda e stesso titolo = stesso annuncio, anche da due portali."""
    pulisci = lambda s: re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()
    azienda = re.sub(r"\b(sas|sa|inc|gmbh|srl|spa|ltd|io)\b", " ", pulisci(o["azienda"]))
    return " ".join(azienda.split()), pulisci(o["titolo"])


def scegli(candidate, filtro, viste, oggi):
    """Filtro sul titolo e sulla sede. Segna in `viste` tutto ciò che passa.
    → offerte nuove con "sezione" (parigi, ripiego, dubbie), "ambiti", "dubbi"."""
    from aggregator.models import Offerta
    nuove, chiavi, gia_viste = [], set(), set()
    # Le aziende della lista per prime: a parità di annuncio vince la loro fonte
    for o in sorted(candidate, key=lambda o: not o["lista"]):
        e = filtro.valuta(Offerta(oggi, o["azienda"], o["titolo"], o["sede"], o["url"], "", o.get("data", "")))
        if e.sezione == "Escluso":
            continue
        a_parigi = e.citta == "Parigi" or "Parigi" in e.motivo or \
            bool(re.search(r"(?i)\bfranc(e|ia)\b", o["sede"]))
        if not a_parigi and e.sezione != "Match":
            continue                                   # il ripiego solo se è un match pieno
        k = _chiave(o)
        gia = o["id"] in viste
        viste[o["id"]] = oggi
        if gia:
            gia_viste.add(k)
        if gia or k in chiavi:
            continue
        chiavi.add(k)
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
        nuove.append({**o, "sezione": sezione, "ambiti": list(dict.fromkeys(ambiti)), "dubbi": dubbi})
    return [o for o in nuove if _chiave(o) not in gia_viste]


def normalizza_titolo(t):
    from aggregator.filters import normalizza
    return normalizza(t)


def approfondisci(nuove):
    """Legge le descrizioni: toglie chi chiede il francese o una lingua non parlata, sposta
    tra le poco probabili chi chiede troppa esperienza. → (tenute, escluse)"""
    def leggi(o):
        if not o.get("testo"):
            o.pop("testo", None)
            o["testo"] = tf.descrizione(o)

    with ThreadPoolExecutor(max_workers=6) as ex:
        list(ex.map(leggi, nuove))
    tenute, escluse = [], []
    for o in nuove:
        testo = o.pop("testo", "") or ""
        # Una pagina vuota o costruita in JavaScript non prova nulla sulle lingue
        letto = len(testo) >= 600
        escludi, motivo, francese = lingue.valuta(o["titolo"], testo)
        frase = francese_obbligatorio(testo)
        if escludi or francese or frase:
            escluse.append((o, motivo or f"francese richiesto {f'«{frase}»' if frase else ''}".strip()))
            continue
        o["anni"] = anni_richiesti(testo)
        titolo = o["titolo"].lower()[:25]      # il titolo ripetuto non è un requisito
        o["lingua"] = [f for f in requisito_lingua(testo, 4) if titolo not in f.lower()][:2] if letto else None
        o["letto"] = letto
        o["frasi_anni"] = [f.strip()[:140] for f in lingue._frasi(testo) if re.search(r"(?i)\byears?\b", f)]
        if o["anni"] and o["anni"] >= ANNI_TROPPI and o["sezione"] != "dubbie":
            o["sezione"] = "dubbie"
        tenute.append(o)
    return tenute, escluse


def testo_fit(o):
    pezzi = []
    if "mercato italiano" in o["ambiti"]:
        pezzi.append("mercato italiano")
    ambiti = [a for a in o["ambiti"] if a != "mercato italiano"]
    if "partnership e business development" in ambiti and "business development" in ambiti:
        ambiti.remove("business development")
    pezzi += ambiti
    if o["open"]:
        pezzi.append("azienda di open innovation")
    elif o["lista"]:
        pezzi.append("azienda della tua lista")
    if o.get("anni") and o["anni"] < ANNI_ALTI:
        pezzi.append(f"esperienza richiesta bassa ({o['anni']}+ anni)")
    return ", ".join(dict.fromkeys(pezzi)) or "nessun ambito cercato nel titolo"


def leggibile(dubbio):
    """I motivi del filtro, scritti per chi legge la mail."""
    for modello, testo in [
        (r"titolo generico .*", "titolo generico"),
        (r"mercato italiano ma vendita diretta .*", "vendita diretta, contatti a freddo: ripiego"),
        (r"customer success: .*", "il titolo non dice quale mercato segue"),
        (r".*: verificare contenuto e livello", "contenuto e livello da verificare"),
        (r"«(.+)»: verificare il livello", r"livello forse alto («\1»)"),
        (r"pubblicata il (\d{4})-(\d\d)-(\d\d).*", r"pubblicata il \3/\2/\1, forse vecchia"),
    ]:
        if re.fullmatch(modello, dubbio):
            return re.sub(modello, testo, dubbio, count=1)
    return dubbio


PRIORITA = {"innovation consulting", "spazio", "energia", "bandi e fondi", "open innovation e startup"}


def ordine(o):
    """Prima i settori dell'obiettivo e il mercato italiano; in fondo vendita diretta e testi non letti."""
    vendita = any("vendita diretta" in d for d in o["dubbi"])
    return (vendita, not o.get("letto"), not (o["open"] or PRIORITA & set(o["ambiti"])),
            "mercato italiano" not in o["ambiti"], (o.get("anni") or 0) >= ANNI_ALTI, len(o["dubbi"]),
            nl.eta_giorni(o.get("data")) or 0)


def testo_debole(o):
    pezzi = []
    if o.get("anni") and o["anni"] >= ANNI_ALTI:
        pezzi.append(f"chiede {o['anni']}+ anni di esperienza")
    if o["sezione"] == "ripiego":
        pezzi.append("non è a Parigi")
    pezzi += [leggibile(d) for d in o["dubbi"] if not d.startswith("sede vicina")]
    if not o.get("letto"):
        pezzi.append("descrizione non leggibile in automatico: lingua ed esperienza da controllare")
    elif not o.get("anni"):
        pezzi.append("anni di esperienza non indicati")
    return "; ".join(dict.fromkeys(pezzi)) or "nessuno rilevato dal testo"


def testo_lingua(o):
    if o.get("lingua") is None:
        return "non verificata"
    if not o["lingua"]:
        return "nessun requisito scritto nell'annuncio"
    return " / ".join(f"«{f}»" for f in o["lingua"])


# ------------------------------------------------------------
#  Email (stile della Big4 Jobs)
# ------------------------------------------------------------

def conta(n):
    return f"{n} nuova offerta" if n == 1 else f"{n} nuove offerte"


def oggetto(offerte):
    principali = [o for o in offerte if o["sezione"] != "dubbie"]
    par = sum(o["sezione"] == "parigi" for o in principali)
    data = f"{adesso():%d/%m/%Y}"
    if not principali:
        return f"🎯 Lavoro a Parigi {data} — nessuna offerta nuova"
    return f"🎯 Lavoro a Parigi {data} — {conta(len(principali))}" + ("" if par == len(principali) else f" ({par} a Parigi)")


def genera_html(offerte, stat):
    esc = html_lib.escape
    sans = "font-family:-apple-system,'Segoe UI',Helvetica,Arial,sans-serif;"
    serif = "font-family:Georgia,'Times New Roman',serif;"
    ink, grigio, chiaro, linea, accento = "#111827", "#6b7280", "#9ca3af", "#e5e7eb", "#0E6B6F"
    d = adesso()
    oggi = f"{GIORNI[d.weekday()]} {d.day} {MESI[d.month - 1]} {d.year}"
    gruppi = {s: [o for o in offerte if o["sezione"] == s] for s, _ in SEZIONI}
    principali = len(gruppi["parigi"]) + len(gruppi["ripiego"])
    titolo = f"{conta(principali)} oggi" if principali else "Nessuna offerta nuova oggi"

    def riga(nome, testo):
        return (f'<div style="margin-top:4px;{sans}font-size:13px;line-height:1.5;color:{grigio};">'
                f'<strong style="color:{ink};font-weight:600;">{nome}:</strong> {esc(testo)}</div>')

    corpo, numero = "", 0
    for s, nome in SEZIONI:
        if not gruppi[s]:
            continue
        voci = ""
        for o in sorted(gruppi[s], key=ordine):
            url = esc(o["url"] or "#")
            if s == "dubbie":
                motivo = (f"chiede {o['anni']}+ anni" if (o.get("anni") or 0) >= ANNI_TROPPI
                          else "altra area" if any(" ma area «" in x for x in o["dubbi"]) else "titolo generico")
                voci += (f'<tr><td style="padding:6px 0;{sans}font-size:13px;line-height:1.5;color:{grigio};">'
                         f'<a href="{url}" style="color:{ink};">{esc(o["titolo"])}</a> · {esc(o["azienda"])} · '
                         f'{motivo}</td></tr>')
                continue
            numero += 1
            quando = nl._quando(o.get("data"))
            meta = [f'<strong style="color:{ink};font-weight:600;">{esc(o["azienda"])}</strong>', esc(sede_breve(o["sede"]))]
            if quando:
                meta.append(f'<span style="color:#047857;font-weight:600;">{quando}</span>'
                            if quando in ("oggi", "ieri") else esc(quando))
            voci += f"""
          <tr><td style="padding:16px 0;border-bottom:1px solid {linea};">
            <a href="{url}" style="{serif}font-size:18px;line-height:1.35;color:{ink};
               text-decoration:none;">{numero}. {esc(o['titolo'])}</a>
            <div style="margin-top:4px;{sans}font-size:13px;line-height:1.6;color:{grigio};">
              {' &nbsp;·&nbsp; '.join(m for m in meta if m)}</div>
            {riga("Lingua", testo_lingua(o))}{riga("Perché sì", testo_fit(o))}{riga("Punto debole", testo_debole(o))}
            <div style="margin-top:6px;{sans}font-size:13px;"><a href="{url}" style="color:{ink};font-weight:600;">
              Apri l'annuncio&nbsp;→</a></div>
          </td></tr>"""
        corpo += f"""
      <tr><td style="padding:28px 32px 0;">
        <div style="{sans}font-size:13px;font-weight:700;letter-spacing:2px;text-transform:uppercase;
                    color:{ink};">{esc(nome)} <span style="color:{chiaro};font-weight:400;">· {len(gruppi[s])}</span></div>
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0">{voci}</table>
      </td></tr>"""
    if not principali:
        corpo = f"""
      <tr><td style="padding:16px 32px 0;{sans}font-size:15px;line-height:1.6;color:{grigio};">
        {stat['letti']} annunci letti: nessuno di quelli nuovi supera il filtro.</td></tr>""" + corpo

    note = []
    if stat["escluse"]:
        note.append(f"Escluse dopo la lettura del testo: {stat['escluse']} (francese o altra lingua non parlata).")
    if stat["problemi"]:
        nomi = stat["problemi"]
        note.append(f"Fonti non lette oggi: {len(nomi)} ({', '.join(nomi[:12])}{'…' if len(nomi) > 12 else ''}).")
    if stat.get("linkedin"):
        note.append(f"LinkedIn non letto oggi: {stat['linkedin']}.")
    note.append("Welcome to the Jungle blocca la lettura automatica: non è coperta.")
    note.append("«Perché sì» e «Punto debole» sono dedotti da titolo e testo con regole automatiche.")
    return f"""<!DOCTYPE html>
<html lang="it"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light"><title>{esc(titolo)}</title></head>
<body style="margin:0;padding:0;background:#ffffff;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="#ffffff">
  <tr><td align="center" style="padding:16px 0 32px;">
    <table role="presentation" width="600" cellpadding="0" cellspacing="0" style="width:100%;max-width:600px;">
      <tr><td style="padding:24px 32px 20px;border-bottom:2px solid {ink};">
        <div style="{sans}font-size:12px;font-weight:700;letter-spacing:3px;color:{accento};">LAVORO A PARIGI</div>
        <div style="margin-top:2px;{sans}font-size:12px;color:{grigio};">{oggi}</div>
        <div style="margin-top:18px;{serif}font-size:32px;line-height:1.15;color:{ink};">{titolo}</div>
      </td></tr>{corpo}
      <tr><td style="padding:36px 32px 0;"><div style="border-top:1px solid {linea};padding-top:14px;{sans}
          font-size:11px;line-height:1.6;color:{chiaro};">
        {stat['letti']} annunci letti: {stat['letti_lista']} dalle aziende della lista, {stat['letti_parigi']}
        da altre aziende a Parigi{f", {stat['letti_linkedin']} da LinkedIn" if stat.get('letti_linkedin') else ""}.<br>{'<br>'.join(esc(n) for n in note)}</div></td></tr>
    </table>
  </td></tr>
</table></body></html>"""


# ------------------------------------------------------------
#  Main
# ------------------------------------------------------------

def gia_inviata(seen, oggi, forza=False):
    return not forza and seen.get("ultimo_invio") == oggi


def main():
    anteprima = "--anteprima" in sys.argv
    oggi = f"{adesso():%Y-%m-%d}"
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
    # In fondo: a parità di annuncio vince il link dell'azienda, non quello di LinkedIn
    da_linkedin, errore_linkedin = linkedin.leggi()
    social = candidate_parigi({"offerte": da_linkedin or []})
    for aid, f, offerte, err in risultati:
        print(f"   {aziende[aid]['n'][:40]:40s} {tf.chiave_fonte(f)[:45]:45s} "
              + (f"❌ {err}" if err else f"{len(offerte)} offerte"))

    viste = dict(seen.get("proposte") or {})
    nuove, escluse = approfondisci(scegli(lista + altre + social, filtro, viste, oggi))
    for o, motivo in escluse:
        print(f"   ✂️  {o['azienda'][:30]} · {o['titolo'][:60]} → {motivo}")
    for o in nuove:
        print(f"   • [{o['sezione']}] {o['azienda']} | {o['titolo']} | {o['sede']} | {testo_lingua(o)} | "
              f"{testo_debole(o)} | {o['url']}")
        if o["letto"] and not o["anni"] and o["frasi_anni"]:
            print(f"       anni citati ma non riconosciuti come requisito: {o['frasi_anni'][:3]}")

    errori = [aziende[r[0]]["n"] for r in risultati if r[3]]
    lette_lista = sum(len(r[2] or []) for r in risultati)
    stat = {"letti": lette_lista + len(altre) + len(social), "letti_linkedin": len(social),
            "linkedin": errore_linkedin, "letti_lista": lette_lista, "letti_parigi": len(altre),
            "escluse": len(escluse), "problemi": list(dict.fromkeys(list(parigi["errori"]) + errori))}
    # Rete caduta: "nessuna offerta nuova" sarebbe falso, quindi la run fallisce senza inviare
    rete_ko = len(errori) > len(risultati) / 2 or not altre
    print(f"\n📊 {stat['letti']} annunci · {len(nuove)} nuovi · {len(escluse)} esclusi per lingua · "
          f"{len(stat['problemi'])} fonti non lette · Parigi: {parigi['conteggi']} {parigi['errori']} · "
          f"LinkedIn: {'saltato, manca APIFY_TOKEN' if da_linkedin is None else errore_linkedin or len(social)}")

    html = genera_html(nuove, stat)
    if anteprima:
        with open(ANTEPRIMA_FILE, "w", encoding="utf-8") as f:
            f.write(html)
        print(f"📝 {ANTEPRIMA_FILE} · oggetto: {oggetto(nuove)}")
        return
    if rete_ko and not nuove:
        print("❌ Run FALLITA: troppe fonti non raggiungibili, mail non inviata")
        sys.exit(1)
    stato = nl.invia_email(html, oggetto(nuove))
    if stato != "ok":
        print(f"❌ Run FALLITA: invio email: {stato}. Storico non aggiornato, si riprova alla prossima run")
        sys.exit(1)

    limite = f"{adesso() - timedelta(days=nl.GIORNI_OBLIO):%Y-%m-%d}"
    seen["proposte"] = {i: g for i, g in sorted(viste.items()) if g >= limite}
    # "storico" serve anche al riepilogo del lunedì di jobs-aggregator
    seen["ids"].update({o["id"]: oggi for o in lista})
    seen["ids"] = {i: g for i, g in seen["ids"].items() if g >= limite}
    seen["storico"].append({"data": oggi, "conteggi": {
        tf.chiave_fonte(f): (len(x) if x is not None else None) for _, f, x, _ in risultati}})
    seen["ultima_run"] = seen["ultimo_invio"] = oggi
    nl.salva_seen(seen)
    print(f"💾 Storico salvato ({len(seen['proposte'])} offerte proposte)")


if __name__ == "__main__":
    main()
