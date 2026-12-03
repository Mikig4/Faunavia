# Rumori riportati dai registratori nei positivi telefonici

Il file [corpus10k_xc_noise_annotations.csv](corpus10k_xc_noise_annotations.csv) associa ogni ID Xeno-canto a uno o più rumori descritti nelle note originali. Ogni riga conserva la frase esatta, la lingua, l'autore, la scheda Xeno-canto, il record Naturalis e le specie focali e di sfondo riportate dal catalogo. I rumori sono affermazioni del registratore sulla traccia. La revisione riguarda le note e l'inventario dei file. [Archivio Naturalis](https://doi.org/10.15468/qv0ksn)

Le parole chiave hanno prodotto una coda di candidati. La revisione ha accettato descrizioni di suoni udibili e di interferenze nella registrazione. Ha escluso meteo, habitat, nomi di app, mimetismi, negazioni e suoni descritti soltanto come rimossi o attenuati. `filter_status` distingue il filtraggio dichiarato, l'assenza di filtraggio dichiarata e il caso in cui la nota tace. Quando il registratore lo dichiara, `filter_evidence` conserva la frase esatta. La normalizzazione del volume da sola è distinta dal filtraggio spettrale.

`core_plan` riporta i piani che includono l'ID. `materialized` indica la disponibilità verificata tramite inventario e percorso locale. Le righe materializzate riportano anche `audio_file`, `audio_member` per eventuali ZIP e `audio_sha256`. I testi selezionati restano disponibili per gli ID in attesa di audio. Il lotto appartiene ai positivi con un rumore riportato.

La scansione ha esaminato 22.608 telefoni idonei e ha prodotto 1.369 frammenti candidati su 1.284 ID. L'export comprende 84 etichette riportate su 77 ID, di cui 66 nel piano `telefoni-completo`. I 16 file disponibili nell'inventario al momento della verifica corrispondono tutti ai loro SHA-256. In 14 file il catalogo nomina almeno una specie di sfondo. Il registratore dichiara il filtraggio in 27 righe e l'assenza di editing in una riga.

Per aggiornare il join con una versione successiva dell'inventario, lo script rilegge l'archivio e verifica che gli estratti esportati corrispondano ancora alle note del registratore.

```powershell
python -B research/bird-audio/corpus10k_xc_noise.py --review research/bird-audio/corpus10k_xc_noise_annotations.csv
```
