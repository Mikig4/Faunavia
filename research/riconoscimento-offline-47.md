# Ambiente e richiami in Faunavia 0.28.0

## Come leggere un risultato

L’app esegue tutto sul dispositivo. I dati ambientali aiutano a ordinare ipotesi ricavate dall’immagine. Non aggiungono una specie assente dalla lettura visiva. I suoni senza un soggetto visibile restano indicati separatamente. Nessun risultato modifica l’identificazione nel Diario, il fuoco o lo scatto.

Nel mirino servono ancora due letture concordi su aree incerte. Il confronto usa posizione e proporzioni apparenti del riquadro, continuità del soggetto e, nei video, somiglianza visiva tra fotogrammi. La fotocamera non misura la taglia reale né assegna una specie in base alla postura. Due ipotesi molto vicine fra capriolo, daino e cervo nobile possono produrre **Possibile cervide**. In questo caso il contesto può ordinare i due nomi, senza sceglierne uno. Un video deve confermare la stessa coppia su fotogrammi distinti.

## Copertura ambientale

La [tabella locale](../app/src/main/assets/field-wildlife.tsv) contiene 18 corrispondenze esatte con il modello mondiale, ciascuna con la fonte. La consultazione delle fonti è avvenuta durante lo sviluppo, il 16 dicembre 2026. La tabella usa categorie redazionali di Faunavia e include solo riscontri positivi. I riferimenti bibliografici non provocano accessi alla rete.

| Gruppo | Specie e riferimenti consultati |
|---|---|
| Mammiferi | Il Parco Nazionale Gran Paradiso documenta gli ambienti di [capriolo](https://www.pngp.it/natura-e-ricerca/fauna/boschi/il-capriolo), [cervo](https://www.pngp.it/natura-e-ricerca/fauna/boschi/il-cervo), [marmotta](https://www.pngp.it/natura-e-ricerca/fauna/praterie-e-ambienti-rocciosi/la-marmotta) e [stambecco](https://www.pngp.it/natura-e-ricerca/fauna/praterie-e-ambienti-rocciosi/lo-stambecco). Per il [daino](https://ambiente.regione.emilia-romagna.it/it/parchi-natura2000/sistema-regionale/fauna/mammiferi/schede/daino) si usa la scheda della Regione Emilia-Romagna. |
| Anfibi | Le schede lombarde della [salamandra pezzata](https://www.biodiversita.lombardia.it/index.php/camp-anfibi-02-salsal/) e del [rospo comune](https://www.biodiversita.lombardia.it/images/ELISABETTA/Campagne_fauna/pdf/10_Rospo-comune.pdf) indicano ambienti e quote. Per la salamandra sono inclusi i mesi di maggiore attività indicati nella scheda. |
| Rettili | Le schede lombarde del [ramarro occidentale](https://www.biodiversita.lombardia.it/index.php/campagna-rettili-lacerta-bilineata/), di [Natrix helvetica](https://www.biodiversita.lombardia.it/index.php/campagna-rettili-natrix-helvetica/) e della [natrice tassellata](https://www.biodiversita.lombardia.it/index.php/campagna-rettili-natrix-tessellata/) forniscono gli indizi sugli ambienti. Solo ramarro e natrice tassellata hanno anche una finestra stagionale. |
| Insetti | Il [protocollo lombardo per il cervo volante](https://www.biodiversita.lombardia.it/images/ELISABETTA/pdf/protocolli_monitoraggio_rete/RETE_Lucanus_cervus.pdf) motiva il riferimento a giugno e luglio per gli adulti. Per le farfalle si usano le schede del Parco di Montevecchia e della Valle del Curone su [macaone](https://www.parcocurone.it/retenatura/pratimagri.html), [Maniola jurtina](https://www.parcocurone.it/ambiente/fauna/farfalle/farfalle_parco/schede/man_jur.htm), [podalirio](https://www.parcocurone.it/ambiente/fauna/farfalle/farfalle_parco/schede/iph_pod.htm), [Erebia aethiops](https://www.parcocurone.it/ambiente/fauna/farfalle/farfalle_parco/schede/ere_aet.htm), [Polyommatus icarus](https://www.parcocurone.it/ambiente/fauna/farfalle/farfalle_parco/schede/pol_ica.htm), [Argynnis paphia](https://www.parcocurone.it/ambiente/fauna/farfalle/farfalle_parco/schede/arg_pap.htm) e la [guida USFWS alla monarca](https://www.fws.gov/rivers/sites/default/files/documents/Monarch%20Butterfly%20Field%20Version-Final.pdf). |

La scelta dell’ambiente è manuale e facoltativa. Per le indicazioni su stagione e quota il progetto limita l’uso delle fonti a due finestre geografiche sperimentali. La prima, tra 45,55° e 45,95° N e tra 9,05° e 10,20° E, riguarda i dati lombardi. La seconda, tra 45,4° e 46,6° N e tra 6,8° e 11,8° E, riguarda solo la quota della marmotta. Sono limiti operativi approssimativi. Non descrivono l’areale delle specie. La quota è indicativa, solo nel mirino, con precisione orizzontale entro 200 m e verticale entro 40 m. Per prudenza si ignorano i 100 m prossimi a ciascun estremo della fascia.

Per tutti i gruppi, anche senza una scheda, il diario offre una verifica locale nel raggio di 10 km. Il confronto legge al massimo 2.000 osservazioni identificate nella fascia di latitudine, nei 1.825 giorni precedenti. Un indizio stagionale personale per gli animali diversi dagli uccelli richiede due date locali precedenti distinte, con uno scarto massimo di un mese anche tra dicembre e gennaio. I ricordi usano il luogo e la data del diario e considerano solo voci anteriori. L’assenza di dati resta neutra. Il punteggio serve all’ordinamento e non rappresenta una probabilità.

## Che cosa cambia nell’ascolto

BirdNET 2.4 esamina il segnale originale di tre secondi. Il controllo si attiva se il primo nome raggiunge 0,55 e il secondo è tra 0,20 e 0,55 escluso, con almeno 0,08 di margine sul terzo candidato restituito. Due filtri separano le bande attorno a 1.400 Hz. Un inviluppo graduale ogni 100 ms attenua le parti meno energetiche di ogni banda. Le due letture devono ritrovare i due nomi originali in testa a bande opposte. Al massimo si aggiungono due inferenze sulla stessa finestra. Rimane una sola lettura ai fini della ripetizione.

Il nome principale deve raggiungere 0,65 nella propria banda. Per la seconda voce serve 0,80, oppure almeno 0,60 con un ulteriore riscontro. Per esempio, un originale da almeno 0,40 può bastare quando la voce principale supera o raggiunge 0,85 nella sua banda e la seconda distanzia di almeno 0,30 la rivale nella propria. L’altro riscontro possibile è la somiglianza con un richiamo più netto della stessa specie. In memoria rimangono fino a sei coppie di vettori di autocorrelazione, riutilizzabili fra 3 e 60 secondi alla stessa frequenza di campionamento. Cambiando sessione o filmato si riparte senza riferimenti.

Il controllo conserva i punteggi originali. Una voce recuperata è indicata come possibile sottofondo. Due versi presenti nei medesimi tre secondi potrebbero essersi alternati. Le bande non isolano ogni sorgente e i richiami simili possono rimanere indistinguibili. I test usano gli estratti CC0 di [Carlo Fracasso](https://xeno-canto.org/919293) e [Vasileia Seferiadou](https://xeno-canto.org/1059081), descritti nel [manifesto dei test](../app/src/androidTest/assets/recognition/manifest.json).

## Confronto sui richiami

Il confronto locale usa lo stesso modello ONNX, i medesimi tre secondi e la stessa soglia iniziale di 0,55. Lo [script di verifica](bird-audio/verify-overlap-47.py) riproduce il controllo per banda sulla CPU, con lievi differenze numeriche rispetto al telefono. Analizza finestre indipendenti, senza memoria tra finestre, aggregazione degli eventi o filtri preliminari del microfono. I test su Android verificano separatamente l’esecuzione reale del codice Kotlin e la decodifica AAC.

| Prova | Solo segnale originale | Con ricontrollo |
|---|---:|---:|
| Prima finestra con la specie focale, 1.019 file | 375 | 375 |
| Entrambi i nomi attesi nelle 1.056 miscele | 121 | 129 |
| Nomi attesi nelle miscele, contando ogni specie | 895 | 904 |
| Nomi estranei alla coppia nelle miscele | 34 | 34 |
| Secondo nome nella finestra cronometrata, 19 registrazioni telefoniche | 2 | 2 |
| Secondo nome nelle 256 finestre naturali con annotazioni sovrapposte | 61 | 61 |
| Nomi corrispondenti a tutti gli intervalli annotati nelle 256 finestre | 170 | 171 |
| Nomi senza un intervallo corrispondente nelle 256 finestre | 16 | 16 |
| Finestre con almeno un suggerimento su 1.195 finestre Warblr senza uccelli | 58 | 58 |

**Interpretazione.** Il vantaggio nelle miscele è di 8 finestre su 1.056, circa 0,76 punti percentuali. La seconda specie prefissata rimane difficile da riconoscere sul campo. L’unico nome in più nel campione naturale è la cinciallegra (*Parus major*) nella [registrazione XC550420 di Pierre Foulquier](https://xeno-canto.org/550420), CC BY-NC-SA 4.0. L’annotazione locale per la cinciallegra va da 1,05 a 3,29 s e interseca il tratto 0–3 s. Cercando solo le prime due etichette, tortora e capinera, sarebbe sembrata un errore. La capinera non viene recuperata. I 58 falsi allarmi su audio negativo sono presenti in entrambe le configurazioni. I dati non dimostrano un miglioramento generalizzato in natura.

**Selezione.** Per lo sviluppo sono state usate 29 registrazioni CC0. Un primo controllo aveva aggiunto una specie fuori etichetta quando secondo e terzo nome avevano punteggi quasi identici. È stato aggiunto il margine minimo. Una prova separata con il codec AAC Android a 64 kbit/s ha motivato il riscontro aggiuntivo sulle due bande. Il caso di regressione usa il primo tratto di tre secondi di ciascun estratto di test con il segnale della cappellaccia moltiplicato per 4,2.

Il confronto sulle miscele esclude i file CC0. Richiede un unico nome focale del modello, animale visto dal recordista, nessun richiamo riprodotto e almeno sei secondi di file. Considera i primi tre secondi. Fra gli originali che da soli restituiscono esattamente il nome atteso, l’ordinamento per SHA-256 forma 176 coppie di specie diverse. Ogni coppia ricorre con sei rapporti di ampiezza efficace, da 0,25 a 8. Le miscele sono correlate e selezionate per riconoscibilità. Alcuni MP3 locali hanno prodotto avvisi di decodifica, con hash verificati e finestre leggibili. Le etichette focali non descrivono necessariamente tutti i suoni presenti.

Per i [19 casi telefonici](bird-audio/ingressi-per-file.json) e il campione CEB si considera una finestra di tre secondi centrata sul tempo annotato, spostata ai bordi se necessario. Nel secondo campione servono entrambe le etichette nel vocabolario, almeno tre secondi e il flag di sovrapposizione a 100 ms. La verifica aggiuntiva usa tutti gli intervalli che intersecano la finestra. Un intervallo annotato può contenere pause. La prova Warblr usa finestre complete disgiunte dai 400 file con etichetta di assenza. Gli [esperimenti storici con BirdNET+ 3.0](bird-audio/TEST-INGRESSI-TELEFONI.md) hanno versione, tempi e soglie differenti e vanno letti separatamente.

### Ripetere le misure locali

Con Python, NumPy, SciPy, SoundFile e ONNX Runtime già installati, dalla radice del progetto si possono usare le copie locali del catalogo e dell’archivio. I comandi non scaricano dati.

```text
python research/bird-audio/verify-overlap-47.py <cartella-uccelli-10k>
python research/bird-audio/verify-overlap-47.py <cartella-uccelli-10k> --field <percorso-registrazioni-telefono-v3.zip>
```

## Prove nell’app

Le cinque prove di [OfflineRecognitionDeviceTest](../app/src/androidTest/kotlin/it/faunavia/app/offline-recognition-device-test.kt) usano i modelli impacchettati nell’app. Sull’emulatore di test attivano la modalità aereo e disattivano il Wi-Fi. Controllano che Android non abbia una rete attiva prima e dopo ciascuna analisi e ripristinano le impostazioni al termine.

1. Un martin pescatore di piccole dimensioni verifica la ricerca nel riquadro indicato e il secondo controllo europeo su immagini distinte.
2. Una foto reale di monarca verifica la classificazione con il modello mondiale. Un diario di prova a New York verifica le date locali, l’esclusione del ricordo corrente e di quelli successivi e l’effetto dell’habitat sulla graduatoria. Tutti i 18 nomi e gruppi della tabella vengono verificati contro le etichette del modello. La prova fotografica riguarda una sola delle 18 specie.
3. Nella miscela di cappellaccia e colombaccio, la soglia ordinaria restituisce solo la cappellaccia. Il controllo aggiunge il possibile colombaccio in sottofondo, sia sui campioni originali sia dopo la codifica e decodifica AAC di un video. La prova controlla anche le singole sorgenti, il silenzio, l’assenza di doppio conteggio e la scadenza dei suggerimenti passati al mirino dopo 20 secondi.
4. Un video muto e una traccia con meno di tre secondi utili devono dare una spiegazione senza produrre richiami.
5. La galleria verifica la scelta di ambiente, la distinzione tra soggetto visibile e canto fuori campo e il salvataggio di un fotogramma nella bozza.

Le nove prove JVM aggiunte in [FieldWildlifeTest](../app/src/test/kotlin/it/faunavia/app/field-wildlife-test.kt) e [FieldCallOverlapTest](../app/src/test/kotlin/it/faunavia/app/field-call-overlap-test.kt) includono date a cavallo dell’anno, cambio di fuso, antimeridiano, assenza di GPS, cervidi ambigui, margini tra i candidati, separazione delle frequenze e validità temporale delle impronte.

Con SDK, dipendenze ed emulatore API 36 già disponibili, si possono ripetere i controlli in PowerShell dalla radice di una copia pulita del progetto.

```powershell
. .\scripts\android-env.ps1
.\gradlew.bat :app:testDebugUnitTest :app:pixel2Api36DebugAndroidTest --offline --no-daemon '-Pandroid.testInstrumentationRunnerArguments.class=it.faunavia.app.OfflineRecognitionDeviceTest'
.\gradlew.bat verifyAll --offline --no-daemon --max-workers=3 '-Pandroid.testoptions.manageddevices.emulator.gpu=swiftshader_indirect'
```

### Esito del 16 dicembre 2026

La verifica completa `verifyAll` senza filtri è terminata in 33 minuti e 11 secondi con Gradle offline. **555 test superati** comprendono 13 controlli F0, 319 test JVM e 223 test Android su Pixel 2 virtuale API 36 x86_64. Le 11 nuove prove e i quattro controlli visivi sono inclusi nel totale. Il confronto dei nomi e delle ripetizioni nei rapporti XML con i 223 metodi Android dichiarati non ha trovato omissioni o aggiunte. Nessun errore, fallimento o test saltato. Android Lint non ha segnalato problemi nell’app o nell’archivio locale. Superati anche i controlli di formato e dei confini fra moduli.

La suite è stata eseguita in una copia locale isolata per escludere dal controllo di formato i vecchi XML di lavoro ignorati da Git. I 362 file confrontati fra progetto e copia di prova, inclusi sorgenti, risorse, test e configurazione, avevano gli stessi hash. Gradle ha riutilizzato i risultati aggiornati per le attività invariate. Solo le cinque prove di riconoscimento descritte sopra impongono anche la disconnessione dell’emulatore.

Durante le prove iniziali il controllo AAC non recuperava la voce più debole. Il confronto delle due bande ha consentito di correggere il caso e aggiungere i controlli sui segnali singoli. La prima versione del passaggio al mirino inviava sei campi per richiamo. Ora usa cinque campi, con una chiave diversa per il punteggio di sottofondo. Il test esistente e la nuova verifica con due nomi sono passati insieme.

Due tentativi iniziali si erano interrotti per la disconnessione dell’emulatore. È stato riutilizzato il dispositivo virtuale di prova della build precedente. In una delle esecuzioni complete il test del tocco nel mirino ha superato il limite di quattro secondi. È passato nell’esecuzione finale senza modifiche al test o al limite. La causa del timeout resta incerta.

### APK per il telefono

Il pacchetto locale `artifacts/Faunavia-ambiente-0.28.0-arm64-debug.apk` contiene la versione `0.28.0-ambiente` (47) per `arm64-v8a`. Occupa 142.135.277 byte. Firma verificata con lo stesso certificato della build 46. SHA-256 del file `3bd95d14ee3414a6341061be0ae964acf6b1ed2d97e82371034b3c223ce7b979`.

I sei modelli ONNX, le etichette e le tabelle ambientali coincidono con quelli usati nelle prove Android. I campioni PCM e la foto di monarca sono esclusi dai due pacchetti dell’app. I campioni audio sono presenti nell’APK di test con gli hash dichiarati. Sul telefono fisico restano da misurare la sensibilità del microfono, la latenza del mirino e il consumo durante un ascolto prolungato.
