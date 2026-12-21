"""Validation and patch building for flute sound-effect tunes.

A tune is the byte stream stored at ROM 0xD1750 (SNES $1A9750):

    E0 0D            instrument change to $0D (flute)
    LL VV NN ...     LL = length (01-7F), VV = volume (00-7F, optional after
                     the first), NN = note (80-C7). Further notes reuse the
                     last length and volume. Volume 00 is a rest.
    00               end of sound (a 00 anywhere else must be a volume)

The engine reads a byte below 0x80 that follows a length byte as a volume,
so the grammar below mirrors what the SPC700 code actually does.

The game plays a second sound with the flute (SFX2 $3E, at 0xD1765): the same
notes, quieter and 4 ticks later, as a reverb. reverb() builds it from a tune.

A tune of up to 21 bytes keeps the reverb. A longer tune (up to 45) runs on into
the reverb's 24 bytes, and the flute's accompaniment byte at 0xD0C60 (SNES
$1A8C60, the SFX2_Accomp entry for SFX2 $13) is set from $3E to $00 so the game
no longer plays it.

There are two kinds of tune. The one above is the travel tune, played whenever
the flute is used. The activation song is the long tune played once, when the
weathervane in Kakariko breaks and frees the bird (SFX1 $17, at 0xD0FD4, up to
64 bytes, same byte format). The game plays its echo with it (SFX1 $18, the
SFX1_Accomp entry for $17, at 0xD0F93, up to 65 bytes): the same notes at half
volume, 8 ticks behind. echo() builds it from a song.
"""
import re
import unicodedata

TRAVEL, ACTIVATION = "travel", "activation"
KINDS = (TRAVEL, ACTIVATION)
MAX_BYTES = 45                # 0xD1750-0xD177C; 0xD177D starts the next sound (SFX2 $12)
REVERB_MAX_TUNE = 21          # a tune this long or shorter keeps its reverb
ROM_OFFSET = 0xD1750
REVERB_OFFSET = 0xD1765
REVERB_MAX_BYTES = 24        # 0xD1765-0xD177C
ACCOMP_OFFSET = 0xD0C60
ACCOMP_REVERB, ACCOMP_NONE = 0x3E, 0x00
REVERB_DELAY = bytes([0x04, 0x00, 0xA8])   # a silent 4-tick note before the copy
REVERB_DROP = 30
HEADER_SIZE = 0x200
INSTRUMENT = 0x0D
NOTE_LO, NOTE_HI = 0x80, 0xC7          # what the engine reads as a note
PITCH_LO, PITCH_HI = 0x91, 0xC0        # what the editor's staff supports (C3 to B6)
MAX_TITLE = 60

# The activation song (see the module docstring).
ACTIVATION_MAX_BYTES = 64     # 0xD0FD4-0xD1013; 0xD1014 starts SFX2 $36
ACTIVATION_OFFSET = 0xD0FD4
ECHO_OFFSET = 0xD0F93
ECHO_MAX_BYTES = 65           # 0xD0F93-0xD0FD3
ECHO_DELAY = 8                # ticks the echo trails the song
FIRST_NOTE_MAX = 0x7F - ECHO_DELAY   # the echo's first note is this much longer, and a length is one byte
LIMITS = {TRAVEL: MAX_BYTES, ACTIVATION: ACTIVATION_MAX_BYTES}


class TuneError(ValueError):
    """The submitted data is not a valid tune."""


def parse_hex(text):
    if not isinstance(text, str):
        raise TuneError("Hex must be text.")
    t = re.sub(r"0x", "", text, flags=re.I)
    if re.search(r"[^0-9a-fA-F\s,]", t):
        raise TuneError("Hex may only contain 0-9, A-F, spaces and commas.")
    t = re.sub(r"[\s,]", "", t)
    if not t or len(t) % 2:
        raise TuneError("Use two hex digits per byte.")
    return bytes.fromhex(t)


def format_hex(data):
    return " ".join("%02X" % b for b in data)


def validate_tune(data, kind=TRAVEL):
    """Return (normalized hex string, note count) or raise TuneError."""
    if kind not in KINDS:
        raise TuneError("Unknown kind of tune.")
    limit = LIMITS[kind]
    if len(data) > limit:
        what = "A travel tune" if kind == TRAVEL else "A weathervane tune"
        raise TuneError("%s can be at most %d bytes; this one is %d." % (what, limit, len(data)))
    if len(data) < 6:
        raise TuneError("That is too short to be a tune.")
    if data[0] != 0xE0 or data[1] != INSTRUMENT:
        raise TuneError("A tune must start with E0 0D.")
    if data[-1] != 0x00:
        raise TuneError("A tune must end with 00.")
    body = data[2:-1]
    n = len(body)
    dur = vol = None
    notes = 0
    i = 0
    while i < n:
        b = body[i]
        if b == 0x00:
            raise TuneError("00 ends the sound, so it can only be the last byte.")
        if b < 0x80:
            dur = b
            i += 1
            if i < n and body[i] < 0x80:
                vol = body[i]
                i += 1
                if i >= n or not NOTE_LO <= body[i] <= NOTE_HI:
                    raise TuneError("A volume byte must be followed by a note.")
            elif i >= n or not NOTE_LO <= body[i] <= NOTE_HI:
                raise TuneError("A length byte must be followed by a note.")
            continue
        if NOTE_LO <= b <= NOTE_HI:
            if not PITCH_LO <= b <= PITCH_HI:
                raise TuneError("Pitch %02X is outside the supported range (91 to C0)." % b)
            if dur is None or vol is None:
                raise TuneError("The first note needs a length and a volume before it.")
            notes += 1
            i += 1
            continue
        raise TuneError("Byte %02X is not supported in submitted tunes." % b)
    if notes == 0:
        raise TuneError("A tune needs at least one note.")
    if kind == ACTIVATION and body[0] > FIRST_NOTE_MAX:
        raise TuneError("A weathervane tune's first note can be at most %d ticks long, so its echo "
                        "(%d ticks longer) still fits." % (FIRST_NOTE_MAX, ECHO_DELAY))
    return format_hex(data), notes


def check_hex(text, kind=TRAVEL):
    return validate_tune(parse_hex(text), kind)


def _tokens(body):
    """A valid tune's bytes between E0 0D and 00, as [kind, value] pairs: "len", "vol" or "note"."""
    out, i = [], 0
    while i < len(body):
        b = body[i]
        if b < 0x80:
            out.append(["len", b])
            if i + 1 < len(body) and body[i + 1] < 0x80:
                out.append(["vol", body[i + 1]])
                i += 1
        else:
            out.append(["note", b])
        i += 1
    return out


def echo_volume(v):
    """Half, rounded up, so a rest stays silent and 1 stays 1."""
    return (v + 1) // 2


def echo(data):
    """The echo the game plays with an activation song (SFX1 $18): the same notes at half
    volume, 8 ticks behind. The first note is 8 ticks longer, which delays everything after
    it; when the song then goes on at the first length, the echo has to say so again (one
    byte more). The last note is 8 ticks shorter, so the two end together, if that fits: when
    the last note's length is not set right before it, that costs a byte, and when it is 8
    ticks or less there is nothing to take off. Built from the game's own song, this gives
    the game's own echo byte for byte."""
    data = bytes(data)
    toks = _tokens(data[2:-1])
    first_len = toks[0][1]
    notes = [i for i, t in enumerate(toks) if t[0] == "note"]
    out = [["len", first_len + ECHO_DELAY]]
    for k, t in enumerate(toks[1:], 1):
        if k == notes[0] + 1 and t[0] != "len" and len(notes) > 1:
            out.append(["len", first_len])            # back to the song's own first length
        out.append(["vol", echo_volume(t[1])] if t[0] == "vol" else list(t))
    if len(notes) > 1:
        # The last note in out, and the length that governs it.
        last = max(i for i, t in enumerate(out) if t[0] == "note")
        j = last - 1
        if out[j][0] == "vol":
            j -= 1
        if out[j][0] == "len":                         # set right before it: shorten in place
            if out[j][1] > ECHO_DELAY:
                out[j][1] -= ECHO_DELAY
        else:
            cur = next(t[1] for t in reversed(out[:last]) if t[0] == "len")
            if cur > ECHO_DELAY and len(out) + 4 <= ECHO_MAX_BYTES:
                out.insert(last, ["len", cur - ECHO_DELAY])
    return bytes(data[:2]) + bytes(t[1] for t in out) + b"\x00"


def normalize_title(title):
    if not isinstance(title, str):
        raise TuneError("Title must be text.")
    t = "".join(ch for ch in title if not unicodedata.category(ch).startswith("C"))
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        raise TuneError("Give the tune a title.")
    if len(t) > MAX_TITLE:
        raise TuneError("Title can be at most %d characters." % MAX_TITLE)
    return t


def reverb_volume(v):
    """30 lower, but never below half (rounded up), so a rest stays silent and 1 stays 1."""
    return max(v - REVERB_DROP, (v + 1) // 2)


def reverb(data):
    """The reverb sound for a valid tune: the header, a silent 4-tick delay, then the
    same bytes with every volume lowered. Always exactly 3 bytes longer than the tune."""
    data = bytes(data)
    out = bytearray(data[:2]) + REVERB_DELAY
    body = data[2:]
    i = 0
    while i < len(body):
        b = body[i]
        out.append(b)
        i += 1
        if 0 < b < 0x80 and i < len(body) and body[i] < 0x80 and i < len(body) - 1:
            out.append(reverb_volume(body[i]))   # the volume after a length
            i += 1
    return bytes(out)


def has_reverb(data):
    return len(data) <= REVERB_MAX_TUNE


# What a US ROM must hold before a tune is written into it: (offset, allowed bytes, what it is).
ROM_CHECKS = (
    (0xD0BF4, (b"\xA0\x23",), "the pointer to the flute sound"),
    (0xD0C4A, (b"\xB5\x23",), "the pointer to the flute reverb"),
    (ACCOMP_OFFSET, (bytes([ACCOMP_REVERB]), bytes([ACCOMP_NONE])), "the flute's accompaniment byte"),
)
# ...and before an activation song is (sound.asm: SFX1_Pointers entries $17 and $18, SFX1_Accomp $17).
ACTIVATION_CHECKS = (
    (0xD0B9C, (b"\x24\x1C",), "the pointer to the weathervane tune"),
    (0xD0B9E, (b"\xE3\x1B",), "the pointer to its echo"),
    (0xD0BC6, (b"\x18",), "the weathervane tune's echo byte"),
)


def rom_checks(activation=None):
    return ROM_CHECKS + (ACTIVATION_CHECKS if activation is not None else ())


def rom_writes(data, activation=None):
    """[(offset, bytes)] that put a valid tune into a US ROM (no copier header). A short tune also
    gets its reverb after it, switched on; a longer tune uses that space, so the reverb goes off.
    With an activation song, it and its echo are written too; without one, the ROM's activation
    song is left as it is. Record in the browser and IPS files both come from this."""
    data = bytes(data)
    writes = [(ROM_OFFSET, data)]
    if has_reverb(data):
        writes += [(REVERB_OFFSET, reverb(data)), (ACCOMP_OFFSET, bytes([ACCOMP_REVERB]))]
    else:
        writes.append((ACCOMP_OFFSET, bytes([ACCOMP_NONE])))
    if activation is not None:
        activation = bytes(activation)
        writes += [(ECHO_OFFSET, echo(activation)), (ACTIVATION_OFFSET, activation)]
    return writes


def editor_rules():
    """The limits the browser needs, so they are written down only here."""
    return {"max_bytes": MAX_BYTES, "reverb_max_tune": REVERB_MAX_TUNE,
            "activation_max_bytes": ACTIVATION_MAX_BYTES, "echo_delay": ECHO_DELAY, "first_note_max": FIRST_NOTE_MAX,
            "pitch_lo": PITCH_LO, "pitch_hi": PITCH_HI, "note_lo": NOTE_LO, "note_hi": NOTE_HI}


def _ips_record(off, data):
    return off.to_bytes(3, "big") + len(data).to_bytes(2, "big") + bytes(data)


def build_ips(data, header=False, activation=None):
    """IPS patch with the same writes as Record (see rom_writes)."""
    h = HEADER_SIZE if header else 0
    return b"PATCH" + b"".join(_ips_record(off + h, b) for off, b in rom_writes(data, activation)) + b"EOF"
