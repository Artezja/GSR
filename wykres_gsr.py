import glob
import os
import pandas as pd
import matplotlib.pyplot as plt

# 1. Automatyczne wyszukanie najnowszego pliku CSV zawierającego dane (pomija puste pliki)
pliki = sorted(glob.glob("pomiar_gsr_*.csv"), key=os.path.getmtime, reverse=True)
wybrany_plik = next((p for p in pliki if os.path.getsize(p) > 150), None)

if not wybrany_plik:
    raise FileNotFoundError("Brak pliku pomiar_gsr_*.csv z zapisanymi próbkami. Najpierw nagraj pomiar.")

print(f"Wczytywanie danych z: {wybrany_plik}")

# 2. Wczytanie danych (separator ';' ustawiony w rejestratorze)
df = pd.read_csv(wybrany_plik, sep=";")

# Przeliczenie czasu z milisekund ESP32 na sekundy od startu nagrania
df["czas_s"] = (df["czas_esp_ms"] - df["czas_esp_ms"].iloc[0]) / 1000.0

# 3. Rysowanie dwóch zsynchronizowanych wykresów na białym tle
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 6.5), sharex=True, dpi=120)
fig.patch.set_facecolor("white")

# Górny wykres: całkowita przewodność skóry (G) oraz wolnozmienna baza (SCL)
ax1.plot(df["czas_s"], df["przewodnosc_uS"], color="#1f77b4", linewidth=1.6, label="Przewodność całkowita G [µS]")
ax1.plot(df["czas_s"], df["scl_uS"], color="#ff7f0e", linewidth=1.4, linestyle="--", label="Składowa toniczna (SCL)")
ax1.set_ylabel("Przewodność [µS]")
ax1.set_title(f"Aktywność elektrodermalna skóry (EDA) — {wybrany_plik}", fontweight="bold")
ax1.legend(loc="upper right")
ax1.grid(True, linestyle=":", alpha=0.6)

# Dolny wykres: szybkie piki reakcji emocjonalnej / poznawczej (SCR)
ax2.plot(df["czas_s"], df["scr_uS"], color="#2ca02c", linewidth=1.4, label="Odpowiedź fazowa (SCR = G - SCL)")
ax2.axhline(0, color="gray", linewidth=0.9, linestyle="--")
ax2.fill_between(df["czas_s"], df["scr_uS"], 0, where=(df["scr_uS"] > 0), color="#2ca02c", alpha=0.2)
ax2.set_xlabel("Czas [s]")
ax2.set_ylabel("Zmiana fazowa SCR [µS]")
ax2.legend(loc="upper right")
ax2.grid(True, linestyle=":", alpha=0.6)

plt.tight_layout()

# Zapis wykresu do pliku PNG (300 DPI) i otwarcie podglądu
nazwa_png = wybrany_plik.replace(".csv", ".png")
plt.savefig(nazwa_png, dpi=300, facecolor="white")
print(f"Zapisano wykres: {nazwa_png}")
plt.show()
