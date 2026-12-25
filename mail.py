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
MAX_ANNUNCI = 10                  # con la scheda completa
MAX_POCO_PROBABILI = 30           # in breve, in fondo alla mail (oltre 102 KB Gmail taglia); il resto nella pagina collegata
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
    n = re.sub(r"(?i)\.(io|com)$", "", n) or nome
    if n.isupper() and " " in n:
        n = n.title()
    return n[0].upper() + n[1:]


RUMORE = re.compile(r"(?i)\s*[\[(](?:[hfmwdx](?:/[hfmwdxnb]+)+|all genders|paris|cdi|cdd)[\])]|\s+[hfmw](?:/[hfmwdxnb]+)+$")


def titolo_breve(titolo):
    """Senza sigle di genere e senza la città: la mail è già su Parigi."""
    t = RUMORE.sub("", re.sub(r"\s+", " ", titolo).strip())
    t = re.sub(r"(?i)\s*[-–|,]\s*(paris( office)?|france|remote-first)\s*$", "", t).strip(" -–")
    return t or titolo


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
    if o.get("alternativa"):
        return o["alternativa"], False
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


# Che lavoro è, in parole semplici. L'ordine conta: se ne mostrano due al massimo
COSA = [("innovation consulting", "Consulenza sull'innovazione"), ("bandi e fondi", "Bandi e finanziamenti"),
        ("gare e offerte", "Gare e offerte"), ("open innovation e startup", "Lavoro con le startup"),
        ("vc portfolio/platform", "Fondi di investimento"), ("analisi di startup e mercati", "Analisi di aziende e mercati"),
        ("struttura di startup", "Processi e organizzazione interna"), ("spazio", "Settore spazio"), ("energia", "Settore energia"),
        ("partnership e business development", "Accordi con aziende partner"), ("business development", "Sviluppo commerciale"),
        ("customer success", "Assistenza ai clienti dopo l'acquisto"), ("growth", "Crescita dell'azienda"),
        ("progetti e fondi", "Gestione di progetti")]


def cosa(o):
    """Una riga: che lavoro è."""
    pezzi = [t for a, t in COSA if a in o["ambiti"]]
    if {"partnership e business development", "business development"} <= set(o["ambiti"]):
        pezzi.remove("Sviluppo commerciale")
    pezzi = pezzi[:2]
    if "mercato italiano" in o["ambiti"]:
        pezzi = pezzi[:1] + ["Mercato italiano"]
    return ". ".join(pezzi) + "." if pezzi else ""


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


# Un titoletto al posto dello stesso motivo ripetuto riga per riga (25/12). L'ordine è quello della mail
GRUPPI = ["Da verificare", "Troppa esperienza", "Vendita", "Fuori Parigi"]


def gruppo(o):
    if o["sezione"] == "ripiego":
        return "Fuori Parigi"
    if (o.get("anni") or 0) >= ANNI_TROPPI or any(d.startswith("livello P-3") for d in o["dubbi"]):
        return "Troppa esperienza"
    return "Vendita" if o["sezione"] == "vendita" else "Da verificare"


def dividi(offerte):
    """→ (con la scheda completa, [(gruppo, offerte)] in breve sotto "Poco probabili"). In cima solo i ruoli di Parigi
    più adatti, al massimo MAX_ANNUNCI: con 60 annunci Fra non capiva niente (23/12)."""
    parigi = sorted((o for o in offerte if o["sezione"] == "parigi"), key=lambda o: (not da_guardare_prima(o), ordine(o)))
    # "Project Manager" e basta: settore ignoto, quasi mai adatto → nella pagina
    # Negli enti internazionali invece il titolo dice il tema, e gestire progetti è il lavoro preferito
    vaghi = [o for o in parigi if set(o["ambiti"]) == {"progetti e fondi"} and not o.get("ente")]
    parigi = [o for o in parigi if not any(o is v for v in vaghi)]
    altri = parigi[MAX_ANNUNCI:] + vaghi + [o for o in offerte if o["sezione"] != "parigi"]
    gruppi = [(nome, _per_data(o for o in altri if gruppo(o) == nome)) for nome in GRUPPI]
    return _per_data(parigi[:MAX_ANNUNCI]), [(nome, g) for nome, g in gruppi if g]


# ------------------------------------------------------------
#  Email e pagina con gli altri annunci
# ------------------------------------------------------------

PAGINA = "annunci/{giorno}.md"
URL_PAGINA = "https://github.com/francyrussotti/aziende-target-jobs-newsletter/blob/main/" + PAGINA


def _annunci(n):
    return "1 annuncio" if n == 1 else f"{n} annunci"


def oggetto(offerte):
    scelti, _ = dividi(offerte)
    if not scelti:
        return f"{NOME}: solo annunci poco probabili oggi" if offerte else f"{NOME}: niente di nuovo oggi"
    nomi = list(dict.fromkeys(azienda_breve(o["azienda"]) for o in scelti))
    return f"{NOME}: {_annunci(len(scelti))} ({', '.join(nomi[:3])}{'…' if len(nomi) > 3 else ''})"


def pagina_altri(offerte):
    """Markdown con gli annunci rimasti fuori dalla mail, "" se non ce ne sono."""
    _, gruppi = dividi(offerte)
    if not gruppi:
        return ""
    righe = [f"# Altri annunci del {adesso():%d/%m/%Y}", ""]
    for nome, gruppo in gruppi:
        righe += [f"## {nome}", ""]
        for o in gruppo:
            titolo = re.sub(r"[\[\]|]", " ", titolo_breve(o["titolo"])).strip()
            dove = f" ({sede_breve(o)})" if o["sezione"] == "ripiego" else ""
            righe.append(f"- [{titolo}]({o['url']}), {azienda_breve(o['azienda'])}{dove}. "
                         f"{', '.join(fatti(o)[:4])}, {quando(o)}")
        righe.append("")
    return "\n".join(righe)


FONT = "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;"
SCURO = """<style>@media (prefers-color-scheme:dark){
.fondo{background:#16181d!important}.testo{color:#f1f3f5!important}.grigio{color:#b4bac4!important}
.link{color:#8ab4ff!important}.linea{border-color:#3a3f48!important}}</style>"""


def _giorno(iso):
    a, m, g = iso.split("-")
    return f"{g}/{m}" + ("" if a == str(adesso().year) else f"/{a}")


def fatti(o):
    """Ciò che fa scartare o tenere un annuncio, in una riga sotto l'azienda (chiesto da Fra il 25/12)."""
    out = [lingua_breve(o)[0]]
    if o.get("anni"):
        out.append("almeno " + ("1 anno" if o["anni"] == 1 else f"{o['anni']} anni") + " di esperienza")
    if o.get("scadenza"):
        out.append("scadenza " + _giorno(o["scadenza"]))
    if o.get("incarico"):
        out.append("incarico da consulente esterno, non assunzione")
    elif o.get("grado"):
        out.append(f"livello {o['grado']}")
    return out + ((o.get("dettagli") or {}).get("condizioni") or [])


def _annuncio(o):
    """Che azienda è, che cosa si fa, che cosa chiedono, a quali condizioni. Le frasi dell'annuncio
    restano in lingua originale; ciò che l'annuncio non dice non compare."""
    esc = html_lib.escape
    d = o.get("dettagli") or {}
    riga = f"{FONT}font-size:16px;line-height:23px;"
    dove = "" if sede_breve(o) == "Parigi" else f" · {esc(sede_breve(o))}"

    def blocco(nome, voci):
        if not voci:
            return ""
        punti = "".join(f'<tr><td class="testo" valign="top" style="{riga}color:#1c2430;padding-right:8px;">•</td>'
                        f'<td class="testo" style="{riga}color:#1c2430;padding-bottom:4px;">{esc(v[:1].upper() + v[1:])}</td></tr>' for v in voci)
        return (f'<div class="testo" style="{riga}color:#1c2430;font-weight:600;padding-top:10px;">{nome}</div>'
                f'<table role="presentation" cellpadding="0" cellspacing="0">{punti}</table>')

    chi = ". ".join(x for x in ("Startup" if o.get("startup") else "",
                                (d.get("persone") or "")[:1].upper() + (d.get("persone") or "")[1:]) if x)
    intro = " ".join(x for x in (chi + "." if chi else "", d.get("azienda") or "") if x)
    if not d.get("compiti"):
        intro = " ".join(x for x in (intro, cosa(o)) if x)
    if not d:
        intro += " Il testo non è leggibile in automatico: compiti e requisiti sono nel link."
    if o.get("lingua_letta") and not d:
        intro += " Controlla che sia ancora aperto."

    return f"""
  <tr><td class="linea" style="padding:22px 0;border-top:1px solid #d9dde3;">
    <a href="{esc(o['url'] or '#')}" class="link" style="{FONT}font-size:19px;line-height:25px;font-weight:700;color:#1a4fc4;text-decoration:none;">{esc(titolo_breve(o['titolo']))}</a>
    <div class="testo" style="{riga}color:#1c2430;font-weight:600;padding-top:3px;">{esc(azienda_breve(o['azienda']))}{dove}</div>
    <div class="testo" style="{riga}color:#1c2430;">{esc(" · ".join(fatti(o)))}</div>
    <div class="testo" style="{riga}color:#1c2430;padding-top:8px;">{esc(intro.strip())}</div>
    {blocco("Cosa si fa", d.get("compiti"))}{blocco("Cosa chiedono", d.get("requisiti"))}
    <div class="grigio" style="{riga}color:#5a6472;padding-top:8px;">{quando(o).capitalize()}</div>
  </td></tr>"""


GIA_DETTO = re.compile(r"titolo generico.*|contenuto da verificare|chiede almeno .*|non è a Parigi|vendita a freddo|esperienza richiesta non indicata|nessuno rilevato dal testo")


def perche(o):
    """Il dubbio specifico, "" se lo dice già il titoletto del gruppo o la riga dei fatti."""
    testo = ", ".join([p for p in testo_debole(o).split("; ") if not GIA_DETTO.fullmatch(p)][:2])
    return testo[:1].upper() + testo[1:]


def _in_breve(o):
    esc = html_lib.escape
    riga = f"{FONT}font-size:16px;line-height:23px;"
    dove = "" if sede_breve(o) == "Parigi" else f" · {esc(sede_breve(o))}"
    dubbio = f'<div class="grigio" style="{riga}color:#5a6472;">{esc(perche(o))}</div>' if perche(o) else ""
    return f"""
  <tr><td style="padding:0 0 16px;">
    <a href="{esc(o['url'] or '#')}" class="link" style="{riga}font-weight:600;color:#1a4fc4;text-decoration:none;">{esc(titolo_breve(o['titolo']))}</a>
    <div class="testo" style="{riga}color:#1c2430;">{esc(azienda_breve(o['azienda']))}{dove}</div>
    <div class="grigio" style="{riga}color:#5a6472;">{esc(" · ".join(fatti(o)[:4] + [quando(o).replace("data non indicata", "pubblicazione non indicata")]))}</div>{dubbio}
  </td></tr>"""


def genera_html(offerte, stat):
    esc = html_lib.escape
    d = adesso()
    scelti, gruppi = dividi(offerte)
    # Anche i poco probabili nella mail, in breve e sotto agli altri (chiesto da Fra il 25/12)
    deboli = [o for _, g in gruppi for o in g]
    oggi = f"{GIORNI[d.weekday()].capitalize()} {d.day} {MESI[d.month - 1]}"
    conto = [f"{_annunci(len(scelti))} per te"] if scelti else []
    conto += [f"{len(deboli)} poco probabil{'e' if len(deboli) == 1 else 'i'}"] if deboli else []
    testata = f"{oggi}. {' e '.join(conto) or 'Niente di nuovo oggi'}."
    riga = f"{FONT}font-size:16px;line-height:23px;"
    fondo = ""
    if deboli:
        fondo += (f'<tr><td class="linea testo" style="padding:22px 0 4px;border-top:1px solid #d9dde3;{FONT}font-size:21px;line-height:27px;'
                  f'font-weight:700;color:#1c2430;">Poco probabili</td></tr>')
        posto = MAX_POCO_PROBABILI
        for nome, g in gruppi:
            if posto > 0:
                fondo += (f'<tr><td class="testo" style="padding:12px 0 10px;{FONT}font-size:17px;line-height:23px;font-weight:700;color:#1c2430;">{nome}</td></tr>'
                          + "".join(_in_breve(o) for o in g[:posto]))
            posto -= len(g)
    resto = len(deboli) - MAX_POCO_PROBABILI
    if resto > 0:
        url = URL_PAGINA.format(giorno=f"{d:%Y-%m-%d}")
        fondo += (f'<tr><td style="padding:0 0 20px;{riga}"><a href="{url}" class="link" style="color:#1a4fc4;">'
                  f'{"Vedi un altro annuncio" if resto == 1 else f"Vedi altri {resto} annunci"} poco probabil{"e" if resto == 1 else "i"}</a></td></tr>')
    if stat.get("linkedin"):
        fondo += f'<tr><td class="grigio" style="{riga}color:#5a6472;">LinkedIn non letto oggi: {esc(stat["linkedin"])}.</td></tr>'
    anteprima = "; ".join(f"{azienda_breve(o['azienda'])}, {titolo_breve(o['titolo'])}" for o in scelti[:3]) or testata
    return f"""<!DOCTYPE html>
<html lang="it"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark"><meta name="supported-color-schemes" content="light dark"><title>{esc(NOME)}</title>{SCURO}</head>
<body class="fondo" style="margin:0;padding:0;background:#ffffff;">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;">{esc(anteprima)}</div>
<table role="presentation" class="fondo" width="100%" cellpadding="0" cellspacing="0" style="background:#ffffff;"><tr><td align="center">
<table role="presentation" width="560" cellpadding="0" cellspacing="0" style="width:100%;max-width:560px;"><tr><td style="padding:24px 20px 32px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0">
  <tr><td style="padding-bottom:20px;">
    <div class="testo" style="{FONT}font-size:26px;line-height:32px;font-weight:700;color:#1c2430;">{esc(NOME)}</div>
    <div class="grigio" style="{riga}color:#5a6472;">{testata}</div>
  </td></tr>{''.join(_annuncio(o) for o in scelti)}{fondo}
</table></td></tr></table></td></tr></table></body></html>"""
