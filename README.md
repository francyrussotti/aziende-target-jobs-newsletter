# Aziende Target — Jobs Newsletter

Mail **giornaliera** con le offerte nuove per lavorare a **Parigi / Île-de-France**
(`giornaliera.py`), da due bacini: le aziende della lista "Aziende Target Europa" e le altre
aziende di Parigi lette con il codice di `francyrussotti-paris`. Per ogni annuncio: lingua
richiesta (citata dal testo), perché sì, punto debole. Fuori: stage, senior, francese
obbligatorio. Altre città solo se il match è pieno, segnate come ripiego.

Le regole sul titolo stanno solo in `config.yaml` di `jobs-aggregator`. Gira su GitHub Actions
(`newsletter.yml`), una mail al giorno anche quando non c'è nulla di nuovo.

Anteprima senza invio: Actions → "👀 Anteprima mail giornaliera".

## Configurazione

Secret del repository (Settings → Secrets and variables → Actions):

- `GMAIL_MITTENTE`: indirizzo Gmail che invia
- `GMAIL_PASSWORD`: App Password di Gmail
- `EMAIL_DESTINATARIO`: uno o più indirizzi (separati da virgola), in CCN
- `APIFY_TOKEN` (facoltativo): chiave Apify per leggere gli annunci LinkedIn delle ultime 24 ore,
  al massimo 15 al giorno e 0,04 $ a lettura (`linkedin.py`). Senza, la fonte è saltata

## Primo avvio

1. Actions → "🔎 Cerca fonti" → Run workflow (cerca un portale di selezione per ogni azienda).
2. Actions → "🎯 Newsletter Aziende Target" → Run workflow.

Alla prima lettura di una fonte si mostrano solo le offerte degli ultimi 30 giorni;
quelle senza data diventano lo stato iniziale e da lì in poi si segnalano solo le nuove.

## File

| File | Cosa contiene |
|---|---|
| `dati/aziende.json` | La lista (1040 aziende). Si aggiorna con `python importa_aziende.py --html page.html` (pagina generata da `build_page.py` o salvata dall'artifact). |
| `dati/fonti_manuali.json` | Fonti scritte a mano: vincono su quelle automatiche. Lista vuota = nessuna fonte (es. stesso portale di un'altra voce dello stesso gruppo). |
| `dati/fonti.json` | Fonti trovate da `scopri_fonti.py` (ogni lunedì): portali e pagine carriere linkati dal sito ufficiale dell'azienda, o portali con lo stesso nome e annunci nei paesi dell'azienda. I casi dubbi finiscono in `da_verificare` e non si usano. |
| `dati/siti.json` | Sito ufficiale di ogni azienda, dai dati CORDIS (`python siti.py`). |
| `dati/seen.json` | Offerte già proposte (`proposte`) e storico delle letture (si dimenticano dopo 90 giorni senza vederle). |

## Fonti supportate

Lever, Greenhouse, Workable, SmartRecruiters, Ashby, Recruitee (API pubbliche),
Personio (XML), Workday (siti `myworkdayjobs.com`), Welcome to the Jungle
(pagina azienda) e una pagina "carriere" qualunque (`pagina`: segnala i link nuovi).

Per controllare cosa legge ogni fonte senza mandare email: Actions → "🧪 Prova fonti".

Esempio di fonte manuale:

```json
"euroquality": [{"tipo": "pagina", "url": "https://www.esempio.fr/carrieres", "nota": "verificata il ..."}]
```

## Test

```
git clone https://github.com/francyrussotti/jobs-aggregator   # serve il filtro
python -m unittest -v test_newsletter test_giornaliera
```
