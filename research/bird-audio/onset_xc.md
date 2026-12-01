# Corpus telefonico Xeno-canto e CEB

Il [manifesto congelato](onset_xc_manifest.json) contiene 113 registrazioni e 409 record. I WAV e i FLAC occupano circa 470 MiB e si trovano in `%TEMP%/faunavia-onset-v3/xc`. I percorsi `audio` nel manifesto sono relativi a questa directory. Ogni registrazione conserva recordista e pagina originale, data, paese, dispositivo e microfono dichiarati, qualità, licenza e SHA-256. I riquadri conservano annotatore, tempi e frequenze originali, licenza e collegamento al set. Le etichette naturali sono parziali.

| Pannello | Sorgenti e record |
|---|---|
| Test naturale con riquadri | 42 sorgenti da tre autori. Solo sette sorgenti hanno due specie cronometrate. Tre ingressi ordinati nello stesso blocco di cinque secondi hanno due riquadri brevi, uno ha riquadri ampi. I tre casi con un'intersezione di almeno 100 ms includono almeno un riquadro ampio. |
| Test naturale con focale e sfondo | 67 file da 63 autori in 39 paesi. Le etichette valgono sull'intero file. |
| Test controllato | 246 FLAC da 32 coppie di 17 sorgenti. In 11 coppie la seconda specie appartiene alle 110 classi correggibili di v2. |
| Addestramento | Quattro sorgenti con riquadri da tre autori in tre paesi, 45 FLAC da cinque coppie e 73 finestre nel file `new-xc.npz`. |

Per una stima per registrazione usare `primary_for_estimate` sui record naturali. Il campo `anchor_s` è il tempo assoluto iniziale del riquadro della seconda specie. I record `overlap` richiedono un'intersezione di almeno 100 ms, `brief_overlap` conserva intersezioni più brevi e `ordered_same_window` indica due riquadri disgiunti che occupano almeno parte dello stesso blocco da cinque secondi. `ordered_file` conserva le successioni che richiedono un confronto sull'intero file. La precisione `bounded_time_frequency` richiede entrambi i riquadri tra 0,1 e 4,5 secondi, limite inferiore di almeno 70 Hz e banda di massimo 12 kHz. Nei casi con riquadri ampi l'intersezione documenta la sovrapposizione delle annotazioni. L'emissione simultanea resta incerta.

La coppia CEB [XC795302](https://xeno-canto.org/795302), registrata in Portogallo da José Godinho, documenta *Sitta europaea* e *Cyanistes caeruleus*, con ingresso della seconda alle 4,74 s. Nel pannello keniota l'annotatore di [XC1196191](https://xeno-canto.org/1196191) delimita *Ortygornis sephaena* e *Motacilla aguimp*. L'export di [XC1184498](https://xeno-canto.org/1184498/download/annotations) dichiara rilevazioni BirdNET e l'intera registrazione è esclusa.

## Ricerca e partizioni

Sono state interrogate 189 ricerche di catalogo con termini internazionali di dispositivo, microfono e commenti. I candidati temporali usano `ann:yes` senza vincolo di durata in ricerca, leggono l'export Annota-JSON di ogni scheda e includono le specie annotate diverse dalla focale. Sono risultate 73 ricerche vuote. Ventisei hanno raggiunto il limite per query. Due hanno restituito HTTP 503 dopo i tentativi disponibili, `ann:yes rmk:realme` e `ann:yes mic:phone` dopo quattro pagine. La chiave dimostrativa dell'API generale v3 è stata rifiutata. L'export Annota-JSON indicato dalle schede ha dato accesso ai riquadri e agli identificativi dei set. [Guida annotazioni XC](https://xeno-canto.org/article/318) · [Formato Annota-JSON](https://xeno-canto.org/article/321) · [API v3](https://xeno-canto.org/explore/api)

La verifica della pagina originale ha controllato 155 risultati XC temporali, 581 candidati a livello di file e 624 casi CEB rimasti dopo le esclusioni storiche. Quattro sorgenti CEB conservano i FLAC originali di CEB v1.1, perché i tempi del suo CSV si riferiscono a quell'audio. XC593359 è stata esclusa dopo la verifica della scheda, che documenta un registratore Zoom e un cavo telefonico usato come posatoio. [CEB v1.1](https://zenodo.org/records/21821133) · [Scheda XC593359](https://xeno-canto.org/593359)

Gli ID storici, gli autori e gli account di holdout e le impronte esatte disponibili sono esclusi. I nuovi split hanno nomi, account e modelli specifici dichiarati disgiunti. Le denominazioni generiche di telefono ricorrono su più autori e i seriali sono assenti. Il pannello `natural_timed_refit_exclusion` richiede un fit rifatto dopo aver rimosso Oliver Fowler da tutto lo sviluppo storico. Le sorgenti di Karol Łanocha entrano nel nuovo train dopo l'esclusione del suo gruppo dalla vecchia calibrazione. Il confronto d'onda su 47 candidati temporali materializzati, incluso il file poi escluso per le annotazioni BirdNET, ha trovato zero corrispondenze con 1.416 vecchi WAV decodificabili.

## Verifica e riproduzione

Le 291 miscele partono da intervalli annotati senza intersezioni con altre specie annotate nel donatore. Il manifesto fissa gli offset nei campioni nativi e a 48 kHz, i due guadagni e la seconda specie. La ricostruzione offline ha verificato lo scarto massimo di 1,20 × 10⁻⁷ sui campioni PCM e la posizione esatta delle inserzioni. L'energia relativa è riferita alle due tracce ritagliate. Le dissolvenze di 12 ms e i rumori residui dei donatori fanno parte del controllo.

Con le dipendenze del benchmark installate, la verifica offline esegue hash, decodifica, confini degli eventi e controlli dello split. Il comando di ricostruzione usa una directory di lavoro distinta e il manifesto come inventario delle sorgenti. Il comando di estrazione usa esclusivamente il train.

```powershell
python -B research/bird-audio/onset_xc_build.py verify
python -B research/bird-audio/onset_xc_build.py build --fixed-sources research/bird-audio/onset_xc_manifest.json --work "$env:TEMP/faunavia-onset-v3-replay/xc" --output "$env:TEMP/faunavia-onset-v3-replay/xc/rebuilt.json"
python -B research/bird-audio/onset_xc_features.py
```
