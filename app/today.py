"""«Heute über Erstfeld»: zählt Überflüge im Nahbereich und merkt sich, was zum ersten Mal da war."""
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from . import names

TZ = ZoneInfo('Europe/Zurich')
GAP_S = 600                 # so lange weg, dann zählt dasselbe Flugzeug als neuer Überflug
SAVE_S = 60                 # so oft wird ein laufender Überflug höchstens gespeichert
LEARN_S = 7 * 86400         # in der ersten Woche wäre fast alles neu: nur merken, nicht melden
LAST = 5


def midnight(ts: float) -> float:
    return datetime.fromtimestamp(ts, TZ).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def fmt_int(n: float) -> str:
    return f'{round(n):,}'.replace(',', "'")


def title(d: dict) -> str:
    """«LX 288 · Swiss», «HB-VSA · Halter» oder nur das Rufzeichen."""
    fl, reg = d['flight'], d['reg'] or ''
    if fl != d['cs']:
        fl = re.sub(r'^([A-Z0-9]{2})(\d)', r'\1 \2', fl)
    elif reg and reg.replace('-', '') == fl:
        fl = reg
    name = d['carrier'] or d['airline_short']
    return f'{fl} · {name}' if name else fl


def picture(p: dict) -> str | None:
    """Adresse des kleinen Bilds mit Logo und Flugzeug, siehe bitmap_row() in main.py."""
    img = re.sub(r'^.*/|\?.*$', '', p.get('img') or '').replace('.svg', '' if '/img/' in (p.get('img') or '') else '.svg')
    logo = re.sub(r'^.*/|\.svg$', '', p.get('logo') or '')
    return f'/api/v1/bitmap/row.bin?img={img}&logo={logo}' if img or logo else None


class Today:
    def __init__(self, site: str, site_name: str, store=None, known=()):
        """known: schon Gesehenes als (Art, Schlüssel), nur für die Demo ohne Speicher."""
        self.site, self.name, self.store = site, site_name, store
        now = time.time()
        self.passes: list[dict] = store.passes(site, midnight(now) - GAP_S) if store else []
        self.firsts = {(k, v): t for k, v, t in store.firsts(site)} if store else dict.fromkeys(known, 0.0)

    def _open(self, hex_id: str, now: float) -> dict | None:
        return next((p for p in reversed(self.passes) if p['hex'] == hex_id and now - p['last'] <= GAP_S), None)

    def _first(self, kind: str, key: str | None, label: str | None, now: float) -> str | None:
        """Merkt sich den Typ oder die Airline. Gibt den Namen zurück, wenn er zum ersten Mal vorkommt."""
        if not key or (kind, key) in self.firsts:
            return None
        learning = self.store and now - min(self.firsts.values(), default=now) < LEARN_S
        self.firsts[kind, key] = now
        if self.store:
            self.store.first_add(self.site, kind, key, now)
        return None if learning else label

    def seen(self, d: dict, now: float):
        """Ein Flugzeug in der Luft ist im Nahbereich. d: Einzelheiten aus Tracker._detail()."""
        p = self._open(d['id'], now)
        new = p is None
        if new:
            start = midnight(now)
            self.passes = [q for q in self.passes if q['start'] >= start or now - q['last'] <= GAP_S]
            p = {'hex': d['id'], 'start': now, 'saved': 0.0, 'dist': 1e9, 'route': '', 'first': []}
            self.passes.append(p)
        p['last'] = now
        if d['dist_km'] < p['dist']:
            p['dist'], p['t'] = d['dist_km'], now
        before = (p.get('title'), p.get('type'), p.get('img'), p.get('logo'), p['route'], len(p['first']))
        if d['kind'] == 'route' or not p['route']:      # eine schon bekannte Strecke geht nicht wieder verloren
            p.update(title=title(d), type=d['type'], icao=d['type_icao'], heli=d['heli'],
                     img=d['img'] and d['img']['url'], logo=d['logo'])
            if d['kind'] == 'route':
                p.update(route=f"{d['from']['city']} – {d['to']['city']}", to=d['to']['city'], to_km=d['to_km'])
        p['first'] += filter(None, (self._first('type', d['type_icao'], d['type'], now),
                                    self._first('airline', d['carrier'], d['carrier'], now)))
        changed = before != (p['title'], p['type'], p['img'], p['logo'], p['route'], len(p['first']))
        if self.store and (new or changed or now - p['saved'] >= SAVE_S):
            p['saved'] = now
            self.store.pass_put(self.site, p)

    def hint(self, hex_id: str, now: float) -> str | None:
        p = self._open(hex_id, now)
        return f"Zum ersten Mal über {self.name}: {' und '.join(p['first'])}" if p and p['first'] else None

    def summary(self, now: float) -> dict:
        """Fertige Texte für die Anzeige."""
        start = midnight(now)
        ps = [p for p in self.passes if p['start'] >= start]
        far = max((p for p in ps if p.get('to_km')), key=lambda p: (p['to_km'], p['t']), default=None)

        def size(p):
            a = names.SIZE_M.get(p['icao'] or '')
            return a[0] * a[1] if a and not p['heli'] else 0
        big = max((p for p in ps if size(p)), key=lambda p: (size(p), p['t']), default=None)
        return {
            'count': len(ps),
            'farthest': far and {'title': far['to'], 'sub': f"{fmt_int(far['to_km'])} km · {far['title']}"},
            'biggest': big and {'title': big['type'], 'sub': f"{names.SIZE_M[big['icao']][0]:.1f} m lang · ".replace('.', ',') + big['title']},
            'last': [{'clock': datetime.fromtimestamp(p['t'], TZ).strftime('%H:%M'), 'title': p['title'], 'type': p['type'],
                      'route': p['route'], 'first': bool(p['first']), 'pic_bin': picture(p)}
                     for p in sorted(ps, key=lambda p: -p['t'])[:LAST]],
        }
