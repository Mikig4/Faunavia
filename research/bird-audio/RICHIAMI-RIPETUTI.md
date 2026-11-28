# Cercare il secondo uccello con un richiamo dello stesso minuto

Nel pannello storico il verificatore con confronto fra specie recupera **una seconda specie e una coppia in più** su 48 registrazioni, con **due proposte senza riscontro in più** su 576 finestre. Sulle **34 sessioni nuove** produce lo stesso numero di riconoscimenti e di proposte senza riscontro dell'originale. Terremmo BirdNET sull'audio originale come impostazione predefinita.

| Regola sui 48 minuti storici | Seconda specie | Coppia completa | Proposte confermate nella finestra | Proposte senza riscontro nella finestra |
|---|---:|---:|---:|---:|
| BirdNET originale | 32/48 | 24/48 | 833 | 263 |
| Propagazione a tutte le finestre del minuto | 40/48 | 31/48 | 1.024 | 1.376 |
| Solo riferimento, soglia calibrata | 35/48 | 26/48 | 874 | 291 |
| Somiglianza locale, soglia calibrata | 32/48 | 24/48 | 835 | 271 |
| Somiglianza con confronto fra specie, soglia calibrata | 33/48 | 25/48 | 838 | 265 |

Il recupero è *Geothlypis trichas*, nel segmento 45–50 s del file `s2llg002_170620_2017-06-20_14-00.wav`. BirdNET sull'originale dava 0,2368. Il verificatore usa un motivo a 27,40 s e trova la corrispondenza a 46,05 s. Gli annotatori segnano l'inizio della specie ai secondi 26 e 45: la corrispondenza è sostenuta a livello delle due finestre, mentre i confini precisi dei motivi restano da convalidare. Una delle due nuove proposte senza riscontro è la stessa specie in un'altra finestra del medesimo file. L'altra è *Junco hyemalis*, assente dalle annotazioni di tutto il relativo minuto. Ricampionando in coppia i sei dispositivi 5.000 volte, l'intervallo percentile descrittivo al 95% per la differenza di richiamo è da 0 a +7,5 punti e per la differenza di proposte senza riscontro da 0 a +0,103 al minuto. [Punteggi e posizioni](recurrence-scores.jsonl) · [Risultati per pannello](recurrence-results.json)

## Altri telefoni e registrazioni

| Pannello | Seconda specie, originale → verificatore | Coppia completa | Proposte senza riscontro |
|---|---:|---:|---:|
| 14 file, installazioni diverse sui sei dispositivi esclusi dalla taratura | 8/14 → 8/14 | 5 → 5 | 55 → 55 |
| 27 file, installazioni diverse sui quattro dispositivi di taratura | 14/27 → 15/27 | 12 → 13 | 180 → 181 |
| 34 sessioni nuove sui sei dispositivi esclusi dalla taratura, 10 file con coppia | 5/10 → 5/10 | 3 → 3 | 101 → 101 |
| 15 registrazioni italiane, specie di sfondo dichiarata per file | 6/15 → 6/15 | 5 → 5 | Etichette al solo livello di file |

Nelle sessioni nuove la seconda specie era già riconosciuta in **2/2** casi con inizi nello stesso secondo. Negli altri otto casi con due inizi nella stessa finestra entrambi i metodi ne riconoscono **3/8**. Il budget di 101 proposte senza riscontro riguarda tutte le 408 finestre. Nel gruppo storico di 48, il guadagno riguarda i casi con la seconda specie annotata anche altrove nel minuto (31/46 → 32/46). Nei due casi con la specie annotata in un'unica finestra i sistemi restano a 1/2. In Italia anche le finestre in cui viene proposta la specie di sfondo rimangono le stesse 21. Nessuno ha revisionato in cieco le differenze sui telefoni: i conteggi per finestra misurano corrispondenze con inizi annotati e possono penalizzare canti già in corso. [Conteggi dettagliati e differenze per file](recurrence-results.json) · [Tutte le evidenze numeriche per finestra](recurrence-scores.jsonl)

## Controlli acustici

**Riferimento guidato dall'annotazione.** Nei sei casi storici mancati per cui la specie era segnalata correttamente altrove, abbiamo dato al confronto l'identità della specie e il secondo annotato del riferimento più forte. Abbiamo lasciato che cercasse il motivo nel segmento bersaglio. Cinque file avevano anche finestre di controllo senza un inizio annotato della specie, lontane dal riferimento. Solo in **2/5** file il segmento vero aveva somiglianza maggiore di *tutte* le finestre di controllo, in **4/5** superava la loro mediana. Un buon riferimento può ancora corrispondere al fondo comune o all'altro uccello.

**Rimozione della seconda voce.** Abbiamo costruito 27 scene con sonde CEB etichettate, secondo richiamo a −6 dB nel tratto comune e un riferimento precedente ricavato dalla stessa sonda, accelerata del 5%. A ogni scena corrisponde una copia in cui manca soltanto la sonda bersaglio nel tratto interrogato. Riferimento, primo richiamo, rumore e guadagno restano identici. BirdNET riconosce la specie nel riferimento in 21/27 scene. È una condizione favorevole di ripetizione della stessa vocalizzazione, con rumore sintetico.

| Metodo | Bersaglio segnalato con la seconda sonda | Bersaglio segnalato dopo averla rimossa |
|---|---:|---:|
| BirdNET originale | 11/27 | 0/27 |
| Solo riferimento | 14/27 | 0/27 |
| Somiglianza locale | 16/27 | 8/27 |
| Somiglianza con confronto fra specie | 11/27 | 0/27 |

Il riferimento temporale da solo o la somiglianza da sola possono alzare la sensibilità, ma nel test telefonico entrambi superano il budget di errori. Per il confronto fra specie la taratura ha scelto un guadagno basso, 0,05, e soglia 0,25. Con questo guadagno la prova sintetica riproduce i conteggi dell'originale. [Controlli per coppia e per file](recurrence-controls.json) · [Sonde CEB ed estrazione](ESTRAZIONE.md)

## Metodo

BirdNET+ 3.0 ascolta ogni finestra di cinque secondi sul mix originale. Quando propone una specie con punteggio almeno 0,25, riascolta quattro ritagli sovrapposti da due secondi. Il ritaglio col punteggio più alto per quella specie fornisce il riferimento. Al suo interno prendiamo i 480 ms con più energia in eccesso rispetto al fondo per banda. La sorgente può essere una finestra precedente o successiva. La finestra bersaglio e le sue due vicine sono escluse dalla scelta del riferimento. L'analisi usa la registrazione completa.

La ricerca confronta brevi traiettorie su 72 bande logaritmiche tra 320 e 12.800 Hz. Lo spettro usa una finestra da 32 ms e un passo di 10 ms. Valutiamo somiglianze coseno ogni 50 ms, su durate di 400, 480 e 570 ms e con spostamenti di una banda in entrambe le direzioni. È un allineamento locale con tre possibili durate. Del miglior confronto conserviamo specie, posizione del riferimento e istante del riscontro sul bersaglio. La scelta del riferimento e la ricerca sul mix operano senza le annotazioni.

Abbiamo confrontato cinque regole sulla stessa uscita di BirdNET.

- **Originale** segnala le specie a 0,25 o più.
- **Propagazione** riporta in tutte le finestre le specie segnalate almeno una volta nel minuto. Serve a misurare il costo di ignorare l'istante del canto.
- **Solo riferimento** usa la forza della specie nella finestra sorgente e nel suo ritaglio da due secondi.
- **Somiglianza locale** pesa questo contributo usando anche la corrispondenza spettrale nella finestra bersaglio.
- **Somiglianza con confronto fra specie**, la variante principale, riduce il contributo quando nello stesso istante un riferimento di un'altra specie corrisponde altrettanto bene. Questi concorrenti provengono da proposte automatiche dello stesso telefono e possono includere specie realmente compresenti.

Se il punteggio originale è `p`, la regola aggiunge `g × (1 − p) × evidenza`. La forza del riferimento è la media geometrica dei due punteggi BirdNET di cinque e due secondi. La somiglianza pesa solo oltre 0,4, con aumento lineare fino a 1. Per il confronto fra specie il peso raggiunge 1 quando il margine sul concorrente arriva a 0,25. Sui soli 20 file di calibrazione, per ogni valore di `g` fra 0,05, 0,1, 0,2, 0,4 e 0,8 abbiamo scelto la soglia più bassa da 0,25 in su con al massimo i 150 suggerimenti senza riscontro dell'originale. A parità di seconde specie recuperate abbiamo preferito meno errori e poi il guadagno più piccolo. Le regole e le soglie sono state congelate prima del test. [Griglia completa](recurrence-calibration.json) · [Implementazione del confronto](recurrence.py)

## Campioni e interpretazione

- **Sonoma, benchmark storico.** I 48 minuti dei sei telefoni LG con microfono esterno provengono da dispositivi distinti dai quattro di taratura. Abbiamo anche valutato le 41 registrazioni di altre installazioni del benchmark precedente, tenendo separati i 14 file dei sei telefoni esclusi dalla taratura e i 27 degli altri quattro. Ogni minuto contiene una finestra bersaglio con due specie che iniziano a vocalizzare nello stesso secondo annotato. Le dodici finestre partecipano tutte al conteggio delle proposte senza riscontro. [Protocollo e limiti delle annotazioni](ESTRATTORE-TEMPORALE.md) · [Controllo precedente](MIXIT-TELEFONI.md)
- **Sonoma, sessioni nuove.** Abbiamo preso tutti i file con almeno un inizio annotato sui sei telefoni di test, escludendo ogni combinazione dispositivo/data già presente nei precedenti pannelli LG. Sono 34 registrazioni da 34 sessioni distribuite su 30 installazioni. Due hanno inizi di specie diverse nello stesso secondo, altre otto soltanto nella stessa finestra di cinque secondi. Per gli altri 24 file misuriamo le proposte sull'intero minuto. I dispositivi fisici ricorrono in sessioni diverse. [Manifesto e impronte](recurrence-new-phones.json) · [WAV, CC BY 4.0](https://zenodo.org/records/6512218) · [Annotazioni degli autori](https://github.com/pointblue/Soundscapes2Landscapes/blob/499e06bbb7e6a669b891325ccf48f3a3c2321348/CNN_Bird_Species/CNN_post-processing/data/gvData.RData)
- **Italia, registrazioni nuove.** Quindici file Xeno-canto di dieci autori, con dispositivo telefonico dichiarato, durata dichiarata da 15 a 60 secondi, una specie focale e una sola specie aviaria nominata sullo sfondo. La selezione usa un ordine hash fisso e fino a due date distinte per autore. Il paese e il dispositivo provengono dai metadati, mentre l'uso a mano libera non è confermato per ogni file. Qui valutiamo presenza segnalata nell'intera registrazione. Le annotazioni temporali delle due specie e un inventario completo delle assenze richiederebbero una revisione umana. Un verificatore che cerca solo specie già segnalate altrove può localizzare nuove occorrenze, ma per costruzione può solo mantenere o perdere specie a livello di file. [Autori, fonti originali, licenze e SHA-256](recurrence-new-phones.json)

## Riproduzione

Dalla directory di questa nota usare il modello FP32 e la tassonomia di [BirdNET+](https://zenodo.org/records/24162518), i WAV originali e le dipendenze NumPy, SciPy, SoundFile, ONNX Runtime e threadpoolctl. Il manifesto contiene URL o nomi dei nuovi file. Il generatore del pannello riusa il CSV degli inizi di Sonoma, la directory centrale dello ZIP e i candidati telefonici del protocollo XC originale. Il calcolo verifica gli SHA-256 dei WAV e dei pesi e controlla le decisioni BirdNET nelle finestre storiche contro l'archivio precedente.

```sh
python recurrence_panel.py fetch AUDIO_NUOVI
python recurrence.py cal TELEFONI_STORICI AUDIO_NUOVI MODELLI CACHE .
python recurrence_eval.py cal . --cache CACHE
python recurrence.py test TELEFONI_STORICI AUDIO_NUOVI MODELLI CACHE .
python recurrence_eval.py test . --cache CACHE
python recurrence_eval.py replay .
python recurrence_controls.py TELEFONI_STORICI CACHE gvedf.csv probes.npz MODELLI .
```

Il comando `replay` riproduce i conteggi telefonici e la taratura dai punteggi versionati, senza audio o modello. I controlli aggiuntivi usano le [sonde CEB già definite](ESTRAZIONE.md). L'assenza dei file di campo dal preaddestramento del modello pubblico resta da verificare.

Sul computer Windows della prova, dopo un minuto di riscaldamento del modello, la mediana su tre registrazioni da un minuto è stata di **1,53 s per BirdNET** e **4,96 s per BirdNET più il verificatore**, escludendo lettura e ricampionamento dei WAV. Il modello è FP32 su ONNX Runtime CPU. La latenza su Android richiede una misura sul dispositivo.

### Verifiche del progetto

1. **Interfaccia e provider.** Elaborazione offline da script, con acquisizione dei dati tramite un comando separato.
2. **Provenienza.** Fonti, date o nomi datati, licenze e impronte degli audio sono documentati nei manifesti.
3. **Recupero dopo errore.** Download con nuovi tentativi, verifica di integrità e cache di inferenza scritta al completamento di ogni file.
4. **Osservazioni e proposte.** Gli eventi annotati, le segnalazioni del modello e le ipotesi sul tratto di somiglianza restano distinguibili nei risultati.
5. **Asset.** Nel repository sono versionati manifesti e dati derivati. Le registrazioni restano alle fonti indicate.
6. **Decisioni ripetibili.** Ricalcolate taratura e metriche per tutti i 158 file. Un segnale sintetico a frequenza variabile verifica il recupero dell'istante noto, l'esclusione delle finestre adiacenti e la stabilità su silenzio.
