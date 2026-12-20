"""Rebuild NS36_N1.bin offline from a separate copy of NS36 V3.8.
Needs Python 3.9+, pyelftools and clang with the ARM integrated assembler.
Produces one new local file. Never connects to or flashes the receiver.
"""
from pathlib import Path
import argparse
import hashlib
import subprocess
import tempfile
import zipfile
from elftools.elf.elffile import ELFFile

ORIGINAL = "93002df365db6ebc76382658cf8c3a557ef9d1eabba60565dcc077d2a6f0df81"
MODIFIED = "caac9e355dac2ec51c08793b626df6c829030ace20b2c5ce21edd165b921b896"
RANGES = (("filter", 0x17860, 0x1789E), ("buttons", 0x1B63A, 0x1B646))

def check(condition, message):
    if not condition:
        raise ValueError(message)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def read_stock(path):
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as z:
            info = z.getinfo("NS36_V3.8.bin")
            check(info.file_size == 0x21000, "Wrong firmware size")
            data = z.read(info)
    else:
        data = path.read_bytes()
    check(digest(data) == ORIGINAL, "Wrong image; need exact NS36 V3.8 (see README)")
    return data

def build(stock, compiler):
    patch = bytearray(stock)
    with tempfile.TemporaryDirectory() as d:
        obj = Path(d) / "nano.o"
        src = Path(__file__).with_name("nano.S")
        subprocess.run([compiler,"--target=thumbv7m-none-eabi","-c",str(src),"-o",str(obj)],check=True)
        with obj.open("rb") as f:
            elf = ELFFile(f)
            check(not any(s["sh_type"] in ("SHT_REL","SHT_RELA") for s in elf.iter_sections()),
                  "Unexpected unresolved relocations")
            syms = {s.name:s["st_value"] for s in elf.get_section_by_name(".symtab").iter_symbols()}
            text = elf.get_section_by_name(".text").data()
            for key,start,stop in RANGES:
                check((syms[key+"_start"],syms[key+"_end"]) == (start,stop), "Wrong assembler output bounds")
                patch[start-0x3000:stop-0x3000] = text[start:stop]
    check(len(patch)==len(stock) and digest(patch)==MODIFIED,"Unexpected build; no output written")
    return patch

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("original",type=Path,help="NS36_V3.8.zip or unmodified NS36_V3.8.bin")
    ap.add_argument("--clang", default="clang")
    args = ap.parse_args()
    data = build(read_stock(args.original),args.clang)
    out = Path("NS36_N1.bin")
    with out.open("xb") as f:
        f.write(data)
    print(out, len(data), digest(data))
