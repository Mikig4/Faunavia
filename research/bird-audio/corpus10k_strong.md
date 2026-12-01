# Registrazioni ambientali con tempi annotati

Il [manifesto](corpus10k_strong.jsonl.gz) contiene 160 WAV interi come pubblicati e 14 estratti FLAC pubblicati da altrettante registrazioni A2O di due ore. In totale copre 227,46 minuti, 161 nomi scientifici e 5.783 intervalli, di cui 5.729 attribuiti a una specie. Ogni file contiene almeno due specie aviarie annotate da persone. In 143 file almeno due intervalli di specie distinte si intersecano per 0,1 s o più. L'intersezione riguarda le finestre annotate e può comprendere pause fra sillabe.

| Raccolta | WAV interi | Estratti FLAC | File con intersezione ≥ 0,1 s | Siti o deployment | Dispositivo |
|---|---:|---:|---:|---:|---|
| WABAD | 147 | 0 | 126 | 6 | AudioMoth e Song Meter Mini |
| El Silencio Multi-Taxonomic | 13 | 0 | 13 | 2 | AudioMoth |
| Australian Acoustic Observatory | 0 | 14 | 12 | 6 | Sensori acustici solari Frontier Labs |

## Provenienza e annotazioni

- **WABAD**. 55 WAV da VIL, 43 da PITI, 14 da HAR, 12 da DYOM, 12 da POZO e 11 da GLEN. Le edizioni usate di `Pooled annotations.csv` e `Metadata.csv` sono fissate in [inputs.json](inputs.json). Gli esperti locali hanno annotato tempi e frequenze. Applichiamo CC BY-NC 4.0 come dichiara la descrizione del deposito, che nei metadati strutturati indica CC BY 4.0. Gli archivi integrali PITI e VIL corrispondono agli MD5 pubblicati. Per gli altri siti ogni membro ammesso corrisponde al CRC-32 della directory centrale dello ZIP. [Pérez-Granados e colleghi, rilascio WABAD](https://zenodo.org/records/20513304)
- **El Silencio**. 12 originali da H64 e uno da H82, tutti di un minuto. Le etichette `AVE` sono risolte tramite il dizionario degli autori. I 54 intervalli di uccelli senza specie risolta conservano il codice sorgente e hanno `species: null`. Entrambi i CSV corrispondono agli MD5 pubblicati. Audio e annotazioni CC BY 4.0. [Cañas e colleghi, rilascio El Silencio](https://zenodo.org/records/17064353) · [Protocollo di annotazione](https://github.com/redecoacustica/elsilencio-dataset/blob/main/Protocol.pdf)
- **A2O**. I 14 FLAC sono estratti pubblicati selezionati dagli autori per l'annotazione ornitologica. Gli eventi positivi provengono da `hoplite_annotations.csv` nello ZIP. Gli offset sono relativi al FLAC distribuito. `parent_id` conserva l'identificativo A2O della registrazione di due ore. L'offset dell'estratto nel file madre resta ignoto. Audio © Queensland University of Technology e annotazioni © Google LLC, entrambi CC BY 4.0. [Doohan e colleghi, rilascio A2O](https://zenodo.org/records/23108062) · [Hardware e protocollo di acquisizione](https://doi.org/10.1111/2041-210X.13660)

Le 174 righe hanno `phone_verified: false`. Sono esempi ambientali per sviluppo. I gruppi corrispondono al sito o al deployment, così registrazioni vicine o consecutive possono restare nello stesso split. SHA-256, nome del membro e identificativi sono univoci nel manifesto. Il confronto dei nomi e delle impronte con gli inventari Faunavia preesistenti ha trovato zero corrispondenze. L'indipendenza dal preaddestramento di BirdNET resta indeterminata.

## Verifica e recupero

L'audio occupa 597.147.457 byte in `%TEMP%/faunavia-corpus10k/strong`. Il percorso `audio` in ogni riga è relativo a questa radice. Il recupero parte da `archive_url` e usa `archive_member` per estrarre il membro senza ricodificarlo. Per tutti i file sono stati controllati lunghezza, CRC-32 del membro ZIP, SHA-256, durata e intervalli. Le annotazioni positive descrivono gli eventi presenti. Un intervallo senza etichette conserva esito sconosciuto per le altre specie.

| Sorgente | SHA-256 |
|---|---|
| Manifesto gzip | `e61d047074527f28f85fdab74be3a66c8cd91bbf31b244f726803bb9cd5df7f2` |
| El Silencio `strong_labels.csv` | `9fbf1dedae353fe4b4d8fbfda462043624d1ec9d8028905b683825cb2e0dcbd1` |
| El Silencio `taxonomy_dict.csv` | `8503aa4d6be38ceca9886a1832697a4572c0b46c078c5d45ae7c2e07cc339e7c` |
| A2O `hoplite_annotations.csv` | `e24a7d4c727efb895fbb52296a6ecaa3d1f35598e66faed9349d5e2ab088b1aa` |
| A2O `hoplite_recordings_metadata.csv` | `7a931bc4b0196c4a6a65a3a6666ca6591577ee65898335a6c638282f0b532b35` |

## Altre raccolte esaminate

- **CEB**. Tutti i 147 originali ambientali di `test_soundscape` sono già presenti nell'inventario delle predizioni Faunavia. Il deposito distingue le annotazioni ambientali forti del test, le etichette deboli del training ambientale e le licenze individuali dei file focali Xeno-canto. [CEB v1.1](https://zenodo.org/records/21821133) · [Inventario delle predizioni](predictions-v3.jsonl)
- **BirdSet HSN e POW**. I depositi originali offrono riquadri di specie su audio da registratori ambientali. HSN contiene 100 segmenti da dieci minuti. POW raccoglie 385 minuti. La ripubblicazione BirdSet può cambiare formato e suddivisione. Queste raccolte contribuiscono zero file al manifesto. [HSN](https://doi.org/10.5281/zenodo.7525805) · [POW, metodo](https://doi.org/10.1002/ecy.3329) · [BirdSet](https://openreview.net/pdf/293564d057d58ced7c47a3d57961b51a44451452.pdf)
- **Fonti da telefono**. Il precedente inventario documenta i modelli di smartphone di USGS Indiana Dunes e i campi per intervalli umani. Il download con ScienceBase ha richiesto verifica interattiva. Dawn Chorus dispone di un sottoinsieme annotato da persone che richiede autorizzazione. Warblr ha etichette binarie di presenza aviaria. Il deposito pubblico di Sonoma contiene gli stessi dieci LG dei test precedenti. [Ricerca delle fonti da telefono](onset_sources_multispecie.md)
