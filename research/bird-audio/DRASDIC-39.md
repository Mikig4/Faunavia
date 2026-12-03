# DRASDIC sulle 39 registrazioni telefoniche intere

**DRASDIC recupera 0 dei 9 casi mancati da BirdNET e conserva 6 dei 30 casi già riconosciuti.** Il criterio richiede un evento valido per la seconda specie con almeno un frame direttamente sopra soglia durante la sovrapposizione. Per cinque dei sei successi anche il picco di un evento valido cade nel tratto comune. Se allarghiamo il confronto alla finestra storica di BirdNET, DRASDIC trova 8 seconde specie su 39, di cui una tra i nove casi persi dalla base. Sull’intera registrazione arriva a 10/39, di cui due tra i nove.

| Seconda specie nei 9 casi mancati da BirdNET | Originale | Probabilità massima nel tratto comune | Evento valido in qualunque punto del file |
|---|---|---:|---|
| *Tesia superciliaris* | XC1027029 | 0,113 | No |
| *Laniarius major* | XC1184492 | 0,007 | No |
| *Bradypterus cinnamomeus* | XC1190176 | 0,013 | Sì |
| *Sylvia abyssinica* | XC1191054 | 0,078 | No |
| *Sylvia borin* | XC264198 | 0,121 | No |
| *Turdus atrogularis* | XC746728 | 0,057 | No |
| *Cyanistes caeruleus* | XC778695 | 0,003 | No |
| *Turdus merula* | XC807426 | 0,001 | No |
| *Periparus ater* | XC821946 | 0,545 | Sì |

Per la **cincia mora** in XC821946 la sovrapposizione annotata va da 1,63 a 3,53 s. DRASDIC supera 0,50 per due frame consecutivi, da 2,44 a 2,48 s, con massimo 0,545 a 2,47 s. I 40 ms non raggiungono la durata minima di 0,50 s ricavata dagli esempi della specie. Il rilevamento accettato è da 7,50 a 8,68 s, con picco 0,787 a 7,75 s. Nell’altro caso rilevato lontano dalla sovrapposizione, *Bradypterus cinnamomeus*, il massimo sull’intero file è 0,901 a 15,09 s.

## Falsi allarmi sugli stessi 400 Warblr

| Sistema | Falsi eventi in 67,06 minuti | File interessati su 400 | Eventi al minuto |
|---|---:|---:|---:|
| BirdNET, tutte le specie | 96 | 82 | 1,43 |
| BirdNET, solo le 25 specie cercate | 29 | 28 | 0,43 |
| DRASDIC, eventi validi | 828 | 316 | 12,35 |
| DRASDIC, qualunque frame sopra soglia | 1.175 | 341 | 17,52 |
| Unione di BirdNET completo e DRASDIC con durata minima | 917 | 328 | 13,68 |

Con il filtro di durata DRASDIC aggiunge 732 falsi eventi rispetto a BirdNET completo. Nei negativi segnala 246 file lasciati silenziosi da BirdNET, mentre 70 file fanno scattare entrambi i sistemi. Tre specie raccolgono 445 degli 828 falsi eventi: *Columba palumbus* (183), *Certhia familiaris* (159) e *Troglodytes troglodytes* (103). Contando qualunque frame sopra soglia durante la sovrapposizione, la cincia mora porta i recuperi a 1/9. Con questo stesso criterio si conservano 7/30 casi storici e si raggiungono i 1.175 falsi eventi riportati in tabella. [Risultati per file](drasdic-results.json) · [Eventi, picchi e frame sopra soglia](drasdic-events.json.gz)

## Come leggere la prova

Ogni file viene confrontato con gli stessi 25 nomi, ossia tutte le seconde specie rappresentate nel pannello storico. Il modello riceve soltanto il segnale della registrazione e gli esempi esterni della specie che sta cercando. La specie annotata per quel file e i tempi di sovrapposizione entrano nel calcolo dei risultati dopo la scansione. Il vocabolario è chiuso e semplifica la ricerca rispetto alle migliaia di nomi disponibili in BirdNET. Il riferimento BirdNET viene riportato sia completo sia limitato agli stessi nomi. L’eventuale presenza degli originali nel preaddestramento dei modelli esterni è ignota. [Blocco prima della scansione](drasdic-lock.json)

**Esempi esterni.** Il banco comprende tre originali di autori diversi per ognuna delle 25 specie. Sono esclusi gli originali e gli autori del pannello telefonico, secondo gli identificativi e i nomi disponibili nel catalogo. Per ogni specie si compone un unico esempio di nove secondi, concatenando tre estratti da tre secondi con contesto. Si marcano gli intervalli positivi *solo sugli esempi di riferimento*. Per 15 specie tutti e tre gli originali dispongono di annotazioni CEB-XC. Per le altre dieci si usa un tratto acusticamente evidente già selezionato nella prova delle mappe su registrazioni Xeno-canto con sola specie focale dichiarata. In questi 30 riferimenti l’identità della specie riguarda la registrazione e l’esatto intervallo è stimato. Gli altri 45 riferimenti sono localizzati tramite le annotazioni. [Fonti, licenze e autori](acoustic-map-references.json)

**Inferenza.** Si usa il checkpoint ufficiale con SHA-256 `446140a40ad1893b4bc6da1f0a37b65a0418299717b3f8a195d3a53e7885f91e` alla revisione `2c5a4ae51db093142f2c9b9852e9f1cb98c87c8a`. La modalità audio usa l’encoder convoluzionale e il trasformatore del rilascio. L’unico parametro assente nel checkpoint appartiene al ramo separato per i metadati. I file vengono decodificati, ricampionati a 16 kHz, centrati per canale e convertiti in mono. La scansione usa finestre da 10 s con passo 5 s e conserva la parte centrale delle finestre sovrapposte secondo l’API degli autori. L’ultima finestra viene completata con zeri quando serve, anche per gli originali più brevi di 10 s. Si scartano i frame il cui centro cade nel padding. [Codice ufficiale](https://github.com/earthspecies/drasdic_api/tree/2c5a4ae51db093142f2c9b9852e9f1cb98c87c8a) · [Implementazione della prova](drasdic_runtime.py)

L’encoder del segnale viene calcolato una volta per finestra e riusato per tutti i riferimenti. Il classificatore temporale gira sulla GPU Intel Arc con OpenVINO. Le coppie riferimento–finestra che contengono un logit entro ±0,08 dalla soglia vengono ricalcolate in FP32. Sei confronti su dati di riferimento, inclusi esempi di una specie diversa, hanno dato scarto massimo assoluto rispetto a PyTorch di 0,02016 logit in FP16 e 0,000011 in FP32. Questo controllo campionario misura la fedeltà numerica dell’accelerazione. [Scansione e controlli](drasdic_trial.py)

**Criterio temporale.** La soglia di probabilità 0,50 è quella predefinita degli autori ed è fissata prima del test. Si applicano le loro regole di chiusura dei brevi vuoti e durata minima basate sull’esempio più breve della specie. Il calcolo conserva anche gli eventi che toccano l’inizio o la fine del file. La funzione pubblicata per eliminare i tratti brevi può omettere il tratto finale e riusare un indice non inizializzato sul bordo iniziale. Si conta una seconda specie quando almeno un frame di 20 ms, ancora parte di un evento valido e direttamente sopra soglia, ha il centro nell’intersezione dei due richiami. Un intervallo creato soltanto colmando un vuoto non basta. I conteggi per il picco dell’evento, la finestra storica e l’intero file permettono di valutare criteri diversi. I 30 successi di riferimento di BirdNET provengono da una finestra di cinque secondi. [Valutatore](drasdic_score.py)

**Falsi allarmi.** Si usano tutti i 400 Warblr storici annotati senza uccelli. Per ogni specie si segna ogni finestra storica di 5 s con almeno un frame positivo dell’evento, poi si uniscono finestre adiacenti attive per lo stesso nome. Per BirdNET si usano le medesime finestre e le decisioni già riprodotte sugli originali. Nel confronto a vocabolario comune si riconciliano i sinonimi scientifici. I 39 originali positivi hanno annotazioni parziali e non servono a stimare i falsi allarmi. [Riferimento BirdNET](segmented-historical.json)

## Riproduzione

Usare gli input del benchmark, le dipendenze di DRASDIC, SoundFile, SciPy e OpenVINO. Il codice e i pesi di terzi sono utilizzati localmente. L’ambiente della prova usa Python 3.12, PyTorch e torchaudio 2.11, x-transformers 1.30.1 e OpenVINO 2026.4.1. Ripristinare il checkout ufficiale in `verification-work/drasdic-upstream`, il checkpoint nella sua sottocartella `weights` e i riferimenti in `verification-work/acoustic-maps`. Includere il checkout ufficiale nel `PYTHONPATH` oppure installare il pacchetto ufficiale nel proprio ambiente. Da `research/bird-audio` eseguire nell’ordine:

```text
python drasdic_trial.py freeze
python drasdic_trial.py encode
python drasdic_trial.py scan
python drasdic_score.py
python drasdic_verify.py
```

Le predizioni per frame vengono conservate localmente per originale. Gli eventi esportati riportano nome, frame iniziale, fine esclusiva, frame del picco, probabilità al picco e tratti direttamente sopra soglia. Con queste informazioni il verificatore ricostruisce i conteggi anche senza rieseguire la rete. Una replica completa con l’API PyTorch pubblicata, su cinque coppie file–specie fra cui la cincia mora e un Warblr, ha verificato 2.396 decisioni di frame senza disaccordi di soglia. [Replica con l’API degli autori](drasdic_replay.py) · [Controlli numerici](drasdic-replay.json)

La scansione ha elaborato 960 finestre, ciascuna per 25 specie. Su 24.000 coppie, 2.283 sono state ricalcolate in FP32. Un riconteggio indipendente dagli eventi esportati ha riprodotto i recuperi, le perdite e tutti i conteggi per i 400 controlli. [Verificatore](drasdic_verify.py)

<details>
<summary>Verifica delle convenzioni del progetto</summary>

1. Accessi da UI a provider — non applicabile alla prova locale.
2. Provenienza — ID e impronte verificati per i 439 file, fonte e licenza dei riferimenti conservate nei manifest.
3. Rete — inferenza offline. Il checkpoint ufficiale è identificato per impronta.
4. Osservazioni e predizioni — gli eventi del modello sono archiviati separatamente dalle annotazioni usate per il punteggio.
5. Asset — i file audio e i pesi di terzi restano nell’area locale del benchmark.
6. Calcolo deterministico — controllati i bordi dei file e 100 maschere sintetiche con eventi interni, confrontate con l’implementazione pubblicata. Verificati nuovamente tutti i conteggi a partire dagli intervalli esportati.

</details>
