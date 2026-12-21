#include "EmergencyGpsText.h"
#include <cassert>
#include <cstring>
int main() {
    const char *correct = "@41.38879,2.11296 SOS";
    EmergencyGpsText::Position p = {};
    assert(EmergencyGpsText::parse(reinterpret_cast<const uint8_t *>(correct), strlen(correct), p));
    assert(p.latitudeE5 == 4138879 && p.longitudeE5 == 211296);
    const char *invalid = "@100.00000,2.11296 SOS";
    assert(!EmergencyGpsText::parse(reinterpret_cast<const uint8_t *>(invalid), strlen(invalid), p));
    const char *absent = "SOS";
    assert(!EmergencyGpsText::parse(reinterpret_cast<const uint8_t *>(absent), strlen(absent), p));
}
