# Riconoscimento offline di Faunavia 0.27.0

Il 16 dicembre 2026 la build 46 ha superato **12 nuove prove JVM e 3 nuove prove Android**. Le prove Android hanno usato un Pixel 2 virtuale con Android API 36 e architettura x86_64. Ciascuna prova attiva la modalità aereo sull’emulatore, disattiva il Wi-Fi, attende che Android segnali l’assenza di una rete predefinita e ricontrolla la rete alla fine. Le impostazioni precedenti vengono ripristinate anche se un’asserzione fallisce.

## Che cosa è stato verificato

| Funzione | Prova | Risultato osservato |
|---|---|---|
| Confronto tra modelli | Ritagli del martin pescatore a sei risoluzioni comprese tra 32 e 44 pixel di larghezza | Almeno una prima lettura incerta ha attivato il modello europeo. Entrambi hanno indicato *Alcedo atthis*. |
| Conflitti e nomi | Risposte discordanti, cambio di genere scientifico, richiamo recente o scaduto, soggetti diversi | Il disaccordo netto blocca il suggerimento. Il solo specialista richiede un riscontro nel mirino. |
| Ricerca di soggetti piccoli | Uccello ridotto su uno sfondo fluviale di 640 × 480 pixel, due letture distinte | Il riquadro ha incluso il punto atteso. L’analisi ha seguito lo stesso martin pescatore su entrambi i fotogrammi. |
| Ricerca manuale | Due riquadri simulati, punto selezionato sul secondo soggetto, spostamento della fotocamera | La ricerca ha seguito il soggetto toccato e ha scartato l’aggancio dopo lo spostamento. |
| Analisi del video | MP4 di 6 secondi, immagine del martin pescatore dal secondo 2 al 4, audio AAC di colombaccio | Il video ha prodotto una proposta visiva per il martin pescatore e una voce **Solo audio** per il colombaccio. Il fotogramma scelto apparteneva al tratto visibile. |
| Diario e foto | Salvataggio dalla galleria e nuova analisi della foto salvata | La bozza è rimasta da identificare. La foto di 320 × 240 pixel è stata associata alla stessa bozza e riconosciuta. Il video ha mantenuto lo stesso hash. Un risultato antecedente al ripristino simulato non ha potuto aggiungere un’altra foto. |
| Casi limite | Video senza audio, finestra audio inferiore a tre secondi, fotogrammi duplicati o poco nitidi, due individui simili, intervalli separati | I messaggi per l’audio assente o corto sono comparsi senza inventare richiami. Le prove sulla logica hanno scartato i voti duplicati o deboli e separato le tracce. |

## Verifica completa

La suite `verifyAll` senza filtri, eseguita con Gradle in modalità offline, è terminata in 36 minuti e 38 secondi. Ha superato 13 test sui dati di riferimento, 310 test JVM e 221 test Android, per un totale di **544 test**. Le 15 prove nuove sono comprese nel totale. L’elenco dei 221 metodi dichiarati coincide con il rapporto Android. Nessun errore, fallimento o test escluso. Superati anche i quattro controlli visivi, Android Lint e i controlli di formattazione e architettura.

Il primo controllo di formattazione nella cartella di lavoro aveva incluso tre XML di ricerca esterni ai sorgenti. La suite completa è stata eseguita in una copia isolata, senza modificare quegli XML. Sono stati confrontati 356 file di codice, risorse e configurazione tra il progetto e la copia di verifica, senza differenze.

## Materiale e riproducibilità

L’immagine del martin pescatore proviene dalla risorsa locale `river_cover`. La traccia di colombaccio proviene dalla [registrazione XC919293 di Carlo Fracasso](https://xeno-canto.org/919293), già nel catalogo locale del progetto con licenza CC0. L’estratto tra 3 e 9 secondi è stato convertito in mono a 44,1 kHz. Il [manifest del campione](../app/src/androidTest/assets/recognition/manifest.json) riporta i due hash SHA-256. Il campione è presente soltanto nell’APK di test. I sei modelli ONNX e i tre elenchi di etichette controllati sono identici tra il pacchetto usato sull’emulatore e l’APK ARM64 della build 46.

I test sono nelle classi [OfflineRecognitionTest](../app/src/test/kotlin/it/faunavia/app/offline-recognition-test.kt), [DigiscopingAnimalScoutTest](../app/src/test/kotlin/it/faunavia/app/digiscoping-animal-scout-test.kt), [MediaRecognitionTest](../app/src/test/kotlin/it/faunavia/app/media-recognition-test.kt) e [OfflineRecognitionDeviceTest](../app/src/androidTest/kotlin/it/faunavia/app/offline-recognition-device-test.kt).

Con la toolchain e le dipendenze già presenti, il comando PowerShell per la verifica mirata è

```powershell
. .\scripts\android-env.ps1
.\gradlew.bat :app:testDebugUnitTest :app:pixel2Api36DebugAndroidTest --offline --no-daemon '-Pandroid.testInstrumentationRunnerArguments.class=it.faunavia.app.OfflineRecognitionDeviceTest'
```

Il primo rapporto Android mirato conteneva una sola prova. Il rapporto successivo riporta tutte e tre le prove previste, senza errori, fallimenti o esclusioni. Per contare i risultati fa fede il file `TEST-pixel2Api36.xml`. Il codice di uscita di Gradle da solo può nascondere omissioni.

## Limiti

Il filmato è una sequenza controllata costruita per il test. Il richiamo è stato scelto per verificare il percorso di un segnale riconoscibile. Queste prove verificano casi specifici e non stimano l’accuratezza su specie, ambienti o telefoni diversi. Restano da misurare la risposta del mirino, il consumo e la temperatura sul realme. Nei filmati lunghi il campionamento può perdere apparizioni brevi.
