# L’ambiente come indizio per le specie di uccelli

In Faunavia 0.24 l’ambiente è una scelta facoltativa della persona che osserva. Il confronto riguarda le ipotesi visive. Un’affinità dà un piccolo contributo all’ordinamento. La mancanza di dati o di corrispondenza lascia il punteggio invariato. Il diario continua a richiedere una scelta esplicita. Il telefono non deduce il tipo di ambiente dalla posizione.

## Provenienza e diritti

- **Fonte dei dati**. Çağan H Şekercioğlu, Kyle D. Kittelberger, Flávia Mota, Amy N. Buxton, Nikolas Orton, Adara DeNiro, Evan R. Buechley, Joshua J. Horns, Judson D. Blount, Jason Socci e Montague H. C. Neate-Clegg (2025), [BIRDBASE, archivio scientifico globale degli uccelli](https://doi.org/10.6084/m9.figshare.27051040.v1). Figshare, versione 1 pubblicata il 1º ottobre 2025, cartella di lavoro v2025.1. Consultazione e trasformazione il 14 dicembre 2026.
- **Metodo della fonte**. Şekercioğlu et al. (2025), [BIRDBASE](https://doi.org/10.1038/s41597-025-05615-3), *Scientific Data*, 12, 1558. Gli autori raccolgono tratti ecologici da letteratura e altri dati ornitologici. Le preferenze di habitat sono globali e ordinate, senza frequenze locali per giorno o stagione.
- **Licenza**. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) confermata nei [metadati Figshare](https://api.figshare.com/v2/articles/27051040). L’estratto preparato da Faunavia mantiene questa licenza. L’[intestazione del file](../app/src/main/assets/field-habitats.tsv) e il [manifest degli asset](../app/src/main/assets/asset-manifest.json) riportano attribuzione e modifiche.
- **File di origine**. [Excel originale su Figshare](https://ndownloader.figshare.com/files/55634729), 6.683.628 byte. Verificato l’MD5 pubblicato da Figshare, `36d53d59af1e449db1fc4c30062d9d1f`. Lo SHA-256 del file originale è `cccb01fe229c7b39156639e001098b29880fa1c91d294c17cb74a4a76381276b`.

## Trasformazione

Usiamo il foglio `Data` e la legenda delle righe 81–98 di `Legend`. I codici sono letti dall’intestazione, perché l’ordine di costa e habitat ripariale cambia tra i due fogli. Conserviamo le preferenze da 1 a 3 incluse. La soglia è una scelta di Faunavia per limitare il contributo degli ambienti marginali. Un voto pari a uno indica la prima preferenza nella fonte. I numeri della colonna «Bit» servono solo alla codifica compatta nell’app.

| Ambiente | Codici BIRDBASE | Bit | Esempi | Nomi visivi distinti associati |
| --- | --- | ---: | --- | ---: |
| Bosco | F, BM, WD | 1 | Foreste, boschi aperti, bambuseti | 262 |
| Acque interne | RV, W | 2 | Sponde, fiumi, laghi anche salati, paludi, canneti | 324 |
| Prati e pianure | SV, G, PL | 4 | Pascoli, praterie, pianure aperte e savane | 303 |
| Antropizzato | A | 8 | Periferie, aziende agricole, piantagioni, cave e bacini artificiali | 226 |
| Costa e mare | C, SE | 16 | Estuari, coste e acque marine | 194 |
| Arbusti | SH | 32 | Siepi, macchie e vegetazione arbustiva | 230 |
| Rocce | R | 64 | Pareti e affioramenti rocciosi | 139 |

Ogni specie può figurare in più righe. «Antropizzato» è una categoria ampia. Per esempio, un uccello che frequenta i bacini artificiali può ottenere questo indizio anche in una ricerca urbana. La corrispondenza da sola non identifica una specie. La voce «Non indicato» resta neutra. Deserto e habitat residuali non hanno un’opzione nel menu.

Ignoriamo righe prive di binomio e le categorie storiche EX, EW, CR (PE), CR (PEW) del file. I nomi scientifici sono letti dalle colonne C–G, allineate dagli autori per le diverse autorità tassonomiche. Li normalizziamo in minuscolo e rifiutiamo omonimie fra righe diverse. L’estratto contiene 11.399 righe di specie con un ambiente utilizzabile, per 11.962 denominazioni distinte. L’app considera anche tre cambiamenti di genere espliciti già gestiti dall’[esportatore visivo](../scripts/export-visual-species.py).

| Nome dell’etichetta visiva | Denominazione nel file di habitat |
| --- | --- |
| *Apus melba* | *Tachymarptis melba* |
| *Charadrius morinellus* | *Eudromias morinellus* |
| *Streptopelia senegalensis* | *Spilopelia senegalensis* |

Con le [etichette visive di questa versione](../app/src/main/assets/visual-species.txt) risultano coperti 703 binomi distinti su 705. Escludiamo dal conteggio il segnaposto senza nome scientifico e contiamo una volta sola i duplicati. *Acanthis hornemanni* manca nelle colonne usate e *Pterocles coronatus* ha la sola categoria D, deserto. Entrambi conservano il loro punteggio senza contributo ambientale. La copertura misura la possibilità di confrontare le etichette, non l’accuratezza del riconoscimento.

## Riproduzione e controlli

Dopo aver scaricato il file Excel originale, eseguire il comando seguente dalla radice del progetto. Servono Python 3 e `openpyxl` (versione 3.1.5 nella prova).

```powershell
python research/field-habitats.py "percorso/BIRDBASE-v2025.1.xlsx" app/src/main/assets/field-habitats.tsv
```

[Lo script](field-habitats.py) verifica l’impronta dell’originale e produce un TSV UTF-8 con terminatori LF, lungo 273.344 byte. Lo SHA-256 atteso è `eeb46947e8ee721de7168a5506589caf5dbce75049614253a5c003cd65fb2288`. Il foglio Excel non entra nell’APK. La conversione non parte durante l’uso della fotocamera.

`FieldHabitatTest` controlla omonimie, nomi incompleti, alternative tassonomiche e dati malformati. `FieldHabitatDeviceTest` apre gli asset inclusi, confronta esempi di tutte le categorie e verifica la copertura effettiva delle etichette del classificatore.
