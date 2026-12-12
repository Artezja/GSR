# System akwizycji i analizy aktywności elektrodermalnej (EDA / GSR)

Przenośny układ pomiarowy oparty na mikrokontrolerze **ESP32-WROOM-32D** oraz 16-bitowym przetworniku analogowo-cyfrowym **ADS1115**, przeznaczony do rejestracji przewodności skóry (**GSR / EDA**) w czasie rzeczywistym z jednoczesną kontrolą temperatury i wilgotności otoczenia (**DHT22**). Dane przesyłane są bezprzewodowo przez **Bluetooth Serial** (lub Wi-Fi) do aplikacji w Pythonie umożliwiającej znakowanie bodźców, dekompozycję sygnału na składową toniczną (**SCL**) i fazową (**SCR**) oraz automatyczną analizę statystyczną etapów eksperymentu.
---

## Architektura sprzętowa i połączenia

Podczas pomiarów na człowieku układ zasilany jest wyłącznie z **powerbanka / baterii** (izolacja galwaniczna od sieci energetycznej oraz eliminacja zakłóceń $50\ \text{Hz}$).

| Moduł | Pin modułu | Pin ESP32 / magistrala | Funkcja |
| :--- | :--- | :--- | :--- |
| **ADS1115** *(16-bit ADC)* | `VDD` | `3V3` | Zasilanie układu ($3{,}3\ \text{V}$) |
| **ADS1115** | `GND` | `GND` | Masa wspólna układu |
| **ADS1115** | `SCL` | `GPIO 22` | Linia zegarowa I2C |
| **ADS1115** | `SDA` | `GPIO 21` | Linia danych I2C |
| **ADS1115** | `ADDR` | `GND` | Ustawienie adresu I2C na `0x48` |
| **ADS1115** | `A0` | `SIG` *(Grove GSR)* | Wejście analogowe sygnału GSR ($\pm 4{,}096\ \text{V}$) |
| **Grove GSR v1.2** | `VCC` / `GND` | `3V3` / `GND` | Zasilanie wzmacniacza pomiarowego |
| **DHT22** | `DATA` | `GPIO 15` | Cyfrowy odczyt temperatury i wilgotności ($0{,}5\ \text{Hz}$) |
| **DHT22** | `VCC` / `GND` | `3V3` / `GND` | Zasilanie czujnika mikroklimatu |

---

## Struktura repozytorium

* **`esp32-code-gsr.ino`** — oprogramowanie mikrokontrolera ESP32: odczyt kanału `A0` z ADS1115 (uśrednianie 4 próbek przy częstotliwości próbkowania $20\ \text{Hz}$), odczyt DHT22 co $2\ \text{s}$ oraz strumieniowanie ramek CSV przez Bluetooth (`EDA_Monitor_ESP32`).
* **`rejestrator_gsr.py`** — rejestrator po stronie PC odbierający dane z portu szeregowego Bluetooth, przeliczający wartość surową ADC na opór i przewodność skóry w czasie rzeczywistym, umożliwiający dodawanie znaczników bodźców (`B1`, `B2`, ...) i zapisujący sesję do pliku `pomiar_gsr_RRRRMMDD_GGMMSS.csv`.
* **`rejestrator_gsr_wifi.py`** — alternatywny skrypt akwizycji danych wykorzystujący transmisję po sieci Wi-Fi.
* **`analiza_eda.py`** — skrypt do przetwarzania sygnału offline: filtracja cyfrowa, rozdział składowych SCL i SCR, detekcja odpowiedzi fazowych, generowanie 3-panelowego wykresu (`*_analiza.jpg`) oraz zapis tabeli statystyk dla poszczególnych przedziałów czasowych (`*_raport.txt`).

---

## Metodyka przetwarzania sygnału

### 1. Kalibracja i wyznaczanie przewodności skóry ($G$)
Przed rozpoczęciem pomiaru wyznaczana jest wartość bazowa otwartego obwodu $\text{RAW}_{\text{CAL}}$ przy zdjętych elektrodach. Opór elektryczny skóry $R_{\text{skóry}}$ oraz przewodność $G$ obliczane są ze zależności dzielnika napięcia modułu Grove GSR:

$$R_{\text{skóry}} = \frac{(2 \cdot \text{RAW}_{\text{CAL}} + \text{Raw}) \cdot 10\,000}{\text{RAW}_{\text{CAL}} - \text{Raw}} \quad [\Omega]$$

$$G = \frac{10^6}{R_{\text{skóry}}} \quad [\mu\text{S}]$$

### 2. Filtracja i dekompozycja EDA
Przetwarzanie sygnału w skrypcie `analiza_eda.py` przebiega w czterech etapach:
1. **Usunięcie szumu wysokoczęstotliwościowego:** zerofazowy filtr dolnoprzepustowy Butterwortha 3. rzędu (`scipy.signal.filtfilt`) o częstotliwości odcięcia $f_c = 1{,}0\ \text{Hz}$.
2. **Ekstrakcja składowej tonicznej (SCL — *Skin Conductance Level*):** filtr dolnoprzepustowy Butterwortha 3. rzędu o częstotliwości odcięcia $f_c = 0{,}05\ \text{Hz}$, odzwierciedlający powolne zmiany poziomu pobudzenia bazowego.
3. **Wydzielenie składowej fazowej (SCR — *Skin Conductance Response*):**

   $$\text{SCR}(t) = G_{\text{filt}}(t) - \text{SCL}(t)$$

4. **Detekcja odpowiedzi fazowych (ER-SCR):** wyszukiwanie lokalnych maksimów spełniających kryteria fizjologiczne: minimalna amplituda od początku wzrostu (*onset*) do szczytu $\ge 0{,}35\ \mu\text{S}$, czas narastania $0{,}3\text{–}8{,}0\ \text{s}$ oraz minimalny odstęp między kolejnymi szczytami $1{,}5\ \text{s}$.

---

## Uruchomienie krok po kroku

### 1. Konfiguracja ESP32 (Arduino IDE)
1. Zainstaluj w Menedżerze Bibliotek Arduino IDE: **`Adafruit ADS1X15`** oraz **`DHT sensor library`**.
2. Wgraj szkic **`esp32-code-gsr.ino`** na płytkę ESP32, odłącz przewód USB i podłącz zasilanie bateryjne (powerbank).
3. Sparuj urządzenie **`EDA_Monitor_ESP32`** w ustawieniach Bluetooth systemu Windows i sprawdź numer wychodzącego portu `COM`.

### 2. Instalacja zależności w Pythonie
```bash
pip install pyserial numpy pandas matplotlib scipy
