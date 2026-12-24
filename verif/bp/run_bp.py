#!/usr/bin/env python3
"""Branch-prediction acceptance suite. Everything a predictor has to pass, in one command.

  cd verif/bp && py run_bp.py

Three parts:
  1. directed   verif/gen_test.py at PAD 0, 1, 2 and 4 (no regressions)
  2. corners    programs below. Each one targets a specific way a predictor breaks.
  3. cpi        verif/metrics/bench.py workloads against the no-predictor baseline

A corner test has two checks. "func" compares registers and memory, and must pass on any
core, with or without a predictor. "perf" caps the flush count, and only passes once a
predictor is actually working. Before you have written one, expect func PASS, perf SLOW.

Options:  --rtl DIR      design to test (default ../../rtl)
          --define NAME  pass -DNAME to iverilog (repeatable)
          --quick        skip parts 1 and 3
Generated files go to verif/bp/build/. rtl/ is only read.
"""
import argparse, glob, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
VERIF = os.path.normpath(os.path.join(HERE, ".."))
ROOT = os.path.normpath(os.path.join(VERIF, ".."))
BUILD = os.path.join(HERE, "build")
sys.path.insert(0, VERIF)
from asm import *          # verif/asm.py

# No-predictor (instructions, cycles), from results/cpi.txt.
BASELINE = {"alu_chain": (121, 121), "sum_naive": (323, 513), "sum_sched": (323, 449),
            "sum_unroll4": (179, 209), "memcpy_naive": (387, 577), "memcpy_sched": (387, 513),
            "call_ret": (163, 355), "branchy": (356, 546)}


class Prog:
    """Label-resolving program builder, same shape as verif/metrics/bench.py."""
    def __init__(s, name, why):
        s.name, s.why, s.items, s.labels = name, why, [], {}
        s.expect, s.max_flush, s.patch, s.need_both = {}, None, None, False
        for r in range(1, 32):            # never rely on the register-file reset
            s.I(addi(f"x{r}", "x0", 0))
    def L(s, lab):             s.labels[lab] = len(s.items)
    def I(s, word):            s.items.append(lambda i, L, w=word: w)
    def B(s, mk, a, b, lab):   s.items.append(lambda i, L: mk(a, b, (L[lab] - i) * 4))
    def J(s, rd, lab):         s.items.append(lambda i, L: jal(rd, (L[lab] - i) * 4))
    def LA(s, rd, lab):        s.items.append(lambda i, L: addi(rd, "x0", L[lab] * 4))
    def halt(s):               s.L("halt"); s.I(beq("x0", "x0", 0))
    def words(s):              return [f(i, s.labels) for i, f in enumerate(s.items)]


def programs():
    W = []

    p = Prog("loop", "a trained backward branch costs nothing")
    p.I(addi("x11", "x0", 32))
    p.L("loop")
    p.I(addi("x8", "x8", 1)); p.I(addi("x11", "x11", -1))
    p.B(bne, "x11", "x0", "loop")
    p.J("x0", "halt"); p.halt()
    p.expect = {"x8": 32, "x11": 0}
    p.max_flush = 3                       # first taken, loop exit, cold jal
    W.append(p)

    p = Prog("fallthrough", "predicted taken, actually not: resume at branch+4, not fetch+4")
    p.I(addi("x11", "x0", 4))
    p.L("loop")
    p.I(addi("x11", "x11", -1))
    p.B(bne, "x11", "x0", "target")
    p.I(addi("x8", "x8", 1)); p.I(addi("x8", "x8", 1))
    p.J("x0", "halt")
    p.L("target")
    p.I(addi("x9", "x9", 1))
    p.J("x0", "loop")
    p.halt()
    p.expect = {"x8": 2, "x9": 3, "x11": 0}
    W.append(p)

    p = Prog("wrong_path_store", "a store on the predicted path must not reach memory")
    p.I(sw("x0", 0, "x0")); p.I(sw("x0", 4, "x0")); p.I(sw("x0", 8, "x0"))
    p.I(addi("x6", "x0", 0x7F)); p.I(addi("x11", "x0", 3))
    p.L("loop")
    p.I(addi("x11", "x11", -1)); p.I(slli("x13", "x11", 2))
    p.B(bne, "x11", "x0", "target")
    p.I(addi("x8", "x8", 1))
    p.J("x0", "halt")
    p.L("target")
    p.I(sw("x6", 0, "x13"))               # x11 = 0 on the wrong path, so this would hit mem[0]
    p.I(addi("x9", "x9", 1))
    p.J("x0", "loop")
    p.halt()
    p.expect = {"x8": 1, "x9": 2, "mem0": 0, "mem1": 0x7F, "mem2": 0x7F}
    W.append(p)

    p = Prog("load_use_branch", "prediction must hold in IF/ID during a load-use stall")
    p.I(addi("x5", "x0", 1))
    p.I(sw("x5", 0, "x0")); p.I(sw("x5", 4, "x0")); p.I(sw("x5", 8, "x0")); p.I(sw("x0", 12, "x0"))
    p.L("loop")
    p.I(lw("x5", 0, "x10"))
    p.B(bne, "x5", "x0", "target")        # stalls in ID on the load just ahead of it
    p.I(addi("x8", "x8", 1))
    p.J("x0", "halt")
    p.L("target")
    p.I(addi("x9", "x9", 1)); p.I(addi("x10", "x10", 4))
    p.J("x0", "loop")
    p.halt()
    p.expect = {"x8": 1, "x9": 3, "x10": 12}
    W.append(p)

    p = Prog("flushed_prediction", "a squashed instruction's prediction must die with it")
    p.I(addi("x11", "x0", 3))
    p.L("loop")
    p.B(bne, "x12", "x0", "out")          # X: never allocated until its first taken pass
    p.B(beq, "x0", "x0", "y2")            # Y: trained taken, and squashed on that pass
    p.I(addi("x31", "x31", 1))
    p.L("y2")
    p.B(beq, "x0", "x0", "cont")          # also trained taken, sits in IF during the flush
    p.I(addi("x31", "x31", 1))
    p.L("cont")
    p.I(addi("x8", "x8", 1)); p.I(addi("x11", "x11", -1))
    p.B(bne, "x11", "x0", "loop")
    p.I(addi("x12", "x0", 1))
    p.J("x0", "loop")
    p.L("out")
    p.I(addi("x9", "x9", 1))
    p.J("x0", "halt")
    p.halt()
    p.expect = {"x8": 3, "x9": 1, "x31": 0}
    W.append(p)

    p = Prog("stale_load_stall", "false hit on a load, with stall and flush in the same cycle")
    p.I(addi("x6", "x0", 0x55)); p.I(sw("x6", 0, "x0")); p.I(addi("x11", "x0", 3))
    p.L("A")
    p.B(beq, "x0", "x0", "B")             # patched into lw x7, 0(x0) after training
    p.I(addi("x20", "x20", 1))
    p.J("x0", "halt")
    p.L("B")
    p.I(add("x21", "x7", "x0"))           # wrong-path consumer: raises stall on the stale run
    p.I(addi("x11", "x11", -1))
    p.B(bne, "x11", "x0", "A")
    p.L("marker")
    for _ in range(5): p.I(nop())
    p.J("x0", "A")
    p.halt()
    p.expect = {"x7": 0x55, "x11": 0, "x20": 1, "x21": 0}
    p.patch = ("marker", "A", lw("x7", 0, "x0"))
    p.need_both = True                    # only meaningful once a predictor really hits
    W.append(p)

    p = Prog("jalr_target", "right direction, wrong target must still redirect")
    p.I(addi("x11", "x0", 4)); p.LA("x5", "T1")
    p.L("loop")
    p.I(jalr("x0", 0, "x5"))
    p.L("T1")
    p.I(slli("x10", "x10", 1)); p.I(addi("x10", "x10", 1)); p.LA("x5", "T2")
    p.J("x0", "next")
    p.L("T2")
    p.I(slli("x10", "x10", 1)); p.LA("x5", "T1")
    p.L("next")
    p.I(addi("x11", "x11", -1))
    p.B(bne, "x11", "x0", "loop")
    p.J("x0", "halt"); p.halt()
    # x10 records the visit order. A missing target check visits T1,T1,T2,T2, which
    # gives the same visit counts as the right answer but a different order.
    p.expect = {"x10": 0b1010, "x11": 0}
    W.append(p)

    p = Prog("stale_target", "a trained branch whose target has changed must still redirect")
    p.I(addi("x11", "x0", 2))
    p.L("A")
    p.B(beq, "x0", "x0", "B")             # patched into beq x0, x0, C after training
    p.J("x0", "halt")
    p.L("B")
    p.I(addi("x8", "x8", 1)); p.I(addi("x11", "x11", -1))
    p.B(bne, "x11", "x0", "A")
    p.L("marker")
    for _ in range(5): p.I(nop())
    p.J("x0", "A")
    p.L("C")
    p.I(addi("x9", "x9", 1))
    p.J("x0", "halt")
    p.halt()
    p.expect = {"x8": 2, "x9": 1, "x11": 0}
    p.patch = ("marker", "A", lambda L: beq("x0", "x0", (L["C"] - L["A"]) * 4))
    W.append(p)

    p = Prog("jalr_odd", "JALR clears bit 0, and predicted branches around it still cost nothing")
    p.I(addi("x11", "x0", 8)); p.LA("x5", "F")
    p.L("loop")
    p.I(jalr("x1", 1, "x5"))              # rs1 + 1 is odd, target is F
    p.L("ret")
    p.I(addi("x8", "x8", 1)); p.I(addi("x11", "x11", -1))
    p.B(bne, "x11", "x0", "loop")
    p.J("x0", "halt")
    p.L("F")
    p.I(auipc("x7", 0))                   # an unmasked target would leave an odd PC here
    p.I(addi("x9", "x9", 1))
    p.I(jalr("x0", 0, "x1"))
    p.halt()
    p.expect = {"x8": 8, "x9": 8, "x1": "ret", "x7": "F"}
    p.max_flush = 19                      # 16 unpredicted JALRs, cold bne, loop exit, cold jal
    W.append(p)

    p = Prog("non_branch_heal", "a stale entry on a non-branch must stop costing cycles")
    p.I(addi("x11", "x0", 2))
    p.L("A")
    p.B(beq, "x0", "x0", "B")             # patched into addi x20, x20, 1 after training
    p.J("x0", "next")
    p.L("B")
    p.I(addi("x11", "x11", -1))
    p.B(bne, "x11", "x0", "A")
    p.L("marker")
    for _ in range(5): p.I(nop())
    p.I(addi("x12", "x0", 16))
    p.J("x0", "A")
    p.L("next")
    p.I(addi("x12", "x12", -1))
    p.B(bne, "x12", "x0", "A")
    p.J("x0", "halt"); p.halt()
    p.expect = {"x20": 16, "x12": 0}
    p.patch = ("marker", "A", addi("x20", "x20", 1))
    p.max_flush = 10                      # 8 cold or exit flushes, then 2 to wear out the stale 2-bit entry
    W.append(p)

    return W


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def compile_sim(out, rom, tb, rtl, defines, cwd):
    rtl_files = [f for f in sorted(glob.glob(os.path.join(rtl, "*.sv")))
                 if os.path.basename(f) != "ROM.sv"]
    cmd = ["iverilog", "-g2012", "-o", out] + [f"-D{d}" for d in defines] + [rom, tb] + rtl_files
    r = run(cmd, cwd=cwd)
    errors = [l for l in (r.stdout + r.stderr).splitlines() if "sorry:" not in l and "error" in l.lower()]
    if r.returncode != 0 or not os.path.exists(os.path.join(cwd, out)):
        sys.exit("COMPILE FAILED\n" + "\n".join(errors or (r.stdout + r.stderr).splitlines()))


def write_rom(path, words):
    with open(path, "w") as f:
        f.write("// generated by verif/bp/run_bp.py -- do not edit\n")
        f.write("module ROME(input [31:0] PC, output [31:0] IR);\n")
        f.write("reg [31:0] m [1023:0];\ninteger k;\ninitial begin\n")
        f.write("  for (k = 0; k < 1024; k = k + 1) m[k] = 32'h00000013;\n")
        for i, w in enumerate(words):
            f.write(f"  m[{i}] = 32'h{w:08X};\n")
        f.write("end\nassign IR = m[PC[11:2]];\nendmodule\n")


def corners(rtl, defines):
    print("corner tests                 func   perf   flushes (cap)  what it proves")
    fails = slow = 0
    d = os.path.join(BUILD, "corners"); os.makedirs(d, exist_ok=True)
    for p in programs():
        words = p.words()
        rom = f"ROM_{p.name}.sv"
        write_rom(os.path.join(d, rom), words)
        vvp = f"{p.name}.vvp"
        compile_sim(vvp, rom, os.path.join(HERE, "tb_bp.sv"), rtl, defines, d)
        args = ["vvp", vvp, f"+HALT={p.labels['halt'] * 4}"]
        if p.patch:
            trig, at, val = p.patch
            if callable(val):
                val = val(p.labels)
            # ROM words are 32-bit; vvp's %d plusarg takes the signed value
            sval = val - (1 << 32) if val >= (1 << 31) else val
            args += [f"+TRIG={p.labels[trig] * 4}", f"+PIDX={p.labels[at]}", f"+PVAL={sval}"]
        out = run(args, cwd=d, timeout=120).stdout

        got, res = {}, {}
        for line in out.splitlines():
            f = line.split()
            if len(f) == 3 and f[0] == "REG": got[f"x{f[1]}"] = f[2]
            if len(f) == 3 and f[0] == "MEM": got[f"mem{f[1]}"] = f[2]
            if f and f[0] == "RESULT":        res = dict(x.split("=") for x in f[1:])
        bad = []
        if "TIMEOUT" in out: bad.append("TIMEOUT")
        if not res:          bad.append("no result")
        for k, v in p.expect.items():
            if isinstance(v, str):        # a label's address
                v = p.labels[v] * 4
            want = f"{v & 0xFFFFFFFF:08x}"
            if got.get(k) != want:
                bad.append(f"{k}={got.get(k)} want {want}")
        fl = int(res.get("flushes", -1))
        func = "FAIL" if bad else "PASS"
        perf, cap = "-", "-"
        if p.max_flush is not None:
            cap = str(p.max_flush)
            perf = "PASS" if 0 <= fl <= p.max_flush else "SLOW"
        if p.need_both and int(res.get("both", 0)) == 0:
            perf = "SLOW"                 # the corner never happened, so it proved nothing
            cap = "stall+flush"
        if func == "FAIL": fails += 1
        if perf == "SLOW": slow += 1
        print(f"  {p.name:26s} {func:6s} {perf:6s} {fl:4d} ({cap})".ljust(58) + p.why)
        for b in bad:
            print(f"      -> {b}")
    return fails, slow


def directed(rtl, defines):
    fails = 0
    d = os.path.join(BUILD, "directed"); os.makedirs(d, exist_ok=True)
    line = []
    for pad in (0, 1, 2, 4):
        env = dict(os.environ, PAD=str(pad))
        r = run([sys.executable, os.path.join(VERIF, "gen_test.py")], cwd=d, env=env)
        if r.returncode: sys.exit("gen_test.py failed\n" + r.stderr)
        compile_sim("check.vvp", "ROM_test.sv", os.path.join(VERIF, "tb_check.sv"), rtl, defines, d)
        with open(os.path.join(d, "result.txt"), "w") as f:
            f.write(run(["vvp", "check.vvp"], cwd=d).stdout)
        r = run([sys.executable, os.path.join(VERIF, "check.py")], cwd=d)
        last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else "no output"
        m = re.match(r"checked (\d+) values, (\d+) failures", last)
        if not m or m.group(2) != "0":
            fails += 1
            line.append(f"PAD{pad} FAIL")
            line += [l for l in r.stdout.splitlines() if l.startswith("FAIL")][:6]
        else:
            line.append(f"PAD{pad} {m.group(1)}/{m.group(1)}")
    print("directed test    " + "  ".join(line))
    return fails


def cpi(rtl, defines):
    d = os.path.join(BUILD, "cpi"); os.makedirs(d, exist_ok=True)
    r = run([sys.executable, os.path.join(VERIF, "metrics", "bench.py")], cwd=d)
    if r.returncode: sys.exit("bench.py failed\n" + r.stderr)
    print("\nworkload        instr  base cyc  now cyc   base CPI  now CPI  flushes  saved")
    fails = 0
    for row in open(os.path.join(d, "manifest.txt")).read().splitlines():
        name, start, halt_, es0, eds = row.split()
        compile_sim("p.vvp", f"ROM_{name}.sv", os.path.join(VERIF, "metrics", "tb_perf.sv"), rtl, defines, d)
        out = run(["vvp", "p.vvp", f"+START={start}", f"+HALT={halt_}"], cwd=d, timeout=120).stdout
        m = re.search(r"RESULT (.*)", out)
        if not m:
            print(f"{name:14s} TIMEOUT or no result"); fails += 1; continue
        res = dict(x.split("=") for x in m.group(1).split())
        n, c, fl = int(res["n"]), int(res["cyc"]), int(res["flushes"])
        ok = (es0 == "-1" or res["s0"] == es0) and (eds == "-1" or res["dsum"] == eds)
        bn, bc = BASELINE[name]
        if n != bn or not ok:
            fails += 1
        note = "" if (n == bn and ok) else f"  <- WRONG (n={n}, s0={res['s0']}, dsum={res['dsum']})"
        print(f"{name:14s} {n:6d} {bc:9d} {c:8d} {bc / bn:10.3f} {c / n:8.3f} {fl:8d} {100 * (bc - c) / bc:5.1f}%{note}")
    return fails


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rtl", default=os.path.join(ROOT, "rtl"))
    ap.add_argument("--define", action="append", default=[])
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    rtl = os.path.abspath(a.rtl)
    if shutil.which("iverilog") is None:
        sys.exit("iverilog not found on PATH")
    os.makedirs(BUILD, exist_ok=True)

    fails = 0
    if not a.quick:
        fails += directed(rtl, a.define)
        print()
    f, slow = corners(rtl, a.define)
    fails += f
    if not a.quick:
        fails += cpi(rtl, a.define)
    print()
    print(f"functional failures: {fails}    perf targets not met: {slow}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
