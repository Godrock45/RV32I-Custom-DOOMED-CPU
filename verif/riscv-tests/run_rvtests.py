"""Run the official riscv-tests rv32ui suite on the pipelined core.

Usage:  py verif/riscv-tests/run_rvtests.py [--rtl DIR] [--only add,lw,...]

Needs:
  - verif/riscv-tests/riscv-tests/   git clone of github.com/riscv-software-src/riscv-tests
  - riscv-none-elf-gcc (xPack). Found on PATH, via $RISCV_GCC, or in %LOCALAPPDATA%/xPacks.
  - iverilog / vvp on PATH (or C:/iverilog/bin).

Each test is built with env/riscv_test.h (no CSRs, no traps), linked with link.ld
(code at 0, data at 0x10000), and run in tb_rvtests.sv until it stores to TOHOST.

Expected failures on this core, both by design:
  fence_i  - self-modifying code; instruction ROM is separate from data memory (Harvard)
  ma_data  - misaligned loads/stores; the data memory only supports aligned accesses
"""
import argparse, glob, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(HERE, "riscv-tests", "isa")
BUILD = os.path.join(HERE, "build")
EXPECTED_FAIL = {"fence_i": "Harvard: stores can't reach instruction ROM",
                 "ma_data": "misaligned access not supported"}
DATA_BASE, DMEM_WORDS, TOHOST_IDX = 0x10000, 256, (0xFFFFFFF0 >> 2) & 255


def find_tool(name, extra_dirs):
    p = shutil.which(name)
    if p:
        return p
    for d in extra_dirs:
        for c in glob.glob(os.path.join(d, name + "*")):
            if os.path.isfile(c):
                return c
    sys.exit(f"{name} not found")


def gcc_dirs():
    dirs = []
    if os.environ.get("RISCV_GCC"):
        dirs.append(os.path.dirname(os.environ["RISCV_GCC"]))
    la = os.environ.get("LOCALAPPDATA", "")
    dirs += sorted(glob.glob(os.path.join(la, "xPacks", "xpack-riscv-none-elf-gcc-*", "bin")), reverse=True)
    return dirs


def test_list():
    text = open(os.path.join(SRC, "rv32ui", "Makefrag")).read()
    body = text.split("rv32ui_sc_tests =", 1)[1].split("\n\n", 1)[0]
    return body.replace("\\", " ").split()


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def words_le(blob):
    blob = blob + b"\0" * (-len(blob) % 4)
    return [int.from_bytes(blob[i:i + 4], "little") for i in range(0, len(blob), 4)]


def build(name, gcc, objcopy):
    d = os.path.join(BUILD, name)
    os.makedirs(d, exist_ok=True)
    elf = os.path.join(d, name + ".elf")
    r = run([gcc, "-march=rv32i_zicsr_zifencei", "-mabi=ilp32", "-mno-relax", "-static",
             "-nostdlib", "-nostartfiles", "-T", os.path.join(HERE, "link.ld"),
             "-I", os.path.join(HERE, "env"), "-I", os.path.join(SRC, "macros", "scalar"),
             "-o", elf, os.path.join(SRC, "rv32ui", name + ".S")])
    if r.returncode:
        return None, "build error:\n" + r.stderr
    tb, db = os.path.join(d, "text.bin"), os.path.join(d, "data.bin")
    run([objcopy, "-O", "binary", "-j", ".text", elf, tb])
    run([objcopy, "-O", "binary", "-j", ".data", elf, db])
    text = words_le(open(tb, "rb").read())
    data = words_le(open(db, "rb").read()) if os.path.exists(db) else []
    if len(text) > 16384:
        return None, f"code is {len(text)} words, ROM holds 16384"
    if len(data) > TOHOST_IDX:
        return None, f"data is {len(data)} words, would overlap TOHOST slot {TOHOST_IDX}"
    rom, dat = os.path.join(d, "rom.hex"), os.path.join(d, "data.hex")
    with open(rom, "w") as f:
        f.write("\n".join(f"{w:08x}" for w in text) + "\n")
    with open(dat, "w") as f:
        mem = data + [0] * (DMEM_WORDS - len(data))
        f.write("\n".join(f"{w:08x}" for w in mem) + "\n")
    return (rom, dat, len(text), len(data)), None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rtl", default=os.path.join(REPO, "rtl"))
    ap.add_argument("--only", default="")
    ap.add_argument("--maxcyc", type=int, default=100000)
    a = ap.parse_args()

    gcc = find_tool("riscv-none-elf-gcc", gcc_dirs())
    objcopy = find_tool("riscv-none-elf-objcopy", [os.path.dirname(gcc)])
    iverilog = find_tool("iverilog", ["C:/iverilog/bin"])
    vvp = find_tool("vvp", [os.path.dirname(iverilog)])
    if not os.path.isdir(SRC):
        sys.exit(f"missing {SRC}: git clone https://github.com/riscv-software-src/riscv-tests "
                 f"{os.path.join(HERE, 'riscv-tests')}")

    os.makedirs(BUILD, exist_ok=True)
    rtl = [f for f in sorted(glob.glob(os.path.join(a.rtl, "*.sv")))
           if os.path.basename(f) != "ROM.sv"]
    sim = os.path.join(BUILD, "rvtests.vvp")
    r = run([iverilog, "-g2012", "-o", sim, os.path.join(HERE, "rom_rvtests.sv"),
             os.path.join(HERE, "tb_rvtests.sv")] + rtl)
    if r.returncode:
        sys.exit("iverilog failed:\n" + r.stderr + r.stdout)

    names = a.only.split(",") if a.only else test_list()
    rows, unexpected = [], 0
    for n in names:
        built, err = build(n, gcc, objcopy)
        if err:
            res, detail = "ERROR", err.strip().splitlines()[-1]
        else:
            rom, dat, nt, nd = built
            out = run([vvp, "-n", sim, f"+ROM={rom}", f"+DATA={dat}", f"+MAXCYC={a.maxcyc}"],
                      timeout=300).stdout
            m = re.search(r"RESULT (\w+)(.*)", out)
            res, detail = (m.group(1), m.group(2).strip()) if m else ("ERROR", out.strip()[-200:])
        expected = n in EXPECTED_FAIL
        note = ""
        if res == "PASS" and expected:
            note = "(expected to fail, passed)"
        elif res != "PASS":
            note = f"expected: {EXPECTED_FAIL[n]}" if expected else "UNEXPECTED"
            unexpected += not expected
        rows.append((n, res, detail, note))
        print(f"{n:8s} {res:8s} {detail:24s} {note}", flush=True)

    passed = sum(r[1] == "PASS" for r in rows)
    print(f"\n{passed}/{len(rows)} passed, {unexpected} unexpected failure(s)")
    sys.exit(1 if unexpected else 0)


if __name__ == "__main__":
    main()
