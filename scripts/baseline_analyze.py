#!/usr/bin/env python3
"""Hitung metrik baseline + tabel + grafik dari results/baseline/<stamp>/.

Pakai: python baseline_analyze.py results/baseline/<stamp>
Keluaran (di folder yang sama): tabel_baseline.csv, tabel_baseline.md, grafik_baseline.png
File mentah .jsonl TIDAK diubah.
"""
import glob, json, os, sys

import numpy as np
import pandas as pd

HOT_C = 32.0
DEFAULT_RATE = 0.5   # Hz, harus sama dengan DEFAULT_RATE_HZ di ConfigMap
ORDER = ["static_low", "local_only", "adaptive"]
LABEL = {"static_low": "Statis rendah\n(0,5 Hz)", "local_only": "Lokal saja\n(tanpa koordinator)",
         "adaptive": "Adaptif\n(lokal + koordinator)"}


def episodes(df):
    """df satu sensor, urut waktu. Episode = deretan sampel panas berurutan. Buang yang terpotong."""
    out = []
    hot = (df["temp_c"] > HOT_C).to_numpy()
    i, n = 0, len(df)
    while i < n:
        if not hot[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and hot[j + 1]:
            j += 1
        if i > 0 and j < n - 1:            # buang yang mulai/berakhir di tepi rekaman
            ep = df.iloc[i:j + 1]
            peak = ep["rate_hz"].max()
            at_peak = ep[ep["rate_hz"] >= peak - 1e-6]
            out.append({"samples": len(ep), "peak_hz": peak,
                        "t_peak_s": (at_peak["ts"].iloc[0] - ep["ts"].iloc[0]) if peak > DEFAULT_RATE + 1e-6 else np.nan})
        i = j + 1
    return out


def main():
    d = sys.argv[1] if len(sys.argv) > 1 else sorted(glob.glob("results/baseline/*"))[-1]
    meta = {m["tag"]: m for m in json.load(open(os.path.join(d, "meta.json"), encoding="utf-8"))}
    runs, eps_rows = [], []
    for tag, m in meta.items():
        if not m.get("valid", True):
            print(f"lewati {tag} (tidak valid)")
            continue
        df = pd.read_json(os.path.join(d, m["file"]), lines=True)
        df = df[df["temp_c"].notna()].sort_values("ts")
        win = df["ts"].max() - df["ts"].min()
        msgs_min = len(df) / win * 60
        e_all = []
        for _, g in df.groupby("agent"):
            e_all += episodes(g.reset_index(drop=True))
        for e in e_all:
            eps_rows.append({"mode": m["mode"], "run": m["run"], **e})
        runs.append({"mode": m["mode"], "run": m["run"], "msgs_min": msgs_min,
                     "samples_ep": np.mean([e["samples"] for e in e_all]) if e_all else np.nan,
                     "n_ep": len(e_all)})
    R, E = pd.DataFrame(runs), pd.DataFrame(eps_rows)
    rows = []
    for mo in [x for x in ORDER if x in set(R["mode"])]:
        r, e = R[R["mode"] == mo], E[E["mode"] == mo]
        tb = e["t_peak_s"].dropna()
        rows.append({
            "mode": mo, "n_run": len(r), "n_episode": int(r["n_ep"].sum()),
            "sampel_per_episode": f"{r['samples_ep'].mean():.1f} ± {r['samples_ep'].std(ddof=1):.1f}",
            "laju_puncak_Hz": f"{e['peak_hz'].max():.1f}",
            "t_puncak_p50_s": f"{tb.quantile(.5):.2f}" if len(tb) else "tidak naik",
            "t_puncak_p95_s": f"{tb.quantile(.95):.2f}" if len(tb) else "tidak naik",
            "pesan_per_menit": f"{r['msgs_min'].mean():.1f} ± {r['msgs_min'].std(ddof=1):.1f}",
        })
    T = pd.DataFrame(rows)
    T.to_csv(os.path.join(d, "tabel_baseline.csv"), index=False)
    md = T.to_markdown(index=False) if hasattr(T, "to_markdown") else T.to_string(index=False)
    note = ("\n\nCatatan: episode = deretan sampel dengan suhu > 32 C (ground truth: normal ~27 C, anomali ~37 C); "
            "episode terpotong di tepi rekaman dibuang; nilai ± = simpangan baku antar-ulangan (n run); "
            "t_puncak = waktu dari sampel anomali pertama sampai laju sampling mencapai nilai tertingginya di episode itu (0 = sudah puncak sejak sampel pertama).\n")
    open(os.path.join(d, "tabel_baseline.md"), "w", encoding="utf-8").write(md + note)
    print(T.to_string(index=False))

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    modes = [m for m in ORDER if m in set(R["mode"])]
    col = {"static_low": "#8a94a6", "local_only": "#e0a030", "adaptive": "#1f77b4"}
    fig, ax = plt.subplots(1, 2, figsize=(9, 3.8), dpi=150)
    for a, key, title, yl in [(ax[0], "samples_ep", "Resolusi saat anomali", "sampel per episode anomali"),
                              (ax[1], "msgs_min", "Biaya komunikasi", "pesan telemetri per menit (3 sensor)")]:
        for i, mo in enumerate(modes):
            v = R[R["mode"] == mo][key].to_numpy()
            a.bar(i, v.mean(), yerr=v.std(ddof=1) if len(v) > 1 else 0, capsize=4, color=col[mo], alpha=.85)
            a.scatter([i] * len(v), v, color="k", s=14, zorder=3)
        a.set_xticks(range(len(modes)))
        a.set_xticklabels([LABEL[m] for m in modes], fontsize=8)
        a.set_ylabel(yl, fontsize=9)
        a.set_title(title, fontsize=10)
        a.spines[["top", "right"]].set_visible(False)
    fig.suptitle("Perbandingan baseline: bar = rerata, bilah = simpangan baku antar-ulangan, titik = tiap run",
                 fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(d, "grafik_baseline.png"), dpi=300)
    print(f"\nDisimpan di {d}: tabel_baseline.csv, tabel_baseline.md, grafik_baseline.png")


if __name__ == "__main__":
    main()
