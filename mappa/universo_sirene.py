"""Universo delle aziende con sede a Parigi e in Île-de-France, dal registro SIRENE (INSEE).

Legge i due file "stock" mensili in formato parquet pubblicati su data.gouv.fr
(licenza aperta) e scrive:
  cubo.csv     conteggi di aziende per zona, forma, settore (NAF), dimensione, età
  totali.json  stabilimenti e aziende attive, controlli di qualità, data dei dati
  aziende.csv.gz  elenco delle persone giuridiche con almeno un dipendente (società civili:
                  almeno 10), oppure nate da meno di 3 anni con dimensione ignota (startup)

Le ditte individuali e le aziende a diffusione parziale compaiono solo nei conteggi:
nell'elenco non entra nessun dato di persone fisiche.

Uso: python universo_sirene.py ETABLISSEMENTS.parquet UNITES_LEGALES.parquet CARTELLA_OUT
"""
import json
import sys
from pathlib import Path

import duckdb

IDF = ("75", "77", "78", "91", "92", "93", "94", "95")

# Codici INSEE delle classi di dipendenti -> classi più larghe usate nella mappa.
# NN/vuoto = nessun dipendente dichiarato oppure dato non ancora disponibile.
CLASSI = {
    "00": "0", "01": "1-9", "02": "1-9", "03": "1-9",
    "11": "10-49", "12": "10-49", "21": "50-249", "22": "50-249", "31": "50-249",
    "32": "250+", "41": "250+", "42": "250+", "51": "250+", "52": "250+", "53": "250+",
}
ORDINE = {"ignota": 0, "0": 1, "1-9": 2, "10-49": 3, "50-249": 4, "250+": 5}


def classe(colonna):
    casi = " ".join(f"WHEN '{k}' THEN {ORDINE[v]}" for k, v in CLASSI.items())
    return f"CASE {colonna} {casi} ELSE 0 END"


def main(file_etab, file_ul, cartella):
    out = Path(cartella)
    out.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("SET memory_limit='10GB'")
    dip = ",".join(f"'{d}'" for d in IDF)

    # Stabilimenti attivi nella regione
    con.execute(f"""
        CREATE TABLE etab AS
        SELECT siren, left(codeCommuneEtablissement, 2) AS dip,
               libelleCommuneEtablissement AS comune,
               coalesce(etablissementSiege, false)::BOOLEAN AS sede,
               {classe('trancheEffectifsEtablissement')} AS dim_loc,
               coalesce(enseigne1Etablissement, denominationUsuelleEtablissement) AS insegna
        FROM read_parquet('{file_etab}')
        WHERE etatAdministratifEtablissement = 'A'
          AND left(codeCommuneEtablissement, 2) IN ({dip})
    """)
    # Una riga per azienda con quello che ha nella regione e a Parigi
    con.execute("""
        CREATE TABLE az AS
        SELECT siren, count(*) AS n_etab, bool_or(dip = '75') AS parigi,
               bool_or(sede) AS sede_idf, bool_or(sede AND dip = '75') AS sede_parigi,
               max(dim_loc) AS loc_idf, coalesce(max(dim_loc) FILTER (dip = '75'), 0) AS loc_parigi,
               arg_max(comune, (dip = '75')::INT * 100 + dim_loc * 10 + sede::INT) AS comune,
               arg_max(insegna, dim_loc) AS insegna
        FROM etab GROUP BY siren
    """)
    con.execute(f"""
        CREATE TABLE u AS
        SELECT a.*, l.siren IS NOT NULL AS trovata,
               l.etatAdministratifUniteLegale AS stato,
               l.statutDiffusionUniteLegale AS diffusione,
               coalesce(l.denominationUniteLegale, l.denominationUsuelle1UniteLegale) AS nome,
               l.sigleUniteLegale AS sigla,
               l.categorieEntreprise AS categoria,
               l.categorieJuridiqueUniteLegale::VARCHAR AS giur,
               l.activitePrincipaleUniteLegale AS naf,
               l.nomenclatureActivitePrincipaleUniteLegale AS nomenclatura,
               l.anneeEffectifsUniteLegale::VARCHAR AS anno_dip,
               {classe('l.trancheEffectifsUniteLegale')} AS dim,
               try_cast(l.dateCreationUniteLegale AS DATE) AS creata,
               CASE left(l.categorieJuridiqueUniteLegale::VARCHAR, 1)
                    WHEN '1' THEN 'ditta individuale' WHEN '7' THEN 'ente pubblico'
                    WHEN '4' THEN 'ente pubblico' WHEN '9' THEN 'associazione'
                    WHEN '5' THEN 'società' WHEN '3' THEN 'società estera'
                    WHEN '6' THEN CASE WHEN left(l.categorieJuridiqueUniteLegale::VARCHAR, 2) = '65'
                                       THEN 'società civile' ELSE 'altra forma' END
                    ELSE 'altra forma' END AS forma
        FROM az a LEFT JOIN read_parquet('{file_ul}') l USING (siren)
    """)
    con.execute("CREATE TABLE att AS SELECT *, creata >= current_date - INTERVAL 3 YEAR AS giovane"
                " FROM u WHERE stato = 'A'")

    uno = lambda q: con.execute(q).fetchone()[0]
    righe = lambda q: [list(r) for r in con.execute(q).fetchall()]
    totali = {
        "data_file": uno("SELECT max(creata)::VARCHAR FROM att WHERE creata <= current_date"),
        "stabilimenti_idf": uno("SELECT count(*) FROM etab"),
        "stabilimenti_parigi": uno("SELECT count(*) FROM etab WHERE dip = '75'"),
        "aziende_idf": uno("SELECT count(*) FROM att"),
        "aziende_parigi": uno("SELECT count(*) FROM att WHERE parigi"),
        "senza_scheda": uno("SELECT count(*) FROM u WHERE NOT trovata"),
        "cessate_con_stabilimento_attivo": uno("SELECT count(*) FROM u WHERE trovata AND stato <> 'A'"),
        "nomenclature": righe("SELECT nomenclatura, count(*) FROM att GROUP BY 1 ORDER BY 2 DESC"),
        "anno_dipendenti": righe("SELECT anno_dip, count(*) FROM att GROUP BY 1 ORDER BY 2 DESC"),
        "diffusione": righe("SELECT diffusione, count(*) FROM att GROUP BY 1"),
        "forme_parigi": righe("SELECT forma, count(*) FROM att WHERE parigi GROUP BY 1 ORDER BY 2 DESC"),
        "forme_idf": righe("SELECT forma, count(*) FROM att GROUP BY 1 ORDER BY 2 DESC"),
    }
    (out / "totali.json").write_text(json.dumps(totali, ensure_ascii=False, indent=1))
    print(json.dumps(totali, ensure_ascii=False, indent=1))

    # dim = dipendenti dell'azienda in Francia, loc = stabilimento più grande nella zona.
    # NAF a 5 caratteri: i settori si raggruppano dopo, senza rileggere i file.
    con.execute(f"""COPY (
        SELECT 'parigi' AS zona, forma, naf, dim, loc_parigi AS loc, giovane, sede_parigi AS sede,
               count(*) AS n FROM att WHERE parigi GROUP BY ALL
        UNION ALL
        SELECT 'idf', forma, naf, dim, loc_idf, giovane, sede_idf, count(*) FROM att GROUP BY ALL
    ) TO '{out}/cubo.csv' (HEADER)""")
    con.execute(f"""COPY (
        SELECT siren, nome, sigla, insegna, forma, naf, dim, loc_idf, loc_parigi, parigi,
               sede_idf, n_etab, comune, categoria, creata
        FROM att
        WHERE forma <> 'ditta individuale' AND diffusione = 'O' AND nome IS NOT NULL
          AND (dim >= 3 OR (forma <> 'società civile' AND dim >= 1) OR (dim = 0 AND giovane AND forma = 'società'))
        ORDER BY siren
    ) TO '{out}/aziende.csv.gz' (HEADER, COMPRESSION gzip)""")
    for f in sorted(out.iterdir()):
        print(f.name, f.stat().st_size)


if __name__ == "__main__":
    main(*sys.argv[1:4])
