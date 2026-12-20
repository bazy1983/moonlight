#include "version.h"

#include <cctype>

namespace ml {

std::vector<int> parse_version(const std::string& value) {
  std::vector<int> parts;
  size_t i = 0;
  while (i < value.size() && std::isspace(static_cast<unsigned char>(value[i]))) i++;
  if (i < value.size() && (value[i] == 'v' || value[i] == 'V')) i++;
  while (i < value.size()) {
    if (!std::isdigit(static_cast<unsigned char>(value[i]))) break;
    int n = 0;
    while (i < value.size() && std::isdigit(static_cast<unsigned char>(value[i]))) n = n * 10 + (value[i++] - '0');
    parts.push_back(n);
    while (i < value.size() && value[i] != '.') i++;  // "0-beta" -> 0
    if (i < value.size()) i++;                         // skip '.'
  }
  if (parts.empty()) parts.push_back(0);
  return parts;
}

bool version_newer(const std::string& candidate, const std::string& current) {
  return parse_version(candidate) > parse_version(current);  // lexicographic, like Python tuples
}

}  // namespace ml
