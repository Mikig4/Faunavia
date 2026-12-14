# Fuoco ed esposizione attraverso un oculare

Obiettivo: scattare attraverso un binocolo a mano o un cannocchiale su supporto senza impostare ISO e tempo a ogni avvistamento. Le indicazioni dei produttori riguardano la tecnica. I numeri usati da Faunavia sono scelte di progetto, non valori ottimali misurati sul telefono.

## Build 44 · Fauna mondiale

L’obiettivo è ottenere un nome quando si inquadra un animale anche fuori dall’Europa, senza subordinare il mirino o il tasto volume al tempo di inferenza. Il modello predefinito è [Birder ResNet-v2-50, variante da 256 pixel](https://huggingface.co/birder-project/resnet_v2_50_inat21/tree/49717febc2a695d5e9d5d6c4287e8d73b8b323da). È stato addestrato sulle classi di [iNaturalist 2021](https://github.com/visipedia/inat_comp/tree/master/2021). Il menu consente di scegliere il modello precedente per gli uccelli europei. Le due reti di classificazione sono alternative. La ricerca dell’occhio resta specializzata sugli uccelli.

### Copertura effettiva

Contando le etichette originali della rete si ottengono 5.388 binomi di animali distinti in 27 classi zoologiche. Gli altri 4.612 esiti rimangono nel calcolo e possono far rifiutare l’immagine. Se vince una classe estranea agli animali, se la somma delle probabilità assegnate agli animali è troppo bassa o se il risultato è troppo incerto, non si propone alcun nome.

| Gruppo | Binomi nel modello mondiale |
| --- | ---: |
| Insetti | 2.526 |
| Uccelli | 1.486 |
| Rettili | 313 |
| Mammiferi | 246 |
| Pesci a pinne raggiate ed elasmobranchi | 199 |
| Anfibi | 170 |
| Aracnidi | 153 |
| Altri animali | 295 |

Le due modalità insieme coprono 5.699 nomi scientifici distinti in base alla corrispondenza letterale. Il conteggio può includere differenze di tassonomia. Il modello mondiale copre più continenti con forti differenze tra gruppi e territori. Un animale fuori elenco potrebbe somigliare a uno di quelli previsti e generare un falso positivo.

### Metodo e limiti

Il rilevatore di sagome offre un ritaglio dopo due rilevazioni compatibili. Per gli animali che sfuggono alle sue categorie, l’app esamina anche il quadrato centrale durante i controlli a campo largo e la zona prioritaria segnalata dal movimento. Questi ritagli usano gli stessi colori originali della lettura della fotocamera. Il mirino non disegna un riquadro di rilevamento su un semplice ritaglio.

Un ritaglio senza sagoma richiede due immagini concordi, un margine di almeno 0,18 sulla seconda classe e punteggi di almeno 0,45 e 0,50. La stessa prudenza vale per un insetto scambiato per un uccello dal rilevatore di sagome. Per recuperare una seconda immagine della zona il mirino può dedicarle un turno già previsto, saltando in quel turno il passaggio sul rilevatore generico. La memoria privata di confronto ha durata massima di 4,5 s e richiede continuità del campo e somiglianza locale. Un cambio di inquadratura invalida le letture precedenti. Le soglie sono scelte di progetto e richiedono ulteriori verifiche sul campo.

I dati stagionali e di ambiente derivati dai modelli ornitologici sono riservati agli uccelli. Per tutti i gruppi, una voce del diario vicina o un richiamo associato allo stesso binomio possono sostenere un suggerimento. Il modello audio conserva la propria copertura. Una voce o una traccia storica da sole non generano una identificazione visiva.

### Riproducibilità

Lo [script di conversione](../scripts/export-world-species.py) verifica il checkpoint e l’archivio IOC e ricostruisce il grafo con pesi caricati in modalità `weights_only`. Il file ONNX di 44.442.795 byte conserva i pesi su 8 bit per canale, le attivazioni delle convoluzioni in virgola mobile e un ultimo livello a quantizzazione dinamica. La correlazione dei valori prima della softmax fra il grafo completo e quello compatto su tre ingressi sintetici è risultata fra 0,9960 e 0,9979. Questo controllo riguarda la conversione. Le prove su fauna sono separate.

Per rigenerare gli asset fornire allo script una cartella contenente il file `resnet_v2_50_inat21-256px.pt` e `ioc.zip` indicati nel [manifest](../app/src/main/assets/asset-manifest.json). Richiede PyTorch, NumPy, ONNX e ONNX Runtime. I nomi italiani provengono da [IOC 15.2](https://doi.org/10.14344/IOC.ML.15.2) e dalla [lista locale](../scripts/world-names-it.tsv). Dove mancano si legge direttamente il nome scientifico.

Le fotografie aggiuntive sono solo nell’APK di test. Le loro licenze e impronte sono nel [manifest di prova](../app/src/androidTest/assets/world/manifest.json).

- [Procione di Ken Thomas](https://commons.wikimedia.org/wiki/File:Raccoon-27527-2.jpg), pubblico dominio.
- [Farfalla monarca di naturelibrarian](https://commons.wikimedia.org/wiki/File:Danaus_plexippus_%28Monarch_butterfly%29_-_31955967977.jpg), CC0.
- [Macaco rhesus a Zhangjiajie, Cina](https://commons.wikimedia.org/wiki/File:Rhesus_Macaque,_Zhangjiajie,_China.jpg), CC0.

### Prova sul mirino della build 44

Il [benchmark ripetibile](eye-benchmark.kt) usa un emulatore Pixel 2 API 36 x86-64 con SwiftShader e un flusso di prova a 640 × 480, limitato a 30 fps. Include rendering, tracciamento, occhio, rilevamento animali, campionamento delle zone e riconoscimento su un singolo esecutore per le specie. L’acquisizione e la panoramica sono simulate. Il microfono, la posizione, la schermata Compose e le lenti fisiche restano fuori da questa misura. Il tempo al 95º percentile riguarda il lavoro sincrono di un fotogramma. Il nome appare in seguito.

| Blocco | Fotogrammi | Analisi visiva | fps | 95º percentile ms | Oltre 33,33 ms |
| --- | ---: | --- | ---: | ---: | ---: |
| Riscaldamento | 120 | Attiva | 24,12 | 41,32 | 10 |
| Martin pescatore 1 | 240 | Base | 29,07 | 18,37 | 1 |
| Martin pescatore 2 | 240 | Attiva | 29,06 | 18,08 | 1 |
| Martin pescatore 3 | 240 | Attiva | 29,00 | 16,59 | 0 |
| Martin pescatore 4 | 240 | Base | 28,70 | 14,71 | 2 |
| Procione | 330 | Base | 29,03 | 13,73 | 0 |
| Procione | 330 | Attiva | 29,04 | 23,02 | 0 |
| Monarca | 330 | Attiva | 29,13 | 20,11 | 1 |
| Monarca | 330 | Base | 28,92 | 18,08 | 2 |
| Panoramica | 90 | Base | 29,06 | 6,36 | 0 |
| Panoramica | 90 | Attiva | 29,07 | 6,73 | 0 |

Dopo il riscaldamento i due gruppi di 1.140 fotogrammi statici hanno prodotto rispettivamente 28,94 fps di base e 29,06 fps con l’analisi visiva. La differenza è piccola e non dimostra un’accelerazione. Il costo sincrono è visibile soprattutto sul procione. Durante la panoramica nessuno dei 180 fotogrammi ha richiesto un ritaglio HD né riutilizzato la fusione temporale.

In una prima prova più lenta il procione e la monarca risultavano in testa nella classificazione ma perdevano la prima lettura prima della conferma. La versione successiva ha mostrato il suggerimento corretto per tutti e tre i soggetti. Sono state accettate 15 letture in totale, di cui 11 con un suggerimento e 4 in attesa di conferma. Sono immagini ripetute di tre soggetti e il carico del computer è cambiato fra le prove. La misura non stima l’accuratezza in natura o la tenuta termica del realme.

### Risultato finale e installazione

I due test Android del modello mondiale hanno verificato l’ordine delle etichette e l’identificazione di procione, monarca e macaco rhesus anche con l’immagine ruotata, senza GPS né audio. Nelle due esecuzioni su emulatore il caricamento iniziale ha impiegato circa 2,0–2,9 s. Le inferenze singole registrate sui tre soggetti hanno richiesto 132–316 ms. In uso reale può servire più tempo per ottenere due letture attendibili. Il volume continua a scattare indipendentemente da questa attesa.

La verifica completa ha superato 13 test di base, 295 JVM e 216 Android, oltre ai controlli grafici e di lint. Il test di pressione prolungata ora attende che il pulsante sia visibile e abilitato dopo il salvataggio. La versione ARM64 di prova `0.25.0-world` ha lo stesso certificato della build 43 e pesa 141.986.114 byte. L’impronta SHA-256 è `26697DDA31B5E00EF7809AEDD30CA503C2E39AA0E4728F9F5F068CB05C1908DB`.

## Build 43 · Trovare e riconoscere senza interferire con lo scatto

**Domanda di campo.** Dal Midas 8×42 su treppiede si vede un ramo che ha appena oscillato. Dove conviene guardare quando l’animale torna immobile? Quanta evidenza serve prima di proporre il nome di un uccello? La risposta deve arrivare mentre il mirino continua a mostrare il campo libero.

### Dettagli quando il campo è fermo

[SAHI di Akyon et al.](https://arxiv.org/abs/2202.06934) studia l’inferenza su ritagli per oggetti piccoli, soprattutto in riprese aeree. Qui la dimensione apparente di un animale può precipitare quando l’intera scena viene ridotta a una miniatura. Faunavia conserva la miniatura per misurare il moto e campiona un solo ritaglio a colori per turno dalla texture della fotocamera, prima della fusione temporale. Usa la stessa lettura dalla GPU. Il lato maggiore del ritaglio ha al massimo 320 pixel. Aumenta il dettaglio disponibile al rilevatore e resta invariata la risoluzione di JPEG e RAW.

Dopo almeno 180 ms di quiete, sei finestre sovrapposte si alternano a tre controlli sull’insieme. L’asse lungo riceve tre posizioni, quello corto due. Un indizio recente o un occhio possono anticipare una finestra. Una sagoma promettente richiede una nuova lettura coerente prima di arrivare al classificatore. In movimento si invalidano le richieste precedenti. Questa versione distribuisce il lavoro nel tempo e non richiede una scansione completa per fotogramma. Il costo è la possibilità di perdere un’apparizione breve. I risultati numerici su immagini aeree non stimano il guadagno sugli uccelli.

### Ricordare l’ultimo movimento

Le [sagome temporali di Davis e Bobick](https://www.cs.utexas.edu/~grauman/courses/spring2011/psets/pset5/davisTemporalTemplates.pdf) rappresentano anche quanto è recente il moto. [SuBSENSE](https://pubmed.ncbi.nlm.nih.gov/25494507/) mostra l’utilità di trattare in modo diverso le aree di sfondo instabili. Faunavia riprende questi due principi con un calcolo ridotto. Conserva l’ultimo punto confermato, lo trasla con lo sfondo e ne fa sfumare il segnale in 2,5 s. Diminuisce il peso del moto ripetitivo, respinge cambiamenti diffusi e cancella la memoria quando perde il riferimento o cambia inquadratura. Una foglia isolata resta un possibile falso positivo. Il cerchio non autorizza lo scatto.

### Riconoscimento con più indizi

Il lavoro sulla [fusione audiovisiva basata sulla confidenza](https://www.mdpi.com/2076-3417/16/10/5113) e [HD-MF](https://proceedings.mlr.press/v278/li25k.html) motivano la gestione distinta dell’affidabilità dei due segnali. Qui un canto può provenire da fuori campo. Uso il margine fra le due prime classi visive, le letture coerenti sullo stesso soggetto e il riscontro per nome scientifico. Un richiamo isolato richiede un’immagine più convincente di un canto forte e ripetuto. I punteggi per l’ordinamento sono euristici. Mancano dati accoppiati del tuo telefono per calibrarli come probabilità.

- [Birder RegNet-Y eu-common](https://huggingface.co/birder-project/regnet_y_1_6g_eu-common) riceve il ritaglio a colori originale con un po’ di contesto. Le 707 uscite comprendono una classe ignota e due etichette del piccione riunite sotto lo stesso nome scientifico. Restano 705 specie distinte. La conversione è in [export-visual-species.py](../scripts/export-visual-species.py).
- [BirdNET](https://huggingface.co/justinchuby/BirdNET-onnx/tree/650fcdf750f271205fd12758fcc66953cb223a6f) analizza facoltativamente finestre di tre secondi. Il mirino considera al massimo tre richiami per venti secondi dalla rilevazione. Anche a microfono spento può ricevere i nomi dal passaggio esplicito da **Ascolta**. L’audio senza riscontro visivo è indicato separatamente.
- Come nei [prior geografici di Mac Aodha, Cole e Perona](https://arxiv.org/abs/1906.05272), la compatibilità locale fornisce un indizio separato. Il [modello geografico BirdNET](https://birdnet-team.github.io/birdnet/dev/reference/api/geo.html) usa 48 intervalli annuali. Un segnale visivo forte può mostrare anche una specie insolita. La query locale prende al massimo 2.000 osservazioni georeferenziate degli ultimi cinque anni entro una fascia di latitudine. Si controlla poi la distanza di 10 km e si contano le specie distinte. La mancanza di GPS o di storico lascia questi indizi neutrali.
- [BIRDBASE](habitat-faunavia.md) fornisce affinità generali per sette tipi di ambiente. La scelta manuale evita di confondere un punto GPS nel bosco con la riva osservata sulla sponda opposta. Un ambiente compatibile dà un piccolo contributo positivo. Nessun avvistamento viene creato per deduzione.

Il classificatore e il rilevatore lavorano ciascuno su un esecutore a priorità bassa con una sola richiesta in corso. In caso di ritardo scartano il lavoro superato. Lo scatto con il volume e la valutazione dell’occhio restano indipendenti. I modelli operano offline. Licenze, conversioni e impronte sono nel [manifest](../app/src/main/assets/asset-manifest.json).

### Verifica della build 43

Per una prova ripetibile, eseguire [EyeBenchmark](eye-benchmark.kt) in una copia di test separata usando un emulatore API 36 inattivo. Confrontare prima il dettaglio a campo fermo, poi la risposta durante una panoramica. Controllare i risultati delle inferenze insieme ai tempi. L’assenza di fotogrammi persi sarebbe poco informativa se l’analisi non fosse partita.

**Misura del 14 dicembre 2026.** Emulatore Pixel 2 API 36 x86-64, SwiftShader, 640 × 480, obiettivo 30 fps. Una foto della copertina con martin pescatore viene fornita al renderer. Dopo 120 fotogrammi di riscaldamento, i blocchi alternano il solo tracciamento di base e l’analisi visiva con occhio, sagome, memoria del movimento, ritagli e classificatore. Il 95º percentile misura il tempo dall’invio al completamento della lettura e del passaggio sincrono di tracciamento. I classificatori lavorano in parallelo e terminano più tardi.

| Scena e analisi | Fotogrammi | fps | Mediana ms | 95º percentile ms | Oltre 33,33 ms | Ritagli HD | Risposte visive corrette |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Fermo, base | 240 | 28,93 | 17,28 | 28,54 | 7 | 0 | – |
| Fermo, attiva | 240 | 28,45 | 16,44 | 32,73 | 9 | 3 | 3 su 3 |
| Fermo, attiva | 240 | 29,06 | 15,58 | 25,72 | 0 | 5 | 4 su 4 |
| Fermo, base | 240 | 29,12 | 20,24 | 28,27 | 0 | 0 | – |
| Panoramica, base | 90 | 28,76 | 5,85 | 9,62 | 0 | 0 | – |
| Panoramica, attiva | 90 | 29,16 | 6,24 | 9,11 | 0 | 0 | – |

Nelle prove statiche la cadenza complessiva è stata di **28,75 fps con analisi e 29,03 fps di base**. Le sette risposte corrette si riferiscono alla stessa foto. Questo verifica la catena dal mirino al nome, senza stimare l’accuratezza su altre specie. Le panoramiche spostano l’immagine con l’indicazione di rotazione attiva. In tutti i 180 fotogrammi sono rimasti a zero sia il peso della fusione sia i ritagli. La prova lascia fuori il rilevamento fisico della rotazione, le lenti, l’interfaccia completa, il microfono, la posizione e le condizioni termiche del realme.

Con il processore impegnato, una prima prova aveva mostrato zero classificazioni con il vecchio limite di 350 ms sulle sagome. Ora, oltre quel limite, una rilevazione positiva viene accettata solo entro 850 ms, con inquadratura continua e stabile e un controllo di 64 campioni della zona dopo la compensazione dello sfondo. Il controllo si ripete per due letture distanti più di 2,4 secondi. Il limite di 3,8 secondi fra le due tiene conto della cadenza adattiva. I due carichi del computer sono diversi, quindi la misura successiva non isola l’effetto della modifica.

Sul treppiede conviene confrontare, a parità di ramo, luce e lente, il tempo al primo segnale, eventuali foglie segnalate a vuoto, i nomi corretti o mancanti e la fluidità durante la partenza del volo. Ripetere con microfono attivo e dopo alcuni minuti per includere il riscaldamento del telefono.

**Verifiche finali.** Nella scena composita di prova, con un ritaglio da 108 × 85 su uno sfondo da 640 × 480, il rilevatore non ha trovato l’uccello nella miniatura da 144 × 108. Lo ha localizzato nella finestra HD indicata dal movimento. Un test separato ha riconosciuto il martin pescatore in entrambi gli orientamenti. Dopo il benchmark è stata limitata la permanenza del riquadro in caso di una scansione successiva negativa. Il test di rendering accetta uno scarto di un livello per canale nell’interpolazione del singolo pixel. La verifica completa della versione finale ha superato 13 test di base, 286 test JVM e 213 test Android, oltre ai controlli grafici e di lint.

La build ARM64 di prova `0.24.0-habitat` ha lo stesso certificato della build 42 e pesa 117.447.769 byte. L’impronta SHA-256 è `8A4ED42C65CDF09A081A89A161410B77658C6677275B481C23BA3B8F90A3FF18`.

## Prima di scattare

1. **Usa la fotocamera allineata.** Sul realme prova prima il teleobiettivo fisico 3,5×; usa la principale a 1× per un campo più largo o se il tele non è accessibile. Centra il cerchio con gli spostamenti laterali; regola anche la distanza lungo l’asse finché vedi il campo più ampio e uniforme. Cambiando lente fisica il centraggio va rifatto. Evita di nascondere la vignettatura con lo zoom digitale: ingrandisce il ritaglio, non il dettaglio ottico. [Celestron, regolazioni NexYZ](https://www.celestron.com/products/nexyz-3-axis-universal-smartphone-adapter) · [Kowa, «Zoooom!»](https://www.kowaoptic.com/Digiscoping/How-to-Support/)
2. **Metti prima a fuoco lo strumento.** Col binocolo, il telefono può continuare a cercare il fuoco mentre segui l’animale. Al cannocchiale, il blocco del telefono permette di rifinire con la ghiera senza due meccanismi che si rincorrono. Il blocco riguarda la lente del telefono, non la distanza dell’animale. [Kowa, «Lock down!»](https://www.kowaoptic.com/Digiscoping/How-to-Support/) · [Celestron, scelta del punto e limiti dell’automatismo](https://www.celestron.com/blogs/knowledgebase/nexyz-imaging-tips-and-tricks)
3. **Misura la luce sul soggetto.** Un campo chiaro in mezzo al nero rischia di perdere le alte luci. Prova **Più scura** se le piume bianche perdono trama, **Più chiara** se un soggetto in controluce è troppo scuro. Il consiglio per le piume è un’applicazione pratica del problema descritto da [Celestron](https://www.celestron.com/blogs/knowledgebase/nexyz-imaging-tips-and-tricks), non una misura su fauna. Non imposto un valore EV negativo fisso: l’illuminazione varia e una correzione indiscriminata può nascondere dettagli scuri.
4. **Riduci il movimento durante l’esposizione.** Il ritardo o un comando remoto riducono le vibrazioni da contatto, non fermano un animale. Faunavia accetta il rilascio del volume e aspetta una finestra di quiete invece di imporre vari secondi di autoscatto. [Celestron, ritardo di scatto](https://www.celestron.com/blogs/knowledgebase/nexyz-imaging-tips-and-tricks) · [Esempio di scatto remoto NexYZ DX](https://www.celestron.com/products/nexyz-dx-smartphone-adapter-kit)

## Teleobiettivo del realme 16 Pro+ 5G

[realme Italia](https://www.realme.com/it/realme-16-pro-plus-5g) identifica il tele come 3,5×. La [scheda tecnica](https://www.realme.com/it/realme-16-pro-plus-5g/specs) indica 50 MP, f/2,8, campo di 30°, autofocus e stabilizzazione ottica a due assi. La principale ha un campo di 84°. Se gli angoli sono riferiti alla stessa dimensione, il rapporto `tan(84°/2) / tan(30°/2)` vale circa 3,36. È un motivo per non cercare un rapporto esattamente uguale a 3,5. Non dimostra quali sensori, risoluzioni o controlli siano accessibili a Faunavia.

La build 38 confronta focali equivalenti ricavate da focale e diagonale del sensore. Tra le fotocamere posteriori selezionabili singolarmente preferisce quella più vicina a 3,5× nella finestra 3,2–3,8×, rispetto a una principale stimata tra 18 e 35 mm equivalenti. Queste soglie sono euristiche, non un’identificazione certa del modello. La richiesta mantiene lo zoom a 1× sulla lente fisica, sia in anteprima sia nella foto. Non si applica un secondo fattore 3,5. La voce separata **3,5× zoom** lascia invece la scelta ad Android e può usare un ritaglio. [Fotocamere logiche e fisiche](https://developer.android.com/media/camera/camera2/multi-camera) · [OutputConfiguration.setPhysicalCameraId](https://developer.android.com/reference/android/hardware/camera2/params/OutputConfiguration#setPhysicalCameraId(java.lang.String)) · [CONTROL_ZOOM_RATIO](https://developer.android.com/reference/android/hardware/camera2/CaptureRequest#CONTROL_ZOOM_RATIO)

Per verificare sul telefono, controlla prima quale lente oscura il mirino se coperta brevemente. Ripeti il controllo cambiando luce se usi la voce **zoom**. Confronta la stessa scritta a 1× e col tele, riallineando ogni volta l’adattatore e lasciando fisso l’ingrandimento dell’ottica esterna. Il criterio è il dettaglio leggibile, non la dimensione della scritta sullo schermo.

## Conseguenze per Camera2

- **Regioni AF e AE indipendenti.** Android può supportarne una sola o nessuna. Coordinate nella matrice attiva, tenendo conto di correzione della distorsione e taglio per rapporto d’aspetto; con `CONTROL_ZOOM_RATIO` non si riapplica lo zoom alle coordinate. L’app usa una regione AF più stretta di quella AE, sia nel mirino sia nello scatto. La priorità al punto richiesto non garantisce che l’hardware lo usi. [CaptureRequest: AF](https://developer.android.com/reference/android/hardware/camera2/CaptureRequest#CONTROL_AF_REGIONS) · [AE](https://developer.android.com/reference/android/hardware/camera2/CaptureRequest#CONTROL_AE_REGIONS) · [Zoom](https://developer.android.com/reference/android/hardware/camera2/CaptureRequest#CONTROL_ZOOM_RATIO)
- **Fuoco.** Il modo continuo può ripartire con `CANCEL`; `AUTO` richiede un `START` per la scansione. I comandi sono singoli, non ripetuti. `FOCUSED_LOCKED` è la conferma del telefono; il buon esito dell’inseguimento visivo non lo sostituisce. [Modalità AF](https://developer.android.com/reference/android/hardware/camera2/CameraMetadata#CONTROL_AF_MODE_CONTINUOUS_PICTURE) · [Trigger](https://developer.android.com/reference/android/hardware/camera2/CaptureRequest#CONTROL_AF_TRIGGER) · [Stati AF](https://developer.android.com/reference/android/hardware/camera2/CaptureResult#CONTROL_AF_STATE)
- **Esposizione.** Lasciare tempi, ISO e bianco automatici nel mirino, flash spento. Mostrare correzioni solo nei passi e limiti dichiarati dalla fotocamera. Aspettare che la ricerca di fuoco o luce segnalata termini; non aspettare informazioni che un dispositivo non fornisce. Preferire OIS, senza abilitare insieme la stabilizzazione video. [Compensazione AE](https://developer.android.com/reference/android/hardware/camera2/CaptureRequest#CONTROL_AE_EXPOSURE_COMPENSATION) · [Stati AE](https://developer.android.com/reference/android/hardware/camera2/CaptureResult#CONTROL_AE_STATE) · [OIS](https://developer.android.com/reference/android/hardware/camera2/CaptureRequest#LENS_OPTICAL_STABILIZATION_MODE)

## Cosa ho verificato in emulazione

Sulla build 37, il test `DigiscopingUiTest.tapReachesTheCameraAndOnlyVolumeCapturesTheSelectedDetail` con `staticCameraDetail=true` ha completato quattro prove consecutive su un emulatore API 36 eseguito da solo: tocco sul dettaglio, nessuna foto al tocco, un JPEG al rilascio del volume, secondo tocco per liberare il mirino. Il bersaglio era un’immagine sintetica, non una foto naturalistica. Per riprodurla: 128 × 96 livelli di grigio casuali uniformi fra 32 e 242 (`random.Random(437)` di Python), ridimensionamento bilineare a 1280 × 960 e maschera circolare nera all’esterno di un raggio di 380 pixel dal centro. Usarla come sorgente `-camera-back imagefile:<percorso>`.

Con due emulatori a rendering software in parallelo l’aggancio e lo scatto non sono stati affidabili. Un dettaglio riconosciuto su un fotogramma in ritardo non basta per autorizzare lo scatto. La prova verifica il comportamento dell’app, non misura la nitidezza, il tempo di messa a fuoco o la stabilizzazione ottica del telefono.

## Prova ripetibile sul campo

Con luce costante, metti un cartello con lettere piccole accanto a una zona chiara. Scatta dieci volte per configurazione, prima in asse e poi con il cerchio leggermente spostato. Mantieni la stessa lente e lo stesso ingrandimento. Confronta a 1:1 la riga più piccola leggibile, i dettagli nelle zone chiare, le oscillazioni del fuoco e quante volte serve **Scatta subito**. Ripeti sul binocolo e sul cannocchiale; poi prova un soggetto in movimento. Per confrontare i profili non cambiare anche la raffica. L’emulatore non misura questi risultati.

## Dalla misura del movimento al JPEG nella build 39

**Tempi di scatto.** [Liba et al., Handheld Mobile Photography in Very Low Light](https://graphics.stanford.edu/papers/night-sight-sigasia19/night-sight-sigasia19.pdf) usano il movimento per bilanciare rumore e mosso. Faunavia misura lo spostamento del punto seguito, oppure della scena, sul mirino prima della stabilizzazione. Tiene il secondo valore più alto in finestre di 180 ms per limitare i picchi isolati. Sulla griglia con lato lungo di 144 pixel, fino a 0,015 px/ms il tempo desiderato è 1/250 s, fino a 0,030 è 1/500 s e sopra è circa 1/1500 s. Sono soglie sperimentali. Un uccello che rimane fermo nel mirino durante un inseguimento può richiedere un tempo diverso da un uccello che attraversa il campo.

La stima parte da un campione di esposizione del sensore selezionato risalente a non più di 350 ms. Il calcolo limita l’aumento ISO a 800, 1600 o 3200 secondo il movimento e rispetta il limite analogico dichiarato. Se supportata, la [priorità tempi di Camera2](https://developer.android.com/reference/android/hardware/camera2/CaptureRequest#CONTROL_AE_PRIORITY_MODE) affida gli ISO effettivi al telefono. Altrimenti la richiesta manuale compensa il tempo con la [sensibilità](https://developer.android.com/reference/android/hardware/camera2/CaptureRequest#SENSOR_SENSITIVITY) e mantiene il guadagno post-RAW disponibile. Se i metadati o i comandi necessari mancano, resta l’automatismo. Una richiesta rifiutata può essere ripetuta in automatico solo se nessuna immagine è stata acquisita.

**Inseguimento.** Il criterio di [Shi e Tomasi, Good Features to Track](https://publications.ri.cmu.edu/good-features-to-track) favorisce dettagli con struttura in due direzioni. Dall’approccio a più corrispondenze di [Nebehay e Pflugfelder](https://www.cv-foundation.org/openaccess/content_cvpr_2015/papers/Nebehay_Clustering_of_Static-Adaptive_2015_CVPR_paper.pdf) riprendiamo l’idea di verificare la coerenza degli spostamenti di più zone. Il modello iniziale resta fisso. Un piccolo punto scuro circondato da piume chiare può essere favorito, ma il segnale non identifica specie, testa o occhio. Un ramo vicino al centro può avere più contrasto dell’animale. Verificare che un cambio d’inquadratura non autorizzi lo scatto su un nuovo punto.

**Fusione dopo lo scatto.** [Hasinoff et al.](https://research.google/pubs/burst-photography-for-high-dynamic-range-and-low-light-imaging-on-mobile-cameras/) descrivono l’allineamento di una raffica con esposizione coerente. [Wronski et al.](https://research.google/pubs/handheld-multi-frame-super-resolution/) trattano gli spostamenti subpixel e le zone incoerenti. Faunavia lavora sui JPEG già sviluppati. Stima una traslazione grossolana, la rifinisce su più finestre e riduce il peso dei pixel che differiscono dal riferimento e dai vicini. Conserva l’inquadratura di riferimento. Occorrono almeno due contributi utili oltre alla foto di base. La fusione mira a ridurre il rumore nelle zone concordi, senza aumentare la risoluzione nominale. Rotazione, piume in rapido movimento, parallasse e turbolenza possono limitare il risultato. Gli originali rimangono disponibili anche quando la fusione viene scartata. La modalità RAW conserva un solo DNG.

**Confronto sul realme.** Con la stessa lente, distanza e luce confrontare singolo, migliore originale della serie e fusione al 100%. Leggere tempo e ISO negli EXIF degli originali. Ripetere con il binocolo a mano e con il cannocchiale su supporto. Poi provare una breve panoramica e un soggetto che muove solo la testa. Controllare i contorni doppi, la nitidezza dell’occhio e quante richieste scadono. I test sintetici non misurano il comportamento ottico del realme.

## Priorità occhio nella build 40

Il modello [synthet/eye-pose-v0](https://huggingface.co/synthet/eye-pose-v0/tree/3025db2b961e2e0c611bcb7d13f179a5d5d085f2) è una rete YOLO11n-pose con una classe e sei punti anatomici. Faunavia cerca un soggetto inquadrato, un occhio visibile e almeno un secondo riferimento sulla testa. In caso di ambiguità tra due uccelli l’app conserva il tracciamento ordinario. La localizzazione individua un punto utile anche per la misura AF/AE quando la lente accetta regioni. La conferma del fuoco dipende dalla fotocamera.

Si riusa la luminanza già misurata sul fotogramma originale con lato lungo 144 pixel. La trasformazione compensa la rotazione dello schermo e aggiunge margini simmetrici per la rete a 256 × 256. La rete elabora un solo fotogramma alla volta su un thread a priorità bassa con [ONNX Runtime](https://onnxruntime.ai/docs/performance/tune-performance/threading.html). La frequenza massima è di quattro analisi al secondo. L’intervallo si adatta al tempo impiegato. Nessuna coda di immagini. Il mirino continua a usare il tracciamento leggero. Le proposte più vecchie di 250 ms vengono scartate, così come quelle precedenti a una panoramica o incompatibili con l’orientamento attuale. Occorre ritrovare il dettaglio dell’occhio nelle immagini nuove. Un bersaglio già scelto per lo scatto non può essere sostituito da una nuova proposta.

La scheda del modello descrive l’addestramento su [CUB-200-2011](https://www.vision.caltech.edu/datasets/cub_200_2011/) a 640 pixel. Le metriche dell’autore non si trasferiscono alla risoluzione e alla vignettatura attraverso l’oculare. Due fotografie di pettirossi usate per una verifica locale del modello in scala di grigi sono [European Robin Erithacus rubecula](https://commons.wikimedia.org/wiki/File:European_Robin_Erithacus_rubecula.jpg) ed [European robin (Erithacus rubecula)](https://commons.wikimedia.org/wiki/File:European_robin_(Erithacus_rubecula).jpg). Nessuna delle due è inclusa nell’APK. Il test strumentale usa il martin pescatore della copertina già presente nel progetto.

### Riproduzione

I pesi hanno licenza AGPL-3.0 secondo la [scheda dell’autore](https://huggingface.co/synthet/eye-pose-v0). La licenza del modello è in `app/src/main/assets/bird-eye-agpl-3.0.txt`. Il motore ONNX Runtime per Android 1.25.1 è distribuito con [licenza MIT](https://github.com/microsoft/onnxruntime/blob/v1.25.1/LICENSE). Le foto di addestramento hanno condizioni proprie e restano fuori dal pacchetto. Verificare le condizioni di distribuzione prima di pubblicare l’app.

Scaricare [eye_pose_v0.pt alla revisione usata](https://huggingface.co/synthet/eye-pose-v0/resolve/3025db2b961e2e0c611bcb7d13f179a5d5d085f2/eye_pose_v0.pt) in una cartella di lavoro come `eye.pt`. Con Python 3.13, PyTorch 2.12.0 CPU, torchvision 0.27.0, ultralytics 8.4.236, onnx 1.23.2, numpy 2.3.5 e onnxruntime 1.27.0 eseguire `scripts/export-bird-eye.py` dalla cartella dei pesi. Lo script verifica l’impronta del checkpoint prima di leggerlo, esporta un modello statico ONNX FP32 opset 17 e confronta i risultati con PyTorch. L’impronta di `bird-eye.onnx` è registrata in `app/src/main/assets/asset-manifest.json`.

### Verifica sul telefono

Conservare la medesima lente e illuminazione. Con e senza priorità occhio, confrontare più panoramiche e soste sullo stesso posatoio. Osservare la latenza del mirino e il tempo di riaggancio. Verificare poi i casi di occhio nascosto, ramo davanti al capo e due soggetti vicini. La latenza di inferenza su PC o emulatore non misura la fluidità sul realme.

### Misura di fluidità del 13 dicembre 2026

Il test comparativo della build 40 è stato eseguito separatamente su Pixel 2 virtuale Android 36 x86_64, con rendering software. Una superficie a 640 × 480 ripete lo stesso ritaglio del martin pescatore con cadenza massima di 30 fps. Il test misura dal disegno sulla superficie di ingresso fino alla lettura del fotogramma prodotto da `FusionRenderer` e all’aggiornamento del tracciamento. Include la chiamata asincrona al rilevatore. Esclude il sensore fisico, l’interfaccia completa e le variazioni di temperatura. Dopo 70 fotogrammi di riscaldamento sono stati confrontati quattro blocchi da 150.

| Priorità occhio | Fotogrammi/s | Mediana per fotogramma | 95º percentile | Oltre 33,33 ms | Analisi della rete |
| --- | ---: | ---: | ---: | ---: | ---: |
| Spenta | 28,87 | 11,54 ms | 16,50 ms | 1 | 0 |
| Attiva | 28,95 | 11,42 ms | 16,25 ms | 0 | 18 |
| Attiva | 28,94 | 11,11 ms | 14,86 ms | 0 | 19 |
| Spenta | 28,77 | 11,08 ms | 15,20 ms | 2 | 0 |

La differenza osservata tra le medie, 28,94 fps con la funzione attiva e 28,82 fps con la funzione spenta, rientra nelle piccole variazioni del test. Non dimostra un aumento di velocità. Le 37 analisi sui 300 fotogrammi con funzione attiva hanno restituito il punto atteso sullo stesso soggetto. La fase di riscaldamento con il modello attivo ha registrato 25,43 fps e cinque superamenti di 33,33 ms. Manca una prova a freddo comparabile con modello spento. In due esecuzioni del test strumentale dedicato, la creazione del rilevatore ha impiegato 233 e 565 ms e la mediana delle cinque inferenze a caldo è stata di 33 ms in entrambi i casi.

Per replicare la prova, in una copia separata dei sorgenti inserire `eye-benchmark.kt` in `app/src/androidTest/kotlin/it/faunavia/app/`. Con l’ambiente Android del progetto eseguire `./gradlew :app:pixel2Api36DebugAndroidTest -Pandroid.testInstrumentationRunnerArguments.class=it.faunavia.app.EyeBenchmark -Pandroid.testoptions.manageddevices.emulator.gpu=swiftshader_indirect`. Cercare il tag `FaunaviaEyeBench` nei log. La verifica generale `verifyAll` usa il progetto standard senza il test aggiuntivo. Per ottenere l’APK destinato al realme usare `./gradlew :app:assembleDebug -PfaunaviaArm64=true`.

## Scatto con il volume e ricerca sul campo nella build 41

### Una misura separata dal mirino stabilizzato

Per decidere se il dettaglio è sufficiente usiamo la luminanza della superficie originale della fotocamera prima della fusione. Il renderer affianca alla miniatura di movimento un ritaglio 96 × 96 alla risoluzione nativa dell’anteprima. Una sola lettura GL raccoglie entrambi. Il tracciamento verifica che il punto corrente sia ancora dentro il ritaglio. Un salto oltre il margine, un cambio di identità e una misura vecchia invalidano la verifica. Le analisi dei punti e dei gradienti avvengono fuori dal thread dell’interfaccia.

Il punteggio confronta i gradienti a due scale attorno all’occhio, controlla il contrasto, la distribuzione delle direzioni e il rumore. I riferimenti per il confronto a più scale e la stima del rumore sono [Zhuo e Sim](https://www.sciencedirect.com/science/article/pii/S003132031100094X) e [Immerkær](https://www.sciencedirect.com/science/article/pii/S1077314296900600). La formula e le soglie sono sperimentali. Il verde richiede almeno due campioni distinti a distanza massima di 150 ms, sopra 0,55 e vicini al massimo recente. Un riflesso, il contorno della palpebra o una piuma possono incidere sul risultato.

Con priorità attiva il volume attende fino a 6 s. Appena viene confermato il primo occhio, l’attesa resta vincolata al suo identificatore. Un nuovo riconoscimento può confermarlo, senza sostituirlo con una diversa selezione. Per autorizzare la richiesta servono anche l’assenso della fotocamera quando disponibile e un intervallo continuo di stabilità sull’occhio e sul campo (200 ms con binocolo, 400 ms con cannocchiale). Al momento di inoltrare la richiesta viene ricontrollata la freschezza della misura entro 120 ms. In raffica o fusione il controllo riguarda l’inizio della serie. Tra richiesta ed esposizione il soggetto può comunque muoversi.

Il microfuoco parte solo durante l’attesa e sulle lenti che consentono il controllo manuale con ritorno all’AF continuo. Confronta la mediana di tre letture della posizione iniziale con le posizioni adiacenti disponibili, distanti il 2,5% della corsa fino a 0,15 diottrie sulle lenti calibrate. Ogni misura richiede la lente ferma e lo stesso timestamp della texture. La posizione scelta dev’essere verificata con un nuovo fotogramma. Dopo 450 ms senza una base valida o 1500 ms complessivi la ricerca lascia il controllo all’AF. Un blocco esplicito dell’utente resta prioritario. La possibilità di regolare il fuoco dipende dalle chiavi [Camera2 per la distanza](https://developer.android.com/reference/android/hardware/camera2/CaptureRequest#LENS_FOCUS_DISTANCE) e dai [risultati della lente](https://developer.android.com/reference/android/hardware/camera2/CaptureResult#LENS_STATE) disponibili sul dispositivo.

### Prova ripetibile del 13 dicembre 2026

Il [benchmark aggiornato](eye-benchmark.kt) aggiunge allo stesso protocollo a 640 × 480 la misura del ritaglio, il controllo dell’occhio e la decisione di scatto con AF simulato pronto. Verifica la catena dal rendering alla decisione. L’emulatore non muove una lente reale e non produce un originale in questa prova.

Il primo tentativo misurava un raggio di 10 pixel e restituiva 0,479 sull’occhio riconosciuto del martin pescatore. Nessuna autorizzazione in due prove. Aumentando il raggio minimo a 18 pixel, includendo il contorno dell’occhio, la misura è risultata 0,850 a soglia invariata. In entrambi i blocchi attivi la simulazione ha autorizzato lo scatto. La scelta va ancora provata con occhi di dimensioni diverse e con luce scarsa.

| Analisi aggiuntive | Fotogrammi/s | Mediana | 95º percentile | Oltre 33,33 ms | Misure valide dell’occhio |
| --- | ---: | ---: | ---: | ---: | ---: |
| Spente | 28,85 | 11,19 ms | 18,27 ms | 3 | 0 |
| Attive | 29,07 | 11,17 ms | 14,15 ms | 0 | 144 |
| Attive | 28,92 | 11,08 ms | 13,87 ms | 0 | 144 |
| Spente | 28,98 | 11,91 ms | 15,90 ms | 0 | 0 |

Il riscaldamento con il modello attivo ha prodotto 24,70 fps su 70 fotogrammi e sei superamenti di 33,33 ms. A caldo la media è 28,99 fps con le analisi e 28,91 fps senza. Le oscillazioni sono piccole in questa singola prova. Rimangono da misurare sul realme l’avvio a freddo, la latenza del sensore, il movimento reale della lente, la risoluzione massima e il riscaldamento dopo un uso prolungato.

### Ricerca di animali fuori vista

Il segnale ambra controlla differenze locali persistenti dopo compensazione del movimento globale sulla griglia di analisi. Servono tre variazioni consecutive. Una panoramica, i cambiamenti diffusi e una registrazione mancante interrompono l’analisi. Un segnale può corrispondere a foglie o riflessi e non controlla il bersaglio dello scatto. Le [specifiche del realme 16 Pro+](https://www.realme.com/it/realme-16-pro-plus-5g/specs) indicano sensore della temperatura del colore e telecomando IR. Manca una termocamera per distinguere il calore degli animali.

**Ascolta** usa [BirdNET v2.4](https://zenodo.org/records/15050749) con [conversione ONNX](https://huggingface.co/tphakala/BirdNET-v2.4) e nomi italiani quando presenti. Powered by BirdNET (https://birdnet.cornell.edu/). Il modello e le etichette sono distribuiti con licenza [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Consultare i [metadati e le prove su audio reale](bird-audio/field-call-model.json) per origine, versione, licenze e limiti. Nessuna registrazione di prova viene distribuita nell’APK.

Il microfono alimenta un buffer circolare di 8 s. Un solo flusso di inferenza legge gli ultimi 3 s completi, ricampionati a 48 kHz, a intervalli di almeno un secondo. Se il modello è occupato si passa direttamente alla finestra più recente. Una proposta compare a partire da 0,55 oppure a partire da 0,32 su due finestre senza sovrapposizione. La vibrazione facoltativa richiede un riscontro ripetuto e un punteggio corrente di almeno 0,55. Le ipotesi scadono dopo 7 secondi di audio senza conferme. I punteggi non sono percentuali di certezza. La posizione e la stagione non filtrano i risultati.

Le soglie costituiscono un punto di partenza. La [valutazione internazionale delle impostazioni di BirdNET](https://onlinelibrary.wiley.com/doi/full/10.1111/ibi.70013) e il [lavoro di Singer e colleghi sulle serie temporali](https://www.nw-fva.de/fileadmin/nwfva/publikationen/pdf/singer_2024_aggregated_time-series_features_boost_species-specific.pdf) motivano la cautela sulla generalizzazione e l’uso di riscontri ripetuti. Le prove locali su 18 estratti hanno incluso una specie poco plausibile per l’Europa ai primi posti e diversi richiami mancati. Le annotazioni e i campioni non consentono di stimare l’accuratezza a Milano. La registrazione richiede un’azione esplicita e conserva soltanto il frammento scelto. Nessuna ipotesi viene registrata come osservazione.

## Build 42 · Volume immediato, sagome e orientamento acustico

Il primo evento di pressione del volume richiede l’esposizione a Camera2 senza attese software per il fuoco o la stabilità. Restano i tempi del sensore. Il salvataggio dei singoli JPEG e DNG procede in ordine su un esecutore dedicato con due posti. Il secondo può iniziare appena sono arrivati immagine ed eventuali metadati RAW del primo. La fotocamera occupata rifiuta pressioni ulteriori per evitare uno scatto manuale su una scena successiva.

In modalità singola, con Priorità occhio e analisi disponibili, la pressione apre anche una finestra di due secondi. Il rilevatore può agganciare il primo occhio vicino alla zona originale. Dopo l’aggancio la richiesta resta associata alla stessa traccia. Durante un piccolo sobbalzo del volume nei primi 140 ms può mantenere il modello dell’occhio già agganciato. I fotogrammi durante il sobbalzo non valgono come tempo stabile. Serve una nuova corrispondenza entro 450 ms. Un cambio di direzione prolungato, una rotazione dello schermo, la perdita della traccia o un tocco per cambiare soggetto interrompono la richiesta opzionale. È una verifica visiva locale e non garantisce di distinguere due uccelli quasi sovrapposti.

Per lo scatto aggiuntivo servono due letture recenti della nitidezza sull’occhio, fuoco e luce pronti e stabilità contemporanea di occhio e scena per 200 ms con il binocolo o 400 ms con il cannocchiale. Se l’occhio è già nitido si evita di iniziare una ricerca del fuoco. Prima di inviare la richiesta alla fotocamera si ricontrollano la scadenza, i dati di fuoco ed esposizione e l’età del campione, al massimo 120 ms. In JPEG si può confrontare la nitidezza dei ritagli nei due file se l’occhio era già visibile. In DNG la preferenza deriva dal mirino. Il risultato va verificato sui file originali.

### Sagome ferme e poco contrastate

La ricerca usa [NanoDet di OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/object_detection_nanodet), distribuito con la [licenza](../app/src/main/assets/nanodet-license.txt) e gli hash nel [manifest](../app/src/main/assets/asset-manifest.json). Il modello copre la classe uccello e alcune classi di mammiferi. L’app mostra un solo riquadro di possibile presenza. Dopo un tentativo senza esito prova a rafforzare il contrasto locale su una copia della miniatura. Richiede due riquadri concordi compensando il movimento della scena. I colori provengono dalla stessa lettura GL della luminanza, prima della fusione. Il lavoro di inferenza usa un thread in background, scarta campioni troppo vecchi e riduce la cadenza quando il calcolo richiede più tempo. Nel mirino l’analisi delle sagome lascia la precedenza all’occhio, al punto scelto e allo scatto.

Il test Android del modello incluso nell’APK ha trovato l’uccello intero, la sua versione ridotta su un fiume e, dopo l’aumento del contrasto, una sovrapposizione con opacità 72/255 (circa 28%). Ha escluso il fiume vuoto prima e dopo l’elaborazione. La prova include una rotazione di 90°. Con un’immagine statica, sull’emulatore, l’avvio ha richiesto 107 ms e l’inferenza mediana 161 ms su cinque tentativi. I tempi riguardano il lavoro in background. Per valutare il mimetismo reale servono immagini diverse, inclusi uccelli fermi tra i rami e scene simili senza uccelli.

### Prova del mirino del 13 dicembre 2026

Il [benchmark ripetibile](eye-benchmark.kt) invia il martin pescatore della copertina al renderer a 640 × 480, con obiettivo di 30 fps. Dopo 120 fotogrammi di riscaldamento esegue quattro blocchi da 150. Per mettere sotto carico il sistema, nei due blocchi attivi mantiene contemporaneamente le ricerche di occhio e sagoma anche dopo l’aggancio. L’esposizione è simulata a 8 ms con fuoco pronto. La prova misura il tempo dall’invio al completamento della lettura della visualizzazione e della decisione sul fotogramma, senza attendere la fine delle inferenze asincrone.

| Analisi aggiuntive | Fotogrammi/s | Mediana | 95º percentile | Oltre 33,33 ms | Fotogrammi con sagoma confermata |
| --- | ---: | ---: | ---: | ---: | ---: |
| Spente | 29,03 | 17,13 ms | 24,22 ms | 0 | 0 |
| Attive | 28,87 | 15,87 ms | 25,12 ms | 1 | 53 |
| Attive | 28,98 | 16,62 ms | 23,65 ms | 0 | 53 |
| Spente | 29,06 | 15,52 ms | 24,67 ms | 0 | 0 |

In entrambi i blocchi attivi l’occhio era visibile in 144 fotogrammi su 150. La simulazione ha autorizzato lo scatto aggiuntivo e il rilevatore di sagome ha riconosciuto il soggetto in tre inferenze su tre per blocco. Un primo tentativo con una compilazione concorrente ha avuto un blocco a 27,21 fps e nessuna conferma di sagoma nei due blocchi di circa cinque secondi. È importante ripetere la prova a telefono caldo. Le misure sono dell’emulatore API 36 e non stabiliscono la fluidità a piena risoluzione sul realme.

### Orientarsi con i richiami

Da Ascolta si può scegliere una delle ipotesi BirdNET. La scansione confronta tre settori a −40°, 0° e +40° rispetto al dorso del telefono all’avvio, poi li percorre a ritroso. Ogni misura richiede almeno tre secondi di registrazione disgiunti, con la stessa specie dominante, orientamento stabile e segnale sufficiente. Il confronto usa il contrasto dei suoni rispetto al fondo nelle finestre audio. La confidenza del classificatore serve per selezionare la specie. Il [vettore di rotazione relativo](https://developer.android.com/develop/sensors-and-location/sensors/sensors_position#sensors-pos-gamerot) e i [tempi di acquisizione](https://developer.android.com/reference/android/media/AudioRecord#getTimestamp(android.media.AudioTimestamp,%20int)) permettono di scartare i tratti di rotazione.

Solo lo stesso settore con almeno 3 dB di vantaggio in entrambi i passaggi produce una direzione suggerita. La soglia è sperimentale. Microfono omnidirezionale, regolazione automatica del guadagno, echi, vento, richiami intermittenti o individui diversi possono alterare il risultato. L’indizio dura al massimo 20 s e non misura posizione o distanza. Per una verifica sul campo, segna prima la direzione di un cantante visibile e fermo. Ripeti la scansione da più orientamenti annotando anche i tentativi senza esito.
