import glob
import os
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy.signal import butter, filtfilt, find_peaks

# --- PARAMETRY ANALIZY EDA ---
LOWPASS_CUTOFF_HZ = 1.0    # Wygładzenie szumu ADC (1.0 Hz)
TONIC_CUTOFF_HZ = 0.05     # Separacja wolnozmiennej bazy tonicznej SCL (0.05 Hz)
MIN_AMPLITUDE_US = 0.15    # Minimalna rzeczywista amplituda SCR (onset -> szczyt) [uS]
MIN_RISE_TIME_S = 0.4      # Minimalny fizjologiczny czas narastania SCR [s]
MAX_RISE_TIME_S = 5.0      # Maksymalny czas narastania SCR [s]
MIN_PEAK_DIST_S = 3.0      # Minimalny odstęp między kolejnymi pikami SCR [s]


def filtr_butterworth(sygnal: np.ndarray, odciecie_hz: float, fs: float, rzad: int = 4) -> np.ndarray:
    nyq = 0.5 * fs
    norm_odciecie = min(odciecie_hz / nyq, 0.99)
    b, a = butter(rzad, norm_odciecie, btype="low", analog=False)
    padlen = min(len(sygnal) - 1, 3 * max(len(a), len(b)))
    return filtfilt(b, a, sygnal, padlen=padlen)


def znajdz_poczatek_piku(sygnal_fazowy: np.ndarray, idx_szczytu: int, fs: float) -> int:
    limit = max(0, idx_szczytu - int(MAX_RISE_TIME_S * fs))
    idx = idx_szczytu
    while idx > limit and sygnal_fazowy[idx - 1] <= sygnal_fazowy[idx]:
        idx -= 1
    return idx


def main():
    pliki = sorted(glob.glob("pomiar_gsr_*.csv"), key=os.path.getmtime, reverse=True)
    wybrany_plik = next((p for p in pliki if os.path.getsize(p) > 150), None)
    if not wybrany_plik:
        raise FileNotFoundError("Nie znaleziono pliku pomiar_gsr_*.csv z danymi.")

    df = pd.read_csv(wybrany_plik, sep=";")
    df["czas_s"] = (df["czas_esp_ms"] - df["czas_esp_ms"].iloc[0]) / 1000.0

    # Konwersja kolumn DHT22 na liczby (zamienia ewentualne 'nan' na NaN)
    for col in ("temp_C", "wilgotnosc_proc"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            df[col] = np.nan

    ma_dht = df["temp_C"].notna().any() and df["wilgotnosc_proc"].notna().any()

    dt_ms = np.median(np.diff(df["czas_esp_ms"]))
    fs = 1000.0 / dt_ms if dt_ms > 0 else 20.0
    czas_trwania_s = df["czas_s"].iloc[-1]

    g_surowe = df["przewodnosc_uS"].to_numpy()
    g_filt = filtr_butterworth(g_surowe, LOWPASS_CUTOFF_HZ, fs, rzad=4)
    scl_filt = filtr_butterworth(g_filt, TONIC_CUTOFF_HZ, fs, rzad=2)
    scr_filt = g_filt - scl_filt

    min_odstep_probek = max(1, int(MIN_PEAK_DIST_S * fs))
    kandydaci, _ = find_peaks(scr_filt, prominence=0.08, distance=min_odstep_probek)

    wyniki_pikow = []
    for idx_p in kandydaci:
        idx_onset = znajdz_poczatek_piku(scr_filt, idx_p, fs)
        amplituda = scr_filt[idx_p] - scr_filt[idx_onset]
        czas_narastania = (idx_p - idx_onset) / fs

        if amplituda >= MIN_AMPLITUDE_US and MIN_RISE_TIME_S <= czas_narastania <= MAX_RISE_TIME_S:
            wyniki_pikow.append({
                "nr": len(wyniki_pikow) + 1,
                "czas_szczytu_s": df["czas_s"].iloc[idx_p],
                "czas_onset_s": df["czas_s"].iloc[idx_onset],
                "amplituda_uS": amplituda,
                "czas_narastania_s": czas_narastania,
                "idx_szczytu": idx_p,
                "idx_onset": idx_onset,
            })

    df_piki = pd.DataFrame(wyniki_pikow)
    bodzce = df[df["znacznik"] > 0].copy() if "znacznik" in df.columns else pd.DataFrame()

    # --- RAPORT W KONSOLI ---
    print(f"\n=== ANALIZA EDA + DHT22: {wybrany_plik} ===")
    print(f"Czas nagrania: {czas_trwania_s:.1f} s | Częstotliwość próbkowania: {fs:.2f} Hz")
    print(f"Średni poziom toniczny (SCL): {np.mean(scl_filt):.3f} uS (min: {np.min(g_filt):.3f}, max: {np.max(g_filt):.3f} uS)")
    if ma_dht:
        print(
            f"Warunki otoczenia (DHT22): T = {df['temp_C'].mean():.1f} °C "
            f"({df['temp_C'].min():.1f}–{df['temp_C'].max():.1f} °C) | "
            f"RH = {df['wilgotnosc_proc'].mean():.1f}% "
            f"({df['wilgotnosc_proc'].min():.1f}–{df['wilgotnosc_proc'].max():.1f}%)"
        )
    print(f"Wykryte istotne reakcje SCR (>= {MIN_AMPLITUDE_US} uS): {len(df_piki)}")

    if not df_piki.empty:
        for _, r in df_piki.iterrows():
            print(
                f"  Pik #{int(r['nr'])}: szczyt w t = {r['czas_szczytu_s']:6.2f} s | "
                f"amplituda = {r['amplituda_uS']:.3f} uS | czas narastania = {r['czas_narastania_s']:.2f} s"
            )

    if not bodzce.empty and not df_piki.empty:
        print("\nPowiązanie ze znacznikami bodźców (okno 0.5 - 6.0 s po bodźcu):")
        for _, b in bodzce.iterrows():
            t_b = b["czas_s"]
            kod = int(b["znacznik"])
            dopasowane = df_piki[
                (df_piki["czas_szczytu_s"] >= t_b + 0.5) &
                (df_piki["czas_szczytu_s"] <= t_b + 6.0)
            ]
            if not dopasowane.empty:
                pierwszy = dopasowane.iloc[0]
                latencja_szczyt = pierwszy["czas_szczytu_s"] - t_b
                print(
                    f"  Bodziec [B{kod}] w t = {t_b:6.2f} s -> reakcja SCR! "
                    f"Szczyt po: {latencja_szczyt:.2f} s, amplituda: {pierwszy['amplituda_uS']:.3f} uS"
                )

    # --- WIZUALIZACJA (3 panele gdy DHT22 aktywny, 2 panele bez DHT22) ---
    if ma_dht:
        fig, axes = plt.subplots(
            3, 1, figsize=(12, 9.2), sharex=True, dpi=120,
            gridspec_kw={"height_ratios": [2.2, 2.0, 1.3]}
        )
        ax1, ax2, ax3 = axes
    else:
        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 7.2), sharex=True, dpi=120)
        ax3 = None

    fig.patch.set_facecolor("white")

    # Panel 1: Przewodność całkowita i SCL
    ax1.plot(df["czas_s"], g_surowe, color="#b0c4de", linewidth=0.9, alpha=0.7, label="Sygnał surowy G [µS]")
    ax1.plot(df["czas_s"], g_filt, color="#1f77b4", linewidth=1.8, label=f"Filtr Butterwortha ({LOWPASS_CUTOFF_HZ} Hz)")
    ax1.plot(df["czas_s"], scl_filt, color="#ff7f0e", linewidth=1.4, linestyle="--", label="Składowa toniczna SCL (0.05 Hz)")

    if not df_piki.empty:
        ax1.scatter(
            df_piki["czas_szczytu_s"], g_filt[df_piki["idx_szczytu"].astype(int)],
            color="#d62728", zorder=5, s=50, label="Szczyt SCR"
        )
        ax1.scatter(
            df_piki["czas_onset_s"], g_filt[df_piki["idx_onset"].astype(int)],
            color="#9467bd", marker="^", zorder=5, s=45, label="Początek (onset) SCR"
        )

    ymin1, ymax1 = ax1.get_ylim()
    ax1.set_ylim(ymin1, ymax1 + 0.12 * (ymax1 - ymin1))
    ax1.set_ylabel("Przewodność [µS]")
    ax1.set_title(f"Analiza sygnału EDA — {wybrany_plik}", fontweight="bold")
    ax1.grid(True, linestyle=":", alpha=0.6)

    # Panel 2: Składowa fazowa SCR
    ax2.plot(df["czas_s"], scr_filt, color="#2ca02c", linewidth=1.6, label="Składowa fazowa SCR (po filtracji)")
    ax2.axhline(0, color="gray", linewidth=0.9, linestyle="--")
    ax2.fill_between(df["czas_s"], scr_filt, 0, where=(scr_filt > 0), color="#2ca02c", alpha=0.2)

    if not df_piki.empty:
        for _, r in df_piki.iterrows():
            idx_p = int(r["idx_szczytu"])
            ax2.scatter([r["czas_szczytu_s"]], [scr_filt[idx_p]], color="#d62728", zorder=5, s=40)
            ax2.annotate(
                f"+{r['amplituda_uS']:.2f} µS\n({r['czas_narastania_s']:.1f} s)",
                xy=(r["czas_szczytu_s"], scr_filt[idx_p]),
                xytext=(6, 8),
                textcoords="offset points",
                ha="left",
                fontsize=9,
                fontweight="bold",
                color="#1b5e20",
            )

    ymin2, ymax2 = ax2.get_ylim()
    ax2.set_ylim(ymin2, ymax2 + 0.22 * (ymax2 - ymin2))
    ax2.set_ylabel("Odpowiedź fazowa SCR [µS]")
    ax2.grid(True, linestyle=":", alpha=0.6)

    # Panel 3: Temperatura i wilgotność z DHT22 (dwie osie Y)
    if ma_dht and ax3 is not None:
        l1 = ax3.plot(df["czas_s"], df["temp_C"], color="#d62728", linewidth=1.6, label="Temperatura [°C]")
        ax3.set_ylabel("Temperatura [°C]", color="#d62728")
        ax3.tick_params(axis="y", labelcolor="#d62728")
        ax3.grid(True, linestyle=":", alpha=0.6)

        ax3_rh = ax3.twinx()
        l2 = ax3_rh.plot(df["czas_s"], df["wilgotnosc_proc"], color="#008080", linewidth=1.6, linestyle="--", label="Wilgotność [%]")
        ax3_rh.set_ylabel("Wilgotność [%]", color="#008080")
        ax3_rh.tick_params(axis="y", labelcolor="#008080")

        linie = l1 + l2
        etykiety = [l.get_label() for l in linie]
        ax3.legend(linie, etykiety, loc="upper right", fontsize=8.5)

    # Znaczniki bodźców na wszystkich panelach
    if not bodzce.empty:
        for i, (_, b) in enumerate(bodzce.iterrows()):
            etykieta = "Znacznik bodźca" if i == 0 else None
            ax1.axvline(b["czas_s"], color="#e377c2", linestyle="-.", linewidth=1.4, label=etykieta)
            ax2.axvline(b["czas_s"], color="#e377c2", linestyle="-.", linewidth=1.4)
            if ma_dht and ax3 is not None:
                ax3.axvline(b["czas_s"], color="#e377c2", linestyle="-.", linewidth=1.4)
            ax1.text(
                b["czas_s"] + 0.8,
                ax1.get_ylim()[1] - 0.03 * (ax1.get_ylim()[1] - ax1.get_ylim()[0]),
                f"B{int(b['znacznik'])}",
                color="#c2185b",
                fontweight="bold",
                va="top",
                fontsize=9.5,
            )

    ax1.legend(loc="upper right", fontsize=8.5)
    ax2.legend(loc="upper right", fontsize=8.5)
    (ax3 if ma_dht and ax3 is not None else ax2).set_xlabel("Czas [s]")

    plt.tight_layout()
    nazwa_png = wybrany_plik.replace(".csv", "_analiza.png")
    plt.savefig(nazwa_png, dpi=300, facecolor="white")
    print(f"\nZapisano wykres analityczny: {nazwa_png}")
    plt.show()


if __name__ == "__main__":
    main()