# Foto private nel Diario

Salva un avvistamento o una bozza da identificare, poi apri **Foto (n)** nella sua riga e premi **Aggiungi foto**. Il selettore Android consente fino a cinque immagini per volta; puoi riaprirlo per aggiungerne altre. La chiusura senza selezione non cambia il ricordo. Sui dispositivi privi di Photo Picker AndroidX usa il selettore documenti, senza permessi generali sulla galleria.

La galleria mostra miniature, numero di foto e dimensioni della copia. **Apri foto** mostra la copia più grande; **Rimuovi foto** richiede conferma e conserva avvistamento, note e specie. Eliminare il ricordo elimina i suoi allegati privati. Eliminare un viaggio scollega i ricordi e conserva le foto.

Le bozze hanno la stessa galleria. Dopo la scelta di una specie accettata e **Conferma identificazione**, le foto appartengono all’avvistamento con lo stesso ID. La conversione è atomica: un errore conserva bozza e foto, senza duplicare il ricordo. Le bozze continuano a non contare come specie osservate.

## Scattare attraverso il binocolo

Apri **Viaggi → Digiscoping**, oppure **Digiscoping** dalla galleria di un ricordo. Centra l’oculare e tocca l’ingrandimento desiderato nella striscia degli obiettivi. Puoi scorrerla se contiene più opzioni. La scelta evidenziata è quella attiva. Le voci con **zoom** affidano l’ingrandimento ad Android e salvano in JPEG. Sugli obiettivi compatibili, tocca **JPEG** in alto a destra per passare a **RAW**.

Lo schermo resta acceso mentre usi il mirino. Sposta il telefono per cercare l’uccello. Il mirino segue il cambio d’inquadratura e attenua i piccoli tremolii. Se vuoi tenere l’uccello nella stessa posizione sullo schermo, tocca un dettaglio ben visibile del piumaggio. Compare una cornice sottile che diventa verde chiaro quando Faunavia riesce a seguirlo.

Per osservare attraverso l’oculare basta inquadrare. Faunavia sceglie una risoluzione di anteprima compatibile con l’obiettivo e il formato, fino a 1920 × 1440. Quando la scena resta abbastanza ferma e mostra dettagli riconoscibili, il mirino allinea e combina fotogrammi successivi per ridurre la grana. Le zone che cambiano usano il dettaglio più recente. Quando ruoti il telefono per seguire l’uccello, il mirino interrompe la fusione e la riprende automaticamente alla sosta successiva. Puoi provare l’effetto guardando la corteccia vicino a un uccello posato, poi seguendolo mentre si sposta.

Premi e rilascia **Volume +** o **Volume −**, oppure tocca il pulsante rotondo. Con la cornice attiva, Faunavia aspetta che il dettaglio resti abbastanza fermo per almeno un quinto di secondo e scatta nel formato selezionato. L’attesa può durare più di due secondi. Se Faunavia perde il soggetto, annulla lo scatto e torna all’inquadratura libera. Puoi toccare un altro dettaglio per cambiare soggetto o ritoccare la cornice per sganciarlo. Il quadratino al posto del pulsante di scatto annulla solo l’attesa.

In inquadratura libera Faunavia misura il tremolio della scena. Se dopo due secondi compare **Scatta subito**, un’altra pressione del volume scatta immediatamente. Il ritaglio che stabilizza il mirino e la cornice riguardano solo l’anteprima. La foto conserva il campo dell’obiettivo e dello zoom scelti.

Sul realme trovi gli originali in **Immagini/Faunavia**. Su Android 8 e 9 scegli la cartella prima di scattare.

## Copie e privacy

Da **Foto e video del ricordo** puoi scattare con la fotocamera di Faunavia, chiuderla e premere **Scegli gli scatti**. Il DNG originale resta nella galleria del telefono.

Se il selettore foto non mostra il RAW, tocca **Scegli RAW da File** e seleziona il DNG. Faunavia ricava un JPEG per il diario dall’immagine o dalla sua anteprima incorporata. Il backup di Faunavia contiene questa copia privata e la sua miniatura. Se il telefono non riesce a leggere il DNG, puoi selezionare una versione JPEG.

L’app importa solo le immagini scelte dalla persona. Gli originali rimangono invariati nel selettore; non sono caricati su servizi esterni. La copia nell’area privata `noBackupFilesDir/photos` è un JPEG con lato massimo 2048 pixel, orientamento applicato ai pixel, qualità 85 e miniatura fino a 320 pixel. I metadati originali, inclusi GPS, data/camera ed EXIF, non vengono ricopiati. Sono registrati percorso relativo privato, SHA-256 della copia, byte, tipo, larghezza/altezza, orientamento normalizzato e percorso della miniatura. Nessun URI originale resta in Room.

L’importazione accetta DNG fino a 128 MiB e altre immagini fino a 32 MiB. La decodifica campionata accetta immagini fino a 100 milioni di pixel. Servono almeno 48 MiB liberi all’avvio e spazio per il file in ingresso più 16 MiB per generare le copie. I file originali temporanei restano privati e sono rimossi al termine. I residui di un arresto improvviso vengono rimossi alla successiva apertura di una galleria dopo 24 ore, soltanto se nessun riferimento Room li usa.

## Errori e recupero

- **Accesso scaduto/revocato:** seleziona di nuovo la foto. Le copie già importate non dipendono dalla disponibilità dell’originale.
- **Immagine troppo grande, non supportata o corrotta:** scegli una versione più piccola o un’altra immagine. Il ricordo testuale è già salvato.
- **Spazio insufficiente:** libera spazio e riprova. Un fallimento prima del collegamento Room rimuove i nuovi file parziali; non modifica il ricordo.
- **Copia mancante o hash diverso:** la galleria mostra un messaggio esplicito. Puoi rimuovere il riferimento o aggiungere di nuovo l’immagine. Una miniatura mancante usa la copia principale valida.
- **Errore di cancellazione dei file:** il riferimento viene rimosso prima dei file; un messaggio segnala la pulizia incompleta. La recovery successiva ritenta i residui vecchi e non collegati.

La ricreazione dell’Activity conserva la galleria aperta e il lavoro foto in corso tramite ViewModel. Dopo una nuova apertura del processo, metadati e copie completate si rileggono dal database e dall’area privata. Se il processo termina durante l’importazione, ripeti la selezione. Per recuperare i ricordi e le copie private su un altro dispositivo usa il backup di Faunavia. La disinstallazione rimuove l’archivio privato dell’app.

## Verifica ripetibile

```powershell
. scripts/android-env.ps1
.\gradlew.bat verifyAll --no-daemon
```

La suite F10 include metadati e path nel dominio, migrazione Room 7→8, persistenza/riapertura, hash, EXIF e otto orientamenti, immagini grandi, URI revocati, copie corrotte/mancanti, spazio e rollback, conversione/eliminazione di bozze, recovery e galleria Compose. Le prove UI usano foto sintetiche e il Photo Picker reale via UI Automator sul dispositivo gestito API 36; il rapporto finale registra gli esiti effettivi. Per gli errori della toolchain seguire `GUIDA-GRADLE-LOOPBACK.md`. Il gate non sostituisce una prova su telefono fisico.
