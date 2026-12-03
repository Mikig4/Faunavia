# Riconoscimento di specie su CEB e WABAD

La [raccolta di registrazioni da telefono](RACCOLTA-TELEFONI-10K.md) documenta gli originali per lo sviluppo, la provenienza delle identificazioni e i richiami con tempi annotati.

Il [confronto della testa segmentata sui 39 telefoni storici](TESTA-SEGMENTATA-39.md) riporta i recuperi sulla finestra integra e sul solo tratto di sovrapposizione, con i falsi eventi sugli stessi 400 controlli Warblr.

La [prova delle mappe acustiche senza rete neurale](MAPPE-ACUSTICHE-39.md) cerca 70 specie nei 39 originali interi e negli stessi 400 controlli, con picchi temporali verificabili e il grafico della cincia mora.

La [prova DRASDIC con esempi da altre registrazioni](DRASDIC-39.md) usa 75 riferimenti sugli stessi 439 originali e verifica quali rilevamenti cadono durante la sovrapposizione.

Il [test degli ingressi su altri telefoni](TEST-INGRESSI-TELEFONI.md) raccoglie 171 originali telefonici con riferimenti di specie, 1.101 annotazioni temporali e 1.115 clip annotati senza uccelli. Alla soglia 0,25 BirdNET e la testa riaddestrata riconoscono le stesse 8 seconde specie su 19 al tempo annotato. I falsi scendono da 96 a 95 in 67,06 minuti. [Catalogo degli audio](onset_catalogue.jsonl) · [Riconoscimento su un nuovo file](recognize_phone.py)

La [replica con 2.099 finestre aggiuntive](TEST-TESTA-DATI-ESTESI.md) confronta BirdNET, la testa precedente e quella riaddestrata su nuovi telefoni. Rispetto a BirdNET la nuova testa embedding recupera due seconde specie in più su 80 file e aggiunge cinque falsi allarmi in 30,04 minuti di audio telefonico senza uccelli.

[Tabelle dei risultati](RISULTATI.md). Esperimento del 18 novembre 2026, eseguito su CPU Windows. [Risultati BirdNET+ 3.0 e Perch 2.0](results-v3.json) · [Predizioni](predictions-v3.jsonl) · [Risultati BirdNET 2.4 e Perch 2.0](results.json) · [Predizioni](predictions.jsonl). Il campo bn identifica la versione BirdNET della relativa esecuzione. Ogni riga identifica un file e un intervallo di cinque secondi, le specie annotate, i primi tre suggerimenti di ogni modello sull'audio originale e sulla copia disturbata, e l'identificatore del rumore utilizzato.

## Registrazioni

- [Central European Birds, Martin e collaboratori](https://zenodo.org/records/21821133). Archivio e CSV di test con annotazioni forti. Sono utilizzate le righe con stato valid. Audio ambientale e annotazioni CC BY 4.0.
- [WABAD, Pérez-Granados e collaboratori](https://zenodo.org/records/20513304). Campione geografico di convenienza scelto prima dell'inferenza per dimensione scaricabile e varietà di ambienti. COU (Francia), MILLAN (Spagna), SD (Canada), EMP (Brasile), HUAP (Cina), DEVA (Nuova Caledonia), OIO (Guinea-Bissau). La selezione dei file richiede almeno una riga nel CSV aggregato per la registrazione. Audio e annotazioni CC BY 4.0.
- [ESC-50, Karol J. Piczak e contributori Freesound](https://github.com/karolpiczak/ESC-50). Per vento, pioggia e motori si usano i primi tre file in ordine lessicografico di ciascuna categoria. Identificatori e impronte in [inputs.json](inputs.json). La raccolta è distribuita sotto CC BY-NC 3.0. Il repository di Faunavia contiene solo predizioni e riferimenti ai file.

## Confronto

Confronto principale tra BirdNET+ v3.0 Global 12K ([ONNX FP32 ufficiale, 13 novembre 2026](https://zenodo.org/records/24162518)) e Google Perch v2 ([conversione ONNX FP32](https://huggingface.co/tphakala/Perch-v2)). Entrambi ricevono gli stessi campioni mono a 32 kHz, cinque secondi per inferenza. Il confronto storico usa BirdNET GLOBAL 6K v2.4, Cornell e Chemnitz ([conversione ONNX FP32](https://huggingface.co/tphakala/BirdNET-v2.4)). Questa versione riceve i primi e gli ultimi tre secondi a 48 kHz, con un secondo in comune. Per ogni classe viene preso il massimo dei due punteggi. Tutti i classificatori sono globali, senza adattamento, filtro locale o stagionale.

Una griglia di cinque secondi senza sovrapposizione definisce le finestre. Per ciascun file e ciascuna delle due condizioni presenti si sceglie per hash una finestra: una sola specie annotata oppure almeno due specie con versi sovrapposti per almeno 100 ms. La verità di riferimento comprende tutte le specie che vocalizzano nella finestra. Separatamente, tre finestre per file sono scelte per hash senza guardare le etichette, anche in assenza di eventi. Le finestre comuni ai due campioni vengono elaborate una volta. Le porzioni finali più brevi di cinque secondi sono escluse.

Per ogni finestra, un hash sceglie un rumore da ESC-50. Dopo la conversione in mono e il ricampionamento, il rumore aggiunto ha lo stesso valore efficace dell'intera registrazione originale (rapporto di potenza 0 dB). Se necessario si riduce il livello della miscela per evitare saturazione. La voce del singolo uccello può essere più debole o più forte rispetto al fondo. Il protocollo misura la risposta a questi nove esempi di disturbo.

L'esito top-1 è corretto quando il primo suggerimento è tra le specie annotate. Il recupero nei primi tre è la quota di specie annotate presenti nei primi tre suggerimenti, mediata per finestra. Il confronto nativo mantiene tutte le classi di ciascun modello, compresi suoni ambientali e altri animali. Il controllo a vocabolario comune limita la graduatoria alle specie identificabili per nome scientifico in entrambi i modelli e nella [tassonomia eBird](https://github.com/CornellLabofOrnithology/auk). Le sostituzioni ortografiche e tassonomiche prima della graduatoria sono elencate in evaluate.py. Nel conteggio finale report.py riconcilia anche i nomi pertinenti con lo stesso codice di specie eBird nelle edizioni storiche consultate, elencati in [evaluation-names.json](evaluation-names.json). Le graduatorie JSONL rimangono quelle registrate in inferenza. Il controllo a vocabolario comune usa la lista fissata prima del confronto, che comprende 9.474 specie per BirdNET 3.0 e Perch o 6.133 per BirdNET 2.4 e Perch. Nel controllo stratificato tutte le specie della finestra devono appartenere al vocabolario comune. Gli intervalli al 95% descrivono la differenza Perch meno BirdNET su finestre appaiate, con 4.000 ricampionamenti per registrazione entro ciascuno strato. Siti, repertori e rumori restano quelli del campione.

Per il confronto dei falsi allarmi, ogni finestra del campione uniforme può produrre una proposta tra le specie comuni, oppure nessuna se il punteggio massimo è sotto soglia. Separatamente per dataset, modello e condizione, si conta quante proposte corrette si ottengono permettendo al massimo una proposta errata al minuto di audio campionato. La soglia viene ricavata sul campione stesso per descrivere un punto della curva. Per scegliere una soglia operativa servirebbe una calibrazione su registrazioni distinte. Un errore tassonomico, una specie presente ma omessa dagli annotatori o udibile solo nella traccia ESC-50 possono risultare come falsi positivi.

## Riproduzione

L’[audit della separazione](AUDIT-SEPARAZIONE.md) verifica le maschere NMF, l’estrattore temporale e Bird-MixIT, e confronta metodi per recuperare la seconda specie su registrazioni da telefono.

La [prova di Bird-MixIT con limite ai punteggi](MIXIT-TELEFONI.md) calibra la soglia su quattro telefoni e misura sugli altri sei quante seconde specie riconosce e quanti falsi suggerimenti produce.

La [ricerca sui metodi di altri ambiti](METODI-TRASVERSALI.md) confronta ripetizioni nello stesso minuto, riconoscimento guidato da esempi e rilevamento di eventi simultanei. Include un controllo sui 16 casi mancati da BirdNET nel test LG.

Il [test dei richiami ripetuti](RICHIAMI-RIPETUTI.md) verifica il confronto locale su 158 registrazioni, incluse 34 nuove sessioni LG e 15 file italiani, e misura cosa succede togliendo il secondo uccello da una miscela controllata.

La [ricerca sui filtri in frequenza e sulla testa BirdNET](FILTRI-E-TESTA.md) confronta i metodi per seguire un richiamo debole, conta le coppie guadagnate e perse con il passa-alto e descrive come allenare un classificatore su registrazioni da telefono.

Il [protocollo di addestramento della testa](PROTOCOLLO-TESTA.md) specifica feature, controlli con e senza la seconda voce, ruolo dei modelli di Markov e criteri per la verifica su nuovi telefoni italiani.

Il [confronto delle teste addestrate su nuovi telefoni](TEST-TESTA-TELEFONI.md) misura il recupero della focale, della seconda specie e i falsi suggerimenti al minuto, con cross-validation per gruppi e test finale a uso singolo.

La [prova sui telefoni](TELEFONI.md) confronta BirdNET con e senza attenuazione del fondo su vocalizzazioni naturalmente sovrapposte, con risultati per la seconda specie e il dettaglio dei casi italiani.

L'[esperimento di estrazione per specie](ESTRAZIONE.md) ricostruisce una traccia mono per ogni candidata e misura sia la fedeltà del suono su miscele controllate, sia il riconoscimento su telefoni e registrazioni ambientali.

Il [test dell'estrattore temporale addestrato](ESTRATTORE-TEMPORALE.md) misura quante seconde specie si recuperano e quanti falsi suggerimenti si producono su 48 nuove registrazioni, dopo la calibrazione su altri dispositivi.

Il [fine-tuning di BirdNET+ 12K](FINE-TUNING.md) aggiorna la testa nativa con audio registrati dopo la pubblicazione dei pesi e verifica il risultato anche su 41 ulteriori registrazioni da telefono.

Il [secondo esperimento](ADATTAMENTO.md) misura filtraggio, adattamento degli embedding di BirdNET+ 3.0 e separazione a quattro sorgenti. Il rapporto contiene i comandi per riprodurlo e distingue i campioni usati nei due confronti.

Scaricare gli URL di inputs.json in una cartella, conservando i nomi locali e verificando gli SHA-256. Il test è stato eseguito con Python 3.13.12, NumPy 2.3.5, SciPy 1.17.1, SoundFile 0.14.0 e ONNX Runtime 1.27.0.

```sh
python evaluate.py CARTELLA_INPUT predictions.jsonl
python report.py predictions.jsonl
python evaluate.py CARTELLA_INPUT predictions-v3.jsonl --birdnet 3.0
python report.py predictions-v3.jsonl
```

Lo script report.py ricalcola il rapporto dai risultati versionati, senza audio, pesi o rete. Le fonti documentano le etichette umane. La completa indipendenza delle registrazioni dal preaddestramento dei pesi distribuiti rimane da verificare.
