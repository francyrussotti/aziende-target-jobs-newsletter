"""Aspetto della mail giornaliera: oggetto, testi brevi e HTML.

Il nome della mail sta solo qui (NOME): mittente, oggetto e testata lo leggono da questo file.
HTML a tabelle con stili inline, l'unico modo affidabile per Gmail. In modalità scura Gmail
ricolora da solo: niente testo dentro immagini, niente informazioni date solo dal colore.
"""
import html as html_lib
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import newsletter as nl

NOME = "Paris Calling"

ANNI_ALTI, ANNI_TROPPI = 3, 5     # punto debole / in fondo tra le poco probabili
MAX_PRIME = 5                     # schede in alto
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
        "settembre", "ottobre", "novembre", "dicembre"]
GIORNI = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]


def adesso():
    return datetime.now(ZoneInfo("Europe/Rome"))


# ------------------------------------------------------------
#  Testi brevi
# ------------------------------------------------------------

def azienda_breve(nome):
    """"Aircall.io, Inc." → "Aircall"; "Novaspace GMBH" → "Novaspace"."""
    n = re.sub(r"(?i)[,\s]+(inc|gmbh|sas|sa|srl|spa|ltd|llc|bv)\.?$", "", nome.strip())
    return re.sub(r"(?i)\.(io|com)$", "", n) or nome


def titolo_breve(titolo):
    """Senza la città in coda: la mail è già su Parigi."""
    return re.sub(r"(?i)\s*[-–|,]\s*(paris|france)\s*$", "", re.sub(r"\s+", " ", titolo).strip()) or titolo


def sede_breve(o):
    sede = o["sede"]
    if o["sezione"] == "ripiego":
        return sede if len(sede) <= 40 else sede[:38] + "…"
    resto = re.sub(r"(?i)\b(greater|paris|metropolitan|region|area|office|france|[iî]le[- ]de[- ]france|fr|on-?site|hybrid|"
                   r"headquarters?|hq|\d+)\b|[\s,;/|()·-]", "", sede)
    if not re.search(r"(?i)\bparis\b", sede):
        return sede.split(",")[0] if sede else "Sede non indicata"
    return "Parigi" if not resto else "Parigi e altre sedi"


_LINGUE = [("italiano", r"italian[oa]?|italien"), ("inglese", r"english|anglais|inglese"),
           ("francese", r"french|fran[cç]ais|francese"), ("spagnolo", r"spanish|espagnol|spagnolo"),
           ("tedesco", r"german|allemand|tedesco"), ("portoghese", r"portuguese"), ("olandese", r"dutch")]
_LINGUE = [(n, re.compile(rf"(?i)\b(?:{r})\b")) for n, r in _LINGUE]
RE_GRADITA = re.compile(r"(?i)\b(plus|bonus|asset|advantage\w*|prefer\w*|nice[- ]to[- ]have|appreciated|ideally|"
                        r"desirable|optional|helpful|welcome|if you (?:also )?speak)\b")
RE_CHIESTA = re.compile(r"(?i)\b(fluen\w*|nativ\w*|bilingu\w*|proficien\w*|professional|essential|required|mandatory|"
                        r"must|excellent|speaker|speak|c1|c2|b2|madrelingua)\b")
RE_NON_REQUISITO = re.compile(r"(?i)\b(other than|lessons?|courses?|classes|learning support)\b")


def _elenco(nomi):
    return nomi[0] if len(nomi) == 1 else ", ".join(nomi[:-1]) + " e " + nomi[-1]


def lingua_breve(o):
    """→ (etichetta, da_verificare). Riassume le frasi citate dall'annuncio; se non sono chiare lo dice."""
    if o.get("lingua") is None:
        return "Lingua da verificare", True
    if not o["lingua"]:
        return "Lingua non indicata", True
    chieste, gradite, incerte = [], [], []
    for frase in o["lingua"]:
        if RE_NON_REQUISITO.search(frase):
            continue
        for parte in re.split(r"[,;:.()]", frase):
            nomi = [n for n, rx in _LINGUE if rx.search(parte)]
            if RE_GRADITA.search(parte) or (not RE_CHIESTA.search(parte) and RE_GRADITA.search(frase)):
                gradite += nomi
            else:
                (chieste if RE_CHIESTA.search(parte) else incerte).extend(nomi)
    chieste = [n for n, _ in _LINGUE if n in chieste]
    gradite = [n for n, _ in _LINGUE if n in gradite and n not in chieste]
    if not chieste:
        return ("Lingua da verificare" if incerte or not gradite else f"{_elenco(gradite)} gradit{'o' if len(gradite) == 1 else 'i'}".capitalize()), True
    testo = _elenco(chieste).capitalize()
    if len(gradite) in (1, 2):
        testo += f", {_elenco(gradite)} gradit{'o' if len(gradite) == 1 else 'i'}"
    return testo, False


def quando(o):
    """"pubblicato il 27/11"; se il portale dà solo l'ultima modifica lo dice. Anno solo se diverso."""
    giorni = nl.eta_giorni(o.get("data"))
    if giorni is None:
        return "data non indicata"
    a, m, g = o["data"][:10].split("-")
    giorno = {0: "oggi", 1: "ieri"}.get(giorni) or f"il {g}/{m}" + ("" if a == str(adesso().year) else f"/{a}")
    return ("aggiornato " if o.get("data_tipo") == "aggiornamento" else "pubblicato ") + giorno


def testo_lingua(o):
    """Le frasi originali, per il log e le schede."""
    if o.get("lingua") is None:
        return "non verificata"
    if not o["lingua"]:
        return "nessun requisito scritto nell'annuncio"
    return " / ".join(f"«{f}»" for f in o["lingua"])


def testo_fit(o):
    pezzi = ["mercato italiano"] if "mercato italiano" in o["ambiti"] else []
    ambiti = [a for a in o["ambiti"] if a != "mercato italiano"]
    if "partnership e business development" in ambiti and "business development" in ambiti:
        ambiti.remove("business development")
    pezzi += ["innovazione" if a == "innovation consulting" else a for a in ambiti]
    if o["open"]:
        pezzi.append("azienda di open innovation")
    elif o["lista"]:
        pezzi.append("azienda della tua lista")
    if o.get("anni") and o["anni"] < ANNI_ALTI:
        pezzi.append(f"bastano {o['anni']} anni di esperienza" if o["anni"] > 1 else "basta 1 anno di esperienza")
    return ", ".join(dict.fromkeys(pezzi)) or "nessun ambito cercato nel titolo"


def leggibile(dubbio):
    """I motivi del filtro, scritti per chi legge la mail. "" = già detto altrove."""
    for modello, testo in [
        (r"titolo generico .*", "titolo generico"),
        (r"mercato italiano ma vendita diretta .*", "vendita a freddo"),
        (r"customer success: .*", "mercato seguito non indicato"),
        (r".*: verificare contenuto e livello", "contenuto da verificare"),
        (r"«(.+)»: verificare il livello", r"livello forse alto"),
        (r"pubblicata il (\d{4})-(\d\d)-(\d\d).*", "annuncio vecchio"),
        (r"sede vicina .*", ""),
    ]:
        if re.fullmatch(modello, dubbio):
            return re.sub(modello, testo, dubbio, count=1)
    return dubbio


def testo_debole(o, massimo=None):
    pezzi = []
    if o.get("anni") and o["anni"] >= ANNI_ALTI:
        pezzi.append(f"chiede almeno {o['anni']} anni di esperienza")
    if o["sezione"] == "ripiego":
        pezzi.append("non è a Parigi")
    if o.get("lingua_letta"):
        pezzi.append("controlla che sia ancora aperto")
    if not o.get("letto"):
        pezzi.append("testo non leggibile: controlla lingua ed esperienza")
    pezzi += [leggibile(d) for d in o["dubbi"]]
    pezzi = [p for p in dict.fromkeys(pezzi) if p]
    if not pezzi:
        pezzi = ["nessuno rilevato dal testo" if o.get("anni") else "esperienza richiesta non indicata"]
    return "; ".join(pezzi[:massimo])


# ------------------------------------------------------------
#  Ordine
# ------------------------------------------------------------

# Il lavoro quotidiano scelto da Fra il 23/12: progetti e fondi, analisi, struttura di piccole aziende
PREFERITI = {"progetti e fondi", "bandi e fondi", "gare e offerte", "analisi di startup e mercati", "struttura di startup",
             "innovation consulting", "open innovation e startup", "vc portfolio/platform"}
PRIORITA = PREFERITI | {"innovation consulting", "spazio", "energia", "bandi e fondi", "open innovation e startup"}


def _preferito(o):
    """Un "Project Manager" senza altro nel titolo può essere di qualunque settore: non basta."""
    ambiti = PREFERITI & set(o["ambiti"])
    return bool(ambiti - {"progetti e fondi"} or (ambiti and set(o["ambiti"]) - {"progetti e fondi"}))


def ordine(o):
    """Prima il lavoro preferito, poi i settori dell'obiettivo e il mercato italiano. I testi non letti
    e le lingue non chiare vengono dopo."""
    return (not o.get("scelta"), not o.get("letto"), lingua_breve(o)[1], not _preferito(o), not (o["open"] or PRIORITA & set(o["ambiti"])),
            "mercato italiano" not in o["ambiti"], (o.get("anni") or 0) >= ANNI_ALTI, len(o["dubbi"]),
            nl.eta_giorni(o.get("data")) or 0)


def da_guardare_prima(o):
    """Testo letto, settore o mercato giusto, esperienza alla portata, annuncio non vecchio."""
    if o.get("scelta") and o["sezione"] == "parigi":
        return True
    return bool(o["sezione"] == "parigi" and o.get("letto") and (o.get("anni") or 0) < ANNI_ALTI
                and not any(d.startswith("pubblicata il") or " ma area «" in d for d in o["dubbi"])
                and (o["open"] or _preferito(o) or (PRIORITA - PREFERITI | {"mercato italiano", "partnership e business development"}) & set(o["ambiti"])))


def _per_data(offerte):
    """Dalla più recente (chiesto da Fra il 23/12); senza data in fondo. A pari data vale `ordine`."""
    return sorted(sorted(offerte, key=ordine), key=lambda o: o.get("data") or "", reverse=True)


def dividi(offerte):
    """→ (prime, altre, senza data, ripiego, vendita, poco probabili), nell'ordine in cui si numerano.
    Le prime sono scelte per fit; ogni gruppo è poi in ordine di data."""
    parigi = sorted((o for o in offerte if o["sezione"] == "parigi"), key=ordine)
    prime = [o for o in parigi if da_guardare_prima(o)][:MAX_PRIME]
    altre = _per_data(o for o in parigi if not any(o is p for p in prime))
    return (_per_data(prime), [o for o in altre if o.get("data")], [o for o in altre if not o.get("data")],
            _per_data(o for o in offerte if o["sezione"] == "ripiego"),
            _per_data(o for o in offerte if o["sezione"] == "vendita"),
            _per_data(o for o in offerte if o["sezione"] == "dubbie"))


# ------------------------------------------------------------
#  Email
# ------------------------------------------------------------

def _nuovi(n):
    return "1 annuncio nuovo" if n == 1 else f"{n} annunci nuovi"


def oggetto(offerte):
    prime, altre, senza_data, ripiego, vendita, _ = dividi(offerte)
    tutti = prime + altre + senza_data + ripiego + vendita
    if not tutti:
        return f"{NOME}: niente di nuovo oggi"
    nomi = list(dict.fromkeys(azienda_breve(o["azienda"]) for o in tutti))
    return f"{NOME}: {_nuovi(len(tutti))} ({', '.join(nomi[:3])}{'…' if len(nomi) > 3 else ''})"


SANS = "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;"
SERIF = "font-family:Georgia,'Times New Roman',serif;"
INK, GRIGIO, LINEA, BLU, ROSSO = "#14213d", "#4b5563", "#dfe3ea", "#1f3a93", "#c8102e"


def _etichetta(testo, attenzione):
    fondo, colore = ("#fde9c9", "#7a4100") if attenzione else ("#dcefe3", "#14532d")
    return (f'<span style="display:inline-block;padding:3px 9px;border-radius:4px;background:{fondo};color:{colore};'
            f'{SANS}font-size:13px;line-height:18px;font-weight:600;">{"⚠ " if attenzione else ""}{html_lib.escape(testo)}</span>')


def _riga(nome, testo):
    return (f'<tr><td valign="top" width="64" style="padding:3px 0;{SANS}font-size:15px;line-height:21px;font-weight:700;'
            f'color:{INK};">{nome}</td><td valign="top" style="padding:3px 0;{SANS}font-size:15px;line-height:21px;'
            f'color:{GRIGIO};">{html_lib.escape(testo[:1].upper() + testo[1:])}</td></tr>')


def _meta(o):
    pezzi = [sede_breve(o), quando(o)]
    return " · ".join(html_lib.escape(p) for p in pezzi if p)


def _scheda(numero, o):
    esc = html_lib.escape
    url = esc(o["url"] or "#")
    return f"""
  <tr><td style="padding:0 0 16px;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border:1px solid {LINEA};border-radius:8px;">
      <tr><td style="padding:18px 18px 16px;">
        <div style="{SANS}font-size:14px;line-height:20px;color:{GRIGIO};"><strong style="color:{INK};">{esc(azienda_breve(o['azienda']))}</strong> · {_meta(o)}</div>
        <div style="padding:4px 0 10px;"><a href="{url}" style="{SERIF}font-size:22px;line-height:27px;font-weight:700;color:{INK};text-decoration:none;">{numero}. {esc(titolo_breve(o['titolo']))}</a></div>
        {_etichetta(*lingua_breve(o))}
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:10px 0 14px;">{_riga("Pro", testo_fit(o))}{_riga("Contro", testo_debole(o, 2))}</table>
        <a href="{url}" style="display:inline-block;padding:11px 18px;border-radius:6px;background:{BLU};color:#ffffff;{SANS}font-size:15px;line-height:20px;font-weight:700;text-decoration:none;">Apri l'annuncio</a>
      </td></tr>
    </table>
  </td></tr>"""


def _compatta(numero, o):
    esc = html_lib.escape
    return f"""
  <tr><td style="padding:14px 0;border-top:1px solid {LINEA};">
    <a href="{esc(o['url'] or '#')}" style="{SANS}font-size:16px;line-height:22px;font-weight:700;color:{BLU};text-decoration:underline;">{numero}. {esc(titolo_breve(o['titolo']))}</a>
    <div style="{SANS}font-size:14px;line-height:20px;color:{GRIGIO};padding:2px 0 7px;"><strong style="color:{INK};">{esc(azienda_breve(o['azienda']))}</strong> · {_meta(o)}</div>
    {_etichetta(*lingua_breve(o))}
    <div style="{SANS}font-size:14px;line-height:20px;color:{GRIGIO};padding-top:7px;"><strong style="color:{INK};">Pro:</strong> {esc(testo_fit(o))}. <strong style="color:{INK};">Contro:</strong> {esc(testo_debole(o, 2))}.</div>
  </td></tr>"""


def _minima(numero, o):
    esc = html_lib.escape
    motivo = (f"chiede almeno {o['anni']} anni" if (o.get("anni") or 0) >= ANNI_TROPPI
              else "altra area" if any(" ma area «" in d for d in o["dubbi"]) else "titolo generico")
    return (f'<tr><td style="padding:5px 0;{SANS}font-size:14px;line-height:20px;color:{GRIGIO};">{numero}. '
            f'<a href="{esc(o["url"] or "#")}" style="color:{BLU};">{esc(titolo_breve(o["titolo"]))}</a>, '
            f'{esc(azienda_breve(o["azienda"]))}, {quando(o)}: {motivo}</td></tr>')


def _titolo_sezione(testo, nota=""):
    nota = f'<div style="{SANS}font-size:14px;line-height:20px;color:{GRIGIO};padding-top:2px;">{html_lib.escape(nota)}</div>' if nota else ""
    return (f'<tr><td style="padding:22px 0 12px;"><div style="{SERIF}font-size:20px;line-height:26px;font-weight:700;'
            f'color:{INK};">{html_lib.escape(testo)}</div>{nota}</td></tr>')


def componi(offerte, stat):
    """→ (html, offerte dentro la mail, offerte rinviate). Gmail taglia i messaggi oltre ~102 KB: chi
    non ci sta, partendo dal fondo, va nella mail successiva invece di perdersi."""
    ordinate = sum(dividi(offerte), [])
    n = len(ordinate)
    while True:
        html = genera_html(ordinate[:n], {**stat, "rinviate": len(ordinate) - n})
        if n == 0 or len(html.encode("utf-8")) <= nl.MAX_EMAIL_BYTES:
            return html, ordinate[:n], ordinate[n:]
        n -= max(1, (len(ordinate)) // 50)


def genera_html(offerte, stat):
    esc = html_lib.escape
    d = adesso()
    oggi = f"{GIORNI[d.weekday()]} {d.day} {MESI[d.month - 1]}"
    prime, altre, senza_data, ripiego, vendita, dubbie = dividi(offerte)
    tutti = prime + altre + senza_data + ripiego + vendita
    numero, corpo = 0, ""
    for titolo, nota, gruppo, stile in [
        ("Da guardare per primi", "", prime, _scheda),
        ("Gli altri a Parigi" if prime else "A Parigi", "Dal più recente.", altre, _compatta),
        ("Senza data di pubblicazione", "L'annuncio non la riporta: potrebbero essere vecchi.", senza_data, _compatta),
        ("Fuori Parigi", "Solo come ripiego.", ripiego, _compatta),
        ("Vendita", "Clienti o partner da convincere con obiettivi numerici: non è il lavoro che preferisci.", vendita, _compatta),
        ("Poco probabili", "Titolo generico, altra area o troppa esperienza richiesta.", dubbie, _minima)]:
        if not gruppo:
            continue
        corpo += _titolo_sezione(titolo, nota)
        for o in gruppo:
            numero += 1
            corpo += stile(numero, o)

    letti = f"{stat['letti']:,}".replace(",", ".")
    da_verificare = sum(lingua_breve(o)[1] for o in tutti)
    if tutti:
        testata = _nuovi(len(tutti))
        riassunto = ("Lingua chiara in tutti." if not da_verificare else
                     f"⚠ Lingua da controllare in {da_verificare} su {len(tutti)}.")
        riassunto += " Scegli per numero, scrivendo a Claude nel progetto."
    else:
        testata = "Niente di nuovo oggi"
        riassunto = f"{letti} annunci letti, nessuno nuovo adatto a te."
    note = []
    if stat.get("linkedin"):
        note.append(f"LinkedIn non letto oggi: {stat['linkedin']}.")
    if tutti:
        fonti = f"{letti} annunci letti" + (f", di cui {stat['letti_linkedin']} da LinkedIn" if stat.get("letti_linkedin") else "") + "."
        note.append(fonti + (f" {stat['escluse']} esclusi per la lingua." if stat["escluse"] else ""))
    if stat.get("rinviate"):
        note.append("1 altro annuncio nella prossima mail." if stat["rinviate"] == 1 else
                    f"Altri {stat['rinviate']} annunci nella prossima mail: qui non ci stavano.")
    if stat["problemi"]:
        nomi = [azienda_breve(n) for n in stat["problemi"]]
        note.append(f"Fonti non lette oggi: {', '.join(nomi[:4])}" + (f" e altre {len(nomi) - 4}." if len(nomi) > 4 else "."))
    if tutti:
        note.append("Motivi e punti deboli sono dedotti in automatico dal testo.")
    anteprima = "; ".join(f"{azienda_breve(o['azienda'])}, {titolo_breve(o['titolo'])}" for o in tutti[:3]) or riassunto
    return f"""<!DOCTYPE html>
<html lang="it"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark"><meta name="supported-color-schemes" content="light dark"><title>{esc(NOME)}</title></head>
<body style="margin:0;padding:0;background:#ffffff;">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;">{esc(anteprima)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="#ffffff">
  <tr><td align="center">
    <table role="presentation" width="600" cellpadding="0" cellspacing="0" style="width:100%;max-width:600px;">
      <tr><td style="height:6px;line-height:6px;font-size:0;background:{ROSSO};">&nbsp;</td></tr>
      <tr><td style="padding:22px 20px 0;">
        <div style="{SERIF}font-size:32px;line-height:36px;font-weight:700;color:{INK};">{esc(NOME)}</div>
        <div style="{SANS}font-size:15px;line-height:22px;color:{GRIGIO};padding-top:4px;">{oggi} · <strong style="color:{INK};">{testata}</strong></div>
        <div style="{SANS}font-size:15px;line-height:22px;color:{GRIGIO};padding-top:8px;">{esc(riassunto)}</div>
      </td></tr>
      <tr><td style="padding:0 20px;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0">{corpo}</table></td></tr>
      <tr><td style="padding:22px 20px 32px;{SANS}font-size:13px;line-height:19px;color:{GRIGIO};">{'<br>'.join(esc(n) for n in note)}</td></tr>
    </table>
  </td></tr>
</table></body></html>"""
