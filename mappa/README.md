# Mappa delle aziende di Parigi

Dal generale al particolare: tutte le aziende attive in Île-de-France, poi quelle con
annunci leggibili, poi i ruoli adatti. Da qui escono le aziende promettenti della mail giornaliera.

- `universo_sirene.py`: conteggi ed elenco dal registro SIRENE (INSEE, data.gouv.fr,
  Licence Ouverte 2.0). Workflow `mappa-sirene.yml`, risultato sul ramo `dati-sirene`.
- `leggi_bacheche.py`: legge le bacheche pubbliche e tiene gli annunci a Parigi/IDF.
  Workflow `mappa-bacheche.yml`, risultato sul ramo `dati-bacheche`.
- `crea_excel.py`: Excel a 10 fogli, ID stabili (`id_aziende.csv.gz`) e `dati/promettenti.json`.
  I criteri di "promettente" e "startup" sono scritti in testa e nelle funzioni omonime.
- `elenchi_startup.py`: Station F, Y Combinator, fondi (workflow `mappa-startup.yml`, ramo
  `dati-startup`); French Tech 2026 in `startup_frenchtech.csv`.
- `bacheche.csv`: elenco delle bacheche (portale, slug). Origini:
  - `storesignal`: [storesignalhq/ats-job-boards](https://github.com/storesignalhq/ats-job-boards), CC BY 4.0
  - `job-board-aggregator`: [Riley-Dorrington/job-board-aggregator](https://github.com/Riley-Dorrington/job-board-aggregator), MIT
  - `paris-jobs` e `lista:<id>`: repository Paris Jobs e lista Aziende Target.

Calendario: bacheche ogni domenica, registro il 4 del mese, startup il 5. Workable e Personio
bloccano dopo alcune centinaia di letture: si rispetta il blocco e si riprende al giro dopo.
Per togliere un'azienda dalla mail: una riga in `dati/promettenti_tolte.txt`.
