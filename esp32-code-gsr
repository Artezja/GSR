#include <Wire.h>
#include <Adafruit_ADS1X15.h>
#include "BluetoothSerial.h"
#include <DHT.h>

#define DHTPIN 15
#define DHTTYPE DHT22

Adafruit_ADS1115 ads;
BluetoothSerial SerialBT;
DHT dht(DHTPIN, DHTTYPE);

const unsigned long GSR_INTERVAL_MS = 50;   // 20 Hz dla GSR
const unsigned long DHT_INTERVAL_MS = 2000; // 0,5 Hz dla DHT22

unsigned long lastGsrTime = 0;
unsigned long lastDhtTime = 0;

float currentTemp = NAN;
float currentHum  = NAN;

void setup() {
  Serial.begin(115200);
  Wire.begin(21, 22); // SDA = GPIO 21, SCL = GPIO 22

  if (!ads.begin(0x48)) {
    Serial.println("BLAD: Nie wykryto ADS1115 na adresie 0x48!");
    while (1) {
      delay(500);
    }
  }

  ads.setGain(GAIN_ONE); // Zakres +/- 4.096 V
  ads.setDataRate(RATE_ADS1115_128SPS);

  SerialBT.begin("EDA_Monitor_ESP32");
  Serial.println("ADS1115 + Bluetooth gotowe!");

  dht.begin();
}

void loop() {
  unsigned long now = millis();

  if (now - lastDhtTime >= DHT_INTERVAL_MS) {
    lastDhtTime = now;
    currentTemp = dht.readTemperature();
    currentHum  = dht.readHumidity();
  }

  if (now - lastGsrTime >= GSR_INTERVAL_MS) {
    lastGsrTime = now;

    long sum = 0;
    for (int i = 0; i < 4; i++) {
      sum += ads.readADC_SingleEnded(0); // Kanal A0
    }
    float rawAvg  = sum / 4.0;
    float voltage = (rawAvg * 4.096) / 32767.0;

    if (SerialBT.hasClient()) {
      SerialBT.print(now);
      SerialBT.print(",");
      SerialBT.print(rawAvg, 1);
      SerialBT.print(",");
      SerialBT.print(voltage, 4);
      SerialBT.print(",");
      SerialBT.print(currentTemp, 1);
      SerialBT.print(",");
      SerialBT.println(currentHum, 1);
    }
  }
}
