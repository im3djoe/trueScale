##--------------------------------------------------------------------------
##
## ScriptName : trueScale
## Author     : Joe Wu
## URL        : http://im3djoe.com
## LastUpdate : 2026/08
##            : measure and scale model to real size 
## Version    : public test
##            
## Other Note : test in maya 2027 windows
##
## Install    : copy and paste script into a python tab in maya script editor
##--------------------------------------------------------------------------


import math
import re
import traceback
import maya.cmds as mc
import maya.api.OpenMaya as oma


_WIN = 'trueScaleUI'
_C = {}
_ST = {'mode': None, 'pair': None, 'node': None, 'cur': [0.0, 0.0, 0.0], 'axis': 'X'}

_UNITS = {'cm': 1.0, 'mm': 0.1, 'm': 100.0, 'in': 2.54, 'ft': 30.48}
_UNIT_ORDER = ['cm', 'mm', 'm', 'in', 'ft']

_SCENE_UNITS = {
    'mm': 0.1, 'millimeter': 0.1,
    'cm': 1.0, 'centimeter': 1.0,
    'm': 100.0, 'meter': 100.0,
    'in': 2.54, 'inch': 2.54,
    'ft': 30.48, 'foot': 30.48,
    'yd': 91.44, 'yard': 91.44,
    'km': 100000.0, 'kilometer': 100000.0,
    'mi': 160934.4, 'mile': 160934.4,
}

_ANCHORS = ['Center', 'Pivot', 'Min', 'World origin']


def _k():
    return _SCENE_UNITS.get(mc.currentUnit(q=True, linear=True), 1.0)


def _pos(item):
    if '[' in item:
        v = mc.pointPosition(item, w=True)
    else:
        v = mc.xform(item, q=True, ws=True, rp=True)
    return oma.MPoint(v[0], v[1], v[2])


def _transform_of(name):
    n = name.split('.')[0]
    if mc.objectType(n) != 'transform':
        p = mc.listRelatives(n, p=True, f=True)
        n = p[0] if p else n
    return n


def _world_scale(node):
    m = mc.xform(node, q=True, ws=True, m=True)
    return [math.sqrt(m[i * 4] ** 2 + m[i * 4 + 1] ** 2 + m[i * 4 + 2] ** 2)
            for i in range(3)]


def get_pair():
    sel = mc.ls(sl=True, fl=True, l=True) or []
    if not sel:
        return None

    comps = [s for s in sel if re.search(r'\.(vtx|cv|pt)\[', s)]
    if len(comps) < 2:
        edges = [s for s in sel if re.search(r'\.e\[', s)]
        if len(edges) == 1:
            conv = mc.polyListComponentConversion(edges, fe=True, tv=True) or []
            comps = mc.ls(conv, fl=True, l=True) or []

    if len(comps) < 2:
        return None
    return comps[0], comps[-1], _transform_of(comps[0])


def get_node():
    sel = mc.ls(sl=True, l=True) or []
    return _transform_of(sel[0]) if sel else None


def measure_pair(c0, c1, node, solo=False):
    p0, p1 = _pos(c0), _pos(c1)
    if not solo:
        return (p1 - p0).length() * _k(), 'XYZ'

    m = mc.xform(node, q=True, ws=True, m=True)
    inv = oma.MMatrix(m).inverse()
    d = (p1 * inv) - (p0 * inv)
    i = max(range(3), key=lambda n: abs(d[n]))
    return abs(d[i]) * _world_scale(node)[i] * _k(), 'XYZ'[i]


def measure_bbox(node):
    b = mc.exactWorldBoundingBox(node)
    k = _k()
    return [(b[3] - b[0]) * k, (b[4] - b[1]) * k, (b[5] - b[2]) * k]


def base_size(node, cur_cm, axis):
    s = mc.getAttr('%s.scale%s' % (node, axis))
    return cur_cm / s if abs(s) > 1e-9 else 0.0


def _anchor_pos(anchor, node, pair=None):
    if anchor == 'Pivot':
        v = mc.xform(node, q=True, ws=True, rp=True)
        return oma.MPoint(v[0], v[1], v[2])
    if anchor == 'World origin':
        return oma.MPoint(0, 0, 0)
    b = mc.xform(node, q=True, ws=True, bb=True)
    if anchor == 'Min':
        return oma.MPoint(b[0], b[1], b[2])
    if pair:
        p0, p1 = _pos(pair[0]), _pos(pair[1])
        return oma.MPoint((p0.x + p1.x) * .5, (p0.y + p1.y) * .5, (p0.z + p1.z) * .5)
    return oma.MPoint((b[0] + b[3]) * .5, (b[1] + b[4]) * .5, (b[2] + b[5]) * .5)


def scale_node(node, target_cm, cur_cm, axes, anchor='Center', pair=None):
    bad = [ax for ax in axes
           if mc.getAttr('%s.scale%s' % (node, ax), lock=True)
           or mc.connectionInfo('%s.scale%s' % (node, ax), isDestination=True)]
    if bad:
        mc.warning('trueScale: locked/connected -> scale%s' % ', scale'.join(bad))
        return None

    factor = target_cm / cur_cm
    before = _anchor_pos(anchor, node, pair)
    mc.undoInfo(openChunk=True, chunkName='trueScale')
    try:
        for ax in axes:
            a = '%s.scale%s' % (node, ax)
            base = base_size(node, cur_cm, ax) if ax == axes[0] else None
            if base and len(axes) == 1:
                mc.setAttr(a, target_cm / base)
            else:
                mc.setAttr(a, mc.getAttr(a) * factor)
        d = before - _anchor_pos(anchor, node, pair)
        if d.length() > 1e-9:
            mc.xform(node, r=True, ws=True, t=(d.x, d.y, d.z))
    finally:
        mc.undoInfo(closeChunk=True)
    return factor


def _unit():
    return _UNITS.get(mc.optionMenu(_C['unit'], q=True, v=True), 1.0)


def _solo():
    return mc.optionMenu(_C['method'], q=True, v=True) == 'solo'


def _set_fields(vals, active):
    u = _unit()
    for i in range(3):
        on = i in active
        mc.floatField(_C['f%d' % i], e=True, v=vals[i] / u, ed=on, en=on,
                      bgc=(0.27, 0.27, 0.27) if on else (0.21, 0.21, 0.21))


def do_measure(*args):
    if not mc.window(_WIN, exists=True):
        return
    try:
        pair = get_pair()
        if pair:
            dist, axes = measure_pair(pair[0], pair[1], pair[2], _solo())
            _ST.update(mode='pair', pair=pair, node=pair[2],
                       cur=[dist, 0.0, 0.0], axis=axes)
            _set_fields(_ST['cur'], [0])
            mc.window(_WIN, e=True, title='trueScale  -  2 points (%s)' % axes)
            return

        node = get_node()
        if not node:
            _ST.update(mode=None, pair=None, node=None, cur=[0.0, 0.0, 0.0])
            _set_fields([0.0, 0.0, 0.0], [])
            mc.window(_WIN, e=True, title='trueScale')
            mc.warning('trueScale: select 2 points, 1 edge, or an object.')
            return

        _ST.update(mode='bbox', pair=None, node=node,
                   cur=measure_bbox(node), axis='XYZ')
        _set_fields(_ST['cur'], [0, 1, 2])
        mc.window(_WIN, e=True, title='trueScale  -  bbox (%s)' % node.split('|')[-1])
    except Exception as e:
        _ST.update(mode=None, pair=None, node=None, cur=[0.0, 0.0, 0.0])
        traceback.print_exc()
        mc.warning('trueScale: %s: %s' % (type(e).__name__, e))


def _apply(i):
    if not mc.window(_WIN, exists=True) or not _ST['mode']:
        mc.warning('trueScale: press Measure first.')
        return
    if _ST['mode'] == 'pair' and i != 0:
        return

    cur = _ST['cur'][i]
    tgt = mc.floatField(_C['f%d' % i], q=True, v=True) * _unit()
    if cur < 1e-9 or tgt <= 0:
        mc.warning('trueScale: invalid size.')
        return

    if not _solo():
        axes = 'XYZ'
    elif _ST['mode'] == 'pair':
        axes = _ST['axis']
    else:
        axes = 'XYZ'[i]

    f = scale_node(_ST['node'], tgt, cur, axes,
                   mc.optionMenu(_C['anchor'], q=True, v=True), _ST['pair'])
    if f:
        print('# trueScale: %s x%.6g  (%.2f%%)' % (axes, f, f * 100.0))
    do_measure()


def trueScale():
    global _C
    if mc.window(_WIN, exists=True):
        mc.deleteUI(_WIN)
    _C = {}
    _ST.update(mode=None, pair=None, node=None, cur=[0.0, 0.0, 0.0], axis='X')

    _C['win'] = mc.window(_WIN, title='trueScale', sizeable=False,
                          widthHeight=(330, 76), mxb=False, mnb=False)
    mc.columnLayout(adj=True, rs=3, cat=('both', 5))
    mc.separator(h=2, style='none')

    mc.rowLayout(nc=4, cw4=(72, 72, 72, 100), co4=(0, 2, 2, 4))
    for i in range(3):
        _C['f%d' % i] = mc.floatField(pre=4, v=0.0, ed=False, en=False,
                                      bgc=(0.21, 0.21, 0.21),
                                      ec=lambda *a, n=i: _apply(n))
    mc.button(l='Measure', h=20, c=do_measure)
    mc.setParent('..')

    mc.text(l='', h=6)

    mc.rowLayout(nc=3, cw3=(90, 110, 54), co3=(0, 2, 2))
    _C['method'] = mc.optionMenu(cc=lambda *a: do_measure())
    for m in ['uniform', 'solo']:
        mc.menuItem(l=m)
    _C['anchor'] = mc.optionMenu()
    for a in _ANCHORS:
        mc.menuItem(l=a)
    _C['unit'] = mc.optionMenu(cc=lambda *a: do_measure())
    for u in _UNIT_ORDER:
        mc.menuItem(l=u)
    mc.setParent('..')

    mc.separator(h=2, style='none')
    mc.showWindow(_C['win'])
    return _C['win']


trueScale()