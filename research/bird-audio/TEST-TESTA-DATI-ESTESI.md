# BirdNET sul telefono dopo l’ampliamento dei dati

**La nuova testa recupera due seconde specie in più di BirdNET sui telefoni, ma produce cinque falsi allarmi aggiuntivi in 30,04 minuti di audio telefonico senza uccelli.** Il sistema selezionato prima del test resta BirdNET originale. I pesi nuovi migliorano anche rispetto ai pesi precedenti sugli stessi file, passando da 59 a 60 seconde specie e da 42 a 39 falsi. Il replay ha verificato tutte le 946 registrazioni di valutazione e le 10 configurazioni. [Risultati completi](head2-test-results.json) · [Decisioni per singolo intervallo](head2-test-predictions.jsonl.gz)

## Risultati sui dati nuovi

| Sistema alla soglia 0,25 | Focale sul telefono /89 | Seconda nel file /80 | Entrambe nel file /80 | Falsi Warblr in 30,04 min | Seconda simultanea NIPS /80 | Falsi NIPS in 37,25 min |
|---|---:|---:|---:|---:|---:|---:|
| **BirdNET originale, scelto in sviluppo** | **76** | **58** | **51** | **34** | **39** | **20** |
| Testa embedding del primo studio | 77 | 59 | 52 | 42 | 42 | 31 |
| Solo calibrazione degli offset | 76 | 58 | 51 | 34 | 39 | 20 |
| Nuova testa embedding | 77 | 60 | 53 | 39 | 42 | 27 |
| Nuova embedding, correzione dimezzata | 77 | 59 | 52 | 35 | 41 | 25 |
| Temporale | 76 | 60 | 53 | 38 | 41 | 28 |
| Spettrale | 77 | 59 | 52 | 41 | 38 | 24 |
| Temporale e spettrale | 77 | 59 | 52 | 40 | 38 | 25 |
| Scene accoppiate | 77 | 59 | 52 | 41 | 38 | 23 |
| Memoria temporale esponenziale (EMA) | 77 | 59 | 52 | 41 | 38 | 24 |

**Telefoni.** Le seconde specie rilevate passano dal 72,5% al 75,0%. La differenza appaiata è di +2,5 punti percentuali, con intervallo al 95% da 0 a +6,6 punti, ricampionando i 60 autori delle coppie. La testa guadagna due rilevamenti e conserva tutti i precedenti. In entrambi i casi si tratta di file francesi di qualità B. In un iPhone 16 Pro la capinera sale da 0,241 a 0,404 ed era rilevata anche dalla vecchia testa. In un Pixel 9 Pro l’usignolo sale da 0,222 a 0,273 ed è il recupero aggiuntivo rispetto alla vecchia testa. Le specie sono documentate sullo sfondo a livello di file. In Italia le focali rilevate sono **5/9** per tutte le configurazioni. [Capinera, XC1098926](https://xeno-canto.org/1098926) · [Usignolo, XC1100688](https://xeno-canto.org/1100688) · [Punteggi per file](head2-test-predictions.jsonl.gz)

**Qualità del suono e falsi.** Nei 61 file Xeno-canto di qualità A/B il recupero della seconda passa da 46 a 48. Nei 19 di qualità C/D/E resta 12/19. Nei 23 file in cui la seconda specie può ricevere una correzione si passa da 17 a 19. Su 180 ulteriori registrazioni telefoniche Warblr il tasso di falsi passa da **1,13 a 1,30 eventi/minuto**, differenza +0,17 con intervallo descrittivo al 95% da +0,03 a +0,33. L’esposizione effettivamente elaborata è 30,04 minuti su 30,20 nominali perché le code successive alla prima finestra inferiori a 250 ms vengono saltate. Le etichette parziali dei telefoni positivi non permettono di classificare ogni suggerimento aggiuntivo come vero o falso. [Metriche e intervalli appaiati](head2-test-results.json)

**Canti simultanei.** Sui registratori NIPS4Bplus il recupero della seconda passa da 39 a 42 su 80, differenza +3,75 punti con intervallo descrittivo da 0 a +8,75. Il merlo, la cinciarella e il fiorrancino sono i tre recuperi. Entrambe le specie vengono rilevate in 25 finestre contro 21. Sono adattabili 72 delle 80 seconde. Sul pannello ambientale con assenze valutabili i falsi passano da 20 a 27, da 0,54 a 0,72/min. Solo due coppie contengono anche un’interferenza non aviaria cronometrata, in entrambi i casi una cicala. La seconda è riconosciuta in entrambe da tutti e due i sistemi. Il campione è insufficiente per misurare l’effetto di quel disturbo. [Metriche per pannello](head2-test-results.json) · [Tempi annotati](head2-nips.json)

**Controllo telefonico costruito.** In due coppie create da quattro registrazioni con riquadri umani la focale resta rilevata. Il richiamo inserito resta sotto soglia in entrambe le coppie a 0, −6 e −12 dB rispetto al valore efficace del contesto durante l’inserimento. Le due specie aggiunte, *Apus apus* e *Batrachostomus poliolophus*, ricadono entrambe fuori dalle 110 classi adattate. Il test mostra due casi difficili per il riconoscitore di base e non misura la capacità di correggere una classe addestrata. [Composizione e guadagni misurati](head2-controlled.json)

**Decisione.** Per Faunavia manterrei BirdNET come riconoscitore predefinito. Il risultato sull’usignolo indica che estendere il training può recuperare un richiamo che sia BirdNET sia la testa precedente lasciavano sotto soglia. Per verificare un altro miglioramento investirei soprattutto in registrazioni telefoniche italiane con due eventi temporizzati, affiancate da rumori e specie confondibili registrati dagli stessi tipi di telefono. Questo permetterebbe di valutare direttamente il richiamo debole sul dispositivo obiettivo. I dati di questa valutazione sono ora un test già utilizzato. [Protocollo](head2-design.md) · [Ricerca delle fonti disponibili](FONTI-TELEFONI-ESTESO.md)

## Dati aggiunti

Il primo esperimento aveva già usato il suo test. Per questa replica abbiamo mantenuto le sue 2.872 finestre di sviluppo e cercato nuove sorgenti sia per addestrare sia per valutare. Il nuovo sviluppo comprende **4.971 finestre**. Di queste, 3.183 sono di addestramento, 854 di selezione e 934 di calibrazione. La soglia operativa è 0,25 per tutte le configurazioni e le specie possono essere rilevate contemporaneamente. [Protocollo registrato](head2-design.md) · [Manifesto dei pesi e del test](head2-test-lock.json)

| Nuova sorgente di sviluppo | Finestre effettive | Supervisione |
|---|---:|---|
| CEB, registrazioni focali Xeno-canto | 716 | Una finestra con riquadri temporali per registrazione, solo in train. Su 1.039 candidate, 323 sono state escluse perché il recordista aveva contribuito alle tracce delle miscele già presenti. |
| WABAD e registrazioni del nord-est degli Stati Uniti | 805 | 121 registrazioni da 17 siti. 457 finestre contengono più specie e 363 contengono sovrapposizioni documentate. Ogni sito appartiene a un solo split. |
| Warblr, telefoni britannici con etichetta di assenza | 578 | 297 registrazioni con almeno cinque secondi completi. Per questi esempi tutte le 9.788 classi aviarie sono negative. Altre tre clip assegnate al train erano troppo brevi. |

Il numero di specie che soddisfano i requisiti per apprendere una correzione passa da **38 a 110**. La specie di sfondo appartiene alle classi adattate in 23 degli 80 file telefonici con due etichette. Negli altri 57 file il suo punteggio resta quello di BirdNET anche con le nuove teste. Delle 89 focali, 19 ricevono una correzione e una, *Poliocephalus rufopectus*, è assente dal vocabolario aviario del modello e resta nel denominatore. Il backbone BirdNET+ 3.0 FP32 è congelato. [Sviluppo e gruppi](head2-development-results.json) · [CEB](https://zenodo.org/records/21821133) · [WABAD](https://zenodo.org/records/20513304) · [Soundscape del nord-est USA](https://zenodo.org/records/20038954) · [Warblr](https://dcase.community/challenge2018/task-bird-audio-detection)

## Come cambia il punteggio

Sul gruppo di selezione la nuova testa embedding porta il recupero della seconda specie da 156 a 166 su 258 finestre sovrapposte. Sul gruppo separato di calibrazione guadagna altre 3 seconde su 292. Su Warblr aggiunge rispettivamente 3 e 2 proposte false classe-finestra. La regola stabilita prima del test seleziona BirdNET originale. Anche la correzione dimezzata supera il limite dei falsi in calibrazione, con 16 eventi su fondo telefonico contro 15. [Risultati di sviluppo](head2-development-results.json) · [Regola di selezione](head2_fit.py)

Il tordo bottaccio, *Turdus philomelos*, mostra il motivo del compromesso. Tra 5 e 10 secondi di `CEB/TE001/000015_morning.flac` canta insieme al pettirosso. Il suo punteggio sale da **0,144 a 0,307**, superando correttamente la soglia. Nei primi cinque secondi di `d442cf4c-e6ac-4ecd-a7d6`, un telefono Warblr con etichetta di assenza, la stessa correzione sposta il tordo da **0,182 a 0,281** e genera un falso allarme. Entrambi sono casi di sviluppo. [Esempi focali e ambientali](head-development-manifest.json) · [Esempi Warblr](head2-noise-development.json)

## Provenienza e limiti

I nuovi file positivi provengono da 69 recordisti in 31 paesi. Per le coppie si usa la focale e una specie estratta deterministicamente tra quelle indicate sullo sfondo dal recordista. I tag riguardano il file intero e possono essere incompleti. Warblr consente di contare falsi verificati su telefoni britannici. L’assenza del numero di serie del telefono impedisce di garantire la separazione per singolo apparecchio. L’acquisizione e i gruppi sono stati fissati prima dell’inferenza. [Manifesto dei telefoni](head2-phones.json) · [Negativi telefonici](head2-noise-test.json)

La ricerca di sovrapposizioni telefoniche naturali ha esaminato CEB, le annotazioni temporali di Xeno-canto e i deployment LG di Sonoma. In questa replica non sono emersi nuovi casi con provenienza telefonica verificata e due intervalli sovrapposti. Il confronto d’onda su 1.140 file storici decodificabili ha trovato zero duplicati tra gli 89 nuovi file naturali. Altri 449 file storici erano illeggibili per questa verifica. Per il modello di base manca un inventario pubblico completo del preaddestramento per singolo audio. Dei nuovi 89 file telefonici positivi, 59 portano una data di registrazione successiva al termine XC dichiarato e 3 sono successivi alla release. Per i dataset ambientali storici rimane possibile una familiarità del backbone. [Audit](head2-phone-audio-audit.json) · [Fonti telefoniche e copertura](FONTI-TELEFONI-ESTESO.md) · [Scheda BirdNET+](https://zenodo.org/records/24162518)

I dati temporali NIPS4Bplus provengono dalle annotazioni di Veronica Morfi, Dan Stowell e Hanna Pamula, licenza CC BY 4.0, sull’audio originale del NIPS4B 2013 Bird Challenge. Gli 80 casi di sovrapposizione naturale sono stati acquisiti con registratori ambientali in Francia e Spagna. La prima specie ha l’evento annotato più lungo fra le due prescelte. Il ruolo della seconda descrive la durata e il suo livello acustico resta sconosciuto. Le stime dei falsi NIPS riguardano le 50 specie aviarie identificabili del vocabolario annotato, su 540 clip senza etichette ignote o ambigue. La ricerca di dati e l’uso delle licenze per fonte sono documentati nei manifesti. [Studio NIPS4Bplus](https://doi.org/10.7717/peerj-cs.223) · [Annotazioni originali](https://doi.org/10.6084/m9.figshare.6798548) · [Inventario locale](head2-nips.json) · [Siti e licenze WABAD e NE-USA](head2-field-manifest.json)

## Riproduzione

Il commit `01743da` su `main` contiene pesi, manifesti, soglia e script congelati prima dell’apertura del test. Per verificare i risultati pubblicati nel commit successivo basta eseguire il replay dalla radice con le dipendenze del benchmark installate. Non richiede i WAV né una nuova inferenza.

```powershell
python -B research/bird-audio/head2_evaluate.py replay
```

Per ripetere l’addestramento occorrono il precedente `develop.npz` e i quattro nuovi NPZ nell’ordine seguente. Il manifesto ambientale fissa nomi dei file e SHA-256 per le due estrazioni `--locked main` e `--locked extra`. Lo script focale accetta nell’ordine CSV di CEB, archivio `train_xenocanto`, NPZ di sviluppo precedente, cartella del modello e NPZ di destinazione. Le sorgenti telefoniche e i file Warblr hanno istruzioni dedicate. Per NIPS scaricare i quattro asset indicati in `head2-nips.json` e passare cartella degli asset e cartella del test a `head2_nips.py`. [Estrazione CEB](head2_focal.py) · [Estrazione ambientale](head2_fields.py) · [Negativi](head2-noise-sources.md) · [Telefoni e miscele](FONTI-TELEFONI-ESTESO.md)

```powershell
$studio = Join-Path $env:TEMP 'faunavia-head-v2'
$prima = Join-Path $env:TEMP 'faunavia-head-v1/develop.npz'
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
python -B research/bird-audio/head2_fit.py $studio $prima (Join-Path $studio 'new-focal.npz') (Join-Path $studio 'new-fields.npz') (Join-Path $studio 'new-fields-extra.npz') (Join-Path $studio 'new-negatives.npz')
```
