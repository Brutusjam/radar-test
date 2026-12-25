"""Demo-Quelle: simulierter Verkehr über Uri mit Beispieldaten.

Liefert dieselben Felder wie adsb.fi, adsb.lol und adsbdb, damit der ganze Server ohne
Internet und auch nachts getestet werden kann. Alle Flüge sind erfunden.
"""
import math
import time
import zlib

from . import geo

AIRPORTS = {
    'ZRH': (47.4647, 8.5492, 'Zurich'), 'FCO': (41.8003, 12.2389, 'Rome'), 'BSL': (47.5896, 7.5299, 'Bale'),
    'NAP': (40.8860, 14.2908, 'Naples'), 'FRA': (50.0333, 8.5706, 'Frankfurt am Main'),
    'AMS': (52.3086, 4.7639, 'Amsterdam'), 'TLV': (32.0114, 34.8867, 'Tel Aviv-Yafo'),
    'OLB': (40.8987, 9.5176, 'Olbia'), 'GVA': (46.2381, 6.1090, 'Geneva'), 'CTA': (37.4668, 15.0664, 'Catania'),
    'MUC': (48.3538, 11.7861, 'Munich'), 'AUH': (24.4330, 54.6511, 'Abu Dhabi'), 'JFK': (40.6398, -73.7789, 'New York'),
    'JNB': (-26.1392, 28.2460, 'Johannesburg'), 'BGY': (45.6739, 9.7042, 'Bergamo'), 'BRU': (50.9014, 4.4844, 'Brussels'),
    'MXP': (45.6306, 8.7231, 'Ferno'), 'LHR': (51.4700, -0.4543, 'London'),
}
AIRLINES = {
    'SWR': ('Swiss International Air Lines', 'LX'), 'EZS': ('easyJet Switzerland', 'DS'),
    'DLH': ('Lufthansa', 'LH'), 'KLM': ('KLM Royal Dutch Airlines', 'KL'), 'ELY': ('El Al Israel Airlines', 'LY'),
    'EDW': ('Edelweiss Air', 'WK'), 'ETD': ('Etihad Airways', 'EY'), 'ITY': ('ITA Airways', 'AZ'),
    'RYR': ('Ryanair', 'FR'), 'BAW': ('British Airways', 'BA'),
}

# cs, hex, reg, typ, kat, route (von, nach, Flugnummer) oder None, Betreiber, Höhe ft, Vario ft/min,
# Geschwindigkeit kt, seitlicher Abstand zu Erstfeld km, Periode s, Phase s
FLIGHTS = [
    ('SWR1730', '4b1a01', 'HB-JCA', 'BCS3', 'A3', ('ZRH', 'FCO', 'LX1730'), None, 24000, 1800, 430, 3.2, 840, 0),
    ('EZS1293', '4b2b11', 'HB-JXK', 'A20N', 'A3', ('BSL', 'NAP', 'DS1293'), None, 36000, 0, 450, -9.0, 900, 120),
    ('DLH234', '3c6a01', 'D-AIDA', 'A321', 'A3', ('FRA', 'OLB', 'LH234'), None, 37000, 0, 470, 18.0, 960, 260),
    ('KLM1599', '484a01', 'PH-BXA', 'B738', 'A3', ('AMS', 'FCO', 'KL1599'), None, 35000, 0, 460, -24.0, 1020, 380),
    ('ELY347', '738065', '4X-EKA', 'B738', 'A3', ('TLV', 'ZRH', 'LY347'), None, 17000, -1600, 380, 7.5, 1080, 500),
    ('EDW262', '4b1c22', 'HB-JLT', 'A320', 'A3', ('ZRH', 'OLB', 'WK262'), None, 21000, 2200, 410, -36.0, 900, 640),
    ('ETD55', '896401', 'A6-BLA', 'B789', 'A5', ('AUH', 'ZRH', 'EY55'), None, 23000, -1400, 400, 28.0, 1140, 760),
    ('ITY610', '33ff01', 'EI-IFA', 'A359', 'A5', ('FCO', 'BRU', 'AZ610'), None, 39000, 0, 480, -14.0, 1200, 900),
    ('SWR288', '4b1d88', 'HB-JNA', 'B77W', 'A5', ('ZRH', 'JNB', 'LX288'), None, 27000, 1500, 440, 11.0, 1260, 1030),
    ('SWR1652', '4b1e52', 'HB-AZA', 'E295', 'A3', ('ZRH', 'CTA', 'LX1652'), None, 26000, 1600, 420, 1.8, 1320, 1150),
    ('DLH5XN', '3c4b55', 'D-ACNA', 'CRJ9', 'A2', ('MUC', 'GVA', 'LH2338'), None, 33000, 0, 430, 22.0, 1100, 300),
    ('RYR4TQ', '4ca9a1', 'EI-HEA', 'B38M', 'A3', ('BGY', 'BRU', 'FR8827'), None, 34000, 0, 450, 32.0, 980, 700),
    ('HBVSA', '4b4c24', 'HB-VSA', 'PC24', 'A2', None, 'Privat (Beispiel)', 31000, 0, 400, -5.0, 1400, 200),
    ('SAZ21', '4b5e21', 'HB-ZRA', 'EC45', 'A7', None, 'Schweizerische Rettungsflugwacht (Rega)', 5200, 0, 110, 1.2, 1500, 980),
    ('HBFXA', '4b4f0a', 'HB-FXA', 'PC12', 'A1', None, 'Pilatus Flugzeugwerke AG', 8000, 0, 220, -3.5, 1600, 600),
    ('HBCXY', '4b3c77', 'HB-CXY', 'C172', 'A1', None, 'Motorfluggruppe (Beispiel)', 9000, 0, 95, 9.0, 1700, 400),
]
# Für den Hinweis «Zum ersten Mal»: alles gilt als schon gesehen, ausser Embraer 195-E2 und Etihad
SEEN_BEFORE = ({('type', f[3]) for f in FLIGHTS} - {('type', 'E295')}
               | {('airline', n) for n in ('Swiss', 'Helvetic', 'easyJet', 'Lufthansa', 'KLM', 'El Al', 'Edelweiss', 'ITA Airways', 'Ryanair', 'Rega')})
OWNERS = {'SWR': 'Swiss International Air Lines'}


class DemoSource:
    name = 'demo'
    seen_before = SEEN_BEFORE

    def __init__(self, lat0: float, lon0: float):
        self.lat0, self.lon0 = lat0, lon0
        self.tracks = {}
        for f in FLIGHTS:
            cs, hx, reg, typ, cat, rt, owner, alt, vr, gs, miss, per, ph = f
            if rt:
                o, d = AIRPORTS[rt[0]], AIRPORTS[rt[1]]
                # Kurs am Punkt der Route, der Erstfeld am nächsten liegt
                xt, at = geo.cross_track_km(o[0], o[1], d[0], d[1], lat0, lon0)
                b0 = geo.bearing_deg(o[0], o[1], d[0], d[1])
                p = geo.destination(o[0], o[1], b0, at)
                trk = geo.bearing_deg(p[0], p[1], d[0], d[1])
            else:
                trk = {'SAZ21': 200.0, 'HBVSA': 335.0, 'HBCXY': 75.0}.get(cs, zlib.crc32(cs.encode()) % 360)
            self.tracks[hx] = dict(cs=cs, reg=reg, typ=typ, cat=cat, rt=rt, owner=owner, alt=alt, vr=vr,
                                   gs=gs, miss=miss, per=per, ph=ph, trk=trk)

    async def close(self):
        pass

    def _pos(self, t: dict, now: float):
        s = ((now + t['ph']) % t['per']) - t['per'] / 2          # Sekunden relativ zum nächsten Punkt
        d = t['gs'] * 1.852 / 3600 * s                            # km entlang des Kurses
        a = math.radians(t['trk'])
        ux, uy = math.sin(a), math.cos(a)
        x = t['miss'] * uy + d * ux                               # seitlich versetzt, senkrecht zum Kurs
        y = -t['miss'] * ux + d * uy
        alt = t['alt'] + t['vr'] * s / 60
        alt = max(1500, min(41000, alt))
        lat = self.lat0 + math.degrees(y / geo.R_KM)
        lon = self.lon0 + math.degrees(x / (geo.R_KM * math.cos(math.radians(self.lat0))))
        return x, y, lat, lon, alt

    async def positions(self, lat: float, lon: float, radius_nm: int) -> tuple[list[dict], float]:
        now = time.time()
        out = []
        for hx, t in self.tracks.items():
            x, y, la, lo, alt = self._pos(t, now)
            if math.hypot(x, y) > radius_nm * 1.852:
                continue
            out.append({
                'hex': hx, 'flight': t['cs'].ljust(8), 'r': t['reg'], 't': t['typ'], 'category': t['cat'],
                'lat': la, 'lon': lo, 'alt_baro': int(alt - 300), 'alt_geom': int(alt), 'gs': t['gs'],
                'track': t['trk'], 'geom_rate': t['vr'], 'baro_rate': t['vr'], 'seen_pos': 0.4, 'seen': 0.4,
            })
        return out, now

    async def route(self, cs: str) -> list[dict]:
        for t in self.tracks.values():
            if t['cs'] == cs and t['rt']:
                o, d, fl = t['rt']
                ai = AIRLINES.get(cs[:3])

                def ap(code):
                    la, lo, mun = AIRPORTS[code]
                    return {'iata': code, 'icao': None, 'name': None, 'municipality': mun, 'lat': la, 'lon': lo}
                return [{'flight': fl, 'airline': {'name': ai[0], 'icao': cs[:3], 'iata': ai[1]} if ai else None,
                        'origin': ap(o), 'destination': ap(d)}]
        return []

    async def aircraft(self, hex_id: str) -> dict | None:
        t = self.tracks.get(hex_id)
        if not t:
            return None
        return {'reg': t['reg'], 'type_icao': t['typ'], 'type': None, 'manufacturer': None, 'owner': t['owner']}

    async def qnh(self, station: str) -> float | None:
        return 1018.0
