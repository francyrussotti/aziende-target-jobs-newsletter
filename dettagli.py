"""Che cosa dice l'annuncio oltre al titolo: azienda, compiti, requisiti, condizioni.

Solo frasi copiate dall'annuncio, nella lingua originale: niente traduzioni né riassunti, che
potrebbero sbagliare. Una voce che non si trova resta vuota e la mail non la mostra.
"""
import re

import lingue

MAX_FRASE = 150

# Titoletti delle sezioni. L'ordine conta: vince la prima voce che corrisponde
TITOLETTI = [
    ("altro", r"what we offer|we offer|offers?\b.*|benefits|perks|(?:recruitment|hiring|interview\w*)\b.*|what's in it for you|"
              r"why (?:join|us|work)\b.*|join us|our (?:culture|values)|next steps|what are the next steps|nice to have|"
              r"cherry on the cake|what success looks like.*|what makes us different|compensation|equal opportunit.*|"
              r"avantages|ce que nous offrons|processus.*|cosa offriamo"),
    ("requisiti", r"(?:job |role |your )*requirements?(?: .*)?|(?:your |the |desired )*profile|about you|who you are|"
                  r"what we(?:'re| are) looking for|who we(?:'re| are) looking for|you(?:'ll| will)? (?:bring|have)|what you(?:'ll| will)? (?:bring|need|have)|"
                  r"(?:desired |required |key )?(?:experience|skills|qualifications?)(?: (?:and|&) \w+)?|must[- ]haves?|requisiti|(?:votre |ton )?profil.*"),
    ("compiti", r"(?:main |key |your |core |role )*(?:responsibilit\w+|duties|missions?|tasks)(?: .*)?|what you(?:'ll| will) (?:do|be (?:doing|working on|responsible for)|work on|own|achieve)(?: \w+){0,3}|"
                r"your role|your day.*|day[- ]to[- ]day.*|meeting your future job|what you do|your impact|"
                r"vos missions|tes missions|missions? principales?|responsabilit\w+|attivit\w+"),
    ("ruolo", r"(?:about )?the (?:role|job|position|opportunity)|job description|(?:position|role|job) overview|about this role|il ruolo|le poste"),
    ("azienda", r"about (?:us|the company)|who we are|(?:about|welcome to) [\w .&'-]{2,30}|chi siamo|qui sommes[- ]nous"),
]
TITOLETTI = [(n, re.compile(rf"(?i)(?:{r})\s*[:?!….]*$")) for n, r in TITOLETTI]
RE_BORDI = re.compile(r"^(?:\W*\d{1,2}[.)]\s+)?[^\w€$£«\"“(]*|\s+$")
RE_PARI = re.compile(r"(?i)equal opportunit|regardless of|cookie|privacy|discriminat|\bapply\b|submit your|looking for|hiring|recruitment|"
                     r"https?:|reporting to|during onboarding|agentic certification|personal data|your data|data retention|perfect match|her background|his background|"
                     r"work from anywhere|retirement age|position remains|we offer|you can find|read more|click")


def _righe(testo):
    testo = (testo or "").replace("’", "'").replace("&amp;", "&").replace("&nbsp;", " ")
    righe = [re.sub(r"\s+", " ", RE_BORDI.sub("", r)).strip() for r in testo.split("\n")]
    return [re.sub(r"\s+([,.;:!?])", r"\1", r) for r in righe if r]


def _titoletto(riga):
    if len(riga) > 70:
        return ""
    pulita = re.sub(r"[^\w\s'&,?!:.-]", "", riga).strip()
    return next((n for n, rx in TITOLETTI if rx.fullmatch(pulita)), "")


def sezioni(testo):
    """→ [(nome, [righe])] nell'ordine dell'annuncio; "" per ciò che precede il primo titoletto."""
    out = [("", [])]
    for r in _righe(testo):
        nome = _titoletto(r)
        if nome:
            out.append((nome, []))
        else:
            out[-1][1].append(r)
    return out


def accorcia(frase, massimo=MAX_FRASE):
    """Taglia dove finisce un inciso, mai a metà parola; se manca un pezzo mette "…"."""
    frase = frase.strip(" ;,")
    prima = re.match(r".{35,}?[.!?](?= [A-Z])", frase)
    if len(frase) > massimo and prima:
        frase = prima.group(0)
    if len(frase) <= massimo:
        return frase
    testa = frase[:massimo]
    tagli = [m.start() for m in re.finditer(r"[,;:(]| [-–—] ", testa) if m.start() >= massimo * 0.5]
    testa = testa[:tagli[-1]] if tagli else testa.rsplit(" ", 1)[0]
    if testa.count("(") > testa.count(")"):
        testa = testa[:testa.rindex("(")]
    return re.sub(r"(?i)[\s,;:(–—-]+(?:and|or|to|of|the|a|with|in|for|by|on|at|from|e|di|et|de)?$", "", testa).rstrip(" ,;:(") + "…"


def _utili(righe):
    return [r for r in righe if len(r) >= 35 and not RE_PARI.search(r) and not r.isupper() and not r.endswith(":")
            and not re.search(r"(?i)growth opportunities in|work(?:ing)? environment|work-life|mentoring by|work in the most|"      # vantaggi, non compiti
                              r"development of your|challenges paired|\byears? of\b|\bbackground in\b|^you have\b", r)]


def compiti(testo, quanti=2):
    sez = sezioni(testo)
    righe = next((r for n, r in sez if n == "compiti" and _utili(r)), None)
    if righe is None:
        # Senza elenco: le frasi della descrizione del ruolo che dicono che cosa si fa
        prosa = next((r for n, r in sez if n == "ruolo" and r), [])
        frasi = [f.strip() for f in lingue._frasi("\n".join(prosa))]
        # "In close contact with clients, you conduct interviews" → "You conduct interviews"
        frasi = [re.sub(r"(?i)^(?:in|as|working|under|together)\b.*?, (?=you\b)", "", f) for f in frasi]
        frasi = [re.sub(r"(?i)^you(?:'ll| will be| are) (?:in charge of|responsible for)\s+", "", f) for f in frasi]
        frasi = [f[:1].upper() + f[1:] for f in frasi]
        return [accorcia(f) for f in _utili(frasi) if re.search(r"(?i)\byou(?:'ll| will| conduct| analy[sz]e| manage| lead| support| own)\b|^(?:conduct|manag|lead|support|develop|coordinat|build)", f)][:quanti]
    # Elenco diviso in gruppi (titoletto senza punto, voci con il punto): una voce per gruppo
    con_punto = [r for r in righe if re.search(r"[.!?)]$", r)]
    gruppi, prima = [[]], True
    for r in righe:
        if len(con_punto) >= len(righe) * 0.6 and len(r) < 75 and not re.search(r"[.!?)]$", r):
            gruppi.append([])
        else:
            gruppi[-1].append(r)
    gruppi = [[r for r in _utili(g) if not re.match(r"(?i)be |we |naturally |your |this ", r)] for g in gruppi]
    gruppi = [g for g in gruppi if g]
    scelti = [g[0] for g in gruppi[:quanti]]
    for r in (gruppi[0][1:] if gruppi else []):
        if len(scelti) >= quanti:
            break
        scelti.append(r)
    return [accorcia(r) for r in scelti]


RE_CONCRETO = re.compile(r"(?i)\b(experience|years?|degree|master|bachelor|graduate|school|academic|background|knowledge|"
                         r"(?:good|strong|solid|deep|technical) understanding|proven|excel|sql|crm|certification|travel|esperienza|laurea|exp[ée]rience|dipl[ôo]me)\b")
RE_LINGUA = re.compile(r"(?i)\b(english|french|german|spanish|italian|dutch|anglais|fran[cç]ais|inglese|francese|languages?)\b")


def requisiti(testo, quanti=2):
    """Solo quelli verificabili: esperienza, studi, conoscenze. Le doti personali non dicono nulla;
    le lingue hanno già la loro riga."""
    trovati = []
    for n, righe in sezioni(testo):
        if n == "requisiti":
            trovati += [r for r in righe if len(r) >= 25 and RE_CONCRETO.search(r) and not RE_LINGUA.search(r)
                        and not RE_PARI.search(r)
                        and not re.search(r"(?i)\b(?:is|are|would be) (?:a |an |also )?(?:strong )?(?:plus|bonus|advantage|asset|desirable)|equal opportunit", r)]
    if not trovati:
        frasi = [f.strip() for _, righe in sezioni(testo) for f in lingue._frasi("\n".join(righe))]
        trovati = [f for f in frasi if re.search(r"(?i)\byou (?:could|should|have|bring|need)\b.*\bexperience (?:in|with)\b", f)
                   and not RE_LINGUA.search(f)][:1]
    # Prima chi cita gli anni, poi l'esperienza, poi il resto
    trovati = sorted(dict.fromkeys(trovati), key=lambda r: (not re.search(r"(?i)\d.*\byears?\b", r), not re.search(r"(?i)\bexperience\b", r)))
    return [accorcia(re.sub(r"(?i)^(?:experience|education)\s*:\s*", "", r)) for r in trovati[:quanti]]


def azienda(nome, testo):
    """La frase con cui l'azienda si descrive."""
    n = re.escape(re.split(r"[\s.,]", re.sub(r"(?i)^(the|la|le) ", "", nome.strip()))[0])
    prove = [rf"(?i)^(?:founded [^,]+(?:,| by [^,]+,) )?{n}\b[^,.]{{0,25}} (?:is|are) (?:a|an|the|one of|among)\b",
             rf"(?i)^at {n}\b[^,]{{0,20}}, (?:we (?:are|build|help|develop|design|create|provide)|our mission)\b",
             rf"(?i)^{n}\b(?:'s)? .*\b(?:help|build|develop|design|provide|offer|track|enable|connect|create|power|support)\w*\b",
             r"(?i)^we (?:are (?:a|an|the)|help|build|develop|provide)\b"]
    frasi = [f.strip() for nome_sez, righe in sezioni(testo) if nome_sez in ("", "azienda", "ruolo", "altro")
             for f in lingue._frasi("\n".join(righe))]
    frasi = [f for f in frasi if 40 <= len(f) <= 400 and not RE_PARI.search(f)]
    for p in prove:
        for f in frasi:
            if re.search(p, f) and not re.search(r"(?i)\b(ranked|awarded|proud|committed|partner of choice|trusted|renowned)\b", f[:80]):
                return accorcia(f, 170)
    return ""


RE_PERSONE = re.compile(r"(?i)(?:\b(over|more than|around|about|nearly)\s+)?\b(\d{1,3}(?:[ ,.]\d{3})+|\d{2,6})\s?(\+)?\s*(?:\(and counting\)\s*)?"
                        r"(?:[\w\"“”-]+\s){0,2}(employees|collaborators|colleagues|team members|collaborateurs|dipendenti)\b")


def persone(testo):
    """Dimensione scritta nell'annuncio, com'è: "over 500 employees" → "oltre 500 persone"."""
    m = RE_PERSONE.search(testo or "") or re.search(r"(?i)\bteam of (over|more than|around|about|nearly)? ?(\d{3,5})()(?!\d)(\+)?", testo or "")
    if not m:
        return ""
    numero = int(re.sub(r"\D", "", m[2]))
    # "securing 2 million employees": sono dei clienti, non dell'azienda
    if not 10 <= numero <= 500_000 or re.search(r"(?i)\b(?:protect|secur|train|serv|help|support|customers?|clients?|users?)\w*\b[^.\n]*$", testo[max(0, m.start() - 60):m.start()]):
        return ""
    prima = "oltre " if m[3] or (m[1] or "").lower() in ("over", "more than") else "circa " if m[1] else ""
    return f"{prima}{numero:,} persone".replace(",", ".")


CONTRATTI = {"permanent": "contratto a tempo indeterminato", "cdi": "contratto a tempo indeterminato",
             "fulltime_permanent": "contratto a tempo indeterminato", "fulltime_fixed_term": "contratto a termine",
             "fixed-term": "contratto a termine", "cdd": "contratto a termine", "contractor": "indicato come collaborazione esterna, da verificare",
             "contract": "contratto a termine o collaborazione", "freelance": "collaborazione esterna, non assunzione",
             "internship": "indicato come stage, da verificare"}
MODI = {"onsite": "in ufficio", "on-site": "in ufficio", "hybrid": "parte in ufficio e parte da casa", "remote": "da remoto"}
_IMPORTO = r"\d{2,3}(?:[.,\s]?\d{3}|\s?k)"
RE_STIPENDIO = re.compile(rf"(?i)(?:€|eur)?\s?{_IMPORTO}\s?(?:€|eur\b)?(?:\s?(?:-|–|to|à)\s?(?:€|eur)?\s?{_IMPORTO}\s?(?:€|eur\b|euros?)?)?")
RE_GIORNI = [(re.compile(r"(?i)\b(\d|one|two|three|four)\s+days?\s+(?:a|per|/)?\s*(?:week\s+)?(?:of\s+)?(?:remote|home|t[ée]l[ée]travail|from home|working from home)"), "da casa"),
             (re.compile(r"(?i)\b(\d|one|two|three|four)\s+days?\s+(?:(?:a|per|/)\s*week\s+)?(?:in|at|from)\s+(?:the|our)\s+(?:\w+\s)?office"), "in ufficio")]


def stipendio(testo):
    """Solo cifre annue in euro accanto a una parola che parla di paga."""
    for riga in _righe(testo):
        for m in RE_STIPENDIO.finditer(riga):
            if re.search(r"(?i)€|eur|euro", m.group(0)) and re.search(r"(?i)salary|compensation|package|remuneration|r[ée]mun[ée]ration|salaire|ote\b|gross|brut", riga):
                return re.sub(r"\s+", " ", m.group(0)).strip()
    return ""


def condizioni(testo, contratto="", modo=""):
    """contratto e modo: i valori del portale, se li dà."""
    out = []
    c = CONTRATTI.get((contratto or "").lower().strip(), "")
    if not c and re.search(r"\bCDI\b|(?i:\bpermanent (?:contract|position|role)\b)", testo or ""):
        c = CONTRATTI["cdi"]
    if c:
        out.append(c)
    m = MODI.get((modo or "").lower(), "")
    if not m and re.search(r"(?i)\bhybrid (?:work\w*|model|set-?up|policy|role)\b", testo or ""):
        m = MODI["hybrid"]
    for rx, dove in RE_GIORNI:
        g = rx.search(testo or "")
        if g:
            numero = {"one": "1", "two": "2", "three": "3", "four": "4"}.get(g[1].lower(), g[1])
            m = f"{numero} giorn{'o' if numero == '1' else 'i'} a settimana {dove}"
            break
    if m:
        out.append(m)
    s = stipendio(testo)
    if s:
        out.append(f"stipendio dichiarato {s}")
    return out


def estrai(o, testo):
    """→ {"azienda", "persone", "compiti", "requisiti", "condizioni"}, vuoto se il testo non c'è."""
    if len(testo or "") < 600:
        return {}
    return {"azienda": azienda(o["azienda"], testo), "persone": persone(testo), "compiti": compiti(testo),
            "requisiti": requisiti(testo), "condizioni": condizioni(testo, o.get("contratto"), o.get("modo"))}
