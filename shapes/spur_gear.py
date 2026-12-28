"""Spur, helical, and herringbone gear: a root disc plus one involute tooth, patterned around center.

Each tooth flank is one circular arc through three points of the true involute: where the
flank starts, on the pitch circle, and on the tip circle. That is within a few hundredths of
a millimetre of the involute for ordinary gears, well below 3D-printing tolerance. Every point
comes from parameter formulas, so the gear follows module, tooth count, pressure angle, and
helix angle when they are changed in Fusion.

- Straight spur gear (`helix_angle` omitted or 0): extrudes one tooth and circular-patterns it.
- Helical gear (`helix_angle` non-zero): lofts one tooth across 5 twisted cross-sections
  (`twist = thickness * tan(helix_angle) / pitch_r`) and circular-patterns it.
- Herringbone / double-helical gear (`herringbone: true` with non-zero `helix_angle`): lofts
  lower (`0 -> thickness/2`, twisting `0 -> +twist/2`) and upper (`thickness/2 -> thickness`,
  twisting `+twist/2 -> 0`) halves meeting at a sharp V-chevron midplane and patterns both halves.
"""
import re

from .base import BaseShape

_NAME = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
_AXIS = {'xy': 'z', 'xz': 'y', 'yz': 'x'}
_MIN_TEETH = 8  # fewer gives pointed teeth with a 20 degree pressure angle
_MAX_HELIX_DEG = 45.0


def _num(v):
    try:
        return float(str(v).strip())
    except ValueError:
        return None


def _deg_num(v):
    return _num(re.sub(r'\s*deg$', '', str(v).strip(), flags=re.IGNORECASE))


def _with_unit(v, unit):
    """A bare number gets a unit; anything else is used as written."""
    return f'{v} {unit}' if _num(v) is not None else f'({v})'


def _is_zero(v):
    return _num(re.sub(r'\s*(mm|deg)$', '', str(v).strip(), flags=re.IGNORECASE)) == 0


class SpurGear(BaseShape):
    op = 'spur_gear'
    name = 'Spur / helical / herringbone gear'
    order = 10
    schema = {
        'module': {'type': ['string', 'number']},
        'teeth': {'type': ['string', 'number']},
        'thickness': {'type': ['string', 'number']},
        'pressure_angle': {'type': ['string', 'number']},
        'helix_angle': {'type': ['string', 'number']},
        'herringbone': {'type': 'boolean'},
        'rotate': {'type': ['string', 'number']},
        'bore': {'type': ['string', 'number']},
    }
    prompt = '''{"op": "spur_gear", "id": name, "module": length, "teeth": count, "thickness": length,
 "center": [a, b] (optional, default [0, 0]), "plane": "xy"|"xz"|"yz" (optional, default "xy"), "offset": length (optional),
 "pressure_angle": angle (optional, default "20 deg"), "helix_angle": angle (optional, default "0 deg", ±45 deg max),
 "herringbone": true|false (optional, default false; double-helical chevron teeth when helix_angle != 0),
 "rotate": angle (optional), "bore": diameter (optional), "mode": "new_body"|"join" (optional)}
  An involute spur, helical, or herringbone gear in one step; transverse pitch diameter is module * teeth.
  The step's "id" names the finished gear. Gears that mesh share module and pressure angle, use opposite
  helix_angle signs (e.g. "25 deg" and "-25 deg") for helical/herringbone pairs, and place centers
  module * (teeth1 + teeth2) / 2 apart.
  A gear at the origin has a tooth pointing along +a. For a second gear placed along +a, set "rotate": "180 deg / teeth2"
  when teeth2 is even (so a gap faces the first gear's tooth); leave rotate out when teeth2 is odd.
  Example: {"op": "spur_gear", "id": "gear2", "module": "gear_module", "teeth": "gear2_teeth", "thickness": "gear_thick",
   "helix_angle": "-25 deg", "herringbone": true, "center": ["gear_module * (gear1_teeth + gear2_teeth) / 2", 0], "bore": "8 mm"}'''

    def validate(self, step, where):
        for key in ('id', 'module', 'teeth', 'thickness'):
            if key not in step:
                raise ValueError(f'{where}: missing {key}')
        if not isinstance(step['id'], str) or not _NAME.match(step['id']):
            raise ValueError(f'{where}: id must be a snake_case name; it prefixes the gear\'s parameters')
        if step.get('plane', 'xy') not in _AXIS:
            raise ValueError(f'{where}: plane must be one of {tuple(_AXIS)}')
        if step.get('mode', 'new_body') not in ('new_body', 'join'):
            raise ValueError(f'{where}: mode must be "new_body" or "join"')
        c = step.get('center', [0, 0])
        if not (isinstance(c, list) and len(c) == 2):
            raise ValueError(f'{where}: center must be [a, b]')
        teeth = _num(step['teeth'])
        if teeth is not None and (teeth != int(teeth) or teeth < _MIN_TEETH):
            raise ValueError(f'{where}: teeth must be a whole number of at least {_MIN_TEETH}')
        if 'herringbone' in step and not isinstance(step['herringbone'], bool):
            raise ValueError(f'{where}: herringbone must be true or false')
        if 'helix_angle' in step:
            ha = step['helix_angle']
            if isinstance(ha, bool) or not isinstance(ha, (str, int, float)):
                raise ValueError(f'{where}: helix_angle must be an angle expression or number')
            h_deg = _deg_num(ha)
            if h_deg is not None and abs(h_deg) > _MAX_HELIX_DEG:
                raise ValueError(f'{where}: helix_angle must be within ±{_MAX_HELIX_DEG:g} deg')
        if step.get('herringbone'):
            if 'helix_angle' not in step or _is_zero(step['helix_angle']):
                raise ValueError(f'{where}: herringbone requires a non-zero helix_angle')

    def expand(self, step):
        gid = step['id']
        n = lambda key: f'{gid}_{key}'
        m = _with_unit(step['module'], 'mm')
        z = f'({step["teeth"]})'
        pa = _with_unit(step.get('pressure_angle', 20), 'deg')
        plane = step.get('plane', 'xy')
        center = step.get('center', [0, 0])
        cx, cy = center
        is_helical = ('helix_angle' in step) and not _is_zero(step['helix_angle'])
        is_herringbone = bool(step.get('herringbone', False)) and is_helical

        def inv_angle(r):  # polar angle of the flank at radius r, from the tooth's center line
            a = f'acos({n("base_r")} / {r})'
            return f'90 deg / {z} + (tan({pa}) - {pa} / 1 rad - tan({a}) + {a} / 1 rad) * 1 rad'

        params = {
            n('pitch_r'): f'{m} * {z} / 2',
            n('base_r'): f'{n("pitch_r")} * cos({pa})',
            n('tip_r'): f'{n("pitch_r")} + {m}',
            n('root_r'): f'{n("pitch_r")} - 1.25 * {m}',
            # The flank starts on the base circle, or on the root circle when that is larger;
            # the 0.001 mm keeps acos() inside its domain after rounding.
            n('flank_r'): f'({n("base_r")} + {n("root_r")} + abs({n("base_r")} - {n("root_r")})) / 2 + 0.001 mm',
            n('rotate_angle'): _with_unit(step.get('rotate', 0), 'deg'),
            n('pitch_angle'): f'90 deg / {z}',
            n('flank_angle'): inv_angle(n('flank_r')),
            n('tip_angle'): inv_angle(n('tip_r')),
        }

        thick = step['thickness']
        thick_expr = _with_unit(thick, 'mm')
        if is_helical:
            params[n('helix_angle')] = _with_unit(step['helix_angle'], 'deg')
            params[n('twist_angle')] = f'(({thick_expr}) * tan({n("helix_angle")}) / {n("pitch_r")}) * 1 rad'

        flank, tip, pitch = n('flank_angle'), n('tip_angle'), n('pitch_angle')

        def tooth_profile(turn_base):
            def at(r, angle, sign):
                if angle:
                    turn = f'({turn_base}) {sign} {angle}' if (' ' in turn_base) else f'{turn_base} {sign} {angle}'
                else:
                    turn = turn_base
                x = f'{r} * cos({turn})'
                y = f'{r} * sin({turn})'
                return [x if _is_zero(cx) else f'{cx} + {x}', y if _is_zero(cy) else f'{cy} + {y}']

            return {
                'type': 'profile',
                'start': center,
                'segments': [
                    {'to': at(n('flank_r'), flank, '-')},
                    {'to': at(n('tip_r'), tip, '-'), 'through': at(n('pitch_r'), pitch, '-')},
                    {'to': at(n('tip_r'), tip, '+'), 'through': at(n('tip_r'), None, '+')},
                    {'to': at(n('flank_r'), flank, '+'), 'through': at(n('pitch_r'), pitch, '+')},
                    {'to': center},
                ],
            }

        base_off = _with_unit(step['offset'], 'mm') if 'offset' in step else None

        def sketch(key, entity, extra_off=None):
            s = {'op': 'sketch', 'id': n(key), 'plane': plane, 'entities': [entity]}
            if extra_off is not None:
                s['offset'] = f'{base_off} + {extra_off}' if base_off is not None else extra_off
            elif 'offset' in step:
                s['offset'] = step['offset']
            return s

        steps = [
            sketch('root_sk', {'type': 'circle', 'center': center, 'diameter': f'2 * {n("root_r")}'}),
            {'op': 'extrude', 'id': n('root'), 'sketch': n('root_sk'), 'distance': thick,
             'mode': step.get('mode', 'new_body')},
        ]

        if not is_helical:
            steps += [
                sketch('tooth_sk', tooth_profile(n('rotate_angle'))),
                {'op': 'extrude', 'id': n('tooth'), 'sketch': n('tooth_sk'), 'distance': thick, 'mode': 'join'},
                {'op': 'circular_pattern', 'id': gid, 'feature': n('tooth'), 'axis': _AXIS[plane],
                 'center': center, 'quantity': step['teeth']},
            ]
        else:
            # 5 slices along thickness: linear twist for helical; V-chevron twist (0 -> 0.5 -> 0) for herringbone
            z_fracs = (0, '0.25', '0.5', '0.75', 1)
            t_fracs = (0, '0.25', '0.5', '0.25', 0) if is_herringbone else (0, '0.25', '0.5', '0.75', 1)
            sk_ids = []
            for idx, (zf, tf) in enumerate(zip(z_fracs, t_fracs)):
                if tf == 0:
                    turn_expr = n('rotate_angle')
                elif tf == 1:
                    turn_expr = f'{n("rotate_angle")} + {n("twist_angle")}'
                else:
                    turn_expr = f'{n("rotate_angle")} + {tf} * {n("twist_angle")}'
                if zf == 0:
                    extra_off = None
                elif zf == 1:
                    extra_off = thick_expr
                else:
                    extra_off = f'{zf} * {thick_expr}'
                sk_key = f'tooth_sk_{idx}'
                steps.append(sketch(sk_key, tooth_profile(turn_expr), extra_off=extra_off))
                sk_ids.append(n(sk_key))

            if is_herringbone:
                steps += [
                    {'op': 'loft', 'id': n('tooth_lo'), 'sketches': sk_ids[:3], 'mode': 'join'},
                    {'op': 'loft', 'id': n('tooth_hi'), 'sketches': sk_ids[2:], 'mode': 'join'},
                    {'op': 'circular_pattern', 'id': gid, 'features': [n('tooth_lo'), n('tooth_hi')],
                     'axis': _AXIS[plane], 'center': center, 'quantity': step['teeth']},
                ]
            else:
                steps += [
                    {'op': 'loft', 'id': n('tooth'), 'sketches': sk_ids, 'mode': 'join'},
                    {'op': 'circular_pattern', 'id': gid, 'feature': n('tooth'),
                     'axis': _AXIS[plane], 'center': center, 'quantity': step['teeth']},
                ]

        if 'bore' in step:
            steps += [
                sketch('bore_sk', {'type': 'circle', 'center': center, 'diameter': step['bore']}),
                {'op': 'extrude', 'id': n('bore'), 'sketch': n('bore_sk'), 'distance': thick, 'mode': 'cut'},
            ]
        return params, steps
