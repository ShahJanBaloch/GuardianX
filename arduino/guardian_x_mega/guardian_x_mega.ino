/*
  GUARDIAN-X | Arduino Mega 2560 access controller

  The Mega is a fail-locked peripheral. FastAPI/MySQL owns users, PIN hashes,
  authorization and audit history. The R307 owns fingerprint templates; the
  backend stores only the numeric template ID.

  USB protocol: newline-delimited JSON at 115200 baud.
  R307 protocol: Serial1 at 57600 baud.

  Security properties:
  - Relay is locked before setup completes and whenever the backend heartbeat
    expires.
  - A successful backend AUTH_RESULT is required before any unlock.
  - UNLOCK_DOOR is accepted only after that authorization grant.
  - PINs are displayed as stars and are never printed as diagnostic text.
  - Two consecutive failed complete attempts start a 10-second lockout and a
    temporary local alarm. Closing the door never clears a latched door alarm.
  - ALARM_RESET is the only command that can clear a latched alarm, and only
    while the reed switch reports a closed door. The backend must protect that
    command with its authenticated administrator workflow.

  Required libraries:
  - LiquidCrystal (Arduino built-in)
  - Keypad
  - Adafruit Fingerprint Sensor Library
*/

#include <LiquidCrystal.h>
#include <Keypad.h>
#include <Adafruit_Fingerprint.h>
#include <string.h>

// ----------------------------- Wiring -----------------------------
const uint8_t LCD_RS = 37;
const uint8_t LCD_ENABLE = 38;
const uint8_t LCD_D4 = 39;
const uint8_t LCD_D5 = 40;
const uint8_t LCD_D6 = 41;
const uint8_t LCD_D7 = 42;

const uint8_t RELAY_PIN = 36;
const uint8_t PIR_PIN = 30;
const uint8_t REED_PIN = 31;
const uint8_t BUZZER_PIN = 32;
const uint8_t RGB_RED_PIN = 33;
const uint8_t RGB_GREEN_PIN = 34;
const uint8_t RGB_BLUE_PIN = 35;
const uint8_t STATUS_LED_PIN = 13;

const bool RELAY_ACTIVE_LOW = true;
const bool RGB_COMMON_ANODE = false;
const bool BUZZER_IS_ACTIVE = true;
const uint8_t DOOR_CLOSED_LEVEL = LOW;

const unsigned long SERIAL_BAUD = 115200UL;
const unsigned long FINGERPRINT_BAUD = 57600UL;

// ----------------------------- Timing -----------------------------
const unsigned long HEARTBEAT_INTERVAL_MS = 2000UL;
const unsigned long BACKEND_TIMEOUT_MS = 6000UL;
const unsigned long AUTH_RESPONSE_TIMEOUT_MS = 5000UL;
const unsigned long UNLOCK_TIME_MS = 5000UL;
const unsigned long LOCKOUT_TIME_MS = 10000UL;
const unsigned long SENSOR_POLL_INTERVAL_MS = 50UL;
const unsigned long ALERT_DISPLAY_MS = 1500UL;
const unsigned long BUZZER_FREQUENCY_HZ = 1800UL;

// ----------------------------- Limits -----------------------------
const uint8_t MAX_PIN_LENGTH = 8;
const uint8_t MIN_PIN_LENGTH = 4;
const uint8_t MAX_LCD_LINE = 16;
const uint16_t JSON_LINE_MAX = 512;

LiquidCrystal lcd(LCD_RS, LCD_ENABLE, LCD_D4, LCD_D5, LCD_D6, LCD_D7);
Adafruit_Fingerprint finger(&Serial1);

const byte KEYPAD_ROWS = 4;
const byte KEYPAD_COLS = 4;
char keypadKeys[KEYPAD_ROWS][KEYPAD_COLS] = {
  {'1', '2', '3', 'A'},
  {'4', '5', '6', 'B'},
  {'7', '8', '9', 'C'},
  {'*', '0', '#', 'D'}
};
byte keypadRowPins[KEYPAD_ROWS] = {22, 23, 24, 25};
byte keypadColPins[KEYPAD_COLS] = {26, 27, 28, 29};
Keypad keypad = Keypad(makeKeymap(keypadKeys), keypadRowPins, keypadColPins, KEYPAD_ROWS, KEYPAD_COLS);

enum ControllerState {
  STATE_STANDBY,
  STATE_WAIT_CHALLENGE,
  STATE_WAIT_PIN,
  STATE_WAIT_AUTH_RESULT,
  STATE_DOOR_UNLOCKED,
  STATE_LOCKOUT,
  STATE_ENROLL_FIRST,
  STATE_ENROLL_REMOVE,
  STATE_ENROLL_SECOND
};

ControllerState state = STATE_STANDBY;
bool fingerprintReady = false;
bool backendOnline = false;
bool accessEnabled = false;
bool doorClosed = true;
bool previousDoorClosed = true;
bool previousMotion = false;
bool doorUnlocked = false;
bool backendGrant = false;
bool alarmLatched = false;
bool alarmOutputOn = false;
bool fingerMustBeRemoved = false;

uint8_t consecutiveFailures = 0;
uint8_t enrollmentId = 0;
uint8_t pendingFingerprintId = 0;
unsigned long lastHeartbeatSent = 0;
unsigned long lastBackendAck = 0;
unsigned long lastSensorPoll = 0;
unsigned long authDeadline = 0;
unsigned long unlockStartedAt = 0;
unsigned long lockoutUntil = 0;
unsigned long alertDisplayUntil = 0;

char pinBuffer[MAX_PIN_LENGTH + 1] = {0};
uint8_t pinLength = 0;
char authRequestId[48] = {0};
char pendingChallengeId[48] = {0};
uint32_t authSequence = 0;

char serialLine[JSON_LINE_MAX];
uint16_t serialLineLength = 0;
bool serialLineOverflow = false;

// ----------------------------- LCD and outputs -----------------------------
void copyLcdLine(char *target, const char *source) {
  uint8_t i = 0;
  while (source[i] != '\0' && i < MAX_LCD_LINE) {
    target[i] = source[i];
    i++;
  }
  target[i] = '\0';
}

void showLCD(const char *line1, const char *line2) {
  char safeLine1[MAX_LCD_LINE + 1];
  char safeLine2[MAX_LCD_LINE + 1];
  copyLcdLine(safeLine1, line1);
  copyLcdLine(safeLine2, line2);
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print(safeLine1);
  lcd.setCursor(0, 1);
  lcd.print(safeLine2);
}

void writeRgb(uint8_t pin, bool enabled) {
  digitalWrite(pin, RGB_COMMON_ANODE ? !enabled : enabled);
}

void setRgb(bool red, bool green, bool blue) {
  writeRgb(RGB_RED_PIN, red);
  writeRgb(RGB_GREEN_PIN, green);
  writeRgb(RGB_BLUE_PIN, blue);
}

void setStandbyDisplay() {
  if (alarmLatched) {
    setRgb(true, false, false);
    showLCD("SECURITY ALERT", "Admin reset req");
    return;
  }
  if (!backendOnline) {
    setRgb(false, false, true);
    showLCD("BACKEND OFFLINE", "Door locked");
    return;
  }
  if (!accessEnabled) {
    setRgb(true, false, false);
    showLCD("ACCESS BLOCKED", "Security state");
    return;
  }
  if (!fingerprintReady) {
    setRgb(true, false, false);
    showLCD("R307 UNAVAILABLE", "Door locked");
    return;
  }
  setRgb(false, false, true);
  showLCD("GUARDIAN-X READY", "Scan fingerprint");
}

void buzzerOff() {
  if (BUZZER_IS_ACTIVE) {
    digitalWrite(BUZZER_PIN, LOW);
  } else {
    noTone(BUZZER_PIN);
  }
}

void buzzerOn() {
  if (BUZZER_IS_ACTIVE) {
    digitalWrite(BUZZER_PIN, HIGH);
  } else {
    tone(BUZZER_PIN, BUZZER_FREQUENCY_HZ);
  }
}

void setAlarmOutput(bool enabled) {
  alarmOutputOn = enabled;
  if (enabled) {
    setRgb(true, false, false);
    buzzerOn();
    digitalWrite(STATUS_LED_PIN, HIGH);
  } else {
    buzzerOff();
    digitalWrite(STATUS_LED_PIN, doorUnlocked ? HIGH : LOW);
    if (!alarmLatched) {
      setStandbyDisplay();
    }
  }
}

void setRelayLocked() {
  digitalWrite(RELAY_PIN, RELAY_ACTIVE_LOW ? HIGH : LOW);
  doorUnlocked = false;
  digitalWrite(STATUS_LED_PIN, alarmOutputOn ? HIGH : LOW);
}

void setRelayUnlocked() {
  digitalWrite(RELAY_PIN, RELAY_ACTIVE_LOW ? LOW : HIGH);
  doorUnlocked = true;
  digitalWrite(STATUS_LED_PIN, HIGH);
}

void clearPinBuffer() {
  for (uint8_t i = 0; i <= MAX_PIN_LENGTH; i++) {
    pinBuffer[i] = '\0';
  }
  pinLength = 0;
}

void showMaskedPin() {
  lcd.setCursor(0, 1);
  lcd.print("PIN: ");
  for (uint8_t i = 0; i < pinLength; i++) {
    lcd.print('*');
  }
  for (uint8_t i = pinLength; i < MAX_PIN_LENGTH; i++) {
    lcd.print(' ');
  }
}

// ----------------------------- JSON output -----------------------------
void writeJsonEscaped(const char *value) {
  for (uint16_t i = 0; value[i] != '\0'; i++) {
    char c = value[i];
    if (c == '"' || c == '\\') {
      Serial.print('\\');
      Serial.print(c);
    } else if (c == '\n') {
      Serial.print(F("\\n"));
    } else if (c == '\r') {
      Serial.print(F("\\r"));
    } else if (c == '\t') {
      Serial.print(F("\\t"));
    } else if ((uint8_t)c >= 32) {
      Serial.print(c);
    }
  }
}

void sendSimple(const char *type) {
  Serial.print(F("{\"type\":\""));
  writeJsonEscaped(type);
  Serial.println(F("\"}"));
}

void sendIntegerEvent(const char *type, const char *field, int value) {
  Serial.print(F("{\"type\":\""));
  writeJsonEscaped(type);
  Serial.print(F("\",\""));
  writeJsonEscaped(field);
  Serial.print(F("\":"));
  Serial.print(value);
  Serial.println('}');
}

void sendStringEvent(const char *type, const char *field, const char *value) {
  Serial.print(F("{\"type\":\""));
  writeJsonEscaped(type);
  Serial.print(F("\",\""));
  writeJsonEscaped(field);
  Serial.print(F("\":\""));
  writeJsonEscaped(value);
  Serial.println(F("\"}"));
}

void sendBooleanEvent(const char *type, const char *field, bool value) {
  Serial.print(F("{\"type\":\""));
  writeJsonEscaped(type);
  Serial.print(F("\",\""));
  writeJsonEscaped(field);
  Serial.print(F("\":"));
  Serial.print(value ? F("true") : F("false"));
  Serial.println('}');
}

void sendPinSubmitted() {
  // This is the only outbound PIN-bearing frame. It is sent to FastAPI over
  // the configured USB link; it is never printed as a diagnostic message.
  Serial.print(F("{\"type\":\"PIN_SUBMITTED\",\"request_id\":\""));
  writeJsonEscaped(authRequestId);
  Serial.print(F("\",\"challenge_id\":\""));
  writeJsonEscaped(pendingChallengeId);
  Serial.print(F("\",\"pin\":\""));
  writeJsonEscaped(pinBuffer);
  Serial.println(F("\"}"));
}

void beginAuthRequest() {
  authSequence++;
  snprintf(authRequestId, sizeof(authRequestId), "MEGA-%lu-%lu", millis(), authSequence);
  pendingChallengeId[0] = '\0';
}

void sendSystemReady() {
  sendSimple("SYSTEM_READY");
  sendBooleanEvent("HARDWARE_STATUS", "fingerprint_ready", fingerprintReady);
  sendBooleanEvent("HARDWARE_STATUS", "door_closed", doorClosed);
}

void sendHeartbeat() {
  Serial.print(F("{\"type\":\"HEARTBEAT\",\"uptime_ms\":"));
  Serial.print(millis());
  Serial.println('}');
}

void sendDoorEvent(bool opened, bool authorized) {
  Serial.print(F("{\"type\":\""));
  Serial.print(opened ? F("DOOR_OPENED") : F("DOOR_CLOSED"));
  if (opened) {
    Serial.print(F("\",\"authorized\":"));
    Serial.print(authorized ? F("true") : F("false"));
  }
  Serial.println(F("}"));
}

// ----------------------------- JSON input -----------------------------
const char *findJsonValue(const char *json, const char *key) {
  char needle[40];
  uint8_t keyLength = strlen(key);
  if (keyLength + 3 >= sizeof(needle)) {
    return NULL;
  }
  needle[0] = '"';
  memcpy(&needle[1], key, keyLength);
  needle[keyLength + 1] = '"';
  needle[keyLength + 2] = '\0';
  const char *p = strstr(json, needle);
  if (p == NULL) {
    return NULL;
  }
  p += keyLength + 2;
  while (*p == ' ' || *p == '\t') p++;
  if (*p != ':') return NULL;
  p++;
  while (*p == ' ' || *p == '\t') p++;
  return p;
}

bool jsonStringField(const char *json, const char *key, char *output, size_t outputSize) {
  const char *p = findJsonValue(json, key);
  if (p == NULL || *p != '"' || outputSize == 0) return false;
  p++;
  size_t out = 0;
  while (*p != '\0' && *p != '"') {
    char c = *p++;
    if (c == '\\') {
      c = *p++;
      if (c == 'n') c = '\n';
      else if (c == 'r') c = '\r';
      else if (c == 't') c = '\t';
      else if (c != '"' && c != '\\' && c != '/') return false;
    }
    // JSON control characters are not valid LCD/protocol field content.
    if ((uint8_t)c < 32) return false;
    if (out + 1 >= outputSize) return false;
    output[out++] = c;
  }
  if (*p != '"') return false;
  output[out] = '\0';
  return true;
}

bool jsonIntegerField(const char *json, const char *key, int *output) {
  const char *p = findJsonValue(json, key);
  if (p == NULL || output == NULL) return false;
  bool negative = false;
  if (*p == '-') {
    negative = true;
    p++;
  }
  if (*p < '0' || *p > '9') return false;
  long value = 0;
  while (*p >= '0' && *p <= '9') {
    value = (value * 10L) + (*p - '0');
    if (value > 32767L) return false;
    p++;
  }
  *output = negative ? -(int)value : (int)value;
  return true;
}

bool jsonBooleanField(const char *json, const char *key, bool *output) {
  const char *p = findJsonValue(json, key);
  if (p == NULL || output == NULL) return false;
  if (strncmp(p, "true", 4) == 0) {
    *output = true;
    return true;
  }
  if (strncmp(p, "false", 5) == 0) {
    *output = false;
    return true;
  }
  return false;
}

bool jsonTypeIs(const char *json, const char *expected) {
  char type[32];
  return jsonStringField(json, "type", type, sizeof(type)) && strcmp(type, expected) == 0;
}

// ----------------------------- Backend commands -----------------------------
bool backendLeaseValid() {
  return backendOnline && (millis() - lastBackendAck <= BACKEND_TIMEOUT_MS);
}

void cancelAuthentication() {
  clearPinBuffer();
  backendGrant = false;
  authDeadline = 0;
  pendingChallengeId[0] = '\0';
  if (state == STATE_WAIT_CHALLENGE || state == STATE_WAIT_PIN || state == STATE_WAIT_AUTH_RESULT) {
    state = STATE_STANDBY;
  }
}

void lockDoor() {
  setRelayLocked();
  backendGrant = false;
  if (state == STATE_DOOR_UNLOCKED) state = STATE_STANDBY;
  if (!alarmLatched) setStandbyDisplay();
}

void unlockDoor() {
  if (!backendLeaseValid() || !accessEnabled || !backendGrant || alarmLatched || state == STATE_LOCKOUT) {
    setRelayLocked();
    return;
  }
  setRelayUnlocked();
  unlockStartedAt = millis();
  state = STATE_DOOR_UNLOCKED;
  setRgb(false, true, false);
  showLCD("ACCESS GRANTED", "Door unlocked");
}

void setAlarmLatched(bool reportBackend) {
  alarmLatched = true;
  cancelAuthentication();
  lockDoor();
  setAlarmOutput(true);
  showLCD("SECURITY ALERT", "Admin reset req");
  if (reportBackend) sendSimple("ALARM_ON");
}

void resetAlarmFromBackend() {
  if (!backendLeaseValid()) return;
  if (!doorClosed) {
    showLCD("ALARM RESET", "Close door first");
    return;
  }
  alarmLatched = false;
  setAlarmOutput(false);
  sendSimple("ALARM_RESET_ACK");
  setStandbyDisplay();
}

void finishAuthFailure() {
  clearPinBuffer();
  backendGrant = false;
  authDeadline = 0;
  pendingChallengeId[0] = '\0';
  consecutiveFailures++;
  Serial.print(F("{\"type\":\"AUTH_FAILED\",\"attempt\":"));
  Serial.print(consecutiveFailures);
  Serial.print(F(",\"request_id\":\""));
  writeJsonEscaped(authRequestId);
  Serial.println(F("\"}"));
  if (consecutiveFailures >= 2) {
    lockDoor();
    state = STATE_LOCKOUT;
    lockoutUntil = millis() + LOCKOUT_TIME_MS;
    setAlarmOutput(true);
    showLCD("ACCESS LOCKOUT", "Wait 10 seconds");
  } else {
    state = STATE_STANDBY;
    setRgb(true, false, false);
    showLCD("ACCESS DENIED", "Try again");
    alertDisplayUntil = millis() + ALERT_DISPLAY_MS;
  }
}

void startAccessLockout(unsigned long durationMs) {
  cancelAuthentication();
  lockDoor();
  state = STATE_LOCKOUT;
  lockoutUntil = millis() + durationMs;
  setAlarmOutput(true);
  showLCD("ACCESS LOCKOUT", "Wait 10 seconds");
}

void beginEnrollment(uint8_t id) {
  if (!backendLeaseValid() || !accessEnabled || !fingerprintReady || alarmLatched || state != STATE_STANDBY) {
    sendSimple("ENROLL_REJECTED");
    return;
  }
  if (id < 1 || id > 127) {
    sendSimple("ENROLL_REJECTED");
    return;
  }
  enrollmentId = id;
  state = STATE_ENROLL_FIRST;
  fingerMustBeRemoved = false;
  setRgb(false, false, true);
  showLCD("ENROLLMENT", "Place finger");
}

void processBackendLine(const char *json) {
  if (jsonTypeIs(json, "HEARTBEAT_ACK")) {
    backendOnline = true;
    lastBackendAck = millis();
    if (state == STATE_STANDBY && !alarmLatched) setStandbyDisplay();
    return;
  }

  if (jsonTypeIs(json, "DISPLAY")) {
    if (!alarmLatched && state != STATE_LOCKOUT) {
      char line1[MAX_LCD_LINE + 1];
      char line2[MAX_LCD_LINE + 1];
      if (jsonStringField(json, "line1", line1, sizeof(line1)) &&
          jsonStringField(json, "line2", line2, sizeof(line2))) {
        showLCD(line1, line2);
      }
    }
    return;
  }

  if (jsonTypeIs(json, "ENROLL_START")) {
    int id = 0;
    if (jsonIntegerField(json, "fingerprint_id", &id)) beginEnrollment((uint8_t)id);
    return;
  }

  if (jsonTypeIs(json, "ENROLL_CANCEL")) {
    if (state == STATE_ENROLL_FIRST || state == STATE_ENROLL_REMOVE || state == STATE_ENROLL_SECOND) {
      state = STATE_STANDBY;
      enrollmentId = 0;
      setStandbyDisplay();
      sendSimple("ENROLL_CANCEL_ACK");
    }
    return;
  }

  if (jsonTypeIs(json, "AUTH_CHALLENGE")) {
    char requestId[48];
    char challengeId[48];
    int expiresMs = 0;
    if (state != STATE_WAIT_CHALLENGE || !backendLeaseValid() || !accessEnabled) return;
    if (!jsonStringField(json, "request_id", requestId, sizeof(requestId)) ||
        !jsonStringField(json, "challenge_id", challengeId, sizeof(challengeId)) ||
        !jsonIntegerField(json, "expires_ms", &expiresMs) ||
        strcmp(requestId, authRequestId) != 0 || expiresMs < 1000 || expiresMs > 120000) return;
    snprintf(pendingChallengeId, sizeof(pendingChallengeId), "%s", challengeId);
    state = STATE_WAIT_PIN;
    authDeadline = millis() + (unsigned long)expiresMs;
    setRgb(false, false, true);
    showLCD("Fingerprint OK", "Enter PIN:");
    return;
  }

  if (jsonTypeIs(json, "AUTH_RESULT")) {
    bool success = false;
    char requestId[48];
    char responseChallenge[48];
    if (!jsonBooleanField(json, "success", &success) ||
        !jsonStringField(json, "request_id", requestId, sizeof(requestId)) ||
        strcmp(requestId, authRequestId) != 0 || !backendLeaseValid()) return;
    bool challengeMatches = pendingChallengeId[0] != '\0' &&
      jsonStringField(json, "challenge_id", responseChallenge, sizeof(responseChallenge)) &&
      strcmp(responseChallenge, pendingChallengeId) == 0;
    if (success) {
      if (state != STATE_WAIT_AUTH_RESULT || !challengeMatches || !accessEnabled) return;
      char name[MAX_LCD_LINE + 1] = "Authorized";
      jsonStringField(json, "name", name, sizeof(name));
      consecutiveFailures = 0;
      authDeadline = 0;
      backendGrant = true;
      clearPinBuffer();
      showLCD("AUTHENTICATED", name);
      unlockDoor();
    } else {
      if (state != STATE_WAIT_AUTH_RESULT && state != STATE_WAIT_PIN && state != STATE_WAIT_CHALLENGE) return;
      if (pendingChallengeId[0] != '\0' && !challengeMatches) return;
      finishAuthFailure();
    }
    return;
  }

  if (jsonTypeIs(json, "UNLOCK_DOOR")) {
    // This command is deliberately not sufficient on its own. AUTH_RESULT
    // success must establish backendGrant first.
    if (backendGrant && backendLeaseValid()) unlockDoor();
    return;
  }

  if (jsonTypeIs(json, "LOCK_DOOR")) {
    cancelAuthentication();
    lockDoor();
    return;
  }

  if (jsonTypeIs(json, "ACCESS_LOCKOUT") || jsonTypeIs(json, "THREAT_LOCKOUT")) {
    int durationMs = 0;
    if (jsonIntegerField(json, "duration_ms", &durationMs) && durationMs >= 1000 && durationMs <= 60000) {
      startAccessLockout((unsigned long)durationMs);
    }
    return;
  }

  if (jsonTypeIs(json, "SYSTEM_STATUS")) {
    bool enabled = false;
    if (!jsonBooleanField(json, "access_enabled", &enabled)) return;
    accessEnabled = enabled;
    if (!enabled) {
      cancelAuthentication();
      lockDoor();
      if (state != STATE_LOCKOUT && !alarmLatched) showLCD("ACCESS BLOCKED", "Security state");
    } else if (state == STATE_STANDBY && !alarmLatched) {
      setStandbyDisplay();
    }
    return;
  }

  if (jsonTypeIs(json, "ALARM_ON")) {
    // Do not echo a backend-originated alarm command back into the backend.
    setAlarmLatched(false);
    return;
  }

  if (jsonTypeIs(json, "ALARM_RESET")) {
    resetAlarmFromBackend();
    return;
  }

  // ALARM_OFF is intentionally ignored while alarmLatched is true. The
  // authenticated administrator flow must use ALARM_RESET instead.
  if (jsonTypeIs(json, "ALARM_OFF")) {
    if (!alarmLatched) setAlarmOutput(false);
    return;
  }
}

void readSerialInput() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\r') continue;
    if (c == '\n') {
      if (!serialLineOverflow && serialLineLength > 0) {
        serialLine[serialLineLength] = '\0';
        processBackendLine(serialLine);
      }
      serialLineLength = 0;
      serialLineOverflow = false;
      continue;
    }
    if ((uint8_t)c < 32 || (uint8_t)c > 126) {
      serialLineOverflow = true;
      continue;
    }
    if (serialLineLength + 1 >= JSON_LINE_MAX) {
      serialLineOverflow = true;
      continue;
    }
    serialLine[serialLineLength++] = c;
  }
}

// ----------------------------- Sensors -----------------------------
void pollSensors(unsigned long now) {
  if (now - lastSensorPoll < SENSOR_POLL_INTERVAL_MS) return;
  lastSensorPoll = now;

  bool motion = digitalRead(PIR_PIN) == HIGH;
  if (motion && !previousMotion) sendSimple("MOTION_DETECTED");
  previousMotion = motion;

  bool currentDoorClosed = digitalRead(REED_PIN) == DOOR_CLOSED_LEVEL;
  if (currentDoorClosed != previousDoorClosed) {
    previousDoorClosed = currentDoorClosed;
    doorClosed = currentDoorClosed;
    if (currentDoorClosed) {
      sendDoorEvent(false, false);
      // Deliberately do not clear alarmLatched here.
      if (!alarmLatched && !doorUnlocked) setStandbyDisplay();
    } else {
      bool authorized = doorUnlocked;
      sendDoorEvent(true, authorized);
      if (!authorized) {
        sendSimple("UNAUTHORIZED_ENTRY");
        setAlarmLatched(true);
      }
    }
  }
}

// ----------------------------- Fingerprint and keypad -----------------------------
void processFingerprint() {
  if (!fingerprintReady) return;
  if (state == STATE_STANDBY && backendLeaseValid() && accessEnabled && !alarmLatched && !fingerMustBeRemoved) {
    uint8_t result = finger.getImage();
    if (result == FINGERPRINT_NOFINGER) return;
    fingerMustBeRemoved = true;
    beginAuthRequest();
    if (result != FINGERPRINT_OK || finger.image2Tz() != FINGERPRINT_OK || finger.fingerFastSearch() != FINGERPRINT_OK) {
      Serial.print(F("{\"type\":\"FINGERPRINT_FAILED\",\"request_id\":\""));
      writeJsonEscaped(authRequestId);
      Serial.println(F("\"}"));
      state = STATE_WAIT_AUTH_RESULT;
      authDeadline = millis() + AUTH_RESPONSE_TIMEOUT_MS;
      showLCD("FINGERPRINT", "Not recognized");
      return;
    }
    pendingFingerprintId = finger.fingerID;
    Serial.print(F("{\"type\":\"FINGERPRINT_MATCH\",\"fingerprint_id\":"));
    Serial.print(pendingFingerprintId);
    Serial.print(F(",\"request_id\":\""));
    writeJsonEscaped(authRequestId);
    Serial.println(F("\"}"));
    state = STATE_WAIT_CHALLENGE;
    authDeadline = millis() + AUTH_RESPONSE_TIMEOUT_MS;
    clearPinBuffer();
    setRgb(false, false, true);
    showLCD("VERIFYING", "Please wait");
    return;
  }

  if (state == STATE_STANDBY && fingerMustBeRemoved) {
    if (finger.getImage() == FINGERPRINT_NOFINGER) fingerMustBeRemoved = false;
  }
}

void processEnrollment() {
  if (!fingerprintReady || !backendLeaseValid()) return;
  uint8_t result;
  if (state == STATE_ENROLL_FIRST) {
    result = finger.getImage();
    if (result == FINGERPRINT_NOFINGER) return;
    if (result != FINGERPRINT_OK || finger.image2Tz(1) != FINGERPRINT_OK) {
      sendSimple("ENROLL_FAILED");
      state = STATE_STANDBY;
      setStandbyDisplay();
      return;
    }
    state = STATE_ENROLL_REMOVE;
    showLCD("FIRST SCAN OK", "Remove finger");
    return;
  }
  if (state == STATE_ENROLL_REMOVE) {
    if (finger.getImage() == FINGERPRINT_NOFINGER) {
      state = STATE_ENROLL_SECOND;
      showLCD("ENROLLMENT", "Scan same finger");
    }
    return;
  }
  if (state == STATE_ENROLL_SECOND) {
    result = finger.getImage();
    if (result == FINGERPRINT_NOFINGER) return;
    if (result != FINGERPRINT_OK || finger.image2Tz(2) != FINGERPRINT_OK ||
        finger.createModel() != FINGERPRINT_OK || finger.storeModel(enrollmentId) != FINGERPRINT_OK) {
      sendSimple("ENROLL_FAILED");
      enrollmentId = 0;
      state = STATE_STANDBY;
      setStandbyDisplay();
      return;
    }
    sendIntegerEvent("ENROLL_SUCCESS", "fingerprint_id", enrollmentId);
    enrollmentId = 0;
    state = STATE_STANDBY;
    fingerMustBeRemoved = true;
    showLCD("ENROLLMENT OK", "Template saved");
    return;
  }
}

void processKeypad() {
  if (state != STATE_WAIT_PIN) return;
  char key = keypad.getKey();
  if (!key) return;
  if (key == '*') {
    clearPinBuffer();
    showMaskedPin();
    return;
  }
  if (key >= '0' && key <= '9') {
    if (pinLength < MAX_PIN_LENGTH) {
      pinBuffer[pinLength++] = key;
      pinBuffer[pinLength] = '\0';
      showMaskedPin();
    }
    return;
  }
  if (key == '#') {
    if (pinLength < MIN_PIN_LENGTH) {
      showLCD("PIN TOO SHORT", "Try again");
      alertDisplayUntil = millis() + ALERT_DISPLAY_MS;
      return;
    }
    if (!backendLeaseValid()) {
      cancelAuthentication();
      setStandbyDisplay();
      return;
    }
    sendPinSubmitted();
    state = STATE_WAIT_AUTH_RESULT;
    authDeadline = millis() + AUTH_RESPONSE_TIMEOUT_MS;
    clearPinBuffer();
    showLCD("VERIFYING", "Please wait");
  }
}

// ----------------------------- Controller timers -----------------------------
void maintainBackendHeartbeat(unsigned long now) {
  if (now - lastHeartbeatSent >= HEARTBEAT_INTERVAL_MS) {
    lastHeartbeatSent = now;
    sendHeartbeat();
  }
  if (backendOnline && now - lastBackendAck > BACKEND_TIMEOUT_MS) {
    backendOnline = false;
    accessEnabled = false;
    backendGrant = false;
    cancelAuthentication();
    lockDoor();
    if (alarmLatched) {
      // A communication failure must not mask an already latched alarm.
      setAlarmOutput(true);
      showLCD("SECURITY ALERT", "Admin reset req");
    } else {
      showLCD("BACKEND OFFLINE", "Door locked");
      setRgb(false, false, true);
    }
  }
}

void updateTimers(unsigned long now) {
  if ((state == STATE_WAIT_CHALLENGE || state == STATE_WAIT_PIN) && authDeadline != 0 && now >= authDeadline) {
    cancelAuthentication();
    showLCD("AUTH EXPIRED", "Scan fingerprint");
    alertDisplayUntil = now + ALERT_DISPLAY_MS;
  }
  if (state == STATE_WAIT_AUTH_RESULT && authDeadline != 0 && now >= authDeadline) {
    finishAuthFailure();
  }
  if (state == STATE_DOOR_UNLOCKED && now - unlockStartedAt >= UNLOCK_TIME_MS) {
    lockDoor();
    if (!doorClosed) {
      sendSimple("DOOR_OPENED_AFTER_UNLOCK");
      setAlarmLatched(true);
    } else {
      setStandbyDisplay();
    }
  }
  if (state == STATE_LOCKOUT && now >= lockoutUntil) {
    state = STATE_STANDBY;
    consecutiveFailures = 0;
    if (!alarmLatched) setAlarmOutput(false);
    setStandbyDisplay();
  }
  if (!alarmLatched && alertDisplayUntil != 0 && now >= alertDisplayUntil && state == STATE_STANDBY) {
    alertDisplayUntil = 0;
    setStandbyDisplay();
  }
}

// ----------------------------- Setup and loop -----------------------------
void setup() {
  pinMode(RELAY_PIN, OUTPUT);
  pinMode(RGB_RED_PIN, OUTPUT);
  pinMode(RGB_GREEN_PIN, OUTPUT);
  pinMode(RGB_BLUE_PIN, OUTPUT);
  pinMode(BUZZER_PIN, OUTPUT);
  pinMode(STATUS_LED_PIN, OUTPUT);
  pinMode(PIR_PIN, INPUT);
  pinMode(REED_PIN, INPUT_PULLUP);

  setRelayLocked();
  buzzerOff();
  setRgb(false, false, true);

  lcd.begin(16, 2);
  showLCD("GUARDIAN-X", "Starting...");

  Serial.begin(SERIAL_BAUD);
  Serial1.begin(FINGERPRINT_BAUD);
  finger.begin(FINGERPRINT_BAUD);
  fingerprintReady = finger.verifyPassword();

  doorClosed = digitalRead(REED_PIN) == DOOR_CLOSED_LEVEL;
  previousDoorClosed = doorClosed;
  previousMotion = digitalRead(PIR_PIN) == HIGH;
  lastHeartbeatSent = millis() - HEARTBEAT_INTERVAL_MS;

  if (!doorClosed) {
    // A door already open at boot has no preceding authorized unlock event.
    sendSimple("UNAUTHORIZED_ENTRY");
    setAlarmLatched(true);
  }

  if (!fingerprintReady) {
    sendSimple("HARDWARE_FAULT");
    if (alarmLatched) {
      setAlarmOutput(true);
      showLCD("SECURITY ALERT", "Admin reset req");
    } else {
      showLCD("R307 ERROR", "Door locked");
      setRgb(true, false, false);
    }
  } else {
    setStandbyDisplay();
  }
  sendSystemReady();
}

void loop() {
  unsigned long now = millis();
  readSerialInput();
  maintainBackendHeartbeat(now);
  pollSensors(now);
  if (state == STATE_ENROLL_FIRST || state == STATE_ENROLL_REMOVE || state == STATE_ENROLL_SECOND) {
    processEnrollment();
  } else {
    processFingerprint();
    processKeypad();
  }
  updateTimers(now);
}
