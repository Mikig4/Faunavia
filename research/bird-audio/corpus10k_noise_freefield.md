# Controllo di assenza avicola Freefield1010

Le annotazioni umane della Bird Audio Detection Challenge DCASE 2018 assegnano l'assenza di voci di uccelli a 5.755 dei 7.690 estratti di Freefield1010. Un ID Freesound già documentato negli esperimenti di Faunavia è stato escluso prima della selezione. Il controllo si applica ai soli estratti etichettati `hasbird=0`. Il campo dispositivo resta sconosciuto dove manca un riferimento esplicito. Gli estratti sono standardizzati in WAV PCM mono a 44,1 kHz e durano dieci secondi. [DCASE, Task 3](https://dcase.community/challenge2018/task-bird-audio-detection) · [Fonte e criteri di acquisizione](https://arxiv.org/abs/1309.5275) · [CSV delle annotazioni](https://ndownloader.figshare.com/files/10853303)

Il software recupera i membri richiesti dallo ZIP64 DCASE e controlla il loro CRC. Il mirror pubblico DagsHub permette il trasferimento di singoli WAV. Tutte le copie vengono salvate in `%LOCALAPPDATA%\Faunavia\datasets\uccelli-10k\negativi\freefield1010\audio` dopo confronto MD5 con l'indice Soundata. L'inventario registra SHA-256 del WAV e dei campioni PCM e deduplica usando ID Freesound e le impronte disponibili per i pannelli precedenti. L'archivio dei metadati originali fornisce autore Freesound, licenza originale e tag liberi per ciascun ID. La release DCASE indica CC BY 4.0 come licenza di distribuzione. [Archivio DCASE](https://archive.org/details/ff1010bird) · [Mirror WAV](https://dagshub.com/kingabzpro/Bird-Audio-Detection-challenge) · [Indice Soundata](https://zenodo.org/records/11176811) · [Metadati Freesound archiviati](https://archive.org/details/freefield1010)

BirdNET+ 3.0 Global 12K elabora due finestre contigue di cinque secondi per file a 32 kHz. Sono registrate le proposte del gruppo `Aves` con probabilità almeno 0,25. Due proposte dello stesso taxon in finestre adiacenti contano come un evento. Il riferimento rimane l'annotazione umana del clip. I punteggi descrivono le divergenze del modello rispetto a quel riferimento. I risultati si applicano all'inventario di download riportato nel riepilogo. La copertura di Freefield1010 nel preaddestramento dei pesi resta ignota. [Modello BirdNET+ 3.0](https://zenodo.org/records/24162518)

Tutti i 5.754 WAV nuovi sono stati verificati e valutati, per 959 minuti e 11.508 finestre. BirdNET+ ha proposto 240 eventi in 213 clip, pari a 0,250 eventi al minuto. Le etichette più frequenti sono *Passer domesticus* (17), *Mellisuga helenae* (14) e *Turdus merula* (11). [Riepilogo per taxon](corpus10k_noise_freefield_score_summary.json)

In FF1010-1043 il modello propone *Passerina cyanea* con 0,494 tra 5 e 10 secondi. Il record Freesound ha tag relativi a una moto in transito. I tag liberi appartengono alla registrazione originale e possono descrivere suoni esterni all'estratto DCASE. Il manifesto conserva entrambi i riferimenti per la revisione. [Registrazione Freesound 1043](https://freesound.org/s/1043/) · [Proposte BirdNET per file](corpus10k_noise_freefield_scores.jsonl.gz)

## File verificabili

- [Inventario dei WAV verificati](corpus10k_noise_freefield.jsonl.gz) e [riepilogo del trasferimento](corpus10k_noise_freefield_summary.json).
- [Proposte BirdNET per file](corpus10k_noise_freefield_scores.jsonl.gz) e [riepilogo per taxon](corpus10k_noise_freefield_score_summary.json).

## Confronto con Warblr

I manifesti di Faunavia coprono una sola volta ciascuno tutti i 1.955 negativi pubblici dei 8.000 clip Warblr di sviluppo. Le cinque fonti locali sono `head-warblr.json` (360), `head2-noise-test.json` (180), `head2-noise-development.json` (300), `onset_noise_test.json` (400) e `onset_noise_development.json` (715). DCASE rende disponibili anche i 2.000 WAV Warblr del set di valutazione. Gli autori hanno mantenuto private le etichette individuali e le release consultate pubblicano solo l'audio di quel set. [CSV Warblr di sviluppo](https://ndownloader.figshare.com/files/10853306) · [DCASE, Task 3](https://dcase.community/challenge2018/task-bird-audio-detection) · [Studio della challenge](https://doi.org/10.1111/2041-210X.13103)

## Riproduzione

`collect` individua i soli clip con etichetta 0 ancora mancanti. `inventory` verifica le copie locali e `score` usa il runtime ONNX, i pesi e il vocabolario della prova BirdNET+ di Faunavia.

```powershell
python -B research/bird-audio/corpus10k_noise_freefield.py collect
python -B research/bird-audio/corpus10k_noise_freefield.py inventory
$env:PYTHONPATH = Join-Path $env:TEMP 'faunavia-bird-eval/lib'
python -B research/bird-audio/corpus10k_noise_freefield.py score
```
