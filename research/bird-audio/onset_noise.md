# Negativi telefonici per il benchmark di onset

## Warblr con assenza annotata

Il corpus di sviluppo DCASE contiene 1.955 clip Warblr UK marcati `hasbird=0` da annotatori indipendenti da BirdNET. I manifest congelati dei due esperimenti precedenti coprono 840 ID distinti: 360 file di test v1, 180 di test v2 e 300 di sviluppo v2. Il nuovo piano assegna tutti i restanti 1.115 ID ordinandoli per SHA-256 con un seed fisso prima di estrarre qualsiasi feature. Assegna i primi 400 al test cieco, 125 a tune, 125 a calibration e 465 a train. I manifest registrano le esclusioni per ID, SHA-256 del WAV e SHA-256 del PCM con formato. Gli ID sono l'unità di raggruppamento disponibile. La fonte non pubblica identificativi di luogo, dispositivo o sessione. [DCASE 2018](https://dcase.community/challenge2018/task-bird-audio-detection) · [Warblr, CC BY 4.0](https://archive.org/details/warblrb10k_public)

Tutti i 1.115 WAV sono stati acquisiti e verificati. Il test cieco misura 67,06 minuti. Il controllo esatto su ID, WAV e PCM non ha rilevato duplicati fra le tre generazioni.

`onset_noise.py prepare` congela il piano, verifica i WAV e scrive i manifest `onset_noise_development.json` e `onset_noise_test.json`. Il test usa il pannello `Warblr-negative-v3`, con WAV originali in `%TEMP%/faunavia-onset-v3/holdout/warblr`. Il comando richiede i WAV Warblr del test v1 nella cache prevista per verificare le impronte PCM del confronto storico.

`onset_noise.py extract` rilegge solo il manifesto di sviluppo e controlla ogni ID contro il piano congelato. Genera `%TEMP%/faunavia-onset-v3/new-noise.npz` nello schema di `head_features`, con supervisione di assenza per `Aves` e stato ignoto per le altre classi. Lo sviluppo usa finestre adiacenti da cinque secondi e salta le code successive alla prima finestra se durano meno di 250 ms. I minuti della tabella misurano la durata dei file. Le finestre effettivamente estratte coprono 78,17, 20,84 e 20,90 minuti nei tre split. Il nuovo test elabora anche le code brevi, con lo stesso input per tutte le configurazioni. `onset_noise_confusions.json` registra specie, intervallo, punteggio nativo, etichetta di assenza indipendente e impronte WAV/PCM per ogni predizione di una specie di uccello con punteggio BirdNET+ 3.0 di almeno 0,25. Il tipo di rumore resta sconosciuto a livello di singolo clip. Una sequenza di finestre adiacenti della stessa specie e dello stesso clip conta come un evento ai fini di FP/min.

| Split | Clip | Minuti | Finestre | Proposte specie × finestra | Eventi falsi | FP/min |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Train | 465 | 78,58 | 969 | 131 | 103 | 1,31 |
| Tune | 125 | 20,96 | 258 | 50 | 43 | 2,05 |
| Calibration | 125 | 21,03 | 257 | 39 | 32 | 1,52 |
| Test cieco | 400 | 67,06 | — | — | — | — |

Le specie proposte più spesso nelle finestre di sviluppo sono *Erithacus rubecula* (33), *Columba palumbus* (27) e *Cyanistes caeruleus* (10). Il file NPZ contiene 1.484 finestre verificate e ha SHA-256 `21310c805e3638f4cb7c01410794f09d51e9057b49b2d4dee55f722449485c77`.

Il vettore facoltativo `noise_train_weight` suggerisce peso 2 per le finestre di train con almeno una predizione `Aves` a 0,25, peso 3 quando raggiunge 0,75 e peso 1 negli altri casi. Il peso incide solo se il chiamante lo applica esplicitamente alla loss di train. Tune e calibration mantengono peso unitario e conservano tutte le finestre. La selezione del test usa unicamente le etichette della fonte e l'ordinamento deterministico degli ID.

## Rumori con contesto documentato

I manifest `onset_noise_context_jspaw.json` e `onset_noise_context_tau.json` descrivono campioni contestuali, salvati sotto `%TEMP%/faunavia-onset-v3/noise-context`. Restano esclusi dal file di sviluppo e dal calcolo di FP/min. Entrambi riportano `aves_truth=unknown`.

- J-SpAW fornisce parlato originale da iPhone 8 registrato in una stanza tranquilla, con aria condizionata o con musica riprodotta. Il campione di 48 clip (1,85 minuti) usa 16 parlanti distinti per condizione, con le etichette verificate contro i metadati degli autori. L'uso è limitato alla ricerca non commerciale. [Protocollo e licenza J-SpAW](https://github.com/takamichi-lab/j-spaw/blob/main/README_en.md) · [Articolo J-SpAW](https://doi.org/10.21437/Interspeech.2025-352)
- TAU Mobile documenta scene urbane e il dispositivo di acquisizione. Il campione di 36 clip (6 minuti) usa solo i dispositivi fisici B e C (Samsung Galaxy S7 e iPhone SE), con tre ID di luogo distinti per ogni combinazione di dispositivo e scena selezionata. Le etichette descrivono l'ambiente e lasciano ignoti i singoli eventi acustici e la presenza di uccelli. La licenza originale per uso sperimentale non commerciale accompagna i WAV locali. [Manifesto e corpus TAU Mobile](https://zenodo.org/records/3819968) · [Specifiche dei dispositivi DCASE](https://dcase.community/challenge2021/task-acoustic-scene-classification)

Per aggiornare un campione contestuale, eseguire `onset_noise_context.py jspaw` o `onset_noise_context.py tau` con accesso di rete.

`onset_noise_context.py score` valuta solo i WAV contestuali con il ramo nativo di BirdNET+ 3.0 a soglia 0,25. Il file `onset_noise_context_scores.json` riporta per scena il tempo di registrazione, il numero di clip con proposte e gli eventi proposti per specie. Per ogni clip conserva gli intervalli e il punteggio massimo delle proposte, unendo finestre adiacenti della stessa specie. Le proposte descrivono l'uscita del modello in presenza del contesto documentato. Non stabiliscono se fossero presenti uccelli o se il rumore nominato abbia causato una singola proposta.

| Contesto documentato | Clip | Secondi | Eventi proposti |
| --- | ---: | ---: | --- |
| J-SpAW, parlato in stanza tranquilla | 16 | 35,82 | 0 |
| J-SpAW, parlato con aria condizionata | 16 | 37,08 | 0 |
| J-SpAW, parlato con musica | 16 | 38,01 | 0 |
| TAU, centro commerciale | 6 | 60 | 0 |
| TAU, autobus | 6 | 60 | 0 |
| TAU, strada pedonale | 6 | 60 | 0 |
| TAU, metro | 6 | 60 | 0 |
| TAU, strada a traffico medio | 6 | 60 | 1, *Quiscalus quiscula* |
| TAU, tram | 6 | 60 | 0 |

L'unica proposta compare tra 5 e 10 secondi nel file `street_traffic-vienna-178-5506-c`, registrato da iPhone SE. Il punteggio nativo è 0,32393 e la presenza di uccelli resta ignota.
