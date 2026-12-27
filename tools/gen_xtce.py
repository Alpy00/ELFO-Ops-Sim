"""Generate the Yamcs mission database (XTCE 1.2) from db/elfo_db.py.

Usage: python3 tools/gen_xtce.py [output.xml]
Default output: yamcs/src/main/yamcs/mdb/elfo.xml
"""
import os
import sys
from xml.sax.saxutils import quoteattr, escape

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from db import elfo_db as db  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(__file__), '..', 'yamcs', 'src', 'main', 'yamcs', 'mdb', 'elfo.xml')

SIZE = {'u8': 8, 'u16': 16, 'u32': 32, 'i16': 16, 'f32': 32}
lines = []


def w(depth, text):
    lines.append('\t' * depth + text)


def int_encoding(enc):
    kind = 'twosComplement' if enc.startswith('i') else 'unsigned'
    return f'encoding="{kind}" sizeInBits="{SIZE[enc]}"'


def unitset(d, item):
    if item.get('unit'):
        w(d, f'<UnitSet><Unit>{escape(item["unit"])}</Unit></UnitSet>')
    else:
        w(d, '<UnitSet />')


def ranges(d, item):
    if 'warn' not in item and 'crit' not in item:
        return
    w(d, f'<DefaultAlarm minViolations="{item.get("min_violations", 1)}">')
    w(d + 1, '<StaticAlarmRanges>')
    if 'warn' in item:
        lo, hi = item['warn']
        w(d + 2, f'<WarningRange minInclusive="{lo}" maxInclusive="{hi}" />')
    if 'crit' in item:
        lo, hi = item['crit']
        w(d + 2, f'<CriticalRange minInclusive="{lo}" maxInclusive="{hi}" />')
    w(d + 1, '</StaticAlarmRanges>')
    w(d, '</DefaultAlarm>')


def calibrator(d, cal):
    w(d, '<DefaultCalibrator>')
    w(d + 1, '<PolynomialCalibrator>')
    for k, c in enumerate(cal):
        w(d + 2, f'<Term exponent="{k}" coefficient="{c!r}" />')
    w(d + 1, '</PolynomialCalibrator>')
    w(d, '</DefaultCalibrator>')


def desc(item):
    return f' shortDescription={quoteattr(item["desc"])}' if item.get('desc') else ''


def parameter_type(d, item):
    name, enc, eng = item['name'] + '_T', item['enc'], item['eng']
    if eng.startswith('enum:'):
        w(d, f'<EnumeratedParameterType name="{name}">')
        unitset(d + 1, item)
        w(d + 1, f'<IntegerDataEncoding {int_encoding(enc)} />')
        w(d + 1, '<EnumerationList>')
        for v, label in db.enum_of(item).items():
            w(d + 2, f'<Enumeration value="{v}" label="{label}" />')
        w(d + 1, '</EnumerationList>')
        if item.get('alarm'):
            w(d + 1, f'<DefaultAlarm minViolations="{item.get("min_violations", 1)}" defaultAlarmLevel="normal">')
            w(d + 2, '<EnumerationAlarmList>')
            for label, level in item['alarm'].items():
                w(d + 3, f'<EnumerationAlarm alarmLevel="{level}" enumerationLabel="{label}" />')
            w(d + 2, '</EnumerationAlarmList>')
            w(d + 1, '</DefaultAlarm>')
        w(d, '</EnumeratedParameterType>')
    elif eng == 'int':
        signed = 'true' if enc.startswith('i') else 'false'
        w(d, f'<IntegerParameterType name="{name}" signed="{signed}" sizeInBits="{SIZE[enc]}">')
        unitset(d + 1, item)
        w(d + 1, f'<IntegerDataEncoding {int_encoding(enc)} />')
        ranges(d + 1, item)
        w(d, '</IntegerParameterType>')
    else:  # float engineering value
        w(d, f'<FloatParameterType name="{name}" sizeInBits="32">')
        unitset(d + 1, item)
        if enc == 'f32':
            w(d + 1, '<FloatDataEncoding encoding="IEEE754_1985" sizeInBits="32" />')
        else:
            w(d + 1, f'<IntegerDataEncoding {int_encoding(enc)}>')
            calibrator(d + 2, item['cal'])
            w(d + 1, '</IntegerDataEncoding>')
        ranges(d + 1, item)
        w(d, '</FloatParameterType>')


def argument_type(d, cmd, arg):
    name, enc, eng = f'{cmd["name"]}_{arg["name"]}_T', arg['enc'], arg['eng']
    if eng.startswith('enum:'):
        w(d, f'<EnumeratedArgumentType name="{name}">')
        unitset(d + 1, arg)
        w(d + 1, f'<IntegerDataEncoding {int_encoding(enc)} />')
        w(d + 1, '<EnumerationList>')
        for v, label in db.enum_of(arg).items():
            w(d + 2, f'<Enumeration value="{v}" label="{label}" />')
        w(d + 1, '</EnumerationList>')
        w(d, '</EnumeratedArgumentType>')
    else:
        w(d, f'<IntegerArgumentType name="{name}" signed="false">')
        unitset(d + 1, arg)
        w(d + 1, f'<IntegerDataEncoding {int_encoding(enc)} />')
        if 'range' in arg:
            lo, hi = arg['range']
            w(d + 1, f'<ValidRangeSet><ValidRange minInclusive="{lo}" maxInclusive="{hi}" /></ValidRangeSet>')
        w(d, '</IntegerArgumentType>')


def ccsds_header_types(d):
    w(d, '''<AggregateParameterType name="CCSDS_Packet_ID_Type">
	<MemberList>
		<Member name="Version" typeRef="CCSDS_Version_Type" />
		<Member name="Type" typeRef="CCSDS_Type_Type" />
		<Member name="SecHdrFlag" typeRef="CCSDS_Sec_Hdr_Flag_Type" />
		<Member name="APID" typeRef="CCSDS_APID_Type" />
	</MemberList>
</AggregateParameterType>
<IntegerParameterType name="CCSDS_Version_Type" signed="false"><UnitSet /><IntegerDataEncoding sizeInBits="3" /></IntegerParameterType>
<BooleanParameterType name="CCSDS_Type_Type" zeroStringValue="TM" oneStringValue="TC"><UnitSet /><IntegerDataEncoding sizeInBits="1" /></BooleanParameterType>
<BooleanParameterType name="CCSDS_Sec_Hdr_Flag_Type" zeroStringValue="NotPresent" oneStringValue="Present"><UnitSet /><IntegerDataEncoding sizeInBits="1" /></BooleanParameterType>
<IntegerParameterType name="CCSDS_APID_Type" signed="false"><UnitSet /><IntegerDataEncoding sizeInBits="11" /></IntegerParameterType>
<AggregateParameterType name="CCSDS_Packet_Sequence_Type">
	<MemberList>
		<Member name="GroupFlags" typeRef="CCSDS_Group_Flags_Type" />
		<Member name="Count" typeRef="CCSDS_Source_Sequence_Count_Type" />
	</MemberList>
</AggregateParameterType>
<EnumeratedParameterType name="CCSDS_Group_Flags_Type">
	<UnitSet />
	<IntegerDataEncoding sizeInBits="2" />
	<EnumerationList>
		<Enumeration value="0" label="Continuation" />
		<Enumeration value="1" label="First" />
		<Enumeration value="2" label="Last" />
		<Enumeration value="3" label="Standalone" />
	</EnumerationList>
</EnumeratedParameterType>
<IntegerParameterType name="CCSDS_Source_Sequence_Count_Type" signed="false"><UnitSet /><IntegerDataEncoding sizeInBits="14" /></IntegerParameterType>
<IntegerParameterType name="CCSDS_Packet_Length_Type" signed="false"><UnitSet><Unit>Octets</Unit></UnitSet><IntegerDataEncoding sizeInBits="16" /></IntegerParameterType>'''.replace('\n', '\n' + '\t' * d))


def verifiers(d, cmd):
    """Generic command verification against the on-board acknowledgement in HK_SYSTEM."""
    seq = '<ParameterInstanceRef parameterRef="LAST_TC_SEQ" />'
    hist = '<ParameterInstanceRef parameterRef="/yamcs/cmdHist/ccsds-seqcount" />'

    def cond(status, op):
        return [
            '<BooleanExpression>', '\t<ANDedConditions>',
            f'\t\t<Condition>{seq}<ComparisonOperator>==</ComparisonOperator>{hist}</Condition>',
            f'\t\t<Condition><ParameterInstanceRef parameterRef="LAST_TC_STATUS" />'
            f'<ComparisonOperator>{escape(op)}</ComparisonOperator><Value>{status}</Value></Condition>',
            '\t</ANDedConditions>', '</BooleanExpression>']

    stop = cmd.get('complete_s', 30)
    w(d, '<VerifierSet>')
    for tag, status, op, window in [('AcceptedVerifier', 'REJECTED', '!=', 20),
                                    ('CompleteVerifier', 'COMPLETED', '==', stop),
                                    ('FailedVerifier', 'REJECTED', '==', stop)]:
        w(d + 1, f'<{tag}>')
        for line in cond(status, op):
            w(d + 2, line)
        w(d + 2, f'<CheckWindow timeToStopChecking="PT{window}S" timeWindowIsRelativeTo="commandRelease" />')
        w(d + 1, f'</{tag}>')
    w(d, '</VerifierSet>')


# ------------------------------------------------------------------------------------------------
w(0, '<?xml version="1.0" encoding="UTF-8"?>')
w(0, f'<!-- Generated by tools/gen_xtce.py from db/elfo_db.py (database {db.DB_VERSION}). Do not edit by hand. -->')
w(0, f'<SpaceSystem name="{db.SPACE_SYSTEM}" xmlns="http://www.omg.org/spec/XTCE/20180204" '
     'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
     'xsi:schemaLocation="http://www.omg.org/spec/XTCE/20180204 https://www.omg.org/spec/XTCE/20180204/SpaceSystem.xsd" '
     'shortDescription="4-satellite ELFO relay constellation for the lunar south pole (UZM 508E)">')
w(1, f'<Header validationStatus="Working" version="{db.DB_VERSION}" />')
w(1, '<TelemetryMetaData>')
w(2, '<ParameterTypeSet>')
ccsds_header_types(3)
for _, p in db.all_parameters():
    parameter_type(3, p)
w(2, '</ParameterTypeSet>')
w(2, '<ParameterSet>')
w(3, '<Parameter name="CCSDS_Packet_ID" parameterTypeRef="CCSDS_Packet_ID_Type" />')
w(3, '<Parameter name="CCSDS_Packet_Sequence" parameterTypeRef="CCSDS_Packet_Sequence_Type" />')
w(3, '<Parameter name="CCSDS_Packet_Length" parameterTypeRef="CCSDS_Packet_Length_Type" />')
for _, p in db.all_parameters():
    w(3, f'<Parameter name="{p["name"]}" parameterTypeRef="{p["name"]}_T"{desc(p)} />')
w(2, '</ParameterSet>')
w(2, '<ContainerSet>')
w(3, '<SequenceContainer abstract="true" name="CCSDSPacket">')
w(4, '<EntryList>')
for n in ('CCSDS_Packet_ID', 'CCSDS_Packet_Sequence', 'CCSDS_Packet_Length'):
    w(5, f'<ParameterRefEntry parameterRef="{n}" />')
w(4, '</EntryList>')
w(3, '</SequenceContainer>')
w(3, '<SequenceContainer abstract="true" name="TelemetryPacket">')
w(4, '<EntryList />')
w(4, '<BaseContainer containerRef="CCSDSPacket">')
w(5, '<RestrictionCriteria><ComparisonList>')
w(6, '<Comparison value="0" parameterRef="CCSDS_Packet_ID/Version" />')
w(6, '<Comparison value="TM" parameterRef="CCSDS_Packet_ID/Type" />')
w(5, '</ComparisonList></RestrictionCriteria>')
w(4, '</BaseContainer>')
w(3, '</SequenceContainer>')
for pkt in db.PACKETS:
    w(3, f'<SequenceContainer name="{pkt["name"]}" shortDescription={quoteattr(pkt["desc"])}>')
    w(4, '<EntryList>')
    for p in pkt['params']:
        w(5, f'<ParameterRefEntry parameterRef="{p["name"]}" />')
    w(4, '</EntryList>')
    w(4, '<BaseContainer containerRef="TelemetryPacket">')
    w(5, '<RestrictionCriteria><ComparisonList>')
    w(6, '<Comparison value="NotPresent" parameterRef="CCSDS_Packet_ID/SecHdrFlag" />')
    w(6, f'<Comparison value="{pkt["apid"]}" parameterRef="CCSDS_Packet_ID/APID" />')
    w(5, '</ComparisonList></RestrictionCriteria>')
    w(4, '</BaseContainer>')
    w(3, '</SequenceContainer>')
w(2, '</ContainerSet>')
w(1, '</TelemetryMetaData>')

w(1, '<CommandMetaData>')
w(2, '<ArgumentTypeSet>')
w(3, '<IntegerArgumentType name="CCSDS_Version_Type" signed="false"><UnitSet /><IntegerDataEncoding sizeInBits="3" /></IntegerArgumentType>')
w(3, '<BooleanArgumentType name="CCSDS_Type_Type" zeroStringValue="TM" oneStringValue="TC"><UnitSet /><IntegerDataEncoding sizeInBits="1" /></BooleanArgumentType>')
w(3, '<BooleanArgumentType name="CCSDS_Sec_Hdr_Flag_Type" zeroStringValue="NotPresent" oneStringValue="Present"><UnitSet /><IntegerDataEncoding sizeInBits="1" /></BooleanArgumentType>')
w(3, '<IntegerArgumentType name="CCSDS_APID_Type" signed="false"><UnitSet /><IntegerDataEncoding sizeInBits="11" /></IntegerArgumentType>')
w(3, '<EnumeratedArgumentType name="CCSDS_Group_Flags_Type"><UnitSet /><IntegerDataEncoding sizeInBits="2" /><EnumerationList>'
     '<Enumeration value="0" label="Continuation" /><Enumeration value="1" label="First" />'
     '<Enumeration value="2" label="Last" /><Enumeration value="3" label="Standalone" /></EnumerationList></EnumeratedArgumentType>')
w(3, '<IntegerArgumentType name="OPCODE_Type" signed="false"><UnitSet /><IntegerDataEncoding sizeInBits="8" /></IntegerArgumentType>')
for c in db.COMMANDS:
    for a in c['args']:
        argument_type(3, c, a)
w(2, '</ArgumentTypeSet>')
w(2, '<MetaCommandSet>')
w(3, '''<MetaCommand name="CCSDSPacket" abstract="true">
	<ArgumentList>
		<Argument argumentTypeRef="CCSDS_Version_Type" name="CCSDS_Version" />
		<Argument argumentTypeRef="CCSDS_Type_Type" name="CCSDS_Type" />
		<Argument argumentTypeRef="CCSDS_Sec_Hdr_Flag_Type" name="CCSDS_Sec_Hdr_Flag" />
		<Argument argumentTypeRef="CCSDS_APID_Type" name="CCSDS_APID" />
		<Argument argumentTypeRef="CCSDS_Group_Flags_Type" name="CCSDS_Group_Flags" />
	</ArgumentList>
	<CommandContainer name="CCSDSPacket">
		<EntryList>
			<ArgumentRefEntry argumentRef="CCSDS_Version" />
			<ArgumentRefEntry argumentRef="CCSDS_Type" />
			<ArgumentRefEntry argumentRef="CCSDS_Sec_Hdr_Flag" />
			<ArgumentRefEntry argumentRef="CCSDS_APID" />
			<ArgumentRefEntry argumentRef="CCSDS_Group_Flags" />
			<!-- Sequence count and length are set by ElfoCommandPostprocessor after submission. -->
			<FixedValueEntry name="CCSDS_Source_Sequence_Count" binaryValue="0000" sizeInBits="14" />
			<FixedValueEntry name="CCSDS_Packet_Length" binaryValue="0000" sizeInBits="16" />
		</EntryList>
	</CommandContainer>
</MetaCommand>'''.replace('\n', '\n\t\t\t'))
w(3, '<MetaCommand name="ElfoTC" abstract="true">')
w(4, '<BaseMetaCommand metaCommandRef="CCSDSPacket">')
w(5, '<ArgumentAssignmentList>')
for n, v in [('CCSDS_Version', '0'), ('CCSDS_Type', 'TC'), ('CCSDS_Sec_Hdr_Flag', 'NotPresent'),
             ('CCSDS_APID', str(db.TC_APID)), ('CCSDS_Group_Flags', 'Standalone')]:
    w(6, f'<ArgumentAssignment argumentName="{n}" argumentValue="{v}" />')
w(5, '</ArgumentAssignmentList>')
w(4, '</BaseMetaCommand>')
w(4, '<ArgumentList><Argument argumentTypeRef="OPCODE_Type" name="OPCODE" /></ArgumentList>')
w(4, '<CommandContainer name="ElfoTC">')
w(5, '<EntryList><ArgumentRefEntry argumentRef="OPCODE" /></EntryList>')
w(5, '<BaseContainer containerRef="CCSDSPacket" />')
w(4, '</CommandContainer>')
w(3, '</MetaCommand>')
for c in db.COMMANDS:
    w(3, f'<MetaCommand name="{c["name"]}"{desc(c)}>')
    w(4, '<BaseMetaCommand metaCommandRef="ElfoTC">')
    w(5, f'<ArgumentAssignmentList><ArgumentAssignment argumentName="OPCODE" argumentValue="{c["opcode"]}" /></ArgumentAssignmentList>')
    w(4, '</BaseMetaCommand>')
    if c['args']:
        w(4, '<ArgumentList>')
        for a in c['args']:
            w(5, f'<Argument argumentTypeRef="{c["name"]}_{a["name"]}_T" name="{a["name"]}" />')
        w(4, '</ArgumentList>')
    w(4, f'<CommandContainer name="{c["name"]}">')
    if c['args']:
        w(5, '<EntryList>')
        for a in c['args']:
            w(6, f'<ArgumentRefEntry argumentRef="{a["name"]}" />')
        w(5, '</EntryList>')
    else:
        w(5, '<EntryList />')
    w(5, '<BaseContainer containerRef="ElfoTC" />')
    w(4, '</CommandContainer>')
    if c.get('significance'):
        w(4, f'<DefaultSignificance consequenceLevel="{c["significance"]}" />')
    verifiers(4, c)
    w(3, '</MetaCommand>')
w(2, '</MetaCommandSet>')
w(1, '</CommandMetaData>')
w(0, '</SpaceSystem>')

os.makedirs(os.path.dirname(os.path.abspath(OUT)), exist_ok=True)
with open(OUT, 'w', encoding='utf-8') as f:
    f.write('\n'.join(lines) + '\n')
print(f'wrote {OUT}: {len(db.all_parameters())} parameters, {len(db.PACKETS)} packets, {len(db.COMMANDS)} commands')
