// Process boundary around the unmodified openSYDE Core dictionary loader.
#include "C_OscCanOpenObjectDictionary.hpp"
#include "stwerrors.hpp"
#include <iostream>

using namespace stw::opensyde_core;

static void emit_bytes(const stw::scl::C_SclString &s) {
    constexpr char digits[] = "0123456789abcdef";
    for (unsigned i = 0; i < s.Length(); ++i) {
        const auto byte = static_cast<unsigned char>(s.c_str()[i]);
        std::cout << digits[byte >> 4] << digits[byte & 15];
    }
}

static void emit(const C_OscCanOpenObjectData &obj, bool child) {
    std::cout << obj.u16_Index << '\t' << unsigned(obj.u8_SubIndex) << '\t'
              << child << '\t' << unsigned(obj.u8_DataType) << '\t'
              << obj.q_IsMappableIntoPdo << '\t';
    emit_bytes(obj.c_Name);
    std::cout << '\t';
    emit_bytes(obj.c_DefaultValue);
    std::cout << '\t';
    emit_bytes(obj.c_ParameterValue);
    std::cout << '\n';
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    C_OscCanOpenObjectDictionary dictionary;
    const auto rc = dictionary.LoadFromFile(argv[1]);
    if (rc != stw::errors::C_NO_ERR) {
        std::cerr << "openSYDE LoadFromFile (" << rc << ") "
                  << dictionary.GetLastErrorText().c_str() << '\n';
        return rc == stw::errors::C_CONFIG ? 1 : 2;
    }
    for (const auto &item : dictionary.c_OdObjects) {
        const auto &obj = item.second;
        if (obj.c_SubObjects.empty()) emit(obj, false);
        else for (const auto &sub : obj.c_SubObjects) emit(sub.second, true);
    }
    return 0;
}
