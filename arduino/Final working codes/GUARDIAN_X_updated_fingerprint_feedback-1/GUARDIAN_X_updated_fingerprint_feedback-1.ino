

/*
  ============================================================
                 GUARDIAN-X SECURITY SYSTEM
                     ARDUINO MEGA 2560
  ============================================================

  FEATURES:
  - R307 fingerprint authentication
  - Individual 4-digit PIN authentication
  - Keypad PIN entry
  - EEPROM PIN storage
  - Fingerprint enrollment and deletion
  - LCD 16x2
  - Relay door control
  - RGB LED status
  - Buzzer alerts
  - HW-484 magnetic reed sensor

  MOTION SENSOR:
  - NOT INCLUDED

  REED SENSOR:
  - D0 connected to Arduino D2
  - Magnet detected = HIGH
  - Door open = LOW
  - Startup arming protection included

  SERIAL COMMANDS:
  E ID = Enroll fingerprint + PIN
  P ID = Register/reset PIN
  D ID = Delete fingerprint + PIN
  S    = System status
  H    = Help

  SERIAL MONITOR: 9600 baud
  ============================================================
*/

#include <Adafruit_Fingerprint.h>
#include <LiquidCrystal.h>
#include <Keypad.h>
#include <EEPROM.h>

// ============================================================
// PIN CONFIGURATION
// ============================================================

// LCD
LiquidCrystal lcd(37, 38, 39, 40, 41, 42);

// R307 Fingerprint Sensor
Adafruit_Fingerprint finger = Adafruit_Fingerprint(&Serial1);

// Buzzer
#define BUZZER_PIN 32

// RGB LED
#define RED_PIN 30
#define GREEN_PIN 31
#define BLUE_PIN 33

// Relay
#define RELAY_PIN 36

// Reed Sensor HW-484
#define REED_PIN 2

// ============================================================
// HARDWARE SETTINGS
// ============================================================

const bool RELAY_ACTIVE_LOW = true;

// false = Common Cathode
// true = Common Anode
const bool RGB_COMMON_ANODE = false;

// HW-484: magnet detected = HIGH
// Door closed = HIGH
// Door open = LOW
const byte DOOR_CLOSED_STATE = HIGH;

const byte DOOR_OPEN_STATE = LOW;

// ============================================================
// KEYPAD CONFIGURATION
// ============================================================

const byte ROWS = 4;
const byte COLS = 4;

char keys[ROWS][COLS] = {
  {'1', '2', '3', 'A'},
  {'4', '5', '6', 'B'},
  {'7', '8', '9', 'C'},
  {'*', '0', '#', 'D'}
};

byte rowPins[ROWS] = {22, 23, 24, 25};
byte colPins[COLS] = {26, 27, 28, 29};

Keypad keypad = Keypad(
  makeKeymap(keys),
  rowPins,
  colPins,
  ROWS,
  COLS
);

// ============================================================
// SYSTEM TIMINGS
// ============================================================

const unsigned long UNLOCK_TIME = 10000;
const unsigned long LOCKOUT_TIME = 10000;
const unsigned long DENIED_DISPLAY_TIME = 1500;
const unsigned long SCAN_INTERVAL = 200;

const unsigned long REED_DEBOUNCE_TIME = 100;

const byte MAX_FAILED_ATTEMPTS = 2;
const byte PIN_LENGTH = 4;
const byte MAX_FINGER_ID = 127;

const byte PIN_MARKER = 0xA5;

// ============================================================
// SYSTEM STATES
// ============================================================

enum SystemState {
  AUTHENTICATION,
  PIN_ENTRY,
  ACCESS_GRANTED,
  ACCESS_DENIED,
  LOCKOUT,
  ENROLLMENT
};

SystemState currentState = AUTHENTICATION;

// ============================================================
// GLOBAL VARIABLES
// ============================================================

bool sensorReady = false;
bool fingerRemovalRequired = false;

byte failedAttempts = 0;

int pinUserID = 0;

String enteredPIN = "";

unsigned long lastScanTime = 0;
unsigned long unlockStartTime = 0;
unsigned long lockoutStartTime = 0;
unsigned long deniedStartTime = 0;

// ============================================================
// REED SENSOR VARIABLES
// ============================================================

bool rawDoorState = HIGH;
bool stableDoorState = HIGH;

bool doorOpen = false;
bool doorArmed = false;
bool doorAlarmActive = false;

unsigned long lastReedChangeTime = 0;

// ============================================================
// RELAY CONTROL
// ============================================================

void lockRelay() {

  digitalWrite(
    RELAY_PIN,
    RELAY_ACTIVE_LOW ? HIGH : LOW
  );
}

void unlockRelay() {

  digitalWrite(
    RELAY_PIN,
    RELAY_ACTIVE_LOW ? LOW : HIGH
  );
}

// ============================================================
// RGB LED CONTROL
// ============================================================

void setRGB(bool red, bool green, bool blue) {

  digitalWrite(
    RED_PIN,
    RGB_COMMON_ANODE ? !red : red
  );

  digitalWrite(
    GREEN_PIN,
    RGB_COMMON_ANODE ? !green : green
  );

  digitalWrite(
    BLUE_PIN,
    RGB_COMMON_ANODE ? !blue : blue
  );
}

void restoreStatusLED() {

  if (doorAlarmActive) {
    setRGB(true, false, false);
    return;
  }

  if (!sensorReady) {
    setRGB(true, false, false);
    return;
  }

  switch (currentState) {

    case ACCESS_GRANTED:
      setRGB(false, true, false);
      break;

    case ACCESS_DENIED:
    case LOCKOUT:
      setRGB(true, false, false);
      break;

    default:
      // LED stays OFF while waiting for a fingerprint.
      setRGB(false, false, false);
      break;
  }
}

// ============================================================
// BUZZER CONTROL
// ============================================================

void beep(unsigned int frequency, unsigned int duration) {

  if (doorAlarmActive) {
    return;
  }

  tone(BUZZER_PIN, frequency, duration);
  delay(duration);
  noTone(BUZZER_PIN);
}

void successBeep() {

  beep(1200, 100);
  beep(1600, 120);
}

void errorBeep() {

  beep(500, 250);
}

void lockoutBeep() {

  beep(400, 300);
  delay(100);
  beep(400, 300);
}

// ============================================================
// FINGERPRINT MATCH CONFIRMATION
// ============================================================

void fingerprintSuccessFeedback() {

  // Keep the door alarm indication higher priority.
  if (doorAlarmActive) {
    return;
  }

  // Blue means the fingerprint was successfully matched.
  setRGB(false, false, true);

  // One short confirmation beep.
  beep(1500, 100);
}

// ============================================================
// REED SENSOR INITIALIZATION
// ============================================================

void initializeReedSensor() {

  pinMode(REED_PIN, INPUT);

  // Allow module output to stabilize
  delay(500);

  rawDoorState = digitalRead(REED_PIN);
  stableDoorState = rawDoorState;

  doorOpen = (stableDoorState != DOOR_CLOSED_STATE);

  // IMPORTANT:
  // Do not arm the alarm immediately at startup.
  doorArmed = false;

  doorAlarmActive = false;

  lastReedChangeTime = millis();

  Serial.println();
  Serial.println("REED SENSOR INITIALIZED.");

  Serial.print("INITIAL D0 READING: ");
  Serial.println(stableDoorState);

  if (stableDoorState == DOOR_CLOSED_STATE) {

    Serial.println("DOOR DETECTED CLOSED.");
    Serial.println("REED SENSOR WILL ARM AFTER STABILIZATION.");
  }
  else {

    Serial.println("DOOR NOT DETECTED CLOSED.");
    Serial.println("CLOSE DOOR / CHECK MAGNET TO ARM SENSOR.");
  }
}

// ============================================================
// REED SENSOR MONITORING
// ============================================================

void monitorDoorReed() {

  bool reading = digitalRead(REED_PIN);

  // Detect raw signal change
  if (reading != rawDoorState) {

    rawDoorState = reading;

    lastReedChangeTime = millis();
  }

  // Wait for stable sensor signal
  if (
    millis() - lastReedChangeTime >= REED_DEBOUNCE_TIME
  ) {

    stableDoorState = rawDoorState;
  }

  // Determine door state
  doorOpen = (stableDoorState != DOOR_CLOSED_STATE);

  // ----------------------------------------------------------
  // STARTUP ARMING PROTECTION
  // ----------------------------------------------------------

  if (!doorArmed) {

    // Arm only after a stable closed-door signal
    if (stableDoorState == DOOR_CLOSED_STATE) {

      doorArmed = true;

      Serial.println();
      Serial.println("REED SENSOR ARMED.");
      Serial.println("DOOR SECURITY ACTIVE.");
    }
    else {

      // Do not activate alarm before the first closed state
      return;
    }
  }

  // ----------------------------------------------------------
  // UNAUTHORIZED DOOR OPENING
  // ----------------------------------------------------------

  bool unauthorizedOpening =
    doorOpen && currentState != ACCESS_GRANTED;

  if (unauthorizedOpening) {

    if (!doorAlarmActive) {

      doorAlarmActive = true;

      Serial.println();
      Serial.println("================================");
      Serial.println("SECURITY ALERT!");
      Serial.println("UNAUTHORIZED DOOR OPENING!");
      Serial.println("DOOR ALARM ACTIVATED!");
      Serial.println("================================");

      tone(BUZZER_PIN, 1000);
    }

    setRGB(true, false, false);
  }

  // ----------------------------------------------------------
  // STOP ALARM
  // ----------------------------------------------------------

  else if (doorAlarmActive) {

    noTone(BUZZER_PIN);

    doorAlarmActive = false;

    Serial.println();
    Serial.println("DOOR ALARM STOPPED.");

    restoreStatusLED();
  }
}

// ============================================================
// EEPROM PIN STORAGE
// ============================================================

int getPINAddress(int id) {

  return id * 5;
}

bool loadUserPIN(int id, String &storedPIN) {

  if (id < 1 || id > MAX_FINGER_ID) {
    return false;
  }

  int address = getPINAddress(id);

  if (EEPROM.read(address + 4) != PIN_MARKER) {
    return false;
  }

  storedPIN = "";

  for (int i = 0; i < PIN_LENGTH; i++) {

    char digit = (char)EEPROM.read(address + i);

    if (digit < '0' || digit > '9') {
      return false;
    }

    storedPIN += digit;
  }

  return true;
}

void saveUserPIN(int id, String newPIN) {

  if (id < 1 || id > MAX_FINGER_ID) {
    return;
  }

  if (newPIN.length() != PIN_LENGTH) {
    return;
  }

  int address = getPINAddress(id);

  for (int i = 0; i < PIN_LENGTH; i++) {

    EEPROM.update(
      address + i,
      newPIN[i]
    );
  }

  EEPROM.update(
    address + 4,
    PIN_MARKER
  );
}

void deleteUserPIN(int id) {

  if (id < 1 || id > MAX_FINGER_ID) {
    return;
  }

  int address = getPINAddress(id);

  EEPROM.update(address + 4, 0x00);
}

// ============================================================
// LCD PIN DISPLAY
// ============================================================

void displayMaskedPIN(String pin) {

  lcd.setCursor(0, 1);
  lcd.print("PIN: ");

  for (int i = 0; i < pin.length(); i++) {
    lcd.print("*");
  }

  for (int i = pin.length(); i < PIN_LENGTH; i++) {
    lcd.print("_");
  }

  lcd.print("       ");
}

// ============================================================
// READ FOUR-DIGIT PIN
// ============================================================

bool readFourDigitPIN(
  String &newPIN,
  const char *message
) {

  newPIN = "";

  lcd.clear();

  lcd.setCursor(0, 0);
  lcd.print(message);

  displayMaskedPIN(newPIN);

  while (true) {

    monitorDoorReed();

    char key = keypad.getKey();

    if (key) {

      if (key >= '0' && key <= '9') {

        if (newPIN.length() < PIN_LENGTH) {

          newPIN += key;

          displayMaskedPIN(newPIN);

          beep(1200, 50);
        }
      }

      else if (key == '*') {

        newPIN = "";

        displayMaskedPIN(newPIN);

        beep(600, 80);
      }

      else if (key == '#') {

        if (newPIN.length() == PIN_LENGTH) {
          return true;
        }

        lcd.clear();

        lcd.setCursor(0, 0);
        lcd.print("ENTER 4 DIGITS");

        lcd.setCursor(0, 1);
        lcd.print("TRY AGAIN");

        errorBeep();

        delay(1000);

        lcd.clear();

        lcd.setCursor(0, 0);
        lcd.print(message);

        displayMaskedPIN(newPIN);
      }
    }

    delay(20);
  }
}

// ============================================================
// REGISTER OR RESET USER PIN
// ============================================================

bool setUserPIN(int id) {

  String firstPIN;
  String secondPIN;

  currentState = ENROLLMENT;

  while (true) {

    Serial.println();
    Serial.println("REGISTER USER PIN.");
    Serial.println("Enter four digits.");
    Serial.println("Press # to confirm.");
    Serial.println("Press * to clear.");

    readFourDigitPIN(
      firstPIN,
      "SET 4-DIGIT PIN"
    );

    readFourDigitPIN(
      secondPIN,
      "CONFIRM 4-DIGIT"
    );

    if (firstPIN == secondPIN) {

      saveUserPIN(id, firstPIN);

      Serial.println("PIN REGISTERED SUCCESSFULLY.");

      Serial.print("USER ID: ");
      Serial.println(id);

      lcd.clear();

      lcd.setCursor(0, 0);
      lcd.print("PIN SAVED");

      lcd.setCursor(0, 1);
      lcd.print("USER ID: ");
      lcd.print(id);

      successBeep();

      delay(1200);

      return true;
    }

    Serial.println("PINS DO NOT MATCH.");

    lcd.clear();

    lcd.setCursor(0, 0);
    lcd.print("PIN NOT MATCH");

    lcd.setCursor(0, 1);
    lcd.print("TRY AGAIN");

    errorBeep();

    delay(1200);
  }
}

// ============================================================
// FINGERPRINT SCANNING
// ============================================================

int scanFingerprint() {

  uint8_t p = finger.getImage();

  if (p == FINGERPRINT_NOFINGER) {
    return 0;
  }

  if (p != FINGERPRINT_OK) {
    return -2;
  }

  p = finger.image2Tz();

  if (p != FINGERPRINT_OK) {
    return -2;
  }

  p = finger.fingerSearch();

  if (p == FINGERPRINT_OK) {
    return finger.fingerID;
  }

  if (p == FINGERPRINT_NOTFOUND) {
    return -1;
  }

  return -2;
}

// ============================================================
// WAIT FOR FINGER REMOVAL
// ============================================================

bool waitForFingerRemoval() {

  unsigned long startTime = millis();

  lcd.clear();

  lcd.setCursor(0, 0);
  lcd.print("REMOVE FINGER");

  while (millis() - startTime < 30000) {

    monitorDoorReed();

    uint8_t p = finger.getImage();

    if (p == FINGERPRINT_NOFINGER) {
      return true;
    }

    delay(50);
  }

  return false;
}

// ============================================================
// WAIT FOR FINGER DURING ENROLLMENT
// ============================================================

bool waitForFingerPresent() {

  unsigned long startTime = millis();

  while (millis() - startTime < 30000) {

    monitorDoorReed();

    uint8_t p = finger.getImage();

    if (p == FINGERPRINT_OK) {
      return true;
    }

    delay(50);
  }

  return false;
}

// ============================================================
// CAPTURE ENROLLMENT FINGER
// ============================================================

bool captureEnrollmentFinger(
  uint8_t slot,
  const char *message
) {

  lcd.clear();

  lcd.setCursor(0, 0);
  lcd.print(message);

  Serial.println(message);

  if (!waitForFingerPresent()) {

    Serial.println("FINGERPRINT TIMEOUT.");

    return false;
  }

  uint8_t p = finger.image2Tz(slot);

  if (p != FINGERPRINT_OK) {

    Serial.print("IMAGE CONVERSION ERROR: ");
    Serial.println(p);

    return false;
  }

  return true;
}

// ============================================================
// FINGERPRINT ENROLLMENT
// ============================================================

bool enrollFingerprint(int id) {

  if (id < 1 || id > MAX_FINGER_ID) {

    Serial.println("INVALID FINGERPRINT ID.");

    return false;
  }

  uint8_t check = finger.loadModel(id);

  if (check == FINGERPRINT_OK) {

    Serial.println("FINGERPRINT ID ALREADY EXISTS.");

    return false;
  }

  Serial.println();
  Serial.println("FINGERPRINT ENROLLMENT STARTED.");

  currentState = ENROLLMENT;

  if (!waitForFingerRemoval()) {

    Serial.println("REMOVE FINGER TIMEOUT.");

    return false;
  }

  if (!captureEnrollmentFinger(
    1,
    "PLACE SAME FINGER"
  )) {

    return false;
  }

  lcd.clear();

  lcd.setCursor(0, 0);
  lcd.print("REMOVE FINGER");

  if (!waitForFingerRemoval()) {

    Serial.println("FINGER REMOVAL TIMEOUT.");

    return false;
  }

  delay(500);

  if (!captureEnrollmentFinger(
    2,
    "PLACE SAME AGAIN"
  )) {

    return false;
  }

  uint8_t p = finger.createModel();

  if (p != FINGERPRINT_OK) {

    Serial.println("FINGERPRINTS DID NOT MATCH.");

    lcd.clear();
    lcd.print("FINGER NO MATCH");

    errorBeep();

    delay(1200);

    return false;
  }

  p = finger.storeModel(id);

  if (p != FINGERPRINT_OK) {

    Serial.println("FINGERPRINT STORAGE FAILED.");

    lcd.clear();
    lcd.print("STORE FAILED");

    errorBeep();

    delay(1200);

    return false;
  }

  Serial.println("FINGERPRINT ENROLLED SUCCESSFULLY.");

  lcd.clear();

  lcd.setCursor(0, 0);
  lcd.print("FINGER SAVED");

  lcd.setCursor(0, 1);
  lcd.print("ID: ");
  lcd.print(id);

  successBeep();

  delay(1200);

  return true;
}

// ============================================================
// RETURN TO FINGERPRINT STANDBY
// ============================================================

void returnToFingerprintStandby(bool requireRemoval) {

  lockRelay();

  currentState = AUTHENTICATION;

  fingerRemovalRequired = requireRemoval;

  lastScanTime = 0;

  pinUserID = 0;

  enteredPIN = "";

  restoreStatusLED();

  lcd.clear();

  lcd.setCursor(0, 0);
  lcd.print("GUARDIAN-X READY");

  lcd.setCursor(0, 1);

  if (requireRemoval) {
    lcd.print("REMOVE YOUR FINGER");
  }
  else {
    lcd.print("PLACE YOUR FINGER");
  }

  Serial.println("FINGERPRINT SCANNING ENABLED.");
}

// ============================================================
// ACCESS DENIED
// ============================================================

void denyAccess(const char *reason) {

  lockRelay();

  currentState = ACCESS_DENIED;

  setRGB(true, false, false);

  enteredPIN = "";

  Serial.println();
  Serial.print("ACCESS DENIED: ");
  Serial.println(reason);

  failedAttempts++;

  lcd.clear();

  lcd.setCursor(0, 0);
  lcd.print("ACCESS DENIED");

  lcd.setCursor(0, 1);
  lcd.print("ATTEMPT: ");
  lcd.print(failedAttempts);
  lcd.print("/");
  lcd.print(MAX_FAILED_ATTEMPTS);

  errorBeep();

  if (failedAttempts >= MAX_FAILED_ATTEMPTS) {

    currentState = LOCKOUT;

    lockoutStartTime = millis();

    lcd.clear();

    lcd.setCursor(0, 0);
    lcd.print("SYSTEM LOCKED");

    lcd.setCursor(0, 1);
    lcd.print("WAIT 10 SECONDS");

    Serial.println("SYSTEM LOCKED FOR 10 SECONDS.");

    setRGB(true, false, false);

    lockoutBeep();
  }
  else {

    deniedStartTime = millis();
  }
}

// ============================================================
// ACCESS GRANTED
// ============================================================

void grantAccess() {

  failedAttempts = 0;

  enteredPIN = "";

  // Authorize door opening
  currentState = ACCESS_GRANTED;

  // Stop an existing reed alarm
  if (doorAlarmActive) {

    noTone(BUZZER_PIN);

    doorAlarmActive = false;

    Serial.println("AUTHORIZED ACCESS.");
    Serial.println("DOOR ALARM DISABLED.");
  }

  unlockRelay();

  setRGB(false, true, false);

  lcd.clear();

  lcd.setCursor(0, 0);
  lcd.print("ACCESS GRANTED");

  lcd.setCursor(0, 1);
  lcd.print("DOOR UNLOCKED");

  Serial.println("ACCESS GRANTED.");
  Serial.println("DOOR UNLOCKED FOR 10 SECONDS.");

  successBeep();

  unlockStartTime = millis();
}

// ============================================================
// FINGERPRINT AUTHENTICATION
// ============================================================

void handleFingerprintAuthentication() {

  if (!sensorReady) {
    return;
  }

  // Wait for finger removal
  if (fingerRemovalRequired) {

    uint8_t p = finger.getImage();

    if (p == FINGERPRINT_NOFINGER) {

      fingerRemovalRequired = false;

      lcd.clear();

      lcd.setCursor(0, 0);
      lcd.print("GUARDIAN-X READY");

      lcd.setCursor(0, 1);
      lcd.print("PLACE YOUR FINGER");

      // Return to OFF while waiting for the next fingerprint.
      restoreStatusLED();

      lastScanTime = millis();
    }

    return;
  }

  if (millis() - lastScanTime < SCAN_INTERVAL) {
    return;
  }

  lastScanTime = millis();

  int result = scanFingerprint();

  if (result == 0 || result == -2) {
    return;
  }

  fingerRemovalRequired = true;

  // Unknown fingerprint
  if (result == -1) {

    denyAccess("UNKNOWN FINGERPRINT");

    return;
  }

  // Matched fingerprint
  pinUserID = result;

  // Show blue and beep once to confirm successful fingerprint matching.
  fingerprintSuccessFeedback();

  Serial.println("FINGERPRINT MATCHED.");

  Serial.print("USER ID: ");
  Serial.println(pinUserID);

  String storedPIN;

  if (!loadUserPIN(pinUserID, storedPIN)) {

    denyAccess("USER PIN NOT REGISTERED");

    return;
  }

  enteredPIN = "";

  currentState = PIN_ENTRY;

  lcd.clear();

  lcd.setCursor(0, 0);
  lcd.print("FINGER MATCHED");

  lcd.setCursor(0, 1);
  lcd.print("ENTER YOUR PIN");

  Serial.println("ENTER YOUR 4-DIGIT PIN.");
}

// ============================================================
// KEYPAD PIN AUTHENTICATION
// ============================================================

void handlePINAuthentication() {

  char key = keypad.getKey();

  if (!key) {
    return;
  }

  if (key >= '0' && key <= '9') {

    if (enteredPIN.length() < PIN_LENGTH) {

      enteredPIN += key;

      lcd.clear();

      lcd.setCursor(0, 0);
      lcd.print("ENTER YOUR PIN");

      displayMaskedPIN(enteredPIN);

      beep(1200, 40);
    }
  }

  else if (key == '*') {

    enteredPIN = "";

    lcd.clear();

    lcd.setCursor(0, 0);
    lcd.print("PIN CLEARED");

    beep(600, 80);

    delay(300);

    lcd.clear();

    lcd.setCursor(0, 0);
    lcd.print("ENTER YOUR PIN");

    displayMaskedPIN(enteredPIN);
  }

  else if (key == '#') {

    if (enteredPIN.length() != PIN_LENGTH) {

      lcd.clear();

      lcd.setCursor(0, 0);
      lcd.print("ENTER 4 DIGITS");

      errorBeep();

      delay(700);

      lcd.clear();

      lcd.setCursor(0, 0);
      lcd.print("ENTER YOUR PIN");

      displayMaskedPIN(enteredPIN);

      return;
    }

    String storedPIN;

    bool pinExists = loadUserPIN(pinUserID, storedPIN);

    if (pinExists && enteredPIN == storedPIN) {

      Serial.println("PIN CORRECT.");

      grantAccess();
    }
    else {

      Serial.println("INCORRECT PIN.");

      denyAccess("INCORRECT PIN");
    }
  }
}

// ============================================================
// SERIAL MONITOR HELP
// ============================================================

void showHelp() {

  Serial.println();
  Serial.println("========== GUARDIAN-X COMMANDS ==========");

  Serial.println("E ID = Enroll fingerprint + PIN");
  Serial.println("P ID = Register/reset PIN");
  Serial.println("D ID = Delete fingerprint + PIN");
  Serial.println("S    = System status");
  Serial.println("H    = Help");

  Serial.println("----------------------------------------");

  Serial.println("Examples: E 1, E 2, P 1, D 1");

  Serial.println("----------------------------------------");

  Serial.println("KEYPAD:");
  Serial.println("# = Confirm PIN");
  Serial.println("* = Clear PIN");

  Serial.println("========================================");
}

// ============================================================
// SYSTEM STATUS
// ============================================================

void showSystemStatus() {

  Serial.println();
  Serial.println("========== SYSTEM STATUS ==========");

  Serial.print("Fingerprint Sensor: ");
  Serial.println(sensorReady ? "CONNECTED" : "NOT CONNECTED");

  if (sensorReady) {

    uint8_t p = finger.getTemplateCount();

    if (p == FINGERPRINT_OK) {

      Serial.print("Registered Fingerprints: ");
      Serial.println(finger.templateCount);
    }
  }

  Serial.print("Failed Attempts: ");
  Serial.println(failedAttempts);

  Serial.print("Reed D0 Raw Reading: ");
  Serial.println(digitalRead(REED_PIN));

  Serial.print("Door: ");
  Serial.println(doorOpen ? "OPEN" : "CLOSED");

  Serial.print("Reed Armed: ");
  Serial.println(doorArmed ? "YES" : "NO");

  Serial.print("Door Alarm: ");
  Serial.println(doorAlarmActive ? "ACTIVE" : "INACTIVE");

  Serial.print("System State: ");

  switch (currentState) {

    case AUTHENTICATION:
      Serial.println("FINGERPRINT SCANNING");
      break;

    case PIN_ENTRY:
      Serial.println("PIN ENTRY");
      break;

    case ACCESS_GRANTED:
      Serial.println("ACCESS GRANTED");
      break;

    case ACCESS_DENIED:
      Serial.println("ACCESS DENIED");
      break;

    case LOCKOUT:
      Serial.println("LOCKOUT");
      break;

    case ENROLLMENT:
      Serial.println("ENROLLMENT");
      break;
  }

  Serial.println("===================================");
}

// ============================================================
// PROCESS SERIAL COMMANDS
// ============================================================

void processSerialCommands() {

  if (!Serial.available()) {
    return;
  }

  String command = Serial.readStringUntil('\n');

  command.trim();
  command.toUpperCase();

  if (command.length() == 0) {
    return;
  }

  if (command == "H") {
    showHelp();
    return;
  }

  if (command == "S") {
    showSystemStatus();
    return;
  }

  if (currentState != AUTHENTICATION) {

    Serial.println("SYSTEM BUSY. WAIT FOR SCANNING.");

    return;
  }

  if (!sensorReady) {

    Serial.println("FINGERPRINT SENSOR NOT READY.");

    return;
  }

  char commandType = command.charAt(0);

  int id = command.substring(1).toInt();

  if (id < 1 || id > MAX_FINGER_ID) {

    Serial.println("INVALID ID. USE 1 TO 127.");

    return;
  }

  // ENROLLMENT
  if (commandType == 'E') {

    Serial.println("STARTING USER ENROLLMENT.");

    bool enrolled = enrollFingerprint(id);

    if (enrolled) {

      setUserPIN(id);

      Serial.println("USER REGISTERED SUCCESSFULLY.");
    }

    returnToFingerprintStandby(true);
  }

  // PIN RESET
  else if (commandType == 'P') {

    uint8_t p = finger.loadModel(id);

    if (p != FINGERPRINT_OK) {

      Serial.println("FINGERPRINT ID NOT FOUND.");

      return;
    }

    setUserPIN(id);

    returnToFingerprintStandby(true);
  }

  // DELETE USER
  else if (commandType == 'D') {

    Serial.print("DELETING USER ID: ");
    Serial.println(id);

    uint8_t p = finger.deleteModel(id);

    if (p == FINGERPRINT_OK) {

      deleteUserPIN(id);

      Serial.println("FINGERPRINT AND PIN DELETED.");

      lcd.clear();
      lcd.print("USER DELETED");

      successBeep();
    }
    else {

      Serial.print("DELETE ERROR: ");
      Serial.println(p);

      errorBeep();
    }

    delay(1000);

    returnToFingerprintStandby(true);
  }

  else {

    Serial.println("UNKNOWN COMMAND. TYPE H.");
  }
}

// ============================================================
// SETUP
// ============================================================

void setup() {

  Serial.begin(9600);
  Serial.setTimeout(1000);

  // Output pins
  pinMode(BUZZER_PIN, OUTPUT);

  pinMode(RED_PIN, OUTPUT);
  pinMode(GREEN_PIN, OUTPUT);
  pinMode(BLUE_PIN, OUTPUT);

  pinMode(RELAY_PIN, OUTPUT);

  // Keep relay locked
  lockRelay();

  // Start with buzzer silent
  noTone(BUZZER_PIN);
  digitalWrite(BUZZER_PIN, LOW);

  // Initial RGB OFF while the system is waiting to start scanning.
  setRGB(false, false, false);

  // LCD initialization
  lcd.begin(16, 2);

  lcd.clear();

  lcd.setCursor(0, 0);
  lcd.print("GUARDIAN-X");

  lcd.setCursor(0, 1);
  lcd.print("INITIALIZING...");

  // Initialize reed sensor safely
  initializeReedSensor();

  // Fingerprint initialization
  finger.begin(57600);

  Serial.println();
  Serial.println("================================");
  Serial.println("GUARDIAN-X SECURITY SYSTEM");
  Serial.println("ARDUINO MEGA 2560");
  Serial.println("================================");

  if (finger.verifyPassword()) {

    sensorReady = true;

    Serial.println("FINGERPRINT SENSOR CONNECTED.");

    finger.getTemplateCount();

    Serial.print("REGISTERED FINGERPRINTS: ");
    Serial.println(finger.templateCount);

    lcd.clear();

    lcd.setCursor(0, 0);
    lcd.print("SENSOR CONNECTED");

    lcd.setCursor(0, 1);
    lcd.print("SYSTEM READY");

    // No startup success beep

    delay(1000);

    showHelp();

    failedAttempts = 0;

    returnToFingerprintStandby(false);
  }

  else {

    sensorReady = false;

    Serial.println("FINGERPRINT SENSOR NOT FOUND.");

    lcd.clear();

    lcd.setCursor(0, 0);
    lcd.print("SENSOR ERROR");

    lcd.setCursor(0, 1);
    lcd.print("CHECK R307");

    setRGB(true, false, false);

    lockRelay();

    noTone(BUZZER_PIN);
  }
}

// ============================================================
// MAIN LOOP
// ============================================================

void loop() {

  // Monitor reed sensor
  monitorDoorReed();

  // Process Serial Monitor commands
  processSerialCommands();

  switch (currentState) {

    // FINGERPRINT SCANNING
    case AUTHENTICATION:

      handleFingerprintAuthentication();

      break;

    // PIN ENTRY
    case PIN_ENTRY:

      handlePINAuthentication();

      break;

    // ACCESS GRANTED
    case ACCESS_GRANTED:

      if (millis() - unlockStartTime >= UNLOCK_TIME) {

        lockRelay();

        Serial.println("DOOR RELAY LOCKED AGAIN.");

        returnToFingerprintStandby(true);
      }

      break;

    // ACCESS DENIED
    case ACCESS_DENIED:

      if (millis() - deniedStartTime >= DENIED_DISPLAY_TIME) {

        returnToFingerprintStandby(true);
      }

      break;

    // LOCKOUT
    case LOCKOUT:

      if (millis() - lockoutStartTime >= LOCKOUT_TIME) {

        failedAttempts = 0;

        Serial.println("LOCKOUT FINISHED.");

        returnToFingerprintStandby(true);
      }

      break;

    // ENROLLMENT
    case ENROLLMENT:

      break;
  }
}