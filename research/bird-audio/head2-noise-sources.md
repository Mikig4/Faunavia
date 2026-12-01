# Negativi telefonici per il secondo esperimento BirdNET+

## Fonte adottata

Warblr raccoglie registrazioni effettuate con smartphone nel Regno Unito. DCASE pubblica per lo sviluppo 8.000 clip con un’etichetta binaria di presenza di vocalizzazioni avicole. Delle 1.955 clip con `hasbird=0`, le 360 del test Faunavia precedente sono escluse. L’audio è CC BY 4.0, attribuzione a Dan Stowell e ai partecipanti Warblr. Nell’analisi degli autori compaiono anche parlato, fischi e suoni televisivi. L’etichetta negativa deriva dalla revisione del dataset ed è soggetta a errori di annotazione. [DCASE Task 3](https://dcase.community/challenge2018/task-bird-audio-detection) · [Studio della raccolta e dell’annotazione](https://doi.org/10.1111/2041-210X.13103) · [Archivio audio degli autori](https://archive.org/details/warblrb10k_public)

Lo script `head2_noise.py` ordina per SHA-256 di `faunavia-head-v2/warblr-negative/2026-12-01/{id}` gli ID rimasti e fissa nell’ordine 180 clip per il test, 180 per train, 60 per tune e 60 per calibrazione, senza consultare punteggi. Controlla ID, SHA-256 dei WAV e SHA-256 dei campioni PCM con formato, anche rispetto alle 360 clip storiche. Le finestre complete di cinque secondi di ciascuna clip condividono il gruppo della registrazione. Il CSV pubblico contiene ID, dataset ed etichetta, quindi l’indipendenza è verificata per clip e contenuto identico. Dispositivo, autore, sito e sessione possono ricorrere tra sviluppo e test. L’eventuale inclusione di queste clip nel preaddestramento di BirdNET+ resta incerta.

Lo sviluppo usa il dominio `phone-warblr-negative` e scrive i negativi sulle sole colonne `Aves` del vocabolario BirdNET+, lasciando a −1 le classi senza supervisione. Il pannello `Warblr-negative-v2` rimane allo stadio di inventario audio. Il comando `extract` legge esclusivamente i WAV di sviluppo. Le clip non sono classificate per tipo di rumore e il campionamento non arricchisce i casi secondo la difficoltà stimata dal modello.

L’estrazione ha prodotto 578 finestre da 297 registrazioni, con 346 finestre in train, 115 in tune e 117 in calibrazione. Tre clip di train durano da 0,96 a 2,74 secondi e restano nel registro di acquisizione. La verifica dello sviluppo ha trovato almeno un punteggio avicolo di BirdNET+ ≥ 0,25 in 39 finestre di train, 13 di tune e 14 di calibrazione. Il test copre 30,20 minuti nominali di audio.

## Fonti per una verifica di trasferimento

| Raccolta | Acquisizione ed etichette |
|---|---|
| Freefield1010 | Fonte indipendente con etichette umane avicole presenza/assenza. Per la maggior parte dei file manca il dispositivo, quindi permette un controllo su audio ambientale di origine mista. [DCASE Task 3](https://dcase.community/challenge2018/task-bird-audio-detection) · [Studio delle sorgenti di acquisizione](https://doi.org/10.1111/2041-210X.13103) |
| Valutazione originale DCASE | Include 2.000 clip Warblr, Chernobyl registrato da unità autonome e richiami notturni polacchi. I download pubblici di valutazione offrono audio e un modello di submission privo delle etichette. [DCASE Task 3](https://dcase.community/challenge2018/task-bird-audio-detection) |
| TUT Urban Acoustic Scenes Mobile | Comprende riprese in parallelo da dispositivi differenti, con classi di scena. Per ottenere negativi avicoli servirebbe annotare e verificare direttamente la presenza di versi nei segmenti selezionati. [DCASE Task 1](https://dcase.community/challenge2018/task-acoustic-scene-classification) |
| Dawn Chorus | Raccolta in larga parte da dispositivi mobili. Il sottoinsieme annotato usato nello studio è disponibile solo su eventuale richiesta, con permesso di chi ha fornito i dati. [Progetto Dawn Chorus](https://dawn-chorus.org/participate/) · [Dichiarazione di disponibilità dello studio](https://doi.org/10.1038/s41598-025-00996-2) |
| Muuttolintujen kevät | Registrazioni telefoniche finlandesi con rilevamenti automatici. L’archivio pubblico FinBIF descrive osservazioni, tempi e probabilità del classificatore. L’assenza di un rilevamento automatico lascia incerta l’assenza di vocalizzazioni. [Scheda FinBIF](https://ipt.laji.fi/resource?r=mlk&v=1.1) · [Metodi del progetto](https://doi.org/10.1038/s41559-025-02966-3) |

## Riproduzione

Con i metadati e i WAV storici in `%TEMP%\faunavia-head-v1`, il primo comando scarica le clip nuove e scrive i due manifesti. Il secondo usa i pesi originali e la tabella delle classi già verificati in `%TEMP%\faunavia-bird-eval` e produce `new-negatives.npz`.

```powershell
$head2 = Join-Path $env:TEMP 'faunavia-head-v2'
python -B research/bird-audio/head2_noise.py prepare $head2
python -B research/bird-audio/head2_noise.py extract $head2
```
