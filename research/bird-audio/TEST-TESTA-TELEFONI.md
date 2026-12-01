# Una testa sopra BirdNET migliora il riconoscimento su telefono?

**Su questi nuovi telefoni conviene mantenere BirdNET originale.** Nessuna delle cinque teste apprese recupera una seconda specie in più. Sui telefoni senza uccelli tutte producono più falsi suggerimenti. Il confronto usa sette configurazioni, contando anche BirdNET originale e il controllo con i soli offset. Pesi e soglie erano pubblicati prima dell'unica inferenza sul test. [Predizioni salvate](head-test-predictions.jsonl.gz) · [Risultati completi](head-test-results.json)

## Risultati sui nuovi telefoni

| Sistema congelato | Focale nel file (67) | Seconda nel file (44) | Entrambe nel file (44) | Seconda sovrapposta (4) | Falsi su Warblr in 60,05 min | Falsi/min |
|---|---:|---:|---:|---:|---:|---:|
| **BirdNET originale, scelto in sviluppo** | **50** | **29** | **21** | **2** | **81** | **1,35** |
| Solo offset | 50 | 29 | 21 | 2 | 81 | 1,35 |
| Embedding | 50 | 29 | 21 | 2 | 100 | 1,67 |
| Temporale | 50 | 29 | 21 | 2 | 184 | 3,06 |
| Spettrale e creste | 50 | 29 | 21 | 2 | 193 | 3,21 |
| Combinata | 50 | 29 | 21 | 2 | 161 | 2,68 |
| Scene accoppiate | 50 | 29 | 21 | 2 | 172 | 2,86 |

La focale viene suggerita in **50/67 file (74,6%)** di 49 gruppi, 20,4 punti sotto l'obiettivo del 95%. È il primo nome in 44/67 (65,7%). Limitandosi ai file con entrambe le etichette, la focale è presente tra i suggerimenti in 32/44, la seconda in **29/44 (65,9%)** ed entrambe in **21/44 (47,7%)**. In Italia le focali riconosciute sono **26/35**, con 7/12 seconde specie e 5/12 coppie intere. Negli altri paesi sono 24/32 focali, 22/32 seconde e 16/32 coppie. Tutte le configurazioni individuano esattamente gli stessi bersagli sopra soglia su questi pannelli, senza guadagni compensati da perdite. [Confronti appaiati per gruppo](head-test-results.json)

Sulle **quattro registrazioni con tempi verificati**, BirdNET riconosce 2/4 focali, 2/4 seconde e 1/4 coppie nella stessa finestra. Solo la seconda specie di un caso, il merlo, rientra tra le 38 adattate. Il suo punteggio sale da 0,650 a 0,855 con la testa sulle scene accoppiate, ma superava già la soglia. In India il cucal maggiore (*Centropus sinensis*) resta al secondo posto con 0,176. In Russia la nocciolaia (*Nucifraga caryocatactes*) è al rango 323 avicolo con 0,00015. Anche nei 44 file con focale e sfondo, solo **4/44** seconde specie e **4/44** focali hanno una correzione appresa. I quattro casi simultanei da tre gruppi non permettono una conclusione generale sugli effetti piccoli. Negli otto minuti LG di Sonoma, l'analisi descrittiva sulle etichette disponibili dà 25 presenze rilevate su 32 coppie specie-finestra per tutti i sistemi. [Proposte e punteggi per singolo file](head-test-predictions.jsonl.gz)

Su Warblr l'embedding aggiunge **0,32 falsi/min** rispetto a BirdNET (intervallo bootstrap appaiato al 95% da +0,18 a +0,48). La testa spettrale aggiunge **1,86/min** (da +1,46 a +2,32). L'unità ricampionata è la clip perché Warblr non identifica il dispositivo. Fra le nuove proposte della testa spettrale, il ciuffolotto compare in 62 finestre dove BirdNET lo teneva sotto soglia. In una registrazione etichettata senza uccelli, `16a9fc25-9617-4b3b-a233`, il massimo di BirdNET è 0,110, mentre la testa spettrale assegna al ciuffolotto 0,930. Un protocollo che contasse soltanto le seconde specie recuperate sui file positivi si perderebbe questo effetto. [Predizioni](head-test-predictions.jsonl.gz) · [Bootstrap e durata effettiva](head-test-results.json)

**Controllo supplementare con altri uccelli in Acadia.** In 17,92 minuti con riferimento utilizzabile, il conteggio congelato dà 15 eventi falsi a BirdNET, offset, embedding e temporale, e 17 a spettrale, combinata e scene accoppiate. Controllando i nomi del riferimento abbiamo individuato due cambi di genere assenti nel dizionario congelato, *Troglodytes hiemalis* → *Nannus hiemalis* e *Dryobates villosus* → *Leuconotopicus villosus*. Riconciliando esclusivamente i suggerimenti già salvati, i conteggi diventano **8 contro 10** (0,45 contro 0,56/min). Sulle 25 coppie Acadia, il conteggio corretto dà 23 focali, 20 seconde e 18 coppie a tutti i sistemi. I risultati dei telefoni e di Warblr sono indipendenti da questi sinonimi. [Audit riproducibile](head_taxonomy_audit.py) · [Clements, scriccioli](https://www.birds.cornell.edu/clementschecklist/updates-and-corrections-october-2026-page-2/) · [eBird, picchi](https://science.ebird.org/en/atlasmddc/use-ebird-data/the-ebird-taxonomy/2025-ebird-taxonomy-update)

## Esperimento

BirdNET+ 3.0 FP32 elabora l'audio originale in finestre di cinque secondi. Per le specie con esempi verificati, la testa impara una correzione al logit nativo. Due specie possono superare simultaneamente la soglia 0,25. Per il confronto sono stati fissati in anticipo sia la soglia sia il criterio con cui scegliere la configurazione da valutare. Abbiamo usato la release del 13 novembre 2026 per mantenere lo stesso encoder delle precedenti prove di Faunavia. [Modello originale di Lasseck e collaboratori](https://zenodo.org/records/24162518) · [Regole registrate prima del test](head-test-design.md)

| Variante | Informazione aggiunta al punteggio nativo |
|---|---|
| Offset | Taratura per specie, ridotta verso una correzione comune o nulla quando il supporto è scarso |
| Embedding | Una direzione lineare per specie nei 1.280 valori prodotti da BirdNET |
| Temporale | Embedding, contrasto rispetto al fondo, saturazione, durata, attacco, decadimento e distanza fra eventi |
| Spettrale | Embedding, bande di frequenza su finestre da 20 e 80 ms, flusso, piattezza, larghezza di banda e fino a tre creste tempo-frequenza |
| Combinata | Embedding e i due gruppi di descrittori |
| Scene accoppiate | Stessi dati e descrittori della combinata. Una perdita aggiuntiva confronta la stessa scena con e senza la seconda voce, preservando il riconoscimento della prima |

Il passo degli spettrogrammi è 10 ms. Per ogni cresta si misurano anche durata, pendenza, curvatura, contrasto e presenza di un'armonica. Le creste possono appartenere allo stesso animale. Il classificatore vede l'intera finestra. Il nome del dispositivo, il paese e l'autore servono a formare gruppi e descrivere i risultati. La perdita supervisionata distingue tra presenza, assenza verificata ed etichetta sconosciuta. Le etichette focali riferite all'intero file non rendono automaticamente positiva ogni sua finestra. [Estrattore](head_features.py) · [Addestramento](head_train.py)

## Addestramento e scelta prima del test

Lo sviluppo comprende 2.872 finestre, 2.710 naturali e 162 da 81 scene accoppiate. Le 1.688 finestre di training, 533 di selezione e 651 di calibrazione provengono da 57 gruppi complessivi, ciascuno assegnato a una sola partizione. Per le registrazioni storiche da telefono il gruppo è il recordista XC o l'unità LG. Per CEB e WABAD è geografico. Le scene artificiali che condividono sorgenti rimangono insieme. Sono stati estratti 77 descrittori acustici, di cui il livello RMS assoluto serve solo alla diagnostica. Per 38 specie c'erano almeno quattro presenze e quattro assenze verificate, distribuite su almeno due gruppi per ciascuna condizione. Le altre mantengono il punteggio nativo. [Manifesto di sviluppo](head-development-manifest.json)

La cross-validation in cinque fold raggruppati ha scelto la penalità L2 su 3.436 etichette naturali verificate fuori dal rispettivo gruppo di training. Scaler, coefficienti e supporto della classe sono stati ricalcolati per ogni fold. Due fold contenevano un solo grande gruppo. Con penalità 1, la perdita logistica media scende da 0,648 di BirdNET a 0,472 con l'embedding, 0,499 con le feature temporali e 0,473 con quelle spettrali. La decisione operativa si misura separatamente alla soglia congelata.

| Sulle 211 coppie di selezione | Focale | Seconda | Entrambe | Eventi falsi verificati su tutto il pannello | Eventi senza riscontro certo |
|---|---:|---:|---:|---:|---:|
| BirdNET / solo offset provvisorio | 118 | 123 | 70 | 49 | 131 |
| Embedding | 127 | 136 | 87 | 68 | 145 |
| Temporale | 128 | 136 | 87 | 74 | 155 |
| Spettrale | 132 | 136 | 91 | 79 | 156 |
| Combinata | 131 | 136 | 90 | 79 | 156 |
| Scene accoppiate | 132 | 135 | 90 | 79 | 158 |

La correzione sulle scene accoppiate distingue la presenza e la rimozione della seconda voce in 68/81 coppie di addestramento, contro 33/81 di BirdNET. Sono 27 abbinamenti ripetuti a −6, −12 e −18 dB rispetto alla voce principale, su un fondo condiviso. In selezione i guadagni della testa spettrale provengono tutti dal CEB, da 54 a 67 su 93 seconde specie. Su WABAD il risultato rimane 62/109 e sui telefoni di selezione 7/9. Tutte le teste che recuperano più seconde specie aumentano anche gli eventi falsi verificati. **La regola preregistrata ha quindi scelto BirdNET prima di aprire il test.** Nessun offset dei cinque modelli appresi soddisfaceva i vincoli sulla calibrazione indipendente. Per il confronto diagnostico sono quindi state congelate le loro correzioni apprese con offset finale zero. [Tutti i risultati di sviluppo](head-development-results.json)

Per la memoria temporale ho considerato uno stato presente/assente indipendente per ciascuna specie, così che più uccelli possano risultare attivi nello stesso momento. Su 614 coppie di finestre consecutive distribuite in 11 gruppi, nessuna delle 38 specie raggiungeva sia otto continuazioni verificate sia otto fini di vocalizzazione, ciascuna distribuita su tre gruppi. Per questo la prova si ferma alla testa per finestra. Per stimare in seguito le transizioni di una catena di Markov servono sequenze continue con inizi, fini e silenzi verificati, incluse voci brevi e isolate. [Conteggi di transizione per specie](head-development-results.json)

## Che cosa mostrano le attivazioni

Ho esaminato quattro esempi di sviluppo confrontando l'aggregazione globale di BirdNET, l'attenzione nel tempo e quella in frequenza su tutte le 11.725 uscite. Combinando i tre logit con i pesi nativi 0,40, 0,35 e 0,25 e applicando la sigmoide, lo scarto massimo rispetto al punteggio originale è 1,3 × 10⁻⁷. La figura mostra le due specie annotate e una proposta concorrente per ciascun caso. I ranghi in questa figura includono anche le classi non aviarie.

![Attivazioni delle tre componenti native e punteggio combinato su quattro telefoni di sviluppo](head-development-activations.png)

- In XC785326 (Italia) le tre componenti danno evidenza per entrambe le specie. La capinera raggiunge 0,673 e il colombaccio 0,793.
- In XC807426 (Italia) il prispolone raggiunge 0,884 e il merlo è terzo, a 0,085. Tutte le componenti assegnano al merlo un logit negativo. Il luì piccolo è secondo a 0,681, ma le annotazioni parziali lasciano aperta la sua presenza.
- In XC746728 la seconda specie, *Turdus atrogularis*, è al rango 701. In XC1191054 *Sylvia abyssinica* è al rango 49. Una testa che prendesse in esame solo i primi tre nomi eliminerebbe entrambe prima di poter correggere il punteggio. [Valori per registrazione](head-development-activations.json)

Ho controllato anche le attivazioni **dopo il fit**, sulle finestre naturali di selezione. Nello stesso file CEB `TE001/000015_morning`, la testa allenata sulle scene accoppiate porta il tordo bottaccio da 0,144 a 0,594 fra 5 e 10 secondi, recuperando la seconda voce annotata. Fra 45 e 50 secondi porta la stessa specie da 0,047 a 0,277, dove il riferimento ne indica l'assenza. In `TE001/000020_morning` fra 5 e 10 secondi, il fiorrancino passa da 0,182 a 0,763 con assenza annotata. La correzione sa amplificare una specie, ma in questi esempi la sua attivazione continua a dipendere da indizi condivisi tra finestre con e senza il verso.

## Quali annotazioni rispondono alla domanda

Le sorgenti sono state selezionate usando annotazioni, metadati e identità delle registrazioni. Su 97 WAV dei pannelli con etichette di specie, il controllo acustico contro 650 registrazioni storiche decodificabili ha trovato zero duplicati confermati. Per altri 448 file storici tale verifica è rimasta indisponibile. La divisione per autore riduce la contaminazione tra telefoni quando manca un identificatore del dispositivo. A Sonoma ricorre l'hardware di sviluppo in deployment nuovi. Per Warblr è disponibile l'identità della clip. Tra i 71 telefoni XC/CEB, 37 registrazioni sono successive al termine della raccolta XC dichiarato per BirdNET (6 gennaio 2026), di cui tre successive alla pubblicazione del modello. L'eventuale presenza di file precedenti nel preaddestramento, comprese le collezioni private, resta incerta. [Manifesto dei telefoni e dell'Acadia](head-holdout.json) · [Manifesto Warblr](head-warblr.json) · [Date delle raccolte di BirdNET](https://zenodo.org/records/24162518)

- **Coppie con tempi verificati.** Quattro registrazioni da tre gruppi in India, Russia e Regno Unito. In due casi lo stesso autore ha registrato su telefono con microfono esterno. Un caso dichiara il microfono integrato, uno non specifica il microfono. I tempi documentano intersezioni fra 0,38 e 1,02 s. Si misura la risposta di sistema nella finestra di cinque secondi che contiene il tratto comune. Il campione consente un esame dei singoli casi, con scarsa potenza statistica.
- **Presenza nel file.** 12 registrazioni italiane e 32 internazionali con focale e specie di sfondo indicata, più 23 file italiani con la sola focale designata. Quando l'autore cita più specie sullo sfondo, un hash dell'identificativo e del nome ne sceglie una prima dell'inferenza. L'annotazione può descrivere due versi distanti nel tempo. La specie annotata «seconda» può anche essere la più forte.
- **Errori al minuto.** Warblr contiene audio raccolto con smartphone nel Regno Unito. Abbiamo campionato deterministicamente 360 dei 1.955 file etichettati senza uccelli. Per verificare anche gli scambi tra specie durante il canto abbiamo incluso 18 minuti di registratori autonomi in altrettanti siti dell'Acadia (Maine). Delle 216 finestre, 215 sono utilizzabili per il conteggio degli errori. Gli 8 minuti LG di Sonoma, con microfono esterno, contribuiscono ai riscontri positivi con annotazioni parziali. [Warblr e protocollo delle etichette](https://dcase.community/challenge2018/task-bird-audio-detection) · [Dataset nordamericano](https://zenodo.org/records/18041381)

## Altri dati e idee per il prossimo addestramento

La versione del dataset del Nordest degli Stati Uniti usata qui documenta circa 176.000 vocalizzazioni di 88 specie in 1.302 registrazioni da dieci minuti. Gli annotatori hanno segnato i versi che riuscivano a identificare. Le proposte senza riscontro sul canto più flebile sono quindi errori rispetto al riferimento umano e possono includere un uccello realmente presente. I box danno sia i limiti temporali sia quelli in frequenza, due bersagli supervisionati per un futuro estrattore locale. I file e i siti dell'Acadia usati qui vanno tenuti fuori da ogni futura affermazione di convalida indipendente. [Dataset nordamericano, versione utilizzata](https://zenodo.org/records/18041381)

NIPS4Bplus contiene annotazioni temporali di canti, richiami e altri suoni in Francia e Spagna. BirdSet riunisce più benchmark e include NBP, per cui occorre deduplicare prima di contare le fonti come indipendenti. Dawn Chorus è vicino all’uso in app perché comprende 236 registrazioni tedesche, prevalentemente da smartphone, con specie annotate ogni tre secondi. L'accesso a quel sottoinsieme va richiesto agli autori ed è soggetto al consenso dei fornitori. Il dataset californiano, dell'Oregon e di Washington offre inoltre 141 registrazioni completamente annotate, con 32.994 annotazioni anche di suoni diversi dai versi degli uccelli. [NIPS4Bplus](https://pmc.ncbi.nlm.nih.gov/articles/PMC7924541/) · [BirdSet](https://github.com/DBD-research-group/BirdSet) · [Dawn Chorus](https://pmc.ncbi.nlm.nih.gov/articles/PMC12064815/) · [Costa occidentale USA](https://pmc.ncbi.nlm.nih.gov/articles/PMC11077265/)

Per la prossima iterazione partirei da due limiti misurati. Per ampliare le 38 specie adattabili servono registrazioni naturalmente polifoniche da più siti e dispositivi per specie. Per evitare che un rumore faccia salire il punteggio da 0,1 a 0,9, addestrerei una testa sulle celle tempo-frequenza interne di BirdNET, premiando l'evidenza entro il box annotato e usando come negativi difficili altri versi e rumori reali da **nuovi** telefoni di sviluppo. Confronterei questa testa con il solo embedding sugli stessi dati, con un nuovo test indipendente. La normalizzazione adattiva per banda (PCEN) resta un'ulteriore variante verificabile sui richiami isolati. [Embedding bioacustici](https://www.nature.com/articles/s41598-023-49989-z) · [PCEN su rumore reale](https://pmc.ncbi.nlm.nih.gov/articles/PMC6812790/)

## Riproduzione

Il commit `eca3cb2` ha pubblicato i pesi, le impronte delle sorgenti e la scelta operativa prima di classificare i 457 file esterni. Il test esegue BirdNET una volta per finestra e applica tutti i rami alle stesse uscite. Per verificare il rapporto dal checkout basta ricalcolare i conteggi dalle predizioni salvate. Dalla radice del repository, con Python, NumPy, SciPy, SoundFile e ONNX Runtime disponibili, eseguire i comandi seguenti.

```sh
python research/bird-audio/head_evaluate.py replay
python research/bird-audio/head_taxonomy_audit.py
```

Per ripetere soltanto l'addestramento, usare cartelle di lavoro proprie per gli output. `MODELLI_E_ARCHIVI` contiene le risorse con nomi e SHA-256 di `inputs.json`, `XC_STORICI` e `LG_STORICI` i file storici identificati nei manifesti, `probes.npz` le tracce di riferimento e `ROI_CSV.zip` le annotazioni Sonoma. [Indice degli asset](inputs.json) · [Costruzione delle tracce di riferimento](target_extract.py) · [Archivio delle annotazioni Sonoma](FONTI-TELEFONO.md)

```sh
python research/bird-audio/head_features.py MODELLI_E_ARCHIVI XC_STORICI LG_STORICI probes.npz sviluppo.npz --roi ROI_CSV.zip
python research/bird-audio/head_train.py fit --data sviluppo.npz --weights replica-pesi.npz --report replica-sviluppo.json --scores replica-punteggi.npz --review replica-revisione.csv
```

Le sorgenti esterne sono identificabili dai manifesti. `head_holdout.py fetch` acquisisce le registrazioni con etichette di specie e controlla i WAV materializzati. `head_warblr.py CACHE USCITA.json` ricostruisce la selezione Warblr dall'archivio e dalle etichette umane. Le licenze, l'attribuzione e le impronte dei singoli file accompagnano i riferimenti. [Acquisizione dei pannelli annotati](head_holdout.py) · [Acquisizione Warblr](head_warblr.py) · [Impronte del confronto](head-test-lock.json)
