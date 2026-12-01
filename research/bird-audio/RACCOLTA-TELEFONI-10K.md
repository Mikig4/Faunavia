# Registrazioni di uccelli da telefono

La raccolta serve a riconoscere una seconda specie che vocalizza in presenza di altri uccelli o di rumore. Gli originali risiedono in `%LOCALAPPDATA%/Faunavia/datasets/uccelli-10k`. I manifesti conservano gli identificativi, gli autori, la licenza del singolo audio e le impronte dei file. Il riconoscimento automatico di BirdNET non costituisce un riferimento per le etichette.

## Registrazioni telefoniche

Il catalogo Naturalis degli uccelli contiene 23.589 potenziali registrazioni con una specie identificata e una dichiarazione di acquisizione su telefono. La prova del dispositivo viene dal campo dell'attrezzatura o da una frase del recordista. L'incrocio con la versione del 22 giugno 2026 del mirror Earth Species Project restituisce 17.890 identificativi. Di questi, 15.900 superano i controlli preliminari, e per 5.067 il recordista segnala una seconda specie di uccello. Il piano include anche gli originali con clausola ND, contrassegnati nel catalogo. Il nome di una famiglia di telefoni permette di confrontare apparecchi diversi quando i recordisti o i dispositivi sono identificabili. [Cataloghi e fonti Naturalis](corpus10k_xc_sources.md) · [Implementazione del mirror ESP](https://github.com/earthspecies/alp-data/blob/main/alp_data/datasets/xeno_canto.py)

Le note temporali conservano la frase dell'autore, la lingua, la specie, il secondo e il tipo di evidenza. «Udibile a 11 secondi» individua un punto del richiamo. Un primo ingresso richiede una descrizione esplicita dell'inizio. Per misurare la sovrapposizione di due versi usiamo intervalli riferiti allo stesso audio. Nelle note di 97 candidati abbiamo verificato 197 segnalazioni temporali, di cui 8 primi ingressi. I candidati con annotazioni e audio disponibile entrano nel catalogo verificato. [Punti e primi ingressi](corpus10k_xc_note_times.json)

| Lotto supplementare già verificato | Audio | Riferimenti disponibili |
|---|---:|---|
| iNaturalist e Uganda | 54 | Specie focale, prova di cattura con telefono, note originali quando presenti |
| Xeno-canto Soundscapes su telefono | 24 | Specie segnalate nel file, due istanti di udibilità |
| WABAD, El Silencio e Australian Acoustic Observatory | 174 | 5.783 intervalli, 143 registrazioni con due specie annotate in sovrapposizione per almeno 0,1 s |
| CEB, registrazioni focali | 648 | 5.046 intervalli validi, 502 file multispecie e 401 con intervalli sovrapposti per almeno 0,1 s |

I primi tre lotti sono in `supplementi.zip`, con manifesti all'interno. Il quarto si trova in `ambientali/ceb.zip`. Negli estratti A2O conserviamo il legame con la registrazione madre. In CEB i tempi si riferiscono al FLAC distribuito. Le 648 registrazioni CEB hanno ognuna un ID XC diverso e superano il confronto con l'inventario storico del progetto. [iNaturalist e Uganda](corpus10k_apps.md) · [Soundscapes telefonici](corpus10k_scapes.md) · [Registrazioni ambientali](corpus10k_strong.md) · [Inventario CEB](corpus10k_ceb.jsonl.gz) · [Edizione CEB](https://zenodo.org/records/21821133)

## Recupero e verifica

Gli script richiedono Python 3.11 o successivo, NumPy, SoundFile, Requests e, per il secondo tentativo di decodifica, FFmpeg o `imageio-ffmpeg`. Dalla radice del progetto, i comandi seguenti usano il catalogo di acquisizione nella cartella dati. Per rigenerarlo servono l'[archivio Naturalis](https://api.biodiversitydata.nl/v2/specimen/dwca/getDataSet/wildlife-sounds-birds) e l'[indice ESP](https://storage.googleapis.com/esp-data-274503/xeno-canto/v0.1.0/raw/all_20260622_v1.csv?generation=1783102772636112) nella sottocartella `fonti`.

```powershell
$dati = Join-Path $env:LOCALAPPDATA 'Faunavia/datasets/uccelli-10k'
$fonti = Join-Path $dati 'fonti'
$codice = 'research/bird-audio'
$piano = Join-Path $fonti 'telefoni.jsonl.gz'
$naturalis = Join-Path $fonti 'naturalis.dwca.zip'
python -B "$codice/corpus10k_audio.py" plan --root $dati --archive $naturalis --index (Join-Path $fonti 'esp-all-20260622.csv') --plan $piano --catalogues "$codice/corpus10k_xc_catalogue.jsonl.gz" "$codice/corpus10k_xc_remarks.jsonl.gz" "$codice/corpus10k_xc_device_extra.jsonl.gz"
python -B "$codice/corpus10k_audio.py" collect --root $dati --plan $piano --all --target 10000 --workers 32
python -B "$codice/corpus10k_audio.py" audit --root $dati --archive $naturalis --plan $piano --target 10000
```

Il download conserva una ricevuta per ogni file completato. Una ripresa riutilizza le ricevute corrispondenti all'oggetto e alla dimensione attesi. La verifica finale rilegge ogni byte, decodifica il flusso audio e controlla durata e duplicati del segnale PCM. Il CSV finale contiene percorso, specie, dispositivo, recordista, condizioni di riuso e annotazioni temporali. Le specie omesse dalle annotazioni parziali hanno presenza sconosciuta.
