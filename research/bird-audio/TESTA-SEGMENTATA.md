# Testa BirdNET addestrata su registrazioni segmentate

**Nel test riservato la nuova testa riconosce 95 seconde specie su 151 sovrapposizioni annotate. BirdNET ne riconosce 93. La testa recupera 5 dei 58 casi persi dalla base e perde 3 dei 93 già riconosciuti.** Il guadagno netto è di 1,32 punti percentuali, con intervallo al 95% da −2,70 a +6,78 punti su 2.000 ricampionamenti appaiati per gruppo. Il risultato più netto è sul rumore. I falsi eventi scendono da 42 a 33 in 101 minuti. [Pesi della testa](segmented-head.npz) · [Decisioni congelate per finestra e per file](segmented-test.json.gz)

## Unico passaggio sul test

I 2.064 originali riservati appartengono a 413 gruppi distinti. Comprendono 1.458 positivi e 606 controlli Freefield1010 con assenza di uccelli annotata da persone. Dopo il blocco di pesi, soglie e codice, i due sistemi hanno condiviso una sola estrazione BirdNET FP32 nativa su 24.297 finestre. Le 2.064 ricevute sono successive al blocco. Un conteggio indipendente ha riprodotto tutti i 4.128 esiti modello–registrazione dalle decisioni salvate, senza riaprire l’audio. [Blocco prima del test](segmented-lock.json) · [Verificatore](segmented_verify.py)

| Misura sul test | BirdNET+ | Nuova testa |
|---|---:|---:|
| Seconda specie nella finestra della sovrapposizione | 93/151 | **95/151** |
| Specie focale indicata nel file, tutti i dispositivi | **1.086/1.236** | 1.082/1.236 |
| Altre specie indicate nei file con focale, tutti i dispositivi | 393/580 | **399/580** |
| Specie focale indicata nei file da telefono | **512/583** | 509/583 |
| Altre specie indicate nei file da telefono | 290/433 | **292/433** |
| Falsi eventi sui 606 controlli | 42 | **33** |
| Falsi eventi al minuto | 0,416 | **0,327** |
| File con almeno un falso allarme | 35/606 | **28/606** |

Le 151 sovrapposizioni riguardano 50 gruppi. Provengono da CEB–Xeno-canto (62), BIRDeep (60), Cornell ENA (22), HSN (3), NBM (3) ed El Silencio (1). Nessuna ha un telefono documentato. Sui 604 originali telefonici riservati, 247 citano una o più specie oltre alla focale, per un totale di 433 coppie specie–file. Il miglioramento telefonico di 2/433 riguarda il nome proposto nell’intero file. Il suo intervallo al 95% va da −0,57 a +1,97 punti. Il punteggio sulle sovrapposizioni ha la risoluzione di una finestra di cinque secondi.

I controlli Freefield provengono da 108 contributori. La testa riduce il conteggio in nove file, elimina tutti gli allarmi in sette e non lo aumenta in alcun file. La differenza è di −0,089 falsi eventi al minuto (intervallo al 95% da −0,155 a −0,026 sul ricampionamento dei contributori). Il corpus dei negativi era già stato descritto con la base BirdNET. I gruppi riservati sono nuovi per l’addestramento e la scelta della testa. L’appartenenza dei singoli originali al preaddestramento esterno di BirdNET rimane incerta.

### Casi in cui cambia il riconoscimento durante la sovrapposizione

| Originale | Seconda specie | Intervallo simultaneo (s) | Esito della testa rispetto a BirdNET |
|---|---|---:|---|
| XC120263 | *Corvus corone* | 0,80–1,22 | Recuperata |
| BIRDeep AM8, 23 maggio 2023, 10:40 | *Luscinia megarhynchos* | 12,03–12,16 | Recuperata |
| ENA MABI 5250 | *Setophaga pinus* | 31,95–32,12 | Recuperata |
| ENA MABI 5382 | *Mniotilta varia* | 1,38–1,85 | Recuperata |
| ENA SIMR 2245 | *Setophaga fusca* | 3,73–5,40 | Recuperata |
| XC703960 | *Erithacus rubecula* | 0,47–1,19 | Persa |
| XC703966 | *Coccothraustes coccothraustes* | 0,31–0,42 | Persa |
| BIRDeep AM8, 23 maggio 2023, 06:00 | *Emberiza calandra* | 5,77–6,30 | Persa |

## Addestramento e cross-validation

Lo sviluppo ha usato **9.810 positivi e 5.148 negativi**, per un totale di **14.958 originali, 2.100 gruppi e 138.157 finestre**. Abbiamo assegnato ogni gruppo prima della segmentazione. Identificativo originale, registrazione madre, impronta del file, impronta PCM disponibile e gruppo autore/sito sono disgiunti tra le sei partizioni. I 39 audio storici sono esclusi. Le finestre durano 5 s con passo 2,5 s e coprono anche la coda del file. Nel training aggreghiamo i ritagli con etichette deboli per registrazione. Nella misura sulle sovrapposizioni ogni originale contribuisce con un solo caso. [Pannello e assegnazioni](segmented-panel.json.gz) · [Indice delle feature e controllo FP32](segmented-development.json.gz)

La testa apprende una correzione limitata dei logit usando embedding BirdNET di 1.280 dimensioni. Un’etichetta debole supervisiona il massimo sulle finestre dello stesso file. I richiami con tempi noti supervisionano direttamente le finestre compatibili, con un campionamento aggiuntivo della seconda voce annotata. Gli originali con etichette parziali contribuiscono anche a mantenere i punteggi della base sulle classi senza riferimento. Dai lavori di Ilse, Hershey, Permana e sugli embedding bioacustici derivano rispettivamente la supervisione per insieme, l’uso separato delle etichette temporali, la separazione per autore e il trasferimento con codificatore congelato. [Protocollo, paper e comandi di riproduzione](TESTA-SEGMENTATA-PROTOCOLLO.md)

La cross-validation a cinque partizioni ha confrontato 32 configurazioni allenate. La scelta rispetta il budget complessivo di falsi eventi della base sullo sviluppo e privilegia il riconoscimento della seconda voce. Ha selezionato **3 epoche, correzione piena e soglia 0,30**. Il riaddestramento finale sull’intero sviluppo ha prodotto 535 correzioni di specie non nulle. Le altre specie aviarie mantengono il comportamento nativo alla soglia 0,25. [Tutte le configurazioni e gli esiti fuori campione](segmented-cv.json.gz) · [Vocabolario](segmented-vocabulary.json)

| Partizione di validazione | Gruppi | Sovrapposizioni | BirdNET recupera | Testa recupera | Falsi BirdNET | Falsi testa |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 422 | 116 | 83 | 87 | 72 | 74 |
| 2 | 425 | 237 | 160 | 167 | 38 | 35 |
| 3 | 417 | 158 | 97 | 106 | 84 | 75 |
| 4 | 429 | 136 | 79 | 85 | 19 | 17 |
| 5 | 407 | 121 | 87 | 88 | 25 | 16 |
| Totale fuori campione | 2.100 | 768 | 506 | **533** | 238 | **217** |

In validazione la testa recupera 32 casi e ne perde 5. Il vantaggio sulle sovrapposizioni si riduce da +3,52 punti in validazione a +1,32 nel test. Terrei BirdNET come riferimento per le osservazioni da smartphone. La nuova testa è una candidata per ridurre i falsi avvisi. Per stabilire se aiuti sulla seconda voce dei telefoni serve un pannello telefonico indipendente con intervalli annotati per entrambe le specie.
