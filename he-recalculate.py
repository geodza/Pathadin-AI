"""Regenerate the H&E analysis tables from an exported ZIP or analysis_input.json offline."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

from pathadinai.he_analysis import analysis, write_tables


def _hash_index(source):
    count=source.namelist().count("SHA256.json")
    if not count:
        return None
    if count!=1:
        raise ValueError("Repeated file index.")
    entry=source.getinfo("SHA256.json")
    if entry.file_size>128*1024*1024:
        raise ValueError("File index exceeds the archive limit.")
    hashes=json.loads(source.read(entry))
    if not isinstance(hashes,dict):
        raise ValueError("Malformed file index.")
    return hashes


def read_input(path):
    if path.is_dir():
        path=path/"analysis_input.json"
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as source:
            names=[p for p in source.infolist() if p.filename.split("/")[-1]=="analysis_input.json"]
            if len(names)!=1:
                raise ValueError("The archive must contain exactly one analysis_input.json.")
            if names[0].file_size>256*1024*1024:
                raise ValueError("Analysis input exceeds the 256 MiB archive limit.")
            raw=source.read(names[0])
            hashes=_hash_index(source)
            if hashes is not None and hashes.get(names[0].filename)!=hashlib.sha256(raw).hexdigest():
                raise ValueError("The archived analysis input does not match the recorded SHA-256.")
    else:
        raw=path.read_bytes()
    item=json.loads(raw.decode("utf-8-sig"))
    if not isinstance(item,dict) or not isinstance(item.get("rows"),list) or not isinstance(item.get("classes"),list):
        raise ValueError("Expected an object with rows and classes from the H&E study export.")
    return {name:item[name] for name in ("rows","classes","draws","seed") if name in item}


def compare_tables(path,output):
    if not zipfile.is_zipfile(path):
        raise ValueError("--verify requires an archive containing the original tables.")
    with zipfile.ZipFile(path) as source:
        hashes=_hash_index(source)
        originals=[f for f in source.infolist() if f.filename.startswith("tables/") and not f.is_dir()]
        names={f.filename for f in originals}
        if not originals or len(names)!=len(originals):
            raise ValueError("Missing or repeated table entries.")
        if hashes is not None and names!={k for k in hashes if k.startswith("tables/")}:
            raise ValueError("Table entries differ from the recorded SHA-256 index.")
        files={"tables/"+f.name:f for f in output.iterdir() if f.is_file() and not f.is_symlink()}
        for item in originals:
            target=files.get(item.filename)
            if not target or target.stat().st_size!=item.file_size:
                raise ValueError("Regenerated data differ for "+item.filename)
            with source.open(item) as f:
                previous=hashlib.file_digest(f,"sha256").hexdigest()
            if hashes is not None and hashes.get(item.filename)!=previous:
                raise ValueError("Checksum mismatch for "+item.filename)
            with target.open("rb") as file:
                if hashlib.file_digest(file,"sha256").hexdigest()!=previous:
                    raise ValueError("Regenerated data differ for "+item.filename)
    return len(originals)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive",type=Path)
    parser.add_argument("--output",type=Path,default=Path("he-tables"))
    parser.add_argument("--verify",action="store_true",
                        help="Check all exported tables and figures against the recalculated bytes.")
    args=parser.parse_args()
    try:
        results=analysis(**read_input(args.archive))
        write_tables(results,args.output)
        if args.verify:
            print("Matched",compare_tables(args.archive,args.output),"archived table and figure files.")
    except (ValueError,TypeError,OSError,KeyError,zipfile.BadZipFile) as exc:
        parser.error(str(exc))
    if results["summary"]["synthetic"]:
        print("Synthetic software test")
    print("Final" if results["complete"] else "Provisional", "tables written to",args.output.resolve())


if __name__=="__main__":
    main()
