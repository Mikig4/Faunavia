"""Verify and package the acquired audio corpus for local reuse with its annotations."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

HERE=Path(__file__).resolve().parent


def load(name):
    return json.loads((HERE/name).read_text(encoding="utf-8"))


def entries():
    for line in (HERE/"onset_catalogue.jsonl").read_text(encoding="utf-8").splitlines():
        s=json.loads(line)
        yield s["audio"],s["sha256"]
    for split,base in (("development","noise-source/development/"),("test","holdout/")):
        for r in load("onset_noise_"+split+".json")["recordings"]:
            yield base+r["audio"],r["sha256"]
    for r in load("onset_xc_manifest.json")["records"]:
        if r["panel"]=="controlled_phone":
            yield "xc/"+r["audio"],r["sha256"]


def pack(work, dest):
    files=list(entries())
    if len(set(p for p,_ in files))!=len(files):
        raise ValueError("Repeated path in audio manifest")
    if dest.exists():
        raise FileExistsError(dest)
    dest.parent.mkdir(parents=True,exist_ok=True)
    temp=dest.with_suffix(".partial")
    with ZipFile(temp,"x",compression=ZIP_DEFLATED,compresslevel=1,allowZip64=True) as archive:
        for path,expected in files:
            src=(work/path).resolve()
            if not src.is_relative_to(work.resolve()):
                raise ValueError(path)
            raw=src.read_bytes()
            if hashlib.sha256(raw).hexdigest()!=expected:
                raise ValueError("Audio digest mismatch: "+path)
            archive.writestr(path,raw)
        for name in ("onset_catalogue.jsonl","onset_noise_confusions.json","onset_noise_development.json",
                     "onset_noise_test.json","onset_xc_manifest.json","onset_panel.json","onset_test_lock.json",
                     "onset_sources_marks.json","onset_sources_sonoma.json","onset_reviewed_marks.json",
                     "onset_reviewed_manifest.json","onset_extra_test.json","onset_design.md"):
            archive.write(HERE/name,"metadata/"+name)
        archive.writestr("LEGGIMI.txt",
            "171 originali telefonici con riferimenti di specie, 1.115 originali Warblr con assenza "
            "annotata e 291 miscele costruite. I percorsi si riferiscono alla radice dello ZIP.\n"
            "Aprire metadata/onset_catalogue.jsonl per gli originali, metadata/onset_noise_confusions.json "
            "per gli errori documentati, metadata/onset_xc_manifest.json per i donatori delle miscele.\n"
            "Per i percorsi Warblr di sviluppo anteporre noise-source/development/, per il test holdout/. "
            "Per i percorsi del manifesto delle miscele anteporre xc/.\n"
            "Ogni sorgente conserva attribuzione e licenza. Diverse registrazioni sono concesse per "
            "usi non commerciali. Consultare la scheda della singola registrazione prima del riutilizzo.\n")
    with ZipFile(temp) as archive:
        damaged=archive.testzip()
        if damaged or len(archive.namelist())!=len(files)+14:
            raise ValueError(f"Incomplete archive: {damaged}")
    temp.rename(dest)
    with dest.open("rb") as stream:
        digest=hashlib.file_digest(stream,"sha256").hexdigest()
    print(dest,len(files),"audio files",dest.stat().st_size,"bytes; SHA-256",digest,flush=True)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("work",type=Path)
    cli.add_argument("destination",type=Path)
    args=cli.parse_args()
    pack(args.work,args.destination)
