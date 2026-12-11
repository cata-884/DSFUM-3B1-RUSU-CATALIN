// Fara String/malloc (RAM 2 KB); textele stau in flash cu F().
#include <SdFat.h>
#include <Adafruit_GFX.h>
#include <MCUFRIEND_kbv.h>

#ifndef BAUD
#define BAUD 115200
#endif
#define CHUNK 64
#define BG 0x0000
#define BAR 0x2124
#define WHITE 0xFFFF
#define GREEN 0x07E0
#define RED 0xF800
#define BLUE 0x041F

typedef const __FlashStringHelper *Msg;
SdFat32 sd;
MCUFRIEND_kbv tft;
File32 f1, f2;
char line[100];
uint8_t lineLen, buf[CHUNK];
bool sdOk, comOk, showing, idle;
uint32_t lastCmd, totalMB, lastDraw;
int32_t freeMB = -1;  // aflat doar la INFO: scanarea FAT dureaza secunde
uint8_t lastPct;

int freeRam() {
  extern int __heap_start, *__brkval;
  int v;
  return (int)&v - (__brkval ? (int)__brkval : (int)&__heap_start);
}

void topBar() {
  tft.fillRect(0, 0, 320, 20, BAR);
  tft.setTextSize(1);
  tft.setCursor(4, 6);
  tft.setTextColor(comOk ? GREEN : WHITE, BAR);
  tft.print(comOk ? F("COM OK    ") : F("COM --    "));
  tft.setTextColor(sdOk ? GREEN : RED, BAR);
  tft.print(sdOk ? F("SD OK") : F("SD LIPSA"));
  tft.setTextColor(WHITE, BAR);
  tft.setCursor(230, 6);
  tft.print(F("RAM "));
  tft.print(freeRam());
}

void screen() {
  if (showing) tft.fillScreen(BG);
  showing = idle = false;
  topBar();
  tft.fillRect(0, 20, 320, 220, BG);
  tft.setTextSize(2);
  tft.setTextColor(WHITE, BG);
  tft.setCursor(8, 40);
}

void showIdle() {
  screen();
  idle = true;
  tft.print(F("In repaus"));
  tft.setCursor(8, 80);
  if (!sdOk) return (void)tft.print(F("Card lipsa"));
  tft.print(F("Card FAT"));
  tft.print(sd.fatType());
  tft.print(' ');
  tft.print(totalMB);
  tft.print(F(" MB"));
  tft.setCursor(8, 110);
  tft.print(F("Liber: "));
  if (freeMB < 0) tft.print(F("? (INFO)"));
  else { tft.print(freeMB); tft.print(F(" MB")); }
  uint16_t n = 0;
  if (f1.open("/")) {
    while (f2.openNext(&f1, O_RDONLY)) { n++; f2.close(); }
    f1.close();
  }
  tft.setCursor(8, 140);
  tft.print(F("In /: "));
  tft.print(n);
  tft.print(F(" intrari"));
}

void progressStart() {
  tft.drawRect(8, 90, 304, 24, WHITE);
  lastPct = 255;
}

void progress(uint32_t done, uint32_t total) {
  // fara impartire pe 64 de biti (~500 B flash); exact sub 40 MB, aproximativ peste
  uint8_t pct = !total ? 100 : total < 40000000UL ? done * 100 / total : done / (total / 100);
  if (pct != 100 && lastPct != 255 && pct < lastPct + 5 && millis() - lastDraw < 300) return;
  lastPct = pct;
  lastDraw = millis();
  tft.fillRect(10, 92, 3 * pct, 20, BLUE);
  tft.setTextSize(2);
  tft.setTextColor(WHITE, BG);
  tft.setCursor(8, 124);
  tft.print(pct);
  tft.print(F("%  "));
}

void result(Msg e) {
  if (e) { Serial.print(F("ERR ")); Serial.println(e); }
  else Serial.println(F("OK"));
  if (showing) return;
  tft.setTextSize(2);
  tft.setCursor(8, 170);
  tft.setTextColor(e ? RED : GREEN, BG);
  if (e) { tft.print(F("Eroare: ")); tft.print(e); }
  else tft.print(F("Gata"));
}

bool needSd() {
  if (!sdOk && (sdOk = sd.begin(10, SD_SCK_MHZ(8)))) totalMB = sd.card()->sectorCount() / 2048;
  return sdOk;
}

uint8_t sum(uint8_t n) {
  uint8_t s = 0;
  for (uint8_t i = 0; i < n; i++) s += buf[i];
  return s;
}

void drain() {
  for (uint32_t t = millis(); millis() - t < 50;)
    if (Serial.read() >= 0) t = millis();
}

Msg cmdInfo() {
  int32_t fc = sd.vol()->freeClusterCount();
  if (fc < 0) return F("citire FAT");
  freeMB = (uint32_t)fc * sd.vol()->sectorsPerCluster() / 2048;
  Serial.print(F("CARD ")); Serial.print(totalMB); Serial.print(' '); Serial.println(freeMB);
  Serial.print(F("RAM ")); Serial.println(freeRam());
  return NULL;
}

Msg cmdLs(const char *p) {
  if (!f1.open(p, O_RDONLY) || !f1.isDir()) { f1.close(); return F("nu e folder"); }
  while (f2.openNext(&f1, O_RDONLY)) {
    if (!f2.getName((char *)buf, CHUNK)) strcpy_P((char *)buf, PSTR("?"));
    Serial.print(f2.isDir() ? F("D ") : F("F "));
    Serial.print((char *)buf);
    if (!f2.isDir()) { Serial.print(' '); Serial.print(f2.fileSize()); }
    Serial.println();
    f2.close();
  }
  f1.close();
  return NULL;
}

Msg cmdCp(const char *a, const char *b) {
  if (!f1.open(a, O_RDONLY) || f1.isDir()) { f1.close(); return F("sursa lipsa sau folder"); }
  if (!f2.open(b, O_WRONLY | O_CREAT | O_TRUNC)) { f1.close(); return F("nu pot crea"); }
  uint32_t done = 0;
  int n;
  progressStart();
  while ((n = f1.read(buf, CHUNK)) > 0 && f2.write(buf, n) == (size_t)n) progress(done += n, f1.fileSize());
  f1.close();
  bool closed = f2.close();
  if (n || !closed) { sd.remove(b); return F("copiere esuata"); }
  return NULL;
}

Msg cmdPut(const char *p, const char *sz) {
  uint32_t total = sz ? strtoul(sz, NULL, 10) : 0, done = 0;
  if (!sz || !f1.open(p, O_WRONLY | O_CREAT | O_TRUNC)) return F("nu pot crea");
  progressStart();  // desenam inainte de OK: dupa OK vin 66 B, mai mult decat bufferul serial de 64
  progress(0, total);
  Serial.println(F("OK"));
  Msg e = NULL;
  for (uint8_t bad = 0; done < total;) {
    uint8_t len, s = 0;
    if (Serial.readBytes(&len, 1) != 1) { e = F("timeout"); break; }
    bool good = len >= 1 && len <= CHUNK && done + len <= total;
    if (good && (Serial.readBytes(buf, len) != len || Serial.readBytes(&s, 1) != 1)) { e = F("timeout"); break; }
    if (!good || s != sum(len)) {
      drain();
      if (++bad == 3) { e = F("checksum"); break; }
      Serial.write('N');
      continue;
    }
    bad = 0;
    if (f1.write(buf, len) != len) { e = F("scriere SD"); break; }
    progress(done += len, total);  // inainte de ack: PC-ul nu trimite nimic cat desenam
    Serial.write('A');
  }
  if (!f1.close() && !e) e = F("scriere SD");
  if (e) sd.remove(p);
  return e;
}

Msg cmdGet(const char *p) {
  if (!f1.open(p, O_RDONLY) || f1.isDir()) { f1.close(); return F("nu exista sau e folder"); }
  uint32_t total = f1.fileSize(), done = 0;
  Serial.print(F("SIZE "));
  Serial.println(total);
  progressStart();
  Msg e = NULL;
  int n;
  while (!e && (n = f1.read(buf, CHUNK)) > 0) {
    uint8_t s = sum(n), r = 0;
    for (uint8_t tries = 0; r != 'A' && !e; tries++) {
      if (tries == 3) { e = F("checksum"); break; }
      Serial.write((uint8_t)n);
      Serial.write(buf, n);
      Serial.write(s);
      if (Serial.readBytes(&r, 1) != 1 || (r != 'A' && r != 'N')) e = F("timeout");
    }
    progress(done += n, total);
  }
  if (!e && n < 0) e = F("citire SD");
  f1.close();
  return e;
}

Msg cmdShow(const char *p) {
  if (!f1.open(p, O_RDONLY) || f1.fileSize() != 320UL * 240 * 2) { f1.close(); return F("nu e .565 de 320x240"); }
  tft.setAddrWindow(0, 0, 319, 239);
  bool first = true;
  int n;
  // 64 B = 32 pixeli RGB565 little-endian, exact ordinea din memoria AVR
  while ((n = f1.read(buf, CHUNK)) > 0) {
    tft.pushColors((uint16_t *)buf, n / 2, first);
    first = false;
  }
  f1.close();
  showing = true;
  return n < 0 ? F("citire SD") : NULL;
}

#define IS(s) !strcmp_P(cmd, PSTR(s))

// MKDIR/TOUCH/RM/RMDIR/MV: SdFat refuza singur cazurile gresite (exista deja, e folder, nu e gol)
void handle() {
  lastCmd = millis();
  if (!comOk) { comOk = true; if (!showing) topBar(); }
  if (!strncmp_P(line, PSTR("STATUS"), 6) && (line[6] == ' ' || !line[6])) {  // textul poate avea spatii
    screen();
    tft.print(line[6] ? line + 7 : line + 6);
    return (void)Serial.println(F("OK"));
  }
  char *cmd = strtok(line, " "), *a = strtok(NULL, " "), *b = strtok(NULL, " ");
  if (!cmd) return;
  if (IS("PING")) return (void)Serial.println(F("OK"));
  needSd();
  screen();
  tft.print(cmd);
  if (a) { tft.print(' '); tft.print(a); }
  Msg e = NULL;
  if (!sdOk) e = F("SD lipsa");
  else if (IS("INFO")) e = cmdInfo();
  else if (!a) e = F("lipsa cale");
  else if (IS("LS")) e = cmdLs(a);
  else if (IS("MKDIR")) e = sd.mkdir(a, false) ? NULL : F("nu pot crea (exista?)");
  else if (IS("TOUCH")) { e = f1.open(a, O_WRONLY | O_CREAT | O_EXCL) ? NULL : F("nu pot crea (exista?)"); f1.close(); }
  else if (IS("RM")) e = sd.remove(a) ? NULL : F("nu exista sau e folder");
  else if (IS("RMDIR")) e = sd.rmdir(a) ? NULL : F("nu exista sau nu e gol");
  else if (IS("PUT")) e = cmdPut(a, b);
  else if (IS("GET")) e = cmdGet(a);
  else if (IS("SHOW")) e = cmdShow(a);
  else if (!b) e = F("lipsa destinatie");
  else if (IS("MV")) e = sd.rename(a, b) ? NULL : F("sursa lipsa sau destinatia exista");
  else if (IS("CP")) e = cmdCp(a, b);
  else e = F("comanda necunoscuta");
  result(e);
  lastCmd = millis();
}

void setup() {
  Serial.begin(BAUD);
  Serial.setTimeout(2000);  // timeout-ul pe chunk din protocol
  tft.begin(tft.readID());
  tft.setRotation(1);  // landscape 320x240
  tft.setTextWrap(false);
  tft.fillScreen(BG);
  needSd();
  showIdle();
  Serial.println(F("READY"));
}

void loop() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      line[lineLen] = 0;
      if (lineLen == sizeof(line) - 1) result(F("linie prea lunga"));
      else handle();
      lineLen = 0;
    } else if (c != '\r' && lineLen < sizeof(line) - 1) line[lineLen++] = c;
  }
  if (!idle && !showing && millis() - lastCmd > 5000) showIdle();
}
