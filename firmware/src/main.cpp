#include <Arduino.h>
#include <DHT.h>
#include <HX711.h>
#include <SPI.h>
#include <MFRC522.h>
#include <ESP32Servo.h>
#include <Preferences.h>
#include <HTTPClient.h>
#include <WiFiClientSecure.h>
#include <WiFi.h>
#if __has_include("farm_config.h")
#include "farm_config.h"
#else
#include "config.example.h"
#endif

DHT dht(27, DHT22);
HX711 scale;
MFRC522 reader(5, 22);
Preferences prefs;
Servo gate;
bool storageOK = false;
uint32_t lastSample = 0;
bool buttonArmed = false;
static_assert(OPEN_MS > 0 && OPEN_MS <= 1500, "Check gate opening duration");

String packet() {
  char id[33];
  snprintf(id, sizeof id, "%08x%08x%08x%08x", esp_random(), esp_random(), esp_random(), esp_random());
  return String("{\"id\":\"") + id + "\"";
}

void sendPacket(const char* path, String body) {
  if (WiFi.status() != WL_CONNECTED || time(nullptr) < 1700000000) {
    Serial.println("Offline: packet skipped");
    return;
  }
  WiFiClientSecure tls;
  tls.setCACert(ROOT_CA);
  HTTPClient http;
  if (!http.begin(tls, String(BASE_URL) + path)) return;
  http.setTimeout(3500);
  http.addHeader("Authorization", "Bearer " DEVICE_TOKEN);
  http.addHeader("Content-Type", "application/json");
  int code = http.POST(body);
  Serial.printf("%s HTTP %d\n", path, code);
  http.end();
}

void checkFeeder() {
#if ENABLE_FEEDER
  bool pressed = digitalRead(32) == LOW;
  bool manual = pressed && buttonArmed;
  buttonArmed = !pressed;
  time_t now = time(nullptr);
  if (!storageOK || now < 1700000000) return;
  tm local;
  localtime_r(&now, &local);
  uint32_t last = prefs.getUInt("last", 0);
  bool due = local.tm_hour == FEED_HOUR && local.tm_min < 5;
  if ((!manual && !due) || now < last + 3600UL) return;
  if (prefs.putUInt("last", (uint32_t)now) != sizeof(uint32_t)) return;
  gate.write(OPEN_ANGLE);
  delay(OPEN_MS);
  gate.write(CLOSED_ANGLE);
  delay(500);
  sendPacket("/api/events", packet()+",\"kind\":\"cycle\"}");
#endif
}

void setup() {
  Serial.begin(115200);
  pinMode(32, INPUT_PULLUP);
#if ENABLE_FEEDER
  storageOK = prefs.begin("feeder", false);
  gate.attach(26);
  gate.write(CLOSED_ANGLE);
#endif
  dht.begin();
  scale.begin(16, 17);
  SPI.begin();
  reader.PCD_Init();
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_NAME, WIFI_PASS);
  configTime(UTC_OFFSET, 0, "pool.ntp.org", "time.google.com");
}

void loop() {
  checkFeeder();
  if (reader.PICC_IsNewCardPresent() && reader.PICC_ReadCardSerial()) {
    String tag;
    for (byte i=0; i<reader.uid.size; i++) {
      char hex[3];
      snprintf(hex, sizeof hex, "%02X", reader.uid.uidByte[i]);
      tag += hex;
    }
    reader.PICC_HaltA();
    Serial.println("Tag: "+tag);
    sendPacket("/api/events",packet()+",\"kind\":\"visit\",\"tag\":\""+tag+"\"}");
  }
  if (millis()-lastSample >= 60000 || (!lastSample && millis()>4000)) {
    lastSample = millis();
    float t = dht.readTemperature(), h = dht.readHumidity();
    String kg = "null", gas = "null";
    if (scale.is_ready()) {
      long raw = scale.read();
      Serial.printf("Scale counts: %ld\n",raw);
      if (COUNTS_PER_KG != 0.0f) {
        float weight = (raw-EMPTY_COUNTS)/COUNTS_PER_KG;
        if (weight >= -0.05 && weight <= 10000) kg = String(max(weight,0.0f),3);
      }
    }
#if ENABLE_GAS
    gas = String(analogRead(34));
#endif
    String body = packet()+",\"temp\":"+(isnan(t)?String("null"):String(t))+
      ",\"humidity\":"+(isnan(h)?String("null"):String(h))+",\"feed\":"+kg+",\"gas\":"+gas+"}";
    sendPacket("/api/readings",body);
  }
  delay(35);
}
