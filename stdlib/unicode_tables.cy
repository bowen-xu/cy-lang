# Generated from cyc/codegen/unicode_grapheme_data.py by tools/build_stdlib.py.
# Do not hand-edit; regenerate with `python tools/build_stdlib.py`.
def _std_unicode_is_cr(cp: int64) -> bool:
    return cp == 0x000D


def _std_unicode_is_lf(cp: int64) -> bool:
    return cp == 0x000A


def _std_unicode_is_control(cp: int64) -> bool:
    if cp < 0x2028:
        if cp < 0x00AD:
            return (cp >= 0x0000 and cp <= 0x0009) or (cp >= 0x000B and cp <= 0x000C) or (cp >= 0x000E and cp <= 0x001F) or (cp >= 0x007F and cp <= 0x009F)
        if cp < 0x180E:
            return cp == 0x00AD or cp == 0x061C
        return cp == 0x180E or cp == 0x200B or (cp >= 0x200E and cp <= 0x200F)
    if cp < 0x1BCA0:
        if cp < 0xFEFF:
            return (cp >= 0x2028 and cp <= 0x202E) or (cp >= 0x2060 and cp <= 0x206F)
        return cp == 0xFEFF or (cp >= 0xFFF0 and cp <= 0xFFFB) or (cp >= 0x13430 and cp <= 0x1343F)
    if cp < 0xE0000:
        return (cp >= 0x1BCA0 and cp <= 0x1BCA3) or (cp >= 0x1D173 and cp <= 0x1D17A)
    return (cp >= 0xE0000 and cp <= 0xE001F) or (cp >= 0xE0080 and cp <= 0xE00FF) or (cp >= 0xE01F0 and cp <= 0xE0FFF)


def _std_unicode_is_extend_p0(cp: int64) -> bool:
    if cp < 0x07A6:
        if cp < 0x064B:
            if cp < 0x05C1:
                return (cp >= 0x0300 and cp <= 0x036F) or (cp >= 0x0483 and cp <= 0x0489) or (cp >= 0x0591 and cp <= 0x05BD) or cp == 0x05BF
            return (cp >= 0x05C1 and cp <= 0x05C2) or (cp >= 0x05C4 and cp <= 0x05C5) or cp == 0x05C7 or (cp >= 0x0610 and cp <= 0x061A)
        if cp < 0x06E7:
            return (cp >= 0x064B and cp <= 0x065F) or cp == 0x0670 or (cp >= 0x06D6 and cp <= 0x06DC) or (cp >= 0x06DF and cp <= 0x06E4)
        return (cp >= 0x06E7 and cp <= 0x06E8) or (cp >= 0x06EA and cp <= 0x06ED) or cp == 0x0711 or (cp >= 0x0730 and cp <= 0x074A)
    if cp < 0x0897:
        if cp < 0x081B:
            return (cp >= 0x07A6 and cp <= 0x07B0) or (cp >= 0x07EB and cp <= 0x07F3) or cp == 0x07FD or (cp >= 0x0816 and cp <= 0x0819)
        return (cp >= 0x081B and cp <= 0x0823) or (cp >= 0x0825 and cp <= 0x0827) or (cp >= 0x0829 and cp <= 0x082D) or (cp >= 0x0859 and cp <= 0x085B)
    if cp < 0x093E:
        return (cp >= 0x0897 and cp <= 0x089F) or (cp >= 0x08CA and cp <= 0x08E1) or (cp >= 0x08E3 and cp <= 0x0903) or (cp >= 0x093A and cp <= 0x093C)
    return (cp >= 0x093E and cp <= 0x094F) or (cp >= 0x0951 and cp <= 0x0957) or (cp >= 0x0962 and cp <= 0x0963) or (cp >= 0x0981 and cp <= 0x0983)


def _std_unicode_is_extend_p1(cp: int64) -> bool:
    if cp < 0x0ABC:
        if cp < 0x0A3C:
            if cp < 0x09D7:
                return cp == 0x09BC or (cp >= 0x09BE and cp <= 0x09C4) or (cp >= 0x09C7 and cp <= 0x09C8) or (cp >= 0x09CB and cp <= 0x09CD)
            return cp == 0x09D7 or (cp >= 0x09E2 and cp <= 0x09E3) or cp == 0x09FE or (cp >= 0x0A01 and cp <= 0x0A03)
        if cp < 0x0A51:
            return cp == 0x0A3C or (cp >= 0x0A3E and cp <= 0x0A42) or (cp >= 0x0A47 and cp <= 0x0A48) or (cp >= 0x0A4B and cp <= 0x0A4D)
        return cp == 0x0A51 or (cp >= 0x0A70 and cp <= 0x0A71) or cp == 0x0A75 or (cp >= 0x0A81 and cp <= 0x0A83)
    if cp < 0x0B3E:
        if cp < 0x0AE2:
            return cp == 0x0ABC or (cp >= 0x0ABE and cp <= 0x0AC5) or (cp >= 0x0AC7 and cp <= 0x0AC9) or (cp >= 0x0ACB and cp <= 0x0ACD)
        return (cp >= 0x0AE2 and cp <= 0x0AE3) or (cp >= 0x0AFA and cp <= 0x0AFF) or (cp >= 0x0B01 and cp <= 0x0B03) or cp == 0x0B3C
    if cp < 0x0B62:
        return (cp >= 0x0B3E and cp <= 0x0B44) or (cp >= 0x0B47 and cp <= 0x0B48) or (cp >= 0x0B4B and cp <= 0x0B4D) or (cp >= 0x0B55 and cp <= 0x0B57)
    return (cp >= 0x0B62 and cp <= 0x0B63) or cp == 0x0B82 or (cp >= 0x0BBE and cp <= 0x0BC2) or (cp >= 0x0BC6 and cp <= 0x0BC8)


def _std_unicode_is_extend_p2(cp: int64) -> bool:
    if cp < 0x0CF3:
        if cp < 0x0C62:
            if cp < 0x0C3E:
                return (cp >= 0x0BCA and cp <= 0x0BCD) or cp == 0x0BD7 or (cp >= 0x0C00 and cp <= 0x0C04) or cp == 0x0C3C
            return (cp >= 0x0C3E and cp <= 0x0C44) or (cp >= 0x0C46 and cp <= 0x0C48) or (cp >= 0x0C4A and cp <= 0x0C4D) or (cp >= 0x0C55 and cp <= 0x0C56)
        if cp < 0x0CC6:
            return (cp >= 0x0C62 and cp <= 0x0C63) or (cp >= 0x0C81 and cp <= 0x0C83) or cp == 0x0CBC or (cp >= 0x0CBE and cp <= 0x0CC4)
        return (cp >= 0x0CC6 and cp <= 0x0CC8) or (cp >= 0x0CCA and cp <= 0x0CCD) or (cp >= 0x0CD5 and cp <= 0x0CD6) or (cp >= 0x0CE2 and cp <= 0x0CE3)
    if cp < 0x0D81:
        if cp < 0x0D46:
            return cp == 0x0CF3 or (cp >= 0x0D00 and cp <= 0x0D03) or (cp >= 0x0D3B and cp <= 0x0D3C) or (cp >= 0x0D3E and cp <= 0x0D44)
        return (cp >= 0x0D46 and cp <= 0x0D48) or (cp >= 0x0D4A and cp <= 0x0D4D) or cp == 0x0D57 or (cp >= 0x0D62 and cp <= 0x0D63)
    if cp < 0x0DD8:
        return (cp >= 0x0D81 and cp <= 0x0D83) or cp == 0x0DCA or (cp >= 0x0DCF and cp <= 0x0DD4) or cp == 0x0DD6
    return (cp >= 0x0DD8 and cp <= 0x0DDF) or (cp >= 0x0DF2 and cp <= 0x0DF3) or cp == 0x0E31 or (cp >= 0x0E33 and cp <= 0x0E3A)


def _std_unicode_is_extend_p3(cp: int64) -> bool:
    if cp < 0x1056:
        if cp < 0x0F3E:
            if cp < 0x0F18:
                return (cp >= 0x0E47 and cp <= 0x0E4E) or cp == 0x0EB1 or (cp >= 0x0EB3 and cp <= 0x0EBC) or (cp >= 0x0EC8 and cp <= 0x0ECE)
            return (cp >= 0x0F18 and cp <= 0x0F19) or cp == 0x0F35 or cp == 0x0F37 or cp == 0x0F39
        if cp < 0x0F99:
            return (cp >= 0x0F3E and cp <= 0x0F3F) or (cp >= 0x0F71 and cp <= 0x0F84) or (cp >= 0x0F86 and cp <= 0x0F87) or (cp >= 0x0F8D and cp <= 0x0F97)
        return (cp >= 0x0F99 and cp <= 0x0FBC) or cp == 0x0FC6 or (cp >= 0x102D and cp <= 0x1037) or (cp >= 0x1039 and cp <= 0x103E)
    if cp < 0x1712:
        if cp < 0x1084:
            return (cp >= 0x1056 and cp <= 0x1059) or (cp >= 0x105E and cp <= 0x1060) or (cp >= 0x1071 and cp <= 0x1074) or cp == 0x1082
        return (cp >= 0x1084 and cp <= 0x1086) or cp == 0x108D or cp == 0x109D or (cp >= 0x135D and cp <= 0x135F)
    if cp < 0x17B4:
        return (cp >= 0x1712 and cp <= 0x1715) or (cp >= 0x1732 and cp <= 0x1734) or (cp >= 0x1752 and cp <= 0x1753) or (cp >= 0x1772 and cp <= 0x1773)
    return (cp >= 0x17B4 and cp <= 0x17D3) or cp == 0x17DD or (cp >= 0x180B and cp <= 0x180D) or cp == 0x180F


def _std_unicode_is_extend_p4(cp: int64) -> bool:
    if cp < 0x1BA1:
        if cp < 0x1A65:
            if cp < 0x1A17:
                return (cp >= 0x1885 and cp <= 0x1886) or cp == 0x18A9 or (cp >= 0x1920 and cp <= 0x192B) or (cp >= 0x1930 and cp <= 0x193B)
            return (cp >= 0x1A17 and cp <= 0x1A1B) or (cp >= 0x1A55 and cp <= 0x1A5E) or cp == 0x1A60 or cp == 0x1A62
        if cp < 0x1B00:
            return (cp >= 0x1A65 and cp <= 0x1A7C) or cp == 0x1A7F or (cp >= 0x1AB0 and cp <= 0x1ADD) or (cp >= 0x1AE0 and cp <= 0x1AEB)
        return (cp >= 0x1B00 and cp <= 0x1B04) or (cp >= 0x1B34 and cp <= 0x1B44) or (cp >= 0x1B6B and cp <= 0x1B73) or (cp >= 0x1B80 and cp <= 0x1B82)
    if cp < 0x1DC0:
        if cp < 0x1CD4:
            return (cp >= 0x1BA1 and cp <= 0x1BAD) or (cp >= 0x1BE6 and cp <= 0x1BF3) or (cp >= 0x1C24 and cp <= 0x1C37) or (cp >= 0x1CD0 and cp <= 0x1CD2)
        return (cp >= 0x1CD4 and cp <= 0x1CE8) or cp == 0x1CED or cp == 0x1CF4 or (cp >= 0x1CF7 and cp <= 0x1CF9)
    if cp < 0x2D7F:
        return (cp >= 0x1DC0 and cp <= 0x1DFF) or cp == 0x200C or (cp >= 0x20D0 and cp <= 0x20F0) or (cp >= 0x2CEF and cp <= 0x2CF1)
    return cp == 0x2D7F or (cp >= 0x2DE0 and cp <= 0x2DFF) or (cp >= 0x302A and cp <= 0x302F) or (cp >= 0x3099 and cp <= 0x309A)


def _std_unicode_is_extend_p5(cp: int64) -> bool:
    if cp < 0xA9B3:
        if cp < 0xA82C:
            if cp < 0xA802:
                return (cp >= 0xA66F and cp <= 0xA672) or (cp >= 0xA674 and cp <= 0xA67D) or (cp >= 0xA69E and cp <= 0xA69F) or (cp >= 0xA6F0 and cp <= 0xA6F1)
            return cp == 0xA802 or cp == 0xA806 or cp == 0xA80B or (cp >= 0xA823 and cp <= 0xA827)
        if cp < 0xA8FF:
            return cp == 0xA82C or (cp >= 0xA880 and cp <= 0xA881) or (cp >= 0xA8B4 and cp <= 0xA8C5) or (cp >= 0xA8E0 and cp <= 0xA8F1)
        return cp == 0xA8FF or (cp >= 0xA926 and cp <= 0xA92D) or (cp >= 0xA947 and cp <= 0xA953) or (cp >= 0xA980 and cp <= 0xA983)
    if cp < 0xAAB7:
        if cp < 0xAA4C:
            return (cp >= 0xA9B3 and cp <= 0xA9C0) or cp == 0xA9E5 or (cp >= 0xAA29 and cp <= 0xAA36) or cp == 0xAA43
        return (cp >= 0xAA4C and cp <= 0xAA4D) or cp == 0xAA7C or cp == 0xAAB0 or (cp >= 0xAAB2 and cp <= 0xAAB4)
    if cp < 0xAAF5:
        return (cp >= 0xAAB7 and cp <= 0xAAB8) or (cp >= 0xAABE and cp <= 0xAABF) or cp == 0xAAC1 or (cp >= 0xAAEB and cp <= 0xAAEF)
    return (cp >= 0xAAF5 and cp <= 0xAAF6) or (cp >= 0xABE3 and cp <= 0xABEA) or (cp >= 0xABEC and cp <= 0xABED) or cp == 0xFB1E


def _std_unicode_is_extend_p6(cp: int64) -> bool:
    if cp < 0x10F46:
        if cp < 0x10A0C:
            if cp < 0x102E0:
                return (cp >= 0xFE00 and cp <= 0xFE0F) or (cp >= 0xFE20 and cp <= 0xFE2F) or (cp >= 0xFF9E and cp <= 0xFF9F) or cp == 0x101FD
            return cp == 0x102E0 or (cp >= 0x10376 and cp <= 0x1037A) or (cp >= 0x10A01 and cp <= 0x10A03) or (cp >= 0x10A05 and cp <= 0x10A06)
        if cp < 0x10D24:
            return (cp >= 0x10A0C and cp <= 0x10A0F) or (cp >= 0x10A38 and cp <= 0x10A3A) or cp == 0x10A3F or (cp >= 0x10AE5 and cp <= 0x10AE6)
        return (cp >= 0x10D24 and cp <= 0x10D27) or (cp >= 0x10D69 and cp <= 0x10D6D) or (cp >= 0x10EAB and cp <= 0x10EAC) or (cp >= 0x10EFA and cp <= 0x10EFF)
    if cp < 0x110C2:
        if cp < 0x11070:
            return (cp >= 0x10F46 and cp <= 0x10F50) or (cp >= 0x10F82 and cp <= 0x10F85) or (cp >= 0x11000 and cp <= 0x11002) or (cp >= 0x11038 and cp <= 0x11046)
        return cp == 0x11070 or (cp >= 0x11073 and cp <= 0x11074) or (cp >= 0x1107F and cp <= 0x11082) or (cp >= 0x110B0 and cp <= 0x110BA)
    if cp < 0x11173:
        return cp == 0x110C2 or (cp >= 0x11100 and cp <= 0x11102) or (cp >= 0x11127 and cp <= 0x11134) or (cp >= 0x11145 and cp <= 0x11146)
    return cp == 0x11173 or (cp >= 0x11180 and cp <= 0x11182) or (cp >= 0x111B3 and cp <= 0x111C0) or (cp >= 0x111C9 and cp <= 0x111CC)


def _std_unicode_is_extend_p7(cp: int64) -> bool:
    if cp < 0x113C5:
        if cp < 0x11347:
            if cp < 0x112DF:
                return (cp >= 0x111CE and cp <= 0x111CF) or (cp >= 0x1122C and cp <= 0x11237) or cp == 0x1123E or cp == 0x11241
            return (cp >= 0x112DF and cp <= 0x112EA) or (cp >= 0x11300 and cp <= 0x11303) or (cp >= 0x1133B and cp <= 0x1133C) or (cp >= 0x1133E and cp <= 0x11344)
        if cp < 0x11366:
            return (cp >= 0x11347 and cp <= 0x11348) or (cp >= 0x1134B and cp <= 0x1134D) or cp == 0x11357 or (cp >= 0x11362 and cp <= 0x11363)
        return (cp >= 0x11366 and cp <= 0x1136C) or (cp >= 0x11370 and cp <= 0x11374) or (cp >= 0x113B8 and cp <= 0x113C0) or cp == 0x113C2
    if cp < 0x115AF:
        if cp < 0x113E1:
            return cp == 0x113C5 or (cp >= 0x113C7 and cp <= 0x113CA) or (cp >= 0x113CC and cp <= 0x113D0) or cp == 0x113D2
        return (cp >= 0x113E1 and cp <= 0x113E2) or (cp >= 0x11435 and cp <= 0x11446) or cp == 0x1145E or (cp >= 0x114B0 and cp <= 0x114C3)
    if cp < 0x116AB:
        return (cp >= 0x115AF and cp <= 0x115B5) or (cp >= 0x115B8 and cp <= 0x115C0) or (cp >= 0x115DC and cp <= 0x115DD) or (cp >= 0x11630 and cp <= 0x11640)
    return (cp >= 0x116AB and cp <= 0x116B7) or (cp >= 0x1171D and cp <= 0x1171F) or (cp >= 0x11722 and cp <= 0x1172B) or (cp >= 0x1182C and cp <= 0x1183A)


def _std_unicode_is_extend_p8(cp: int64) -> bool:
    if cp < 0x11C38:
        if cp < 0x11A01:
            if cp < 0x11942:
                return (cp >= 0x11930 and cp <= 0x11935) or (cp >= 0x11937 and cp <= 0x11938) or (cp >= 0x1193B and cp <= 0x1193E) or cp == 0x11940
            return (cp >= 0x11942 and cp <= 0x11943) or (cp >= 0x119D1 and cp <= 0x119D7) or (cp >= 0x119DA and cp <= 0x119E0) or cp == 0x119E4
        if cp < 0x11A51:
            return (cp >= 0x11A01 and cp <= 0x11A0A) or (cp >= 0x11A33 and cp <= 0x11A39) or (cp >= 0x11A3B and cp <= 0x11A3E) or cp == 0x11A47
        return (cp >= 0x11A51 and cp <= 0x11A5B) or (cp >= 0x11A8A and cp <= 0x11A99) or (cp >= 0x11B60 and cp <= 0x11B67) or (cp >= 0x11C2F and cp <= 0x11C36)
    if cp < 0x11D8A:
        if cp < 0x11D3A:
            return (cp >= 0x11C38 and cp <= 0x11C3F) or (cp >= 0x11C92 and cp <= 0x11CA7) or (cp >= 0x11CA9 and cp <= 0x11CB6) or (cp >= 0x11D31 and cp <= 0x11D36)
        return cp == 0x11D3A or (cp >= 0x11D3C and cp <= 0x11D3D) or (cp >= 0x11D3F and cp <= 0x11D45) or cp == 0x11D47
    if cp < 0x11F00:
        return (cp >= 0x11D8A and cp <= 0x11D8E) or (cp >= 0x11D90 and cp <= 0x11D91) or (cp >= 0x11D93 and cp <= 0x11D97) or (cp >= 0x11EF3 and cp <= 0x11EF6)
    return (cp >= 0x11F00 and cp <= 0x11F01) or cp == 0x11F03 or (cp >= 0x11F34 and cp <= 0x11F3A) or (cp >= 0x11F3E and cp <= 0x11F42)


def _std_unicode_is_extend_p9(cp: int64) -> bool:
    if cp < 0x1D17B:
        if cp < 0x16F8F:
            if cp < 0x16AF0:
                return cp == 0x11F5A or cp == 0x13440 or (cp >= 0x13447 and cp <= 0x13455) or (cp >= 0x1611E and cp <= 0x1612F)
            return (cp >= 0x16AF0 and cp <= 0x16AF4) or (cp >= 0x16B30 and cp <= 0x16B36) or cp == 0x16F4F or (cp >= 0x16F51 and cp <= 0x16F87)
        if cp < 0x1CF00:
            return (cp >= 0x16F8F and cp <= 0x16F92) or cp == 0x16FE4 or (cp >= 0x16FF0 and cp <= 0x16FF1) or (cp >= 0x1BC9D and cp <= 0x1BC9E)
        return (cp >= 0x1CF00 and cp <= 0x1CF2D) or (cp >= 0x1CF30 and cp <= 0x1CF46) or (cp >= 0x1D165 and cp <= 0x1D169) or (cp >= 0x1D16D and cp <= 0x1D172)
    if cp < 0x1DA9B:
        if cp < 0x1DA00:
            return (cp >= 0x1D17B and cp <= 0x1D182) or (cp >= 0x1D185 and cp <= 0x1D18B) or (cp >= 0x1D1AA and cp <= 0x1D1AD) or (cp >= 0x1D242 and cp <= 0x1D244)
        return (cp >= 0x1DA00 and cp <= 0x1DA36) or (cp >= 0x1DA3B and cp <= 0x1DA6C) or cp == 0x1DA75 or cp == 0x1DA84
    if cp < 0x1E01B:
        return (cp >= 0x1DA9B and cp <= 0x1DA9F) or (cp >= 0x1DAA1 and cp <= 0x1DAAF) or (cp >= 0x1E000 and cp <= 0x1E006) or (cp >= 0x1E008 and cp <= 0x1E018)
    return (cp >= 0x1E01B and cp <= 0x1E021) or (cp >= 0x1E023 and cp <= 0x1E024) or (cp >= 0x1E026 and cp <= 0x1E02A) or cp == 0x1E08F


def _std_unicode_is_extend_p10(cp: int64) -> bool:
    if cp < 0x1E6EE:
        if cp < 0x1E4EC:
            return (cp >= 0x1E130 and cp <= 0x1E136) or cp == 0x1E2AE or (cp >= 0x1E2EC and cp <= 0x1E2EF)
        return (cp >= 0x1E4EC and cp <= 0x1E4EF) or (cp >= 0x1E5EE and cp <= 0x1E5EF) or cp == 0x1E6E3 or cp == 0x1E6E6
    if cp < 0x1E944:
        return (cp >= 0x1E6EE and cp <= 0x1E6EF) or cp == 0x1E6F5 or (cp >= 0x1E8D0 and cp <= 0x1E8D6)
    return (cp >= 0x1E944 and cp <= 0x1E94A) or (cp >= 0x1F3FB and cp <= 0x1F3FF) or (cp >= 0xE0020 and cp <= 0xE007F) or (cp >= 0xE0100 and cp <= 0xE01EF)


def _std_unicode_is_extend(cp: int64) -> bool:
    if cp < 0xA66F:
        if cp < 0x0BCA:
            if cp < 0x09BC:
                return _std_unicode_is_extend_p0(cp)
            return _std_unicode_is_extend_p1(cp)
        if cp < 0x0E47:
            return _std_unicode_is_extend_p2(cp)
        if cp < 0x1885:
            return _std_unicode_is_extend_p3(cp)
        return _std_unicode_is_extend_p4(cp)
    if cp < 0x11930:
        if cp < 0xFE00:
            return _std_unicode_is_extend_p5(cp)
        if cp < 0x111CE:
            return _std_unicode_is_extend_p6(cp)
        return _std_unicode_is_extend_p7(cp)
    if cp < 0x11F5A:
        return _std_unicode_is_extend_p8(cp)
    if cp < 0x1E130:
        return _std_unicode_is_extend_p9(cp)
    return _std_unicode_is_extend_p10(cp)


def _std_unicode_is_prepend(cp: int64) -> bool:
    if cp < 0x110CD:
        if cp < 0x0890:
            return (cp >= 0x0600 and cp <= 0x0605) or cp == 0x06DD or cp == 0x070F
        return (cp >= 0x0890 and cp <= 0x0891) or cp == 0x08E2 or cp == 0x0D4E or cp == 0x110BD
    if cp < 0x11941:
        return cp == 0x110CD or (cp >= 0x111C2 and cp <= 0x111C3) or cp == 0x113D1 or cp == 0x1193F
    return cp == 0x11941 or (cp >= 0x11A84 and cp <= 0x11A89) or cp == 0x11D46 or cp == 0x11F02


def _std_unicode_is_ri(cp: int64) -> bool:
    return (cp >= 0x1F1E6 and cp <= 0x1F1FF)


def _std_unicode_is_hangul_l(cp: int64) -> bool:
    return (cp >= 0x1100 and cp <= 0x115F) or (cp >= 0xA960 and cp <= 0xA97C)


def _std_unicode_is_hangul_v(cp: int64) -> bool:
    return (cp >= 0x1160 and cp <= 0x11A7) or (cp >= 0xD7B0 and cp <= 0xD7C6) or cp == 0x16D63 or (cp >= 0x16D67 and cp <= 0x16D6A)


def _std_unicode_is_hangul_t(cp: int64) -> bool:
    return (cp >= 0x11A8 and cp <= 0x11FF) or (cp >= 0xD7CB and cp <= 0xD7FB)


def _std_unicode_is_zwj(cp: int64) -> bool:
    return cp == 0x200D


def _std_unicode_is_ep_p0(cp: int64) -> bool:
    if cp < 0x25C0:
        if cp < 0x231A:
            if cp < 0x2122:
                return cp == 0x00A9 or cp == 0x00AE or cp == 0x203C or cp == 0x2049
            return cp == 0x2122 or cp == 0x2139 or (cp >= 0x2194 and cp <= 0x2199) or (cp >= 0x21A9 and cp <= 0x21AA)
        if cp < 0x23F8:
            return (cp >= 0x231A and cp <= 0x231B) or cp == 0x2328 or cp == 0x23CF or (cp >= 0x23E9 and cp <= 0x23F3)
        return (cp >= 0x23F8 and cp <= 0x23FA) or cp == 0x24C2 or (cp >= 0x25AA and cp <= 0x25AB) or cp == 0x25B6
    if cp < 0x2620:
        if cp < 0x2611:
            return cp == 0x25C0 or (cp >= 0x25FB and cp <= 0x25FE) or (cp >= 0x2600 and cp <= 0x2604) or cp == 0x260E
        return cp == 0x2611 or (cp >= 0x2614 and cp <= 0x2615) or cp == 0x2618 or cp == 0x261D
    if cp < 0x262E:
        return cp == 0x2620 or (cp >= 0x2622 and cp <= 0x2623) or cp == 0x2626 or cp == 0x262A
    return (cp >= 0x262E and cp <= 0x262F) or (cp >= 0x2638 and cp <= 0x263A) or cp == 0x2640 or cp == 0x2642


def _std_unicode_is_ep_p1(cp: int64) -> bool:
    if cp < 0x26C8:
        if cp < 0x2699:
            if cp < 0x2668:
                return (cp >= 0x2648 and cp <= 0x2653) or (cp >= 0x265F and cp <= 0x2660) or cp == 0x2663 or (cp >= 0x2665 and cp <= 0x2666)
            return cp == 0x2668 or cp == 0x267B or (cp >= 0x267E and cp <= 0x267F) or (cp >= 0x2692 and cp <= 0x2697)
        if cp < 0x26AA:
            return cp == 0x2699 or (cp >= 0x269B and cp <= 0x269C) or (cp >= 0x26A0 and cp <= 0x26A1) or cp == 0x26A7
        return (cp >= 0x26AA and cp <= 0x26AB) or (cp >= 0x26B0 and cp <= 0x26B1) or (cp >= 0x26BD and cp <= 0x26BE) or (cp >= 0x26C4 and cp <= 0x26C5)
    if cp < 0x2702:
        if cp < 0x26E9:
            return cp == 0x26C8 or (cp >= 0x26CE and cp <= 0x26CF) or cp == 0x26D1 or (cp >= 0x26D3 and cp <= 0x26D4)
        return (cp >= 0x26E9 and cp <= 0x26EA) or (cp >= 0x26F0 and cp <= 0x26F5) or (cp >= 0x26F7 and cp <= 0x26FA) or cp == 0x26FD
    if cp < 0x2712:
        return cp == 0x2702 or cp == 0x2705 or (cp >= 0x2708 and cp <= 0x270D) or cp == 0x270F
    return cp == 0x2712 or cp == 0x2714 or cp == 0x2716 or cp == 0x271D


def _std_unicode_is_ep_p2(cp: int64) -> bool:
    if cp < 0x2B1B:
        if cp < 0x2757:
            if cp < 0x2747:
                return cp == 0x2721 or cp == 0x2728 or (cp >= 0x2733 and cp <= 0x2734) or cp == 0x2744
            return cp == 0x2747 or cp == 0x274C or cp == 0x274E or (cp >= 0x2753 and cp <= 0x2755)
        if cp < 0x27B0:
            return cp == 0x2757 or (cp >= 0x2763 and cp <= 0x2764) or (cp >= 0x2795 and cp <= 0x2797) or cp == 0x27A1
        return cp == 0x27B0 or cp == 0x27BF or (cp >= 0x2934 and cp <= 0x2935) or (cp >= 0x2B05 and cp <= 0x2B07)
    if cp < 0x1F02C:
        if cp < 0x303D:
            return (cp >= 0x2B1B and cp <= 0x2B1C) or cp == 0x2B50 or cp == 0x2B55 or cp == 0x3030
        return cp == 0x303D or cp == 0x3297 or cp == 0x3299 or cp == 0x1F004
    if cp < 0x1F0CF:
        return (cp >= 0x1F02C and cp <= 0x1F02F) or (cp >= 0x1F094 and cp <= 0x1F09F) or (cp >= 0x1F0AF and cp <= 0x1F0B0) or cp == 0x1F0C0
    return (cp >= 0x1F0CF and cp <= 0x1F0D0) or (cp >= 0x1F0F6 and cp <= 0x1F0FF) or (cp >= 0x1F170 and cp <= 0x1F171) or (cp >= 0x1F17E and cp <= 0x1F17F)


def _std_unicode_is_ep_p3(cp: int64) -> bool:
    if cp < 0x1F400:
        if cp < 0x1F249:
            if cp < 0x1F21A:
                return cp == 0x1F18E or (cp >= 0x1F191 and cp <= 0x1F19A) or (cp >= 0x1F1AE and cp <= 0x1F1E5) or (cp >= 0x1F201 and cp <= 0x1F20F)
            return cp == 0x1F21A or cp == 0x1F22F or (cp >= 0x1F232 and cp <= 0x1F23A) or (cp >= 0x1F23C and cp <= 0x1F23F)
        if cp < 0x1F399:
            return (cp >= 0x1F249 and cp <= 0x1F25F) or (cp >= 0x1F266 and cp <= 0x1F321) or (cp >= 0x1F324 and cp <= 0x1F393) or (cp >= 0x1F396 and cp <= 0x1F397)
        return (cp >= 0x1F399 and cp <= 0x1F39B) or (cp >= 0x1F39E and cp <= 0x1F3F0) or (cp >= 0x1F3F3 and cp <= 0x1F3F5) or (cp >= 0x1F3F7 and cp <= 0x1F3FA)
    if cp < 0x1F590:
        if cp < 0x1F56F:
            return (cp >= 0x1F400 and cp <= 0x1F4FD) or (cp >= 0x1F4FF and cp <= 0x1F53D) or (cp >= 0x1F549 and cp <= 0x1F54E) or (cp >= 0x1F550 and cp <= 0x1F567)
        return (cp >= 0x1F56F and cp <= 0x1F570) or (cp >= 0x1F573 and cp <= 0x1F57A) or cp == 0x1F587 or (cp >= 0x1F58A and cp <= 0x1F58D)
    if cp < 0x1F5B1:
        return cp == 0x1F590 or (cp >= 0x1F595 and cp <= 0x1F596) or (cp >= 0x1F5A4 and cp <= 0x1F5A5) or cp == 0x1F5A8
    return (cp >= 0x1F5B1 and cp <= 0x1F5B2) or cp == 0x1F5BC or (cp >= 0x1F5C2 and cp <= 0x1F5C4) or (cp >= 0x1F5D1 and cp <= 0x1F5D3)


def _std_unicode_is_ep_p4(cp: int64) -> bool:
    if cp < 0x1F80C:
        if cp < 0x1F680:
            if cp < 0x1F5E8:
                return (cp >= 0x1F5DC and cp <= 0x1F5DE) or cp == 0x1F5E1 or cp == 0x1F5E3
            return cp == 0x1F5E8 or cp == 0x1F5EF or cp == 0x1F5F3 or (cp >= 0x1F5FA and cp <= 0x1F64F)
        if cp < 0x1F6E9:
            return (cp >= 0x1F680 and cp <= 0x1F6C5) or (cp >= 0x1F6CB and cp <= 0x1F6D2) or (cp >= 0x1F6D5 and cp <= 0x1F6E5)
        return cp == 0x1F6E9 or (cp >= 0x1F6EB and cp <= 0x1F6F0) or (cp >= 0x1F6F3 and cp <= 0x1F6FF) or (cp >= 0x1F7DA and cp <= 0x1F7FF)
    if cp < 0x1F8D9:
        if cp < 0x1F888:
            return (cp >= 0x1F80C and cp <= 0x1F80F) or (cp >= 0x1F848 and cp <= 0x1F84F) or (cp >= 0x1F85A and cp <= 0x1F85F)
        return (cp >= 0x1F888 and cp <= 0x1F88F) or (cp >= 0x1F8AE and cp <= 0x1F8AF) or (cp >= 0x1F8BC and cp <= 0x1F8BF) or (cp >= 0x1F8C2 and cp <= 0x1F8CF)
    if cp < 0x1F947:
        return (cp >= 0x1F8D9 and cp <= 0x1F8FF) or (cp >= 0x1F90C and cp <= 0x1F93A) or (cp >= 0x1F93C and cp <= 0x1F945)
    return (cp >= 0x1F947 and cp <= 0x1F9FF) or (cp >= 0x1FA58 and cp <= 0x1FA5F) or (cp >= 0x1FA6E and cp <= 0x1FAFF) or (cp >= 0x1FC00 and cp <= 0x1FFFD)


def _std_unicode_is_ep(cp: int64) -> bool:
    if cp < 0x2721:
        if cp < 0x2648:
            return _std_unicode_is_ep_p0(cp)
        return _std_unicode_is_ep_p1(cp)
    if cp < 0x1F18E:
        return _std_unicode_is_ep_p2(cp)
    if cp < 0x1F5DC:
        return _std_unicode_is_ep_p3(cp)
    return _std_unicode_is_ep_p4(cp)


def _std_unicode_is_incb_consonant_p0(cp: int64) -> bool:
    if cp < 0x0B2A:
        if cp < 0x09DF:
            if cp < 0x09AA:
                return (cp >= 0x0915 and cp <= 0x0939) or (cp >= 0x0958 and cp <= 0x095F) or (cp >= 0x0978 and cp <= 0x097F) or (cp >= 0x0995 and cp <= 0x09A8)
            return (cp >= 0x09AA and cp <= 0x09B0) or cp == 0x09B2 or (cp >= 0x09B6 and cp <= 0x09B9) or (cp >= 0x09DC and cp <= 0x09DD)
        if cp < 0x0AB2:
            return cp == 0x09DF or (cp >= 0x09F0 and cp <= 0x09F1) or (cp >= 0x0A95 and cp <= 0x0AA8) or (cp >= 0x0AAA and cp <= 0x0AB0)
        return (cp >= 0x0AB2 and cp <= 0x0AB3) or (cp >= 0x0AB5 and cp <= 0x0AB9) or cp == 0x0AF9 or (cp >= 0x0B15 and cp <= 0x0B28)
    if cp < 0x0C58:
        if cp < 0x0B5F:
            return (cp >= 0x0B2A and cp <= 0x0B30) or (cp >= 0x0B32 and cp <= 0x0B33) or (cp >= 0x0B35 and cp <= 0x0B39) or (cp >= 0x0B5C and cp <= 0x0B5D)
        return cp == 0x0B5F or cp == 0x0B71 or (cp >= 0x0C15 and cp <= 0x0C28) or (cp >= 0x0C2A and cp <= 0x0C39)
    if cp < 0x1050:
        return (cp >= 0x0C58 and cp <= 0x0C5A) or (cp >= 0x0D15 and cp <= 0x0D3A) or (cp >= 0x1000 and cp <= 0x102A) or cp == 0x103F
    return (cp >= 0x1050 and cp <= 0x1055) or (cp >= 0x105A and cp <= 0x105D) or cp == 0x1061 or (cp >= 0x1065 and cp <= 0x1066)


def _std_unicode_is_incb_consonant_p1(cp: int64) -> bool:
    if cp < 0xAA60:
        if cp < 0x1B83:
            if cp < 0x1A20:
                return (cp >= 0x106E and cp <= 0x1070) or (cp >= 0x1075 and cp <= 0x1081) or cp == 0x108E or (cp >= 0x1780 and cp <= 0x17B3)
            return (cp >= 0x1A20 and cp <= 0x1A54) or (cp >= 0x1B0B and cp <= 0x1B0C) or (cp >= 0x1B13 and cp <= 0x1B33) or (cp >= 0x1B45 and cp <= 0x1B4C)
        if cp < 0xA98F:
            return (cp >= 0x1B83 and cp <= 0x1BA0) or (cp >= 0x1BAE and cp <= 0x1BAF) or (cp >= 0x1BBB and cp <= 0x1BBD) or (cp >= 0xA989 and cp <= 0xA98B)
        return (cp >= 0xA98F and cp <= 0xA9B2) or (cp >= 0xA9E0 and cp <= 0xA9E4) or (cp >= 0xA9E7 and cp <= 0xA9EF) or (cp >= 0xA9FA and cp <= 0xA9FE)
    if cp < 0x10A15:
        if cp < 0xAAE0:
            return (cp >= 0xAA60 and cp <= 0xAA6F) or (cp >= 0xAA71 and cp <= 0xAA73) or cp == 0xAA7A or (cp >= 0xAA7E and cp <= 0xAA7F)
        return (cp >= 0xAAE0 and cp <= 0xAAEA) or (cp >= 0xABC0 and cp <= 0xABDA) or cp == 0x10A00 or (cp >= 0x10A10 and cp <= 0x10A13)
    if cp < 0x11147:
        return (cp >= 0x10A15 and cp <= 0x10A17) or (cp >= 0x10A19 and cp <= 0x10A35) or (cp >= 0x11103 and cp <= 0x11126) or cp == 0x11144
    return cp == 0x11147 or (cp >= 0x11380 and cp <= 0x11389) or cp == 0x1138B or cp == 0x1138E


def _std_unicode_is_incb_consonant_p2(cp: int64) -> bool:
    if cp < 0x11A00:
        if cp < 0x1190C:
            return (cp >= 0x11390 and cp <= 0x113B5) or (cp >= 0x11900 and cp <= 0x11906) or cp == 0x11909
        return (cp >= 0x1190C and cp <= 0x11913) or (cp >= 0x11915 and cp <= 0x11916) or (cp >= 0x11918 and cp <= 0x1192F)
    if cp < 0x11A5C:
        return cp == 0x11A00 or (cp >= 0x11A0B and cp <= 0x11A32) or cp == 0x11A50
    return (cp >= 0x11A5C and cp <= 0x11A83) or (cp >= 0x11F04 and cp <= 0x11F10) or (cp >= 0x11F12 and cp <= 0x11F33)


def _std_unicode_is_incb_consonant(cp: int64) -> bool:
    if cp < 0x106E:
        return _std_unicode_is_incb_consonant_p0(cp)
    if cp < 0x11390:
        return _std_unicode_is_incb_consonant_p1(cp)
    return _std_unicode_is_incb_consonant_p2(cp)


def _std_unicode_is_incb_extend_p0(cp: int64) -> bool:
    if cp < 0x07A6:
        if cp < 0x064B:
            if cp < 0x05C1:
                return (cp >= 0x0300 and cp <= 0x036F) or (cp >= 0x0483 and cp <= 0x0489) or (cp >= 0x0591 and cp <= 0x05BD) or cp == 0x05BF
            return (cp >= 0x05C1 and cp <= 0x05C2) or (cp >= 0x05C4 and cp <= 0x05C5) or cp == 0x05C7 or (cp >= 0x0610 and cp <= 0x061A)
        if cp < 0x06E7:
            return (cp >= 0x064B and cp <= 0x065F) or cp == 0x0670 or (cp >= 0x06D6 and cp <= 0x06DC) or (cp >= 0x06DF and cp <= 0x06E4)
        return (cp >= 0x06E7 and cp <= 0x06E8) or (cp >= 0x06EA and cp <= 0x06ED) or cp == 0x0711 or (cp >= 0x0730 and cp <= 0x074A)
    if cp < 0x0897:
        if cp < 0x081B:
            return (cp >= 0x07A6 and cp <= 0x07B0) or (cp >= 0x07EB and cp <= 0x07F3) or cp == 0x07FD or (cp >= 0x0816 and cp <= 0x0819)
        return (cp >= 0x081B and cp <= 0x0823) or (cp >= 0x0825 and cp <= 0x0827) or (cp >= 0x0829 and cp <= 0x082D) or (cp >= 0x0859 and cp <= 0x085B)
    if cp < 0x093C:
        return (cp >= 0x0897 and cp <= 0x089F) or (cp >= 0x08CA and cp <= 0x08E1) or (cp >= 0x08E3 and cp <= 0x0902) or cp == 0x093A
    return cp == 0x093C or (cp >= 0x0941 and cp <= 0x0948) or (cp >= 0x0951 and cp <= 0x0957) or (cp >= 0x0962 and cp <= 0x0963)


def _std_unicode_is_incb_extend_p1(cp: int64) -> bool:
    if cp < 0x0ABC:
        if cp < 0x0A3C:
            if cp < 0x09D7:
                return cp == 0x0981 or cp == 0x09BC or cp == 0x09BE or (cp >= 0x09C1 and cp <= 0x09C4)
            return cp == 0x09D7 or (cp >= 0x09E2 and cp <= 0x09E3) or cp == 0x09FE or (cp >= 0x0A01 and cp <= 0x0A02)
        if cp < 0x0A51:
            return cp == 0x0A3C or (cp >= 0x0A41 and cp <= 0x0A42) or (cp >= 0x0A47 and cp <= 0x0A48) or (cp >= 0x0A4B and cp <= 0x0A4D)
        return cp == 0x0A51 or (cp >= 0x0A70 and cp <= 0x0A71) or cp == 0x0A75 or (cp >= 0x0A81 and cp <= 0x0A82)
    if cp < 0x0B41:
        if cp < 0x0AFA:
            return cp == 0x0ABC or (cp >= 0x0AC1 and cp <= 0x0AC5) or (cp >= 0x0AC7 and cp <= 0x0AC8) or (cp >= 0x0AE2 and cp <= 0x0AE3)
        return (cp >= 0x0AFA and cp <= 0x0AFF) or cp == 0x0B01 or cp == 0x0B3C or (cp >= 0x0B3E and cp <= 0x0B3F)
    if cp < 0x0BBE:
        return (cp >= 0x0B41 and cp <= 0x0B44) or (cp >= 0x0B55 and cp <= 0x0B57) or (cp >= 0x0B62 and cp <= 0x0B63) or cp == 0x0B82
    return cp == 0x0BBE or cp == 0x0BC0 or cp == 0x0BCD or cp == 0x0BD7


def _std_unicode_is_incb_extend_p2(cp: int64) -> bool:
    if cp < 0x0D00:
        if cp < 0x0C81:
            if cp < 0x0C46:
                return cp == 0x0C00 or cp == 0x0C04 or cp == 0x0C3C or (cp >= 0x0C3E and cp <= 0x0C40)
            return (cp >= 0x0C46 and cp <= 0x0C48) or (cp >= 0x0C4A and cp <= 0x0C4C) or (cp >= 0x0C55 and cp <= 0x0C56) or (cp >= 0x0C62 and cp <= 0x0C63)
        if cp < 0x0CC6:
            return cp == 0x0C81 or cp == 0x0CBC or (cp >= 0x0CBF and cp <= 0x0CC0) or cp == 0x0CC2
        return (cp >= 0x0CC6 and cp <= 0x0CC8) or (cp >= 0x0CCA and cp <= 0x0CCD) or (cp >= 0x0CD5 and cp <= 0x0CD6) or (cp >= 0x0CE2 and cp <= 0x0CE3)
    if cp < 0x0DCF:
        if cp < 0x0D57:
            return (cp >= 0x0D00 and cp <= 0x0D01) or (cp >= 0x0D3B and cp <= 0x0D3C) or cp == 0x0D3E or (cp >= 0x0D41 and cp <= 0x0D44)
        return cp == 0x0D57 or (cp >= 0x0D62 and cp <= 0x0D63) or cp == 0x0D81 or cp == 0x0DCA
    if cp < 0x0E31:
        return cp == 0x0DCF or (cp >= 0x0DD2 and cp <= 0x0DD4) or cp == 0x0DD6 or cp == 0x0DDF
    return cp == 0x0E31 or (cp >= 0x0E34 and cp <= 0x0E3A) or (cp >= 0x0E47 and cp <= 0x0E4E) or cp == 0x0EB1


def _std_unicode_is_incb_extend_p3(cp: int64) -> bool:
    if cp < 0x1058:
        if cp < 0x0F86:
            if cp < 0x0F37:
                return (cp >= 0x0EB4 and cp <= 0x0EBC) or (cp >= 0x0EC8 and cp <= 0x0ECE) or (cp >= 0x0F18 and cp <= 0x0F19) or cp == 0x0F35
            return cp == 0x0F37 or cp == 0x0F39 or (cp >= 0x0F71 and cp <= 0x0F7E) or (cp >= 0x0F80 and cp <= 0x0F84)
        if cp < 0x102D:
            return (cp >= 0x0F86 and cp <= 0x0F87) or (cp >= 0x0F8D and cp <= 0x0F97) or (cp >= 0x0F99 and cp <= 0x0FBC) or cp == 0x0FC6
        return (cp >= 0x102D and cp <= 0x1030) or (cp >= 0x1032 and cp <= 0x1037) or cp == 0x103A or (cp >= 0x103D and cp <= 0x103E)
    if cp < 0x1712:
        if cp < 0x1085:
            return (cp >= 0x1058 and cp <= 0x1059) or (cp >= 0x105E and cp <= 0x1060) or (cp >= 0x1071 and cp <= 0x1074) or cp == 0x1082
        return (cp >= 0x1085 and cp <= 0x1086) or cp == 0x108D or cp == 0x109D or (cp >= 0x135D and cp <= 0x135F)
    if cp < 0x17B4:
        return (cp >= 0x1712 and cp <= 0x1715) or (cp >= 0x1732 and cp <= 0x1734) or (cp >= 0x1752 and cp <= 0x1753) or (cp >= 0x1772 and cp <= 0x1773)
    return (cp >= 0x17B4 and cp <= 0x17B5) or (cp >= 0x17B7 and cp <= 0x17BD) or cp == 0x17C6 or (cp >= 0x17C9 and cp <= 0x17D1)


def _std_unicode_is_incb_extend_p4(cp: int64) -> bool:
    if cp < 0x1A73:
        if cp < 0x1932:
            if cp < 0x1885:
                return cp == 0x17D3 or cp == 0x17DD or (cp >= 0x180B and cp <= 0x180D) or cp == 0x180F
            return (cp >= 0x1885 and cp <= 0x1886) or cp == 0x18A9 or (cp >= 0x1920 and cp <= 0x1922) or (cp >= 0x1927 and cp <= 0x1928)
        if cp < 0x1A56:
            return cp == 0x1932 or (cp >= 0x1939 and cp <= 0x193B) or (cp >= 0x1A17 and cp <= 0x1A18) or cp == 0x1A1B
        return cp == 0x1A56 or (cp >= 0x1A58 and cp <= 0x1A5E) or cp == 0x1A62 or (cp >= 0x1A65 and cp <= 0x1A6C)
    if cp < 0x1B80:
        if cp < 0x1B00:
            return (cp >= 0x1A73 and cp <= 0x1A7C) or cp == 0x1A7F or (cp >= 0x1AB0 and cp <= 0x1ADD) or (cp >= 0x1AE0 and cp <= 0x1AEB)
        return (cp >= 0x1B00 and cp <= 0x1B03) or (cp >= 0x1B34 and cp <= 0x1B3D) or (cp >= 0x1B42 and cp <= 0x1B43) or (cp >= 0x1B6B and cp <= 0x1B73)
    if cp < 0x1BE6:
        return (cp >= 0x1B80 and cp <= 0x1B81) or (cp >= 0x1BA2 and cp <= 0x1BA5) or (cp >= 0x1BA8 and cp <= 0x1BAA) or (cp >= 0x1BAC and cp <= 0x1BAD)
    return cp == 0x1BE6 or (cp >= 0x1BE8 and cp <= 0x1BE9) or cp == 0x1BED or (cp >= 0x1BEF and cp <= 0x1BF3)


def _std_unicode_is_incb_extend_p5(cp: int64) -> bool:
    if cp < 0xA66F:
        if cp < 0x1DC0:
            if cp < 0x1CE2:
                return (cp >= 0x1C2C and cp <= 0x1C33) or (cp >= 0x1C36 and cp <= 0x1C37) or (cp >= 0x1CD0 and cp <= 0x1CD2) or (cp >= 0x1CD4 and cp <= 0x1CE0)
            return (cp >= 0x1CE2 and cp <= 0x1CE8) or cp == 0x1CED or cp == 0x1CF4 or (cp >= 0x1CF8 and cp <= 0x1CF9)
        if cp < 0x2D7F:
            return (cp >= 0x1DC0 and cp <= 0x1DFF) or cp == 0x200D or (cp >= 0x20D0 and cp <= 0x20F0) or (cp >= 0x2CEF and cp <= 0x2CF1)
        return cp == 0x2D7F or (cp >= 0x2DE0 and cp <= 0x2DFF) or (cp >= 0x302A and cp <= 0x302F) or (cp >= 0x3099 and cp <= 0x309A)
    if cp < 0xA82C:
        if cp < 0xA802:
            return (cp >= 0xA66F and cp <= 0xA672) or (cp >= 0xA674 and cp <= 0xA67D) or (cp >= 0xA69E and cp <= 0xA69F) or (cp >= 0xA6F0 and cp <= 0xA6F1)
        return cp == 0xA802 or cp == 0xA806 or cp == 0xA80B or (cp >= 0xA825 and cp <= 0xA826)
    if cp < 0xA926:
        return cp == 0xA82C or (cp >= 0xA8C4 and cp <= 0xA8C5) or (cp >= 0xA8E0 and cp <= 0xA8F1) or cp == 0xA8FF
    return (cp >= 0xA926 and cp <= 0xA92D) or (cp >= 0xA947 and cp <= 0xA951) or cp == 0xA953 or (cp >= 0xA980 and cp <= 0xA982)


def _std_unicode_is_incb_extend_p6(cp: int64) -> bool:
    if cp < 0xABE5:
        if cp < 0xAA4C:
            if cp < 0xAA29:
                return cp == 0xA9B3 or (cp >= 0xA9B6 and cp <= 0xA9B9) or (cp >= 0xA9BC and cp <= 0xA9BD) or cp == 0xA9E5
            return (cp >= 0xAA29 and cp <= 0xAA2E) or (cp >= 0xAA31 and cp <= 0xAA32) or (cp >= 0xAA35 and cp <= 0xAA36) or cp == 0xAA43
        if cp < 0xAAB7:
            return cp == 0xAA4C or cp == 0xAA7C or cp == 0xAAB0 or (cp >= 0xAAB2 and cp <= 0xAAB4)
        return (cp >= 0xAAB7 and cp <= 0xAAB8) or (cp >= 0xAABE and cp <= 0xAABF) or cp == 0xAAC1 or (cp >= 0xAAEC and cp <= 0xAAED)
    if cp < 0x102E0:
        if cp < 0xFE00:
            return cp == 0xABE5 or cp == 0xABE8 or cp == 0xABED or cp == 0xFB1E
        return (cp >= 0xFE00 and cp <= 0xFE0F) or (cp >= 0xFE20 and cp <= 0xFE2F) or (cp >= 0xFF9E and cp <= 0xFF9F) or cp == 0x101FD
    if cp < 0x10A0C:
        return cp == 0x102E0 or (cp >= 0x10376 and cp <= 0x1037A) or (cp >= 0x10A01 and cp <= 0x10A03) or (cp >= 0x10A05 and cp <= 0x10A06)
    return (cp >= 0x10A0C and cp <= 0x10A0F) or (cp >= 0x10A38 and cp <= 0x10A3A) or (cp >= 0x10AE5 and cp <= 0x10AE6) or (cp >= 0x10D24 and cp <= 0x10D27)


def _std_unicode_is_incb_extend_p7(cp: int64) -> bool:
    if cp < 0x11134:
        if cp < 0x11073:
            if cp < 0x10F82:
                return (cp >= 0x10D69 and cp <= 0x10D6D) or (cp >= 0x10EAB and cp <= 0x10EAC) or (cp >= 0x10EFA and cp <= 0x10EFF) or (cp >= 0x10F46 and cp <= 0x10F50)
            return (cp >= 0x10F82 and cp <= 0x10F85) or cp == 0x11001 or (cp >= 0x11038 and cp <= 0x11046) or cp == 0x11070
        if cp < 0x110C2:
            return (cp >= 0x11073 and cp <= 0x11074) or (cp >= 0x1107F and cp <= 0x11081) or (cp >= 0x110B3 and cp <= 0x110B6) or (cp >= 0x110B9 and cp <= 0x110BA)
        return cp == 0x110C2 or (cp >= 0x11100 and cp <= 0x11102) or (cp >= 0x11127 and cp <= 0x1112B) or (cp >= 0x1112D and cp <= 0x11132)
    if cp < 0x11234:
        if cp < 0x111C0:
            return cp == 0x11134 or cp == 0x11173 or (cp >= 0x11180 and cp <= 0x11181) or (cp >= 0x111B6 and cp <= 0x111BE)
        return cp == 0x111C0 or (cp >= 0x111C9 and cp <= 0x111CC) or cp == 0x111CF or (cp >= 0x1122F and cp <= 0x11231)
    if cp < 0x112E3:
        return (cp >= 0x11234 and cp <= 0x11237) or cp == 0x1123E or cp == 0x11241 or cp == 0x112DF
    return (cp >= 0x112E3 and cp <= 0x112EA) or (cp >= 0x11300 and cp <= 0x11301) or (cp >= 0x1133B and cp <= 0x1133C) or cp == 0x1133E


def _std_unicode_is_incb_extend_p8(cp: int64) -> bool:
    if cp < 0x1145E:
        if cp < 0x113C5:
            if cp < 0x11370:
                return cp == 0x11340 or cp == 0x1134D or cp == 0x11357 or (cp >= 0x11366 and cp <= 0x1136C)
            return (cp >= 0x11370 and cp <= 0x11374) or cp == 0x113B8 or (cp >= 0x113BB and cp <= 0x113C0) or cp == 0x113C2
        if cp < 0x113E1:
            return cp == 0x113C5 or (cp >= 0x113C7 and cp <= 0x113C9) or (cp >= 0x113CE and cp <= 0x113CF) or cp == 0x113D2
        return (cp >= 0x113E1 and cp <= 0x113E2) or (cp >= 0x11438 and cp <= 0x1143F) or (cp >= 0x11442 and cp <= 0x11444) or cp == 0x11446
    if cp < 0x115B2:
        if cp < 0x114BD:
            return cp == 0x1145E or cp == 0x114B0 or (cp >= 0x114B3 and cp <= 0x114B8) or cp == 0x114BA
        return cp == 0x114BD or (cp >= 0x114BF and cp <= 0x114C0) or (cp >= 0x114C2 and cp <= 0x114C3) or cp == 0x115AF
    if cp < 0x11633:
        return (cp >= 0x115B2 and cp <= 0x115B5) or (cp >= 0x115BC and cp <= 0x115BD) or (cp >= 0x115BF and cp <= 0x115C0) or (cp >= 0x115DC and cp <= 0x115DD)
    return (cp >= 0x11633 and cp <= 0x1163A) or cp == 0x1163D or (cp >= 0x1163F and cp <= 0x11640) or cp == 0x116AB


def _std_unicode_is_incb_extend_p9(cp: int64) -> bool:
    if cp < 0x11A3B:
        if cp < 0x11930:
            if cp < 0x11722:
                return cp == 0x116AD or (cp >= 0x116B0 and cp <= 0x116B7) or cp == 0x1171D or cp == 0x1171F
            return (cp >= 0x11722 and cp <= 0x11725) or (cp >= 0x11727 and cp <= 0x1172B) or (cp >= 0x1182F and cp <= 0x11837) or (cp >= 0x11839 and cp <= 0x1183A)
        if cp < 0x119DA:
            return cp == 0x11930 or (cp >= 0x1193B and cp <= 0x1193D) or cp == 0x11943 or (cp >= 0x119D4 and cp <= 0x119D7)
        return (cp >= 0x119DA and cp <= 0x119DB) or cp == 0x119E0 or (cp >= 0x11A01 and cp <= 0x11A0A) or (cp >= 0x11A33 and cp <= 0x11A38)
    if cp < 0x11C30:
        if cp < 0x11A98:
            return (cp >= 0x11A3B and cp <= 0x11A3E) or (cp >= 0x11A51 and cp <= 0x11A56) or (cp >= 0x11A59 and cp <= 0x11A5B) or (cp >= 0x11A8A and cp <= 0x11A96)
        return cp == 0x11A98 or cp == 0x11B60 or (cp >= 0x11B62 and cp <= 0x11B64) or cp == 0x11B66
    if cp < 0x11CAA:
        return (cp >= 0x11C30 and cp <= 0x11C36) or (cp >= 0x11C38 and cp <= 0x11C3D) or cp == 0x11C3F or (cp >= 0x11C92 and cp <= 0x11CA7)
    return (cp >= 0x11CAA and cp <= 0x11CB0) or (cp >= 0x11CB2 and cp <= 0x11CB3) or (cp >= 0x11CB5 and cp <= 0x11CB6) or (cp >= 0x11D31 and cp <= 0x11D36)


def _std_unicode_is_incb_extend_p10(cp: int64) -> bool:
    if cp < 0x16AF0:
        if cp < 0x11F00:
            if cp < 0x11D90:
                return cp == 0x11D3A or (cp >= 0x11D3C and cp <= 0x11D3D) or (cp >= 0x11D3F and cp <= 0x11D45) or cp == 0x11D47
            return (cp >= 0x11D90 and cp <= 0x11D91) or cp == 0x11D95 or cp == 0x11D97 or (cp >= 0x11EF3 and cp <= 0x11EF4)
        if cp < 0x13440:
            return (cp >= 0x11F00 and cp <= 0x11F01) or (cp >= 0x11F36 and cp <= 0x11F3A) or (cp >= 0x11F40 and cp <= 0x11F41) or cp == 0x11F5A
        return cp == 0x13440 or (cp >= 0x13447 and cp <= 0x13455) or (cp >= 0x1611E and cp <= 0x16129) or (cp >= 0x1612D and cp <= 0x1612F)
    if cp < 0x1CF30:
        if cp < 0x16FE4:
            return (cp >= 0x16AF0 and cp <= 0x16AF4) or (cp >= 0x16B30 and cp <= 0x16B36) or cp == 0x16F4F or (cp >= 0x16F8F and cp <= 0x16F92)
        return cp == 0x16FE4 or (cp >= 0x16FF0 and cp <= 0x16FF1) or (cp >= 0x1BC9D and cp <= 0x1BC9E) or (cp >= 0x1CF00 and cp <= 0x1CF2D)
    if cp < 0x1D185:
        return (cp >= 0x1CF30 and cp <= 0x1CF46) or (cp >= 0x1D165 and cp <= 0x1D169) or (cp >= 0x1D16D and cp <= 0x1D172) or (cp >= 0x1D17B and cp <= 0x1D182)
    return (cp >= 0x1D185 and cp <= 0x1D18B) or (cp >= 0x1D1AA and cp <= 0x1D1AD) or (cp >= 0x1D242 and cp <= 0x1D244) or (cp >= 0x1DA00 and cp <= 0x1DA36)


def _std_unicode_is_incb_extend_p11(cp: int64) -> bool:
    if cp < 0x1E2AE:
        if cp < 0x1E008:
            if cp < 0x1DA9B:
                return (cp >= 0x1DA3B and cp <= 0x1DA6C) or cp == 0x1DA75 or cp == 0x1DA84
            return (cp >= 0x1DA9B and cp <= 0x1DA9F) or (cp >= 0x1DAA1 and cp <= 0x1DAAF) or (cp >= 0x1E000 and cp <= 0x1E006)
        if cp < 0x1E026:
            return (cp >= 0x1E008 and cp <= 0x1E018) or (cp >= 0x1E01B and cp <= 0x1E021) or (cp >= 0x1E023 and cp <= 0x1E024)
        return (cp >= 0x1E026 and cp <= 0x1E02A) or cp == 0x1E08F or (cp >= 0x1E130 and cp <= 0x1E136)
    if cp < 0x1E6EE:
        if cp < 0x1E5EE:
            return cp == 0x1E2AE or (cp >= 0x1E2EC and cp <= 0x1E2EF) or (cp >= 0x1E4EC and cp <= 0x1E4EF)
        return (cp >= 0x1E5EE and cp <= 0x1E5EF) or cp == 0x1E6E3 or cp == 0x1E6E6
    if cp < 0x1E944:
        return (cp >= 0x1E6EE and cp <= 0x1E6EF) or cp == 0x1E6F5 or (cp >= 0x1E8D0 and cp <= 0x1E8D6)
    return (cp >= 0x1E944 and cp <= 0x1E94A) or (cp >= 0x1F3FB and cp <= 0x1F3FF) or (cp >= 0xE0020 and cp <= 0xE007F) or (cp >= 0xE0100 and cp <= 0xE01EF)


def _std_unicode_is_incb_extend(cp: int64) -> bool:
    if cp < 0xA9B3:
        if cp < 0x0EB4:
            if cp < 0x0981:
                return _std_unicode_is_incb_extend_p0(cp)
            if cp < 0x0C00:
                return _std_unicode_is_incb_extend_p1(cp)
            return _std_unicode_is_incb_extend_p2(cp)
        if cp < 0x17D3:
            return _std_unicode_is_incb_extend_p3(cp)
        if cp < 0x1C2C:
            return _std_unicode_is_incb_extend_p4(cp)
        return _std_unicode_is_incb_extend_p5(cp)
    if cp < 0x116AD:
        if cp < 0x10D69:
            return _std_unicode_is_incb_extend_p6(cp)
        if cp < 0x11340:
            return _std_unicode_is_incb_extend_p7(cp)
        return _std_unicode_is_incb_extend_p8(cp)
    if cp < 0x11D3A:
        return _std_unicode_is_incb_extend_p9(cp)
    if cp < 0x1DA3B:
        return _std_unicode_is_incb_extend_p10(cp)
    return _std_unicode_is_incb_extend_p11(cp)


def _std_unicode_is_incb_linker(cp: int64) -> bool:
    if cp < 0x1BAB:
        if cp < 0x0D4D:
            if cp < 0x0ACD:
                return cp == 0x094D or cp == 0x09CD
            return cp == 0x0ACD or cp == 0x0B4D or cp == 0x0C4D
        if cp < 0x17D2:
            return cp == 0x0D4D or cp == 0x1039
        return cp == 0x17D2 or cp == 0x1A60 or cp == 0x1B44
    if cp < 0x113D0:
        if cp < 0xAAF6:
            return cp == 0x1BAB or cp == 0xA9C0
        return cp == 0xAAF6 or cp == 0x10A3F or cp == 0x11133
    if cp < 0x11A47:
        return cp == 0x113D0 or cp == 0x1193E
    return cp == 0x11A47 or cp == 0x11A99 or cp == 0x11F42
