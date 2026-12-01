/*
  Plantify - ESP32-S3 sensor node  (pins = Smart_Plant_GPIO_Handoff.pdf)

  How the ESP32 talks to the system - pick ONE:
    USB  (default)  Plug the ESP32 into the Raspberry Pi with a USB *data* cable (port marked COM).
                    On the Pi run:  python3 esp32_bridge.py --broker <laptop IP>
                    No Wi-Fi settings needed on the ESP32, and the Pi powers it.
    Wi-Fi           Uncomment  #define USE_WIFI  below and fill in the hotspot + laptop IP.
                    The ESP32 then sends MQTT by itself. Hotspot must be 2.4 GHz (ESP32 has no 5 GHz).

  Wiring (ESP32-S3-DevKitC-1 / N16R8, all on the LEFT pin header):
    3V3    -> VCC of DHT11, soil, LDR
    GPIO4  -> LDR S
    GPIO5  -> soil moisture AO
    GPIO6  -> water level sensor S   (its + on 3V3, NOT 5V: the signal must stay below 3.3 V)
    GPIO7  -> DHT11 DATA
    GPIO10 -> relay S / IN          relay + -> 5V pin
    (Rain sensor, MPU6050 and the purple I2C module are on the Raspberry Pi -> pi_gateway.py,
     so the Pi gateway has its own sensors (rubric item 4). If any I2C board is put on GPIO8/9 here,
     it is still found automatically.)
    GPIO11 -> PIR OUT (optional)    PIR VCC -> 5V pin
    GND    -> every GND
    Pump:  pump supply + -> relay COM,  relay NO -> pump +,  pump - -> pump supply -   (NOT from the ESP32/Pi)

  Serial lines (115200 baud) - what the Pi bridge reads/writes:
    ESP32 -> Pi   {"temp":28.1,"humidity":70,"soil_raw":2100,"water_raw":900,"light":1500}  every 5 s
                  PUMP ON / PUMP OFF     whenever the relay changes
                  # ...                  log text
    Pi -> ESP32   PUMP 3                 relay on for 3 s (max MAX_PUMP_SECONDS)
                  PUMP 0                 relay off

  Arduino IDE:  Board "ESP32S3 Dev Module".  Libraries: "DHT sensor library" (Adafruit) + "Adafruit Unified Sensor",
                and "PubSubClient" only for USE_WIFI.
                Using the port marked USB instead of COM?  Tools > USB CDC On Boot > Enabled.
*/
#include <Wire.h>

// ------------------------------------------------------------ settings
// #define USE_WIFI                 // leave commented = USB cable to the Raspberry Pi
#ifdef USE_WIFI
const char* WIFI_SSID = "YOUR_HOTSPOT_NAME";   // 2.4 GHz only
const char* WIFI_PASS = "YOUR_HOTSPOT_PASSWORD";
const char* MQTT_HOST = "192.168.1.10";        // IP of the laptop running docker compose
const int   MQTT_PORT = 1883;
#endif
const char* DEVICE_ID = "node1";
const unsigned long SEND_EVERY_MS = 5000;

#define USE_DHT
#define DHT_PIN    7
#define DHT_TYPE   DHT11
#define USE_SOIL
#define SOIL_PIN   5
#define USE_WATER                   // water level sensor in the pump's water tank (S/+/- board)
#define WATER_PIN  6                 // dry ~0, deeper in water = higher. Server converts to % (calibrate in .env)
// #define USE_RAIN                // rain sensor is wired to the Raspberry Pi now (pi_gateway.py)
#define RAIN_PIN   1                 // (GPIO6 is the water level sensor now)
#define RAIN_WET_BELOW 3000          // rain AO: dry plate ~4095, wetter = lower. Below this -> "rain":1
#define USE_LDR
#define LDR_PIN    4
#define I2C_SDA    8                 // MPU6050 + purple module (found automatically at start)
#define I2C_SCL    9
#define USE_RELAY
#define RELAY_PIN  10
#define RELAY_ACTIVE_HIGH true       // 3-pin S/+/- relay boards switch ON with HIGH. Pump runs at boot? -> false
#define MAX_PUMP_SECONDS 20          // safety limit for one watering
// #define USE_PIR                   // HC-SR501, optional (unconnected pin = random motion, so off by default)
#define PIR_PIN    11
// #define DEBUG_ADC                 // prints "# adc 1=.. 2=.." every 5 s: shows which pin a wire really reaches
// ------------------------------------------------------------ end of settings

#ifdef USE_DHT
#include <DHT.h>
DHT dht(DHT_PIN, DHT_TYPE);
#endif
#ifdef USE_WIFI
#include <WiFi.h>
#include <PubSubClient.h>
WiFiClient net;
PubSubClient mqtt(net);
char topicData[64], topicStatus[64];
#endif

unsigned long lastSend = 0;

// ------------------------------------------------------------ JSON helper
// Appends ,"key":value to the buffer (skips NaN readings)
void addField(char* buf, size_t size, const char* key, float value, int decimals) {
  if (isnan(value)) return;
  size_t len = strlen(buf);
  snprintf(buf + len, size - len, "%s\"%s\":%.*f", len > 1 ? "," : "", key, decimals, value);
}

// ------------------------------------------------------------ I2C sensors (auto-detected)
const int MPU_ADDR = 0x68, AHT_ADDR = 0x38, BH1750_ADDR = 0x23;
bool hasMPU = false, hasAHT = false, hasBH1750 = false;
float tiltBase[3] = {0, 0, 1};  // orientation at power-on = 0 degrees

bool i2cPresent(int addr) {
  Wire.beginTransmission(addr);
  return Wire.endTransmission() == 0;
}

void i2cWriteBytes(int addr, const uint8_t* data, size_t n) {
  Wire.beginTransmission(addr);
  Wire.write(data, n);
  Wire.endTransmission();
}

bool mpuRead(float a[3]) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x3B);  // ACCEL_XOUT_H
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(MPU_ADDR, 6) != 6) return false;
  for (int i = 0; i < 3; i++) {
    uint8_t hi = Wire.read();
    uint8_t lo = Wire.read();
    a[i] = (int16_t)((hi << 8) | lo);
  }
  return true;
}

// Degrees between the current orientation and the one at power-on (pot knocked over -> big number)
float mpuTilt() {
  float a[3];
  if (!mpuRead(a)) return NAN;
  float dot = a[0] * tiltBase[0] + a[1] * tiltBase[1] + a[2] * tiltBase[2];
  float na = sqrtf(a[0] * a[0] + a[1] * a[1] + a[2] * a[2]);
  float nb = sqrtf(tiltBase[0] * tiltBase[0] + tiltBase[1] * tiltBase[1] + tiltBase[2] * tiltBase[2]);
  if (na < 1 || nb < 1) return NAN;
  float c = constrain(dot / (na * nb), -1.0f, 1.0f);
  return acosf(c) * 57.29578f;
}

// AHT20/AHT21 temperature + humidity (common small purple I2C board, address 0x38)
bool ahtRead(float* t, float* h) {
  const uint8_t trigger[] = {0xAC, 0x33, 0x00};
  i2cWriteBytes(AHT_ADDR, trigger, 3);
  delay(80);
  if (Wire.requestFrom(AHT_ADDR, 6) != 6) return false;
  uint8_t b[6];
  for (int i = 0; i < 6; i++) b[i] = Wire.read();
  if (b[0] & 0x80) return false;  // still busy
  uint32_t rh = ((uint32_t)b[1] << 12) | ((uint32_t)b[2] << 4) | (b[3] >> 4);
  uint32_t rt = ((uint32_t)(b[3] & 0x0F) << 16) | ((uint32_t)b[4] << 8) | b[5];
  *h = rh * 100.0f / 1048576.0f;
  *t = rt * 200.0f / 1048576.0f - 50.0f;
  return true;
}

float bh1750Read() {
  if (Wire.requestFrom(BH1750_ADDR, 2) != 2) return NAN;
  uint8_t hi = Wire.read();
  uint8_t lo = Wire.read();
  return ((hi << 8) | lo) / 1.2f;
}

void setupI2C() {
  Wire.begin(I2C_SDA, I2C_SCL);
  Wire.setClock(100000);
  Serial.print("# i2c devices:");
  int found = 0;
  for (int addr = 1; addr < 127; addr++) {
    if (i2cPresent(addr)) {
      Serial.printf(" 0x%02X", addr);
      found++;
    }
  }
  Serial.println(found ? "" : " none (check SDA=GPIO8, SCL=GPIO9, 3V3, GND)");

  if (i2cPresent(MPU_ADDR)) {
    const uint8_t wake[] = {0x6B, 0x00};  // PWR_MGMT_1 = 0 -> wake up
    i2cWriteBytes(MPU_ADDR, wake, 2);
    delay(100);
    hasMPU = mpuRead(tiltBase);
    Serial.println(hasMPU ? "# MPU6050 OK -> \"tilt\" (degrees from start position)" : "# MPU6050 found but not answering");
  }
  if (i2cPresent(AHT_ADDR)) {
    const uint8_t init[] = {0xBE, 0x08, 0x00};
    i2cWriteBytes(AHT_ADDR, init, 3);
    delay(20);
    hasAHT = true;
    Serial.println("# AHT20 at 0x38 -> \"aht_temp\", \"aht_humidity\"");
  }
  if (i2cPresent(BH1750_ADDR)) {
    const uint8_t on = 0x01, cont = 0x10;  // power on, continuous high-res mode
    i2cWriteBytes(BH1750_ADDR, &on, 1);
    i2cWriteBytes(BH1750_ADDR, &cont, 1);
    hasBH1750 = true;
    Serial.println("# BH1750 at 0x23 -> \"lux\"");
  }
}

// ------------------------------------------------------------ pump relay
bool pumpOn = false;
unsigned long pumpUntil = 0;

void writeRelay(bool on) {
#ifdef USE_RELAY
  digitalWrite(RELAY_PIN, on == RELAY_ACTIVE_HIGH ? HIGH : LOW);
#endif
}

void setPump(bool on) {
  writeRelay(on);
  if (on == pumpOn) return;
  pumpOn = on;
  Serial.println(on ? "PUMP ON" : "PUMP OFF");
#ifdef USE_WIFI
  if (mqtt.connected()) mqtt.publish("plantify/pump/state", on ? "{\"on\":true}" : "{\"on\":false}");
#endif
}

void runPump(float seconds) {
  if (seconds <= 0) {
    setPump(false);
    return;
  }
  seconds = constrain(seconds, 0.5f, (float)MAX_PUMP_SECONDS);
  pumpUntil = millis() + (unsigned long)(seconds * 1000);
  setPump(true);
}

// "PUMP 3" / "PUMP 0" / "PUMP ON" / "PUMP OFF" from the Pi
void handleCommand(String cmd) {
  cmd.trim();
  cmd.toUpperCase();
  if (!cmd.startsWith("PUMP")) return;
  String arg = cmd.substring(4);
  arg.trim();
  if (arg == "OFF") runPump(0);
  else if (arg == "ON" || arg == "") runPump(3);
  else runPump(arg.toFloat());
}

String serialLine;
void readSerialCommands() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      if (serialLine.length()) handleCommand(serialLine);
      serialLine = "";
    } else if (serialLine.length() < 64) {
      serialLine += c;
    }
  }
}

// ------------------------------------------------------------ Wi-Fi / MQTT (only with USE_WIFI)
#ifdef USE_WIFI
void onMqttMessage(char* topic, byte* payload, unsigned int length) {
  char msg[160];
  length = min(length, (unsigned int)sizeof(msg) - 1);
  memcpy(msg, payload, length);
  msg[length] = 0;
  // {"on":true,"seconds":3,"reason":"..."}
  bool on = strstr(msg, "\"on\":true") || strstr(msg, "\"on\": true");
  float seconds = 3;
  char* s = strstr(msg, "\"seconds\"");
  if (s && (s = strchr(s, ':'))) seconds = atof(s + 1);
  runPump(on ? seconds : 0);
}

void connectWiFi() {
  if (WiFi.status() == WL_CONNECTED) return;
  Serial.printf("# Wi-Fi: connecting to %s", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
    readSerialCommands();
  }
  Serial.printf("\n# Wi-Fi OK, IP %s\n", WiFi.localIP().toString().c_str());
}

void connectMQTT() {
  if (pumpOn) setPump(false);  // fail-safe: never leave the pump running while offline
  while (!mqtt.connected()) {
    connectWiFi();
    String clientId = String("plantify-") + DEVICE_ID + "-" + String((uint32_t)ESP.getEfuseMac(), HEX);
    Serial.printf("# MQTT: connecting to %s:%d ... ", MQTT_HOST, MQTT_PORT);
    if (mqtt.connect(clientId.c_str(), topicStatus, 1, true, "offline")) {
      mqtt.publish(topicStatus, "online", true);
      mqtt.subscribe("plantify/cmd/pump", 1);
      Serial.println("OK");
    } else {
      Serial.printf("failed (state %d), retry in 2 s\n", mqtt.state());
      delay(2000);
    }
  }
}
#endif

// ------------------------------------------------------------ main
void setup() {
#ifdef USE_RELAY
  pinMode(RELAY_PIN, OUTPUT);
  writeRelay(false);  // pump OFF first thing after reset
#endif
  Serial.begin(115200);
  delay(300);
  Serial.printf("# plantify %s starting\n", DEVICE_ID);
  analogReadResolution(12);  // 0-4095
#ifdef USE_DHT
  dht.begin();
#endif
#ifdef USE_PIR
  pinMode(PIR_PIN, INPUT_PULLDOWN);
#endif
  setupI2C();
#ifdef USE_WIFI
  snprintf(topicData, sizeof(topicData), "plantify/sensor/%s", DEVICE_ID);
  snprintf(topicStatus, sizeof(topicStatus), "plantify/status/%s", DEVICE_ID);
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setBufferSize(512);
  mqtt.setCallback(onMqttMessage);
  connectMQTT();
#endif
}

void loop() {
  readSerialCommands();
#ifdef USE_WIFI
  if (!mqtt.connected()) connectMQTT();
  mqtt.loop();
#endif
  if (pumpOn && (long)(millis() - pumpUntil) >= 0) setPump(false);

  if (millis() - lastSend < SEND_EVERY_MS) return;
  lastSend = millis();

  char json[320] = "{";
#ifdef USE_DHT
  addField(json, sizeof(json), "temp", dht.readTemperature(), 1);
  addField(json, sizeof(json), "humidity", dht.readHumidity(), 1);
#endif
#ifdef USE_SOIL
  addField(json, sizeof(json), "soil_raw", analogRead(SOIL_PIN), 0);  // server converts to % (calibrate in .env)
#endif
#ifdef USE_WATER
  addField(json, sizeof(json), "water_raw", analogRead(WATER_PIN), 0);  // server converts to water_level %
#endif
#ifdef USE_RAIN
  int rainRaw = analogRead(RAIN_PIN);
  addField(json, sizeof(json), "rain_raw", rainRaw, 0);
  addField(json, sizeof(json), "rain", rainRaw < RAIN_WET_BELOW ? 1 : 0, 0);
#endif
#ifdef USE_LDR
  addField(json, sizeof(json), "light", analogRead(LDR_PIN), 0);
#endif
#ifdef USE_PIR
  addField(json, sizeof(json), "motion", digitalRead(PIR_PIN), 0);
#endif
  if (hasMPU) addField(json, sizeof(json), "tilt", mpuTilt(), 1);
  if (hasAHT) {
    float t, h;
    if (ahtRead(&t, &h)) {
      addField(json, sizeof(json), "aht_temp", t, 1);
      addField(json, sizeof(json), "aht_humidity", h, 1);
    }
  }
  if (hasBH1750) addField(json, sizeof(json), "lux", bh1750Read(), 1);
  strncat(json, "}", sizeof(json) - strlen(json) - 1);

  Serial.println(json);  // USB mode: the Pi bridge forwards this line to MQTT
#ifdef DEBUG_ADC
  {
    const int dbgPins[] = {1, 2, 3, 5, 6, 7, 15, 16, 17, 18};  // ADC pins near the used ones (not 4, 10, 19, 20)
    Serial.print("# adc");
    for (int p : dbgPins) Serial.printf(" %d=%d", p, analogRead(p));
    Serial.println();
  }
#endif
#ifdef USE_WIFI
  if (!mqtt.publish(topicData, json)) Serial.println("# publish FAILED");
#endif
}
