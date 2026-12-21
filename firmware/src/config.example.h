#pragma once
#define WIFI_NAME "replace"
#define WIFI_PASS "replace"
#define BASE_URL "https://farm.example.org"
#define DEVICE_TOKEN "replace"
#define ROOT_CA R"PEM(replace with server root CA PEM)PEM"
#define ENABLE_FEEDER 0
#define ENABLE_GAS 0
// Opt in only with an isolated, calibrated feed tray and active-low GPIO25 beam.
#ifndef ENABLE_INTAKE
#define ENABLE_INTAKE 0
#endif
#ifndef COUNTS_PER_KG
#define COUNTS_PER_KG 0.0f
#endif
#define EMPTY_COUNTS 0L
#define UTC_OFFSET 19800
#define FEED_HOUR 8
#define CLOSED_ANGLE 5
#define OPEN_ANGLE 50
#define OPEN_MS 450
