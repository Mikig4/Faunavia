# BirdCODE sui 39 originali telefonici con due richiami sovrapposti

**BirdCODE recupera due dei nove casi persi, conserva 15 dei 30 già riconosciuti e localizza la seconda specie in 17/39 sovrapposizioni.** Nei due recuperi identifica entrambe le specie nello stesso frame. In XC1184492 trova *Laniarius major* insieme a *Cyanomitra olivacea*. Il picco della seconda specie è 0,751 a 6,38 s. In XC821946 trova la cincia mora (*Periparus ater*) insieme al picchio muratore (*Sitta europaea*), con picco 0,673 a 3,22 s. [Originale XC1184492](https://xeno-canto.org/1184492) · [Originale XC821946](https://xeno-canto.org/821946)

| Sistema e criterio temporale | Seconda riconosciuta su 39 | Recuperati dei 9 | Conservati dei 30 | Persi dei 30 |
|---|---:|---:|---:|---:|
| BirdNET+, finestra storica | 30 | 0 | 30 | 0 |
| Nostra testa calibrata, stessa finestra | 30 | 0 | 30 | 0 |
| BirdCODE, centro del frame nell’intersezione annotata | 17 | 2 | 15 | 15 |
| BirdCODE, stessa finestra storica di BirdNET | 23 | 2 | 21 | 9 |
| BirdCODE, qualunque punto della registrazione | 27 | 4 | 23 | 7 |

In sette dei 39 file BirdCODE riconosce **entrambe** le specie nello stesso frame dell’intersezione. BirdNET e la testa propongono entrambi i nomi in 26 finestre storiche. Accettando anche i frame di BirdCODE che toccano l’intersezione soltanto con un bordo, le seconde specie passano da 17 a 18. I due recuperi restano gli stessi.

### Cosa succede nei nove casi persi

| Originale | Seconda specie annotata | Picco BirdCODE nell’intersezione | Picco in tutto il file |
|---|---|---:|---:|
| XC1027029 | *Tesia superciliaris* | 0,032 | 0,858 |
| XC1184492 | *Laniarius major* | **0,751** | 0,751 |
| XC1190176 | *Bradypterus cinnamomeus* | 0,350 | 0,534 |
| XC1191054 | *Sylvia abyssinica* | 0,147 | 0,474 |
| XC264198 | *Sylvia borin* | 0,318 | 0,495 |
| XC746728 | *Turdus atrogularis* | 0,014 | 0,020 |
| XC778695 | *Cyanistes caeruleus* | 0,284 | 0,284 |
| XC807426 | *Turdus merula* | 0,091 | 0,255 |
| XC821946 | *Periparus ater* | **0,673** | 0,673 |

Il caso *Tesia superciliaris* mostra perché conta il tempo. Considerando il file intero si vedrebbe un punteggio di 0,858, ma nel tratto comune scende a 0,032. Un secondo caso, *Bradypterus cinnamomeus*, supera anch’esso soglia solo altrove. Tutte le decisioni usano i punteggi a precisione completa. [Serie di punteggi nell’intersezione e decisioni individuali](birdcode-phone-results.json)

## Falsi allarmi su telefono

**Sui 400 originali Warblr senza uccelli, 67,06 minuti, BirdCODE produce 185 falsi eventi contro 96 di BirdNET e 95 della testa calibrata.** La differenza fra BirdCODE e BirdNET è +89 eventi, pari a +1,33/min. L’intervallo al 95% della differenza, con 10.000 ricampionamenti appaiati per registrazione, è da +0,97 a +1,69/min. I falsi si distribuiscono anche su più file. [Conteggi per ciascun controllo](birdcode-phone-results.json)

| Sistema sulla griglia comune di 5 s | Falsi eventi | Falsi al minuto | File con almeno un falso su 400 |
|---|---:|---:|---:|
| BirdNET+ | 96 | 1,43 | 82 |
| Testa calibrata su BirdNET | 95 | 1,42 | 82 |
| Testa nativa riaddestrata su 859 audio | 99 | 1,48 | 84 |
| BirdCODE | 185 | 2,76 | 132 |
| Unione delle proposte di BirdNET+ e BirdCODE | 208 | 3,10 | 142 |

Con l’elaborazione predefinita del comando BirdCODE, che fonde eventi vicini e sopprime alcuni eventi sovrapposti, risultano **250 falsi eventi**. Contando i gruppi di frame consecutivi prima di questa elaborazione se ne ottengono 403. La tabella usa la stessa regola temporale per tutti i sistemi per rendere interpretabile il confronto. Alla sua soglia già congelata (0,25094664), la testa nativa riaddestrata replica sui 39 originali le proposte archiviate e trova le stesse trenta seconde specie. [Fine-tuning della testa nativa](FINE-TUNING.md) · [Elaborazione ufficiale di BirdCODE](https://github.com/earthspecies/sound-event-detection/blob/617c6408fdd1b56c3873ef2d17006ffbaee61783/src/sound_event_detection/inference/folder_cli.py)

**Decisione per Faunavia.** Terrei BirdNET+ come riferimento. Accettare ogni proposta di uno dei due sistemi porta le seconde specie da 30 a 32 su 39 nella finestra storica, con 112 falsi eventi aggiuntivi su Warblr. I due recuperi di BirdCODE sono anche localizzati nel tratto comune, quindi meritano attenzione per una verifica mirata. Le soglie dei modelli erano fissate prima del confronto. Il pannello positivo è storico e i negativi provengono da telefoni britannici. Un confronto su nuove sessioni a un budget di falsi fissato su dati di calibrazione separati resta aperto.

## Come leggere il confronto

I 39 file provengono da 33 recordisti in 18 paesi. Per ognuno abbiamo verificato lo SHA-256 e preso l’intersezione fra l’intervallo annotato della specie focale e quello della seconda specie. BirdCODE ha analizzato l’originale completo, senza filtri geografici o suggerimenti sui nomi. Contiamo un recupero quando il punteggio della seconda specie raggiunge 0,50 in almeno un frame il cui **centro** cade nell’intersezione, prima di qualsiasi fusione di eventi. Per contare la coppia richiediamo che entrambe superino soglia nello stesso frame. Tutti i 39 intervalli contengono almeno un centro. Il passo fra due centri è circa 132 ms. [Annotazioni](phone-xc.json) · [Implementazione e soglia pubblicata](https://github.com/earthspecies/sound-event-detection/tree/617c6408fdd1b56c3873ef2d17006ffbaee61783)

BirdNET+ 3.0 FP32 e la testa locale calibrata, variante `guarded` di `onset_weights.npz`, sono stati ricalcolati sul medesimo estratto storico di 5 s, più corto a fine file quando necessario. La soglia congelata è 0,25 per entrambi. Quel punteggio localizza la presenza entro la finestra. Per distinguere l’effetto della diversa risoluzione, abbiamo calcolato anche il massimo di BirdCODE nella finestra di BirdNET, mantenendo la soglia 0,50. I nove casi persi e i trenta riconosciuti sono definiti prima del confronto dalle predizioni BirdNET archiviate. [Audit originale](AUDIT-SEPARAZIONE.md) · [Definizione della testa](TEST-INGRESSI-TELEFONI.md)

Il controllo dei falsi usa tutti i 400 originali Warblr con assenza di uccelli annotata nel pannello telefonico, verificati per impronta. BirdCODE ha riascoltato ogni file e per BirdNET e la testa sono state rilette le predizioni congelate degli stessi file. Per il confronto principale si divide ogni file in finestre consecutive di 5 s e si uniscono finestre adiacenti che segnalano la stessa specie. Per BirdCODE una finestra è positiva se contiene il centro di almeno un frame sopra soglia. Il conteggio alternativo sugli eventi grezzi BirdCODE unisce solo frame consecutivi della stessa specie. Nei 39 file positivi le etichette sono parziali e ulteriori nomi proposti possono appartenere a uccelli realmente presenti. [Pannello e impronte](onset_panel.json) · [Predizioni dei riferimenti](onset_predictions.jsonl.gz)

Tutti i 39 bersagli hanno una classe BirdCODE. Per i nomi storici abbiamo verificato lo scricciolo nella tavola locale, e i trasferimenti di genere *Pseudoalcippe abyssinica* → *Sylvia abyssinica* e *Sphenocichla humei* → *Stachyris humei* nella checklist IOC. Il modello mantiene classi distinte per *P. atriceps* e *S. roberti*. [Tavola dei sinonimi](corpus10k_taxonomy_aliases.csv) · [Cambiamenti tassonomici IOC](https://www.worldbirdnames.org/updates/taxonomy/)

## Riproduzione

Il [programma di confronto](birdcode_phone.py) usa quattro comandi. `baseline` riproduce BirdNET e la testa calibrata. `tuned` controlla anche la testa nativa riaddestrata su 859 audio, con `--tuned-model` che indica l’ONNX esportato dello studio precedente. `birdcode` esegue il modello Earth Species Project. `summarize` rigenera [i risultati per registrazione](birdcode-phone-results.json). Tutti accettano `--phones` per gli originali del pannello XC/CEB, `--noise` per la radice del benchmark telefonico con `holdout/warblr`, `--models` per i file ufficiali BirdNET+, `--checkpoint` per BirdCODE e `--output` per i risultati intermedi per originale. I primi due comandi usano l’ambiente del benchmark BirdNET, il terzo quello pubblico di BirdCODE. La cartella checkpoint contiene `best_model.pt`, `labels.txt`, `config.json` e `convnext-config.json`. Quest’ultimo è il file `config.json` di ConvNeXt-base-224-22k. I pesi effettivi del backbone provengono dal checkpoint BirdCODE. [Pesi BirdCODE alla revisione usata](https://huggingface.co/EarthSpeciesProject/sed-birdcode/tree/fd16e12) · [Configurazione ConvNeXt](https://huggingface.co/facebook/convnext-base-224-22k/blob/main/config.json)

Il rilevatore lavora a 32 kHz con finestre interne da 5 s sovrapposte al 50%. La procedura carica tutti i parametri del checkpoint in modalità rigorosa, evita l’allocazione della testa temporanea scartata dalla factory degli autori e usa il loro codice di inferenza temporale. L’opzione locale `--gpu` calcola il confronto fra prototipi e il classificatore su Intel GPU in FP32 a blocchi, con OpenVINO 2026.4.1. Controlla l’accordo con PyTorch su rumore e silenzio, e ripete per intero in PyTorch le finestre con una decisione molto vicina a soglia. [Calcolo GPU e controllo numerico](birdcode_phone_gpu.py)

Su 39 originali positivi e tre controlli negativi verificati separatamente, il segnale mono risampionato coincide campione per campione con la funzione di caricamento ufficiale. Sui 716.072 punteggi dei due controlli numerici, GPU e PyTorch hanno avuto zero disaccordi di soglia e uno scarto massimo di 0,000000068. Sui picchi della specie focale e secondaria confrontabili in quattro registrazioni reali, lo scarto massimo è stato 0,00000024. Una seconda esecuzione del riferimento BirdNET e della testa calibrata ha riprodotto un JSON identico.
