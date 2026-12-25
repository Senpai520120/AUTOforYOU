"""Names of the open MVS register -> makes and models of the catalogue (9.88).

The register is typed by hand at service centres: one car is «OCTAVIA», «OCTAVIA A5» or «OCTAVIA TOUR COMBI», a BMW is
its engine index. A model here is what a buyer looks for; the spellings of the register become its aliases.
"""
import re
from collections import Counter, defaultdict

from .catalog import normalize_key

MIN_MAKE_CARS = 100
MIN_MODEL_CARS = 30
MIN_ALIAS_CARS = 5   # rarer spellings are mostly typing errors

# Register name -> name of the catalogue; the others are written by _spelled().
MAKES = {
    'LADA': 'ВАЗ', 'ЗАЗ-DAEWOO': 'ЗАЗ', 'SSANG YONG': 'SsangYong', 'BMW ALPINA': 'BMW', 'АЗЛК': 'Москвич', 'МЗМА': 'Москвич',
    'БОГДАН': 'Богдан', 'MERCEDES-BENZ': 'Mercedes-Benz', 'CITROEN': 'Citroen', 'DACIA': 'Dacia', 'GREAT WALL': 'Great Wall',
    'FIAT': 'Fiat', 'KIA': 'Kia', 'FORD': 'Ford', 'OPEL': 'Opel', 'AUDI': 'Audi', 'SKODA': 'Skoda', 'JEEP': 'Jeep', 'SAAB': 'Saab',
    'SMART': 'Smart', 'MINI': 'MINI', 'SEAT': 'SEAT', 'ЛУАЗ': 'ЛуАЗ',
}
MAKE_ALIASES = {'ВАЗ': ['lada', 'vaz', 'лада'], 'ЗАЗ': ['zaz'], 'ГАЗ': ['gaz'], 'УАЗ': ['uaz'], 'Москвич': ['азлк', 'moskvich'],
                'Mercedes-Benz': ['mercedes'], 'Volkswagen': ['vw'], 'Chevrolet': ['chevy'], 'Land Rover': ['landrover']}
# Assemblers of trailers and buses, scooters: no make a seller of a car looks for.
NOT_MAKES = {'FCB', 'СКС', 'IKCO', 'ГАС', 'АВТОСПЕЦПРОМ', 'LIXIANG', 'GWM'}

MERCEDES_CLASS = r'(?:A|B|C|E|G|S|V|R|X)'
# make -> (pattern of a register name, name of the model)
SERIES: dict[str, list[tuple[str, str]]] = {
    'BMW': [(r'M?([1-8])\d{2}(?!\d).*', r'\1 Series'), (r'([1-8])[ -]?(?:SERIES|СЕРІЯ|СЕРИЯ).*', r'\1 Series'),
            (r'([1-8])ER REIHE', r'\1 Series'), (r'I3S.*', 'I3'),
            (r'(I[X34578]\d?|X[1-7]|XM|Z[1-8]|M[2-8])(?![A-Z0-9]).*', r'\1')],
    'Mercedes-Benz': [
        (r'(?:MERCEDES[ -])?(GLA|GLB|GLC|GLE|GLK|GLS|GL|CLA|CLC|CLE|CLK|CLS|SLK|SLC|SL|CL|EQ[ABCESV])(?![A-Z]).*', r'\1'),
        (r'ML ?\d.*', 'M-Class'), (r'(?:AMG )?GT .*|AMG GT', 'AMG GT'), (r'AMG G .*', 'G-Class'),
        (r'MAYBACH GLS.*', 'GLS'), (r'MAYBACH S.*', 'S-Class'),
        (rf'({MERCEDES_CLASS})[ -]?(?:CLASS|KLASSE|\d{{2,3}})(?!\d).*', r'\1-Class'),
        (r'(?:190|190 ?[DE]).*', '190'), (r'(?:200|220|230|240|250|260|280|300|320|400|420|500)(?: ?(?:D|E|TD|TE|CE|SE|SEL|TURBO).*)?', 'W123/W124'),
        (r'\d{3}.*|ELECTRIC DRIVE', None)],
    'Lexus': [(r'(CT|ES|GS|GX|HS|IS|LC|LS|LX|NX|RC|RX|RZ|SC|TX|UX)(?![A-Z]).*', r'\1')],
    'Tesla': [(r'(?:MODEL ?)?([SX3Y])(?![A-Z0-9]| ?PLUS).*', r'Model \1'), (r'MODEL ?([SX])P?\d.*', r'Model \1')],
    'Infiniti': [(r'(EX|FX|G|M|QX|JX) ?(?:25|30|35|37|45|50|56)(?![0-9]).*', r'\1')],
    'Renault': [(r'GRAND SCENIC.*|MEGANE SCENIC.*', 'Scenic'), (r'CLIO S[IY]MBOL.*', 'Symbol')],
    'Volkswagen': [(r'ID\.? ?(\d|BUZZ|UNYX).*', r'ID.\1'), (r'(?:NEW )?BEETLE.*', 'Beetle'), (r'PASSAT CC.*', 'CC'),
                   (r'LT .*', 'LT'), (r'MULTIVAN.*', 'Multivan')],
    'Mazda': [(r'MAZDA ?(\d.*)', r'\1'), (r'(CX) (\d+).*', r'\1-\2')],
    'Opel': [(r'(ASTRA|VECTRA|OMEGA|CORSA|ZAFIRA|MERIVA|COMBO|KADETT|VIVARO)[ -].*', r'\1')],
    'ВАЗ': [(r'21099.*', '21099'), (r'(?:LADA |ВАЗ )?(2101|2102|2103|2104|2105|2106|2107|2108|2109|2110|2111|2112|2113|2114|2115)\d{0,2}(?:-.*)?', r'\1'),
            (r'210[17]\d.*', None), (r'(?:2121|2131|2129)\d{0,2}(?:-.*)?|.*(?:NIVA|НИВА|4X4).*', 'Niva'), (r'(?:1117|1118|1119)\d{0,2}(?:-.*)?|.*KALINA.*', 'Kalina'),
            (r'(?:2170|2171|2172)\d{0,2}(?:-.*)?|.*PRIORA.*', 'Priora'), (r'(?:2190|2191)\d{0,2}(?:-.*)?|.*GRANTA.*', 'Granta')],
    'ЗАЗ': [(r'1102\d{0,2}(?:-.*)?|TAVRI.*', 'Таврія'), (r'1103\d{0,2}(?:-.*)?|SLAVUTA.*', 'Славута'), (r'1105\d{0,2}|DANA', 'Дана'),
            (r'TF699?P?.*|TF69Y0.*|LANOS.*', 'Lanos'), (r'(?:965|966|968).*', 'Запорожець'), (r'SF?69Y0.*|VIDA.*', 'Vida')],
    'Toyota': [(r'RAV ?-?4.*', 'RAV4'), (r'(?:LAND CRUISER )?PRADO.*', 'Land Cruiser Prado'), (r'HI ?-?ACE.*', 'Hiace'),
               (r'4 ?-?RUNNER.*', '4Runner')],
    'Mitsubishi': [(r'L ?-?200.*', 'L200')], 'Suzuki': [(r'(?:NEW )?SX-?4.*', 'SX4')], 'Ford': [(r'F ?-?150.*', 'F-150')],
    'Hyundai': [(r'(?:TUCSON )?IX ?-?35.*', 'ix35')], 'Kia': [(r"CEE'?D.*", 'Ceed')], 'Polestar': [(r'POLESTAR (\d).*', r'\1')],
    'Fiat': [(r'NUOVO DOBLO.*', 'Doblo')], 'Chrysler': [(r'GR\.? ?VOYAGER.*', 'Grand Voyager'), (r'300 ?C?', '300C')],
    'BYD': [(r'(SEA LION 0\d|SONG PLUS|SONG PRO|QIN PLUS|LEOPARD) ?.*', r'\1'), (r'SONG EV PLUS', 'Song Plus')],
    'Smart': [(r'(?:CITY|MCC?|CABRIO|MICRO)(?![A-Z]).*', 'Fortwo')], 'Citroen': [(r'C (\d)', r'C\1')],
    'Peugeot': [(r'E(\d{4}|\d{3})', r'E-\1')], 'Geely': [(r'(?:JL|MR-)\d.*', None)], 'Chery': [(r'SQR\d.*', None), (r'A15 AMULET', 'Amulet')],
    'Subaru': [(r'LEGACY OUTBACK.*', 'Outback'), (r'XV.*', 'XV')], 'Jetour': [(r'JETOUR (.+)', r'\1')],
    'ГАЗ': [(r'(?:24|2410|3102\d?|3110\d?|31029|31105)(?:-.*)?', 'Волга')],
}
SERIES_RULES = {make: [(re.compile(pattern), name) for pattern, name in rules] for make, rules in SERIES.items()}

# «OCTAVIA A5» is an Octavia, but these are cars of their own although their names begin with another model.
OWN_MODELS = {
    'ALMERA CLASSIC', 'ATLAS CROSS SPORT', 'BOLT EUV', 'BRONCO SPORT', 'C3 AIRCROSS', 'C3 PICASSO', 'C4 CACTUS', 'C4 PICASSO',
    'C5 AIRCROSS', 'COOPER COUNTRYMAN', 'COROLLA CROSS', 'COROLLA VERSO', 'DISCOVERY SPORT', 'E-TRON GT', 'ECLIPSE CROSS',
    'EMGRAND 7', 'EMGRAND X7', 'FOCUS C-MAX', 'GOLF PLUS', 'IONIQ 5', 'IONIQ 6', 'IONIQ 9', 'LAND CRUISER PRADO',
    'MUSTANG MACH-E', 'OUTLANDER SPORT', 'PAJERO SPORT', 'PROACE CITY', 'PROACE VERSO', 'Q4 E-TRON', 'Q8 E-TRON',
    'RANGE ROVER EVOQUE', 'RANGE ROVER SPORT', 'RANGE ROVER VELAR', 'ROGUE SPORT', 'SONG L', 'TIGGO 2', 'TIGGO 4', 'TIGGO 7',
    'TIGGO 8', 'TRANSIT CONNECT', 'TRANSIT CUSTOM', 'VERSA NOTE', 'XSARA PICASSO', 'YARIS CROSS',
}
# Written as the maker writes them; other words of four letters and more get one capital letter.
SPELLINGS = {name.upper(): name for name in (
    'Sea', 'Pro', 'Fe', 'Ram', 'Van', 'Rio', 'Ion', 'Fit', 'One', 'Fox', 'Eos', 'Up', 'e-tron', 'i3', 'i4', 'i5', 'i7', 'i8', 'i10', 'i20', 'i30', 'i40', 'ix35', 'iX', 'iX3',
    'ID.Buzz', 'ID.Unyx', 'bZ4X', 'AMG GT', 'ASX', 'RAV4', 'CK', 'SQR', 'T-Roc', 'T-Cross')}


def make_name(raw: str) -> str:
    """Name of the make in the catalogue; '' for what is not a make of cars."""
    raw = ' '.join(raw.upper().split())
    if raw in NOT_MAKES:
        return ''
    return MAKES.get(raw) or ' '.join(word if len(word) <= 3 else word.capitalize() for word in raw.split())


def _spelled(name: str) -> str:
    def word(match):
        text = match.group()
        return text if len(text) <= 3 else text.capitalize()

    return ' '.join(SPELLINGS.get(part) or re.sub(r'[^\W\d_]+', word, part) for part in name.split(' '))


def _series(make: str, raw: str) -> str | None:
    """The model by the rules of its make; '' when the name says nothing, None when there is no rule."""
    for rule, name in SERIES_RULES.get(make, ()):
        match = rule.fullmatch(raw)
        if match:
            return match.expand(name) if name else ''
    return None


def _models_of_make(make: str, cars: Counter) -> dict[str, Counter]:
    """{name of a model: {spelling of the register: cars}}"""
    whole, rest = defaultdict(Counter), Counter()
    for raw, count in cars.items():
        name = _series(make, raw)
        if name is None:
            rest[raw] += count
        elif name:
            whole[_spelled(name)][raw] += count
    frequent = {raw for raw, count in rest.items() if count >= MIN_MODEL_CARS}
    names = {normalize_key(name): name for name in whole}
    for raw, count in sorted(rest.items(), key=lambda pair: (-pair[1], pair[0])):
        words = raw.split(' ')
        starts = [' '.join(words[:size]) for size in range(1, len(words) + 1)]
        own = [start for start in starts if start in OWN_MODELS]
        base = own[-1] if own else next((start for start in starts if start in frequent), raw)
        # «IX 35» and «IX35» are one model, written as most of its cars are.
        name = names.setdefault(normalize_key(base), _spelled(base))
        whole[name][raw] += count
    return whole


def catalogue(counts: dict[tuple[str, str], int]) -> dict[str, dict[str, list[str]]]:
    """{make: {model: spellings of the register}} from {(make, model) of the register: cars}."""
    makes: dict[str, Counter] = defaultdict(Counter)
    for (make, model), cars in counts.items():
        name, model = make_name(make), ' '.join(model.upper().split())
        if name and model:
            makes[name][model] += cars
    result = {}
    for make, cars in makes.items():
        if cars.total() < MIN_MAKE_CARS:
            continue
        models = {name: sorted(raw for raw, count in spellings.items()
                               if count >= MIN_ALIAS_CARS and normalize_key(raw) != normalize_key(name))
                  for name, spellings in _models_of_make(make, cars).items() if spellings.total() >= MIN_MODEL_CARS}
        if models:
            result[make] = models
    return result
