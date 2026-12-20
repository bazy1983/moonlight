// Release version comparison, like moonlight/update.py's parse_version: "v1.2.3" -> (1, 2, 3).
#pragma once

#include <string>
#include <vector>

namespace ml {

std::vector<int> parse_version(const std::string& value);

// True if `candidate` is a newer version than `current`.
bool version_newer(const std::string& candidate, const std::string& current);

}  // namespace ml
