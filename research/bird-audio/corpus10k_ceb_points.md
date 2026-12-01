# Finestre annotate CEB train_soundscape

Il sottoinsieme ambientale di addestramento CEB v1.1 pubblica 18.469 FLAC in 23 gruppi di progetto e 62.298 annotazioni deboli di Ralph Martin. Le annotazioni e l'audio hanno licenza CC BY 4.0. Il CSV riporta almeno due codici eBird in 4.558 file. In 2.984 di quei file almeno una riga comprende due o più codici, per 5.070 finestre con più specie indicate nella stessa annotazione. Questi sono conteggi del CSV integrale, con MD5 verificato sul deposito. [Edizione CEB v1.1](https://zenodo.org/records/21821133) · [CSV originale](https://zenodo.org/records/21821133/files/train_soundscape.csv?download=1)

Il manifesto preserva gli estremi pubblicati, il loro punto medio calcolato, i margini effettivi, i taxa, i tipi di vocalizzazione e lo stato della riga. La descrizione generale indica un margine di 2,5 s per lato e il CSV riporta anche larghezze diverse. Lo stato `10s_adjusted` identifica 4.244 finestre assegnate convenzionalmente da 2,5 a 7,5 s. Gli estremi e i punti medi sono riferimenti di annotazione debole. Ingressi, durata naturale e durata della sovrapposizione richiedono annotazioni temporali dedicate. [Dizionario delle annotazioni](https://zenodo.org/records/21821133/files/schema.json?download=1)

I percorsi `TRnnn/nnnnnn.flac` individuano i membri pubblicati. Il prefisso `TRnnn` identifica il gruppo di progetto e il deposito non fornisce l'identità delle sessioni madri. Il supplemento non contribuisce alla soglia degli originali indipendenti. Il manifesto distingue inoltre gli eventuali PCM identici, verifica le finestre rispetto alla durata decodificata e registra gli hash SHA-256 di FLAC e PCM. Gli originali FLAC sono conservati in `%LOCALAPPDATA%\Faunavia\datasets\uccelli-10k\ambientali\ceb-points\audio`. [Riepilogo dei FLAC effettivamente decodificati](corpus10k_ceb_points_summary.json)

L'archivio ufficiale è un TAR.GZ di 46.546.155.778 byte. Zenodo consente il recupero a intervalli di byte. Il trasferimento di prova dall'edizione v1.1 ha ricevuto 2.718.464 byte in 120 s, mentre quello via API dell'edizione v1 ha ricevuto 1.519.568 byte in 45 s. Le due release dichiarano lo stesso MD5 dell'archivio e le prove hanno verificato 8.192 byte sovrapposti identici. Una connessione di 197 s si è interrotta a 3.818.784 byte. Alle velocità misurate l'archivio completo richiederebbe circa 16–28 giorni a connessione continua. È stato utilizzato un solo trasferimento d'archivio alla volta. [CEB v1.1](https://zenodo.org/records/21821133) · [CEB v1](https://zenodo.org/records/20762099)

L'estrazione normale decomprime un prefisso contiguo. Il recupero mirato riparte da un blocco DEFLATE interno individuato in una sezione scaricata. L'estrattore convalida il checksum dell'intestazione TAR e accetta un file soltanto se tutti i byte, intestazione compresa, coincidono in due decompressioni inizializzate con dizionari distinti. Verifica inoltre l'MD5 dei campioni nell'intestazione FLAC. Il manifesto distingue la provenienza da prefisso e da sezione mirata e registra per quest'ultima l'intervallo, il bit di ripresa e l'hash del blocco scaricato. Una prova locale su `TR001/000003.flac` ha restituito lo stesso SHA-256 dell'estrazione dal prefisso.

Il recupero mirato ha acquisito `TR001/000026.flac`, con audio decodificato per 60,096 s. Ralph Martin indica *Strix aluco* e *Erithacus rubecula* nella finestra debole da 38,29 a 43,76 s. Il punto medio calcolato è 41,025 s e i margini sono di 2,735 s per lato. Il FLAC è disponibile nella cartella locale e la prova della sua acquisizione è nel manifesto. [Inventario dei FLAC verificati](corpus10k_ceb_points.jsonl.gz)

## Ripresa

Lo script accoda risposte `206` con l'intervallo e la dimensione attesi dopo il controllo dei byte sovrapposti, quindi estrae i membri completi. Il controllo dell'MD5 integrale richiede il file intero. Il riepilogo riporta i byte esaminati e il manifesto elenca i file già decodificati. Le sezioni conservate con nome `train_soundscape.range-<offset>.gz.part` vengono verificate assieme al prefisso.

```powershell
python -B research/bird-audio/corpus10k_ceb_points.py fetch --previous-release --additional-mib 96 --budget-seconds 180
$env:PYTHONPATH = Join-Path $env:TEMP 'faunavia-bird-eval/lib'
python -B research/bird-audio/corpus10k_ceb_points.py extract
```
