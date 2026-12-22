#pragma once
// USB commissioning for the isolated weighing station. Never print credentials.
static_assert(ENABLE_INTAKE && !ENABLE_FEEDER && !ENABLE_GAS, "Passive station only");
struct Tare {
  uint32_t build;
  int32_t empty;
  float factor;
};
long emptyCounts = 0;
float countsPerKg = 0;
bool stationArmed = false;
bool nvsOK = false;

bool validTare(const Tare &t) {
  return t.build == STATION_BUILD && labs(t.empty) < 8388607L &&
         isfinite(t.factor) && fabs(t.factor) >= 1000.0f && fabs(t.factor) < 1e10f;
}

void applyTare(const Tare &t) {
  emptyCounts = t.empty;
  countsPerKg = t.factor;
  station.reset();
  stationArmed = true;
}

void loadStation() {
  nvsOK = prefs.begin("ps-scale", false);
  Tare t = {};
  if (nvsOK && prefs.getBytesLength("tare") == sizeof(t) &&
      prefs.getBytes("tare", &t, sizeof(t)) == sizeof(t) && validTare(t)) {
    applyTare(t);
  }
  Serial.println(stationArmed ? "PS RUNNING" : "PS SETUP REQUIRED");
}

void sampleTray() {
  long lo = 8388607, hi = -8388608;
  int64_t sum = 0;
  for (int i = 0; i < 22; i++) {
    if (digitalRead(25) == LOW || !scale.wait_ready_timeout(1200)) {
      Serial.println("PS ERROR clear beam and check HX711");
      return;
    }
    long raw = scale.read();
    if (raw >= 8388607 || raw <= -8388608 || digitalRead(25) == LOW) {
      Serial.println("PS ERROR scale saturated or obstructed");
      return;
    }
    if (i < 2) continue;
    lo = min(lo, raw);
    hi = max(hi, raw);
    sum += raw;
  }
  Serial.printf("PS RAW %ld %ld\n", (long)(sum / 20), hi - lo);
}

void stationCommand(const String &cmd) {
  if (cmd == "PS STATUS") {
    byte version = reader.PCD_ReadRegister(MFRC522::VersionReg);
    Serial.printf("PS STATUS armed=%d beam=%d reader=%d wifi=%d clock=%d storage=%d\n",
        stationArmed, digitalRead(25) == LOW, version != 0 && version != 255,
        WiFi.status() == WL_CONNECTED, time(nullptr) >= 1700000000, nvsOK);
    return;
  }
  if (cmd == "PS HOLD") {
    stationArmed = false;
    station.reset();
    if (!nvsOK || (prefs.isKey("tare") && !prefs.remove("tare"))) {
      Serial.println("PS ERROR storage");
      return;
    }
    Serial.println("PS HOLD");
    return;
  }
  if (stationArmed) { Serial.println("PS ERROR pause for calibration first"); return; }
  if (cmd == "PS RAW") { sampleTray(); return; }
  if (cmd == "PS TAG") {
    byte answer[2], length = 2;
    if (reader.PICC_WakeupA(answer, &length) == MFRC522::STATUS_OK &&
        reader.PICC_ReadCardSerial()) {
      Serial.println("PS TAG " + readUID());
    } else Serial.println("PS ERROR present one compatible tag");
    return;
  }
  if (cmd == "PS PROBE") {
    // No valid reading is submitted. The authenticated FastAPI endpoint rejects {}.
    int code = sendPacket("/api/readings", "{}");
    Serial.printf("PS PROBE %d\n", code);
    return;
  }
  if (cmd.startsWith("PS ARM ")) {
    long offset;
    float factor;
    char extra;
    if (sscanf(cmd.c_str()+7,"%ld %f %c",&offset,&factor,&extra) == 2) {
      Tare t = {STATION_BUILD, (int32_t)offset, factor};
      if (nvsOK && validTare(t) && digitalRead(25) == HIGH &&
          prefs.putBytes("tare",&t,sizeof(t)) == sizeof(t)) {
        applyTare(t);
        Serial.println("PS ARMED");
        return;
      }
    }
    Serial.println("PS ERROR invalid calibration, blocked beam or storage failure");
    return;
  }
  Serial.println("PS ERROR unknown command");
}

void stationConsole() {
  static String line;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      if (line.startsWith("PS ")) stationCommand(line);
      line = "";
    } else if (c != '\r' && line.length() < 80) line += c;
  }
}
