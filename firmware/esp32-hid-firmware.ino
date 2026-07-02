/**
 * ESP32 Agent v1.0 — HID Firmware
 * ================================
 * Target: ESP32-S3-Touch-LCD-3.5B (Waveshare)
 * 
 * Features:
 *   - Full HID protocol: PING, MOVE, CLICK, PRESS, RELEASE, STR, KEY, COMBO, WAIT
 *   - AXP2101 PMU backlight control (I2C SDA=8, SCL=7)
 *   - USB CDC Serial @ 115200 8N1
 *   - TinyUSB HID composite (Keyboard + Mouse)
 * 
 * Protocol (text-based, \n terminated):
 *   PING          → PONG
 *   M:dx,dy       → Mouse move relative
 *   CLICK:btn     → Mouse click (left/right/middle)
 *   PRESS:btn     → Mouse press (hold)
 *   RELEASE:btn   → Mouse release
 *   STR:text      → Keyboard type
 *   K:key         → Special key (enter/esc/tab/...)
 *   C:mod+key     → Combo keys (ctrl+c, win+r, ...)
 *   WAIT:ms       → Delay milliseconds
 *   INFO          → Chip info dump
 *   LED:on|off    → Backlight control
 * 
 * Compile FQBN:
 *   esp32:esp32:esp32s3:USBMode=default,CDCOnBoot=cdc,FlashMode=qio,
 *   FlashSize=16M,PartitionScheme=app3M_fat9M_16MB,PSRAM=opi,CPUFreq=240,
 *   UploadSpeed=115200
 */

#include <Arduino.h>
#include <Wire.h>

// ===== HID (TinyUSB mode — USBMode=default) =====
#include "USB.h"
#include <USBHIDKeyboard.h>
#include <USBHIDMouse.h>

USBHIDKeyboard KB;
USBHIDMouse    MS;

// ===== AXP2101 Power Management =====
#include "XPowersLib.h"
XPowersAXP2101 power;

// I2C pins (3.5B官方確認: SDA=8, SCL=7)
#define I2C_SDA  8
#define I2C_SCL  7

// LCD Backlight GPIO fallback
#define LCD_BL   46

// ===== Serial Protocol =====
#define CMD_BUF_SIZE 256
char cmd_buf[CMD_BUF_SIZE];
int  cmd_idx = 0;

// ===== Boot indicator =====
#define LED_BUILTIN 21  // Onboard LED (if present)

// ═══════════════════════════════════════════
// Protocol Handlers
// ═══════════════════════════════════════════

void handlePING() {
  Serial.println("PONG");
}

void handleMOVE(char* args) {
  // Format: M:dx,dy[,wheel]
  int dx = 0, dy = 0, wheel = 0;
  int n = sscanf(args, "%d,%d,%d", &dx, &dy, &wheel);
  if (n >= 2) {
    MS.move(dx, dy);
    if (n >= 3 && wheel != 0) {
      MS.move(0, 0, wheel);
    }
    Serial.println("OK");
  } else {
    Serial.println("ERR:invalid MOVE format (M:dx,dy[,wheel])");
  }
}

void handleCLICK(char* args) {
  // Format: CLICK:btn
  if (strcmp(args, "left") == 0) {
    MS.click(MOUSE_LEFT);
  } else if (strcmp(args, "right") == 0) {
    MS.click(MOUSE_RIGHT);
  } else if (strcmp(args, "middle") == 0) {
    MS.click(MOUSE_MIDDLE);
  } else {
    Serial.println("ERR:unknown button (left/right/middle)");
    return;
  }
  Serial.println("OK");
}

void handlePRESS(char* args) {
  if (strcmp(args, "left") == 0) {
    MS.press(MOUSE_LEFT);
  } else if (strcmp(args, "right") == 0) {
    MS.press(MOUSE_RIGHT);
  } else if (strcmp(args, "middle") == 0) {
    MS.press(MOUSE_MIDDLE);
  } else {
    Serial.println("ERR:unknown button");
    return;
  }
  Serial.println("OK");
}

void handleRELEASE(char* args) {
  if (strcmp(args, "left") == 0) {
    MS.release(MOUSE_LEFT);
  } else if (strcmp(args, "right") == 0) {
    MS.release(MOUSE_RIGHT);
  } else if (strcmp(args, "middle") == 0) {
    MS.release(MOUSE_MIDDLE);
  } else {
    Serial.println("ERR:unknown button");
    return;
  }
  Serial.println("OK");
}

void handleSTR(char* text) {
  if (strlen(text) == 0) {
    Serial.println("ERR:empty STR");
    return;
  }
  KB.print(text);
  Serial.println("OK");
}

void handleKEY(char* key) {
  uint8_t k = 0;
  
  // Map key strings to HID keycodes
  if (strcmp(key, "enter") == 0)        k = KEY_RETURN;
  else if (strcmp(key, "esc") == 0)     k = KEY_ESC;
  else if (strcmp(key, "tab") == 0)     k = KEY_TAB;
  else if (strcmp(key, "space") == 0)   k = ' ';
  else if (strcmp(key, "backspace") == 0) k = KEY_BACKSPACE;
  else if (strcmp(key, "delete") == 0)  k = KEY_DELETE;
  else if (strcmp(key, "home") == 0)    k = KEY_HOME;
  else if (strcmp(key, "end") == 0)     k = KEY_END;
  else if (strcmp(key, "pageup") == 0)  k = KEY_PAGE_UP;
  else if (strcmp(key, "pagedown") == 0) k = KEY_PAGE_DOWN;
  else if (strcmp(key, "up") == 0)      k = KEY_UP_ARROW;
  else if (strcmp(key, "down") == 0)    k = KEY_DOWN_ARROW;
  else if (strcmp(key, "left") == 0)    k = KEY_LEFT_ARROW;
  else if (strcmp(key, "right") == 0)   k = KEY_RIGHT_ARROW;
  else if (strcmp(key, "f1") == 0)      k = KEY_F1;
  else if (strcmp(key, "f2") == 0)      k = KEY_F2;
  else if (strcmp(key, "f3") == 0)      k = KEY_F3;
  else if (strcmp(key, "f4") == 0)      k = KEY_F4;
  else if (strcmp(key, "f5") == 0)      k = KEY_F5;
  else if (strcmp(key, "f6") == 0)      k = KEY_F6;
  else if (strcmp(key, "f7") == 0)      k = KEY_F7;
  else if (strcmp(key, "f8") == 0)      k = KEY_F8;
  else if (strcmp(key, "f9") == 0)      k = KEY_F9;
  else if (strcmp(key, "f10") == 0)     k = KEY_F10;
  else if (strcmp(key, "f11") == 0)     k = KEY_F11;
  else if (strcmp(key, "f12") == 0)     k = KEY_F12;
  else if (strcmp(key, "capslock") == 0) k = KEY_CAPS_LOCK;
  else if (strcmp(key, "prtscr") == 0)  k = KEY_PRINT_SCREEN;
  else if (strlen(key) == 1)            k = key[0];  // single char
  
  if (k == 0) {
    Serial.printf("ERR:unknown key: %s\n", key);
    return;
  }
  
  KB.write(k);
  Serial.println("OK");
}

void handleCOMBO(char* args) {
  // Format: C:mod+key  (e.g. C:ctrl+c, C:win+r, C:alt+f4)
  char* plus = strchr(args, '+');
  if (!plus) {
    Serial.println("ERR:invalid COMBO format (C:mod+key)");
    return;
  }
  
  *plus = '\0';
  char* mod_str = args;
  char* key_str = plus + 1;
  
  // Parse modifier
  uint8_t modifier = 0;
  if (strcmp(mod_str, "ctrl") == 0)       modifier = KEY_LEFT_CTRL;
  else if (strcmp(mod_str, "shift") == 0) modifier = KEY_LEFT_SHIFT;
  else if (strcmp(mod_str, "alt") == 0)   modifier = KEY_LEFT_ALT;
  else if (strcmp(mod_str, "win") == 0 || 
           strcmp(mod_str, "gui") == 0 || 
           strcmp(mod_str, "cmd") == 0 ||
           strcmp(mod_str, "meta") == 0 ||
           strcmp(mod_str, "super") == 0) modifier = KEY_LEFT_GUI;
  else {
    Serial.printf("ERR:unknown modifier: %s\n", mod_str);
    return;
  }
  
  // Parse key
  uint8_t k = 0;
  if (strlen(key_str) == 1) {
    k = key_str[0];
  } else {
    // Map special keys
    if (strcmp(key_str, "enter") == 0)        k = KEY_RETURN;
    else if (strcmp(key_str, "esc") == 0)     k = KEY_ESC;
    else if (strcmp(key_str, "tab") == 0)     k = KEY_TAB;
    else if (strcmp(key_str, "space") == 0)   k = ' ';
    else if (strcmp(key_str, "backspace") == 0) k = KEY_BACKSPACE;
    else if (strcmp(key_str, "delete") == 0)  k = KEY_DELETE;
    else if (strcmp(key_str, "f4") == 0)      k = KEY_F4;
    else if (strcmp(key_str, "up") == 0)      k = KEY_UP_ARROW;
    else if (strcmp(key_str, "down") == 0)    k = KEY_DOWN_ARROW;
    else if (strcmp(key_str, "left") == 0)    k = KEY_LEFT_ARROW;
    else if (strcmp(key_str, "right") == 0)   k = KEY_RIGHT_ARROW;
  }
  
  if (k == 0) {
    Serial.printf("ERR:unknown combo key: %s\n", key_str);
    return;
  }
  
  KB.press(modifier);
  KB.write(k);
  KB.release(modifier);
  Serial.println("OK");
}

void handleWAIT(char* args) {
  int ms = atoi(args);
  if (ms <= 0) {
    Serial.println("ERR:invalid WAIT value");
    return;
  }
  if (ms > 30000) {
    Serial.println("ERR:WAIT max 30000ms");
    return;
  }
  delay(ms);
  Serial.println("OK");
}

void handleINFO() {
  Serial.println("=== ESP32 Agent HID Firmware v1.0 ===");
  Serial.printf("  Chip:    %s rev%d\n", ESP.getChipModel(), ESP.getChipRevision());
  Serial.printf("  CPU:     %d MHz, %d cores\n", ESP.getCpuFreqMHz(), ESP.getChipCores());
  Serial.printf("  Flash:   %d MB %s\n", ESP.getFlashChipSize()/(1024*1024),
                ESP.getFlashChipMode() == FM_QIO ? "QIO" : "?");
  Serial.printf("  PSRAM:   %d MB\n", ESP.getPsramSize()/(1024*1024));
  Serial.printf("  FreeHeap:%d KB\n", ESP.getFreeHeap()/1024);
  Serial.printf("  SDK:     %s\n", ESP.getSdkVersion());
  Serial.printf("  USB:     TinyUSB HID (KB+Mouse+CDC)\n");
  
  // AXP2101 status
  bool pmu = power.begin(Wire, AXP2101_SLAVE_ADDRESS, I2C_SDA, I2C_SCL);
  Serial.printf("  PMU:     %s\n", pmu ? "AXP2101 OK" : "GPIO fallback");
  if (pmu) {
    Serial.printf("  VBUS:    %s\n", power.isVbusIn() ? "YES" : "NO");
    Serial.printf("  BatVolt: %.2fV\n", power.getBattVoltage()/1000.0);
  }
}

void handleLED(char* args) {
  if (strcmp(args, "on") == 0) {
    digitalWrite(LCD_BL, HIGH);
    power.enableBLDO1();
    Serial.println("OK:LED ON");
  } else if (strcmp(args, "off") == 0) {
    digitalWrite(LCD_BL, LOW);
    power.disableBLDO1();
    Serial.println("OK:LED OFF");
  } else {
    Serial.println("ERR:LED on|off");
  }
}

// ═══════════════════════════════════════════
// Command Router
// ═══════════════════════════════════════════

void processCommand(char* cmd) {
  // Trim trailing \r
  int len = strlen(cmd);
  while (len > 0 && (cmd[len-1] == '\r' || cmd[len-1] == '\n')) {
    cmd[--len] = '\0';
  }
  if (len == 0) return;
  
  // Route by prefix
  if (strcmp(cmd, "PING") == 0) {
    handlePING();
  }
  else if (strcmp(cmd, "INFO") == 0) {
    handleINFO();
  }
  else if (strncmp(cmd, "LED:", 4) == 0) {
    handleLED(cmd + 4);
  }
  else if (strncmp(cmd, "M:", 2) == 0) {
    handleMOVE(cmd + 2);
  }
  else if (strncmp(cmd, "CLICK:", 6) == 0) {
    handleCLICK(cmd + 6);
  }
  else if (strncmp(cmd, "PRESS:", 6) == 0) {
    handlePRESS(cmd + 6);
  }
  else if (strncmp(cmd, "RELEASE:", 8) == 0) {
    handleRELEASE(cmd + 8);
  }
  else if (strncmp(cmd, "STR:", 4) == 0) {
    handleSTR(cmd + 4);
  }
  else if (strncmp(cmd, "K:", 2) == 0) {
    handleKEY(cmd + 2);
  }
  else if (strncmp(cmd, "C:", 2) == 0) {
    handleCOMBO(cmd + 2);
  }
  else if (strncmp(cmd, "WAIT:", 5) == 0) {
    handleWAIT(cmd + 5);
  }
  else {
    Serial.printf("ERR:unknown command: %s\n", cmd);
  }
}

// ═══════════════════════════════════════════
// Setup & Loop
// ═══════════════════════════════════════════

void setup() {
  // 1. Serial (USB CDC)
  Serial.begin(115200);
  
  // 2. I2C for AXP2101
  Wire.begin(I2C_SDA, I2C_SCL);
  Wire.setClock(100000);
  
  // 3. Backlight GPIO fallback
  pinMode(LCD_BL, OUTPUT);
  digitalWrite(LCD_BL, LOW);
  
  // 4. HID init
  KB.begin();
  delay(300);
  MS.begin();
  delay(300);
  USB.begin();    // ← CRITICAL: TinyUSB stack init (HID won't work without this!)
  delay(500);
  
  // 5. AXP2101 PMU init
  bool pmu_ok = power.begin(Wire, AXP2101_SLAVE_ADDRESS, I2C_SDA, I2C_SCL);
  if (pmu_ok) {
    power.setBLDO1Voltage(3300);
    power.enableBLDO1();
  } else {
    digitalWrite(LCD_BL, HIGH);  // GPIO fallback
  }
  
  // 6. Boot complete
  delay(500);
  Serial.println("READY");
  Serial.printf("ESP32 Agent HID v1.0 | %s | %dMHz | %dMB Flash QIO | %dMB PSRAM | PMU:%s\n",
                ESP.getChipModel(), ESP.getCpuFreqMHz(),
                ESP.getFlashChipSize()/(1024*1024),
                ESP.getPsramSize()/(1024*1024),
                pmu_ok ? "AXP2101" : "GPIO");
}

void loop() {
  // Read serial character by character
  while (Serial.available() > 0) {
    char c = Serial.read();
    
    if (c == '\n') {
      cmd_buf[cmd_idx] = '\0';
      processCommand(cmd_buf);
      cmd_idx = 0;
    } else if (c == '\r') {
      // Ignore standalone \r
    } else if (cmd_idx < CMD_BUF_SIZE - 1) {
      cmd_buf[cmd_idx++] = c;
    }
  }
}
