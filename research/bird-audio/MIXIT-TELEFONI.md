# Bird-MixIT con limite al punteggio su telefoni tenuti da parte

Sui sei telefoni esclusi dalla taratura, Bird-MixIT recupera due seconde specie che BirdNET aveva mancato e ne perde una. Il saldo è **33/48 contro 32/48**, con **273 suggerimenti senza riscontro contro 263**. Anche le coppie riconosciute per intero restano 24/48. Per Faunavia manterremmo BirdNET sull'audio originale come impostazione predefinita.

## Risultati sui sei telefoni di test

| Metodo | Soglia | Seconda specie | Entrambe le specie | Suggerimenti corretti | Senza riscontro nella finestra | Di cui assenti in tutto il minuto |
|---|---:|---:|---:|---:|---:|---:|
| BirdNET+ sul mix originale | 0,2500 | 32/48 | 24/48 | 833 | 263 | 168 |
| Originale + Bird-MixIT, limite 1,5× | 0,2633 | 33/48 | 24/48 | 840 | 273 | 173 |
| Originale + Bird-MixIT senza limite, soglia calibrata | 0,3775 | 28/48 | 21/48 | 790 | 308 | 226 |
| Originale + Bird-MixIT senza limite, soglia originale | 0,2500 | 35/48 | 26/48 | 857 | 489 | 382 |

In taratura la regola con limite 1,5× ha riconosciuto 11 seconde specie e 10 coppie su 20, contro 10 e 8 sull'originale. Entrambi hanno prodotto 150 suggerimenti senza riscontro. La soglia congelata è 0,26328456401824957. Nel test, sulle 576 finestre, la stessa regola ha aggiunto 15 suggerimenti senza riscontro ed eliminato 5, portando la media da 5,48 a 5,69 al minuto. L'aumento si distribuisce su cinque dei sei dispositivi. Sul sesto il totale resta identico. [Griglia di taratura](mixit-cap-calibration.json) · [Conteggi per telefono e metodo](mixit-cap-results.json)

| Seconda specie per cui cambia la decisione | Telefono | Inizio finestra nel file | Punteggio originale | Punteggio con limite | Esito |
|---|---|---|---:|---:|---|
| *Geothlypis trichas* | 002 | 20 giugno 2017, file 14-00, 45 s | 0,2368 | 0,3552 | Recuperata |
| *Corvus brachyrhynchos* | 009 | 2 giugno 2019, file 08-20, 35 s | 0,2052 | 0,3078 | Recuperata |
| *Haemorhous mexicanus* | 009 | 22 luglio 2017, file 09-00, 10 s | 0,2560 | 0,2560 | Persa alla soglia calibrata |

I due recuperi mostrano come gli stem possano rendere riconoscibile un richiamo già debolmente presente nel punteggio originale. Nel caso perso il punteggio resta quasi invariato e la soglia più alta cambia la decisione. [Punteggi dei due rami per finestra](mixit-cap-predictions.jsonl)

## Verifica su altre installazioni

| Gruppo di telefoni, installazioni diverse dalle precedenti | Seconda specie, originale → con limite | Coppie, originale → con limite | Suggerimenti senza riscontro, originale → con limite |
|---|---:|---:|---:|
| Sei dispositivi esclusi dalla taratura, 14 file | 8/14 → 8/14 | 5/14 → 5/14 | 55 → 59 |
| Quattro dispositivi usati in taratura, 27 file diversi | 14/27 → 15/27 | 12/27 → 12/27 | 180 → 185 |

Sommando i due pannelli dei soli dispositivi esclusi dalla taratura, si passa da 40 a 41 seconde specie su 62 registrazioni e da 318 a 332 suggerimenti senza riscontro. Nei 14 file aggiuntivi entrambi i metodi riconoscono esattamente le stesse otto seconde specie. L'esperimento riguarda telefoni fissi con microfono esterno in California. Un confronto su telefoni tenuti in mano in Italia richiede audio annotati acquisiti in quelle condizioni.

## Metodo

Abbiamo usato le registrazioni annotate di Soundscapes to Landscapes nella contea di Sonoma, in California. I dieci telefoni LG erano installati sul campo con un microfono esterno. Per file abbiamo valutato il primo minuto in dodici finestre consecutive di cinque secondi. La misura della seconda specie riguarda una sola finestra per file, scelta prima dell'inferenza. Contiene due specie con un inizio di vocalizzazione annotato nello stesso secondo. Il bersaglio è la specie della coppia con meno secondi annotati nel minuto. Il volume relativo dei due uccelli e la durata esatta della sovrapposizione restano sconosciuti. [Dati e licenza CC BY 4.0](https://zenodo.org/records/6512218) · [Protocollo originale](ESTRATTORE-TEMPORALE.md) · [Coppie e dispositivi](temporal-phones.json)

Per ciascuna finestra BirdNET+ 3.0 valuta il mix originale a 32 kHz. Bird-MixIT riceve gli stessi cinque secondi a 22,05 kHz e restituisce quattro tracce. Controlliamo che sommate ricostruiscano il mix, poi le ricampioniamo a 32 kHz senza normalizzarne il volume. Per ogni classe, con punteggio originale `p` e massimo sulle quattro tracce `s`, il punteggio finale è `max(p, min(s, k × p))`. Ad esempio, con limite 2 e punteggio originale 0,08, la separazione può portare la classe al massimo a 0,16. Il limite 1 riproduce il punteggio originale. Il confronto senza limite usa `max(p, s)`. Tutte le classi aviarie partecipano. Una specie con più etichette conta una sola volta per finestra. [Pesi e port del separatore](METODI.md) · [Audit precedente e metodo di fusione](AUDIT-SEPARAZIONE.md)

**Taratura.** Su 20 registrazioni dei dispositivi 001, 004, 006 e 007 abbiamo valutato i moltiplicatori 1, 1,5, 2, 3, 5, 10, 25 e 51. Per ciascuno, e per il controllo senza limite, abbiamo scelto la soglia più bassa da 0,25 in su che rispettasse il numero di falsi suggerimenti di BirdNET a 0,25. A quel punto abbiamo scelto il limite finito che riconosceva più seconde specie. A parità abbiamo preferito meno falsi suggerimenti e poi il limite più stretto. Conserviamo anche il miglior candidato con moltiplicatore maggiore di 1 e il controllo senza limite alla soglia 0,25.

**Test.** Il confronto principale copre 48 file dei sei dispositivi 002, 003, 005, 008, 009 e 010. Sono telefoni esclusi dalla taratura e già usati in precedenti esperimenti Faunavia. Come controllo ulteriore abbiamo usato 41 file di altre installazioni senza sovrapposizioni di file o installazioni con i primi 68. Di questi, 14 provengono dai sei dispositivi di test e 27 dai quattro dispositivi di taratura. Tutti i confronti usano gli stessi audio e le stesse finestre a coppie. Le soglie sono congelate sui soli 20 file. Il preaddestramento dei due modelli pubblici potrebbe includere materiale del corpus. [Manifesto delle installazioni aggiuntive](finetune-new-phones.json)

**Falsi suggerimenti.** Contiamo ogni specie suggerita che non ha un inizio di vocalizzazione annotato nella finestra. Un canto iniziato prima, o sfuggito all'annotatore, può figurare fra questi errori. Riportiamo anche quante di queste proposte riguardano una specie assente dalle annotazioni dell'intero minuto. Il criterio di successo sul test principale richiede più seconde specie riconosciute e un numero di falsi suggerimenti al massimo uguale a quello di BirdNET sull'originale.

## Riproduzione

Dalla cartella di questa nota, con i WAV dei due manifesti, i modelli e il port indicati sopra, eseguire i comandi nell'ordine riportato. Il primo script verifica gli SHA-256 dei modelli, delle etichette e dei WAV. Il secondo confronta le decisioni originali per ogni finestra con il benchmark BirdNET precedente.

```sh
python mixit_phone_scores.py CARTELLA_WAV CARTELLA_MODELLI CACHE cal --backend openvino-gpu
python mixit_phone_eval.py cal . --cache CACHE
python mixit_phone_scores.py CARTELLA_WAV CARTELLA_MODELLI CACHE heldout --backend openvino-gpu
python mixit_phone_eval.py evaluate . --cache CACHE
python mixit_phone_eval.py replay .
```

L'ultimo comando riproduce la taratura e i conteggi dai punteggi versionati, senza audio o pesi. I punteggi per finestra contengono il nome della classe, il punteggio originale e il massimo sulle quattro tracce per ogni classe aviaria che raggiunge 0,25 in almeno uno dei cinque ascolti.

Per la prova su tutti i file abbiamo eseguito il separatore in FP32 con OpenVINO 2026.4.1 su GPU Intel e BirdNET con ONNX Runtime su CPU. Abbiamo ripetuto la taratura anche con il separatore PyTorch 2.12.0 su CPU. Le due esecuzioni scelgono lo stesso limite e la stessa soglia e producono le stesse specie sopra soglia su tutte le 240 finestre di taratura con la regola scelta. Per ripetere la prova su CPU, usare `--backend torch` per entrambi i gruppi e una cartella cache dedicata.

### Verifiche del progetto

1. **Interfaccia e provider.** Gli script operano in locale sugli audio dei manifesti.
2. **Provenienza.** Dataset, licenza, file datati, tipi di annotazione e SHA-256 sono rintracciabili dai manifesti e dalle fonti sopra.
3. **Ripresa dopo errore.** Ogni file completato produce una cache con scrittura atomica. Il comando riprende dai file verificati.
4. **Osservazioni e suggerimenti.** Le etichette umane e i punteggi del modello occupano campi distinti per ogni finestra.
5. **Asset.** I risultati versionati sono punteggi derivati. Audio e pesi sono riferiti tramite i manifesti e le rispettive fonti.
6. **Decisione a soglia.** Verificati i punteggi esattamente a soglia, le parità tra falsi suggerimenti, il limite 1 e l'unione di classi con lo stesso nome. Il comando `replay` verifica la soglia scelta e i risultati per telefono.
