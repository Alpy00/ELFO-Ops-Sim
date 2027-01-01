"""CCSDS space packet encoding of telemetry and decoding of telecommands, driven by db/elfo_db.py."""
import struct
from math import sqrt

from db import elfo_db as db

FMT = {'u8': 'B', 'u16': 'H', 'u32': 'I', 'i16': 'h', 'f32': 'f'}


class TcError(ValueError):
    """Malformed telecommand; opcode and seq are set when the packet could still be identified."""

    def __init__(self, text, opcode=None, seq=None):
        super().__init__(text)
        self.opcode, self.seq = opcode, seq


LIMITS = {'u8': (0, 255), 'u16': (0, 65535), 'u32': (0, 2 ** 32 - 1), 'i16': (-32768, 32767)}


def eng_to_raw(item, value):
    """Inverse of the polynomial calibration (linear or quadratic)."""
    cal = item.get('cal')
    if not cal:
        return value
    c0, c1 = cal[0], cal[1]
    c2 = cal[2] if len(cal) > 2 else 0.0
    if c2 == 0.0:
        return (value - c0) / c1
    disc = c1 * c1 - 4 * c2 * (c0 - value)
    return (-c1 + sqrt(max(disc, 0.0))) / (2 * c2)


def raw_to_eng(item, raw):
    cal = item.get('cal')
    return sum(c * raw ** k for k, c in enumerate(cal)) if cal else raw


def encode_value(item, value):
    enc = item['enc']
    if enc == 'f32':
        return struct.pack('>f', float(value))
    raw = eng_to_raw(item, value)
    lo, hi = LIMITS[enc]
    raw = int(round(max(lo, min(hi, raw))))
    return struct.pack('>' + FMT[enc], raw)


class TmEncoder:
    def __init__(self):
        self.seq = {}

    def encode(self, packet_name, values):
        pkt = db.packet(packet_name)
        body = b''.join(encode_value(p, values[p['name']]) for p in pkt['params'])
        apid = pkt['apid']
        seq = self.seq.get(apid, 0)
        self.seq[apid] = (seq + 1) & 0x3FFF
        word1 = (0 << 13) | (0 << 12) | (0 << 11) | apid          # version 0, TM, no secondary header
        word2 = (3 << 14) | seq                                    # standalone packet
        return struct.pack('>HHH', word1, word2, len(body) - 1) + body


def decode_tm(data):
    """Reference decoder used by the tests: returns (packet name, {param: engineering value})."""
    word1, word2, length = struct.unpack_from('>HHH', data, 0)
    apid = word1 & 0x7FF
    pkt = next(p for p in db.PACKETS if p['apid'] == apid)
    off, out = 6, {}
    for p in pkt['params']:
        f = '>' + FMT[p['enc']]
        (raw,) = struct.unpack_from(f, data, off)
        off += struct.calcsize(f)
        out[p['name']] = raw_to_eng(p, raw) if p['enc'] != 'f32' else raw
    return pkt['name'], out


def decode_tc(data):
    """Returns (opcode, {arg: raw value}, sequence count). Raises TcError on malformed packets."""
    if len(data) < 7:
        raise TcError('short telecommand')
    word1, word2, length = struct.unpack_from('>HHH', data, 0)
    if word1 >> 11 != 0b00010:                                 # version 0, type TC, no secondary header
        raise TcError('not a telecommand packet')
    apid, seq = word1 & 0x7FF, word2 & 0x3FFF
    if apid != db.TC_APID:
        raise TcError(f'unexpected APID {apid}')
    opcode = data[6]
    if length != len(data) - 7:
        raise TcError(f'packet length field {length}, expected {len(data) - 7}', opcode, seq)
    cmd = next((c for c in db.COMMANDS if c['opcode'] == opcode), None)
    args, off = {}, 7
    if cmd:
        size = sum(struct.calcsize('>' + FMT[a['enc']]) for a in cmd['args'])
        if len(data) != 7 + size:
            raise TcError(f'{cmd["name"]}: {len(data) - 7} argument bytes, expected {size}', opcode, seq)
        for a in cmd['args']:
            f = '>' + FMT[a['enc']]
            (args[a['name']],) = struct.unpack_from(f, data, off)
            off += struct.calcsize(f)
    return opcode, args, seq


def encode_tc(name, args, seq=0):
    """Ground-side encoder (tests and offline tools); Yamcs does this from the XTCE database."""
    cmd = db.command(name)
    body = bytes([cmd['opcode']])
    for a in cmd['args']:
        v = args[a['name']]
        if isinstance(v, str):
            v = db.label_to_value(a, v)
        body += struct.pack('>' + FMT[a['enc']], v)
    word1 = (0 << 13) | (1 << 12) | db.TC_APID
    word2 = (3 << 14) | (seq & 0x3FFF)
    return struct.pack('>HHH', word1, word2, len(body) - 1) + body
