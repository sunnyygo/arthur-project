"""Buat grafik Bab IV yang TIDAK butuh label: sebaran skor, scatter VC vs SC, histogram.

Keluaran: data/analisis/gambar4_3_sebaran.svg, gambar4_4_scatter.svg, gambar4_5_hist.svg
Dipakai untuk Gambar 4.3, 4.4, dan 4.5 pada laporan.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.reporting import STAGE_NAMES, collect_rows  # noqa: E402
from scripts.common import BASE_DIR, RUNS_DIR  # noqa: E402

OUT = BASE_DIR / "data" / "analisis"
WARNA = {"vc_only": "#0f766e", "sc_only": "#b45309", "vc_sc": "#1d4ed8"}
LABEL = {"vc_only": "VC saja", "sc_only": "SC saja", "vc_sc": "VC + SC"}


def _svg_buka(w, h, judul):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}" font-family="Helvetica, Arial, sans-serif" font-size="11">',
            f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
            f'<text x="{w/2:.0f}" y="24" text-anchor="middle" font-size="13" font-weight="600">{judul}</text>']


def sebaran_per_tahap(rows):
    """Gambar 4.3: box plot sederhana sebaran skor per tahap untuk ketiga cara."""
    w, h = 900, 380
    p = _svg_buka(w, h, "Sebaran skor per tahap (VC saja, SC saja, VC + SC)")
    tahap = [s for s in STAGE_NAMES if any(r["stage"] == s for r in rows)]
    pad_l, pad_b, pad_t = 60, 60, 44
    plot_w, plot_h = w - pad_l - 40, h - pad_b - pad_t
    y = lambda v: pad_t + plot_h * (1 - v)
    # kisi
    for v in (0, 0.25, 0.5, 0.75, 1.0):
        p.append(f'<line x1="{pad_l}" y1="{y(v):.1f}" x2="{pad_l+plot_w}" y2="{y(v):.1f}" '
                 f'stroke="#e2e8f0"/>')
        p.append(f'<text x="{pad_l-8}" y="{y(v)+4:.1f}" text-anchor="end" fill="#64748b">{v:.2f}</text>')
    # garis ambang
    for v, lab in ((0.75, "ambang OK"), (0.50, "ambang PERLU DICEK")):
        p.append(f'<line x1="{pad_l}" y1="{y(v):.1f}" x2="{pad_l+plot_w}" y2="{y(v):.1f}" '
                 f'stroke="#94a3b8" stroke-dasharray="5 3"/>')
        p.append(f'<text x="{pad_l+plot_w-4}" y="{y(v)-4:.1f}" text-anchor="end" fill="#94a3b8">{lab}</text>')
    lebar_tahap = plot_w / max(len(tahap), 1)
    for i, st in enumerate(tahap):
        x0 = pad_l + i * lebar_tahap
        p.append(f'<text x="{x0+lebar_tahap/2:.0f}" y="{h-pad_b+18}" text-anchor="middle" '
                 f'fill="#334155">{STAGE_NAMES[st]}</text>')
        for j, metode in enumerate(("vc_only", "sc_only", "vc_sc")):
            nilai = sorted(r[metode] for r in rows if r["stage"] == st)
            if not nilai:
                continue
            cx = x0 + lebar_tahap * (0.25 + j * 0.25)
            r = 3.2
            # jitter horizontal supaya titik tidak menumpuk
            for k, v in enumerate(nilai):
                dx = ((k % 5) - 2) * 2.4
                p.append(f'<circle cx="{cx+dx:.1f}" cy="{y(v):.1f}" r="{r}" '
                         f'fill="{WARNA[metode]}" fill-opacity="0.65"/>')
            rata = sum(nilai) / len(nilai)
            p.append(f'<line x1="{cx-13:.1f}" y1="{y(rata):.1f}" x2="{cx+13:.1f}" y2="{y(rata):.1f}" '
                     f'stroke="{WARNA[metode]}" stroke-width="2.4"/>')
            p.append(f'<text x="{cx:.1f}" y="{y(rata)-6:.1f}" text-anchor="middle" '
                     f'fill="{WARNA[metode]}" font-size="9" font-weight="600">{rata:.2f}</text>')
    # legenda
    lx = pad_l
    for metode in ("vc_only", "sc_only", "vc_sc"):
        p.append(f'<circle cx="{lx}" cy="{h-14}" r="4" fill="{WARNA[metode]}"/>')
        p.append(f'<text x="{lx+9}" y="{h-10}" fill="#334155">{LABEL[metode]}</text>')
        lx += 110
    p.append("</svg>")
    return "\n".join(p)


def scatter_vc_sc(rows):
    """Gambar 4.4: VC vs SC — bukti bahwa VC hampir konstan sementara SC menyebar.

    Domain X dipersempit ke rentang VC yang benar-benar teramati (VC model ini
    0,95–1,00), karena pada skala 0–1 seluruh titik menumpuk di satu kolom.
    Titik diberi jitter vertikal kecil agar yang bertumpuk tetap terlihat.
    """
    import random

    vc_min = min(r["vc_only"] for r in rows)
    vc_max = max(r["vc_only"] for r in rows)
    if vc_max - vc_min < 0.06:                 # rentang sempit: beri margin
        x_lo, x_hi = max(0.0, vc_min - 0.04), min(1.0, vc_max + 0.03)
    else:
        x_lo, x_hi = 0.0, 1.0
    w, h = 780, 620
    p = _svg_buka(w, h, "Hubungan keyakinan verbal (VC) dan konsistensi (SC) per langkah")
    pad_l, pad_b, pad_t, pad_r = 74, 96, 46, 34
    plot_w, plot_h = w - pad_l - pad_r, h - pad_b - pad_t
    x = lambda v: pad_l + plot_w * (v - x_lo) / (x_hi - x_lo)
    y = lambda v: pad_t + plot_h * (1 - v)
    # kisi vertikal menurut nilai VC teramati
    for v in sorted({r["vc_only"] for r in rows}):
        p.append(f'<line x1="{x(v):.1f}" y1="{y(0):.1f}" x2="{x(v):.1f}" y2="{y(1):.1f}" stroke="#f1f5f9"/>')
        p.append(f'<text x="{x(v):.1f}" y="{h-pad_b+18}" text-anchor="middle" fill="#64748b">{v:.2f}</text>')
    for v in (0, 0.25, 0.5, 0.75, 1.0):
        p.append(f'<line x1="{x(x_lo):.1f}" y1="{y(v):.1f}" x2="{x(x_hi):.1f}" y2="{y(v):.1f}" stroke="#f1f5f9"/>')
        p.append(f'<text x="{pad_l-8}" y="{y(v)+4:.1f}" text-anchor="end" fill="#64748b">{v:.2f}</text>')
    # garis ambang gabungan
    p.append(f'<line x1="{x(x_lo):.1f}" y1="{y(0.75):.1f}" x2="{x(x_hi):.1f}" y2="{y(0.75):.1f}" '
             f'stroke="#94a3b8" stroke-dasharray="5 3"/>')
    p.append(f'<text x="{x(x_hi)-3:.1f}" y="{y(0.75)-5:.1f}" text-anchor="end" fill="#64748b" '
             f'font-size="10">SC = 0,75</text>')
    p.append(f'<line x1="{x(x_lo):.1f}" y1="{y(0.50):.1f}" x2="{x(x_hi):.1f}" y2="{y(0.50):.1f}" '
             f'stroke="#94a3b8" stroke-dasharray="5 3"/>')
    p.append(f'<text x="{x(x_hi)-3:.1f}" y="{y(0.50)-5:.1f}" text-anchor="end" fill="#64748b" '
             f'font-size="10">SC = 0,50</text>')
    warna_kat = {"OK": "#15803d", "PERLU DICEK": "#b45309", "PRIORITAS DICEK": "#b91c1c"}
    from app.uq import alert_level
    rng = random.Random(7)
    # jitter kecil: data nyata sering bertumpuk tepat
    for r in sorted(rows, key=lambda z: z["vc_only"]):
        kat = alert_level(r["vc_sc"])
        jx = rng.uniform(-2.6, 2.6)
        jy = rng.uniform(-3.2, 3.2)
        p.append(f'<circle cx="{x(r["vc_only"])+jx:.1f}" cy="{y(r["sc_only"])+jy:.1f}" r="5.4" '
                 f'fill="{warna_kat[kat]}" fill-opacity="0.72" stroke="#ffffff" stroke-width="1"/>')
    vc_rata = sum(r["vc_only"] for r in rows) / len(rows)
    p.append(f'<line x1="{x(vc_rata):.1f}" y1="{y(0):.1f}" x2="{x(vc_rata):.1f}" y2="{y(1):.1f}" '
             f'stroke="#1d4ed8" stroke-width="1.6" stroke-dasharray="6 3"/>')
    p.append(f'<text x="{x(vc_rata):.1f}" y="{pad_t-8}" text-anchor="middle" fill="#1d4ed8" '
             f'font-size="10" font-weight="600">rata-rata VC = {vc_rata:.2f}</text>')
    # sumbu
    p.append(f'<line x1="{x(x_lo):.1f}" y1="{y(0):.1f}" x2="{x(x_hi):.1f}" y2="{y(0):.1f}" stroke="#94a3b8"/>')
    p.append(f'<line x1="{x(x_lo):.1f}" y1="{y(0):.1f}" x2="{x(x_lo):.1f}" y2="{y(1):.1f}" stroke="#94a3b8"/>')
    p.append(f'<text x="{pad_l+plot_w/2:.0f}" y="{h-pad_b+40}" text-anchor="middle" fill="#334155" '
             f'font-weight="600">VC — keyakinan verbal (sumbu dipersempit ke rentang teramati)</text>')
    p.append(f'<text x="20" y="{pad_t+plot_h/2:.0f}" text-anchor="middle" fill="#334155" '
             f'font-weight="600" transform="rotate(-90 20 {pad_t+plot_h/2:.0f})">'
             f'SC — konsistensi 3 pengulangan</text>')
    # legenda DI BAWAH judul sumbu, di luar area plot
    lx = pad_l + 20
    for kat, w2 in warna_kat.items():
        p.append(f'<circle cx="{lx}" cy="{h-26}" r="4.5" fill="{w2}"/>')
        p.append(f'<text x="{lx+10}" y="{h-22}" fill="#334155">{kat}</text>')
        lx += 150
    p.append("</svg>")
    return "\n".join(p)


def histogram(rows):
    """Gambar 4.5: histogram skor gabungan dengan garis ambang."""
    w, h = 760, 400
    p = _svg_buka(w, h, "Sebaran skor gabungan VC + SC dan kategorinya")
    pad_l, pad_b, pad_t, pad_r = 60, 70, 46, 30
    plot_w, plot_h = w - pad_l - pad_r, h - pad_b - pad_t
    tepi = [i / 20 for i in range(21)]
    hitung = [0] * 20
    for r in rows:
        idx = min(int(r["vc_sc"] * 20), 19)
        hitung[idx] += 1
    maks = max(hitung) or 1
    lebar = plot_w / 20
    for i, n in enumerate(hitung):
        if not n:
            continue
        x0 = pad_l + i * lebar
        tinggi = plot_h * n / maks
        pusat = tepi[i] + 0.025
        warna = "#15803d" if pusat >= 0.75 else "#b45309" if pusat >= 0.5 else "#b91c1c"
        p.append(f'<rect x="{x0+1:.1f}" y="{pad_t+plot_h-tinggi:.1f}" width="{lebar-2:.1f}" '
                 f'height="{tinggi:.1f}" fill="{warna}" fill-opacity="0.85"/>')
        p.append(f'<text x="{x0+lebar/2:.1f}" y="{pad_t+plot_h-tinggi-5:.1f}" text-anchor="middle" '
                 f'fill="#334155" font-size="10">{n}</text>')
    y = lambda v: pad_t + plot_h * (1 - v)
    p.append(f'<line x1="{pad_l}" y1="{pad_t+plot_h}" x2="{pad_l+plot_w}" y2="{pad_t+plot_h}" stroke="#94a3b8"/>')
    for v in (0, 0.25, 0.5, 0.75, 1.0):
        p.append(f'<text x="{pad_l+plot_w*v:.1f}" y="{pad_t+plot_h+18}" text-anchor="middle" fill="#64748b">{v:.2f}</text>')
    for v, lab in ((0.50, "0,50"), (0.75, "0,75")):
        p.append(f'<line x1="{pad_l+plot_w*v:.1f}" y1="{pad_t}" x2="{pad_l+plot_w*v:.1f}" y2="{pad_t+plot_h}" '
                 f'stroke="#334155" stroke-dasharray="5 3"/>')
        p.append(f'<text x="{pad_l+plot_w*v+4:.1f}" y="{pad_t+12}" fill="#334155" font-size="10">{lab}</text>')
    p.append(f'<text x="{pad_l+plot_w/2:.0f}" y="{h-22}" text-anchor="middle" fill="#334155">'
             f'Skor gabungan (0,4·VC + 0,6·SC)</text>')
    p.append(f'<text x="{pad_l+plot_w/2:.0f}" y="{h-8}" text-anchor="middle" fill="#64748b" font-size="10">'
             f'n = {len(rows)} langkah · hijau = OK · oranye = PERLU DICEK · merah = PRIORITAS DICEK</text>')
    p.append("</svg>")
    return "\n".join(p)


def main() -> int:
    traces = collect_rows(RUNS_DIR)
    rows = [r for t in traces for r in t["rows"]]
    if not rows:
        print(f"Tidak ada data di {RUNS_DIR}", file=sys.stderr)
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    berkas = {
        "gambar4_3_sebaran.svg": sebaran_per_tahap(rows),
        "gambar4_4_scatter.svg": scatter_vc_sc(rows),
        "gambar4_5_histogram.svg": histogram(rows),
    }
    for nama, isi in berkas.items():
        (OUT / nama).write_text(isi, encoding="utf-8")
        print(f"  {OUT / nama}")
    print(f"\n{len(rows)} langkah dari {len(traces)} eksekusi (tanpa label).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
