"""Independent consistency check between the Yamcs XTCE database and the simulator.

This parser reads only the generated XTCE file (not db/elfo_db.py) and
  1. decodes every telemetry packet the simulator produces, comparing engineering values, and
  2. encodes every telecommand the way Yamcs would from the XTCE (header, opcode assignment, arguments,
     sequence count and length set by the post-processor) and feeds it to the simulator's TC decoder.

It covers the subset of XTCE used by the ELFO database. Run: python3 tools/xtce_check.py
"""
import math
import os
import struct
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, ROOT)
NS = {'x': 'http://www.omg.org/spec/XTCE/20180204'}
XML = os.path.join(ROOT, 'yamcs', 'src', 'main', 'yamcs', 'mdb', 'elfo.xml')


def q(tag):
    return '{%s}%s' % (NS['x'], tag)


class Xtce:
    def __init__(self, path):
        self.root = ET.parse(path).getroot()
        tm = self.root.find('x:TelemetryMetaData', NS)
        self.ptypes = {t.get('name'): t for t in tm.find('x:ParameterTypeSet', NS)}
        self.params = {p.get('name'): p.get('parameterTypeRef') for p in tm.find('x:ParameterSet', NS)}
        self.containers = {c.get('name'): c for c in tm.find('x:ContainerSet', NS)}
        cm = self.root.find('x:CommandMetaData', NS)
        self.atypes = {t.get('name'): t for t in cm.find('x:ArgumentTypeSet', NS)}
        self.commands = {c.get('name'): c for c in cm.find('x:MetaCommandSet', NS)}

    # ---------------------------------------------------------------- telemetry
    @staticmethod
    def encoding(t):
        e = t.find('x:IntegerDataEncoding', NS)
        if e is not None:
            return 'int', int(e.get('sizeInBits', 8)), e.get('encoding', 'unsigned'), e
        e = t.find('x:FloatDataEncoding', NS)
        if e is not None:
            return 'float', int(e.get('sizeInBits', 32)), None, e
        raise ValueError(t.get('name'))

    def type_size(self, t):
        if t.tag == q('AggregateParameterType'):
            return sum(self.type_size(self.ptypes[m.get('typeRef')]) for m in t.find('x:MemberList', NS))
        return self.encoding(t)[1]

    def read_bits(self, data, bitpos, n):
        val = int.from_bytes(data, 'big')
        total = len(data) * 8
        return (val >> (total - bitpos - n)) & ((1 << n) - 1)

    def decode_value(self, t, data, bitpos):
        kind, n, enc, e = self.encoding(t)
        raw = self.read_bits(data, bitpos, n)
        if kind == 'float':
            return struct.unpack('>f', raw.to_bytes(4, 'big'))[0], n
        if enc == 'twosComplement' and raw >= 1 << (n - 1):
            raw -= 1 << n
        if t.tag == q('EnumeratedParameterType'):
            labels = {int(x.get('value')): x.get('label') for x in t.find('x:EnumerationList', NS)}
            return labels[raw], n
        cal = e.find('x:DefaultCalibrator/x:PolynomialCalibrator', NS)
        if cal is not None:
            return sum(float(term.get('coefficient')) * raw ** int(term.get('exponent')) for term in cal), n
        return raw, n

    def apid_of(self, cname):
        c = self.containers[cname]
        for comp in c.iter(q('Comparison')):
            if comp.get('parameterRef') == 'CCSDS_Packet_ID/APID':
                return int(comp.get('value'))

    def decode_packet(self, data):
        apid = self.read_bits(data, 5, 11)
        cname = next(n for n in self.containers if self.apid_of(n) == apid)
        bitpos, out = 48, {}                     # after the 6-byte CCSDS header of the abstract base
        for entry in self.containers[cname].find('x:EntryList', NS):
            pname = entry.get('parameterRef')
            value, n = self.decode_value(self.ptypes[self.params[pname]], data, bitpos)
            out[pname] = value
            bitpos += n
        assert bitpos == len(data) * 8, f'{cname}: {bitpos} bits decoded, packet has {len(data) * 8}'
        return cname, out

    # ---------------------------------------------------------------- telecommands
    def command_chain(self, name):
        chain = []
        while name:
            mc = self.commands[name]
            chain.insert(0, mc)
            base = mc.find('x:BaseMetaCommand', NS)
            name = base.get('metaCommandRef') if base is not None else None
        return chain

    def encode_command(self, name, args, seq):
        chain = self.command_chain(name)
        assigned, types = dict(args), {}
        for mc in chain:
            for a in mc.findall('x:ArgumentList/x:Argument', NS):
                types[a.get('name')] = self.atypes[a.get('argumentTypeRef')]
            for asg in mc.findall('x:BaseMetaCommand/x:ArgumentAssignmentList/x:ArgumentAssignment', NS):
                assigned[asg.get('argumentName')] = asg.get('argumentValue')
        bits = ''
        for mc in chain:
            for entry in mc.find('x:CommandContainer/x:EntryList', NS):
                if entry.tag == q('FixedValueEntry'):
                    bits += format(int(entry.get('binaryValue'), 16), f'0{int(entry.get("sizeInBits"))}b')
                    continue
                aname = entry.get('argumentRef')
                t = types[aname]
                kind, n, enc, _ = self.encoding(t)
                v = assigned[aname]
                if t.tag == q('EnumeratedArgumentType'):
                    v = next(int(x.get('value')) for x in t.find('x:EnumerationList', NS) if x.get('label') == v)
                elif t.tag == q('BooleanArgumentType'):
                    v = 1 if v == t.get('oneStringValue') else 0
                else:
                    v = int(v)
                    rng = t.find('x:ValidRangeSet/x:ValidRange', NS)
                    if rng is not None:
                        assert float(rng.get('minInclusive')) <= v <= float(rng.get('maxInclusive')), (name, aname, v)
                bits += format(v, f'0{n}b')
        data = bytearray(int(bits, 2).to_bytes(len(bits) // 8, 'big'))
        struct.pack_into('>H', data, 4, len(data) - 7)                       # as ElfoCommandPostprocessor
        word2 = struct.unpack_from('>H', data, 2)[0]
        struct.pack_into('>H', data, 2, (word2 & 0xC000) | (seq & 0x3FFF))   # CcsdsSeqCountFiller
        return bytes(data)


def main():
    from db import elfo_db as db
    from sim.physics import Orbit
    from sim.spacecraft import Spacecraft
    from sim.codec import TmEncoder, decode_tc

    x = Xtce(XML)
    o, s = db.ORBIT, db.SATELLITES['A1']
    orb = Orbit(o['a'] + s['da'], o['e'], o['i'], s['raan'], s['M'], t_start=95 * 86400)
    sc = Spacecraft('A1')
    enc = TmEncoder()
    checked = 0
    for _ in range(40):                                      # 40 x 30 min of flight, varied geometry
        orb.advance(1800)
        orb.update_geometry()
        sc.step(1800, orb)
        tm = sc.telemetry(orb, orb.t)
        for pkt in db.PACKETS:
            name, decoded = x.decode_packet(enc.encode(pkt['name'], tm[pkt['name']]))
            assert name == pkt['name']
            for item in pkt['params']:
                want, got = tm[name][item['name']], decoded[item['name']]
                labels = db.enum_of(item)
                if labels:
                    assert got == labels[want], (item['name'], want, got)
                elif isinstance(want, float) and math.isnan(want):
                    assert math.isnan(got), (item['name'], got)
                else:
                    tol = 1e-6 * max(1.0, abs(want))
                    if item.get('cal'):
                        c = item['cal']
                        tol = abs(c[1]) * 0.51 + (2 * abs(c[2]) * 65535 if len(c) > 2 else 0)
                    elif item['enc'] == 'f32':
                        tol = 1e-6 * max(1.0, abs(want)) * 10
                    elif item['eng'] == 'int':
                        tol = 0.5 if item['enc'] != 'u32' else 0
                    assert abs(got - want) <= tol, (item['name'], want, got, tol)
                checked += 1
    print(f'TM: {checked} parameter values decoded from simulator packets with the XTCE definitions - all match')

    for k, cmd in enumerate(db.COMMANDS):
        args = {}
        for a in cmd['args']:
            labels = db.enum_of(a)
            args[a['name']] = list(labels.values())[-1] if labels else a.get('range', (1, 1))[1]
        data = x.encode_command(cmd['name'], args, seq=100 + k)
        opcode, decoded, seq = decode_tc(data)
        assert opcode == cmd['opcode'] and seq == 100 + k, (cmd['name'], opcode, seq)
        for a in cmd['args']:
            want = args[a['name']]
            want = db.label_to_value(a, want) if isinstance(want, str) else want
            assert decoded[a['name']] == want, (cmd['name'], a['name'], decoded)
        print(f'TC: {cmd["name"]:20s} {data.hex()}  -> opcode {opcode}, args {decoded}, seq {seq}')
    print('XTCE <-> simulator consistency: OK')


if __name__ == '__main__':
    main()
