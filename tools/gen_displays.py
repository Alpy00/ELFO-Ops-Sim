"""Generate the Yamcs web displays from db/elfo_db.py.

  yamcs/src/main/yamcs/displays/ELFO_Overview.opi   operator overview (Yamcs Studio / BOY format)
  yamcs/src/main/yamcs/displays/ELFO_Monitored.par  table of every parameter with limits or alarms

The overview has a status strip (mode, service, link, FDIR, Earth visibility, mission day), one panel
per telemetry packet listing all of its parameters, and trend plots. Values are alarm sensitive: the
colours come from the limits Yamcs evaluates against the XTCE database, so the display needs no limit
definitions of its own. Adding a parameter to the database adds it to the display.

Usage: python3 tools/gen_displays.py
"""
import json
import os
import sys
from math import ceil
from xml.sax.saxutils import escape

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from db import elfo_db as db  # noqa: E402

OUT = os.path.join(os.path.dirname(__file__), '..', 'yamcs', 'src', 'main', 'yamcs', 'displays')

# Dark palette of the Yamcs example displays
C = {
    'bg': (27, 31, 36), 'header': (19, 22, 26), 'panel': (35, 41, 49), 'border': (52, 60, 70),
    'field': (21, 24, 28), 'text': (182, 192, 203), 'strong': (236, 240, 244), 'muted': (128, 140, 154),
    'accent': (79, 163, 217), 'grid': (46, 53, 62),
    'trace': [(79, 163, 217), (230, 160, 79), (77, 196, 180), (186, 140, 230)],
}
W = 1280
MARGIN, GAP = 16, 16
COLS = 3
PANEL_W = (W - 2 * MARGIN - (COLS - 1) * GAP) // COLS
ROW_H, PANEL_HEAD = 22, 30
VALUE_W = 84
STRIP = ['SC_MODE', 'PAYLOAD_SERVICE', 'LINK_STATUS', 'FDIR_EVENT', 'EARTH_VISIBLE', 'MISSION_DAY']
PANEL_TITLES = {'HK_SYSTEM': 'System and commanding', 'HK_EPS': 'Power (EPS)', 'HK_THERMAL': 'Thermal control',
                'HK_AOCS': 'Attitude control and propulsion', 'HK_PAYLOAD': 'Relay payload and links',
                'HK_ORBIT': 'Orbit'}
PANEL_ORDER = ['HK_EPS', 'HK_THERMAL', 'HK_AOCS', 'HK_PAYLOAD', 'HK_ORBIT', 'HK_SYSTEM']
PLOTS = [('Power (W)', ['SA_POWER', 'LOAD_POWER'], (0, 800)),
         ('Temperatures (degC)', ['T_BATT', 'T_PROP', 'T_PAYLOAD'], (-20, 70)),
         ('Reaction wheel speeds (rpm)', ['RW1_SPEED', 'RW2_SPEED', 'RW3_SPEED', 'RW4_SPEED'], (-6000, 6000))]
PLOT_H = 220

ITEMS = {p['name']: p for _, p in db.all_parameters()}
_wuid = [0]
widgets = []


def color(tag, key):
    r, g, b = C[key] if isinstance(key, str) else key
    return f'<{tag}><color red="{r}" green="{g}" blue="{b}" /></{tag}>'


def font(tag, height, bold=False, mono=False):
    name = 'Liberation Mono' if mono else 'Liberation Sans'
    return f'<{tag}><fontdata fontName="{name}" height="{height}" style="{1 if bold else 0}" pixels="true" /></{tag}>'


def widget(type_id, wtype, x, y, w, h, body):
    _wuid[0] += 1
    widgets.append(
        f'  <widget typeId="org.csstudio.opibuilder.widgets.{type_id}" version="1.0.0">\n'
        f'    <widget_type>{wtype}</widget_type>\n    <wuid>elfo:{_wuid[0]}</wuid>\n'
        f'    <x>{x}</x>\n    <y>{y}</y>\n    <width>{w}</width>\n    <height>{h}</height>\n'
        '    <visible>true</visible>\n    <enabled>true</enabled>\n    <actions hook="false" hook_all="false" />\n'
        '    <rules />\n    <scripts />\n'
        '    <scale_options><width_scalable>true</width_scalable><height_scalable>true</height_scalable>'
        '<keep_wh_ratio>false</keep_wh_ratio></scale_options>\n'
        + ''.join(f'    {line}\n' for line in body) + '  </widget>')


def rect(x, y, w, h, fill, border='border', bw=1):
    widget('Rectangle', 'Rectangle', x, y, w, h, [
        color('background_color', fill), color('line_color', border), f'<line_width>{bw}</line_width>',
        '<line_style>0</line_style>', '<alpha>255</alpha>', '<transparent>false</transparent>',
        '<gradient>false</gradient>', '<fill_level>0.0</fill_level>', '<horizontal_fill>true</horizontal_fill>',
        '<border_style>0</border_style>', '<border_width>0</border_width>', color('border_color', border),
        color('foreground_color', 'text'), '<pv_name />'])


def label(x, y, w, h, text, size=11, fg='text', bold=False, align=0, bg=None, tooltip=''):
    widget('Label', 'Label', x, y, w, h, [
        f'<text>{escape(text)}</text>', font('font', size, bold), color('foreground_color', fg),
        color('background_color', bg or 'panel'), f'<transparent>{"false" if bg else "true"}</transparent>',
        f'<horizontal_alignment>{align}</horizontal_alignment>', '<vertical_alignment>1</vertical_alignment>',
        '<auto_size>false</auto_size>', '<wrap_words>false</wrap_words>', '<border_style>0</border_style>',
        '<border_width>0</border_width>', color('border_color', 'border'), '<pv_name />',
        f'<tooltip>{escape(tooltip)}</tooltip>'])


def precision(item):
    if item['eng'] != 'float':
        return None
    unit = item.get('unit', '')
    if item['name'] == 'POINT_ERR' or unit in ('km/s', 'd'):
        return 3
    hi = max((item.get('crit') or item.get('warn') or (0, 0))[1], 0)
    return 0 if unit == 'km' or hi >= 1000 else 2


def value(x, y, w, h, name, size=12, align=2, tile=False):
    item = ITEMS[name]
    prec = precision(item)
    widget('TextUpdate', 'Text Update', x, y, w, h, [
        f'<pv_name>{db.qualified(name)}</pv_name>', '<pv_value />',
        f'<format_type>{0 if prec is None else 1}</format_type>', f'<precision>{prec or 0}</precision>',
        '<precision_from_pv>false</precision_from_pv>', '<show_units>true</show_units>', '<show_lohi>false</show_lohi>',
        font('font', size, bold=tile, mono=not tile), color('foreground_color', 'strong'),
        color('background_color', 'field'), '<transparent>false</transparent>',
        f'<backcolor_alarm_sensitive>{"true" if tile else "false"}</backcolor_alarm_sensitive>',
        f'<forecolor_alarm_sensitive>{"false" if tile else "true"}</forecolor_alarm_sensitive>',
        '<border_alarm_sensitive>true</border_alarm_sensitive>', '<alarm_pulsing>false</alarm_pulsing>',
        '<border_style>0</border_style>', '<border_width>1</border_width>', color('border_color', 'border'),
        f'<horizontal_alignment>{align}</horizontal_alignment>', '<vertical_alignment>1</vertical_alignment>',
        '<auto_size>false</auto_size>', '<wrap_words>false</wrap_words>', '<rotation_angle>0.0</rotation_angle>',
        '<text />',
        f'<tooltip>{escape(item["desc"])}\n$(pv_name)</tooltip>'])


def plot(x, y, w, h, title, names, yrange):
    body = [f'<title>{escape(title)}</title>', font('title_font', 12, bold=True), '<show_legend>true</show_legend>',
            '<show_toolbar>false</show_toolbar>', '<show_plot_area_border>false</show_plot_area_border>',
            color('plot_area_background_color', 'field'), color('background_color', 'panel'),
            color('foreground_color', 'text'), font('font', 10), '<transparent>false</transparent>',
            '<border_style>0</border_style>', '<border_width>1</border_width>', color('border_color', 'border'),
            '<pv_name />', '<trigger_pv />', '<axis_count>2</axis_count>']
    for k, (is_y, auto, lo, hi, fmt) in enumerate([(False, True, 0, 100, 8), (True, False, yrange[0], yrange[1], 0)]):
        body += [f'<axis_{k}_y_axis>{str(is_y).lower()}</axis_{k}_y_axis>', f'<axis_{k}_visible>true</axis_{k}_visible>',
                 f'<axis_{k}_auto_scale>{str(auto).lower()}</axis_{k}_auto_scale>',
                 f'<axis_{k}_auto_scale_threshold>0.0</axis_{k}_auto_scale_threshold>',
                 f'<axis_{k}_minimum>{float(lo)}</axis_{k}_minimum>', f'<axis_{k}_maximum>{float(hi)}</axis_{k}_maximum>',
                 f'<axis_{k}_time_format>{fmt}</axis_{k}_time_format>', f'<axis_{k}_show_grid>true</axis_{k}_show_grid>',
                 f'<axis_{k}_dash_grid_line>false</axis_{k}_dash_grid_line>', f'<axis_{k}_log_scale>false</axis_{k}_log_scale>',
                 f'<axis_{k}_left_bottom_side>true</axis_{k}_left_bottom_side>', f'<axis_{k}_axis_title />',
                 f'<axis_{k}_scale_format />', color(f'axis_{k}_axis_color', 'muted'), color(f'axis_{k}_grid_color', 'grid'),
                 font(f'axis_{k}_scale_font', 10), font(f'axis_{k}_title_font', 10)]
    body.append(f'<trace_count>{len(names)}</trace_count>')
    for k, n in enumerate(names):
        body += [f'<trace_{k}_name>{n.removesuffix("_SPEED")}</trace_{k}_name>', f'<trace_{k}_y_pv>{db.qualified(n)}</trace_{k}_y_pv>',
                 f'<trace_{k}_x_pv />', f'<trace_{k}_y_pv_value />', f'<trace_{k}_x_pv_value />',
                 f'<trace_{k}_x_axis_index>0</trace_{k}_x_axis_index>', f'<trace_{k}_y_axis_index>1</trace_{k}_y_axis_index>',
                 f'<trace_{k}_buffer_size>3600</trace_{k}_buffer_size>', f'<trace_{k}_concatenate_data>true</trace_{k}_concatenate_data>',
                 f'<trace_{k}_line_width>2</trace_{k}_line_width>', f'<trace_{k}_plot_mode>0</trace_{k}_plot_mode>',
                 f'<trace_{k}_point_size>4</trace_{k}_point_size>', f'<trace_{k}_point_style>0</trace_{k}_point_style>',
                 f'<trace_{k}_trace_type>0</trace_{k}_trace_type>', f'<trace_{k}_update_delay>100</trace_{k}_update_delay>',
                 f'<trace_{k}_update_mode>0</trace_{k}_update_mode>', f'<trace_{k}_visible>true</trace_{k}_visible>',
                 f'<trace_{k}_anti_alias>true</trace_{k}_anti_alias>', color(f'trace_{k}_trace_color', C['trace'][k])]
    widget('xyGraph', 'XY Graph', x, y, w, h, body)


# ------------------------------------------------------------------------------------------ layout
label(0, 0, W, 52, f'  ELFO relay satellite - operations overview', 18, 'strong', True, 0, 'header')
label(W - 420, 0, 404, 52, f'database {db.DB_VERSION} - generated from db/elfo_db.py', 11, 'muted', False, 2, 'header')
rect(0, 52, W, 3, 'accent', 'accent', 0)

tile_w = (W - 2 * MARGIN - (len(STRIP) - 1) * 10) // len(STRIP)
for k, name in enumerate(STRIP):
    x = MARGIN + k * (tile_w + 10)
    label(x, 68, tile_w, 18, name.replace('_', ' '), 10, 'muted', True, 1)
    value(x, 88, tile_w, 34, name, 16, 1, tile=True)

y_row = 140
by_name = {p['name']: p for p in db.PACKETS}
heights = []
for idx, pkt_name in enumerate(PANEL_ORDER):
    col, row = idx % COLS, idx // COLS
    params = [p for p in by_name[pkt_name]['params'] if p['name'] != 'OBT']
    rows = ceil(len(params) / 2)
    heights.append(PANEL_HEAD + rows * ROW_H + 10)
panel_h = max(heights)
for idx, pkt_name in enumerate(PANEL_ORDER):
    col, row = idx % COLS, idx // COLS
    x, y = MARGIN + col * (PANEL_W + GAP), y_row + row * (panel_h + GAP)
    pkt = by_name[pkt_name]
    rect(x, y, PANEL_W, panel_h, 'panel')
    label(x + 10, y + 4, PANEL_W - 20, 22, PANEL_TITLES[pkt_name], 13, 'strong', True)
    label(x + 10, y + 4, PANEL_W - 20, 22, f'{pkt_name}  APID {pkt["apid"]}', 10, 'muted', False, 2)
    params = [p for p in pkt['params'] if p['name'] != 'OBT']
    half = ceil(len(params) / 2)
    sub_w = (PANEL_W - 30) // 2
    for k, p in enumerate(params):
        sx = x + 10 + (k // half) * (sub_w + 10)
        sy = y + PANEL_HEAD + (k % half) * ROW_H
        label(sx, sy, sub_w - VALUE_W, ROW_H - 2, p['name'], 10, 'text', tooltip=p['desc'])
        value(sx + sub_w - VALUE_W, sy + 1, VALUE_W, ROW_H - 4, p['name'], 10)

y_plot = y_row + 2 * (panel_h + GAP)
for k, (title, names, yr) in enumerate(PLOTS):
    plot(MARGIN + k * (PANEL_W + GAP), y_plot, PANEL_W, PLOT_H, title, names, yr)
H = y_plot + PLOT_H + MARGIN

display = f'''<?xml version="1.0" encoding="UTF-8"?>
<!-- Generated by tools/gen_displays.py from db/elfo_db.py (database {db.DB_VERSION}). Do not edit by hand. -->
<display typeId="org.csstudio.opibuilder.Display" version="1.0.0">
  <name>ELFO overview</name>
  <widget_type>Display</widget_type>
  <wuid>elfo:display</wuid>
  <x>-1</x>
  <y>-1</y>
  <width>{W}</width>
  <height>{H}</height>
  {color('background_color', 'bg')}
  {color('foreground_color', 'text')}
  <boy_version>1.8.0</boy_version>
  <auto_zoom_to_fit_all>false</auto_zoom_to_fit_all>
  <auto_scale_widgets><auto_scale_widgets>false</auto_scale_widgets><min_width>-1</min_width><min_height>-1</min_height></auto_scale_widgets>
  <actions hook="false" hook_all="false" />
  <macros><include_parent_macros>true</include_parent_macros></macros>
  <rules />
  <scripts />
  <grid_space>8</grid_space>
  <show_grid>false</show_grid>
  <show_ruler>false</show_ruler>
  <show_edit_range>true</show_edit_range>
  <show_close_button>true</show_close_button>
  <snap_to_geometry>true</snap_to_geometry>
{chr(10).join(widgets)}
</display>
'''

os.makedirs(OUT, exist_ok=True)
with open(os.path.join(OUT, 'ELFO_Overview.opi'), 'w', encoding='utf-8') as f:
    f.write(display)
monitored = [db.qualified(n) for n, p in ITEMS.items() if p.get('alarm') or 'warn' in p or 'crit' in p]
with open(os.path.join(OUT, 'ELFO_Monitored.par'), 'w', encoding='utf-8') as f:
    json.dump({'$schema': 'https://yamcs.org/schema/parameter-table.schema.json', 'bufferSize': 10,
               'parameters': monitored}, f, indent=2)
    f.write('\n')
print(f'wrote {os.path.normpath(OUT)}: ELFO_Overview.opi ({len(widgets)} widgets, {W}x{H}), '
      f'ELFO_Monitored.par ({len(monitored)} parameters)')
