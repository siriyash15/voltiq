/*
 * VoltIQ Reference ESP32 EVSE Telemetry Firmware (Arduino / ESP32)
 * Optional hardware reference matching backend POST /api/v1/telemetry/ingest.
 * Never store plaintext secrets in source control; provision via NVS / serial setup.
 */

#include <WiFi.h>
#include <HTTPClient.h>

const char* WIFI_SSID = "YOUR_CORP_WIFI_SSID";
const char* WIFI_PASS = "YOUR_CORP_WIFI_PASSWORD";

const char* API_URL = "http://YOUR_API_HOST:8000/api/v1/telemetry/ingest";
const char* ORG_ID = "org_xxx";
const char* STATION_ID = "ST-01";
const char* DEVICE_ID = "ST-01";
const char* DEVICE_KEY = "vqdev_xxx";

unsigned long sequenceId = 1;
float cumulativeEnergyKwh = 0.0f;

void setup() {
  Serial.begin(115200);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println("\nWiFi connected.");
}

void loop() {
  if (WiFi.status() == WL_CONNECTED) {
    HTTPClient http;
    http.begin(API_URL);
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-Org-Id", ORG_ID);
    http.addHeader("X-Device-Id", DEVICE_ID);
    http.addHeader("X-Device-Key", DEVICE_KEY);

    float voltageV = 230.2f;
    float currentA = 32.0f;
    float powerKw = (voltageV * currentA) / 1000.0f;
    cumulativeEnergyKwh += powerKw * (5.0f / 3600.0f);

    String payload = "{";
    payload += "\"stationId\":\"" + String(STATION_ID) + "\",";
    payload += "\"sequenceId\":" + String(sequenceId++) + ",";
    payload += "\"voltageV\":" + String(voltageV, 2) + ",";
    payload += "\"currentA\":" + String(currentA, 2) + ",";
    payload += "\"powerKw\":" + String(powerKw, 3) + ",";
    payload += "\"energyKwh\":" + String(cumulativeEnergyKwh, 4) + ",";
    payload += "\"status\":\"CHARGING\",";
    payload += "\"vehicleConnected\":true,";
    payload += "\"timestamp\":\"2026-12-11T12:00:00Z\",";
    payload += "\"source\":\"real\"";
    payload += "}";

    int status = http.POST(payload);
    Serial.printf("POST telemetry -> HTTP %d\n", status);
    http.end();
  }
  delay(5000);
}
