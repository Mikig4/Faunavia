# BirdBox sui richiami che BirdNET ha perso

**Su nove errori di BirdNET, Just-Bird localizza quattro secondi richiami. Birds-With-Labels localizza e identifica correttamente uno di questi quattro, il beccafico (*Sylvia borin*) in XC264198.** Il suo riquadro va da 0,007 a 2,223 s, con confidenza 0,321 e IoU 0,599 rispetto all’annotazione. La simultaneità con la prima specie è annotata da 1,50 a 2,11 s. Negli altri otto file il modello con etichette non propone il nome bersaglio neppure cercandolo sull’intero originale. [Registrazione XC264198](https://xeno-canto.org/264198) · [Riquadri sui nove spettrogrammi](birdbox-nove-riquadri.png)

| Originale | Seconda specie annotata | Migliore IoU Just-Bird | Classe disponibile in Birds-With-Labels | Riquadro e nome corretti |
|---|---|---:|:---:|:---:|
| XC1027029 | *Tesia superciliaris* | **0,749** | No | — |
| XC1184492 | *Laniarius major* | 0,163 | No | — |
| XC1190176 | *Bradypterus cinnamomeus* | **0,643** | No | — |
| XC1191054 | *Sylvia abyssinica* | 0,415 | No | — |
| XC264198 | *Sylvia borin* | **0,676** | Sì | **Sì** |
| XC746728 | *Turdus atrogularis* | 0,161 | No | — |
| XC778695 | *Cyanistes caeruleus* | **0,825** | Sì | No |
| XC807426 | *Turdus merula* | 0,000 | Sì | No |
| XC821946 | *Periparus ater* | 0,365 | Sì | No |

In tutti e quattro i recuperi il riquadro generico copre in tempo il 100% dell’intervallo in cui le due voci sono simultanee. Per la cinciarella in XC778695 il riquadro copre 7,026–7,918 s e 5.076–7.759 Hz, con IoU 0,825 rispetto alla seconda voce e 0,004 rispetto alla prima. La specie è nel vocabolario, ma il modello con etichette la perde. Per *Tesia superciliaris* e *Bradypterus cinnamomeus* il localizzatore generico trova il richiamo mentre il riconoscitore non dispone della classe. [Registrazione della cinciarella](https://xeno-canto.org/778695)

| Criterio sui riquadri prima della fusione | Nove persi da BirdNET | Trenta già riconosciuti | Tutti i 39 |
|---|---:|---:|---:|
| Just-Bird, riquadro con IoU ≥ 0,50 | 4 | 16 | 20 |
| Birds-With-Labels, riquadro con IoU ≥ 0,50, qualunque classe | 1 | 8 | 9 |
| Birds-With-Labels, IoU ≥ 0,50 e specie corretta | 1 | 7 | 8 |
| Just-Bird, riquadro con IoU ≥ 0,25 | 6 | 22 | 28 |
| Birds-With-Labels, IoU ≥ 0,25 e specie corretta | 1 | 15 | 16 |

Con la fusione predefinita i quattro riquadri trovati sui nove e l’unico nome corretto rimangono gli stessi a IoU 0,50. Sull’intero pannello Just-Bird passa da 20 a 14 riquadri corrispondenti dopo la fusione, mentre i riconoscimenti con riquadro e nome corretti rimangono otto. Le finestre di BirdNET danno un voto di specie su 5 s; i risultati BirdBox richiedono anche la corrispondenza in frequenza.

## Falsi allarmi sugli stessi 400 controlli

I 400 file Warblr senza uccelli durano complessivamente 67,06 minuti. Con le soglie fissate prima del test, *Birds-With-Labels* assegna falsamente un nome di specie 355 volte contro 96 di BirdNET, un aumento di 259 eventi. La differenza è di +3,86 eventi/min (intervallo al 95% da +3,27 a +4,45, bootstrap appaiato su 10.000 ricampionamenti per file). Abbiamo ricontato in modo indipendente, direttamente dai riquadri, gli eventi generici e nominali di ciascun controllo. [Conteggi per registrazione](birdbox-phone-results.json)

| Sistema sulla stessa griglia di 5 s | Falsi eventi con un nome di specie | Eventi/min | File con almeno un falso su 400 |
|---|---:|---:|---:|
| BirdNET+ | 96 | 1,43 | 82 |
| Nostra testa calibrata su BirdNET | 95 | 1,42 | 82 |
| BirdCODE, prova precedente | 185 | 2,76 | 132 |
| BirdBox Birds-With-Labels | 355 | 5,29 | 233 |
| BirdNET+ e Birds-With-Labels, accettando i nomi da entrambi | 435 | 6,49 | 258 |

Con la semplice unione, il beccafico si aggiunge ai 30 riconoscimenti storici di BirdNET. Il costo è di **339 falsi eventi di specie in più** rispetto a BirdNET, distribuiti su **176 file in più**. Per la sola presenza di un uccello, *Just-Bird* genera 373 falsi eventi su 372 file e BirdNET 83 su 82, con la stessa regola temporale. Con il post-processing predefinito di BirdBox il numero di falsi nominali sulla griglia resta 355. Contando invece ogni riquadro restituito dal comando si ottengono 394 riquadri con un nome di specie.

Su questi dati terrei BirdNET per gli avvisi di specie e userei Just-Bird per individuare tratti da ispezionare nello spettrogramma. Un eventuale classificatore BirdNET applicato ai ritagli richiede una prova dedicata.

## Condizioni del confronto

Abbiamo eseguito entrambi i modelli BirdBox 2.1.0 su ciascuno dei 39 originali, dall’inizio alla fine e senza conoscere specie o intervalli durante l’inferenza. I nove casi persi sono quelli stabiliti prima della prova da BirdNET+ 3.0 FP32 alla soglia 0,25. Nel precedente confronto la testa calibrata trovava gli stessi 30 file. I 400 controlli Warblr con assenza di uccelli annotata hanno gli stessi ID, impronte e durata del test BirdCODE. [Pannello positivo](phone-xc.json) · [Pannello negativo](onset_panel.json) · [Riferimento BirdNET e BirdCODE](BIRDCODE-39.md)

**Che cosa conta come riquadro trovato.** Per tutti i 39 originali abbiamo recuperato le frequenze dei due richiami abbinando specie e tempi esatti all’annotazione di origine. Per i 31 originali CEB abbiamo usato le righe valide dell’edizione audio annotata. Per gli altri otto abbiamo usato le frequenze delle annotazioni Xeno-canto. Calcoliamo l’intersezione sull’unione (IoU) sull’intero riquadro in secondi e hertz. La proposta deve raggiungere IoU 0,50 con la seconda specie, aderire meglio al suo riquadro che a quello della prima e intercettare per un tempo positivo l’intervallo simultaneo. Il voto è uno per registrazione anche quando più finestre propongono lo stesso richiamo. Come controllo riportiamo anche IoU 0,25, soglia presente nelle valutazioni degli autori. L’IoU penalizza i frammenti di sillaba dentro annotazioni che racchiudono una frase. [Criteri di valutazione degli autori](https://github.com/birdnet-team/BirdBox/releases/tag/v2.1.0)

**Che cosa conta come specie giusta.** *Just-Bird* restituisce riquadri generici. *Birds-With-Labels* produce i propri riquadri e li assegna a una delle 632 specie oppure alla classe sconosciuta. Per il recupero nominale richiediamo che **lo stesso riquadro** soddisfi la regola geometrica e porti il codice della specie corretta. Più proposte anonime sullo stesso file danno comunque zero recuperi nominali. Abbiamo usato le soglie operative della release, 0,15 per *Just-Bird* e 0,20 per *Birds-With-Labels*, e NMS 0,70. Il risultato primario usa i riquadri prima della fusione fra finestre. Nel JSON sono disponibili anche gli esiti con la fusione predefinita. [Rilevatore e impostazioni](https://github.com/birdnet-team/BirdBox/blob/v2.1.0/docs/cli/detect-birds.md) · [Vocabolario ufficiale](https://github.com/birdnet-team/BirdBox/blob/v2.1.0/src/config.py)

**Come contiamo i falsi.** Sui negativi segnamo in quali finestre consecutive di 5 s è attiva ciascuna specie e contiamo un solo evento finché le finestre sono adiacenti. Per BirdBox un riquadro attiva le finestre con cui ha un’intersezione temporale positiva. Per calcolare i falsi nominali escludiamo la classe sconosciuta. Per confrontare i due rilevatori di presenza riduciamo anche le proposte di BirdNET a un unico segnale «uccello». Le etichette dei 39 positivi sono parziali. I falsi verificati provengono dai 400 negativi. [Risultati per originale](birdbox-phone-results.json)

## Riproduzione e limiti

Il [programma di confronto](birdbox_phone.py) usa i comandi `run`, `summarize` e `plot`. Riceve le cartelle `--source` (checkout BirdBox), `--weights` (i due file PyTorch FP32), `--phones` (audio, `ceb-xc.csv` e `candidates.json`), `--noise` (radice del precedente benchmark con `holdout/warblr`) e `--output` (risultati intermedi). L’inferenza verifica le impronte di pesi e audio, calcola lo spettrogramma una volta per entrambi i modelli e usa la decodifica ufficiale dei riquadri, senza filtri geografici. Su XC1027029 e XC264198 abbiamo ripetuto l’inferenza con l’interfaccia originale a singola finestra. Le 53 proposte dei due modelli hanno gli stessi codici, gli stessi estremi di frequenza e uno scarto inferiore a un microsecondo sui tempi.

Entrambi i modelli BirdBox hanno usato registrazioni annotate di Xeno-canto durante l’addestramento. L’indipendenza di ciascuno dei nostri 39 originali dal preaddestramento resta da verificare. I risultati sui negativi descrivono i telefoni britannici Warblr. [Dati e suddivisioni di addestramento dei due modelli](https://github.com/birdnet-team/BirdBox/blob/v2.1.0/docs/models-and-metrics/overview.md)
