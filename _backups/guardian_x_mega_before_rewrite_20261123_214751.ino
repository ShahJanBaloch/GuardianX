



//#include <SPI.h>
//#include <MFRC522.h>
//#include <Keypad.h>
//#include <Adafruit_Fingerprint.h>
//#include <Wire.h>
//#include <LiquidCrystal_I2C.h>
//#include <ArduinoJson.h>
//
//#define RFID_SS 53
//#define RFID_RST 49
//#define RELAY_PIN 30
//#define PIR_PIN 31
//#define REED_PIN 32
//#define BUZZER_PIN 33
//#define LED_R 34
//#define LED_G 35
//#define LED_B 36
//#define RELAY_ACTIVE_LOW true
//
//MFRC522 rfid(RFID_SS, RFID_RST);
//Adafruit_Fingerprint finger(&Serial1);
//LiquidCrystal_I2C lcd(0x27, 16, 2);
//
//const byte ROWS = 4, COLS = 4;
//char keys[ROWS][COLS] = {{'1', '2', '3', 'A'}, 
//    {'4', '5', '6', 'B'}, {'7', '8', '9', 'C'}, 
//    {'*', '0', '#', 'D'}
//};
//
//byte rowPins[ROWS] = {22, 23, 24, 25};
//byte colPins[COLS] = {26, 27, 28, 29};
//Keypad keypad = Keypad(makeKeymap(keys), rowPins, colPins, ROWS, COLS);
//String pinBuffer = "";
//unsigned long lastPir = 0, unlockUntil = 0;
//int lastPirState = LOW, lastDoorState = -1;
//
//void sendJson(const char *type, const char *key, const String &value)
//{
//  StaticJsonDocument<256> doc;
//  doc["type"] = type;
//  doc[key] = value;
//  serializeJson(doc, Serial);
//  Serial.println();
//}
//void sendNumber(const char *type, const char *key, int value)
//{
//  StaticJsonDocument<128> doc;
//  doc["type"] = type;
//  doc[key] = value;
//  serializeJson(doc, Serial);
//  Serial.println();
//}
//void sendSensor(const char *name, const String &value)
//{
//  StaticJsonDocument<160> doc;
//  doc["type"] = "sensor";
//  doc["name"] = name;
//  doc["value"] = value;
//  serializeJson(doc, Serial);
//  Serial.println();
//}
//void sendSensorNumber(const char *name, int value)
//{
//  StaticJsonDocument<128> doc;
//  doc["type"] = "sensor";
//  doc["name"] = name;
//  doc["value"] = value;
//  serializeJson(doc, Serial);
//  Serial.println();
//}
//void setRelay(bool unlock)
//{
//  bool level = RELAY_ACTIVE_LOW ? !unlock : unlock;
//  digitalWrite(RELAY_PIN, level ? HIGH : LOW);
//  if (unlock)
//    unlockUntil = millis() + 5000;
//}
//void denyFeedback()
//{
//  digitalWrite(BUZZER_PIN, HIGH);
//  digitalWrite(LED_R, HIGH);
//  digitalWrite(LED_G, LOW);
//  lcd.clear();
//  lcd.print("Access denied");
//  delay(700);
//  digitalWrite(BUZZER_PIN, LOW);
//}
//void processCommand()
//{
//  if (!Serial.available())
//    return;
//  String line = Serial.readStringUntil('\n');
//  line.trim();
//  StaticJsonDocument<256> doc;
//  if (deserializeJson(doc, line))
//    return;
//  const char *cmd = doc["cmd"] | "";
//  if (String(cmd) == "unlock")
//  {
//    int seconds = doc["seconds"] | 5;
//    setRelay(true);
//    unlockUntil = millis() + (unsigned long)seconds * 1000;
//    digitalWrite(LED_G, HIGH);
//    digitalWrite(LED_R, LOW);
//    lcd.clear();
//    lcd.print("Access granted");
//  }
//  else if (String(cmd) == "deny")
//  {
//    denyFeedback();
//  }
//  else if (String(cmd) == "display")
//  {
//    const char *t = doc["text"] | "Ready";
//    lcd.clear();
//    lcd.print(t);
//  }
//}
//void checkRFID()
//{
//  if (!rfid.PICC_IsNewCardPresent() || !rfid.PICC_ReadCardSerial())
//    return;
//  String uid = "";
//  for (byte i = 0; i < rfid.uid.size; i++)
//  {
//    if (rfid.uid.uidByte[i] < 0x10)
//      uid += "0";
//    uid += String(rfid.uid.uidByte[i], HEX);
//  }
//  uid.toUpperCase();
//  sendJson("rfid", "uid", uid);
//  lcd.clear();
//  lcd.print("Checking RFID...");
//  rfid.PICC_HaltA();
//  rfid.PCD_StopCrypto1();
//}
//void checkFingerprint()
//{
//  uint8_t p = finger.getImage();
//  if (p != FINGERPRINT_OK)
//    return;
//  p = finger.image2Tz();
//  if (p != FINGERPRINT_OK)
//    return;
//  p = finger.fingerFastSearch();
//  if (p == FINGERPRINT_OK)
//    sendNumber("fingerprint", "id", finger.fingerID);
//  else
//  {
//    sendNumber("fingerprint", "id", -1);
//  }
//  delay(700);
//}
//void checkKeypad()
//{
//  char key = keypad.getKey();
//  if (!key)
//    return;
//  if (key >= '0' && key <= '9' && pinBuffer.length() < 8)
//  {
//    pinBuffer += key;
//    lcd.setCursor(0, 1);
//    lcd.print("PIN: ");
//    for (int i = 0; i < pinBuffer.length(); i++)
//      lcd.print('*');
//  }
//  else if (key == '*')
//  {
//    pinBuffer = "";
//    lcd.clear();
//    lcd.print("Enter PIN:");
//  }
//  else if (key == '#' && pinBuffer.length())
//  {
//    sendJson("pin", "value", pinBuffer);
//    pinBuffer = "";
//    lcd.clear();
//    lcd.print("Checking PIN...");
//  }
//}
//void setup()
//{
//  Serial.begin(115200);
//  Serial.setTimeout(30);
//  Serial1.begin(57600); // Common R307 default; verify your sensor baud rate.
//  pinMode(RELAY_PIN, OUTPUT);
//  pinMode(PIR_PIN, INPUT);
//  pinMode(REED_PIN, INPUT_PULLUP);
//  pinMode(BUZZER_PIN, OUTPUT);
//  pinMode(LED_R, OUTPUT);
//  pinMode(LED_G, OUTPUT);
//  pinMode(LED_B, OUTPUT);
//  digitalWrite(RELAY_PIN, RELAY_ACTIVE_LOW ? HIGH : LOW);
//  digitalWrite(LED_B, HIGH);
//  SPI.begin();
//  rfid.PCD_Init();
//  finger.begin(57600);
//  lcd.init();
//  lcd.backlight();
//  lcd.print("GUARDIAN-X Ready");
//  delay(1000);
//  lcd.clear();
//  lcd.print("Scan / enter PIN");
//}
//void loop()
//{
//  processCommand();
//  checkRFID();
//  checkFingerprint();
//  checkKeypad();
//  int pir = digitalRead(PIR_PIN);
//  if (pir != lastPirState && millis() - lastPir > 1000)
//  {
//    lastPirState = pir;
//    lastPir = millis();
//    sendSensorNumber("pir", pir);
//  }
//  int door = digitalRead(REED_PIN);
//  if (door != lastDoorState)
//  {
//    lastDoorState = door;
//    sendSensor("door", door == LOW ? String("closed") : String("open"));
//  } // adjust for your reed mounting
//  if (unlockUntil && millis() > unlockUntil)
//  {
//    setRelay(false);
//    unlockUntil = 0;
//    digitalWrite(LED_G, LOW);
//    digitalWrite(LED_B, HIGH);
//    lcd.clear();
//    lcd.print("Door locked");
//  }
//}










/*
  ============================================================
                 GUARDIAN-X SECURITY SYSTEM
                 ARDUINO MEGA 2560
  ============================================================

  FUNCTIONS:
  - R307 fingerprint enrollment
  - Keypad administrator password
  - Personal PIN registration and confirmation
  - EEPROM user storage
  - Fingerprint + PIN authentication
  - Two failed attempts = 10-second lockout
  - LCD 16x2
  - RGB LED
  - Active/passive buzzer
  - PIR motion detection
  - Reed door monitoring
  - Relay door lock

  KEYPAD:
  A = Start administrator registration
  * = Clear entered PIN
  # = Submit

  ADMIN PASSWORD: 2468

  R307:
  TX -> Mega RX1 (19)
  RX -> Mega TX1 (18)

  SERIAL MONITOR: 9600 baud
*/

// ============================================================
// 1. LIBRARIES
// ============================================================

#include <LiquidCrystal.h>
#include <Keypad.h>
#include <Adafruit_Fingerprint.h>
#include <EEPROM.h>
#include <string.h>
#include <stdlib.h>

// ============================================================
// 2. HARDWARE CONFIGURATION
// ============================================================

// Relay: true means relay activates on LOW.
#define RELAY_ACTIVE_LOW true

// RGB: false = common cathode; true = common anode.
#define RGB_COMMON_ANODE false

// Reed switch using INPUT_PULLUP:
// LOW = door closed; HIGH = door open.
#define DOOR_CLOSED_LEVEL LOW

// Buzzer: true = active; false = passive.
#define BUZZER_IS_ACTIVE true

// Administrator password entered through keypad.
const char ADMIN_PASSWORD[] = "2468";

// Timing
const unsigned long UNLOCK_TIME = 5000UL;
const unsigned long LOCKOUT_TIME = 10000UL;
const unsigned long SENSOR_INTERVAL = 50UL;
const unsigned long PIR_WARMUP_TIME = 30000UL;

// PIN settings
const byte MIN_PIN_LENGTH = 4;
const byte MAX_PIN_LENGTH = 8;

// EEPROM settings
const byte MAX_USERS = 20;
const uint16_t EEPROM_MAGIC = 0x5847;

// ============================================================
// 3. PIN DEFINITIONS
// ============================================================

// LCD: RS, E, D4, D5, D6, D7
LiquidCrystal lcd(37, 38, 39, 40, 41, 42);

const byte RELAY_PIN = 36;
const byte PIR_PIN = 30;
const byte REED_PIN = 31;
const byte BUZZER_PIN = 32;

const byte RED_PIN = 33;
const byte GREEN_PIN = 34;
const byte BLUE_PIN = 35;

const byte STATUS_LED = 13;

// ============================================================
// 4. FINGERPRINT SENSOR
// ============================================================

// R307 TX -> Mega D19
// R307 RX -> Mega D18
Adafruit_Fingerprint finger(&Serial1);

bool fingerprintReady = false;

// ============================================================
// 5. KEYPAD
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
// 6. USER DATABASE
// ============================================================

struct UserRecord {
  uint16_t magic;
  uint16_t fingerprintID;
  char name[17];
  char pin[9];
};

UserRecord currentUser;

// ============================================================
// 7. SYSTEM STATES
// ============================================================

enum SystemState {
  WAIT_FINGER,
  WAIT_FINGER_REMOVE,
  WAIT_PIN,
  DOOR_UNLOCKED,
  LOCKOUT,

  ADMIN_PASSWORD_ENTRY,

  ENROLL_FIRST_FINGER,
  ENROLL_REMOVE_FINGER,
  ENROLL_SECOND_FINGER,

  ENROLL_PIN_FIRST,
  ENROLL_PIN_CONFIRM
};

SystemState systemState = WAIT_FINGER;

// ============================================================
// 8. GLOBAL VARIABLES
// ============================================================

byte failedAttempts = 0;

bool adminEntryActive = false;
bool doorUnlocked = false;
bool alarmActive = false;

bool previousPIRState = false;
bool previousDoorClosed = true;

unsigned long unlockStartedAt = 0;
unsigned long lockoutStartedAt = 0;
unsigned long lastSensorCheck = 0;
unsigned long pirReadyAt = 0;

unsigned long beepUntil = 0;
unsigned int beepFrequency = 2000;

uint16_t pendingFingerprintID = 0;

char pendingName[17] = "Admin";

char pinBuffer[9] = "";
char firstPIN[9] = "";
char adminBuffer[9] = "";

byte pinLength = 0;
byte adminLength = 0;

int activeEEPROMslot = -1;

// ============================================================
// 9. RGB FUNCTIONS
// ============================================================

void setRGB(bool red, bool green, bool blue) {

  if (RGB_COMMON_ANODE) {

    digitalWrite(RED_PIN, red ? LOW : HIGH);
    digitalWrite(GREEN_PIN, green ? LOW : HIGH);
    digitalWrite(BLUE_PIN, blue ? LOW : HIGH);

  } else {

    digitalWrite(RED_PIN, red ? HIGH : LOW);
    digitalWrite(GREEN_PIN, green ? HIGH : LOW);
    digitalWrite(BLUE_PIN, blue ? HIGH : LOW);
  }
}

void rgbOff() {
  setRGB(false, false, false);
}

void showWaiting() {
  setRGB(false, false, true);
}

void showSuccess() {
  setRGB(false, true, false);
}

void showFailure() {
  setRGB(true, false, false);
}

// ============================================================
// 10. BUZZER FUNCTIONS
// ============================================================

void beep(unsigned int frequency, unsigned long duration) {

  beepFrequency = frequency;
  beepUntil = millis() + duration;
}

void updateBuzzer() {

  if (alarmActive) {

    if (BUZZER_IS_ACTIVE) {
      digitalWrite(BUZZER_PIN, HIGH);
    } else {
      tone(BUZZER_PIN, 2500);
    }

    return;
  }

  if ((long)(millis() - beepUntil) < 0) {

    if (BUZZER_IS_ACTIVE) {
      digitalWrite(BUZZER_PIN, HIGH);
    } else {
      tone(BUZZER_PIN, beepFrequency);
    }

  } else {

    digitalWrite(BUZZER_PIN, LOW);

    if (!BUZZER_IS_ACTIVE) {
      noTone(BUZZER_PIN);
    }
  }
}

void startAlarm() {

  alarmActive = true;

  Serial.println(F("[ALARM] Security alarm activated."));
}

void stopAlarm() {

  alarmActive = false;

  digitalWrite(BUZZER_PIN, LOW);

  if (!BUZZER_IS_ACTIVE) {
    noTone(BUZZER_PIN);
  }

  Serial.println(F("[ALARM] Security alarm stopped."));
}

// ============================================================
// 11. LCD FUNCTIONS
// ============================================================

void showLCD(const char *line1, const char *line2) {

  lcd.clear();

  lcd.setCursor(0, 0);
  lcd.print(line1);

  lcd.setCursor(0, 1);
  lcd.print(line2);
}

void showFingerprintPrompt() {

  showWaiting();

  showLCD("GUARDIAN-X READY", "Scan Fingerprint");
}

void showPinPrompt() {

  showLCD("Fingerprint OK", "Enter PIN: ");
}

// ============================================================
// 12. RELAY FUNCTIONS
// ============================================================

void setDoorLock(bool unlock) {

  doorUnlocked = unlock;

  bool relayLevel;

  if (RELAY_ACTIVE_LOW) {
    relayLevel = unlock ? LOW : HIGH;
  } else {
    relayLevel = unlock ? HIGH : LOW;
  }

  digitalWrite(RELAY_PIN, relayLevel);

  digitalWrite(STATUS_LED, unlock ? HIGH : LOW);

  if (unlock) {
    Serial.println(F("[DOOR] UNLOCKED"));
  } else {
    Serial.println(F("[DOOR] LOCKED"));
  }
}

// ============================================================
// 13. EEPROM DATABASE FUNCTIONS
// ============================================================

int getEEPROMAddress(byte slot) {

  return slot * sizeof(UserRecord);
}

bool isValidRecord(const UserRecord &record) {

  if (record.magic != EEPROM_MAGIC) {
    return false;
  }

  if (record.fingerprintID == 0) {
    return false;
  }

  if (record.name[0] == '\0') {
    return false;
  }

  if (record.pin[0] == '\0') {
    return false;
  }

  return true;
}

int findUserSlot(uint16_t fingerprintID) {

  for (byte i = 0; i < MAX_USERS; i++) {

    UserRecord record;

    EEPROM.get(getEEPROMAddress(i), record);

    if (isValidRecord(record) &&
        record.fingerprintID == fingerprintID) {

      return i;
    }
  }

  return -1;
}

int findEmptySlot() {

  for (byte i = 0; i < MAX_USERS; i++) {

    UserRecord record;

    EEPROM.get(getEEPROMAddress(i), record);

    if (!isValidRecord(record)) {
      return i;
    }
  }

  return -1;
}

uint16_t getNextFingerprintID() {

  for (uint16_t id = 1; id <= 127; id++) {

    if (findUserSlot(id) == -1) {
      return id;
    }
  }

  return 0;
}

bool saveUser(
  uint16_t fingerprintID,
  const char *name,
  const char *pin
) {

  int slot = findUserSlot(fingerprintID);

  if (slot < 0) {
    slot = findEmptySlot();
  }

  if (slot < 0) {

    Serial.println(F("[EEPROM] No free user slots."));

    return false;
  }

  UserRecord record;

  memset(&record, 0, sizeof(record));

  record.magic = EEPROM_MAGIC;
  record.fingerprintID = fingerprintID;

  strncpy(record.name, name, sizeof(record.name) - 1);
  strncpy(record.pin, pin, sizeof(record.pin) - 1);

  EEPROM.put(getEEPROMAddress(slot), record);

  Serial.print(F("[EEPROM] User saved. Slot: "));
  Serial.println(slot);

  return true;
}

bool loadUser(uint16_t fingerprintID, UserRecord &record) {

  int slot = findUserSlot(fingerprintID);

  if (slot < 0) {
    return false;
  }

  EEPROM.get(getEEPROMAddress(slot), record);

  return isValidRecord(record);
}

// ============================================================
// 14. PIN FUNCTIONS
// ============================================================

void clearPIN() {

  memset(pinBuffer, 0, sizeof(pinBuffer));

  pinLength = 0;
}

void addPINCharacter(char key) {

  if (pinLength < MAX_PIN_LENGTH) {

    pinBuffer[pinLength] = key;

    pinLength++;

    pinBuffer[pinLength] = '\0';
  }
}

void displayPINStars() {

  lcd.setCursor(0, 1);

  lcd.print("PIN: ");

  for (byte i = 0; i < pinLength; i++) {
    lcd.print('*');
  }

  lcd.print("        ");
}

void clearAdminPIN() {

  memset(adminBuffer, 0, sizeof(adminBuffer));

  adminLength = 0;
}

// ============================================================
// 15. START ADMINISTRATOR ENROLLMENT
// ============================================================

void startAdminEnrollment() {

  pendingFingerprintID = getNextFingerprintID();

  if (pendingFingerprintID == 0) {

    showLCD("REGISTRATION", "No Free ID");

    beep(1500, 500);

    systemState = WAIT_FINGER;

    return;
  }

  // The new ID is not linked to an EEPROM user yet.
  // Delete any leftover template occupying this unused ID.
  finger.deleteModel(pendingFingerprintID);

  strcpy(pendingName, "Admin");

  clearPIN();

  memset(firstPIN, 0, sizeof(firstPIN));

  Serial.print(F("[ENROLL] New fingerprint ID: "));
  Serial.println(pendingFingerprintID);

  showWaiting();

  showLCD("ADMIN ENROLLMENT", "Place Finger");

  systemState = ENROLL_FIRST_FINGER;
}

// ============================================================
// 16. ADMIN PASSWORD THROUGH KEYPAD
// ============================================================

void processAdminPassword() {

  char key = keypad.getKey();

  if (!key) {
    return;
  }

  if (key == '*') {

    clearAdminPIN();

    showLCD("ADMIN PASSWORD", "Enter Password:");

    return;
  }

  if (key == '#') {

    adminBuffer[adminLength] = '\0';

    if (strcmp(adminBuffer, ADMIN_PASSWORD) == 0) {

      Serial.println(F("[ADMIN] Authentication successful."));

      clearAdminPIN();

      startAdminEnrollment();

    } else {

      Serial.println(F("[ADMIN] Incorrect password."));

      showFailure();

      beep(1800, 500);

      showLCD("WRONG PASSWORD", "Try Again");

      clearAdminPIN();

      systemState = WAIT_FINGER_REMOVE;
    }

    return;
  }

  if (key >= '0' && key <= '9') {

    if (adminLength < MAX_PIN_LENGTH) {

      adminBuffer[adminLength++] = key;

      adminBuffer[adminLength] = '\0';

      lcd.setCursor(0, 1);

      lcd.print("PIN: ");

      for (byte i = 0; i < adminLength; i++) {
        lcd.print('*');
      }

      lcd.print("        ");
    }
  }
}

// ============================================================
// 17. FINGERPRINT ENROLLMENT
// ============================================================

void processEnrollment() {

  uint8_t result;

  switch (systemState) {

    case ENROLL_FIRST_FINGER:

      result = finger.getImage();

      if (result == FINGERPRINT_NOFINGER) {
        return;
      }

      if (result != FINGERPRINT_OK) {
        return;
      }

      result = finger.image2Tz(1);

      if (result != FINGERPRINT_OK) {

        showLCD("IMAGE ERROR", "Try Again");

        beep(1500, 300);

        systemState = ENROLL_FIRST_FINGER;

        return;
      }

      showLCD("FIRST SCAN OK", "Remove Finger");

      Serial.println(F("[ENROLL] First scan completed."));

      systemState = ENROLL_REMOVE_FINGER;

      break;

    case ENROLL_REMOVE_FINGER:

      result = finger.getImage();

      if (result == FINGERPRINT_NOFINGER) {

        showLCD("SCAN AGAIN", "Same Finger");

        systemState = ENROLL_SECOND_FINGER;
      }

      break;

    case ENROLL_SECOND_FINGER:

      result = finger.getImage();

      if (result == FINGERPRINT_NOFINGER) {
        return;
      }

      if (result != FINGERPRINT_OK) {
        return;
      }

      result = finger.image2Tz(2);

      if (result != FINGERPRINT_OK) {

        showLCD("SECOND SCAN", "Failed");

        beep(1500, 300);

        systemState = ENROLL_FIRST_FINGER;

        return;
      }

      result = finger.createModel();

      if (result != FINGERPRINT_OK) {

        showLCD("FINGER MISMATCH", "Start Again");

        Serial.println(F("[ENROLL] Fingerprints did not match."));

        systemState = ENROLL_FIRST_FINGER;

        return;
      }

      result = finger.storeModel(pendingFingerprintID);

      if (result != FINGERPRINT_OK) {

        showLCD("TEMPLATE ERROR", "Not Stored");

        Serial.println(F("[ENROLL] R307 storage failed."));

        systemState = WAIT_FINGER_REMOVE;

        return;
      }

      Serial.println(F("[ENROLL] Fingerprint stored in R307."));

      showSuccess();

      showLCD("FINGER SAVED", "Create Your PIN");

      clearPIN();

      systemState = ENROLL_PIN_FIRST;

      break;

    default:
      break;
  }
}

// ============================================================
// 18. ENROLLMENT PIN REGISTRATION
// ============================================================

void processEnrollmentPIN(bool confirming) {

  char key = keypad.getKey();

  if (!key) {
    return;
  }

  if (key == '*') {

    clearPIN();

    if (confirming) {
      showLCD("CONFIRM PIN", "Enter Again:");
    } else {
      showLCD("CREATE YOUR PIN", "Enter PIN:");
    }

    return;
  }

  if (key == '#') {

    if (pinLength < MIN_PIN_LENGTH) {

      showLCD("PIN TOO SHORT", "Minimum 4 digits");

      beep(1500, 300);

      clearPIN();

      return;
    }

    if (!confirming) {

      strcpy(firstPIN, pinBuffer);

      clearPIN();

      showLCD("CONFIRM PIN", "Enter Again:");

      systemState = ENROLL_PIN_CONFIRM;

    } else {

      if (strcmp(firstPIN, pinBuffer) != 0) {

        showLCD("PIN MISMATCH", "Try Again");

        beep(1500, 500);

        clearPIN();

        memset(firstPIN, 0, sizeof(firstPIN));

        systemState = ENROLL_PIN_FIRST;

        showLCD("CREATE YOUR PIN", "Enter PIN:");

        return;
      }

      if (saveUser(
            pendingFingerprintID,
            pendingName,
            pinBuffer
          )) {

        Serial.println(F("[ENROLL] Registration successful."));

        showSuccess();

        beep(2200, 500);

        showLCD("REGISTRATION OK", "Welcome Admin");

        systemState = WAIT_FINGER_REMOVE;

        clearPIN();

        memset(firstPIN, 0, sizeof(firstPIN));

      } else {

        // Remove template if its user record could not be saved.
        finger.deleteModel(pendingFingerprintID);

        showLCD("EEPROM ERROR", "Registration Failed");

        systemState = WAIT_FINGER_REMOVE;
      }
    }

    return;
  }

  if (key >= '0' && key <= '9') {

    addPINCharacter(key);

    displayPINStars();
  }
}

// ============================================================
// 19. AUTHENTICATION FAILURE
// ============================================================

void registerFailure(const char *reason) {

  failedAttempts++;

  Serial.print(F("[AUTH] FAILED: "));
  Serial.println(reason);

  showFailure();

  beep(1800, 500);

  if (failedAttempts >= 2) {

    lockoutStartedAt = millis();

    systemState = LOCKOUT;

    showLCD("ACCESS BLOCKED", "Wait 10 Seconds");

    Serial.println(F("[AUTH] Lockout for 10 seconds."));

  } else {

    showLCD("ACCESS DENIED", "Try Again");

    systemState = WAIT_FINGER_REMOVE;
  }
}

// ============================================================
// 20. FINGERPRINT AUTHENTICATION
// ============================================================

void processAuthenticationFingerprint() {

  uint8_t result = finger.getImage();

  if (result == FINGERPRINT_NOFINGER) {
    return;
  }

  if (result != FINGERPRINT_OK) {
    return;
  }

  result = finger.image2Tz();

  if (result != FINGERPRINT_OK) {

    registerFailure("Fingerprint image error");

    return;
  }

  result = finger.fingerSearch();

  if (result != FINGERPRINT_OK) {

    registerFailure("Fingerprint not recognized");

    return;
  }

  uint16_t foundID = finger.fingerID;

  Serial.print(F("[FINGERPRINT] ID: "));
  Serial.println(foundID);

  if (!loadUser(foundID, currentUser)) {

    registerFailure("No registered user record");

    return;
  }

  clearPIN();

  showPinPrompt();

  systemState = WAIT_PIN;
}

// ============================================================
// 21. PIN AUTHENTICATION
// ============================================================

void processPINAuthentication() {

  char key = keypad.getKey();

  if (!key) {
    return;
  }

  if (key == '*') {

    clearPIN();

    showPinPrompt();

    return;
  }

  if (key == '#') {

    if (pinLength < MIN_PIN_LENGTH) {

      showLCD("PIN TOO SHORT", "Try Again");

      beep(1500, 300);

      clearPIN();

      showPinPrompt();

      return;
    }

    if (strcmp(pinBuffer, currentUser.pin) == 0) {

      clearPIN();

      // Correct PIN: grant access.
      failedAttempts = 0;

      showSuccess();

      char line1[17];
      char line2[17];

      snprintf(
        line1,
        sizeof(line1),
        "Welcome %.10s",
        currentUser.name
      );

      snprintf(
        line2,
        sizeof(line2),
        "Finger ID: %u",
        currentUser.fingerprintID
      );

      showLCD(line1, line2);

      Serial.print(F("[ACCESS] GRANTED: "));
      Serial.println(currentUser.name);

      beep(2200, 500);

      setDoorLock(true);

      unlockStartedAt = millis();

      systemState = DOOR_UNLOCKED;

    } else {

      clearPIN();

      registerFailure("Incorrect PIN");
    }

    return;
  }

  if (key >= '0' && key <= '9') {

    addPINCharacter(key);

    displayPINStars();
  }
}

// ============================================================
// 22. DOOR AND PIR MONITORING
// ============================================================

bool isDoorClosed() {

  return digitalRead(REED_PIN) == DOOR_CLOSED_LEVEL;
}

void monitorSensors() {

  if (millis() - lastSensorCheck < SENSOR_INTERVAL) {
    return;
  }

  lastSensorCheck = millis();

  // ---------------- PIR SENSOR ----------------

  if (millis() >= pirReadyAt) {

    bool motionDetected = digitalRead(PIR_PIN) == HIGH;

    if (motionDetected != previousPIRState) {

      previousPIRState = motionDetected;

      if (motionDetected) {

        Serial.println(F("[PIR] MOTION DETECTED"));

        // Short audible notification, unless alarm is active.
        if (!alarmActive) {
          beep(1200, 150);
        }

      } else {

        Serial.println(F("[PIR] Motion cleared."));
      }
    }
  }

  // ---------------- REED SENSOR ----------------

  bool doorClosed = isDoorClosed();

  if (doorClosed != previousDoorClosed) {

    previousDoorClosed = doorClosed;

    if (doorClosed) {

      Serial.println(F("[DOOR] Door CLOSED"));

      if (alarmActive) {
        stopAlarm();
      }

    } else {

      Serial.println(F("[DOOR] Door OPEN"));

      if (!doorUnlocked) {

        Serial.println(F("[SECURITY] UNAUTHORIZED DOOR OPENING"));

        showFailure();

        startAlarm();
      }
    }
  }
}

// ============================================================
// 23. SYSTEM TIMERS
// ============================================================

void updateSystemTimers() {

  // Door unlock timeout
  if (systemState == DOOR_UNLOCKED) {

    if (millis() - unlockStartedAt >= UNLOCK_TIME) {

      setDoorLock(false);

      Serial.println(F("[ACCESS] Door relocked."));

      if (!isDoorClosed()) {

        showFailure();

        startAlarm();

        showLCD("WARNING", "Close The Door");

      } else {

        showFingerprintPrompt();
      }

      systemState = WAIT_FINGER_REMOVE;
    }
  }

  // Two failed attempts: 10-second lockout
  if (systemState == LOCKOUT) {

    if (millis() - lockoutStartedAt >= LOCKOUT_TIME) {

      failedAttempts = 0;

      Serial.println(F("[AUTH] Lockout finished."));

      showLCD("LOCKOUT ENDED", "Scan Finger");

      systemState = WAIT_FINGER_REMOVE;
    }
  }
}

// ============================================================
// 24. KEYPAD ADMINISTRATION
// ============================================================

void processKeypadAdministrator() {

  char key = keypad.getKey();

  if (!key) {
    return;
  }

  if (key == 'A') {

    clearAdminPIN();

    showLCD("ADMIN PASSWORD", "Enter Password:");

    systemState = ADMIN_PASSWORD_ENTRY;

    Serial.println(F("[ADMIN] Password entry started."));

    return;
  }
}

// ============================================================
// 25. STARTUP HARDWARE TEST
// ============================================================

void startupOutputTest() {

  Serial.println(F("[TEST] RGB red"));

  setRGB(true, false, false);
  delay(250);

  Serial.println(F("[TEST] RGB green"));

  setRGB(false, true, false);
  delay(250);

  Serial.println(F("[TEST] RGB blue"));

  setRGB(false, false, true);
  delay(250);

  rgbOff();

  Serial.println(F("[TEST] Buzzer"));

  beep(2000, 250);

  unsigned long startTime = millis();

  while (millis() - startTime < 300) {
    updateBuzzer();
  }

  digitalWrite(BUZZER_PIN, LOW);

  if (!BUZZER_IS_ACTIVE) {
    noTone(BUZZER_PIN);
  }

  Serial.println(F("[TEST] Output test completed."));
}

// ============================================================
// 26. SETUP
// ============================================================

void setup() {

  Serial.begin(9600);

  Serial.println();
  Serial.println(F("================================"));
  Serial.println(F("      GUARDIAN-X SYSTEM"));
  Serial.println(F("================================"));

  // Set safe relay output before enabling the output pin.
  digitalWrite(
    RELAY_PIN,
    RELAY_ACTIVE_LOW ? HIGH : LOW
  );

  pinMode(RELAY_PIN, OUTPUT);

  pinMode(RED_PIN, OUTPUT);
  pinMode(GREEN_PIN, OUTPUT);
  pinMode(BLUE_PIN, OUTPUT);

  pinMode(BUZZER_PIN, OUTPUT);
  pinMode(STATUS_LED, OUTPUT);

  pinMode(PIR_PIN, INPUT);
  pinMode(REED_PIN, INPUT_PULLUP);

  setDoorLock(false);

  rgbOff();

  digitalWrite(BUZZER_PIN, LOW);

  // LCD
  lcd.begin(16, 2);

  showLCD("GUARDIAN-X", "Starting...");

  // Output test
  startupOutputTest();

  // R307
  Serial1.begin(57600);

  finger.begin(57600);

  if (finger.verifyPassword()) {

    fingerprintReady = true;

    Serial.println(F("[R307] Sensor connected."));

    finger.getTemplateCount();

    Serial.print(F("[R307] Stored templates: "));
    Serial.println(finger.templateCount);

  } else {

    fingerprintReady = false;

    Serial.println(F("[R307] SENSOR NOT DETECTED."));
  }

  // Sensor initial readings
  previousPIRState = digitalRead(PIR_PIN) == HIGH;

  previousDoorClosed = isDoorClosed();

  pirReadyAt = millis() + PIR_WARMUP_TIME;

  if (fingerprintReady) {

    showFingerprintPrompt();

  } else {

    showFailure();

    showLCD("R307 ERROR", "Check Wiring");
  }

  Serial.println(F("[SYSTEM] Ready."));
  Serial.println(F("[KEYPAD] Press A to register administrator."));
  Serial.println(F("[KEYPAD] Admin password: 2468"));
  Serial.println(F("[SYSTEM] PIR warm-up: 30 seconds."));
}

// ============================================================
// 27. MAIN LOOP
// ============================================================

void loop() {

  // Always monitor sensors and timers.
  monitorSensors();

  updateSystemTimers();

  updateBuzzer();

  switch (systemState) {

    case WAIT_FINGER:

      if (!fingerprintReady) {
        break;
      }

      processKeypadAdministrator();

      if (systemState == WAIT_FINGER) {
        processAuthenticationFingerprint();
      }

      break;

    case WAIT_FINGER_REMOVE: {

      if (!fingerprintReady) {
        break;
      }

      uint8_t result = finger.getImage();

      if (result == FINGERPRINT_NOFINGER) {

        if (systemState == WAIT_FINGER_REMOVE) {

          showFingerprintPrompt();

          systemState = WAIT_FINGER;
        }
      }

      break;
    }

    case WAIT_PIN:

      processPINAuthentication();

      break;

    case DOOR_UNLOCKED:

      // Main loop continues monitoring sensors and timer.
      break;

    case LOCKOUT:

      // Authentication disabled until the timer expires.
      break;

    case ADMIN_PASSWORD_ENTRY:

      processAdminPassword();

      break;

    case ENROLL_FIRST_FINGER:
    case ENROLL_REMOVE_FINGER:
    case ENROLL_SECOND_FINGER:

      if (fingerprintReady) {
        processEnrollment();
      }

      break;

    case ENROLL_PIN_FIRST:

      processEnrollmentPIN(false);

      break;

    case ENROLL_PIN_CONFIRM:

      processEnrollmentPIN(true);

      break;
  }
}
