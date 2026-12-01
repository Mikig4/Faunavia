# Riconoscere il secondo uccello da una registrazione telefonica

**La testa riaddestrata riconosce le stesse 8 seconde specie su 19 di BirdNET nella finestra annotata e riduce i falsi allarmi da 96 a 95 in 67,06 minuti.** Il solo cambiamento sui negativi è un colombaccio suggerito erroneamente fra 5 e 10 s. Su questi dati terrei BirdNET come riferimento per il riconoscimento generale. Il replay ha verificato 736 registrazioni e tre configurazioni. [Risultati completi](onset_results.json) · [Esito per registrazione ed errori cronometrati](ingressi-per-file.json) · [Predizioni congelate](onset_predictions.jsonl.gz)

## Confronto sui telefoni esclusi dallo sviluppo

| Misura a soglia 0,25 | BirdNET+ 3.0 | Testa selezionata in calibrazione | Tutte le correzioni |
|---|---:|---:|---:|
| Seconda specie nella finestra naturale annotata | 8/19 | 8/19 | 8/19 |
| Di cui casi con ordine dei richiami documentato | 5/13 | 5/13 | 5/13 |
| Di cui ingressi esplicitamente descritti dal recordista | 2/4 | 2/4 | 2/4 |
| Entrambe le specie nei 19 casi naturali, ciascuna nel tratto di riferimento | 5/19 | 5/19 | 5/19 |
| Seconda specie cercata ovunque negli stessi 19 file | 10/19 | 10/19 | 10/19 |
| Specie di sfondo su altri file con etichette a livello di registrazione | 38/67 | 38/67 | 38/67 |
| Seconda specie in miscele con sovrapposizione costruita | 21/96 | 21/96 | 22/96 |
| Falsi eventi su 400 file Warblr con assenza annotata | 96 | 95 | 96 |
| Falsi eventi al minuto | 1,43 | 1,42 | 1,43 |

Il pannello temporale comprende 17 gruppi di recordisti in nove paesi e territori. I sistemi hanno trovato e mancato esattamente gli stessi casi naturali. Il torcicollo a 4 s su iPhone viene riconosciuto nella finestra 0–5 s. Su Samsung A34 la prima marca di *Acanthiza lineata* è a 6 s, ma BirdNET e le teste la propongono solo da 15 a 30 s. Sul Redmi 12 nessuna configurazione suggerisce *Turdus rufopalliatus*, nemmeno allargando la ricerca a tutta la registrazione. [Torcicollo](https://xeno-canto.org/1064651) · [Samsung A34](https://xeno-canto.org/884943) · [Redmi 12](https://xeno-canto.org/1092530)

La differenza appaiata di sensibilità della testa selezionata è 0 punti percentuali, con zero recuperi e zero perdite. Tutti i ricampionamenti dei 17 gruppi riproducono la stessa parità. Sul test Warblr la differenza è **−0,015 falsi/min**, intervallo bootstrap al 95% da **−0,045 a 0,000** per registrazione. Il risparmio è un singolo evento nel clip `18c6f25c-0c8d-479a-9f94`. I riferimenti parziali delle registrazioni positive non permettono di contare con affidabilità ogni specie suggerita erroneamente mentre altri uccelli cantano.

**Il limite per la testa è la copertura dei dati.** Tutti i 19 bersagli sono nel vocabolario di BirdNET. Solo tre casi riguardano specie per cui abbiamo potuto addestrare una correzione, e soltanto la cinciarella ha mantenuto la correzione dopo la calibrazione. Anche in quel caso il richiamo a 4,74 s resta sotto soglia. Una raccolta destinata a migliorare il riconoscimento generale dovrebbe acquisire la stessa specie sullo sfondo da più recordisti e telefoni, con inizio e fine segnati da persone. [Cinciarella](https://xeno-canto.org/795302) · [Copertura per caso](ingressi-per-file.json)

**Sovrapposizione dei versi.** Un file naturale documenta al secondo 16 il richiamo di un rapace insieme allo schiocco del becco di un gufo. Tutte le configurazioni riconoscono il rapace. Tre altri originali hanno riquadri temporalmente sovrapposti ma troppo ampi per stabilire che i richiami si sovrappongano. Mancano esempi naturali con due vocalizzazioni delimitate con precisione sufficiente per stimare quell’esito. Nelle 96 miscele appositamente sovrapposte, la correzione integrale recupera un singolo fiorrancino a 0 dB. La testa selezionata pareggia BirdNET anche a −6 e −12 dB. Le 246 miscele di test usano 17 donatori e le 32 coppie sono collegate attraverso donatori condivisi, quindi manca una base per un intervallo di confidenza fra gruppi indipendenti. [Caso naturale](https://xeno-canto.org/1140509) · [Tempi, coppie e livelli delle miscele](onset_xc_manifest.json)

## Raccolta dati

Il catalogo riunisce **171 registrazioni originali da telefoni in 44 paesi e territori**. Per 104 file sono disponibili tempi annotati da persone. Le **1.101 annotazioni temporali** coprono 128 specie e in 48 originali sono cronometrate almeno due specie. Per gli altri 67 file sono disponibili la specie focale e quella di sfondo a livello di registrazione. Ogni riga del catalogo contiene dispositivo, autore o attribuzione, licenza, impronta dell’audio locale, URL della fonte e lista degli eventi. Un offset assente indica che la fonte documenta solo un punto temporale. Le annotazioni temporali sono trascrizioni delle note dei recordisti o annotazioni pubblicate dai progetti. [Catalogo JSONL](onset_catalogue.jsonl) · [Note sulle fonti internazionali](onset_sources_multispecie.md)

| Raccolta positiva | Impiego |
|---|---|
| 33 nuovi minuti di Sonoma | Registrazioni LG Android con microfono esterno, da sette dispositivi in 18 deployment. Gli inizi sono annotati al secondo. Ciascun dispositivo conserva la sua partizione storica nello sviluppo. [Audio e studio](https://zenodo.org/records/6512218) |
| 113 originali Xeno-canto e CEB | 46 sorgenti hanno annotazioni temporali, con precisione descritta per evento. Gli altri 67 file coprono 63 recordisti e 39 paesi. Da estratti con riquadri sono state costruite anche 45 miscele di train e 246 di test, separate dai risultati naturali. [Provenienza e miscele](onset_xc.md) |
| 25 originali con note cronometrate | I recordisti indicano telefono e tempi nelle schede. Due identificazioni aggiuntive sono state confermate da esperti nel forum. Sette registrazioni di James Ray e una di Alex Lin-Moore sono servite al train. Una registrazione con tempi oltre il termine dell’audio distribuito è stata esclusa dal fit. Sedici originali sono entrati nel test. [Note trascritte](onset_reviewed_marks.json) · [Seconda raccolta](onset_extra_test.json) · [Esempio iPhone SE](https://xeno-canto.org/805325) |

Un esempio italiano colloca il torcicollo a **4 s** su iPhone. Un Redmi 12 in Messico documenta *Turdus rufopalliatus* a **47, 55, 60 e 70 s** e *Catherpes mexicanus* a **53 e 67 s**. Per il confronto primario ciascun file contribuisce una sola volta, alla marca fissata prima dell’inferenza. [iPhone di Stef van Zimmeren](https://xeno-canto.org/1064651) · [Redmi di Iván Gutiérrez](https://xeno-canto.org/1092530)

La fonte successiva più concreta è il catalogo completo di Sonoma. I metadati segnalano **92 minuti candidati in 27 deployment inediti**, con riquadri positivi di due specie che si intersecano. Per verificare i versi sui WAV occorre l’accesso NASA Earthdata. Questi minuti restano fuori dai conteggi. Per Indiana Dunes abbiamo verificato che il rilascio USGS documenta tempi umani di ingresso e fine su Samsung Galaxy S9, ma il download dei dati ha richiesto una verifica interattiva. [Catalogo NASA](https://doi.org/10.3334/ORNLDAAC/2341) · [Indiana Dunes](https://doi.org/10.5066/P1CXDATH)

### Rumori scambiati per uccelli

Sono stati acquisiti tutti i 1.115 originali Warblr con etichetta umana di assenza rimasti dopo l’esclusione di 840 file delle prove precedenti. L’assegnazione precede la ricerca degli errori. Sui 715 clip di sviluppo BirdNET ha prodotto 220 proposte specie-finestra a soglia 0,25, equivalenti a 178 falsi eventi. I 103 eventi nel train provengono da 465 clip. Le 75 confusioni negli altri due split servono a scegliere e verificare la correzione. Il registro conserva specie, intervallo, punteggio e impronta. La categoria del suono che ha provocato ciascun errore è ignota. Gli altri 400 file costituiscono il test negativo cieco. [Registro delle confusioni](onset_noise_confusions.json) · [Annotazioni Warblr/DCASE](https://dcase.community/challenge2018/task-bird-audio-detection)

Separatamente, BirdNET ha generato zero proposte su 48 campioni di parlato iPhone 8 in tre condizioni e una su 36 scene urbane documentate. In quest’ultimo caso ha suggerito *Quiscalus quiscula* su un iPhone SE in una strada di Vienna. L’assenza di uccelli in quei campioni è ignota. [Risultati per tipo di ambiente](onset_noise.md)

## Addestramento e indipendenza

La testa apprende una correzione per specie sui 1.280 valori dell’embedding di BirdNET+ 3.0 FP32. Abbiamo usato 4.339 finestre per allenare, 1.142 per scegliere la correzione e 1.189 per verificarla prima del test. Delle 6.670 finestre complessive, 1.868 sono nuove. Fra le nuove finestre di train, 86 contengono una seconda specie annotata su audio naturale, per 26 specie distinte. I campioni senza una risposta annotata per una specie sono esclusi dalla sua loss. I positivi di telefono, le seconde specie annotate e le confusioni verificate sul train ricevono peso maggiore.

Su 116 specie con esempi sufficienti, 15 hanno superato la selezione conservativa. Le altre mantengono il punteggio nativo. Il confronto include anche la testa che applica integralmente tutte le 116 correzioni. In ogni configurazione il riconoscitore analizza il file completo, su finestre da cinque secondi fissate dall’inizio. Può proporre più specie o nessuna fra **9.788 specie aviarie** alla soglia 0,25. Riceve soltanto il suono. [Protocollo](onset_design.md) · [Decisioni per specie](onset_development.json) · [Pesi e partizioni prima del test](https://github.com/Mikig4/Faunavia/commit/3dabf85)

Gli autori o i dispositivi del test positivo sono esclusi dalle partizioni usate per adattare la testa, inclusi i donatori delle miscele. Su Xeno-canto il recordista è un’approssimazione dell’identità fisica del telefono. Warblr consente di separare registrazioni e contenuti, senza identificativi pubblici del dispositivo. L’indipendenza verificata riguarda il nostro addestramento. Tre dei 19 originali del confronto temporale hanno data di registrazione successiva al termine di acquisizione Xeno-canto dichiarato per BirdNET+ (6 gennaio 2026). Per gli altri non è documentata l’appartenenza al preaddestramento. [Scheda del modello](https://zenodo.org/records/24162518)

## Riproduzione

Il replay ricalcola tutte le metriche e i confronti appaiati dai suggerimenti salvati. L’ambiente Python usa NumPy, SciPy, SoundFile e ONNX Runtime. Nella copia Windows del progetto la prima riga del comando seguente abilita SoundFile già disponibile localmente. I WAV e i FLAC sono nella cache `%TEMP%/faunavia-onset-v3`. I manifesti conservano gli URL, le licenze individuali, le impronte e, per i dataset distribuiti in archivi, i riferimenti ai membri. Per i FLAC CEB si usa l’archivio indicato nel manifesto Xeno-canto/CEB. [Istruzioni per gli originali e le miscele](onset_xc.md) · [Preparazione dei negativi](onset_noise.md) · [Manifesto delle partizioni](onset_panel.json)

Lo ZIP locale verificato `%LOCALAPPDATA%/Faunavia/datasets/registrazioni-telefono-v3.zip` conserva **1.577 file audio** (171 originali positivi, 1.115 negativi e 291 miscele), annotazioni, partizioni e attribuzioni. Occupa 1.335.909.435 byte. Il suo SHA-256 è `14c77638546dbff17eb4a0d63d203cde69c21c27fde7fd6064d64e35ed0239b1`. I dati audio conservano le licenze delle singole fonti. [Programma di verifica e confezionamento](pack_phone_dataset.py)

```powershell
$env:PYTHONPATH = "verification-work/pilot-soundfile;$env:PYTHONPATH"
python -B research/bird-audio/onset_evaluate.py replay
```

Il fit usa lo sviluppo consolidato della [prova precedente](TEST-TESTA-DATI-ESTESI.md). In una copia di lavoro separata, con le cache di sviluppo presenti, questi comandi ricostruiscono i due blocchi da note umane e riaddestrano la testa. Gli estrattori `onset_sources_sonoma.py features`, `onset_xc_features.py` e `onset_noise.py extract` generano gli altri tre nuovi blocchi.

```powershell
$v3 = Join-Path $env:TEMP 'faunavia-onset-v3'
$models = Join-Path $env:TEMP 'faunavia-bird-eval'
$old = Join-Path $env:TEMP 'faunavia-head-v2/expanded.npz'
python -B research/bird-audio/onset_curate.py features $v3 $models
python -B research/bird-audio/onset_curate.py supplement $v3 $models
python -B research/bird-audio/onset_fit.py $v3 research/bird-audio/onset_panel.json $old "$v3/new-sonoma.npz" "$v3/new-remarks.npz" "$v3/xc/new-xc.npz" "$v3/new-noise.npz" "$v3/new-supplemental-marks.npz"
```

Per analizzare un audio nuovo, il comando seguente accetta un file leggibile da libsndfile e restituisce per ogni specie gli intervalli contigui di finestre sopra soglia. La risoluzione dell’uscita è cinque secondi. Il modello ufficiale e il CSV delle classi vanno in `%TEMP%/faunavia-bird-eval`, oppure nella cartella passata con `--models`. Aggiungere `--system guarded` per provare la testa sperimentale. Sul campione di sviluppo XC805325 il comando individua *Colinus virginianus* nella finestra 35–40 s, che contiene la marca umana a 36 s. [Programma](recognize_phone.py) · [File di esempio](https://xeno-canto.org/805325)

```powershell
python -B research/bird-audio/recognize_phone.py registrazione.wav
```
