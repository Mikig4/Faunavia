# Registrazioni NBM di migrazione notturna

Il rilascio NBM v4 contiene registrazioni di campo originali raccolte in Francia e WAV preparati dagli autori a partire da Xeno-canto. Il [manifesto NBM](corpus10k_nbm.jsonl.gz) contiene soltanto i WAV acquisiti e verificati. L’identificativo `xc_id` preserva il collegamento al media Xeno-canto. I tempi delle annotazioni sono relativi al WAV di NBM. La raccolta mantiene lo split pubblicato in `source_split`, compresa la distinzione tra il materiale di addestramento e il test originale. [Rilascio NBM v4](https://zenodo.org/records/17573913)

## Identità dell’audio e annotazioni

I percorsi degli originali derivano dagli indici di Earth Species Project. La verifica di ogni file usa la dimensione e il CRC-32 del membro corrispondente nella directory centrale del rilascio Zenodo. Il manifesto aggiunge SHA-256, frequenza di campionamento, durata e numero di canali. Il controllo esclude WAV la cui sequenza di byte differisce dal membro Zenodo. Tutte le annotazioni incluse rientrano nella durata del file corrispondente. [Indici ALP del dataset NBM](https://projects.earthspecies.org/alp-data/1.12.0/datasets-available/#nocturnalbirdmigration)

I tre controlli campione sugli originali `000040.wav`, `anthus_hodgsoni#758155.wav` e `anthus_trivialis#825747.wav` hanno verificato direttamente i corrispondenti `.txt` nel rilascio Zenodo. I nomi e gli estremi temporali degli intervalli coincidono con le tabelle ALP in ciascun campione. Il manifesto conserva le etichette non risolte come intervalli con `species: null`. La specie assente da una tabella rimane sconosciuta.

## Filtro e raggruppamento

I nomi avicoli vengono risolti nelle tabelle eBird. I membri con la stessa coppia CRC e dimensione conservano un solo WAV e gli identificativi alternativi di rilascio. Il filtro controlla gli ID Xeno-canto e le impronte già presenti nei materiali Faunavia. Il campo `recorder` rimane ignoto quando la sorgente non lo documenta. Gli originali francesi hanno un gruppo comune conservativo perché il rilascio non identifica il deployment. Per i WAV derivati da Xeno-canto, il gruppo usa il recordista attribuito per ID da Naturalis o dall’indice ESP quando disponibile. Le sorgenti senza recordista risolto hanno un gruppo comune.

Gli originali francesi sono CC BY 4.0. I WAV derivati da Xeno-canto conservano la licenza indicata da NBM e la fonte originale. Il filtro di ammissione richiede una licenza riconosciuta priva di ND e registra le esclusioni nel [riepilogo](corpus10k_nbm_summary.json). Il rilascio mantiene gli attributi di provenienza per ogni registrazione. [Condizioni audio del rilascio](https://zenodo.org/records/17573913)

## Riproduzione

Lo [script di acquisizione](corpus10k_nbm.py) legge i tre CSV ALP, `metadata.csv` e la porzione finale verificata dello ZIP originale. Richiede almeno una tabella eBird con `--taxonomy`. I percorsi audio nel manifesto sono relativi a `%LOCALAPPDATA%/Faunavia/datasets/uccelli-10k/ambientali/nbm`. Il manifesto può essere usato per ripristinare file singoli dagli URL salvati controllando di nuovo il CRC e lo SHA-256.

| Sorgente | SHA-256 |
|---|---|
| Porzione finale ZIP del rilascio NBM | `edbdc42370de8512199f65fba62bb14f9f705038c80aea098615bf015a2de2e8` |
| `metadata.csv` | `1ec6b490eaf04413b292f471a095f12d73ed7ac084a7f0bcabb905ef924e134f` |
| ALP `train_nonxc_v2_1.csv` | `ca2dc3bef7fe476cb3c2b6237c437242fd3885be7cda0f17e803f39cc0879537` |
| ALP `train_xc_v2_1.csv` | `fa7e22063e97db165bffc341744edef3c925f3d994fc88efe9a84cc0295c2962` |
| ALP `test_v2_1.csv` | `b50c737c9b28fb01235493ff78492f39e85f8dc6a4d5b5e18a4ddbdc491592b6` |
