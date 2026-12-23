# Mappa delle aziende di Parigi

Dal generale al particolare: tutte le aziende attive in Île-de-France, poi quelle con
annunci leggibili, poi i ruoli adatti. Non tocca la mail giornaliera.

- `universo_sirene.py`: conteggi ed elenco dal registro SIRENE (INSEE, data.gouv.fr,
  Licence Ouverte 2.0). Workflow `mappa-sirene.yml`, risultato sul ramo `dati-sirene`.
- `leggi_bacheche.py`: legge le bacheche pubbliche e tiene gli annunci a Parigi/IDF.
  Workflow `mappa-bacheche.yml`, risultato sul ramo `dati-bacheche`.
- `bacheche.csv`: elenco delle bacheche (portale, slug). Origini:
  - `storesignal`: [storesignalhq/ats-job-boards](https://github.com/storesignalhq/ats-job-boards), CC BY 4.0
  - `job-board-aggregator`: [Riley-Dorrington/job-board-aggregator](https://github.com/Riley-Dorrington/job-board-aggregator), MIT
  - `paris-jobs` e `lista:<id>`: repository Paris Jobs e lista Aziende Target.
