"""Annunci a Parigi delle organizzazioni internazionali, letti ogni giorno dai loro siti ufficiali.

Chiesto da Fra il 24/12/2026: portare qui la parte parigina della sua newsletter settimanale sulle
organizzazioni internazionali. Quella copre il mondo e resta com'è; qui si leggono solo le fonti che
possono avere posti a Parigi:
  OCSE          portale SmartRecruiters
  ESA           jobs.esa.int (sede centrale a Parigi)
  Agenzie UE    eu-careers.europa.eu, portale unico di istituzioni e agenzie (a Parigi ESMA ed EBA)
  ONU           onehr.un.org, ricerca unica del sistema ONU: UNESCO, uffici di UNEP, Banca Mondiale…
"""
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import fonti as tf

RE_PARIGI = re.compile(r"(?i)\bparis\b")
MAX_PAGINE = 60
# Uffici che su OneHR scrivono mese/giorno/anno
MESE_PRIMA = {"WBG", "IMF", "IOM", "UNWomen", "WMO", "OAS", "IFAD"}
# Non junior/mid, oppure posti che non sono assunzioni internazionali: supporto locale (G), livelli alti
# (P-4 e oltre, D, GH), stage (I), esperti distaccati dai ministeri (SNE)
RE_GRADO_ESCLUSO = re.compile(r"(?i)^(?:G-?\d.*|GS-?\d.*|P-?[4-7].*|D-?\d.*|G[H-K]|I-?\d|intern.*|AST.*|SC\b.*|AD ?(?:9|1\d).*)$")
RE_CONTRATTO_ESCLUSO = re.compile(r"(?i)\b(?:intern(?:ship)?|trainee(?:ship)?|seconded national)\b")
RE_TITOLO_ESCLUSO = re.compile(r"(?i)\b(?:intern(?:ship)?s?|trainee(?:ship)?s?|stages?|stagiaires?|seconded national|national consultant|chief|"
                               r"compensation|payroll|medical|security)\b")
# Titoli tipici di questi enti che il filtro delle aziende non conosce: finiscono tra i meno adatti
RE_TITOLO_ENTE = re.compile(r"(?i)\b(?:officer|coordinator|polic(?:y|ies)|programmatic|analyst|economist|roster)\b")
# "Excellent English or French and good knowledge of the other language": il francese serve comunque.
# Non vale per "or a willingness to learn the other" (OCSE), che lo lascia imparare dopo
RE_ALTRA_LINGUA = re.compile(r"(?i)\b(?:english|french)\b[^.;]{0,60}\b(?:english|french)\b[^.;]{0,80}\bthe other\b(?! than)[^.;]{0,60}")
RE_DA_IMPARARE = re.compile(r"(?i)willing|commitment|learn|asset|desirable|advantage|plus\b|prefer")
RE_P3 = re.compile(r"(?i)\bP-?3\b")
_MESI = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def data_iso(testo, mese_prima=False):
    """"31 Jan 2027", "Jan 31, 2027", "31/01/2027", "2027-01-31T…" → "2027-01-31"; "" se non si legge."""
    t = testo or ""
    try:
        if m := re.search(r"(20\d\d)-(\d\d)-(\d\d)", t):
            return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
        if m := re.search(r"\b(\d{1,2})[/.](\d{1,2})[/.](20\d\d)\b", t):
            giorno, mese = (int(m[2]), int(m[1])) if mese_prima or "MM/DD" in t else (int(m[1]), int(m[2]))
            return date(int(m[3]), mese, giorno).isoformat()
        if m := re.search(r"\b(\d{1,2})[ -]([A-Za-z]{3})[a-z]*[ -](20\d\d)\b", t):
            return date(int(m[3]), _MESI.get(m[2].lower(), 0), int(m[1])).isoformat()
        if m := re.search(r"\b([A-Za-z]{3})[a-z]* (\d{1,2}),? (20\d\d)\b", t):
            return date(int(m[3]), _MESI.get(m[1].lower(), 0), int(m[2])).isoformat()
    except ValueError:
        pass
    return ""


def _pulito(html):
    return re.sub(r"\s+", " ", tf._testo(html)).strip()


def _offerta(ente, titolo, url, sede, data="", scadenza="", grado="", contratto=""):
    o = tf._offerta(titolo, url, sede, "FR", data=data, contratto=contratto)
    grado = "" if grado in ("-", "N/A") else grado
    # "CON" (ONU) e "Level 1 - Junior" (UNESCO) sono incarichi individuali a tempo, non assunzioni
    incarico = bool(re.match(r"(?i)CON$|Level \d", grado) or re.search(r"(?i)\bconsultant\b", titolo or ""))
    return {**o, "azienda": ente, "scadenza": scadenza, "grado": grado, "incarico": incarico, "ente": True}


def adatto(o, oggi):
    """Falso se scaduto, stage, posto di supporto locale o livello troppo alto. Sul resto decide il filtro comune."""
    return not (o["scadenza"] and o["scadenza"] < oggi or RE_GRADO_ESCLUSO.match(o["grado"])
                or RE_CONTRATTO_ESCLUSO.search(o.get("contratto") or "") or RE_TITOLO_ESCLUSO.search(o["titolo"]))


def altra_lingua(testo):
    """La frase che chiede sia inglese sia francese senza dirlo per nome, "" se manca o se si può imparare dopo."""
    m = next((m for m in RE_ALTRA_LINGUA.finditer(testo or "") if not RE_DA_IMPARARE.search(m.group(0))), None)
    return re.sub(r"\s+", " ", m.group(0)).strip()[:160] if m else ""


RE_CHIUSURA = re.compile(r"(?i)\b(?:closing date|applications? (?:will )?close on|application deadline|deadline for applications?)\b.{0,60}", re.S)


def scadenza_nel_testo(testo):
    """OCSE ed ESA la scrivono solo nel testo ("Applications will close on 24 January 2027"). "" se manca."""
    return next((d for d in (data_iso(m.group(0)) for m in RE_CHIUSURA.finditer(testo or "")) if d), "")


def ocse():
    return [{**_offerta("OCSE", o["titolo"], o["url"], o["location"], o["data"]), "dettaglio": o["dettaglio"]}
            for o in tf.smartrecruiters("OECD") if RE_PARIGI.search(o["location"])]


def esa():
    trovate, totale, lette = [], None, 0
    for _ in range(MAX_PAGINE):
        html = tf._get(f"https://jobs.esa.int/search/?q=&sortColumn=referencedate&sortDirection=desc&locale=en_US&startrow={lette}").text
        righe = re.findall(r'(?s)<tr class="data-row.*?</tr>|<li class="job-tile.*?</li>', html)
        if totale is None:
            m = re.search(r"of (?:<b>)?(\d+)(?:</b>| Jobs)", html)
            if not m and not righe and "jobTitle-link" not in html:
                raise tf.FonteErrore("elenco non trovato nella pagina")
            totale = int(m[1]) if m else len(righe)
        for r in righe:
            link = re.search(r'(?s)<a[^>]*?href="([^"]+)"[^>]*jobTitle-link[^>]*>(.*?)</a>|<a[^>]*jobTitle-link[^>]*href="([^"]+)"[^>]*>(.*?)</a>', r)
            if link and RE_PARIGI.search(_pulito(r)):
                testo = _pulito(r)
                trovate.append(_offerta("European Space Agency", _pulito(link[2] or link[4]), "https://jobs.esa.int" + (link[1] or link[3]),
                                        # l'indirizzo comincia con la prima sede: /job/Harwell-Head-of-…
                                        "Paris, France" if "/job/Paris-" in (link[1] or link[3]) else "Paris e altre sedi",
                                        contratto="internship" if re.search(r"(?i)\bintern(ship)?\b", testo) else ""))
        lette += len(righe)
        if not righe or lette >= totale:
            break
    return trovate


def agenzie_ue():
    trovate, viste = [], set()
    for pagina in range(MAX_PAGINE):
        html = tf._get(f"https://eu-careers.europa.eu/jobs_en?page={pagina}").text
        nuovi = 0
        for r in html.split('<ul class="eujmp-vacancy-result__top-meta">')[1:]:
            link = re.search(r'(?s)<a href="([^"]+)"[^>]*>(.*?)</a>', r.split("</ul>", 1)[-1])
            if not link or link[1] in viste:
                continue
            viste.add(link[1])
            nuovi += 1
            voci = [(_pulito(x), x) for x in re.findall(r"(?s)<li>(.*?)</li>", r)]
            sede = next((v for v, x in voci if "location-icon" in x), "")
            if not RE_PARIGI.search(sede):
                continue
            fine = re.search(r'<time datetime="([^"]+)"', r)
            ente = _pulito(re.split(r"</li>", r)[0])
            grado = next((v for v, _ in voci if re.match(r"(AD|AST|FG|SC)\b", v)), "")
            url = link[1] if link[1].startswith("http") else "https://eu-careers.europa.eu" + link[1]
            trovate.append(_offerta(ente, _pulito(link[2]), url, sede, scadenza=data_iso(fine and fine[1]), grado=grado,
                                    contratto=" / ".join(v for v, _ in voci if v not in (sede, grado, ente) and "deadline" not in v.lower())))
        if not nuovi:
            break
    if not viste:
        raise tf.FonteErrore("elenco non trovato nella pagina")
    return trovate


def onu():
    trovate, lette, totale = {}, 0, None
    for pagina in range(MAX_PAGINE * 3):
        dati = tf._json("https://onehr.un.org/ja/api/JobData/list", metodo="POST", json={
            "filter": "", "filterAttributes": {},
            "pagination": {"page": pagina, "itemPerPage": 50, "sortBy": "JobAggregatorID", "sortDirection": 1}})
        righe, totale = dati.get("result") or [], dati.get("count") or 0
        lette += len(righe)
        for x in righe:
            if RE_PARIGI.search(str(x.get("DutyStation") or "")) and str(x.get("Link") or "").startswith("http"):
                url = x["Link"].strip().replace(" ", "%20")
                trovate[url] = _offerta(str(x.get("Department") or "ONU").replace("_", " "), x.get("Title"), url, x["DutyStation"],
                                        scadenza=data_iso(str(x.get("EndDate") or ""), x.get("Department") in MESE_PRIMA), grado=str(x.get("Level") or ""),
                                        contratto=str(x.get("EmploymentModality") or "").strip("-"))
        if not righe or lette >= totale:
            break
    if lette < (totale or 1) * 0.9:
        raise tf.FonteErrore(f"lette {lette} righe su {totale}")
    return list(trovate.values())


FONTI = [("OCSE", ocse), ("ESA", esa), ("Agenzie UE", agenzie_ue), ("ONU", onu)]


def leggi(oggi):
    """→ (offerte adatte a Parigi, {fonte: errore}, {fonte: quante lette}). Una fonte rotta non ferma le altre."""
    def una(f):
        try:
            return f(), ""
        except Exception as e:
            return [], f"{e.__class__.__name__}: {e}"[:160]
    with ThreadPoolExecutor(len(FONTI)) as ex:
        esiti = list(ex.map(una, [f for _, f in FONTI]))
    offerte = [o for lista, _ in esiti for o in lista if adatto(o, oggi)]
    errori = {n: e for (n, _), (_, e) in zip(FONTI, esiti) if e}
    return offerte, errori, {n: len(x) for (n, _), (x, _) in zip(FONTI, esiti)}

