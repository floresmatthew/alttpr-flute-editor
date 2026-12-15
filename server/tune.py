"""Validation and patch building for flute sound-effect tunes.

A tune is the byte stream stored at ROM 0xD1750 (SNES $1A9750):

    E0 0D            instrument change to $0D (ocarina)
    LL VV NN ...     LL = length (01-7F), VV = volume (01-7F, optional after
                     the first), NN = note (80-C7). Further notes reuse the
                     last length and volume.
    00               end of sound

The engine reads a byte below 0x80 that follows a length byte as a volume,
so the grammar below mirrors what the SPC700 code actually does.
"""
import re
import unicodedata

MAX_BYTES = 21
ROM_OFFSET = 0xD1750
HEADER_SIZE = 0x200
INSTRUMENT = 0x0D
NOTE_LO, NOTE_HI = 0x80, 0xC7
MAX_TITLE = 60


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


def validate_tune(data):
    """Return (normalized hex string, note count) or raise TuneError."""
    if len(data) > MAX_BYTES:
        raise TuneError("A tune can be at most %d bytes; this one is %d." % (MAX_BYTES, len(data)))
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
            if i < n and 0 < body[i] < 0x80:
                vol = body[i]
                i += 1
                if i >= n or not NOTE_LO <= body[i] <= NOTE_HI:
                    raise TuneError("A volume byte must be followed by a note.")
            elif i >= n or not NOTE_LO <= body[i] <= NOTE_HI:
                raise TuneError("A length byte must be followed by a note.")
            continue
        if NOTE_LO <= b <= NOTE_HI:
            if dur is None or vol is None:
                raise TuneError("The first note needs a length and a volume before it.")
            notes += 1
            i += 1
            continue
        raise TuneError("Byte %02X is not supported in submitted tunes." % b)
    if notes == 0:
        raise TuneError("A tune needs at least one note.")
    return format_hex(data), notes


def check_hex(text):
    return validate_tune(parse_hex(text))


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


def build_ips(data, header=False):
    """One-record IPS patch that writes `data` at the flute SFX offset."""
    off = ROM_OFFSET + (HEADER_SIZE if header else 0)
    return b"PATCH" + off.to_bytes(3, "big") + len(data).to_bytes(2, "big") + bytes(data) + b"EOF"
