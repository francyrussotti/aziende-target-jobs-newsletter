"""Excel "dal generale al particolare" ed elenco delle aziende promettenti per la mail.

    python mappa/crea_excel.py DATI_SIRENE DATI_BACHECHE DATI_STARTUP USCITA.xlsx [anteprima.json]

Scrive anche dati/promettenti.json (letto da promettenti.py) e mappa/id_aziende.csv.gz.
anteprima.json, se c'è, dà le date di pubblicazione recuperate dalle pagine degli annunci.

PROMETTENTI: un'azienda entra nella mail se la sua bacheca è leggibile, non è già seguita da
un'altra fonte della mail e vale almeno una di queste condizioni:
  1. ha almeno un annuncio a Parigi/IDF che passa il filtro della mail;
  2. ha almeno 2 annunci a Parigi/IDF in inglese o italiano senza francese obbligatorio, di cui
     almeno uno di area business ma non di vendita (RE_BUSINESS, RE_VENDITA), e non risulta di settore C con un
     abbinamento affidabile al registro.
Non contano volontariato e annunci più vecchi di un anno (promettenti.valido) né le bacheche di
mappa/bacheche_escluse.csv (dimostrazioni, copie, annunci non di lavoro).
Chi entra resta finché la bacheca esiste. Per togliere un'azienda: dati/promettenti_tolte.txt.

Gli ID (AZ-000001…) stanno in mappa/id_aziende.csv.gz: chi c'è già tiene il suo, le aziende
nuove prendono i numeri successivi. Una stessa azienda può avere più chiavi (siren:,
bacheca:, lista:) e un solo ID.
"""
import csv
import gzip
import hashlib
import json
import re
import sys
import unicodedata
from collections import defaultdict
from datetime import date
from pathlib import Path

import xlsxwriter

QUI = Path(__file__).resolve().parent
sys.path.insert(0, str(QUI.parent))
import promettenti as fonte_mail  # noqa: E402
PROMETTENTI_FILE = QUI.parent / "dati/promettenti.json"
ANNO = date.today().year
ID_FILE = QUI / "id_aziende.csv.gz"
DIM = ["non dichiarata", "0", "1-9", "10-49", "50-249", "250 e oltre"]

# ---------------------------------------------------------------- settori: classificazione nostra
SEZIONI = [  # (divisioni NAF, settore)
    ((1, 3), "Agricoltura e pesca"), ((5, 9), "Estrazione"), ((10, 33), "Industria"), ((35, 35), "Energia"),
    ((36, 39), "Acqua e rifiuti"), ((41, 43), "Costruzioni"), ((45, 47), "Commercio"), ((49, 53), "Trasporti e logistica"),
    ((55, 56), "Alberghi e ristoranti"), ((58, 60), "Editoria e media"), ((61, 61), "Telecomunicazioni"),
    ((62, 63), "Informatica e dati"), ((64, 66), "Finanza e assicurazioni"), ((68, 68), "Immobiliare"),
    ((69, 69), "Legale e contabile"), ((70, 70), "Consulenza e direzioni di gruppo"), ((71, 71), "Ingegneria e architettura"),
    ((72, 72), "Ricerca e sviluppo"), ((73, 75), "Pubblicità, design, altri servizi professionali"),
    ((77, 82), "Servizi alle imprese"), ((84, 84), "Pubblica amministrazione"), ((85, 85), "Istruzione"),
    ((86, 88), "Sanità e sociale"), ((90, 93), "Cultura, sport, tempo libero"), ((94, 94), "Associazioni e reti d'imprese"),
    ((95, 99), "Altri servizi")]
# A = settore dell'obiettivo (innovazione, spazio, energia, startup); B = possibile; C = improbabile
CLASSE_A = ("70.22", "72", "30.30", "51.22", "61.30", "35", "71.12B", "62", "63.1", "58.29", "74.90B", "82.99", "06", "09.1")
CLASSE_B = ("70.1", "70.21", "71.2", "19.2", "20", "21", "26", "27", "28", "29", "30", "33.16", "36", "37", "38", "39", "61",
            "63.9", "64", "65", "66", "73", "74", "82.1", "82.3", "84.13", "84.2", "85.42", "94.1", "94.99", "52.23", "47.91", "58",
            "46.5")


def classe(naf):
    # vince il prefisso più lungo
    a = max((len(p) for p in CLASSE_A if naf.startswith(p)), default=0)
    b = max((len(p) for p in CLASSE_B if naf.startswith(p)), default=0)
    return "C" if not a and not b else "A" if a >= b else "B"


def settore(naf):
    d = int(naf[:2]) if naf[:2].isdigit() else 0
    return next((n for (x, y), n in SEZIONI if x <= d <= y), "Non indicato")


# ---------------------------------------------------------------- nomi
LEGALI = {"sas", "sasu", "sa", "sarl", "eurl", "snc", "se", "inc", "ltd", "limited", "gmbh", "bv", "plc", "llc", "ag", "spa",
          "srl", "ab", "corp", "corporation", "s", "a", "r", "l", "u"}
CODE = {"france", "group", "groupe", "paris", "holding", "international", "europe", "emea", "careers", "jobs"}


def norma(nome):
    t = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode().lower().replace("&", " and ")
    p = [x for x in re.sub(r"[^a-z0-9]+", " ", t).split()]
    while len(p) > 1 and p[-1] in LEGALI:
        p.pop()
    return "".join(p)


def ridotto(nome):
    t = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode().lower()
    p = re.sub(r"[^a-z0-9]+", " ", t).split()
    while len(p) > 1 and p[-1] in LEGALI | CODE:
        p.pop()
    return "".join(p)


class Registro:
    def __init__(self, aziende):
        self.esatto, self.largo = defaultdict(list), defaultdict(list)
        for a in aziende:
            for n in {a["nome"], a["sigla"], a["insegna"]} - {""}:
                self.esatto[norma(n)].append(a)
                self.largo[ridotto(n)].append(a)

    def cerca(self, nome, dichiarato=True):
        """→ (azienda | None, affidabilità, nota). Tra omonime vince la più grande in zona."""
        for indice, chiave, simile in ((self.esatto, norma(nome), False), (self.largo, ridotto(nome), True)):
            trovate = {a["siren"]: a for a in indice.get(chiave, [])} if len(chiave) > 2 else {}
            if not trovate:
                continue
            ordine = sorted(trovate.values(), key=lambda a: (-int(a["dim"]), -int(a["loc_idf"]), a["creata"] or "9"))
            a, n = ordine[0], len(ordine)
            if not dichiarato:
                # la bacheca non dice il nome: vale solo se è lungo, unico e di un'azienda vera
                certa = n == 1 and not simile and len(chiave) >= 5 and int(a["dim"]) >= 3
                return a, "media" if certa else "bassa", "nome ricavato dall'indirizzo della bacheca" + (", unico nel registro" if certa else "")
            if n == 1 and not simile:
                return a, "alta", "nome identico, unico"
            # una sola con almeno 10 dipendenti tra le omonime: scelta ragionevole, non certa
            if int(a["dim"]) >= 3 or n == 1:
                return a, "media", (f"nome simile" if simile else "nome identico") + (f", {n} candidate" if n > 1 else "")
            return a, "bassa", f"{n} omonime senza una chiaramente più grande"
        return None, "nessuna", "non trovata nel registro per nome"


class Id:
    def __init__(self):
        self.di = {}
        if ID_FILE.exists():
            with gzip.open(ID_FILE, "rt", encoding="utf-8") as f:
                self.di = {r["chiave"]: r["id"] for r in csv.DictReader(f)}
        self.ultimo = max((int(v[3:]) for v in self.di.values()), default=0)

    def dai(self, *chiavi):
        i = next((self.di[c] for c in chiavi if c in self.di), None)
        if not i:
            self.ultimo += 1
            i = f"AZ-{self.ultimo:06d}"
        for c in chiavi:
            self.di.setdefault(c, i)
        return i

    def salva(self):
        with open(ID_FILE, "wb") as g, gzip.GzipFile(fileobj=g, mode="wb", mtime=0) as z:
            z.write(("chiave,id\n" + "".join(f"{c},{i}\n" for c, i in sorted(self.di.items(), key=lambda x: (x[1], x[0])))).encode())


def leggi_csv(p):
    ap = gzip.open if str(p).endswith(".gz") else open
    with ap(p, "rt", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------- startup
def elenchi_startup(cartella, reg):
    """→ (fonti per nome normalizzato, fonti per SIREN)"""
    per_nome = defaultdict(set)
    nomi = {}
    for r in leggi_csv(QUI / "startup_frenchtech.csv") + leggi_csv(cartella / "startup.csv"):
        per_nome[norma(r["nome"])].add(r["fonte"])
        nomi[norma(r["nome"])] = r["nome"]
    per_siren = defaultdict(set)
    for k, nome in nomi.items():
        a, fid, _ = reg.cerca(nome)
        if fid in ("alta", "media"):
            per_siren[a["siren"]] |= per_nome[k]
    return per_nome, per_siren


NAF_STARTUP = ("62", "63.1", "58.2", "72", "26", "30.3", "61", "35", "47.91", "21", "32.5", "71.12B", "74.90B", "66.19", "63.9")


def startup(a, fonti):
    """→ (sì | no | incerto, criterio). a = riga del registro o None."""
    fondi = sorted(f for f in fonti if f.startswith("fondo "))
    elenchi = sorted(set(fonti) - set(fondi))
    anno = int(a["creata"][:4]) if a and a["creata"] else None
    eta = ANNO - anno if anno else None
    grande = bool(a) and (int(a["dim"]) == 5 or a["categoria"] == "GE")
    if elenchi:
        if eta is not None and eta > 20:
            return "incerto", f"in elenco ({', '.join(elenchi)}) ma creata nel {anno}: forse omonima"
        return "sì", "elenco: " + ", ".join(elenchi)
    if fondi:
        testo = ", ".join(f[6:] for f in fondi[:3])
        if a and not grande and eta is not None and eta <= 15:
            return "sì", f"portafoglio di fondi ({testo}), creata nel {anno}"
        return "incerto", f"portafoglio di fondi ({testo}), ma " + ("già grande" if grande else f"creata nel {anno}" if anno else "abbinamento al registro non certo")
    if not a:
        return "incerto", "in nessun elenco, abbinamento al registro non certo"
    if a["forma"] not in ("società", "società estera"):
        return "no", f"deduzione: forma giuridica ({a['forma']})"
    if grande:
        return "no", "deduzione: grande gruppo o 250+ dipendenti, in nessun elenco"
    if eta is None:
        return "incerto", "anno di creazione non indicato"
    if eta > 15:
        return "no", f"deduzione: creata nel {anno}, in nessun elenco"
    if a["naf"].startswith(NAF_STARTUP) and eta <= 10:
        return "incerto", f"deduzione: settore tecnologico, creata nel {anno}, ma in nessun elenco"
    if classe(a["naf"]) == "A" and eta <= 10:
        return "incerto", f"deduzione: settore affine, creata nel {anno}, ma in nessun elenco"
    return "no", f"deduzione: settore non tecnologico o oltre 10 anni ({anno}), in nessun elenco"


# ---------------------------------------------------------------- promettenti
RE_BUSINESS = re.compile(
    r"(?i)\b(business|partner\w*|growth|marketing|consult\w*|strateg\w*|innovation|programmes?|programs?|projects?|"
    r"operations|chief of staff|venture|ecosystem|community|communication\w*|bid|grants?|proposal|market|analyst)\b")
# Fra non vuole vendere con obiettivi numerici: questi titoli non rendono promettente un'azienda
RE_VENDITA = re.compile(r"(?i)\b(sales|account (executive|manager|director)|business development|bdr|sdr|commercial)\b")


def scegli_promettenti(d):
    """Aggiorna dati/promettenti.json e segna in d["con"] perché un'azienda entra o no."""
    vecchie = json.loads(PROMETTENTI_FILE.read_text())["aziende"] if PROMETTENTI_FILE.exists() else []
    sparite = {(b["ats"], b["slug"].lower()) for b in d["bacheche"] if b["esito"] == "inesistente"}
    adatti = defaultdict(int)
    for o in d["adatti"]:
        adatti[o["id_az"]] += o["sezione"] == "parigi"
    fuori = {}
    for a in vecchie:
        a["bacheche"] = [b for b in a["bacheche"] if (b["ats"], b["slug"].lower()) not in sparite]
        if a["bacheche"]:
            fuori[a["id"]] = a
    for c in d["con"].values():
        senza_francese = [o for o in c["annunci"] if o["lingua_testo"] in ("en", "it") and o["francese_richiesto"] != "1"
                          and fonte_mail.valido(o["titolo"], o["data"])]
        buoni = len(senza_francese) if any(RE_BUSINESS.search(o["titolo"]) and not RE_VENDITA.search(o["titolo"]) for o in senza_francese) else 0
        seguita = [b for b in c["bacheche"] if b["origine"].startswith("lista:") or b["origine"] == "paris-jobs"]
        settore_c = c["az"] and c["fid"] in ("alta", "media") and classe(c["az"]["naf"]) == "C"
        nuove = [{"ats": b["ats"], "slug": b["slug"]} for b in c["bacheche"] if b not in seguita]
        motivo = (f"{adatti[c['id']]} annunci adatti" if adatti[c["id"]] else
                  f"{buoni} annunci senza francese obbligatorio" if buoni >= 2 and not settore_c else "")
        if seguita and not (motivo and nuove):
            c["mail"] = "già seguita"
        elif motivo:
            c["mail"] = f"sì: {motivo}"
            prima = fuori.get(c["id"], {})
            fuori[c["id"]] = {"id": c["id"], "nome": c["nome"], "bacheche": nuove, "motivo": motivo, "startup": c["startup"][0],
                              "aggiunta": prima.get("aggiunta") or f"{date.today()}"}
        else:
            c["mail"] = "sì: scelta in precedenza" if c["id"] in fuori else "no"
    elenco = sorted(fuori.values(), key=lambda a: a["id"])
    PROMETTENTI_FILE.write_text(json.dumps({"nota": "Generato da mappa/crea_excel.py: criteri lì, in testa al file. Per togliere "
        "un'azienda scrivila in promettenti_tolte.txt.", "aziende": elenco}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return elenco


# ================================================================ dati
def prepara(sirene, bach, cartella_startup, date_note):
    etichette = {r["codice"]: r["etichetta"] for r in leggi_csv(QUI / "naf.csv")}
    cubo = leggi_csv(sirene / "cubo.csv")
    aziende = leggi_csv(sirene / "aziende.csv.gz")
    ids, reg = Id(), Registro(aziende)
    st_nome, st_siren = elenchi_startup(cartella_startup, reg)
    for a in aziende:
        if int(a["dim"]) >= 3:
            a["startup"] = startup(a, st_siren.get(a["siren"], set()))
    grandi = sorted((a for a in aziende if int(a["dim"]) >= 3), key=lambda a: a["siren"])
    for a in grandi:
        a["id"] = ids.dai("siren:" + a["siren"])

    # Lista attuale (pagina "Aziende Target Europa"): solo quelle con presenza a Parigi
    lista = [x for x in json.loads((QUI.parent / "dati/aziende.json").read_text())["aziende"] if "PAR" in (x.get("k") or "")]
    da_lista = {}
    for x in lista:
        a, fid, nota = reg.cerca(x["n"])
        x["az"], x["fid"], x["nota"] = a, fid, nota
        chiavi = (["siren:" + a["siren"]] if a and fid in ("alta", "media") else []) + ["lista:" + x["id"]]
        x["id_az"] = ids.dai(*chiavi)
        da_lista[x["id_az"]] = x["id"]

    # Bacheche con annunci a Parigi/IDF
    escluse = {(r["ats"], r["slug"].lower()) for r in leggi_csv(QUI / "bacheche_escluse.csv")}
    bacheche = [b for b in leggi_csv(bach / "bacheche_lette.csv") if (b["ats"], b["slug"].lower()) not in escluse]
    annunci = leggi_csv(bach / "annunci.csv.gz")
    con, per_chiave = {}, {}
    # prima quelle con nome dichiarato: chi ha solo lo slug si unisce a loro se coincide
    for b in sorted((b for b in bacheche if int(b["n_parigi"] or 0)), key=lambda b: (not b["nome"], b["ats"], b["slug"])):
        dichiarato = bool(b["nome"])
        nome = b["nome"] or re.sub(r"[-_.]+", " ", re.sub(r"%20", " ", b["slug"])).strip()
        if not dichiarato:                              # "alimentiv-2" → "Alimentiv"
            nome = re.sub(r" \d+$", "", nome)
            nome = nome[:1].upper() + nome[1:]
        a, fid, nota = reg.cerca(nome, dichiarato)
        k = f"bacheca:{b['ats']}:{b['slug'].lower()}"
        chiavi = []
        if a and fid in ("alta", "media"):
            chiavi.append("siren:" + a["siren"])
        if b["origine"].startswith("lista:"):
            chiavi.append(b["origine"])
        # Stessa azienda su due portali: stesso nome normalizzato = stesso ID
        gemella = per_chiave.get(norma(nome))
        if gemella and not chiavi:
            chiavi.append(gemella)
        i = ids.dai(*chiavi, k)
        per_chiave.setdefault(norma(nome), k)
        c = con.setdefault(i, {"id": i, "nome": nome, "az": a, "fid": fid, "nota": nota, "bacheche": [], "annunci": []})
        c["bacheche"].append(b)
        per_chiave[(b["ats"], b["slug"])] = i
    for o in annunci:
        i = per_chiave.get((o["ats"], o["slug"]))
        if i and o["zona"] == "parigi":
            o["id_az"] = i
            con[i]["annunci"].append(o)
    for c in con.values():
        a = c["az"] if c["fid"] in ("alta", "media") else None
        c["startup"] = startup(a, st_nome.get(norma(c["nome"]), set()) | (st_siren.get(a["siren"], set()) if a else set()))
    adatti = [o for o in json.loads((bach / "annunci_adatti.json").read_text())
              if (o["ats"], o["slug"].lower()) not in escluse and fonte_mail.valido(o["titolo"], o["data"])]
    for o in adatti:
        if o["url"] in date_note:
            o["data"], o["data_tipo"] = date_note[o["url"]]
        o["id_az"] = per_chiave.get((o["ats"], o["slug"])) or ids.dai(f"bacheca:{o['ats']}:{o['slug'].lower()}")
    ids.salva()
    return dict(etichette=etichette, cubo=cubo, aziende=aziende, grandi=grandi, lista=lista, da_lista=da_lista,
                bacheche=bacheche, con=con, adatti=adatti, totali=json.loads((sirene / "totali.json").read_text()))


# ================================================================ Excel
def scrivi(d, uscita):
    wb = xlsxwriter.Workbook(uscita, {"strings_to_urls": False, "strings_to_formulas": False, "strings_to_numbers": False})
    base = {"font_name": "Arial", "font_size": 10, "valign": "vcenter"}
    wb.formats[0].set_font_name("Arial")
    wb.formats[0].set_font_size(10)
    F = lambda **k: wb.add_format({**base, **k})
    tit, sub = F(bold=True, font_size=16), F(font_color="#595959", text_wrap=True, valign="top")
    tes = F(bold=True, font_color="#FFFFFF", bg_color="#1F3B57", text_wrap=True, border=1, border_color="#1F3B57")
    tes2 = F(bold=True, font_color="#FFFFFF", bg_color="#8A5A00", text_wrap=True, border=1, border_color="#8A5A00")
    txt, wrap, num, pct = F(), F(text_wrap=True, valign="top"), F(num_format="#,##0"), F(num_format="0.0%")
    numw, pctw = F(num_format="#,##0", valign="top"), F(num_format="0.0%", valign="top")
    boldw, link, scelta = F(bold=True, text_wrap=True, valign="top"), F(font_color="#0563C1", underline=1), F(font_color="#0000FF", bg_color="#FFF9E5", align="center")
    linkw = F(font_color="#0563C1", underline=1, valign="top")
    totf, sez = F(bold=True, num_format="#,##0", top=1), F(bold=True, bg_color="#DCE6F1")
    nomi_fogli = ["1 Imbuto", "2 Metodo", "3 Settori", "4 Attività", "5 Dimensione e forma", "6 Aziende 10+", "7 Lista attuale",
                  "8 Con annunci", "9 Annunci Parigi", "10 Prioritarie"]
    W = {n: wb.add_worksheet(n) for n in nomi_fogli}
    for n, w in W.items():
        w.hide_gridlines(2)
        w.set_tab_color("#1F3B57" if n[:2].strip() in "12345" else "#3E7CB1" if n[:2].strip() in "678" else "#8A5A00")

    def tabella(w, riga, colonne, dati, filtro=True, blocca=1):
        """colonne: (titolo, larghezza, formato, 'nostro' se è una nostra classificazione)"""
        for c, (t, l, f, *n) in enumerate(colonne):
            w.write(riga, c, t, tes2 if n else tes)
            w.set_column(c, c, l)
        w.set_row(riga, 32)
        for r, x in enumerate(dati, riga + 1):
            for c, v in enumerate(x):
                f = colonne[c][2]
                if v in (None, ""):
                    continue
                if isinstance(v, str) and v.startswith("https://") and f in (link, linkw):
                    w.write_url(r, c, v, f, "Apri") if len(v) < 2000 else w.write_string(r, c, v)
                elif isinstance(v, (int, float)):
                    w.write_number(r, c, v, f)
                else:
                    w.write_string(r, c, str(v), f)
        if filtro and dati:
            w.autofilter(riga, 0, riga + len(dati), len(colonne) - 1)
        w.freeze_panes(riga + 1, blocca)

    # ---- 4 Attività: base dei conteggi
    soglie = [("attive", lambda q: True), ("senza ditte individuali", lambda q: q["forma"] != "ditta individuale"),
              ("con dipendenti", lambda q: q["forma"] != "ditta individuale" and int(q["dim"]) >= 2),
              ("10+", lambda q: q["forma"] != "ditta individuale" and int(q["dim"]) >= 3),
              ("50+", lambda q: q["forma"] != "ditta individuale" and int(q["dim"]) >= 4),
              ("250+", lambda q: q["forma"] != "ditta individuale" and int(q["dim"]) >= 5)]
    conta = defaultdict(lambda: [0] * 12)
    for q in d["cubo"]:
        z = 0 if q["zona"] == "idf" else 6
        for k, (_, ok) in enumerate(soglie):
            if ok(q):
                conta[q["naf"] or ""][z + k] += int(q["n"])
    codici = sorted(conta, key=lambda n: -conta[n][3])
    w = W["4 Attività"]
    w.write(0, 0, "Attività economiche (codice NAF del registro)", tit)
    w.merge_range(1, 0, 1, 8, "La classe (colonna D, in blu) è una mia valutazione: A = settore dell'obiettivo, B = possibile, C = improbabile. "
                  "Cambiandola si ricalcolano gli imbuti dei fogli 1 e 3. L'elenco del foglio 6 non cambia da solo.", sub)
    w.set_row(1, 30)
    col = [("Codice NAF", 10, txt), ("Descrizione ufficiale (francese)", 58, txt), ("Settore", 34, txt, 1), ("Classe", 8, scelta, 1)]
    col += [(f"{z}: {n}", 13, num) for z in ("IDF", "Parigi") for n, _ in soglie]
    righe = [[n or "n/d", d["etichette"].get(n, "Codice assente o non riconosciuto"), settore(n), classe(n), *conta[n]] for n in codici]
    tabella(w, 3, col, righe, blocca=2)
    w.data_validation(4, 3, 3 + len(righe), 3, {"validate": "list", "source": ["A", "B", "C"]})
    ult = 4 + len(righe)
    rif = lambda c: f"'4 Attività'!${c}$5:${c}${ult}"
    colA = "EFGHIJKLMNOP"
    tot = [sum(conta[n][k] for n in codici) for k in range(12)]
    per_classe = lambda cl, k: sum(conta[n][k] for n in codici if classe(n) in cl)

    # ---- 1 Imbuto
    w = W["1 Imbuto"]
    w.set_column(0, 0, 9); w.set_column(1, 1, 44); w.set_column(2, 7, 13); w.set_column(8, 8, 70)
    w.write(0, 0, "Aziende di Parigi e Île-de-France, dal generale al particolare", tit)
    w.merge_range(1, 0, 1, 8, "Un'azienda = un numero SIREN con almeno uno stabilimento attivo nella zona. «Parigi» = dipartimento 75, già compreso in Île-de-France. "
                  "I livelli 0-5 si calcolano dal foglio 4. Le intestazioni marroni segnano classificazioni mie, quelle blu dati di origine.", sub)
    w.set_row(1, 32)
    for c, t in enumerate(["Livello", "Che cosa resta", "Île-de-France", "Perse", "% persa", "Parigi", "Perse", "% persa", "Criterio del taglio"]):
        w.write(3, c, t, tes)
    w.set_row(3, 30)
    liv = [("Tutte le aziende attive", 0, None, "Registro SIRENE. Comprende ditte individuali, società immobiliari di famiglia, associazioni e holding senza personale."),
           ("Senza ditte individuali", 1, None, "Forma giuridica del registro. Una ditta individuale di norma non assume."),
           ("Con almeno un dipendente dichiarato", 2, None, "Dipendenti in tutta la Francia, dato 2024. Si perdono anche le aziende nate dopo o con dato mancante: le recupera il livello 6, se hanno annunci."),
           ("Con almeno 10 dipendenti", 3, None, "Sotto i 10 le assunzioni sono rare e quasi sempre in francese (ipotesi mia, non un dato). Elenco nel foglio 6."),
           ("In un settore possibile o adatto (classi A e B)", 3, "AB", "Classe assegnata da me al codice di attività: foglio 4, modificabile."),
           ("In un settore dell'obiettivo (classe A)", 3, "A", "Consulenza, ricerca, informatica, energia, spazio, ingegneria, servizi per l'innovazione.")]
    for n, (nome, k, cl, crit) in enumerate(liv):
        r = 4 + n
        w.write(r, 0, n, numw); w.write(r, 1, nome, boldw); w.write(r, 8, crit, wrap); w.set_row(r, 32)
        for z, c in ((0, 2), (6, 5)):
            L = colA[z + k]
            if cl is None:
                w.write_formula(r, c, f"=SUM({rif(L)})", numw, tot[z + k]); v = tot[z + k]
            else:
                f = "+".join(f'SUMIFS({rif(L)},{rif("D")},"{x}")' for x in cl)
                v = per_classe(cl, z + k); w.write_formula(r, c, "=" + f, numw, v)
            if n:
                C = "ABCDEFGH"[c]
                w.write_formula(r, c + 1, f"={C}{r}-{C}{r + 1}", numw)
                w.write_formula(r, c + 2, f"=IF({C}{r}=0,0,({C}{r}-{C}{r + 1})/{C}{r})", pctw)
    lette = [b for b in d["bacheche"] if b["esito"] == "ok"]
    con, adatti = list(d["con"].values()), d["adatti"]
    parigi_ok = [o for o in adatti if o["sezione"] == "parigi"]
    r = 12
    w.merge_range(r - 1, 0, r - 1, 8, "Secondo imbuto: gli annunci. Parte dalle bacheche pubbliche, non dal registro, quindi vale per ogni settore e dimensione.", sez)
    for c, t in enumerate(["Livello", "Che cosa resta", "Quantità", "", "", "", "", "", "Criterio"]):
        w.write(r, c, t, tes)
    n_ann = sum(len(c["annunci"]) for c in con)
    n_ing = sum(1 for c in con for o in c["annunci"] if o["lingua_testo"] in ("en", "it") and o["francese_richiesto"] != "1")
    parte2 = [("Bacheche di aziende in elenco, tutto il mondo", len(d["bacheche"]), "12 portali di selezione con accesso pubblico, da due elenchi aperti su GitHub e dalle liste del progetto."),
              ("Bacheche che hanno risposto", len(lette), f"Le altre non esistono più, sono in errore o non sono state lette ({sum(b['esito'] == 'non letta' for b in d['bacheche'])} non lette per limiti di frequenza o tempo)."),
              ("Annunci letti", sum(int(b["totale"] or 0) for b in lette), "Per SmartRecruiters si contano solo gli annunci in Francia."),
              ("Aziende con annunci aperti a Parigi o Île-de-France", "=COUNTA('8 Con annunci'!A5:A20000)", "Foglio 8. Doppioni tra portali uniti sotto lo stesso ID."),
              ("Annunci a Parigi o Île-de-France", "=COUNTA('9 Annunci Parigi'!A5:A60000)", "Foglio 9, tutte le lingue e tutti i ruoli."),
              ("di cui scritti in inglese o italiano, senza francese obbligatorio nel testo", n_ing, "Riconoscimento automatico della lingua. Dove il testo non era leggibile l'annuncio non è contato qui."),
              ("Annunci adatti a Fra, a Parigi", '=COUNTIF(\'10 Prioritarie\'!B5:B5000,"adatto")', "Stesso filtro della mail giornaliera: ruolo, livello junior/mid, lingua."),
              ("Aziende prioritarie, con almeno un annuncio adatto", len({o["id_az"] for o in parigi_ok}), "Foglio 10."),
              ("Aziende promettenti aggiunte alla mail giornaliera", len(d["promettenti"]), "Criteri nel foglio 2. Colonna «Nella mail giornaliera» del foglio 8.")]
    vals = {3: len(con), 4: n_ann, 6: len(parigi_ok)}
    for n, (nome, v, crit) in enumerate(parte2):
        q = r + 1 + n
        w.write(q, 0, 6 + n, numw); w.write(q, 1, nome, boldw); w.write(q, 8, crit, wrap); w.set_row(q, 32)
        w.write_formula(q, 2, v, numw, vals[n]) if isinstance(v, str) else w.write_number(q, 2, v, numw)
    w.freeze_panes(4, 2)

    # ---- 3 Settori
    w = W["3 Settori"]
    w.write(0, 0, "Settori: quante aziende per livello di dimensione", tit)
    w.merge_range(1, 0, 1, 8, "Somma del foglio 4. Il raggruppamento in settori è mio, i conteggi sono del registro.", sub)
    settori = [n for _, n in SEZIONI] + ["Non indicato"]
    agg = defaultdict(lambda: [0] * 12)
    for n in codici:
        for k in range(12):
            agg[settore(n)][k] += conta[n][k]
    settori.sort(key=lambda s: -agg[s][3])
    for c, t in enumerate(["Settore"] + [f"{z}: {n}" for z in ("IDF", "Parigi") for n, _ in soglie] + ["IDF 10+: in classe A", "IDF 10+: in classe B"]):
        w.write(3, c, t, tes2 if c in (0, 13, 14) else tes)
    w.set_column(0, 0, 42); w.set_column(1, 14, 13); w.set_row(3, 45)
    for r, s in enumerate(settori, 4):
        w.write(r, 0, s, txt)
        for k in range(12):
            w.write_formula(r, 1 + k, f"=SUMIFS({rif(colA[k])},{rif('C')},$A{r + 1})", num, agg[s][k])
        for j, cl in enumerate("AB"):
            w.write_formula(r, 13 + j, f'=SUMIFS({rif("H")},{rif("C")},$A{r + 1},{rif("D")},"{cl}")', num,
                            sum(conta[n][3] for n in codici if settore(n) == s and classe(n) == cl))
    r = 4 + len(settori)
    w.write(r, 0, "Totale", totf)
    for k in range(14):
        L = "BCDEFGHIJKLMNO"[k]
        w.write_formula(r, 1 + k, f"=SUM({L}5:{L}{r})", totf)
    w.freeze_panes(4, 1)

    # ---- 5 Dimensione e forma
    w = W["5 Dimensione e forma"]
    w.write(0, 0, "Dimensione e forma giuridica", tit)
    w.merge_range(1, 0, 1, 7, "Dipendenti dell'azienda in tutta la Francia (dato 2024 del registro). «Non dichiarata» comprende sia chi non ha personale sia le aziende troppo recenti.", sub)
    w.set_row(1, 30); w.set_column(0, 0, 26); w.set_column(1, 7, 15)
    forme = ["società", "ditta individuale", "società civile", "associazione", "altra forma", "società estera", "ente pubblico"]
    r = 3
    for z, tz in (("idf", "Île-de-France"), ("parigi", "Parigi")):
        m = defaultdict(int)
        for q in d["cubo"]:
            if q["zona"] == z:
                m[q["forma"], int(q["dim"])] += int(q["n"])
        w.write(r, 0, tz, tes)
        for c, t in enumerate(DIM):
            w.write(r, 1 + c, t, tes)
        w.write(r, 7, "Totale", tes)
        for f in forme:
            r += 1
            w.write(r, 0, f, txt)
            for c in range(6):
                w.write_number(r, 1 + c, m[f, c], num)
            w.write_formula(r, 7, f"=SUM(B{r + 1}:G{r + 1})", totf)
        r += 1
        w.write(r, 0, "Totale", totf)
        for c in range(7):
            L = "BCDEFGH"[c]
            w.write_formula(r, 1 + c, f"=SUM({L}{r + 1 - len(forme)}:{L}{r})", totf)
        r += 3

    # ---- 6 Aziende 10+
    w = W["6 Aziende 10+"]
    w.write(0, 0, "Tutte le aziende con almeno 10 dipendenti", tit)
    w.merge_range(1, 0, 1, 10, "Elenco nominativo dal livello 3 in poi. Le ditte individuali e le poche aziende a diffusione limitata restano solo nei conteggi.", sub)
    ordc = {"A": 0, "B": 1, "C": 2}
    riga = lambda a: [a["id"], a["siren"], a["nome"], a["insegna"] or a["sigla"], settore(a["naf"]), classe(a["naf"]), a["naf"],
                      d["etichette"].get(a["naf"], ""), DIM[int(a["dim"])], DIM[int(a["loc_idf"])], a["comune"],
                      "sì" if a["parigi"] == "true" else "no", "sì" if a["sede_idf"] == "true" else "no", (a["creata"] or "")[:4],
                      *a["startup"], d["da_lista"].get(a["id"], ""), len(d["con"][a["id"]]["annunci"]) if a["id"] in d["con"] else None]
    grandi = sorted(d["grandi"], key=lambda a: (ordc[classe(a["naf"])], -int(a["dim"]), a["nome"]))
    tabella(w, 3, [("ID", 11, txt), ("SIREN", 11, txt), ("Ragione sociale", 42, txt), ("Insegna o sigla", 24, txt), ("Settore", 30, txt, 1),
                   ("Classe", 7, txt, 1), ("NAF", 8, txt), ("Attività (francese)", 44, txt), ("Dipendenti in Francia", 13, txt),
                   ("Stabilimento più grande in zona", 15, txt), ("Comune", 24, txt), ("A Parigi città", 9, txt), ("Sede legale in zona", 10, txt),
                   ("Creata", 8, txt), ("Startup", 9, txt, 1), ("Criterio startup", 46, txt, 1), ("ID lista attuale", 22, txt), ("Annunci letti in zona", 10, num)], [riga(a) for a in grandi], blocca=3)

    # ---- 7 Lista attuale
    w = W["7 Lista attuale"]
    w.write(0, 0, "Aziende della lista attuale presenti a Parigi, collegate al registro", tit)
    w.merge_range(1, 0, 1, 8, "Abbinamento per nome, quindi ipotesi: «alta» = nome identico e unico. Dove è bassa o nessuna il SIREN va controllato prima di usarlo.", sub)
    tabella(w, 3, [("ID", 11, txt), ("Nome nella lista", 38, txt), ("ID lista", 30, txt), ("Classe nella lista", 9, txt), ("SIREN", 12, txt, 1),
                   ("Ragione sociale trovata", 38, txt, 1), ("Affidabilità", 11, txt, 1), ("Nota", 40, txt, 1), ("Annunci letti in zona", 11, num)],
            [[x["id_az"], x["n"], x["id"], x.get("c"), x["az"]["siren"] if x["az"] else "", x["az"]["nome"] if x["az"] else "", x["fid"], x["nota"],
              len(d["con"][x["id_az"]]["annunci"]) if x["id_az"] in d["con"] else 0] for x in d["lista"]], blocca=2)

    # ---- 8 Con annunci
    w = W["8 Con annunci"]
    w.write(0, 0, "Aziende con annunci aperti a Parigi o Île-de-France", tit)
    w.merge_range(1, 0, 1, 10, "Dalle bacheche pubbliche lette il giorno della mappa. SIREN e dimensione arrivano da un abbinamento per nome (vedi affidabilità).", sub)
    ad = defaultdict(int)
    for o in parigi_ok:
        ad[o["id_az"]] += 1
    rr = []
    for c in con:
        a = c["az"] or {}
        ing = sum(o["lingua_testo"] in ("en", "it") and o["francese_richiesto"] != "1" for o in c["annunci"])
        b = c["bacheche"][0]
        rr.append([c["id"], c["nome"], len(c["annunci"]), ing, ad[c["id"]], ", ".join(sorted({b["ats"] for b in c["bacheche"]})),
                   indirizzo(b["ats"], b["slug"]), a.get("siren", ""), a.get("nome", ""), settore(a["naf"]) if a else "", classe(a["naf"]) if a else "",
                   DIM[int(a["dim"])] if a else "", c["fid"], c["nota"], *c["startup"], c["mail"], d["da_lista"].get(c["id"], "")])
    rr.sort(key=lambda x: (-x[4], -x[3], -x[2], x[1].lower()))
    tabella(w, 3, [("ID", 11, txt), ("Azienda", 32, txt), ("Annunci in zona", 9, num), ("in inglese o italiano, senza francese obbligatorio", 17, num),
                   ("Adatti a Fra", 9, num), ("Portale", 16, txt), ("Bacheca", 9, link), ("SIREN probabile", 12, txt, 1), ("Ragione sociale", 34, txt, 1),
                   ("Settore", 28, txt, 1), ("Classe", 7, txt, 1), ("Dipendenti in Francia", 13, txt), ("Affidabilità abbinamento", 12, txt, 1),
                   ("Nota", 34, txt, 1), ("Startup", 9, txt, 1), ("Criterio startup", 46, txt, 1), ("Nella mail giornaliera", 34, txt, 1),
                   ("ID lista attuale", 22, txt)], rr, blocca=2)

    # ---- 9 Annunci
    w = W["9 Annunci Parigi"]
    w.write(0, 0, "Tutti gli annunci letti a Parigi o Île-de-France", tit)
    w.merge_range(1, 0, 1, 8, "Lingua ed esito calcolati in automatico da titolo e testo. «n/d» = testo non presente nell'elenco pubblico, quindi lingua non controllata.", sub)
    nomi_l = {"en": "inglese", "fr": "francese", "it": "italiano", "de": "tedesco", "es": "spagnolo", "nl": "olandese", "pt": "portoghese"}
    oo = [[o["id_az"], c["nome"], o["titolo"], o["sede"], o["data"], nomi_l.get(o["lingua_testo"], "n/d"),
           "sì" if o["francese_richiesto"] == "1" else "",
           o["esito"] if not o["esito"].startswith("passa") or fonte_mail.valido(o["titolo"], o["data"]) else "escluso: volontariato, occasionale o oltre un anno",
           o["url"]] for c in con for o in c["annunci"]]
    rango = lambda x: (not x[7].startswith("passa: parigi"), not x[7].startswith("passa"), x[5] not in ("inglese", "italiano"), x[1].lower(), x[2])
    oo.sort(key=rango)
    tabella(w, 3, [("ID azienda", 11, txt), ("Azienda", 28, txt), ("Ruolo", 60, txt), ("Sede", 40, txt), ("Pubblicato", 11, txt), ("Lingua del testo", 11, txt, 1),
                   ("Francese obbligatorio", 11, txt, 1), ("Esito del filtro", 24, txt, 1), ("Annuncio", 10, link)], oo, blocca=2)

    # ---- 10 Prioritarie
    w = W["10 Prioritarie"]
    w.write(0, 0, "Aziende prioritarie con annunci adatti", tit)
    w.merge_range(1, 0, 1, 10, "«adatto» = passa il filtro della mail a Parigi. «vendita» = vendita con obiettivi numerici, non preferita. «debole» = titolo generico, altra area o 5+ anni richiesti. «Perché sì» e «Punto debole» sono dedotti da regole automatiche. "
                  "Scrivi la tua scelta nella colonna N.", sub)
    w.set_row(1, 30)
    pr = []
    # dal più recente; senza data in fondo al gruppo
    for o in sorted(sorted(adatti, key=lambda o: o["data"] or "", reverse=True), key=lambda o: {"parigi": 0, "vendita": 1, "dubbie": 2}.get(o["sezione"], 3)):
        if o["sezione"] == "ripiego":
            continue
        a = (d["con"].get(o["id_az"]) or {}).get("az")
        nome = d["con"][o["id_az"]]["nome"] if o["id_az"] in d["con"] else o["azienda"]
        st = d["con"][o["id_az"]]["startup"][0] if o["id_az"] in d["con"] else "incerto"
        pr.append([o["id_az"], {"parigi": "adatto", "vendita": "vendita"}.get(o["sezione"], "debole"), nome, st, o["titolo"], o["sede"], (o["data"] or "non indicata") + (" (aggiornamento)" if o.get("data_tipo") == "aggiornamento" else ""), o["lingua_txt"], o["fit"],
                   o["debole"], DIM[int(a["dim"])] if a else "", "sì" if hashlib.md5(o["url"].strip().encode()).hexdigest() in d["gia"] else "no", o["url"], ""])
    tabella(w, 3, [("ID azienda", 11, wrap), ("Esito", 9, wrap, 1), ("Azienda", 24, boldw), ("Startup", 9, wrap, 1), ("Ruolo", 40, wrap), ("Sede", 26, wrap), ("Pubblicato", 14, wrap),
                   ("Lingua richiesta (testo dell'annuncio)", 46, wrap), ("Perché sì", 34, wrap, 1), ("Punto debole", 40, wrap, 1), ("Dipendenti in Francia", 13, wrap),
                   ("Già inviato per mail", 10, wrap), ("Annuncio", 10, linkw), ("Scelta di Fra", 14, scelta)], pr, blocca=3)

    # ---- 2 Metodo
    w = W["2 Metodo"]
    w.set_column(0, 0, 30); w.set_column(1, 1, 120)
    w.write(0, 0, "Metodo, fonti e limiti", tit)
    fid = defaultdict(int)
    for c in con:
        fid[c["fid"]] += 1
    voci = [("Registro", "SIRENE, INSEE, file mensile del 1° dicembre 2026 da data.gouv.fr (Licence Ouverte 2.0). https://www.data.gouv.fr/datasets/base-sirene-des-entreprises-et-de-leurs-etablissements-siren-siret"),
            ("Bacheche", "Elenchi aperti: storesignalhq/ats-job-boards (CC BY 4.0), Riley-Dorrington/job-board-aggregator (MIT), più le aziende già seguite dal progetto. Annunci letti dagli indirizzi pubblici dei portali il " + d["letto_il"] + "."),
            ("ID", "AZ- più sei cifre. Assegnato una volta e conservato in mappa/id_aziende.csv.gz: agli aggiornamenti resta uguale, le aziende nuove prendono i numeri successivi. Il numero non indica un ordine di importanza."),
            ("Dato o giudizio", "Intestazione blu = dato della fonte. Intestazione marrone = classificazione o abbinamento mio."),
            ("Perché non 3 milioni di righe", "Excel si ferma a 1.048.576 righe per foglio. I livelli 0-2 sono conteggi; i nomi partono dalle aziende con almeno 10 dipendenti."),
            ("Startup", "Sì = compare in un elenco pubblico (French Tech Next40/120 e French Tech 2030 del 2026 da dealroom.co, Station F, Y Combinator Francia) oppure nel portafoglio di un fondo ed è nata da meno di 15 anni. No = deduzione da età, dimensione, forma o settore. Incerto = nessuna prova sufficiente. La colonna «Criterio startup» dice quale regola ha deciso. L'assenza dagli elenchi non prova che non sia una startup."),
            ("Aziende promettenti", "Entrano da sole nella mail se hanno almeno un annuncio a Parigi che passa il filtro, oppure almeno due annunci senza francese obbligatorio, di cui uno di area business ma non di vendita, e un settore non improbabile. Non contano il volontariato, gli annunci più vecchi di un anno e poche bacheche finte o duplicate (mappa/bacheche_escluse.csv). Il controllo si ripete ogni settimana. Per toglierne una basta scriverla in dati/promettenti_tolte.txt, o dirlo in chat."),
            ("Limite: dipendenti", "Il dato è del 2024 e copre la Francia, non la zona. Le startup nate dopo risultano «non dichiarate»."),
            ("Limite: settore", "Il codice NAF lo dichiara l'azienda e spesso è sbagliato: Mistral AI risulta «servizi amministrativi d'ufficio» (82.11Z). Per questo gli annunci non sono filtrati per settore."),
            ("Limite: abbinamento", f"Il collegamento tra bacheca e registro è per nome. Sulle {len(con)} aziende con annunci: alta {fid['alta']}, media {fid['media']}, bassa {fid['bassa']}, nessuna {fid['nessuna']}. Con bassa o nessuna l'ID vale per la bacheca, non per il SIREN."),
            ("Limite: copertura", "Mancano le aziende che pubblicano solo su portali non leggibili o non in elenco: Welcome to the Jungle (blocca la lettura), Workday, SuccessFactors, Taleo, Cegid, portali francesi minori, siti propri. Quindi molti grandi gruppi francesi non compaiono nel foglio 8. Assenza dal foglio 8 non significa che non assumano."),
            ("Limite: filtro", "Regole su titolo e testo, non lettura umana. Prima di candidarsi va riaperto l'annuncio originale."),
            ("Dati personali", "Nessun nome di ditta individuale o persona fisica: solo conteggi.")]
    for r, (a, b) in enumerate(voci, 2):
        w.write(r, 0, a, boldw); w.write_string(r, 1, b, wrap); w.set_row(r, 15 * (1 + len(b) // 125) + 4)
    for n in ("6 Aziende 10+", "8 Con annunci", "9 Annunci Parigi", "10 Prioritarie", "1 Imbuto", "3 Settori", "4 Attività"):
        W[n].set_landscape(); W[n].fit_to_pages(1, 0)
    W["1 Imbuto"].activate()
    wb.close()


def indirizzo(ats, slug):
    return {"lever": f"https://jobs.lever.co/{slug}", "greenhouse": f"https://boards.greenhouse.io/{slug}", "ashby": f"https://jobs.ashbyhq.com/{slug}",
            "workable": f"https://apply.workable.com/{slug}/", "smartrecruiters": f"https://jobs.smartrecruiters.com/{slug}",
            "rippling": f"https://ats.rippling.com/{slug}/jobs", "personio": f"https://{slug}.jobs.personio.de/", "breezy": f"https://{slug}.breezy.hr/",
            "pinpoint": f"https://{slug}.pinpointhq.com/", "bamboohr": f"https://{slug}.bamboohr.com/careers"}.get(ats, f"https://{slug}.{ats}.com/")


if __name__ == "__main__":
    sirene, bach, cartella_startup, uscita = *map(Path, sys.argv[1:4]), sys.argv[4]
    date_note = {}
    if len(sys.argv) > 5:
        date_note = {o["url"]: (o["data"], o["data_tipo"]) for o in json.loads(Path(sys.argv[5]).read_text())["offerte"]}
    dati = prepara(sirene, bach, cartella_startup, date_note)
    dati["promettenti"] = scegli_promettenti(dati)
    dati["gia"] = json.loads((QUI.parent / "dati/seen.json").read_text()).get("proposte") or {}
    dati["letto_il"] = f"{date.today():%d/%m/%Y}"
    scrivi(dati, uscita)
    print("aziende 10+:", len(dati["grandi"]), "· con annunci:", len(dati["con"]), "· adatti:", len(dati["adatti"]),
          "· promettenti:", len(dati["promettenti"]))
