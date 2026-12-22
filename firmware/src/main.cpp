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

int sendPacket(const char* path, String body) {
  if (WiFi.status() != WL_CONNECTED || time(nullptr) < 1700000000) {
    Serial.println("Offline: packet skipped");
    return -1;
  }
  WiFiClientSecure tls;
  tls.setCACert(ROOT_CA);
  HTTPClient http;
  if (!http.begin(tls, String(BASE_URL) + path)) return -1;
  http.setTimeout(3500);
  http.addHeader("Authorization", "Bearer " DEVICE_TOKEN);
  http.addHeader("Content-Type", "application/json");
  int code = http.POST(body);
  Serial.printf("%s HTTP %d\n", path, code);
  http.end();
  return code;
}

String readUID() {
  String tag;
  for (byte i=0; i<reader.uid.size; i++) {
    char hex[3];
    snprintf(hex, sizeof hex, "%02X", reader.uid.uidByte[i]);
    tag += hex;
  }
  reader.PICC_HaltA();
  return tag;
}

#if ENABLE_INTAKE
#include "intake.h"
static_assert(!ENABLE_FEEDER, "Do not refill a tray while weighing visits");
VisitScale station;
#if GUIDED_STATION
#include "station_setup.h"
#else
static_assert(COUNTS_PER_KG != 0.0f, "Calibrate the tray first");
constexpr long emptyCounts = EMPTY_COUNTS;
constexpr float countsPerKg = COUNTS_PER_KG;
#endif
uint32_t lastRFID = 0;
void weighVisit() {
  bool occupied = digitalRead(25) == LOW;
  bool collision = false;
  String tag;
  if (occupied && millis() - lastRFID >= 120) {
    lastRFID = millis();
    byte answer[2], length = 2;
    auto status = reader.PICC_WakeupA(answer, &length);
    collision = status == MFRC522::STATUS_COLLISION;
    if (status == MFRC522::STATUS_OK && reader.PICC_ReadCardSerial()) {
      tag = readUID();
      Serial.println("Tag: " + tag);
    }
  }
  bool sample = !occupied && scale.is_ready();
  float grams = sample ? (scale.read() - emptyCounts) * 1000.0f / countsPerKg : 0;
  VisitScale::Meal m;
  if (!station.poll(millis(), occupied, tag.c_str(), collision, sample, grams, m)) return;
  String body = packet() + ",\"tag\":\"" + m.tag + "\",\"before_g\":" + String(m.before,2)
    + ",\"after_g\":" + String(m.after,2) + ",\"spill_g\":0,\"confirmed_single_stable\":true}";
  // The spill catcher must be part of the weighed tray. Never replay as a new visit.
  int code = sendPacket("/api/device/intake", body);
  if (code < 0 || code >= 500) code = sendPacket("/api/device/intake", body);
  if (code != 200) Serial.println("Weighing not confirmed. Check connection and tag.");
  station.reset();
}
#endif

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
#if ENABLE_INTAKE
  pinMode(25, INPUT_PULLUP);
#endif
#if ENABLE_FEEDER
  storageOK = prefs.begin("feeder", false);
  gate.attach(26);
  gate.write(CLOSED_ANGLE);
#endif
  dht.begin();
  scale.begin(16, 17);
  SPI.begin();
  reader.PCD_Init();
#if GUIDED_STATION
  loadStation();
#endif
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_NAME, WIFI_PASS);
  configTime(UTC_OFFSET, 0, "pool.ntp.org", "time.google.com");
}

void loop() {
#if GUIDED_STATION
  stationConsole();
  if (!stationArmed) { delay(20); return; }
#endif
  checkFeeder();
#if ENABLE_INTAKE
  weighVisit();
  if (!station.idle()) { delay(20); return; }
#else
  if (reader.PICC_IsNewCardPresent() && reader.PICC_ReadCardSerial()) {
    String tag = readUID();
    Serial.println("Tag: "+tag);
    sendPacket("/api/events",packet()+",\"kind\":\"visit\",\"tag\":\""+tag+"\"}");
  }
#endif
  if (millis()-lastSample >= 60000 || (!lastSample && millis()>4000)) {
#if ENABLE_INTAKE
    station.reset();  // Never carry pre-visit weights across a blocking HTTP call.
#endif
    lastSample = millis();
    float t = dht.readTemperature(), h = dht.readHumidity();
#if GUIDED_STATION
    if (isnan(t) && isnan(h)) { delay(35); return; }
#endif
    String kg = "null", gas = "null";
#if !ENABLE_INTAKE
    if (scale.is_ready()) {
      long raw = scale.read();
      Serial.printf("Scale counts: %ld\n",raw);
      if (COUNTS_PER_KG != 0.0f) {
        float weight = (raw-EMPTY_COUNTS)/COUNTS_PER_KG;
        if (weight >= -0.05 && weight <= 10000) kg = String(max(weight,0.0f),3);
      }
    }
#endif
#if ENABLE_GAS
    gas = String(analogRead(34));
#endif
    String body = packet()+",\"temp\":"+(isnan(t)?String("null"):String(t))+
      ",\"humidity\":"+(isnan(h)?String("null"):String(h))+",\"feed\":"+kg+",\"gas\":"+gas+"}";
    sendPacket("/api/readings",body);
  }
  delay(35);
}
