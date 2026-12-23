#!/usr/bin/env python3
"""
Scoperta di aziende target da CORDIS (dati aperti Horizon Europe).

Uso:
    python3 cordis_discovery.py --workdir ./cordis_data --out candidati.csv
"""
import argparse
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

URL = "https://cordis.europa.eu/data/cordis-HORIZONprojects-csv.zip"

# Pesi (devono coincidere con il foglio "Parametri")
FIT_MIN_A = 3  # fit minimo per la classe A (stesso valore del foglio "Parametri")
PESI = {"fit": 30, "settore": 25, "geo": 20, "tipologia": 15, "dimensione": 5, "segnali": 5}

RE_ENERGIA = re.compile(
    r"\b(energy|energies|solar|photovolt|wind|hydrogen|battery|batteries|grid|renewable|geotherm|"
    r"nuclear|storage|biofuel|heat pump|electrification|decarboni[sz]ation|smart grid|offshore)\b", re.I)
RE_SPAZIO = re.compile(
    r"\b(space|satellite|satellites|earth observation|launcher|copernicus|galileo|egnos|orbit|"
    r"geospatial|new space)\b", re.I)
RE_AFFINI = re.compile(
    r"\b(mobility|automotive|aviation|aerospace|defen[cs]e|dual[- ]use|climate|net[- ]zero|circular economy|"
    r"agrifood|agri-food|deep ?tech|semiconductor|clean ?tech|sustainab)\w*", re.I)
RE_ADVISORY_NOME = re.compile(
    r"(consult|advis|innovation|partners|strategy|strategic|services|network|project office|euro|research and project)",
    re.I)
RE_SUFFISSI = re.compile(
    r"\b(S\.?R\.?L\.?|S\.?P\.?A\.?|GMBH|G\.?M\.?B\.?H\.?|SAS|SA|SL|S\.?L\.?|SARL|BV|B\.?V\.?|AB|AS|LDA|UNIPESSOAL|"
    r"LIMITED|LTD|PC|OY|NV|N\.?V\.?|ASBL|EESV|SRO|AE|EOOD|IKE|APS|AG|KG|CO|UG|SPOL|S\.?R\.?O\.?|AB|UAB|SIA)\b\.?",
    re.I)
RE_ADV_TESTO = re.compile(
    r"(exploitation|dissemination|business model|market analysis|market study|roadmap|policy recommendation|"
    r"funding opportunit|innovation management|stakeholder|technology transfer|go-to-market|commerciali[sz]ation|"
    r"techno-economic|impact assessment|investor|scale-?up)", re.I)
RE_OPENINN = re.compile(
    r"(hackathon|open innovation|innovation challenge|challenge[- ]based|accelerator|acceleration programme|"
    r"startup call|start-up call|open call|cascade funding|matchmaking|scouting|prize)", re.I)
RE_NOME_FORTE = re.compile(r"(consult|advis|beratung|conseil|consulting)", re.I)
RE_ESCLUDI = re.compile(
    r"(universit|hospital|klinik|hochschule|politecnico|polytechn|school|college|migros|ospedal|"
    r"instituto|institut )", re.I)
PAESI_FRANCOFONI = {"FR", "BE", "CH", "LU"}  # rischio lingua: da verificare a mano
PAESI_EUROPA = {
    "AT","BE","BG","HR","CY","CZ","DK","EE","FI","FR","DE","EL","GR","HU","IE","IT","LV","LT","LU","MT","NL",
    "PL","PT","RO","SK","SI","ES","SE","NO","IS","LI","UK","GB","CH","RS","ME","MK","AL","BA","XK","MD","UA"}
RIFERIMENTI = {
    "PNO INNOVATION": "PNO Innovation", "PNO CONSULTANTS": "PNO Innovation", "PNO DIGITAL": "PNO Innovation",
    "BAX INNOVATION": "Bax Innovation", "NOVASPACE": "Novaspace", "HELLO TOMORROW": "Hello Tomorrow",
    "PRICEWATERHOUSECOOPERS": "PwC", "PWC": "PwC", "ERNST AND YOUNG": "EY", "ERNST & YOUNG": "EY",
}


def scarica(workdir: Path) -> Path:
    workdir.mkdir(parents=True, exist_ok=True)
    zpath = workdir / "cordis-HORIZONprojects-csv.zip"
    if not (workdir / "organization.csv").exists():
        if not zpath.exists():
            print("Scarico CORDIS (~37 MB)...", file=sys.stderr)
            urllib.request.urlretrieve(URL, zpath)
        with zipfile.ZipFile(zpath) as z:
            z.extractall(workdir)
    return workdir


def leggi_progetti(path: Path) -> pd.DataFrame:
    """project.csv ha virgolette non escapate nel testo: parsing a mano per record."""
    t = path.read_text(encoding="utf-8")
    hdr, body = t.split("\n", 1)
    cols = [c.strip('"') for c in hdr.split(";")]
    recs = re.split(r'\n(?=\"\d{6,}\";\")', body.strip("\n"))
    rows = []
    for r in recs:
        parts = r.strip()[1:-1].split('";"')
        if len(parts) == len(cols):
            rows.append(parts)
    return pd.DataFrame(rows, columns=cols)


def normalizza(nome: str) -> str:
    n = re.sub(r"[^\w\s&+/-]", " ", str(nome).upper())
    n = RE_SUFFISSI.sub(" ", n)
    n = re.sub(r"\s+", " ", n).strip()
    return n


def tag_progetti(p: pd.DataFrame) -> pd.DataFrame:
    testo = (p["title"].fillna("") + " " + p["keywords"].fillna("") + " " + p["objective"].fillna(""))
    topics = p["topics"].fillna("")
    p["energia"] = topics.str.contains("CL5") | testo.apply(lambda s: bool(RE_ENERGIA.search(s)))
    p["spazio"] = topics.str.contains("SPACE", case=False) | testo.apply(lambda s: bool(RE_SPAZIO.search(s)))
    p["affini"] = testo.apply(lambda s: bool(RE_AFFINI.search(s)))
    p["adv_testo"] = (p["title"].fillna("") + " " + p["objective"].fillna("")).apply(
        lambda t: len(RE_ADV_TESTO.findall(t)) >= 2)
    p["openinn"] = (p["title"].fillna("") + " " + p["objective"].fillna("")).apply(lambda t: len(RE_OPENINN.findall(t)) >= 2)
    p["anno_inizio"] = pd.to_numeric(p["startDate"].str[:4], errors="coerce")
    return p


def scala(x, soglie):
    """Converte un valore in punteggio 0-5 con soglie crescenti [s1..s5]."""
    return sum(x >= s for s in soglie)


def aggrega(o: pd.DataFrame) -> pd.DataFrame:
    o = o[o["activityType"].isin(["PRC", "OTH"]) & o["country"].isin(PAESI_EUROPA)].copy()
    o["brand"] = o["name"].apply(normalizza)
    # Focus geografico: Italia (paese IT) e Parigi/Ile-de-France (NUTS FR10)
    o["is_it"] = o["country"] == "IT"
    o["is_par"] = o["nutsCode"].fillna("").str.startswith("FR10")
    g = o.groupby("brand")
    out = pd.DataFrame({
        "focus_it": g["is_it"].any(),
        "focus_par": g["is_par"].any(),
        "nome_esempio": g["name"].agg(lambda s: s.value_counts().index[0]),
        "paesi": g["country"].agg(lambda s: ",".join(sorted(set(s.dropna())))),
        "tipo": g["activityType"].agg(lambda s: s.value_counts().index[0]),
        "pmi": g["SME"].agg(lambda s: (s == "true").mean() > 0.5),
        "n_progetti": g["projectID"].nunique(),
        "n_csa": g.apply(lambda d: d.loc[d["fundingScheme"] == "HORIZON-CSA", "projectID"].nunique(), include_groups=False),
        "n_coordinatore": g.apply(lambda d: d.loc[d["role"] == "coordinator", "projectID"].nunique(), include_groups=False),
        "n_energia": g.apply(lambda d: d.loc[d["energia"], "projectID"].nunique(), include_groups=False),
        "n_spazio": g.apply(lambda d: d.loc[d["spazio"], "projectID"].nunique(), include_groups=False),
        "n_affini": g.apply(lambda d: d.loc[d["affini"], "projectID"].nunique(), include_groups=False),
        "n_adv_testo": g.apply(lambda d: d.loc[d["adv_testo"], "projectID"].nunique(), include_groups=False),
        "n_openinn": g.apply(lambda d: d.loc[d["openinn"], "projectID"].nunique(), include_groups=False),
        "n_recenti": g.apply(lambda d: d.loc[d["anno_inizio"] >= 2024, "projectID"].nunique(), include_groups=False),
        "ultimo_anno": g["anno_inizio"].max(),
    }).reset_index()
    out["nome_advisory"] = out["nome_esempio"].apply(lambda s: bool(RE_ADVISORY_NOME.search(s)))
    out["nome_forte"] = out["nome_esempio"].apply(lambda s: bool(RE_NOME_FORTE.search(s)))
    out["riferimento"] = out["brand"].apply(
        lambda b: next((v for k, v in RIFERIMENTI.items() if k in b), ""))
    return out


def punteggio(df: pd.DataFrame) -> pd.DataFrame:
    n = df["n_progetti"].clip(lower=1)
    quota = pd.concat([df["n_csa"] / n, df["n_adv_testo"] / n], axis=1).max(axis=1)
    bonus_nome = df["nome_forte"].astype(int) * 2 + (df["nome_advisory"] & ~df["nome_forte"]).astype(int)
    fit = (quota.apply(lambda q: scala(q, [0.1, 0.2, 0.3, 0.45, 0.6])) + bonus_nome + (df["n_openinn"] >= 2).astype(int)).clip(upper=5)  # priorita utente: open innovation / hackathon
    debole = (df["n_csa"] / n < 0.1) & ~df["nome_advisory"]
    fit = fit.where(~debole, fit.clip(upper=2))
    sett_n = df["n_energia"] + df["n_spazio"] + 0.5 * df["n_affini"]
    sett = sett_n.apply(lambda n: scala(n, [1, 3, 6, 10, 20]))
    franc = df["paesi"].apply(lambda s: bool(set(s.split(",")) & PAESI_FRANCOFONI))
    solo_franc = df["paesi"].apply(lambda s: set(s.split(",")) <= PAESI_FRANCOFONI)
    geo = 3 - franc.astype(int) - solo_franc.astype(int)   # 3 / 2 / 1
    # Obiettivo: lavoro a Parigi. Sede a Parigi/IDF: annulla la penalita francofona e +1; Italia: +1
    geo = geo + df["focus_par"].astype(int) * (franc.astype(int) + solo_franc.astype(int) + 1) + (df["focus_it"] & ~df["focus_par"]).astype(int)
    geo = geo.clip(upper=5)
    tip = df.apply(lambda r: 5 if (r["tipo"] == "PRC" and r["n_csa"] >= 3 and r["nome_advisory"])
                   else 4 if (r["tipo"] == "PRC" and r["n_csa"] >= 1)
                   else 2 if r["tipo"] == "OTH" else 3, axis=1)
    dim = (~df["pmi"]).astype(int) * 2 + 2
    segn = df["n_recenti"].apply(lambda n: scala(n, [1, 2, 4, 6, 10]))

    df["s_fit"], df["s_settore"], df["s_geo"] = fit, sett, geo
    df["s_tipologia"], df["s_dimensione"], df["s_segnali"] = tip, dim, segn
    df["punteggio"] = (
        fit / 5 * PESI["fit"] + sett / 5 * PESI["settore"] + geo / 5 * PESI["geo"]
        + tip / 5 * PESI["tipologia"] + dim / 5 * PESI["dimensione"] + segn / 5 * PESI["segnali"]
    ).round(1)
    df["openinn"] = (df["n_openinn"] >= 2) | (df["riferimento"] == "Hello Tomorrow")
    df["rischio_lingua_fr"] = franc
    df["focus"] = df.apply(lambda r: "IT+PAR" if r["focus_it"] and r["focus_par"] else "IT" if r["focus_it"] else "PAR" if r["focus_par"] else "", axis=1)
    df["classe"] = pd.cut(df["punteggio"], [-1, 49.99, 69.99, 101], labels=["C", "B", "A"]).astype(str)
    df.loc[(df["classe"] == "A") & (df["s_fit"] < FIT_MIN_A), "classe"] = "B"
    df["livello"] = df.apply(lambda r: 3 if r["tipo"] == "OTH" else 1 if (r["s_fit"] >= 4 or r["riferimento"]) else 2 if r["s_fit"] == 3 else 3, axis=1)
    return df


def costruisci_descrizioni(o: pd.DataFrame, ev: pd.DataFrame, cand: pd.DataFrame) -> pd.Series:
    """Descrizione sintetica ricavata SOLO dai dati dei progetti UE (non dal sito dell'azienda)."""
    o = o.copy()
    o["brand"] = o["name"].apply(normalizza)
    o = o[o["brand"].isin(set(cand["brand"]))]
    generiche = {"sustainable economy", "social sciences", "business and management", "economics and business"}
    ev = ev[ev["euroSciVocTitle"].notna() & ~ev["euroSciVocTitle"].str.lower().isin(generiche)]
    temi_prog = ev.groupby("projectID")["euroSciVocTitle"].apply(list)
    out = {}
    for brand, d in o.groupby("brand"):
        d = d.drop_duplicates("projectID").copy()
        conteggio = {}
        for pid in d["projectID"]:
            for t in set(temi_prog.get(pid, [])):
                conteggio[t] = conteggio.get(t, 0) + 1
        temi = [t for t, _ in sorted(conteggio.items(), key=lambda x: -x[1])[:4]]
        d["coord"] = (d["role"] == "coordinator").astype(int)
        d["csa"] = (d["fundingScheme"] == "HORIZON-CSA").astype(int)
        d = d.sort_values(["coord", "csa", "anno_inizio"], ascending=False)
        esempi = []
        for r in d.head(3).itertuples():
            titolo = str(r.title).strip().strip('"')
            titolo = titolo if len(titolo) <= 95 else titolo[:92] + "..."
            esempi.append(f"{r.acronym}: {titolo}")
        out[brand] = (temi, esempi)
    righe = []
    for r in cand.itertuples():
        temi, esempi = out.get(r.brand, ([], []))
        tipo = "Impresa privata" if r.tipo == "PRC" else "Ente/associazione"
        ruolo = []
        if r.n_progetti and r.n_csa / r.n_progetti >= 0.3:
            ruolo.append("ruolo ricorrente di coordinamento/supporto (disseminazione, networking, gestione progetti)")
        elif r.n_csa:
            ruolo.append("anche attivita di coordinamento/supporto a progetti")
        if r.n_coordinatore:
            ruolo.append(f"coordinatore in {int(r.n_coordinatore)} progetti")
        parti = [f"{tipo} ({r.paesi}). Presente in {int(r.n_progetti)} progetti Horizon Europe"
                 + (f" (ultimo avvio {int(r.ultimo_anno)})" if pd.notna(r.ultimo_anno) else "")
                 + (": " + "; ".join(ruolo) if ruolo else "") + "."]
        if temi:
            parti.append("Temi ricorrenti: " + ", ".join(temi) + ".")
        if esempi:
            parti.append("Progetti tipo: " + " | ".join(esempi) + ".")
        righe.append(" ".join(parti))
    return pd.Series(righe, index=cand.index)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", default="./cordis_data")
    ap.add_argument("--out", default="candidati_cordis.csv")
    ap.add_argument("--min-progetti", type=int, default=3)
    a = ap.parse_args()

    wd = scarica(Path(a.workdir))
    p = tag_progetti(leggi_progetti(wd / "project.csv"))
    o = pd.read_csv(wd / "organization.csv", sep=";", dtype=str)
    o = o.merge(p[["id", "acronym", "title", "fundingScheme", "energia", "spazio", "affini", "adv_testo", "openinn", "anno_inizio"]],
                left_on="projectID", right_on="id", how="inner")
    agg = aggrega(o)

    ok_profilo = (agg["n_csa"] >= 2) | (agg["nome_advisory"] & (agg["n_csa"] >= 1)) | \
                 (agg["nome_forte"] & (agg["n_adv_testo"] >= 1)) | (agg["n_adv_testo"] >= 3)
    ok_settore = (agg["n_energia"] + agg["n_spazio"] + 0.5 * agg["n_affini"]) >= 2
    ok_nome = ~agg["nome_esempio"].apply(lambda x: bool(RE_ESCLUDI.search(x)))
    in_focus = agg["focus_it"] | agg["focus_par"]
    soglia = in_focus.apply(lambda f: min(a.min_progetti, 2) if f else a.min_progetti)  # focus: soglia ridotta a 2 progetti
    cand = agg[((agg["n_progetti"] >= soglia) & ok_profilo & ok_settore & ok_nome) | (agg["riferimento"] != "")]
    cand = punteggio(cand.copy()).sort_values("punteggio", ascending=False)
    ev = pd.read_csv(wd / "euroSciVoc.csv", sep=";", dtype=str)
    cand["descrizione"] = costruisci_descrizioni(o, ev, cand)
    cand["fonte"] = "CORDIS Horizon Europe (dati aperti)"
    cand["verificato"] = "NO - ipotesi automatica"
    cand.to_csv(a.out, index=False)
    print(f"{len(cand)} candidate -> {a.out}")
    print(cand["classe"].value_counts().to_string())

    for k in ["PNO", "BAX INNOVATION", "NOVASPACE", "PWC", "PRICEWATERHOUSE", "ERNST"]:
        m = agg[agg["brand"].str.contains(k)]
        print(k, "->", [(r.nome_esempio, int(r.n_progetti)) for r in m.itertuples()][:3])


if __name__ == "__main__":
    main()
