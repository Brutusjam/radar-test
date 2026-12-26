"""Deutsche Anzeigetexte: Typnamen, Städte, Airline-Farben, Helikopter."""
import re

# ICAO-Typcode -> lesbarer Name (die häufigsten Typen über der Zentralschweiz)
TYPE_NAMES = {
    'A318': 'Airbus A318', 'A319': 'Airbus A319', 'A320': 'Airbus A320', 'A321': 'Airbus A321',
    'A19N': 'Airbus A319neo', 'A20N': 'Airbus A320neo', 'A21N': 'Airbus A321neo',
    'BCS1': 'Airbus A220-100', 'BCS3': 'Airbus A220-300',
    'A332': 'Airbus A330-200', 'A333': 'Airbus A330-300', 'A338': 'Airbus A330-800', 'A339': 'Airbus A330-900',
    'A343': 'Airbus A340-300', 'A346': 'Airbus A340-600', 'A359': 'Airbus A350-900', 'A35K': 'Airbus A350-1000',
    'A388': 'Airbus A380',
    'B737': 'Boeing 737-700', 'B738': 'Boeing 737-800', 'B739': 'Boeing 737-900',
    'B37M': 'Boeing 737 MAX 7', 'B38M': 'Boeing 737 MAX 8', 'B39M': 'Boeing 737 MAX 9', 'B3XM': 'Boeing 737 MAX 10',
    'B752': 'Boeing 757-200', 'B763': 'Boeing 767-300', 'B764': 'Boeing 767-400',
    'B772': 'Boeing 777-200', 'B77L': 'Boeing 777-200LR', 'B77W': 'Boeing 777-300ER', 'B778': 'Boeing 777-8', 'B779': 'Boeing 777-9',
    'B788': 'Boeing 787-8', 'B789': 'Boeing 787-9', 'B78X': 'Boeing 787-10', 'B744': 'Boeing 747-400', 'B748': 'Boeing 747-8',
    'E170': 'Embraer 170', 'E75L': 'Embraer 175', 'E75S': 'Embraer 175', 'E190': 'Embraer 190', 'E195': 'Embraer 195',
    'E290': 'Embraer 190-E2', 'E295': 'Embraer 195-E2',
    'CRJ7': 'Bombardier CRJ700', 'CRJ9': 'Bombardier CRJ900', 'CRJX': 'Bombardier CRJ1000',
    'AT45': 'ATR 42-500', 'AT46': 'ATR 42-600', 'AT75': 'ATR 72-500', 'AT76': 'ATR 72-600', 'DH8D': 'De Havilland Dash 8-400',
    'PC24': 'Pilatus PC-24', 'PC12': 'Pilatus PC-12', 'PC6T': 'Pilatus PC-6 Porter', 'PC7': 'Pilatus PC-7', 'PC21': 'Pilatus PC-21',
    'C25A': 'Cessna Citation CJ2', 'C25B': 'Cessna Citation CJ3', 'C25C': 'Cessna Citation CJ4', 'C56X': 'Cessna Citation Excel',
    'C68A': 'Cessna Citation Latitude', 'C700': 'Cessna Citation Longitude', 'C510': 'Cessna Citation Mustang',
    'E55P': 'Embraer Phenom 300', 'E50P': 'Embraer Phenom 100', 'E545': 'Embraer Legacy 450', 'E550': 'Embraer Praetor 600',
    'GLF5': 'Gulfstream G550', 'GLF6': 'Gulfstream G650', 'GL5T': 'Bombardier Global 5000', 'GLEX': 'Bombardier Global Express',
    'GL7T': 'Bombardier Global 7500', 'CL35': 'Bombardier Challenger 350', 'CL60': 'Bombardier Challenger 600',
    'F2TH': 'Dassault Falcon 2000', 'FA7X': 'Dassault Falcon 7X', 'FA8X': 'Dassault Falcon 8X', 'F900': 'Dassault Falcon 900',
    'LJ45': 'Learjet 45', 'LJ75': 'Learjet 75', 'BE20': 'Beechcraft King Air 200', 'BE9L': 'Beechcraft King Air 90',
    'C150': 'Cessna 150', 'C152': 'Cessna 152', 'C172': 'Cessna 172', 'C182': 'Cessna 182',
    'C208': 'Cessna Caravan', 'P28A': 'Piper PA-28', 'P28B': 'Piper PA-28', 'DV20': 'Diamond DV20 Katana', 'DA40': 'Diamond DA40',
    'DA42': 'Diamond DA42', 'SR20': 'Cirrus SR20', 'SR22': 'Cirrus SR22', 'S22T': 'Cirrus SR22T', 'DR40': 'Robin DR400',
    'TBM9': 'Daher TBM 900', 'TBM8': 'Daher TBM 850',
    'EC35': 'Airbus H135', 'EC45': 'Airbus H145', 'H145': 'Airbus H145', 'EC30': 'Airbus H130', 'AS50': 'Airbus H125',
    'EC55': 'Airbus H155', 'EC75': 'Airbus H175', 'AS32': 'Airbus Super Puma', 'A109': 'Leonardo AW109',
    'A169': 'Leonardo AW169', 'A139': 'Leonardo AW139', 'B06': 'Bell 206', 'B407': 'Bell 407', 'R44': 'Robinson R44',
    'R66': 'Robinson R66', 'EC20': 'Airbus H120',
    'F35': 'Lockheed Martin F-35', 'FA18': 'Boeing F/A-18 Hornet', 'C130': 'Lockheed C-130 Hercules', 'A400': 'Airbus A400M',
}

# Länge und Spannweite in m, für «grösstes Flugzeug» (verglichen wird Länge mal Spannweite)
SIZE_M = {
    'A318': (31.4, 34.1), 'A319': (33.8, 35.8), 'A320': (37.6, 35.8), 'A321': (44.5, 35.8),
    'A19N': (33.8, 35.8), 'A20N': (37.6, 35.8), 'A21N': (44.5, 35.8), 'BCS1': (35.0, 35.1), 'BCS3': (38.7, 35.1),
    'A332': (58.8, 60.3), 'A333': (63.7, 60.3), 'A338': (58.8, 64.0), 'A339': (63.7, 64.0),
    'A343': (63.7, 60.3), 'A346': (75.3, 63.5), 'A359': (66.8, 64.8), 'A35K': (73.8, 64.8), 'A388': (72.7, 79.8),
    'B737': (33.6, 35.8), 'B738': (39.5, 35.8), 'B739': (42.1, 35.8),
    'B37M': (35.6, 35.9), 'B38M': (39.5, 35.9), 'B39M': (42.2, 35.9), 'B3XM': (43.8, 35.9),
    'B752': (47.3, 38.1), 'B763': (54.9, 47.6), 'B764': (61.4, 51.9),
    'B772': (63.7, 60.9), 'B77L': (63.7, 64.8), 'B77W': (73.9, 64.8), 'B778': (70.9, 71.8), 'B779': (76.7, 71.8),
    'B788': (56.7, 60.1), 'B789': (62.8, 60.1), 'B78X': (68.3, 60.1), 'B744': (70.7, 64.4), 'B748': (76.3, 68.4),
    'E170': (29.9, 26.0), 'E75L': (31.7, 28.7), 'E75S': (31.7, 26.0), 'E190': (36.2, 28.7), 'E195': (38.7, 28.7),
    'E290': (36.2, 33.7), 'E295': (41.6, 35.1), 'CRJ7': (32.3, 23.2), 'CRJ9': (36.2, 24.9), 'CRJX': (39.1, 26.2),
    'AT45': (22.7, 24.6), 'AT46': (22.7, 24.6), 'AT75': (27.2, 27.1), 'AT76': (27.2, 27.1), 'DH8D': (32.8, 28.4),
    'PC24': (16.8, 17.0), 'PC12': (14.4, 16.3), 'PC6T': (10.9, 15.9), 'PC7': (9.8, 10.4), 'PC21': (11.2, 9.1),
    'C25A': (14.5, 15.2), 'C25B': (15.6, 16.3), 'C25C': (16.3, 15.5), 'C56X': (16.0, 17.2), 'C68A': (19.0, 22.1),
    'C700': (22.3, 21.0), 'C510': (12.4, 13.2), 'E55P': (15.6, 15.9), 'E50P': (12.8, 12.3), 'E545': (19.7, 20.3),
    'E550': (20.7, 21.5), 'GLF5': (29.4, 28.5), 'GLF6': (30.4, 30.4), 'GL5T': (29.5, 28.7), 'GLEX': (30.3, 28.7),
    'GL7T': (33.8, 31.7), 'CL35': (20.9, 21.0), 'CL60': (20.9, 19.6), 'F2TH': (20.2, 21.4), 'FA7X': (23.4, 26.2),
    'FA8X': (24.5, 26.3), 'F900': (20.2, 21.4), 'LJ45': (17.7, 14.6), 'LJ75': (17.7, 15.5),
    'BE20': (13.4, 16.6), 'BE9L': (10.8, 15.3), 'C150': (7.3, 10.2), 'C152': (7.3, 10.2), 'C172': (8.3, 11.0),
    'C182': (8.8, 11.0), 'C208': (11.5, 15.9), 'P28A': (7.3, 10.8), 'P28B': (7.5, 10.8), 'DV20': (7.2, 10.8),
    'DA40': (8.1, 11.9), 'DA42': (8.6, 13.4), 'SR20': (7.9, 11.7), 'SR22': (7.9, 11.7), 'S22T': (7.9, 11.7),
    'DR40': (7.0, 8.7), 'TBM9': (10.7, 12.8), 'TBM8': (10.6, 12.7),
    'F35': (15.7, 10.7), 'FA18': (17.1, 12.3), 'C130': (29.8, 40.4), 'A400': (45.1, 42.4),
}

HELI_TYPES = {'EC35', 'EC45', 'H145', 'EC30', 'AS50', 'EC55', 'EC75', 'AS32', 'A109', 'A169', 'A139',
              'B06', 'B407', 'R44', 'R66', 'EC20', 'H160', 'AS65', 'S76'}

# Kleinflugzeuge mit Kolbenmotor
PISTON_TYPES = {'C150', 'C152', 'C172', 'C182', 'P28A', 'P28B', 'DV20', 'DA40', 'DA42', 'SR20', 'SR22', 'S22T', 'DR40'}
SLOW_MAX_KMH = 550   # schneller fliegt über Grund kein Kleinflugzeug und kein Helikopter, auch nicht mit starkem Rückenwind


def type_fits(icao_type: str | None, gs_kmh: float | None) -> bool:
    """False, wenn das Flugzeug für seinen Typ viel zu schnell ist: Dann ist der Eintrag in der Datenbank falsch."""
    return not (gs_kmh and gs_kmh > SLOW_MAX_KMH and (icao_type in PISTON_TYPES or icao_type in HELI_TYPES))


# Typische Reisegeschwindigkeit in km/h für die Schätzung der Flugzeit
def cruise_kmh(icao_type: str, heli: bool) -> float:
    if heli:
        return 230
    t = icao_type or ''
    if t.startswith(('AT4', 'AT7', 'DH8', 'PC12', 'PC6', 'BE', 'C208', 'TBM')):
        return 500
    if t.startswith(('C1', 'P28', 'DA4', 'DV20', 'SR2', 'S22T', 'DR40')):
        return 230
    return 800

# Flughafen (IATA) -> deutscher Stadtname. Vorrang vor dem Ort aus adsbdb,
# weil adsbdb oft die Gemeinde des Flughafens liefert (MXP -> «Ferno»).
CITY_BY_IATA = {
    'ZRH': 'Zürich', 'GVA': 'Genf', 'BSL': 'Basel', 'MLH': 'Basel', 'BRN': 'Bern', 'LUG': 'Lugano', 'SIR': 'Sitten',
    'MXP': 'Mailand', 'LIN': 'Mailand', 'BGY': 'Bergamo', 'FCO': 'Rom', 'CIA': 'Rom', 'NAP': 'Neapel', 'VCE': 'Venedig',
    'FLR': 'Florenz', 'PSA': 'Pisa', 'BLQ': 'Bologna', 'TRN': 'Turin', 'GOA': 'Genua', 'CTA': 'Catania', 'PMO': 'Palermo',
    'BRI': 'Bari', 'CAG': 'Cagliari', 'OLB': 'Olbia', 'VRN': 'Verona',
    'FRA': 'Frankfurt', 'MUC': 'München', 'BER': 'Berlin', 'HAM': 'Hamburg', 'DUS': 'Düsseldorf', 'CGN': 'Köln',
    'STR': 'Stuttgart', 'NUE': 'Nürnberg', 'HAJ': 'Hannover', 'LEJ': 'Leipzig',
    'VIE': 'Wien', 'SZG': 'Salzburg', 'INN': 'Innsbruck', 'GRZ': 'Graz',
    'CDG': 'Paris', 'ORY': 'Paris', 'SXB': 'Strassburg', 'LYS': 'Lyon', 'NCE': 'Nizza', 'MRS': 'Marseille', 'TLS': 'Toulouse', 'BOD': 'Bordeaux',
    'LHR': 'London', 'LGW': 'London', 'STN': 'London', 'LTN': 'London', 'LCY': 'London', 'MAN': 'Manchester',
    'EDI': 'Edinburgh', 'DUB': 'Dublin', 'AMS': 'Amsterdam', 'BRU': 'Brüssel', 'CRL': 'Brüssel', 'LUX': 'Luxemburg',
    'CPH': 'Kopenhagen', 'ARN': 'Stockholm', 'OSL': 'Oslo', 'HEL': 'Helsinki',
    'MAD': 'Madrid', 'BCN': 'Barcelona', 'PMI': 'Palma', 'AGP': 'Málaga', 'ALC': 'Alicante', 'VLC': 'Valencia',
    'IBZ': 'Ibiza', 'LIS': 'Lissabon', 'OPO': 'Porto', 'FAO': 'Faro', 'LPA': 'Gran Canaria', 'TFS': 'Teneriffa',
    'ATH': 'Athen', 'SKG': 'Thessaloniki', 'HER': 'Heraklion', 'RHO': 'Rhodos', 'JMK': 'Mykonos', 'JTR': 'Santorin',
    'CFU': 'Korfu', 'IST': 'Istanbul', 'SAW': 'Istanbul', 'AYT': 'Antalya', 'ADB': 'Izmir', 'ESB': 'Ankara',
    'PRG': 'Prag', 'WAW': 'Warschau', 'KRK': 'Krakau', 'BUD': 'Budapest', 'OTP': 'Bukarest', 'SOF': 'Sofia',
    'BEG': 'Belgrad', 'ZAG': 'Zagreb', 'LJU': 'Ljubljana', 'SPU': 'Split', 'DBV': 'Dubrovnik', 'TIA': 'Tirana',
    'SKP': 'Skopje', 'PRN': 'Pristina', 'MLA': 'Malta', 'LCA': 'Larnaka', 'PFO': 'Paphos',
    'TLV': 'Tel Aviv', 'CAI': 'Kairo', 'HRG': 'Hurghada', 'SSH': 'Scharm el-Scheich', 'TUN': 'Tunis', 'DJE': 'Djerba',
    'CMN': 'Casablanca', 'RAK': 'Marrakesch', 'ALG': 'Algier',
    'DXB': 'Dubai', 'AUH': 'Abu Dhabi', 'DOH': 'Doha', 'BAH': 'Bahrain', 'KWI': 'Kuwait', 'RUH': 'Riad', 'JED': 'Dschidda',
    'AMM': 'Amman', 'BEY': 'Beirut', 'TBS': 'Tiflis', 'EVN': 'Eriwan', 'GYD': 'Baku',
    'DEL': 'Delhi', 'BOM': 'Mumbai', 'BKK': 'Bangkok', 'SIN': 'Singapur', 'HKG': 'Hongkong', 'PEK': 'Peking',
    'PVG': 'Schanghai', 'NRT': 'Tokio', 'HND': 'Tokio', 'ICN': 'Seoul',
    'JFK': 'New York', 'EWR': 'New York', 'BOS': 'Boston', 'IAD': 'Washington', 'ORD': 'Chicago', 'MIA': 'Miami',
    'YUL': 'Montreal', 'YYZ': 'Toronto', 'SFO': 'San Francisco', 'LAX': 'Los Angeles',
    'JNB': 'Johannesburg', 'CPT': 'Kapstadt', 'NBO': 'Nairobi', 'ADD': 'Addis Abeba',
}

# Gemeindename aus adsbdb -> deutscher Name (Rückfall, wenn der IATA-Code fehlt)
CITY_DE = {
    'Zurich': 'Zürich', 'Geneva': 'Genf', 'Milan': 'Mailand', 'Rome': 'Rom', 'Munich': 'München', 'Vienna': 'Wien',
    'Brussels': 'Brüssel', 'Lisbon': 'Lissabon', 'Copenhagen': 'Kopenhagen', 'Prague': 'Prag', 'Warsaw': 'Warschau',
    'Athens': 'Athen', 'Venice': 'Venedig', 'Naples': 'Neapel', 'Florence': 'Florenz', 'Turin': 'Turin',
    'Cologne': 'Köln', 'Nuremberg': 'Nürnberg', 'Belgrade': 'Belgrad', 'Bucharest': 'Bukarest', 'Moscow': 'Moskau',
    'Cairo': 'Kairo', 'Tel Aviv-Yafo': 'Tel Aviv', 'Tel Aviv': 'Tel Aviv', 'Nice': 'Nizza', 'Genoa': 'Genua',
    'Krakow': 'Krakau', 'Tbilisi': 'Tiflis', 'Yerevan': 'Eriwan', 'Algiers': 'Algier', 'Marrakech': 'Marrakesch',
    'Riyadh': 'Riad', 'Jeddah': 'Dschidda', 'Beijing': 'Peking', 'Shanghai': 'Schanghai', 'Tokyo': 'Tokio',
    'Singapore': 'Singapur', 'Hong Kong': 'Hongkong', 'Cape Town': 'Kapstadt', 'Addis Ababa': 'Addis Abeba',
    'Luxembourg': 'Luxemburg', 'Larnaca': 'Larnaka', 'Valletta': 'Malta', 'Corfu': 'Korfu', 'Rhodes': 'Rhodos',
    'Heraklion': 'Heraklion', 'Seville': 'Sevilla', 'Strasbourg': 'Strassburg', 'Bale': 'Basel', 'Basel': 'Basel', 'Saint-Louis': 'Basel',
}


def city(iata: str | None, municipality: str | None) -> str:
    if iata and iata in CITY_BY_IATA:
        return CITY_BY_IATA[iata]
    if municipality:
        return CITY_DE.get(municipality, municipality)
    return iata or ''


def type_name(icao_type: str | None, fallback: str | None = None) -> str:
    if icao_type and icao_type in TYPE_NAMES:
        return TYPE_NAMES[icao_type]
    return fallback or icao_type or 'Unbekannter Typ'


# Profile (Seitenansichten) pro ICAO-Typcode
PROFILE_BY_TYPE = {
    'BCS3': 'A223', 'A319': 'A319', 'A320': 'A320', 'A20N': 'A320N', 'A321': 'A321', 'A21N': 'A21N',
    'A333': 'A333', 'A339': 'A339', 'A359': 'A359', 'A35K': 'A35K', 'B738': 'B738', 'B38M': 'B38M',
    'B789': 'B789', 'B77W': 'B77W', 'E190': 'E190', 'E290': 'E290', 'E295': 'E295', 'CRJ9': 'CRJ9',
    'DH8D': 'DH8D', 'PC24': 'PC24', 'EC45': 'H145', 'H145': 'H145',
    'BCS1': 'BCS1', 'E195': 'E195', 'B737': 'B737', 'B788': 'B788', 'B78X': 'B78X', 'A332': 'A332',
    'PC12': 'PC12', 'PC21': 'PC21', 'AS50': 'H125',
    'B772': 'B772', 'B77L': 'B772', 'CRJX': 'CRJX', 'A388': 'A388', 'C56X': 'C56X', 'E55P': 'E55P', 'GLEX': 'GLEX', 'B763': 'B763', 'B764': 'B764',
    'CL60': 'CL60', 'B744': 'B744', 'B752': 'B752', 'E35L': 'E35L',
    # Privatflugzeuge (tools/privatflugzeuge.py), nahe Verwandte teilen sich ein Profil
    'C150': 'C152', 'C152': 'C152', 'C172': 'C172', 'C182': 'C182', 'P28A': 'P28A', 'P28B': 'P28A', 'DV20': 'DV20',
    'DA40': 'DA40', 'DA42': 'DA42', 'SR20': 'SR22', 'SR22': 'SR22', 'S22T': 'SR22', 'DR40': 'DR40',
}

# Ohne Airline-Kennung entscheidet das Kennzeichen: Profil -> (Kennzeichen-Anfang, Livery).
# PC-12 mit HB-: Werkslivery von Pilatus (Buochs); PC-21 mit A-: Schweizer Luftwaffe (Pilotenschule Emmen)
REG_LIVERY = {'PC12': ('HB-', 'PILATUS'), 'PC21': ('A-', 'LUFTWAFFE')}

# Familien für Livery-Stufe 3 (z. B. EZY_A320F gilt für A319, A320, A321 mit und ohne neo)
FAMILY = {
    'A318': 'A320F', 'A319': 'A320F', 'A320': 'A320F', 'A321': 'A320F', 'A19N': 'A320F', 'A20N': 'A320F', 'A21N': 'A320F',
    'BCS1': 'A220F', 'BCS3': 'A220F', 'A332': 'A330F', 'A333': 'A330F', 'A338': 'A330F', 'A339': 'A330F',
    'A359': 'A350F', 'A35K': 'A350F', 'B737': 'B737F', 'B738': 'B737F', 'B739': 'B737F', 'B37M': 'B737F',
    'B38M': 'B737F', 'B39M': 'B737F', 'B788': 'B787F', 'B789': 'B787F', 'B78X': 'B787F',
    'E170': 'E1F', 'E75L': 'E1F', 'E190': 'E1F', 'E195': 'E1F', 'E290': 'E2F', 'E295': 'E2F',
}

# Einfache Farben ohne Schriftzug (Stufe 4): Airline-ICAO -> Farbschema der Profile. Fehlt das Profil, gilt das neutrale.
SCHEME_BY_AIRLINE = {
    'SWR': 'SWR', 'AUA': 'SWR',
    'EZY': 'EZY', 'EJU': 'EZY', 'EZS': 'EZY',
    'DLH': 'DLH', 'CLH': 'DLH',
    'OAW': 'SWR',
    'SAZ': 'REGA',  # nur für die H145 gezeichnet
}
# Ganze Bemalung mit Schriftzug und Heckmotiv (Stufe 2, tools/liveries.py). Fehlt sie für einen Typ, gelten die einfachen Farben.
LIVERY_BY_AIRLINE = {
    'SWR': 'SWISS', 'EZY': 'EASYJET', 'EJU': 'EASYJET', 'EZS': 'EASYJET', 'DLH': 'LUFTHANSA', 'CLH': 'LUFTHANSA',
    'RYR': 'RYR', 'EWG': 'EWG', 'BAW': 'BAW', 'AFR': 'AFR', 'WZZ': 'WZZ',
    'OAW': 'HELVETIC',
}
# Weitere Rufzeichen derselben Airline: gleiches Logo, gleiche Bemalung
AIRLINE_ALIAS = {
    'RGA': 'SAZ',                               # Rega
    'RUK': 'RYR',                               # Ryanair UK
    'CFE': 'BAW', 'EFW': 'BAW', 'SHT': 'BAW',   # BA Cityflyer, BA Euroflyer, British Airways Shuttle
    'HOP': 'AFR',                               # Air France Hop
    'WMT': 'WZZ', 'WUK': 'WZZ',                 # Wizz Air Malta, Wizz Air UK
}
SCHEME_TEXT = {'SWR': 'Rot/Weiss', 'EZY': 'Orange/Weiss', 'DLH': 'Blau/Weiss', 'REGA': 'Rega Rot/Weiss'}


def airline_icao(callsign: str | None) -> str | None:
    """Airline-Code aus dem Rufzeichen (SWR92C -> SWR). Nur wenn drei Buchstaben und dann eine Ziffer folgen."""
    if callsign and len(callsign) >= 4 and callsign[:3].isalpha() and callsign[3].isdigit():
        return callsign[:3].upper()
    return None


# Kurze Airline-Namen für die Anzeige (adsbdb liefert den vollen Firmennamen)
AIRLINE_SHORT = {
    'SWR': 'Swiss', 'EDW': 'Edelweiss', 'EZS': 'easyJet', 'EZY': 'easyJet', 'EJU': 'easyJet', 'DLH': 'Lufthansa',
    'CLH': 'Lufthansa CityLine', 'AUA': 'Austrian', 'KLM': 'KLM', 'AFR': 'Air France', 'BAW': 'British Airways',
    'ITY': 'ITA Airways', 'RYR': 'Ryanair', 'WZZ': 'Wizz Air', 'VOE': 'Volotea', 'VLG': 'Vueling', 'IBE': 'Iberia',
    'TAP': 'TAP Air Portugal', 'THY': 'Turkish Airlines', 'PGT': 'Pegasus', 'UAE': 'Emirates', 'QTR': 'Qatar Airways',
    'ETD': 'Etihad', 'ELY': 'El Al', 'SAS': 'SAS', 'FIN': 'Finnair', 'LOT': 'LOT', 'BEL': 'Brussels Airlines',
    'EWG': 'Eurowings', 'CFG': 'Condor', 'TUI': 'TUI', 'TOM': 'TUI', 'DLA': 'Air Dolomiti', 'AEE': 'Aegean',
    'CTN': 'Croatia Airlines', 'ASL': 'Air Serbia', 'MSR': 'EgyptAir', 'SVA': 'Saudia', 'UAL': 'United',
    'DAL': 'Delta', 'AAL': 'American', 'ACA': 'Air Canada', 'SIA': 'Singapore Airlines', 'CPA': 'Cathay Pacific',
    'OAW': 'Helvetic', 'GES': 'Gestair', 'CXI': 'Corendon', 'SAZ': 'Rega', 'RGA': 'Rega',
}

# Halter (registered_owner aus adsbdb), an denen sich Flüge ohne Airline-Rufzeichen erkennen lassen
OWNER_LOGO = (
    (('rettungsflugwacht', 'rega'), 'SAZ'),
    # Nur Flugzeuge, die Pilatus selbst gehören: Test-, Abnahme- und Werkflüge
    (('pilatus flugzeugwerke', 'pilatus aircraft'), 'PILATUS'),
)


# Airlines, die mit eigener Bemalung unter fremdem Rufzeichen fliegen (Helvetic als SWR…): der Halter geht vor
OPERATOR_BY_OWNER = {'helvetic airways': 'OAW'}
# Solange der Halter unbekannt ist: Swiss selbst hat keine dieser Embraer, sie gehören alle Helvetic
OPERATOR_BY_TYPE = {('SWR', 'E190'): 'OAW', ('SWR', 'E290'): 'OAW', ('SWR', 'E295'): 'OAW'}


def operator_icao(airline: str | None, owner: str | None, typ: str | None = None) -> str | None:
    """Welche Airline wirklich fliegt, wenn das nicht die aus dem Rufzeichen ist."""
    if owner:
        return next((code for k, code in OPERATOR_BY_OWNER.items() if k in owner.lower()), None)
    return OPERATOR_BY_TYPE.get((airline, typ))


def logo_code(airline: str | None, owner: str | None, typ: str | None = None) -> str | None:
    """Welches Logo gezeigt wird: die ausführende Airline, die aus dem Rufzeichen oder ein bekannter Halter (Rega, Pilatus)."""
    op = operator_icao(airline, owner, typ)
    if op:
        return op
    if airline:
        return AIRLINE_ALIAS.get(airline, airline)
    o = (owner or '').lower()
    words = set(re.findall(r'[a-zäöü]+', o))
    for keys, code in OWNER_LOGO:
        # Einzelwörter nur als ganzes Wort («Rega», nicht «Regatta»), Wortgruppen als Teiltext
        if any((k in o) if ' ' in k else (k in words) for k in keys):
            return code
    return None
BADGE_COLOR = {'SWR': '#e2231a', 'AUA': '#e2231a', 'EZY': '#ff6600', 'EZS': '#ff6600', 'EJU': '#ff6600',
               'DLH': '#0a1d3d', 'CLH': '#0a1d3d'}
