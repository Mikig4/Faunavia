# Audit della separazione di versi sovrapposti

27 novembre 2026 · Faunavia, esperimenti offline

Userei BirdNET+ sull’audio originale come baseline. Sulle 39 registrazioni da telefono Bird-MixIT ha recuperato quattro seconde specie in più a soglia 0,25, con nove proposte aviarie non annotate in più. Nelle miscele controllate c’è un margine molto più ampio usando le sorgenti note. Gli estrattori provati qui possono attenuare anche il verso bersaglio durante la sovrapposizione. Una traccia può migliorare il SI-SDR sui cinque secondi e dare al classificatore meno indizi utili.

## Audit dei risultati esistenti

**Filtro del fondo.** Nelle 39 registrazioni Xeno-canto da telefono con sovrapposizione verificata di almeno 100 ms, la seconda specie figura nei primi tre in 34/39 casi sull’originale e 32/39 dopo il filtro. Entrambe passano da 29/39 a 27/39. La differenza sulla seconda specie ha p = 0,50 al test esatto appaiato di McNemar. Il livello RMS cala di appena 0,113 dB in mediana. Il livello del singolo verso sul campo resta ignoto. [Campione, fonti e protocollo](TELEFONI.md)

**NMF guidata per specie.** Abbiamo ricalcolato le 27 coppie CEB con sonde tenute fuori dalla banca di 54 specie. Il bersaglio è la seconda sorgente, scalata a 0, −6 e −12 dB rispetto alla prima. Il controllo usa (P_2/(P_1+P_2)), con le potenze delle due sorgenti vere, e la stessa fase del mix e la stessa STFT/ISTFT dell’estrattore. È un riferimento diagnostico riproducibile in simulazione. La tabella riporta la mediana del guadagno di SI-SDR sul mix e il numero di seconde specie nei primi tre.

| Bersaglio rispetto alla prima | ΔSI-SDR NMF | ΔSI-SDR Wiener ideale | Mix top 3 | NMF top 3 | Wiener ideale top 3 |
|---:|---:|---:|---:|---:|---:|
| 0 dB | −1,30 dB | +17,35 dB | 20/27 | 12/27 | 23/27 |
| −6 dB | +2,98 dB | +21,00 dB | 19/27 | 10/27 | 25/27 |
| −12 dB | +3,59 dB | +25,12 dB | 17/27 | 10/27 | 24/27 |

Sui due esempi italiani XC785326 e XC807426 gli stem NMF delle specie bersaglio coincidono campione per campione con quelli già esportati. L’errore RMS relativo del passaggio STFT → ISTFT è circa −141 dB. Il principale margine osservato è dunque nella stima della maschera. La possibilità di recuperare gli indizi con una maschera ideale non dimostra che si possano stimare gli stessi coefficienti su un mix di campo. Ad esempio su XC785326 la capinera scende dal 2º al 125º posto sul suo stem. [Miscele, clip italiane e banca](ESTRAZIONE.md)

**Estrattore temporale.** Sulle stesse 27 coppie centrate, abbiamo assegnato i due stem alle sorgenti massimizzando la somma dei SI-SDR sui cinque secondi. Tenendo ferma quell’assegnazione, abbiamo ricalcolato il risultato sul solo tratto comune alle sonde (mediana 0,87 s). Il guadagno sulla seconda specie a 0/−6/−12 dB passa da +0,65/+1,79/+2,00 dB sull’intera finestra a +0,04/+0,08/−1,88 dB sul tratto comune. Sul tratto comune migliorano entrambe rispettivamente in 10/27, 6/27 e 6/27 coppie. Questo intervallo include tutto il supporto temporale comune delle sonde e può contenere pause tra le note.

Nei 48 file da telefoni LG, la correlazione mediana fra gli stem è 0,834 e il livello RMS dello stem più debole è −19,8 dB rispetto al mix. Sono misure sulle tracce prodotte. Le annotazioni LG al secondo danno co-occorrenza, con simultaneità delle singole note incerta. A soglia 0,25 il mix recupera 32/48 seconde specie con 263 proposte aviarie non annotate, mentre la fusione con gli stem arriva a 33/48 con 303. Alla soglia scelta sulla calibrazione il temporale ottiene 31/48 con 267. Un confronto retrospettivo a parità di 263 proposte lascia il temporale a 31/48. Le annotazioni possono omettere specie realmente presenti. [Addestramento, soglie e telefoni LG](ESTRATTORE-TEMPORALE.md)

**Bird-MixIT.** Qui il modello riceve segmenti mono da cinque secondi a 22,05 kHz e produce quattro stem anonimi. Il port PyTorch restituisce la forma attesa e la somma degli stem riproduce il mix nei due controlli italiani con errore massimo di 1,5 × 10⁻⁸ per campione alla frequenza del separatore. Questo verifica la conservazione del mix. La fedeltà di ciascuno stem richiede riferimenti separati. La parità numerica con l’implementazione TensorFlow resta fuori da questa verifica. [Modello ufficiale](https://github.com/google-research/sound-separation/tree/master/models/bird_mixit) · [Configurazione Faunavia e port usato](METODI.md) · [Esperimento precedente](SOLO-VERSO.md)

## Prova su 39 telefoni con Bird-MixIT

Stesse finestre e stesso classificatore del test del filtro. Abbiamo confrontato i punteggi del mix con due massimi per classe. Il primo combina il mix con i quattro stem. Il secondo combina il mix con quattro versioni ottenute interpolando i campioni dell’originale e di ciascuno stem al 50%, senza ritoccare il gain. I conteggi delle proposte aviarie escludono le due specie bersaglio e, per i file CEB, le altre specie annotate nella finestra. Le annotazioni degli altri file sono parziali.

| Misura | Originale | Originale + stem | Originale + stem interpolati |
|---|---:|---:|---:|
| Seconda specie nei primi tre | 34/39 | 35/39 | 32/39 |
| Entrambe nei primi tre | 29/39 | 30/39 | 28/39 |
| Proposte aviarie non annotate nei primi tre | 36 | 34 | 36 |
| Seconda specie a punteggio ≥0,25 | 30/39 | 34/39 | 31/39 |
| Entrambe a punteggio ≥0,25 | 26/39 | 30/39 | 28/39 |
| Proposte aviarie non annotate a punteggio ≥0,25 | 11 | 20 | 14 |

Nei primi tre, la fusione con gli stem recupera tre seconde specie e ne perde due. A soglia 0,25 recupera quattro seconde specie senza perderne alcuna, con nove proposte non annotate in più. L’interpolazione recupera una seconda specie con tre proposte in più. Prendendo a posteriori, per ciascuna variante, la soglia più bassa fra i punteggi osservati che rispetta le 11 proposte non annotate dell’originale, si ottengono 33/39 seconde specie e 29/39 coppie con gli stem (circa 0,404602), 31/39 e 27/39 con l’interpolazione (circa 0,316759), contro 30/39 e 26/39 sull’originale. Le soglie sono ricavate dagli stessi 39 casi e vanno verificate su un test indipendente.

## Controllo con riquadri annotati su 31 telefoni

Per i 31 CEB-XC con riquadri della seconda specie abbiamo mantenuto la finestra di cinque secondi e il guadagno di acquisizione. Su ogni file BirdNET+ riceve l’originale, la versione ritagliata in tempo tramite maschera STFT e la versione ritagliata in tempo e frequenza. La maschera usa l’unione dei riquadri del bersaglio dentro la finestra. Entrambe le varianti usano Hann da 1.024 campioni, passo 256, con rampa di 16 ms ai bordi temporali e 62,5 Hz ai bordi in frequenza. I file e i ranghi dell’originale coincidono con quelli archiviati.

| Seconda specie | Originale | Maschera temporale | Maschera tempo–frequenza |
|---|---:|---:|---:|
| Primo posto | 8/31 | 12/31 | 26/31 |
| Primi tre | 29/31 | 29/31 | 27/31 |
| Punteggio ≥0,25 | 26/31 | 24/31 | 23/31 |
| Variazione mediana di RMS rispetto al mix | — | −1,22 dB | −10,00 dB |

La maschera tempo–frequenza porta più spesso la seconda specie in testa, ma a soglia 0,25 salva due casi e ne perde cinque. Appaiando l’RMS delle tre versioni senza clipping, il top 1 resta 8/31, 12/31 e 25/31 e gli altri conteggi restano identici. Il livello da solo spiega quindi poco del risultato a soglia. Sul merlo di XC807426 il rango passa da 3 a 4 a 17 e il punteggio scende da 0,085 a 0,065 a 0,008. Il colombaccio di XC785326 mantiene il primo posto. Le annotazioni forniscono in anticipo il bersaglio da mascherare. Questa prova misura l’effetto del ritaglio sul classificatore. La stima delle proposte spurie richiede riquadri stimati su tutta la finestra, mentre la fedeltà degli stem richiede sorgenti separate.

## Metodi da confrontare

| Priorità | Metodo | Evidenza e limite del trasferimento |
|---|---|---|
| 1 | Rilevamento diretto per istante e localizzazione tempo–frequenza | BirdCODE offre punteggi per classe a risoluzione di circa 132 ms. L’aggregazione predefinita può unire eventi a meno di un secondo di distanza, perciò la prova di sovrapposizione deve usare i punteggi dei singoli frame. BirdBox offre riquadri senza classe. Nel lavoro di Hexeberg e colleghi RF-DETR large raggiunge F1 medio 83,4% a Singapore e 63,2% alle Hawaii con IoMin@0,5, contro 69,6% e 24,2% con IoU@0,5. Un riquadro localizza un evento e può inglobare energia di altre sorgenti. [BirdCODE](https://github.com/earthspecies/sound-event-detection) · [Pesi BirdCODE](https://huggingface.co/EarthSpeciesProject/sed-birdcode) · [BirdBox](https://github.com/org-arl/birdwatch-public/tree/master/birdbox) · [Pesi BirdBox](https://github.com/org-arl/birdwatch-public/releases/tag/models-v1) · [Studio, tabella 2](https://arxiv.org/html/2606.10407v2#S3) |
| 2 | Fusione vincolata al mix | Wang e colleghi limitano il punteggio di ogni classe sugli stem in funzione del punteggio sul mix, poi prendono il massimo per classe. Sullo stesso ensemble, il macro-mAP passa da 0,477 con massimo semplice a 0,485 in Finlandia e da 0,551 a 0,553 in Madagascar. Il classificatore e i separatori dell’articolo sono diversi da quelli di Faunavia. La regola è verificabile con BirdNET+ e Bird-MixIT, con calibrazione su registrazioni distinte. [Metodo MCM](https://arxiv.org/html/2607.03221v1#S2.SS3) · [Risultati, tabella 2](https://arxiv.org/html/2607.03221v1#S4.SS2) |
| 3 | Estrazione guidata da un esempio audio | CLAPSep accetta esempi positivi e negativi e produce una traccia mono a 32 kHz. USS espone anche un ingresso da cartella di esempi con `--queries_dir`. Sono alternative concrete alla banca NMF. Occorre provare esempi di specie corretti, simili e assenti su registrazioni indipendenti. Il codice CLAPSep è MIT e la licenza dei pesi distribuiti resta da confermare separatamente. [CLAPSep, risultati multimodali](https://arxiv.org/html/2402.17455v2#S5.SS2) · [Codice CLAPSep](https://github.com/Aisaka0v0/CLAPSep) · [USS](https://github.com/bytedance/uss#25-separate-by-queries) |
| 4 | Separazione supervisionata o guidata da F0 | BioCPPNet separa individui della stessa specie in miscele additive simulate. Nei macachi a due individui la configurazione STFT ottiene 26,1 dB di SI-SDR assoluto e 93,7% di identificazione individuale dopo separazione, rispetto al 99,3% su singoli versi. Nei pipistrelli con tre individui esclusi dall’addestramento ottiene 10,0 dB di SI-SDR. Il repo espone addestramento e valutazione, senza un checkpoint aviario verificato. Nel caso musicale di Li, Woodruff e Wang, su venti miscele di Bach la separazione ottiene un SNR medio di 14,7 dB con frequenze fondamentali note, 12,1 dB assegnando le frequenze stimate per altezza e 5,1 dB nelle tre miscele con incroci. L’approccio è un controllo per versi armonici. Richiami a banda larga, incroci e passaggio dall’altezza all’identità richiedono verifiche proprie. [BioCPPNet](https://doi.org/10.1038/s41598-021-02790-2) · [Codice BioCPPNet](https://github.com/earthspecies/cocktail-party-problem) · [Studio F0](https://pnlwang.github.io/papers/LWW.taslp09.pdf) |

L’*observation adding* del pilot viene dal lavoro di Iwamoto e colleghi sul parlato. Nei dati reali CHiME-4 con WavLM la WER passa da 4,8% sul mix a 9,4% sulla stima Conv-TasNet e a 4,3% mescolando il 60% del mix con il 40% del segnale stimato. L’interpolazione attenua gli artefatti e reintroduce anche parte dell’interferenza. Nel pilot aviario al 50%, gli stem interpolati hanno dato un recupero minore degli stem interi e un incremento più contenuto delle proposte non annotate. [Iwamoto e colleghi, sezione 4](https://arxiv.org/html/2311.11599#S4) · [Ricetta ESPnet](https://github.com/espnet/espnet/tree/master/egs2/chime4/enh_asr1)

## Prossimo confronto

Sui 31 telefoni con annotazioni CEB riusare l’originale e le due maschere annotate, poi aggiungere i riquadri stimati da BirdBox e il rilevamento diretto BirdCODE. La maschera rettangolare usa i confini annotati, mentre il Wiener ideale usa i segnali sorgente separati.

Per il test confermativo scegliere metodo e soglia su file, telefoni o siti di calibrazione separati. Riportare sul test seconde specie, coppie complete, proposte aviarie non annotate a parità di budget, casi salvati e persi, oltre ai costi d’inferenza. Misurare SI-SDR sull’intera finestra e sul solo tratto di effettiva sovrapposizione quando esistono sorgenti isolate. Controllare le proposte aggiuntive ascoltando gli intervalli e verificando le annotazioni. Servono ancora registrazioni italiane indipendenti e telefoni rappresentativi dell’uso previsto.

## Riproduzione e dati per caso

[Risultati dell’audit](audit-separation-results.json) contiene misure per coppia e livello, controlli italiani, ranghi del filtro, misure sulle due uscite temporali e predizioni delle due prove su telefoni. Per le mediane temporali sopra, selezionare `offset_ms == 0` e l’elemento con indice 1 dei vettori di miglioramento. Le stesse 27 coppie sono disponibili anche con uno spostamento temporale di 125 ms per verifica. I conteggi a soglia dell’estrattore temporale si ricavano dalle [predizioni LG](temporal-predictions.jsonl) e dal [riepilogo](temporal-predictions.summary.json). Il confronto retrospettivo Bird-MixIT copre soglie da 0,25 in su, il dominio dei punteggi salvati. Scorrere i valori distinti di `at_025` in ordine crescente e contare quante voci da `at_025_unannotated_birds` rimangono sopra soglia.

Per ricostruire banca e sonde seguire i comandi di [estrazione](ESTRAZIONE.md). Centrare ciascuna sonda in 160.000 campioni, normalizzarne la norma L2 a uno, scalare la seconda e sommare. Per il riferimento Wiener calcolare le potenze con la STFT di `target_extract.py`, moltiplicare lo spettro complesso del mix per `P2 / max(P1 + P2, 1e-15)` bin per bin e ricostruire con ISTFT e taglio a 160.000 campioni. Per i controlli LG usare il checkpoint di [addestramento](ESTRATTORE-TEMPORALE.md) identificato dallo SHA-256 nei risultati e i file del [manifesto](temporal-phones.json).

Per il pilot usare l’ambiente e i pesi del [protocollo Bird-MixIT](METODI.md), con l’archivio telefonico preparato come in [TELEFONI](TELEFONI.md) e `ceb-xc.csv` nella stessa cartella dei file estratti. Dalla cartella dell’audit:

```sh
python observation_adding_pilot.py CARTELLA_AUDIO CARTELLA_MODELLI pilot.json
python oracle_ceb_xc_pilot.py CARTELLA_AUDIO CARTELLA_MODELLI riquadri.jsonl
python oracle_ceb_xc_pilot.py CARTELLA_AUDIO CARTELLA_MODELLI riquadri-rms.jsonl --match-rms
```
