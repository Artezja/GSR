import os
import sys
import glob
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy.signal import butter, filtfilt, find_peaks

# === PARAMETRY ANALIZY ===
LOWPASS_HZ = 1.0          # Filtr dolnoprzepustowy usuwajacy szum (Hz)
TONIC_HZ = 0.05           # Granica rozdzialu składowej tonicznej SCL i fazowej SCR (Hz)
MIN_AMPLITUDE_US = 0.35   # Minimalna amplituda SCR od poczatku (onset) do szczytu [uS]
MIN_PEAK_DIST_S = 1.5     # Minimalny odstep czasowy miedzy kolejnymi szczytami SCR [s]


def znajdz_plik_csv():
    if len(sys.argv) > 1:
        return sys.argv[1]
    pliki = sorted(glob.glob("pomiar_gsr_*.csv"), key=os.path.getmtime)
    if not pliki:
        raise FileNotFoundError("Nie znaleziono zadnego pliku pomiar_gsr_*.csv w biezacym folderze.")
    return pliki[-1]


def dopasuj_kolumne(df, kandydaci, wymagana=True):
    mapa = {c.lower().strip(): c for c in df.columns}
    for k in kandydaci:
        for col_low, col_orig in mapa.items():
            if k in col_low:
                return col_orig
    if wymagana:
        raise ValueError(f"Brak wymaganej kolumny ({kandydaci}) w pliku CSV. Dostepne: {list(df.columns)}")
    return None


def na_float(seria):
    return seria.astype(str).str.replace(",", ".", regex=False).astype(float)


def filtr_dolnoprzepustowy(sygnal, fs, odciecie, rzad=3):
    nyq = 0.5 * fs
    norm_cutoff = min(odciecie / nyq, 0.99)
    b, a = butter(rzad, norm_cutoff, btype="low", analog=False)
    padlen = min(len(sygnal) - 1, 3 * max(len(a), len(b)))
    return filtfilt(b, a, sygnal, padlen=padlen)


def wykryj_scr(t, g_filt, scr, fs):
    min_dist_samples = max(1, int(MIN_PEAK_DIST_S * fs))
    peaks, _ = find_peaks(scr, prominence=MIN_AMPLITUDE_US * 0.6, distance=min_dist_samples)

    wyniki = []
    for p in peaks:
        onset = p
        while onset > 0 and scr[onset] > 0:
            if scr[onset - 1] > scr[onset] and scr[onset] < 0.05:
                break
            onset -= 1

        while onset > 0 and scr[onset - 1] < scr[onset]:
            onset -= 1

        amplituda = scr[p] - scr[onset]
        czas_narastania = t[p] - t[onset]

        if amplituda >= MIN_AMPLITUDE_US and 0.3 <= czas_narastania <= 8.0:
            wyniki.append({
                "onset_idx": onset,
                "peak_idx": p,
                "t_onset": t[onset],
                "t_peak": t[p],
                "g_onset": g_filt[onset],
                "g_peak": g_filt[p],
                "scr_peak": scr[p],
                "amplituda": amplituda,
                "rise_time": czas_narastania,
            })
    return wyniki


def wyodrebnij_znaczniki(t, df, col_marker):
    if col_marker is None:
        return []
    znaczniki = []
    poprzedni = ""
    for czas, val in zip(t, df[col_marker].fillna("").astype(str)):
        etykieta = val.strip()
        if etykieta.lower() in ("", "nan", "none", "0", "0.0", "brak", "-"):
            poprzedni = ""
            continue
        if etykieta != poprzedni:
            znaczniki.append((czas, etykieta))
            poprzedni = etykieta
    return znaczniki


def analizuj():
    plik_csv = znajdz_plik_csv()
    df = pd.read_csv(plik_csv, sep=None, engine="python")
    df.columns = [c.strip() for c in df.columns]

    col_time = dopasuj_kolumne(df, ["czas_esp", "czas_ms", "time_ms", "ms", "czas_s", "time_s", "czas", "time", "timestamp"])
    col_gsr = dopasuj_kolumne(df, ["przewodnosc", "conductance", "gsr", "g_us"])
    col_temp = dopasuj_kolumne(df, ["temp"], wymagana=False)
    col_hum = dopasuj_kolumne(df, ["wilg", "hum", "rh"], wymagana=False)
    col_marker = dopasuj_kolumne(df, ["znacznik", "bodziec", "marker", "event"], wymagana=False)

    # Konwersja czasu na sekundy od poczatku nagrania
    try:
        t_num = na_float(df[col_time]).values
        if "ms" in col_time.lower() or "esp" in col_time.lower() or (t_num[-1] - t_num[0] > 10000):
            t = (t_num - t_num[0]) / 1000.0
        else:
            t = t_num - t_num[0]
    except ValueError:
        dt = pd.to_datetime(df[col_time], format="mixed")
        t = (dt - dt.iloc[0]).dt.total_seconds().values

    g_raw = na_float(df[col_gsr]).interpolate().bfill().ffill().values
    fs = 1.0 / np.median(np.diff(t))

    # Dekompozycja sygnalu EDA
    g_filt = filtr_dolnoprzepustowy(g_raw, fs, LOWPASS_HZ)
    scl = filtr_dolnoprzepustowy(g_filt, fs, TONIC_HZ)
    scr = g_filt - scl

    odpowiedzi = wykryj_scr(t, g_filt, scr, fs)
    znaczniki = wyodrebnij_znaczniki(t, df, col_marker)

    # === OBLICZANIE STATYSTYK DLA KAZDEGO PRZEDZIALU ===
    granice = [(0.0, "0")] + znaczniki + [(t[-1], "koniec")]
    raport_wiersze = []

    for i in range(len(granice) - 1):
        t_start, naz_start = granice[i]
        t_end, naz_end = granice[i + 1]
        if t_end - t_start < 1.0:
            continue

        maska = (t >= t_start) & (t <= t_end)
        czas_etapu = t_end - t_start
        sr_scl = float(np.mean(scl[maska]))
        delta_scl = float(scl[maska][-1] - scl[maska][0])

        piki_etapu = [r for r in odpowiedzi if t_start <= r["t_peak"] < t_end]
        n_scr = len(piki_etapu)
        scr_na_min = (n_scr / czas_etapu) * 60.0
        sr_amp = float(np.mean([r["amplituda"] for r in piki_etapu])) if n_scr > 0 else 0.0

        raport_wiersze.append({
            "Etap": f"{naz_start} - {naz_end}",
            "Czas [s]": round(czas_etapu, 1),
            "Sr. SCL [uS]": round(sr_scl, 2),
            "Zmiana SCL [uS]": round(delta_scl, 2),
            "Liczba SCR": n_scr,
            "SCR / min": round(scr_na_min, 2),
            "Sr. amp. SCR [uS]": round(sr_amp, 2),
        })

    df_raport = pd.DataFrame(raport_wiersze)
    naglowek = f"\n=== PODSUMOWANIE ETAPOW EDA: {plik_csv} (fs = {fs:.1f} Hz) ==="
    print(naglowek)
    print(df_raport.to_string(index=False))

    baza_nazwy = os.path.splitext(plik_csv)[0]
    with open(f"{baza_nazwy}_raport.txt", "w", encoding="utf-8") as f:
        f.write(naglowek.strip() + "\n\n")
        f.write(df_raport.to_string(index=False) + "\n")

    # === RYSOWANIE WYKRESU ===
    fig, axes = plt.subplots(3, 1, figsize=(13, 8.5), sharex=True,
                             gridspec_kw={"height_ratios": [2.2, 1.8, 1.0]})
    ax1, ax2, ax3 = axes

    ax1.plot(t, g_raw, color="#CCCCCC", linewidth=0.8, label="Sygnał surowy G [µS]")
    ax1.plot(t, g_filt, color="#1f77b4", linewidth=1.6, label=f"Filtr Butterwortha ({LOWPASS_HZ} Hz)")
    ax1.plot(t, scl, color="#ff7f0e", linestyle="--", linewidth=1.5, label=f"Składowa toniczna SCL ({TONIC_HZ} Hz)")

    if odpowiedzi:
        ax1.scatter([r["t_peak"] for r in odpowiedzi], [r["g_peak"] for r in odpowiedzi],
                    color="red", zorder=5, s=36, label="Szczyt SCR")
        ax1.scatter([r["t_onset"] for r in odpowiedzi], [r["g_onset"] for r in odpowiedzi],
                    color="purple", marker="^", zorder=5, s=36, label="Początek (onset) SCR")

    ax1.set_ylabel("Przewodność [µS]")
    ax1.set_title(f"Analiza sygnału EDA — {os.path.basename(plik_csv)}", fontweight="bold")
    ax1.grid(True, alpha=0.3)

    ax2.plot(t, scr, color="#2ca02c", linewidth=1.3, label="Składowa fazowa SCR (po filtracji)")
    ax2.fill_between(t, 0, scr, where=(scr > 0), color="#2ca02c", alpha=0.18)
    ax2.axhline(0, color="gray", linestyle="--", linewidth=0.8)

    if odpowiedzi:
        ax2.scatter([r["t_peak"] for r in odpowiedzi], [r["scr_peak"] for r in odpowiedzi],
                    color="red", zorder=5, s=30)

        max_scr = max(r["scr_peak"] for r in odpowiedzi)
        min_scr = min(np.min(scr), -0.5)
        ax2.set_ylim(min_scr * 1.15, max_scr * 1.65)

        poziomy_y = [0.18 * max_scr, 0.42 * max_scr, 0.66 * max_scr]
        ostatnie_t = [-999.0, -999.0, -999.0]

        for r in odpowiedzi:
            wybrany_poz = 0
            for idx_poz in range(3):
                if r["t_peak"] - ostatnie_t[idx_poz] > 14.0:
                    wybrany_poz = idx_poz
                    break
            else:
                wybrany_poz = int(np.argmin(ostatnie_t))

            ostatnie_t[wybrany_poz] = r["t_peak"]
            y_tekst = r["scr_peak"] + poziomy_y[wybrany_poz]

            ax2.annotate(
                f"+{r['amplituda']:.2f} µS\n({r['rise_time']:.1f} s)",
                xy=(r["t_peak"], r["scr_peak"]),
                xytext=(r["t_peak"], y_tekst),
                ha="center",
                va="bottom",
                fontsize=8,
                fontweight="bold",
                color="#1b3b1b",
                arrowprops=dict(arrowstyle="-", color="#888888", lw=0.7, shrinkA=0, shrinkB=2),
            )

    ax2.set_ylabel("Odpowiedź fazowa SCR [µS]")
    ax2.grid(True, alpha=0.3)

    if col_temp is not None:
        temp = na_float(df[col_temp]).interpolate().bfill().ffill().values
        l1 = ax3.plot(t, temp, color="#d62728", linewidth=1.4, label="Temperatura [°C]")
        ax3.set_ylabel("Temperatura [°C]", color="#d62728")
        ax3.tick_params(axis="y", labelcolor="#d62728")
        if np.ptp(temp) < 0.3:
            sr_t = np.mean(temp)
            ax3.set_ylim(sr_t - 0.15, sr_t + 0.15)
    else:
        l1 = []

    if col_hum is not None:
        hum = na_float(df[col_hum]).interpolate().bfill().ffill().values
        ax3_r = ax3.twinx()
        l2 = ax3_r.plot(t, hum, color="#008080", linestyle="--", linewidth=1.4, label="Wilgotność [%]")
        ax3_r.set_ylabel("Wilgotność [%]", color="#008080")
        ax3_r.tick_params(axis="y", labelcolor="#008080")
        if np.ptp(hum) < 1.0:
            sr_h = np.mean(hum)
            ax3_r.set_ylim(sr_h - 0.5, sr_h + 0.5)
    else:
        l2 = []

    if l1 or l2:
        linie = l1 + l2
        ax3.legend(linie, [l.get_label() for l in linie], loc="upper right", fontsize=8)

    ax3.set_xlabel("Czas [s]")
    ax3.grid(True, alpha=0.3)

    for idx_z, (t_z, etykieta) in enumerate(znaczniki):
        for ax in axes:
            ax.axvline(t_z, color="#c71585", linestyle="-.", linewidth=1.1, alpha=0.85,
                       label="Znacznik bodźca" if (ax is ax1 and idx_z == 0) else "")
        y_gorny = ax1.get_ylim()[1]
        ax1.text(t_z + 1.2, y_gorny - 0.06 * np.ptp(ax1.get_ylim()), etykieta,
                 color="#c71585", fontweight="bold", fontsize=9)

    ax1.legend(loc="upper right", fontsize=8)
    plt.tight_layout()

    plik_wykresu = f"{baza_nazwy}_analiza.jpg"
    plt.savefig(plik_wykresu, dpi=200)
    print(f"\nZapisano wykres: {plik_wykresu}")
    print(f"Zapisano raport: {baza_nazwy}_raport.txt")
    plt.show()


if __name__ == "__main__":
    analizuj()
