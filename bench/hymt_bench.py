#!/usr/bin/env python3
"""
Bench: Argos vs Hy-MT3 on the sample documents. CPU only. Run it on a spare machine, not
while you are recording audio or video: the model uses every core.

    python bench/hymt_bench.py run argos --out bench/out/argos.json
    python bench/hymt_bench.py run hymt  --out bench/out/hymt.json  [--threads 6]
    python bench/hymt_bench.py report bench/out/argos.json bench/out/hymt.json > bench/out/report.md

"run" writes one JSON file per backend plus every translation under <out dir>/<backend>/.
"report" prints a markdown table (seconds per page) and the outputs side by side.
A "page" is 3000 characters, about 500 words.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PAGE_CHARS = 3000
SAMPLES = ROOT / "bench" / "samples"
LANGS = ("fr", "es", "he")


def peak_memory_mb():
    """Peak working set of this process in MB (Windows only, else None)."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    class PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
    pmc = PMC()
    pmc.cb = ctypes.sizeof(PMC)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
    if not psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
        return None
    return round(pmc.PeakWorkingSetSize / (1024 * 1024), 1)


def load_samples():
    return sorted(p for p in SAMPLES.glob("*.txt"))


def run(args):
    out_json = Path(args.out)
    out_dir = out_json.parent / args.backend
    out_dir.mkdir(parents=True, exist_ok=True)
    terms_all = json.loads((SAMPLES / "terminology.json").read_text(encoding="utf-8"))
    results = {"backend": args.backend, "page_chars": PAGE_CHARS, "threads": args.threads,
               "python": sys.version.split()[0], "runs": []}

    if args.backend == "argos":
        from core.translator import install_language_pack, is_pack_installed, translate

        def prep(lang):
            if not is_pack_installed("en", lang):
                t0 = time.perf_counter()
                install_language_pack("en", lang)
                print(f"installed en->{lang} pack in {time.perf_counter() - t0:.0f}s", flush=True)

        def do(text, lang, doc, with_terms):
            return translate(text, "en", lang, 1500)
        engine = None
    else:
        from core import translator_hymt as hy
        t0 = time.perf_counter()
        if args.endpoint:
            engine = hy.HttpEngine(args.endpoint, args.endpoint_model)
            results["engine"] = f"http endpoint, model {args.endpoint_model}"
        else:
            engine = hy.LlamaCppEngine(hy.model_path(), n_threads=args.threads)
            import llama_cpp
            results["engine"] = f"llama-cpp-python {llama_cpp.__version__}"
            results["gpu_offload_supported"] = bool(llama_cpp.llama_supports_gpu_offload())
        results["model_load_s"] = round(time.perf_counter() - t0, 2)
        results["model_file"] = hy.MODEL_FILE
        print(f"model loaded in {results['model_load_s']}s ({results['engine']})", flush=True)

        def prep(lang):
            pass

        def do(text, lang, doc, with_terms):
            terms = terms_all.get(doc, {}).get(lang) if with_terms else None
            return hy.translate(text, "en", lang, 1500, terminology=terms, engine=engine)

    for lang in args.langs:
        prep(lang)
        for sample in load_samples():
            text = sample.read_text(encoding="utf-8")
            variants = [False]
            if args.backend == "hymt" and terms_all.get(sample.name, {}).get(lang):
                variants.append(True)
            for with_terms in variants:
                t0 = time.perf_counter()
                translated = do(text, lang, sample.name, with_terms)
                secs = time.perf_counter() - t0
                tag = "_terms" if with_terms else ""
                (out_dir / f"{sample.stem}_{lang}{tag}.txt").write_text(translated, encoding="utf-8")
                row = {"doc": sample.name, "lang": lang, "terms": with_terms,
                       "chars_in": len(text), "chars_out": len(translated),
                       "seconds": round(secs, 2),
                       "sec_per_page": round(secs / (len(text) / PAGE_CHARS), 2)}
                results["runs"].append(row)
                print(json.dumps(row), flush=True)
    results["peak_memory_mb"] = peak_memory_mb()
    out_json.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"wrote {out_json}", flush=True)


def report(args):
    data = [json.loads(Path(p).read_text(encoding="utf-8")) for p in args.results]
    by = {d["backend"]: d for d in data}
    lines = ["# Argos vs Hy-MT3 bench", ""]
    for name, d in by.items():
        runs = [r for r in d["runs"] if not r["terms"]]
        total_s = sum(r["seconds"] for r in runs)
        total_c = sum(r["chars_in"] for r in runs)
        lines.append(f"- {name}: {len(runs)} documents, {total_s:.0f} s total, "
                     f"{total_s / (total_c / d['page_chars']):.1f} s per page overall, "
                     f"peak memory {d.get('peak_memory_mb')} MB, "
                     f"model load {d.get('model_load_s', 'n/a')} s, threads {d.get('threads')}, "
                     f"engine {d.get('engine', 'argostranslate')}")
    lines += ["", "| Document | Lang | Argos s/page | Hy-MT3 s/page |", "|---|---|---|---|"]
    argos = {(r["doc"], r["lang"]): r for r in by.get("argos", {}).get("runs", []) if not r["terms"]}
    hymt = {(r["doc"], r["lang"]): r for r in by.get("hymt", {}).get("runs", []) if not r["terms"]}
    for key in sorted(set(argos) | set(hymt)):
        a, h = argos.get(key), hymt.get(key)
        lines.append(f"| {key[0]} | {key[1]} | {a['sec_per_page'] if a else '-'} | "
                     f"{h['sec_per_page'] if h else '-'} |")
    out_dirs = {n: Path(args.results[i]).parent / n for i, n in enumerate(by)}
    lines += ["", "## Side by side", ""]
    for key in sorted(set(argos) | set(hymt)):
        stem = Path(key[0]).stem
        lines += [f"### {key[0]} -> {key[1]}", ""]
        for name in ("argos", "hymt"):
            f = out_dirs.get(name, Path("x")) / f"{stem}_{key[1]}.txt"
            if f.exists():
                lines += [f"**{name}**", "", "```text", f.read_text(encoding="utf-8").rstrip(), "```", ""]
        f = out_dirs.get("hymt", Path("x")) / f"{stem}_{key[1]}_terms.txt"
        if f.exists():
            lines += ["**hymt with terminology**", "", "```text", f.read_text(encoding="utf-8").rstrip(), "```", ""]
    print("\n".join(lines))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("backend", choices=("argos", "hymt"))
    r.add_argument("--out", required=True)
    r.add_argument("--langs", nargs="+", default=list(LANGS))
    r.add_argument("--threads", type=int, default=None)
    r.add_argument("--endpoint", default="", help="hymt only: use this local OpenAI-compatible server")
    r.add_argument("--endpoint-model", default="hy-mt3", help="model name on that server")
    r.set_defaults(fn=run)
    p = sub.add_parser("report")
    p.add_argument("results", nargs="+")
    p.set_defaults(fn=report)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
