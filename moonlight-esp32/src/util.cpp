#include "util.h"

#include <LittleFS.h>
#include <sys/stat.h>

bool write_file_atomic(const char* path, const String& content) {
  String tmp = String(path) + ".tmp";
  File f = LittleFS.open(tmp, "w");
  if (!f) return false;
  size_t written = f.print(content);
  f.close();
  if (written != content.length()) return false;
  return LittleFS.rename(tmp, path);
}

bool read_file(const char* path, String& out) {
  struct stat st;  // LittleFS.exists()/open() log an error for a missing file; stat() stays quiet
  if (stat((String("/littlefs") + path).c_str(), &st) != 0) return false;
  File f = LittleFS.open(path, "r");
  if (!f) return false;
  out = f.readString();
  f.close();
  return true;
}
