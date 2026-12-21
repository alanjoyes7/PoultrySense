#pragma once
#include <stdint.h>
#include <string.h>

// One entrance beam, one tray. A broken beam alone never identifies the bird.
class VisitScale {
  enum Phase { CLEAR, OCCUPIED, SETTLING, DISCARD } phase = CLEAR;
  uint32_t entered = 0, left = 0, lastSeen = 0, lastSample = 0, firstSample = 0;
  char uid[21] = {};
  unsigned hits = 0, count = 0;
  float low = 0, high = 0, sum = 0, before = 0;
  bool ready(uint32_t now) const {
    return count >= 8 && lastSample - firstSample >= 650 && now - lastSample <= 400;
  }
  void weigh(uint32_t now, float g) {
    if (!(g >= 0 && g <= 10000)) { count = 0; return; }
    if (!count || now - lastSample > 400 || g < high - 0.5f || g > low + 0.5f) {
      firstSample = now;
      high = low = g;
      sum = 0;
      count = 0;
    }
    if (g < low) low = g;
    if (g > high) high = g;
    if (count >= 16) { sum *= 0.5f; count /= 2; }
    sum += g;
    ++count;
    lastSample = now;
  }

 public:
  struct Meal { char tag[21]; float before, after; };
  bool idle() const { return phase == CLEAR; }
  void reset() { count = 0; phase = CLEAR; }

  // Call every loop, including when no RFID or load-cell sample is available.
  bool poll(uint32_t now, bool occupied, const char* tag, bool collision,
            bool sampled, float grams, Meal& result) {
    if (phase == DISCARD) {
      if (!occupied) reset();
      return false;
    }
    if (phase == CLEAR) {
      if (!occupied) {
        if (sampled) weigh(now, grams);
        return false;
      }
      if (!ready(now)) { phase = DISCARD; return false; }
      before = sum / count;
      count = hits = 0;
      entered = now;
      phase = OCCUPIED;
    }
    if (phase == OCCUPIED) {
      if (collision || now - entered > 900000 || (hits && now - lastSeen > 1500)) {
        phase = DISCARD;
        return false;
      }
      if (occupied) {
        if (!hits && now - entered > 1500) { phase = DISCARD; return false; }
        if (tag && *tag) {
          if (strlen(tag) >= sizeof uid || (hits && strcmp(uid, tag))) {
            phase = DISCARD;
            return false;
          }
          if (!hits || now - lastSeen >= 100) {
            strcpy(uid, tag);
            ++hits;
            lastSeen = now;
          }
        }
        return false;
      }
      if (hits < 2 || now - entered < 500) { reset(); return false; }
      left = now;
      phase = SETTLING;
    }
    if (occupied) { phase = DISCARD; return false; }
    if (now - left > 12000) { reset(); return false; }
    if (now - left < 1000) return false;
    if (sampled) weigh(now, grams);
    if (!ready(now)) return false;
    float after = sum / count;
    reset();
    // Ignore sub-gram differences below the prototype's reporting threshold.
    if (before - after < 1 || before - after > 100) return false;
    strcpy(result.tag, uid);
    result.before = before;
    result.after = after;
    return true;
  }
};
