# Mappe acustiche senza rete neurale sui 39 originali telefonici

**Le mappe recuperano 0 dei 9 casi mancati da BirdNET e perdono tutti e 30 i riconoscimenti storici.** A soglia congelata la seconda specie annotata rimane sotto soglia in tutti i 39 originali, anche cercandola nell’intera registrazione. Sui 400 controlli Warblr, le mappe generano 106 falsi eventi rispetto ai 96 di BirdNET.

| Sistema e criterio | Seconda riconosciuta | Recuperati dei 9 | Conservati dei 30 | Falsi eventi su 400 file | File con falsi eventi |
|---|---:|---:|---:|---:|---:|
| BirdNET+, finestra storica di 5 s che contiene la sovrapposizione | 30/39 | — | 30/30 | 96 | 82 |
| Mappe, picco nella sovrapposizione, soglia 0,860 | 0/39 | 0/9 | 0/30 | 106 | 77 |
| Mappe, picco nella sovrapposizione, soglia 0,850 | 0/39 | 0/9 | 0/30 | 124 | 85 |

Alla soglia principale, il confronto sulla stessa finestra di cinque secondi dà ancora 0/39 per le mappe. Nei positivi si contano 90 picchi sopra soglia attribuiti ad altri nomi. Le annotazioni parziali lasciano incerta la presenza di quelle specie. I falsi allarmi si misurano nei file Warblr annotati senza uccelli. [Esiti per file](acoustic-map-results.json) · [Picchi con tempi e riferimento corrispondente](acoustic-map-peaks.json.gz)

## Cincia mora

Per XC821946 il sistema ha confrontato tutti i 9,94 s con sei mappe della cincia mora ricavate da tre originali di autori diversi. Il punteggio più alto è **0,746 a 4,99 s**, dopo la sovrapposizione annotata fra 1,63 e 3,53 s. Dentro l’intervallo, la curva raggiunge 0,623 al bordo iniziale. Il picco locale più alto con centro interno, dopo la selezione dei picchi, vale 0,523 a 3,31 s. Il risultato resta sotto entrambe le soglie. [Riferimenti con fonte, autore, licenza e impronta](acoustic-map-references.json)

![Somiglianza con le mappe della cincia mora lungo la registrazione. Il massimo cade dopo l’intervallo annotato.](acoustic-map-cincia-mora.png)

Nel controllo di funzionamento la correlazione supera 0,999 nel punto di estrazione di tutte e sei le mappe. Escludendo ogni volta le due mappe ricavate dall’originale che si sta riascoltando, gli esempi degli altri due autori raggiungono rispettivamente 0,406, 0,416 e 0,533 sui tre originali di riferimento. Questi tre casi mostrano quanto può cambiare la forma acustica riconosciuta da un esempio all’altro anche per la stessa specie. [Ricalcolo diretto delle correlazioni](acoustic_map_audit.py)

## Falsi allarmi

I 400 file Warblr durano complessivamente 67,06 minuti. Si assegna il picco di una mappa alla finestra storica di 5 s che ne contiene il centro e si uniscono finestre adiacenti attive per la stessa specie. Alla soglia 0,860 si ottengono **1,58 falsi eventi/min** per le mappe e **1,43/min** per BirdNET. Dieci file generano almeno un falso evento in entrambi i sistemi, 67 solo con le mappe e 72 solo con BirdNET. Restringendo anche BirdNET alle 70 specie coperte dalle mappe, BirdNET produce **44 falsi eventi in 39 file**. L’unione di tutte le segnalazioni di BirdNET e delle mappe produce 202 falsi eventi in 149 file.

## Protocollo e limiti

1. **Riferimenti.** Il vocabolario comune a tutti i file deriva dai nomi dichiarati nel catalogo telefonico e dalla banca CEB-XC precedente. Il selettore ha trovato tre originali di autori diversi per 70 specie, comprese tutte le 25 seconde specie del test. Due nomi del vocabolario iniziale erano privi di riferimento idoneo. Sono esclusi gli ID e gli autori del catalogo telefonico storico. Dei 210 riferimenti, 156 hanno intervalli CEB-XC validi attribuiti alla specie focale. Per gli altri 54 abbiamo usato originali Xeno-canto con sola specie focale dichiarata e qualità 4 o 5. Per dieci delle 25 seconde specie si disponeva solo di questi esempi a livello di file. Un’etichetta focale lascia possibile che il tratto più evidente contenga un altro suono. [Selettore delle fonti](acoustic_map_refs.py)
2. **Mappe.** Dal segnale mono a 24 kHz si calcola uno spettrogramma a 64 bande con passo di 20 ms. Si attenuano il fondo per banda e i transitori a banda larga. Per ogni originale si cercano esempi di 0,24 e 0,64 s, limitandoli alle bande energetiche del richiamo. Da un riferimento è risultata utilizzabile una sola mappa. Le 419 mappe scorrono su tutto l’audio tramite correlazione normalizzata. Per ogni specie si conserva il miglior riferimento in ogni istante e si selezionano massimi locali distanti almeno 0,12 s. Non si usano pesi appresi, candidati BirdNET o tempi annotati del file in ingresso. [Algoritmo](acoustic_maps.py) · [Mappe congelate](acoustic-map-bank.npz)
3. **Soglie.** I 125 Warblr di calibrazione durano 21,03 minuti e sono separati dai 400 di test per ID e impronta. Sulla griglia a passo 0,005, si sceglie la soglia più bassa che rispetta il budget. Il budget principale di un falso evento al minuto dà soglia 0,860 e 19 falsi eventi. Il controllo aggiuntivo usa come budget i 32 falsi eventi effettivi di BirdNET su quei 125 file e dà soglia 0,850 con 27 falsi. La soglia successiva più bassa produce 36 eventi. Entrambi i criteri usano esclusivamente i negativi di calibrazione. [Blocco principale](acoustic-map-lock.json) · [Blocco per il confronto a budget BirdNET](acoustic-map-matched-lock.json) · [Esiti del secondo confronto](acoustic-map-matched.json.gz)
4. **Valutazione.** La scansione riceve lo stesso dizionario per tutti i 439 file. Salva i picchi prima del confronto con le annotazioni. Si conta un successo se almeno un picco sopra soglia per la seconda specie ha il centro nell’intersezione annotata dei due richiami. Lo stesso file conta una volta. Si valutano anche la finestra storica e l’intero originale. Il punteggio è una correlazione, non una probabilità. La fascia colorata del grafico è stata aggiunta dopo la scansione. Per la cincia mora abbiamo ripetuto i calcoli direttamente sulle singole porzioni dello spettrogramma e verificato i valori dei picchi. Il confronto valuta questo banco e queste soglie su un pannello retrospettivo già usato. [Scansione e valutazione](acoustic_map_trial.py)

### Riproduzione e verifiche

Dall’ambiente di ricerca del progetto, con i manifest e gli audio originali nelle directory del benchmark, eseguire nell’ordine:

```text
python acoustic_map_refs.py
python acoustic_map_trial.py build
python acoustic_map_trial.py calibrate
python acoustic_map_trial.py scan
python acoustic_map_trial.py evaluate
python acoustic_map_budget.py
python acoustic_map_audit.py
```

Il controllo ha riprodotto i conteggi di ogni file a entrambe le soglie a partire dai picchi salvati. Sono state verificate le impronte di tutti i file di test e l’assenza di sovrapposizioni di ID e impronte con i riferimenti. Il segnale digitale silenzioso di controllo produce zero picchi sopra soglia.

<details>
<summary>Convenzioni del progetto</summary>

1. UI e provider esterni — non applicabile alla prova offline.
2. Provenienza e qualità — registro degli originali con autore, licenza e impronta, riquadri CEB o attribuzione focale Xeno-canto. Il registro punta alla scheda originale per i dati di raccolta.
3. Recupero rete — l’acquisizione riusa i file presenti e verifica dimensione e checksum dei download.
4. Osservazione e predizione — intervalli annotati e picchi prodotti dal sistema rimangono separati fino alla valutazione.
5. Asset — i media sorgente con licenza rimangono nell’area di lavoro. Il repository conserva riferimenti, mappe numeriche e grafico derivato.
6. Calcolo deterministico — controlli sulla correlazione diretta, sul silenzio, sull’aggregazione temporale per specie e sui casi al bordo.

</details>
