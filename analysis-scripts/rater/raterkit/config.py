"""Round config: load, default and check.

A round config is a TOML file (round.toml, Python 3.11 and later) or a JSON file (round.json) with the same keys:

  name      round name (letters, digits, - and _); names the folder and the registry entries
  title     page title (default: name)
  mode      'blind' (one grade per crop, from the buttons), 'cards' (readings are shown as cards, the pick is the card
            the user agrees with) or 'tap' (the user taps a point in the crop, for example an eye, then confirms with the
            Next button; see below)
  seed      seed of the item shuffle (no two frames of one burst next to each other); omit to keep the row order
  dir       round folder (items.json, img/, picks.csv, ...); environment variables are expanded; default
            $MAGPIE_SCRATCH/raterkit/<name>
  exclusion 'error' (default), 'drop' or 'allow': what build does with a frame that an earlier round already showed
  registry  registry file (default $MAGPIE_SCRATCH/raterkit/registry.csv)

  [server]  host ('auto' = the Wi-Fi address, the default; a bind address; never 0.0.0.0), port (default 8120)
  [crop]    policy 'wide' (the crop image is width x height image pixels around the zone, the zone padded by margin when it
            is larger) or 'zone' (the zone plus pad on every side); quality (JPEG, default 88); card_max (longest side of a
            card visual). The page view: view 'fit' (default: scale so the whole zone plus fit_margin css px of context fills
            the stage; upscaling is pixelated, downscaling smooth; the scale is shown) or '100' (fixed 100 %, one image pixel
            per css px, the zone centred); levels (the scales the double-tap cycles after fit, default [1, 2] = 100 % and
            200 %); pinch (two-finger zoom, default true). Swipes change the item only at the fit scale.
            Tap mode: the row's `box` is the subject box; the crop is that box padded by crop.pad_frac on every side (at least
            crop.min_side px a side) with policy 'subject', and the page fits the whole crop to the screen. A single short tap
            (no movement, not part of a pinch or double-tap) puts a marker at that image point, a later tap moves it. The
            buttons are `next` (confirm the marker, advance, the only one that needs a marker), `noeye` and `cant`; when no
            [[buttons]] are given the three defaults TAP_BUTTONS are used. picks.csv then also records the tapped point in
            crop pixels (cx, cy), in stored-frame pixels (fx, fy; the crop window and orientation of the item map it back)
            and the zoom (page scale, 1 = one crop pixel per css px) when it was tapped. skip is off in tap mode.
  instruction  optional one line shown above the crop (for example 'Rate the highlighted edges')
  [highlight]  optional per-item overlay (PNG aligned to the crop, see items.build): label (button text, default 'Overlay'),
               hotkey (default 'h'), default_on (shown at the start, default true). The button toggles it.
  [[buttons]]  label, value, hotkey, size ('main' row or 'side' row), weight (relative width in its row, default 1)
  skip      true (default): a Skip button (value skip, hotkey 0) in the side row; Undo (hotkey u) is always there
  [[cards]]    cards mode, in the order shown: key (a-z0-9), title, hotkey; one pick button per card, in the same order
  [[info]]     cards mode: field (a key of the item's public info), label, digits

Blind mode sends the page nothing but the crop and the position: no info fields, no cards. build() refuses a blind round
that has them.
"""

import json
import os
import re

NAME_RE = re.compile(r'^[A-Za-z0-9_-]+$')
KEY_RE = re.compile(r'^[a-z0-9]+$')
VALUE_RE = re.compile(r'^[a-z0-9_]+$')

TAP_BUTTONS = [
    dict(label='Next', value='next', hotkey='n', size='main', weight=1.3),
    dict(label='No eye visible', value='noeye', hotkey='x', size='main', weight=1),
    dict(label="Can't tell", value='cant', hotkey='c', size='main', weight=1),
]  # tap mode defaults

DEFAULTS = dict(
    title='',
    mode='blind',
    seed=None,
    exclusion='error',
    registry='',
    dir='',
    server=dict(host='auto', port=8120),
    crop=dict(
        policy='wide',
        pad_frac=0.15,
        min_side=160,
        width=560,
        height=720,
        margin=60,
        pad=0,
        quality=88,
        card_max=360,
        view='fit',
        fit_margin=24,
        levels=[1, 2],
        pinch=True,
    ),  # fmt: skip
    instruction='',
    highlight={},
    buttons=[],
    skip=True,
    cards=[],
    info=[],
)


def scratch():
    """$MAGPIE_SCRATCH, else the current folder"""
    return os.environ.get('MAGPIE_SCRATCH', '.')


def expand(p):
    """a path with environment variables and ~ expanded"""
    return os.path.expanduser(os.path.expandvars(p))


def default_registry():
    """the registry file: $MAGPIE_SCRATCH/raterkit/registry.csv"""
    return os.path.join(scratch(), 'raterkit', 'registry.csv')


def read_file(path):
    """dict of a .toml or .json file"""
    if path.lower().endswith('.json'):
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    try:
        import tomllib
    except ImportError:
        raise SystemExit('reading %s needs Python 3.11 or later (tomllib); use a round.json instead' % path)
    with open(path, 'rb') as f:
        return tomllib.load(f)


def merge(d, base):
    """base with the keys of d laid over it (one level of nested tables)"""
    out = {k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v) for k, v in base.items()}
    for k, v in d.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = v
    return out


def check(cfg):
    """cfg itself after checking it; ValueError names the first problem"""
    if not NAME_RE.match(str(cfg.get('name', ''))):
        raise ValueError('name: letters, digits, - and _ only')
    if cfg['mode'] not in ('blind', 'cards', 'tap'):
        raise ValueError('mode: blind, cards or tap')
    if cfg['exclusion'] not in ('error', 'drop', 'allow'):
        raise ValueError('exclusion: error, drop or allow')
    if cfg['crop']['policy'] not in ('wide', 'zone', 'subject'):
        raise ValueError('crop.policy: wide, zone or subject')
    if str(cfg['crop']['view']) not in ('fit', '100'):
        raise ValueError('crop.view: fit or 100')
    keys = []
    for b in cfg['buttons']:
        if not VALUE_RE.match(str(b.get('value', ''))) or not b.get('label'):
            raise ValueError('buttons: every button needs a label and a value (a-z0-9_)')
        if b.get('size', 'main') not in ('main', 'side'):
            raise ValueError('buttons.size: main or side')
        keys.append(b['value'])
    for c in cfg['cards']:
        if not KEY_RE.match(str(c.get('key', ''))):
            raise ValueError('cards: every card needs a key (a-z0-9)')
        keys.append(c['key'])
    if cfg['skip']:
        keys.append('skip')
    if len(set(keys)) != len(keys):
        raise ValueError('button values and card keys must be unique (skip is reserved when skip = true)')
    if cfg['mode'] in ('blind', 'tap'):
        if cfg['cards'] or cfg['info']:
            raise ValueError('%s mode: no cards and no info fields (the page must show the crop only)' % cfg['mode'])
        if not cfg['buttons']:
            raise ValueError('%s mode: at least one button' % cfg['mode'])
        if cfg['mode'] == 'tap':
            if 'next' not in keys:
                raise ValueError('tap mode: a button with the value next (confirms the marker)')
            if cfg['skip']:
                raise ValueError('tap mode: skip = false (the buttons already cover no eye and cannot tell)')
            if cfg['crop']['policy'] != 'subject':
                raise ValueError('tap mode: crop.policy = subject')
    else:
        if not cfg['cards']:
            raise ValueError('cards mode: at least one card')
        if cfg['buttons']:
            raise ValueError('cards mode: the pick buttons are the cards; drop [[buttons]]')
    hot = [h for h in [b.get('hotkey') for b in cfg['buttons']] + [c.get('hotkey') for c in cfg['cards']] if h]
    hot += ['0'] if cfg['skip'] else []
    if cfg['highlight']:
        hot.append(cfg['highlight'].get('hotkey', 'h'))
    if len(set(hot)) != len(hot) or 'u' in hot or 'f' in hot:
        raise ValueError('hotkeys must be unique; u (Undo) and f (Fit) are taken')
    return cfg


def normalise(raw):
    """a raw config dict with the defaults laid in: card hotkeys 1..N when not given, button defaults, resolved dir/registry"""
    cfg = merge(raw, DEFAULTS)
    if cfg['mode'] == 'tap':
        if not raw.get('buttons'):
            cfg['buttons'] = [dict(b) for b in TAP_BUTTONS]
        if 'skip' not in raw:
            cfg['skip'] = False
        if 'policy' not in raw.get('crop', {}):
            cfg['crop']['policy'] = 'subject'
        if 'fit_margin' not in raw.get('crop', {}):
            cfg['crop']['fit_margin'] = 0  # the whole crop fills the stage
    cfg['title'] = cfg['title'] or str(cfg.get('name', ''))
    cfg['buttons'] = [dict({'size': 'main', 'weight': 1}, **b) for b in cfg['buttons']]
    cfg['cards'] = [dict(c, title=c.get('title', c.get('key', ''))) for c in cfg['cards']]
    for i, c in enumerate(cfg['cards']):
        c.setdefault('hotkey', str(i + 1))
    cfg['info'] = [dict({'digits': None}, **x) for x in cfg['info']]
    if cfg['highlight']:
        cfg['highlight'] = dict({'label': 'Overlay', 'hotkey': 'h', 'default_on': True}, **cfg['highlight'])
    check(cfg)
    cfg['dir'] = os.path.abspath(expand(cfg['dir'])) if cfg['dir'] else os.path.join(scratch(), 'raterkit', cfg['name'])
    cfg['registry'] = expand(cfg['registry']) if cfg['registry'] else default_registry()
    return cfg


def load(path):
    """the normalised config of a round.toml / round.json file"""
    return normalise(read_file(path))


def page_config(cfg):
    """the part of the config the page needs (config.json): nothing about seeds, folders, hosts or strata"""
    return dict(
        name=cfg['name'],
        title=cfg['title'],
        mode=cfg['mode'],
        buttons=[dict(label=b['label'], value=b['value'], hotkey=b.get('hotkey', ''), size=b['size'], weight=b['weight'])
                 for b in cfg['buttons']],
        skip=bool(cfg['skip']),
        cards=[dict(key=c['key'], title=c['title'], hotkey=c['hotkey']) for c in cfg['cards']],
        info=[dict(field=x['field'], label=x.get('label', x['field']), digits=x['digits']) for x in cfg['info']],
        view=str(cfg['crop']['view']),
        crop_policy=cfg['crop']['policy'],
        fit_margin=cfg['crop']['fit_margin'],
        levels=cfg['crop']['levels'],
        pinch=bool(cfg['crop']['pinch']),
        instruction=cfg['instruction'],
        highlight=cfg['highlight'],
    )  # fmt: skip


def allowed_picks(cfg):
    """the pick values the server accepts: button values, card keys, skip"""
    out = [b['value'] for b in cfg['buttons']] + [c['key'] for c in cfg['cards']]
    return out + (['skip'] if cfg['skip'] else [])
