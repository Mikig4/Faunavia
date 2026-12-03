# Registrazioni Jeantet di specie con canti simili

Jeantet e Dufourq hanno selezionato 22 specie con canti simili e distribuzioni geografiche distinte. I file e le annotazioni sono raggruppati per registrazione Xeno-canto. Il manifesto contiene 967 ID, 22 specie e gli eventi della sola specie focale. Le finestre descrivono i confini tracciati dagli annotatori in Sonic Visualiser. I 29 eventi che partono dal primo campione hanno l'estremo sinistro censurato. [Deposito Jeantet](https://zenodo.org/records/7828148) · [Studio](https://doi.org/10.1016/j.ecoinf.2023.102256)

Lo ZIP di annotazioni e il CSV degli autori corrispondono ai rispettivi MD5 su Zenodo. I file Sonic Visualiser del deposito contengono 8.660 eventi. Il loader Earth Species Project pubblica 8.659 selezioni Raven, tutte con limiti identici alla corrispondente annotazione Sonic Visualiser. Per XC121169, il manifesto conserva anche la selezione finale da circa 61,695 a 63,878 s presente soltanto nel file originale. La descrizione del deposito riporta 6.537 occorrenze. I conteggi qui riportati sono quelli dei file effettivamente pubblicati. I nomi scientifici della specie focale coincidono fra CSV degli autori e Raven. Il manifesto preserva anche i valori di etichetta originari di Sonic Visualiser, inclusi campi vuoti e refusi. [File originali](https://zenodo.org/records/7828148) · [Raven Earth Species Project](https://projects.earthspecies.org/alp-data/1.12.0/datasets-available/#xenocantoannotatedjeantet23)

La directory centrale di `Audio.zip` contiene 965 MP3 e 2 WAV, organizzati in `Training` e `Validation`. Il manifesto registra i membri e i CRC originali. I WAV acquisiti provengono dal percorso a frequenza originale del loader Earth Species Project. Il trasferimento usa la generazione e l'MD5 pubblici di ogni WAV. Lo script decodifica l'audio, registra hash PCM e durata, e indica il rispetto dei limiti temporali per ciascun evento. Il CSV degli autori e i nomi dei file collegano le due distribuzioni all'ID Xeno-canto. Il manifesto conserva la licenza del deposito e la licenza individuale Xeno-canto dove disponibile nel catalogo Naturalis. [Indice dei file del deposito](https://zenodo.org/records/7828148) · [Codice del loader](https://projects.earthspecies.org/alp-data/1.9.0/reference/)

Gli originali degli autori vengono estratti da intervalli riprendibili di `Audio.zip`. La directory centrale fornisce l'offset del membro, la sua lunghezza e il CRC. Il manifesto registra la verifica individuale dopo decodifica. Per gli ID disponibili in entrambi i formati, i campi principali descrivono il file distribuito dagli autori. `wav_audio`, `wav_sha256` e i relativi campi tecnici continuano a identificare il WAV ALP. `annotations[].within_media` si riferisce al file principale e le due varianti conservano verifiche temporali individuali. L'ID Xeno-canto rimane l'unità di conteggio.

Per XC280667, il MP3 estratto dallo ZIP ufficiale supera il CRC e il WAV del loader supera l'MD5. Entrambe le decodifiche restituiscono 1.077.120 campioni per canale, stereo a 44,1 kHz. La correlazione del primo canale nel secondo iniziale misurato è 0,999999996 e lo scarto massimo fra i campioni è 0,00001724. Questo confronto riguarda il campione verificato. Il volume indicizzato dei 967 WAV a frequenza originale è di 8,40 GB.

Gli 835 ID riscontrati in Naturalis includono cinque descrizioni esplicite del dispositivo, tutte di registratori dedicati. I cataloghi telefonici Faunavia e le note consultate non confermano telefoni nella raccolta. XC687177 rimanda al precedente inventario focale di Faunavia e compare come collegamento. Il manifesto distingue i WAV decodificati, i collegamenti a originali già censiti e gli ID per i quali l'audio è in attesa. [Naturalis](https://doi.org/10.15468/qv0ksn) · [Inventario focale storico](head2-focal-manifest.json) · [Riepilogo dei file acquisiti](corpus10k_jeantet_summary.json)

I file audio verificati, Raven e i due file originali con checksum sono conservati in `%LOCALAPPDATA%\Faunavia\datasets\uccelli-10k\ambientali\jeantet`. Raven conserva la rappresentazione pubblicata da Earth Species Project. Per la copertura temporale completa del rilascio, usare i campi `annotations` di [corpus10k_jeantet.jsonl.gz](corpus10k_jeantet.jsonl.gz).

`collect` riprende la generazione WAV da un intervallo verificato e conserva la prova quando tutti i byte e il PCM sono disponibili. `fetch` ed `extract` recuperano i membri originali per byte range. `inventory` rilegge indice, annotazioni e ricevute locali. Gli indici di provenienza sono conservati nella cartella locale `fonti`.

```powershell
$JeantetDeps = Join-Path $env:TEMP 'faunavia-bird-eval/lib'
$JeantetCodecs = Join-Path $env:TEMP 'faunavia-corpus10k/codecs'
$env:PYTHONPATH = "$JeantetDeps;$JeantetCodecs"
python -B research/bird-audio/corpus10k_jeantet.py collect
python -B research/bird-audio/corpus10k_jeantet_native.py fetch
python -B research/bird-audio/corpus10k_jeantet_native.py extract
python -B research/bird-audio/corpus10k_jeantet.py inventory
```
