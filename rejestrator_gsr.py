import csv
import msvcrt
import time
from datetime import datetime
import serial

# --- KONFIGURACJA ---
PORT = "COM4"      # Port szeregowy, do którego podłączony jest ESP32 
BAUDRATE = 115200
RAW_CAL = 2449.0   # Wartość kalibracyjna ADC (dla 10-bitowego przetwornika ADC w ESP32)
ALPHA_SCL = 0.01   # Stała wygładzania dla SCL (0 < ALPHA_SCL < 1). Im mniejsza wartość, tym wolniejsze wygładzanie.


def przelicz_na_przewodnosc(gsr_raw: float, raw_cal: float = RAW_CAL) -> tuple[float, float]:
    adc_10 = gsr_raw * (512.0 / raw_cal)
    if adc_10 >= 511.5:
        return float("inf"), 0.0
    opor_ohm = ((1024.0 + 2.0 * adc_10) * 10000.0) / (512.0 - adc_10)
    przewodnosc_us = (1.0 / opor_ohm) * 1e6
    return opor_ohm, przewodnosc_us


def main():
    nazwa_pliku = f"pomiar_gsr_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    print(f"Łączenie z {PORT} ({BAUDRATE} baud)...")

    ser = serial.Serial(PORT, BAUDRATE, timeout=1)
    time.sleep(2.0)
    ser.reset_input_buffer()

    scl_us = None
    licznik_probek = 0
    oczekujacy_znacznik = 0
    licznik_bodzcow = 0

    with open(nazwa_pliku, mode="w", newline="", encoding="utf-8") as plik_csv:
        writer = csv.writer(plik_csv, delimiter=";")
        writer.writerow([
            "czas_pc",
            "czas_esp_ms",
            "gsr_raw",
            "gsr_napiecie_V",
            "opor_ohm",
            "przewodnosc_uS",
            "scl_uS",
            "scr_uS",
            "temp_C",
            "wilgotnosc_proc",
            "znacznik",
        ])

        print(f"Zapis rozpoczęty -> {nazwa_pliku}")
        print("Sterowanie: [1] (lub [SPACJA]) = kolejny bodziec B1, B2, B3... | [Q] / [Ctrl+C] = koniec\n")

        try:
            while True:
                # Nieblokujący odczyt klawiatury w Windows
                if msvcrt.kbhit():
                    klawisz = msvcrt.getch()
                    if klawisz in (b"\x00", b"\xe0"):
                        msvcrt.getch()  # Ignoruj drugi bajt klawiszy specjalnych (np. strzałek)
                        continue
                    if klawisz in (b"\x03", b"\x1b", b"q", b"Q"):
                        raise KeyboardInterrupt
                    elif klawisz in (b"1", b" "):
                        licznik_bodzcow += 1
                        oczekujacy_znacznik = licznik_bodzcow
                        print(f"\n>>> [BODZIEC B{oczekujacy_znacznik}] Zapisano znacznik '{oczekujacy_znacznik}' <<<")

                linia = ser.readline().decode("utf-8", errors="ignore").strip()
                if not linia or linia.startswith("czas_ms"):
                    continue

                pola = linia.split(",")
                if len(pola) != 5:
                    continue

                try:
                    czas_esp_ms = int(pola[0])
                    gsr_raw = float(pola[1])
                    napiecie_v = float(pola[2])
                    temp_c = pola[3]
                    wilgotnosc = pola[4]
                except ValueError:
                    continue

                opor_ohm, przewodnosc_us = przelicz_na_przewodnosc(gsr_raw)

                if scl_us is None:
                    scl_us = przewodnosc_us
                else:
                    scl_us = (1.0 - ALPHA_SCL) * scl_us + ALPHA_SCL * przewodnosc_us
                scr_us = przewodnosc_us - scl_us

                czas_pc = datetime.now().strftime("%H:%M:%S.%f")[:-3]
                opor_str = "inf" if opor_ohm == float("inf") else f"{opor_ohm:.1f}"

                writer.writerow([
                    czas_pc,
                    czas_esp_ms,
                    f"{gsr_raw:.1f}",
                    f"{napiecie_v:.4f}",
                    opor_str,
                    f"{przewodnosc_us:.4f}",
                    f"{scl_us:.4f}",
                    f"{scr_us:.4f}",
                    temp_c,
                    wilgotnosc,
                    oczekujacy_znacznik,
                ])

                # Reset znacznika po przypisaniu do bieżącej próbki
                oczekujacy_znacznik = 0
                licznik_probek += 1

                if licznik_probek % 10 == 0:
                    plik_csv.flush()
                    print(
                        f"[{czas_pc}] G: {przewodnosc_us:6.3f} uS (SCR: {scr_us:+6.3f}) | "
                        f"T: {temp_c} C, RH: {wilgotnosc}% | "
                        f"Zapisano: {licznik_bodzcow} (następny: B{licznik_bodzcow + 1})"
                    )

        except KeyboardInterrupt:
            print(f"\nZatrzymano pomiar. Zapisano {licznik_probek} próbek i {licznik_bodzcow} znaczników (B1..B{licznik_bodzcow}) w: {nazwa_pliku}")
        finally:
            ser.close()


if __name__ == "__main__":
    main()
