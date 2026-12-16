# Richiami sovrapposti nella build 48

## Risultato

Nelle 256 registrazioni naturali di Central European Birds (CEB) già usate per la [build 47](riconoscimento-offline-47.md), l’applicazione della nuova regola sullo stesso modello recupera tre seconde specie in più. Il numero di coppie complete passa da 2 a 6. Il quarto recupero riguarda un caso in cui mancava la prima voce. L’effetto è piccolo e dipende dal punto in cui iniziano i tre secondi di audio.

| Prova su audio naturale | Build 47 | Build 48 |
|---|---:|---:|
| Seconda specie, 133 registrazioni CEB di sviluppo | 30 | 32 |
| Seconda specie, 123 altri originali CEB | 31 | 32 |
| Seconda specie, totale CEB | 61/256 | 64/256 |
| Entrambe le specie, totale CEB | 2/256 | 6/256 |
| Tutti i nomi con intervallo annotato nelle 256 finestre | 171 | 175 |
| Nomi privi di intervallo corrispondente nelle 256 finestre | 16 | 16 |
| Seconda specie su altri 221 originali | 32 | 32 |
| Coppie complete su questi 221 originali | 7 | 7 |
| Specie entrante più tardi su 47 ulteriori originali CEB | 6 | 6 |
| Specie cercata al tempo indicato su 19 registrazioni da telefono | 2 | 2 |

Il confronto principale centra una finestra di tre secondi sull’ingresso annotato della seconda specie, avvicinandola ai bordi se necessario. La seconda specie è quella che inizia a vocalizzare dopo la prima. Il modello può classificarla al primo posto. Per questo la prova controlla separatamente se la coppia è completa.

**Finestre fisse.** In un secondo confronto la finestra comincia a 0, 3, 6 secondi e così via. Si valuta il blocco che contiene l’ingresso annotato, spostando solo il blocco finale incompleto all’ultima finestra intera. Il riconoscimento della seconda specie passa da **54 a 55 su 256** e le coppie complete da 0 a 1. I nomi senza intervallo corrispondente restano 16. Sui 221 originali esterni le seconde specie rimangono 25, le coppie 6 e i nomi senza intervallo 18. Le due modalità riguardano gli stessi file. Nessuna delle due misura l’intera esperienza di ascolto sul telefono.

### Quattro esempi verificabili

| Registrazione e autore | Nuovo suggerimento | Voce già riconosciuta | Sovrapposizione annotata all’ingresso |
|---|---|---|---:|
| [XC426044, Jaume Campderros](https://xeno-canto.org/426044) | Rigogolo | Tortora selvatica | 0,59 s |
| [XC540844, Bertrand Dallet](https://xeno-canto.org/540844) | Tordo sassello | Cesena | 0,33 s |
| [XC738784, David Bradley](https://xeno-canto.org/738784) | Luì piccolo | Corvo imperiale | 0,96 s |
| [XC618920, Domagoj Tomičić](https://xeno-canto.org/618920) | Cincia bigia | Picchio verde | 1,11 s |

Il rigogolo è stato recuperato anche con la finestra fissa. I tempi derivano dalle annotazioni locali di [Central European Birds](https://zenodo.org/records/21821133). Un intervallo può contenere pause. La dicitura **possibile sottofondo** indica una coesistenza nei tre secondi. Le due vocalizzazioni potrebbero anche essersi alternate.

### Rumori, controlli e miscele

| Controllo | Build 47 | Build 48 |
|---|---:|---:|
| Finestre con almeno un falso allarme su 1.195 finestre Warblr | 58 | 58 |
| Nomi proposti su quelle finestre senza uccelli | 58 | 58 |
| Finestre con almeno un falso allarme su 1.000 estratti Freefield1010 | 10 | 10 |
| Nomi proposti su questi estratti senza uccelli | 11 | 11 |
| Specie focale trovata su 1.019 originali | 375 | 375 |
| Nomi diversi da quello focale | 105 | 105 |
| Coppie complete su 1.056 miscele artificiali | 129 | 132 |
| Nomi attesi nelle miscele | 904 | 907 |
| Nomi estranei alle coppie nelle miscele | 34 | 34 |

Una prima variante aggiungeva un nome errato a un suggerimento già errato su Warblr. Il numero di finestre con errori rimaneva 58, i nomi salivano a 59. Per evitare che il conteggio per finestra nascondesse l’errore sono riportate entrambe le misure. La regola finale richiede conferma alla prima divisione di frequenze e rinuncia al nuovo suggerimento se una terza voce compete nelle bande. I falsi allarmi esistenti rimangono.

## Come funziona

Il [controllo Kotlin](../app/src/main/kotlin/it/faunavia/app/field-call-overlap.kt) viene eseguito sul dispositivo in Ascolta, nel mirino e nei video. I file e le etichette di BirdNET 2.4 sono gli stessi della versione precedente. L’app non invia né scarica audio per queste analisi.

1. Sul segnale originale di tre secondi serve una prima specie con punteggio almeno 0,55. La seconda deve essere già presente fra i candidati restituiti, da 0,15 a meno di 0,55, e distanziare l’eventuale terza di almeno 0,08. La soglia ordinaria per una singola voce resta 0,55.
2. Il controllo precedente a 1.400 Hz rimane prioritario per le seconde voci da 0,20 in su. Si conservano la conferma da richiami recenti e le regole sulle finestre indipendenti.
3. Per un risultato ancora incerto e frequenze di campionamento da 12 kHz in su, si può dividere l’audio anche a 4.200 Hz, conservando l’andamento del volume. Le due specie devono guidare bande diverse. Un terzo nome da 0,32 in una delle letture filtrate impedisce questo nuovo recupero.
4. Si accetta il nuovo esito se la prima voce arriva ad almeno 0,85 e la seconda ad almeno 0,55 con un margine di 0,20 sulla rivale nella propria banda. La seconda deve anche comparire sullo stesso lato del filtro a 1.400 Hz con almeno 0,20. In alternativa le due divisioni devono concordare sui vincitori e sul lato di ciascuna voce, con la prima almeno a 0,80, la seconda almeno a 0,20 in entrambi i casi e a 0,32 in almeno uno, con margini di almeno 0,08.
5. Le letture filtrate valgono insieme una sola finestra. I punteggi originali non cambiano. Un fallimento del controllo facoltativo lascia i risultati iniziali. Si eseguono al massimo cinque inferenze, due in più della build 47. Nessun nuovo modello, permesso, archivio di impronte o campo nel passaggio al mirino.

## Dati e limiti

L’esperimento è stato svolto senza rete il 16 dicembre 2026 su dati già disponibili. Il [generatore dei campioni](bird-audio/overlap_panels.py) verifica gli SHA-256 prima della decodifica. Per CEB il primo byte dell’hash inferiore a 128 individua 133 casi di sviluppo. I restanti 123 sono stati aperti per la prima valutazione della variante. Le regole sono state poi rese più restrittive dopo il controllo dei falsi positivi. I risultati finali su questi campioni sono confronti ripetuti. Le registrazioni di sviluppo e di verifica hanno file distinti, ma possono avere autori in comune.

I 221 ulteriori originali provengono dalle altre fonti del [catalogo locale](bird-audio/RACCOLTA-TELEFONI-10K.md), con sovrapposizione annotata, due nomi nel modello, nessun intervallo irrisolto prima o all’ingresso, durata sufficiente e un solo estratto per originale. I 47 ulteriori casi CEB sono file distinti scelti dopo aver fissato la regola finale. Riguardano il primo ingresso di una specie ulteriore, senza inizi concomitanti e con una sola specie precedente che si sovrappone per almeno 100 ms. Le [19 registrazioni telefoniche](bird-audio/TEST-INGRESSI-TELEFONI.md) hanno tempi di riferimento, con informazioni incomplete sulle altre voci.

I controlli Warblr usano 400 file con etichetta di assenza e finestre intere disgiunte. Per [Freefield1010](bird-audio/corpus10k_noise_freefield.md) si usano i primi tre secondi di 1.000 file senza uccelli, ordinati per SHA-256 e tenuti separati dalla messa a punto. I 1.019 originali e le 176 coppie a sei livelli relativi seguono il [protocollo della build 47](riconoscimento-offline-47.md#confronto-sui-richiami). Le miscele della stessa coppia sono correlate. Alcuni MP3 hanno dato avvisi di decodifica. Le finestre sono risultate leggibili. Le etichette focali possono essere incomplete.

Lo [script di confronto](bird-audio/verify-overlap-48.py) riprende la procedura CPU della build 47 e usa il modello ONNX incluso nell’app. Le prove misurano finestre indipendenti. Non simulano lo storico delle impronte, il controllo preliminare del rumore del microfono o il raggruppamento finale degli eventi. Il calcolo dei filtri e la quantizzazione possono dare piccole differenze rispetto ad Android. Gli stessi dati mostrano ancora molte seconde voci perse. Mancano misure di consumo, latenza e accuratezza sul telefono fisico.

### Ripetere i controlli offline

Con le dipendenze Python e Android e i dati già presenti, dalla radice del progetto in PowerShell si possono usare i comandi seguenti. La cartella locale `verification-work/pilot-soundfile` fornisce SoundFile in questo ambiente.

```powershell
$env:PYTHONPATH = (Resolve-Path 'verification-work/pilot-soundfile').Path
$env:OPENBLAS_NUM_THREADS = '1'
$dati = Join-Path $env:LOCALAPPDATA 'Faunavia/datasets'
$catalogo = Join-Path $dati 'uccelli-10k'
$telefoni = Join-Path $dati 'registrazioni-telefono-v3.zip'
python -B research/bird-audio/verify-overlap-48.py $catalogo --phones $telefoni
python -B research/bird-audio/verify-overlap-48.py $catalogo --phones $telefoni --grid
python -B research/bird-audio/verify-overlap-48.py $catalogo --freefield
python -B research/bird-audio/verify-overlap-48.py $catalogo
. .\scripts\android-env.ps1
.\gradlew.bat :app:testDebugUnitTest :app:pixel2Api36DebugAndroidTest --offline --no-daemon '-Pandroid.testInstrumentationRunnerArguments.class=it.faunavia.app.OfflineRecognitionDeviceTest'
.\gradlew.bat verifyAll --offline --no-daemon --max-workers=3 '-Pandroid.testoptions.manageddevices.emulator.gpu=swiftshader_indirect'
```

## Verifica su Android

I [test JVM](../app/src/test/kotlin/it/faunavia/app/field-call-overlap-test.kt) coprono soglie, frequenze di campionamento, direzione delle bande, interferenze, interruzione, errore della lettura aggiuntiva e numero di inferenze. Le [prove Android](../app/src/androidTest/kotlin/it/faunavia/app/offline-recognition-device-test.kt) controllano inoltre il modello effettivo in modalità aereo con Wi-Fi spento e nessuna rete attiva prima e dopo l’analisi.

Su Android API 36 x86_64, il solo segnale originale superava la soglia per cesena e corvo imperiale nei rispettivi estratti. Il nuovo controllo ha recuperato tordo sassello e luì piccolo come possibile sottofondo. Il test verifica i punteggi originali, un solo voto senza avviso di ripetizione, il passaggio al mirino e la scadenza dopo 20 secondi. Gli estratti sono casi di sviluppo ripetibili. La prova della compressione AAC usa ancora la miscela di colombaccio e cappellaccia.

Gli estratti di tre secondi [XC540844](https://xeno-canto.org/540844) di Bertrand Dallet e [XC738784](https://xeno-canto.org/738784) di David Bradley sono distribuiti per i soli test in [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Il [manifesto dei test](../app/src/androidTest/assets/recognition/manifest.json) riporta sorgenti, intervalli, trasformazioni e impronte. I quattro estratti PCM sono confinati all’APK di test.

L’APK locale `artifacts/Faunavia-richiami-0.29.0-arm64-debug.apk` contiene la versione 0.29.0-richiami (48) per arm64-v8a e occupa 142.135.277 byte. Il certificato corrisponde a quello della build 47. SHA-256 del file `ec71fd973825bb34667055a55fdc83b6792d208955fe3be4022c5251a02c6c7d`.

### Esito della suite

Il primo tentativo di compilazione ha segnalato un controllo di nullità ridondante. Dopo averlo rimosso, la verifica mirata ha superato i 180 test JVM dell’app e le sei prove Android senza rete. La suite completa `verifyAll` senza filtri con Gradle offline è terminata in 40 minuti e 39 secondi. Ha superato **559 test** (13 F0, 322 JVM e 224 Android), inclusi i quattro controlli visivi. Nessun errore, fallimento o test saltato. I nomi e le molteplicità dei test Android dichiarati coincidono con il rapporto XML. Puliti entrambi i rapporti Lint. Superati anche i controlli di formato e di architettura.

È stata usata una copia locale isolata per escludere i vecchi file di lavoro ignorati da Git. I 364 file confrontati fra progetto e copia, compresi sorgenti, configurazioni, asset e test, hanno gli stessi hash. Gradle ha riutilizzato i risultati validi delle attività invariate. Solo le sei prove mirate impongono anche la disconnessione a livello del sistema Android. I sei modelli ONNX del pacchetto ARM64 coincidono con quelli della build precedente e dell’APK per emulatore.
