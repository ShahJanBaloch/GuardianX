#include <Adafruit_Fingerprint.h>
Adafruit_Fingerprint finger(&Serial1);

void setup() {
  Serial.begin(115200);
  while (!Serial) {}
  Serial1.begin(57600); // Confirm the R307 baud rate for your module.
  finger.begin(57600);
  if (!finger.verifyPassword()) {
    Serial.println("Fingerprint sensor not found. Check wiring/baud rate.");
    while (1) delay(100);
  }
  Serial.println("Fingerprint enrollment utility ready.");
  Serial.println("Enter a template ID from 1 to 127 in Serial Monitor, then follow prompts.");
}

uint8_t readNumber() {
  while (!Serial.available()) delay(10);
  return (uint8_t)Serial.parseInt();
}

uint8_t enroll(uint8_t id) {
  int p = -1;
  Serial.println("Place finger...");
  while (p != FINGERPRINT_OK) p = finger.getImage();
  p = finger.image2Tz(1); if (p != FINGERPRINT_OK) return p;
  Serial.println("Remove finger..."); delay(1800);
  while (finger.getImage() != FINGERPRINT_NOFINGER) delay(50);
  Serial.println("Place the SAME finger again...");
  p = -1; while (p != FINGERPRINT_OK) p = finger.getImage();
  p = finger.image2Tz(2); if (p != FINGERPRINT_OK) return p;
  p = finger.createModel(); if (p != FINGERPRINT_OK) return p;
  return finger.storeModel(id);
}

void loop() {
  Serial.println("Template ID (1-127):");
  uint8_t id = readNumber();
  if (id < 1 || id > 127) { Serial.println("Invalid ID"); return; }
  uint8_t result = enroll(id);
  if (result == FINGERPRINT_OK) Serial.println("Fingerprint stored. Add this ID to backend with scripts/add_credential.py --type fingerprint --value <ID> --label <Name>");
  else { Serial.print("Enrollment failed, code: "); Serial.println(result); }
  delay(1500);
}
