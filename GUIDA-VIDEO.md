# Registrare, rivedere e allegare un video

## Registrare dal mirino

1. Apri **Digiscoping** da Viaggi o dalla galleria di un ricordo. Tocca **Video** accanto allo scatto. Puoi usarlo anche senza binocolo.
2. Scegli l’obiettivo e orienta il telefono. Se vuoi registrare i suoni, tocca **Mic no** e consenti il microfono. **Mic sì** indica che hai scelto di includere l’audio. La ricerca dei versi nel mirino si interrompe quando cambi modalità.
3. Premi il cerchio rosso o uno dei due tasti **Volume**. Il tempo in alto e il quadrato rosso indicano che la registrazione è iniziata. Puoi ancora toccare un dettaglio per mettere a fuoco. Durante la ripresa l’obiettivo rimane quello scelto.
4. Premi il quadrato o un tasto **Volume** per fermarti. Anche il passaggio in secondo piano chiude la ripresa. Attendi la conferma di salvataggio. Una ripresa interrotta prima dei primi fotogrammi potrebbe essere troppo breve per produrre un video.
5. Tocca **Apri** per rivedere l’ultimo video o **Foto** per tornare allo scatto. L’originale MP4 si trova nella galleria del telefono, in `Movies/Faunavia` su Android 10 e successivi oppure nella cartella scelta su Android 8 e 9.

Per conservare una copia privata, usa **Salva nel diario**, **Salva nel viaggio** o **Salva nel ricordo**. Il comando dipende da dove hai aperto la fotocamera. Se il ricordo ha già un video, puoi sostituirlo esplicitamente dalla galleria del ricordo. Per un video oltre 100 MB, salva prima il ricordo e scegli uno spezzone con i passaggi seguenti.

Faunavia richiede fino a 1080p a 30 fotogrammi al secondo, con ripiego su dimensioni inferiori secondo l’obiettivo. Il telefono gestisce la stabilizzazione video disponibile. Le correzioni aggiuntive del mirino, i riquadri e i nomi delle specie restano sullo schermo. L’orientamento del file segue quello scelto all’avvio. Lo spazio libero e il limite di circa 2 GiB possono far terminare la ripresa in anticipo.

## Allegare un video dalla galleria o ritagliarlo

1. Salva l’avvistamento oppure il ricordo **Da identificare**.
2. Apri **Foto e video**, quindi **Aggiungi video**. Il selettore Android accetta un solo video.
3. In **Scegli lo spezzone**, sposta i due cursori per impostare inizio e fine. I tempi e la durata selezionata sono visibili; **Riproduci spezzone** prova il tratto scelto, **Pausa** lo ferma.
4. Premi **Salva spezzone**. Il video viene preparato sul dispositivo, mantenendo l’audio se presente e lasciando intatto l’originale. Tieni aperta l’app durante la preparazione.
5. Se la copia supera 100 MB, accorcia la selezione e riprova. L’errore conserva i cursori e l’eventuale video già salvato. **Interrompi preparazione** torna alla selezione; **Annulla** chiude senza sostituire l’allegato.
6. **Riproduci video** apre la copia privata. **Sostituisci video** sceglie un nuovo originale: il precedente resta collegato fino al salvataggio completo del nuovo spezzone. **Rimuovi video** richiede conferma e conserva testo e foto.

Ogni ricordo contiene al massimo un video, oltre alle foto. Identificare una bozza conserva il video; rimuovere il viaggio scollega il ricordo senza cancellarlo. La selezione e il lavoro in corso sopravvivono alla ricreazione dell’Activity. Dopo la terminazione del processo si rilegge soltanto la copia già salvata: un’importazione incompleta richiede una nuova selezione.

## Riconoscere gli animali nel video

1. Dopo aver salvato una copia nel Diario, nel viaggio o nel ricordo, premi **Analizza** accanto ad **Apri**. Per un video già salvato entra nel **Diario**, apri il ricordo e scegli **Foto e video** oppure **Apri richiami e foto**, poi **Analizza video e audio**.
2. Puoi interrompere l’analisi con **Annulla**. Faunavia usa soltanto il file locale e i modelli installati. Per ascoltare i richiami serve una traccia con almeno tre secondi di audio. Il microfono resta spento durante l’analisi.
3. Per ogni possibile avvistamento controlla il nome, l’intervallo e l’area evidenziata. L’app confronta posizione, dimensioni e aspetto tra immagini vicine. Cerca almeno due fotogrammi distinti con la stessa identificazione, scarta le zone povere di dettaglio e sceglie un’immagine nitida. Un soggetto che esce e rientra può generare più risultati. Il numero di risultati non indica quanti animali c’erano.
4. **Stessa specie anche in audio** indica un richiamo compatibile nello stesso intervallo. Può provenire da un altro individuo. **Solo audio** indica un richiamo senza un riscontro visivo corrispondente. Per esempio, un merlo che canta fuori campo può apparire separatamente da un pettirosso ripreso in primo piano.
5. Seleziona **Salva fotogramma nel ricordo** per aggiungere una foto privata dell’intero fotogramma, senza il riquadro. Il video resta intatto. Le proposte non cambiano la specie nel Diario.

L’app esamina fino a quattro fotogrammi per intervallo di tre secondi e fino a 40 intervalli distribuiti lungo il filmato. Nei video lunghi restano tratti senza analisi, anche nell’audio. Un passaggio molto rapido può sfuggire. Se sai quando è comparso il soggetto, prova con uno spezzone più breve. Il tempo mostrato parte dall’inizio della copia salvata.

Con **Ambiente del ricordo** puoi confrontare le ipotesi con il luogo delle riprese senza ripetere l’analisi. La posizione e la data sono quelle del ricordo. Il confronto con il diario esclude il ricordo stesso e gli avvistamenti successivi. Vedi [come interpretare gli indizi](GUIDA-FASE-10.md#come-leggere-gli-indizi-ambientali).

**Possibile richiamo in sottofondo** indica una seconda specie suggerita dal segnale originale e ricontrollata su bande di frequenza diverse. Due voci nei medesimi tre secondi possono anche essersi alternate. La compressione del video può rendere un verso meno riconoscibile. Non vengono creati nuovi file audio.

Il [controllo aggiuntivo dei richiami acuti](research/riconoscimento-offline-48.md) è automatico. Se la traccia ha una frequenza di campionamento inferiore a 12 kHz resta disponibile il controllo precedente.

## Privacy e limiti

- Nessun upload, account o permesso generale sulla galleria. Un provider del selettore può richiedere rete per recuperare un originale remoto; Faunavia lavora poi sulla copia temporanea locale.
- Originali fino a 2 GiB, copiati temporaneamente nello spazio privato; durata leggibile fino a sette giorni e dimensioni fino a 8192 pixel per lato. Serve spazio per l’originale più lo spezzone e una riserva; il messaggio di spazio insufficiente conserva i dati esistenti.
- Copia finale MP4 con video H.264 e audio AAC, fino a 100 MiB (indicati come 100 MB nell’interfaccia). Il taglio ricodifica i fotogrammi, senza conservare parti precedenti nascoste tramite edit list. La qualità può differire dall’originale.
- Metadati originali, inclusa la posizione GPS, rimossi dal muxer. Nessun invio alle diagnostiche di piattaforma di Media3. Dimensioni, durata, SHA-256 e percorso privato sono salvati in Room.
- Preparazione annullabile, limite di cinque minuti per tentativo. Formati o codec non supportati dal dispositivo producono un errore recuperabile; nessuna promessa di supporto universale a HDR o formati proprietari.
- I file temporanei e le copie non collegate più vecchi di 24 ore possono essere rimossi al successivo accesso ai video. I video collegati sono esclusi dalla pulizia.

## Backup e compatibilità

Room 11 aggiunge `observation_videos` e `draft_videos` con una chiave primaria per ricordo e cancellazione a cascata; migrazione non distruttiva da Room 10. La conversione bozza → avvistamento trasferisce il video nella stessa transazione del ricordo e delle foto.

Il backup formato 3 include tutti i video collegati, con dimensione e hash. Il ripristino valida anche la leggibilità e i metadati del video, pubblica copie complete in directory nuove e sostituisce il database in una transazione. File mancanti o danneggiati impediscono un’esportazione incompleta. Restano leggibili formato 2/Room 10 e formato 1/Room 8–9; le prove dei reader precedenti usano fixture sintetiche, non trasferimenti reali da telefoni precedenti. Un backup con video richiede questa versione o una successiva compatibile. Il limite complessivo dell’archivio resta 2 GiB e il ZIP non è cifrato.

## Verifica

I test `MemoryVideoTest` verificano taglio all’interno di un GOP con fotogrammi sintetici colorati, audio, rimozione GPS, originale invariato, sostituzione, rollback, identificazione, riapertura, cancellazione, errori e backup. `MemoryVideoUiTest` esercita il selettore reale, i cursori, l’anteprima, la ricreazione e la rimozione. `VideoModelsTest` verifica intervalli, percorsi privati e dimensione massima.

Il gate completo è `verifyAll --no-daemon`, con esito e limiti registrati in [[35 - Video privati e taglio]]. Le prove Android usano un emulatore API 36; resta utile una prova sul telefono con i formati e le dimensioni dei propri video.

## Riferimenti tecnici

- [Sessioni e richieste Camera2](https://developer.android.com/media/camera/camera2/capture-sessions-requests).
- [Registrazione con MediaRecorder](https://developer.android.com/reference/android/media/MediaRecorder).
- [Stabilizzazione in Camera2](https://developer.android.com/reference/android/hardware/camera2/CaptureRequest#CONTROL_VIDEO_STABILIZATION_MODE).
- [Media3 Transformer](https://developer.android.com/media/media3/transformer).
- [Taglio e trasformazioni](https://developer.android.com/media/media3/transformer/transformations).
- [API Media3 1.10.1](https://github.com/androidx/media/tree/1.10.1).
