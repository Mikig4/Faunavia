# Testa segmentata sui 39 originali telefonici storici

La testa conserva tutte le 30 seconde specie già riconosciute da BirdNET e aggiunge il beccafico nella finestra storica. Quel recupero rimane anche silenziando la sovrapposizione. La cincia mora emerge invece solo quando si fornisce al modello l’intervallo simultaneo annotato. **Nessuno dei nove casi persi viene recuperato sia sulla registrazione integra sia usando soltanto la sovrapposizione.**

| Misura | BirdNET+ 3.0 | Testa segmentata |
|---|---:|---:|
| Seconda specie nella finestra storica integra | 30/39 | 31/39 |
| Dei 9 mancati da BirdNET, riconosciuti sulla finestra integra | 0/9 | 1/9 |
| Dei 30 trovati da BirdNET, conservati sulla finestra integra | 30/30 | 30/30 |
| Dei 9 mancati, riconosciuti ascoltando solo l’intervallo simultaneo | 0/9 | 1/9 |
| Dei 30 già trovati, riconosciuti ascoltando solo l’intervallo simultaneo | 13/30 | 15/30 |

## I due casi che spiegano la differenza

Ogni coppia riporta il punteggio di BirdNET seguito da quello della testa. Per queste due specie le rispettive soglie congelate sono 0,25 e 0,30.

| Registrazione e seconda specie | Intervallo comune | Finestra integra | Solo intervallo comune | Solo audio esterno nella stessa finestra |
|---|---:|---:|---:|---:|
| XC264198 · beccafico (*Sylvia borin*) | 1,50–2,11 s | 0,232 / **0,335** | 0,002 / 0,003 | **0,410 / 0,517** |
| XC821946 · cincia mora (*Periparus ater*) | 1,63–3,53 s | 0,133 / 0,258 | 0,214 / **0,418** | 0,004 / 0,007 |

Il tratto esterno alla sovrapposizione basta a identificare il beccafico. Per la cincia mora la testa riconosce la specie dal solo tratto comune di 1,90 s, ma sull’audio integro il punteggio rimane sotto soglia. Occorre quindi conoscere i tempi annotati per ottenere quel riconoscimento con questa procedura. La testa assegna un punteggio a cinque secondi di audio. Il silenziamento misura quanto basta il segnale conservato e può cambiare il punteggio anche per effetto del contesto acustico. [Decisioni e punteggi per tutti i file](segmented-historical.json)

## Falsi allarmi sugli stessi 400 controlli Warblr

| Misura su 67,06 minuti annotati senza uccelli | BirdNET+ 3.0 | Testa segmentata |
|---|---:|---:|
| Falsi eventi di specie | 96 | 95 |
| Falsi eventi al minuto | 1,432 | 1,417 |
| File con almeno un falso evento | 82/400 | 80/400 |

La testa elimina tutti gli allarmi in sei file e ne introduce in quattro che BirdNET lasciava silenziosi. A livello di eventi produce un allarme in meno in otto file, uno in più in sette e lo stesso numero negli altri 385. Il saldo è un solo evento in meno sull’intero pannello.

## Come riprodurre il confronto

1. Usare il [blocco dei pesi e delle soglie](segmented-lock.json), il modello BirdNET+ FP32 e gli originali indicati nei manifest [dei positivi](phone-xc.json) e [dei negativi](onset_panel.json). Lo script controlla l’impronta di tutti i file audio, del modello e delle risorse congelate. Si applica la testa con soglia 0,30 alle classi adattate e BirdNET con soglia 0,25 alle altre. Sei dei nove casi persi appartengono a classi adattate.
2. Eseguire `python research/bird-audio/segmented_historical.py --phones PERCORSO_ORIGINALI --noise PERCORSO_WARBLR` dall’ambiente Python del benchmark. La directory dei negativi deve contenere `holdout/warblr`. Per i 39 positivi si usa la stessa finestra storica centrata sulla sovrapposizione, con gli stessi campioni per entrambi i modelli. Tutte le specie proposte da BirdNET nelle finestre integre coincidono con il [riferimento storico](birdcode-phone-results.json).
3. La prova temporale conserva solo l’intersezione tra le due annotazioni, silenziando gli altri campioni prima del ricampionamento, senza cambiare il guadagno. La durata mediana dell’intersezione è 1,24 s. In XC1184492 dura 7,56 s e si copre l’intero intervallo con finestre aggiuntive, contando il file una volta. Come controllo complementare si silenzia la sola intersezione nella finestra storica. [Codice della prova](segmented_historical.py)
4. Nei negativi si ripetono le 1.177 finestre storiche consecutive, compresa l’ultima frazione di ogni registrazione. Si conta una volta la stessa specie attiva in finestre adiacenti. Gli insiemi di specie proposti da BirdNET coincidono finestra per finestra con le [predizioni archiviate](onset_predictions.jsonl.gz). Un secondo conteggio sulle decisioni esportate ha verificato riconoscimenti, eventi e file interessati.

È un confronto retrospettivo sugli stessi esempi usati per confrontare i metodi precedenti. Nessuno dei 439 originali coincide per identificatore o impronta di file con quelli del pannello della testa segmentata. Per 28 dei 39 positivi il nome dell’autore corrisponde a un gruppo presente nello sviluppo della testa.

<details>
<summary>Verifiche delle convenzioni del progetto</summary>

1. Accessi da interfaccia a provider esterni — non applicabile alla prova locale.
2. Provenienza, data, licenza e qualità — mantenute nei manifest sorgente, con identificatori e impronte nel risultato.
3. Ripristino dopo errori di rete — non applicabile all’inferenza offline.
4. Osservazioni e predizioni — le specie annotate e le proposte dei modelli sono distinte.
5. Nuovi asset multimediali — nessuno. La prova usa i file già censiti.
6. Geometria e ordinamento — non applicabile. Per i tempi sono state controllate le finestre archiviate e la copertura della sovrapposizione più lunga.

</details>
