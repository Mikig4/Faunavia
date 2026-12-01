# Registrazioni di uccelli da telefono

La raccolta serve a riconoscere una seconda specie che vocalizza in presenza di altri uccelli o di rumore. Gli originali risiedono in `%LOCALAPPDATA%/Faunavia/datasets/uccelli-10k`. I manifesti conservano gli identificativi, gli autori, la licenza del singolo audio e le impronte dei file. Il riconoscimento automatico di BirdNET non costituisce un riferimento per le etichette.

## Registrazioni telefoniche

Il terzo controllo comprende **10.555 registrazioni originali distinte** con 2.900 nomi scientifici. Sono documentati **5.639 originali da telefono**, di cui **2.730 con almeno due specie nominate**. Su 111 telefoni sono disponibili riferimenti temporali e in 32 il recordista indica quando si sente una specie diversa da quella focale. Fra tutte le sorgenti, 4.042 originali sono multispecie e 890 contengono due intervalli annotati che si sovrappongono per almeno 0,1 s. [Riepilogo verificato](corpus10k_inventory.json)

In 509 originali la seconda specie annotata entra mentre la prima sta vocalizzando, senza intervalli di identità sconosciuta annotati prima dell'ingresso. Un originale di questo gruppo ha il telefono documentato. Nella versione CEB di XC795995, lo scricciolo (*Troglodytes troglodytes*) entra a **5,07 s** durante il canto del beccafico (*Sylvia borin*), con 0,34 s di intersezione dei due riquadri. I tempi si riferiscono al file CEB distribuito. [Tavola degli ingressi](corpus10k_entries.csv.gz) · [Scheda del recordista](https://xeno-canto.org/795995)

I CSV compressi possono essere consultati anche senza scaricare l'audio. [Catalogo per registrazione](corpus10k_inventory.csv.gz) · [Annotazioni con tempi](corpus10k_events.csv.gz) · [Ingressi ordinati](corpus10k_entries.csv.gz)

Il lotto principale Xeno-canto incluso nel conteggio comprende 4.907 registrazioni uniche, 2.460 specie focali e 705 recordisti in 119 paesi. In 2.543 file è indicato almeno un altro uccello. Il lotto include 60 indicazioni temporali dalle note di 32 registrazioni. [Manifesto dei telefoni Xeno-canto](corpus10k_recordings.jsonl.gz) · [Verifica su audio decodificato](corpus10k_audit.json)

Il catalogo Naturalis degli uccelli contiene 23.589 potenziali registrazioni con una specie identificata e una dichiarazione di acquisizione su telefono. La prova del dispositivo viene dal campo dell'attrezzatura o da una frase del recordista. L'incrocio con la versione del 22 giugno 2026 del mirror Earth Species Project restituisce 17.890 identificativi. Di questi, 15.913 superano i controlli preliminari, e per 5.074 il recordista segnala una seconda specie di uccello. Il piano include anche gli originali con clausola ND, contrassegnati nel catalogo. Il nome di una famiglia di telefoni permette di confrontare apparecchi diversi quando i recordisti o i dispositivi sono identificabili. [Cataloghi e fonti Naturalis](corpus10k_xc_sources.md) · [Implementazione del mirror ESP](https://github.com/earthspecies/alp-data/blob/main/alp_data/datasets/xeno_canto.py)

Le note temporali conservano la frase dell'autore, la lingua, la specie, il secondo e il tipo di evidenza. «Udibile a 11 secondi» individua un punto del richiamo. Un primo ingresso richiede una descrizione esplicita dell'inizio. Per misurare la sovrapposizione di due versi usiamo intervalli riferiti allo stesso audio. Nelle note di 97 candidati abbiamo verificato 197 segnalazioni temporali, di cui 8 primi ingressi. I candidati con annotazioni e audio disponibile entrano nel catalogo verificato. [Punti e primi ingressi](corpus10k_xc_note_times.json)

L'elenco completo degli oggetti del mirror ha permesso di trovare 1.875 originali telefonici ulteriori, fra cui 468 con una specie di sfondo e 957 registrati oltre il 6 gennaio 2026. Il piano principale arriva così a 17.788 candidati con un oggetto rintracciabile. Un secondo esame dell'attrezzatura dichiarata ha individuato altri 300 originali in una lista disgiunta. Gli originali entrano nei totali verificati dopo il trasferimento, la decodifica e il controllo dei duplicati. [Ricerca sugli oggetti ESP](corpus10k_esp_recovery.py) · [Dichiarazioni sull'attrezzatura](corpus10k_xc_hardware_summary.json)

| Lotto supplementare già verificato | Audio | Riferimenti disponibili |
|---|---:|---|
| iNaturalist e Uganda | 54 | Specie focale, 47 con telefono esplicito e 7 in cui è dichiarata la sola app di cattura |
| Xeno-canto, recupero mirato su telefono | 23 | 35 punti dalle note e 59 riquadri su 5 file, con controllo dei tempi sulla traccia originale |
| Xeno-canto Soundscapes su telefono | 24 | Specie segnalate nel file, due istanti di udibilità |
| WABAD, El Silencio e Australian Acoustic Observatory | 174 | 5.783 intervalli, 143 registrazioni con due specie annotate in sovrapposizione per almeno 0,1 s |
| CEB, registrazioni focali | 648 | 5.046 intervalli validi, 502 file multispecie e 401 con intervalli sovrapposti per almeno 0,1 s |

I file iNaturalist, Uganda, Soundscapes, WABAD, El Silencio e A2O sono in `supplementi.zip`, con manifesti all'interno. I 23 recuperi mirati sono in `telefoni-temporizzati`. Il lotto CEB si trova in `ambientali/ceb.zip`. Negli estratti A2O conserviamo il legame con la registrazione madre. In CEB i tempi si riferiscono al FLAC distribuito. Le 648 registrazioni CEB hanno ognuna un ID XC diverso e superano il confronto con l'inventario storico del progetto. [iNaturalist e Uganda](corpus10k_apps.md) · [Telefoni con riferimenti temporali](corpus10k_direct.jsonl.gz) · [Soundscapes telefonici](corpus10k_scapes.md) · [Registrazioni ambientali](corpus10k_strong.md) · [Inventario CEB](corpus10k_ceb.jsonl.gz) · [Edizione CEB](https://zenodo.org/records/21821133)

## Dove trovare la seconda specie

Nella cartella locale, `catalogo-generale.csv` collega ciascun file alla registrazione originale, alle specie pubblicate, al dispositivo documentato, all'autore, alla licenza e all'impronta SHA-256. Due edizioni della stessa registrazione conservano ciascuna il proprio file e possono avere tempi diversi. `original_group` consente di tenerle nella stessa partizione quando si addestra o si valuta un modello.

`annotazioni-temporali.csv` riporta la specie, la fonte e il tempo sulla relativa edizione audio. Include intervalli annotati, istanti indicati dal recordista e inizi espliciti. Conserva anche le annotazioni incerte e le voci udibili che l'autore lascia senza nome. Per esempio, a Tartu un recordista colloca l'ingresso di un fringuello durante il quinto secondo, preceduto da rumore di registrazione. Il catalogo conserva l'intervallo di incertezza fra 4 e 5 s. Su un altro audio la recordista indica due passaggi di tordo sassello a 13–14 e 18–19 s. La raccolta di Tartu identifica l'app del progetto, mentre il campo del telefono richiede una prova del dispositivo per il singolo file. [Fringuello](https://app.plutof.ut.ee/filerepository/view/2678874) · [Tordo sassello](https://app.plutof.ut.ee/filerepository/view/1503390) · [My Naturesounds](https://www.gbif.org/dataset/cb6e66f1-3056-404d-a341-bb856762c57c)

`ingressi-annotati.csv` contiene una riga per ciascuna edizione con un ordine univoco fra le prime due specie negli intervalli annotati. Riporta quando compare la seconda e per quanti secondi il primo richiamo prosegue al suo ingresso. Il campo `unresolved_intervals_before_or_at_entry` indica quante annotazioni con identità sconosciuta iniziano prima o al medesimo istante. Due punti riportati nella stessa finestra o un tag di sfondo da soli lasciano incerta la simultaneità. Nelle raccolte annotate solo parzialmente, una specie potrebbe essersi già fatta sentire in un tratto privo di annotazioni.

Per una verifica su telefoni nuovi si possono raggruppare le riprese per recordista o per dispositivo identificato. Per i dati pubblici di BirdNET+ 3.0 la data dichiarata di raccolta arriva al 6 gennaio 2026 per Xeno-canto e al 12 gennaio per iNaturalist. Il catalogo distingue gli audio registrati oltre la rispettiva data da quelli registrati dopo la pubblicazione dei pesi del 13 novembre 2026. Per molti originali più vecchi resta sconosciuta l'appartenenza al preaddestramento. [Scheda di BirdNET+ 3.0](https://zenodo.org/records/24162518)

Nel terzo controllo 227 originali telefonici risultano successivi alla data della rispettiva sorgente e quattro anche alla pubblicazione dei pesi. I quattro provengono da osservazioni iNaturalist con audio come unico tipo di prova allegata. Il catalogo conserva il numero di allegati e le eventuali dichiarazioni di assistenza di un'app nell'identificazione. [Raccolta iNaturalist](corpus10k_inat.md)

## Rumori che generano falsi suggerimenti

Per 21 originali telefonici nel terzo controllo il recordista segnala un rumore riconoscibile insieme agli uccelli. Si possono selezionare con la colonna `recordist_reported_noises`. L'indice esteso riporta 84 etichette su 77 telefoni candidati, ciascuna con la frase originale e l'eventuale filtro dichiarato. Le categorie valgono per la registrazione intera. [Note del recordista sul rumore](corpus10k_xc_noise_annotations.csv)

I 5.754 nuovi WAV di Freefield1010 con assenza di uccelli annotata da persone coprono 959 minuti. Alla soglia 0,25 BirdNET+ 3.0 produce 240 falsi eventi in 213 file, pari a 0,250 eventi al minuto. Fra i suggerimenti più frequenti ci sono passero domestico (17), colibrì di Elena (14) e merlo (11). I dati comprendono ambienti e dispositivi diversi. Il catalogo dei negativi conserva anche i 5.541 file in cui il modello resta sotto soglia, così si può misurare il tasso su tutta l'esposizione. Per Warblr, tutti i 1.955 negativi di sviluppo risultavano già nei manifesti precedenti del progetto. [Audio e risultati Freefield1010](corpus10k_noise_freefield.md) · [Punteggi per file](corpus10k_noise_freefield_scores.jsonl.gz) · [Compito DCASE](https://dcase.community/challenge2018/task-bird-audio-detection)

## Recupero e verifica

Gli script richiedono Python 3.11 o successivo, NumPy, SoundFile, Requests e, per il secondo tentativo di decodifica, FFmpeg o `imageio-ffmpeg`. Dalla radice del progetto, i comandi seguenti usano il catalogo di acquisizione nella cartella dati. Per rigenerarlo servono l'[archivio Naturalis](https://api.biodiversitydata.nl/v2/specimen/dwca/getDataSet/wildlife-sounds-birds) e l'[indice ESP](https://storage.googleapis.com/esp-data-274503/xeno-canto/v0.1.0/raw/all_20260622_v1.csv?generation=1783102772636112) nella sottocartella `fonti`.

```powershell
$dati = Join-Path $env:LOCALAPPDATA 'Faunavia/datasets/uccelli-10k'
$fonti = Join-Path $dati 'fonti'
$codice = 'research/bird-audio'
$piano = Join-Path $fonti 'telefoni-con-recupero.jsonl.gz'
$naturalis = Join-Path $fonti 'naturalis.dwca.zip'
python -B "$codice/corpus10k_audio.py" plan --root $dati --archive $naturalis --index (Join-Path $fonti 'esp-all-20260622.csv') --plan $piano --catalogues "$codice/corpus10k_xc_catalogue.jsonl.gz" "$codice/corpus10k_xc_remarks.jsonl.gz" "$codice/corpus10k_xc_device_extra.jsonl.gz"
python -B "$codice/corpus10k_audio.py" collect --root $dati --plan $piano --all --interleave --target 10000 --workers 32
python -B "$codice/corpus10k_audio.py" audit --root $dati --archive $naturalis --plan $piano --target 10000 --from-receipts
```

Il download conserva una ricevuta per ogni file completato. Una ripresa riutilizza le ricevute corrispondenti all'oggetto e alla dimensione attesi. La verifica finale rilegge ogni byte, decodifica il flusso audio e controlla durata e duplicati del segnale PCM. Il CSV finale contiene percorso, specie, dispositivo, recordista, condizioni di riuso e annotazioni temporali. Le specie omesse dalle annotazioni parziali hanno presenza sconosciuta.

Alcuni MP3 dichiarano nell'intestazione più campioni di quelli restituiti dal lettore. L'audit conta i campioni effettivamente letti e, se necessario, ripete la decodifica con FFmpeg. Il riepilogo conserva gli ID per cui la durata o l'impronta PCM iniziali sono state corrette, insieme agli originali esclusi. Le fonti supplementari hanno script di acquisizione dedicati. A lotti acquisiti il comando `python -B research/bird-audio/corpus10k_inventory.py $dati --rehash --complete-pcm` rigenera i tre CSV e li riconcilia per originale, byte e segnale decodificato.
