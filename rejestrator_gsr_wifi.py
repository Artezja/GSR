import csv
import msvcrt
import socket
from datetime import datetime

# --- KONFIGURACJA ---
UDP_IP = "0.0.0.0"   # Nasłuch na wszystkich interfejsach sieciowych laptopa
UDP_PORT = 5005      # Musi być identyczny jak UDP_PORT w kodzie ESP32
RAW_CAL = 2449.0     # Twój punkt bazowy przy otwartym obwodzie
ALPHA_SCL = 0.01     # Wstępny podgląd SCL na żywo


def przelicz_na_przewodnosc(gsr_raw: float, raw_cal: float = RAW_CAL) -> tuple[float, float]:
    adc_10 = gsr_raw * (512.0 / raw_cal)
    if adc_10 >= 511.5:
        return float("inf"), 0.0
    opor_ohm = ((1024.0 + 2.0 * adc_10) * 10000.0) / (512.0 - adc_10)
    przewodnosc_us = (1.0 / opor_ohm) * 1e6
    return opor_ohm, przewodnosc_us


def main():
    nazwa_pliku = f"pomiar_gsr_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((UDP_IP, UDP_PORT))
    sock.settimeout(0.05)  # 50 ms timeout, aby klawiatura reagowała natychmiast

    scl_us = None
    licznik_probek = 0
    oczekujacy_znacznik = 0
    licznik_bodzcow = 0
    adres_esp = None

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

        print(f"Nasłuchiwanie UDP na porcie {UDP_PORT} -> {nazwa_pliku}")
        print("Oczekiwanie na pakiety z ESP32...")
        print("Sterowanie: [SPACJA] lub [1-9] = znacznik bodźca | [Q] / [Ctrl+C] = koniec\n")

        try:
            while True:
                # Nieblokujący odczyt klawiatury w Windows
                if msvcrt.kbhit():
                    klawisz = msvcrt.getch()
                    if klawisz in (b"\x03", b"\x1b", b"q", b"Q"):
                        raise KeyboardInterrupt
                    elif klawisz == b" ":
                        oczekujacy_znacznik = 1
                        licznik_bodzcow += 1
                        print(f"\n>>> [BODZIEC #{licznik_bodzcow}] Zapisano znacznik '1' <<<")
                    elif b"1" <= klawisz <= b"9":
                        oczekujacy_znacznik = int(klawisz.decode("ascii"))
                        licznik_bodzcow += 1
                        print(f"\n>>> [BODZIEC #{licznik_bodzcow}] Zapisano znacznik '{oczekujacy_znacznik}' <<<")

                try:
                    dane, addr = sock.recvfrom(256)
                except socket.timeout:
                    continue

                if adres_esp is None:
                    adres_esp = addr[0]
                    print(f"Odebrano pierwszy pakiet z ESP32 ({adres_esp})! Zapis aktywny.\n")

                linia = dane.decode("utf-8", errors="ignore").strip()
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

                oczekujacy_znacznik = 0
                licznik_probek += 1

                if licznik_probek % 10 == 0:
                    plik_csv.flush()
                    print(
                        f"[{czas_pc}] Raw: {gsr_raw:6.1f} | "
                        f"G: {przewodnosc_us:6.3f} uS (SCR: {scr_us:+6.3f}) | "
                        f"T: {temp_c} C, RH: {wilgotnosc}% | Bodźce: {licznik_bodzcow}"
                    )

        except KeyboardInterrupt:
            print(f"\nZatrzymano pomiar. Zapisano {licznik_probek} próbek i {licznik_bodzcow} znaczników w: {nazwa_pliku}")
        finally:
            sock.close()


if __name__ == "__main__":
    main()