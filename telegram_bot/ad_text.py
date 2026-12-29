"""An ad written in one message (9.87): «Skoda Octavia 2016, дизель 2.0, автомат, 185 тис. км, 12500$» -> form
answers.

Plain rules, no outside service: the text of a seller goes nowhere. What is not said or can be read in two
ways is left
out, and the form asks about it. Ukrainian and Russian words are read, as sellers write both.
"""
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import islice

from rest_framework.exceptions import ValidationError

from local_listings.antispam import CONTACT_PATTERNS, visible
from local_listings.models import City, ImportOrigin, LocalListing
from local_listings.places import normalize_place_name
from telegram_bot import ad_form
from vehicles.models import VehicleMake, VehicleModel

TEXT_MAX = 4096
MODEL_WORDS_AFTER_MAKE = 5
CITY_LABELS_MAX = 5
SHORT_MILEAGE = 1000  # «пробіг 185» is thousands of kilometres
KILOGROUP = r'\d{1,3}(?:[ \u00a0.,\']\d{3}){1,3}(?!\d)'
NUMBER = rf'(?<![\d.,])(?P<number>{KILOGROUP}|\d{{1,9}}(?:[.,]\d{{1,2}})?(?!\d))'
THOUSANDS = r'\s*(?P<thousands>(?:тис|тыс)\w{0,6}\.?|т\.?(?=\s?км)|[кk](?!\w))?\s*'

F, T, B, D = LocalListing.FuelType, LocalListing.Transmission, LocalListing.BodyType, LocalListing.DriveType
C, P = LocalListing.Color, LocalListing.PriceType

VIN = re.compile(r'(?<!\w)(?=\w*\d)(?=\w*[A-Z])[A-HJ-NPR-Z0-9]{17}(?!\w)', re.IGNORECASE)

CURRENCIES = {
    'USD': r'\$|usd|у\.?\s?[ео]\.?|(?:американ\w+ )?дол\w*|бакс\w*', 'EUR': r'€|eur|євро|евро', 'UAH': r'₴|uah|грн|гривень|гривен',
}
UNIT = '|'.join(f'(?P<{code}>{units})' for code, units in CURRENCIES.items())
PRICE_LABEL = r'(?<!\w)(?:ціна|цена|вартість|стоимость|прошу)\s*[:\-–—]?\s*'
LABELLED_PRICE = re.compile(rf'{PRICE_LABEL}(?:[$€₴]\s*)?{NUMBER}{THOUSANDS}(?:(?:{UNIT})(?!\w))?', re.IGNORECASE)
PRICE = re.compile(rf'{NUMBER}{THOUSANDS}(?:{UNIT})(?!\w)', re.IGNORECASE)
# «11500$ 2016»: a sign after a number belongs to that number, unless it sticks to the next one: «2016 $9500».
NOT_AFTER_NUMBER = ''.join(rf'(?<!{end})(?<!{end} )' for end in (r'\d', 'тис', r'тис\.', 'тыс', r'тыс\.', r'\d[кk]'))
SIGN_FIRST = re.compile(
    rf'(?:(?<=\s)(?=[$€₴]\d)|{NOT_AFTER_NUMBER})(?:(?P<USD>\$)|(?P<EUR>€)|(?P<UAH>₴)) ?{NUMBER}{THOUSANDS}', re.IGNORECASE)

# The words around a number that say it is something else. «Near» is the same phrase, up to another sum.
CONTEXT = 40
NEAR = r'(?:[^,;!?.\n$€₴]|\.(?!\s))*'


def _before(words: str, tail: str = '') -> re.Pattern:
    return re.compile(rf'(?<!\w)(?:{words}){NEAR}{tail}\Z', re.IGNORECASE)  # \Z: «$» would look past a new line


PART_OF_PRICE = _before(r'(?:кредит\w*|доплат\w*|доплач\w*|внесок|внеск\w*|взнос\w*|вкла[вд]\w*|влож\w*|торг|шини?|резин\w*'
                        r'|гум[аиу]|колес\w*|коліс\w*|диск\w*)(?!\w)', tail=r'(?:[$€₴] ?)?')
PART_OF_PRICE_AFTER = re.compile(r' ?(?:[-–—] ?)?(?:перш\w+ |перв\w+ )?(?:внесок|взнос|доплат)', re.IGNORECASE)

# Miles are turned into kilometres; a range on one charge and the run in Ukraine alone are not the mileage.
KM = r'(?:км|km|(?P<miles>миль|милі|міль|miles?|mi))(?!\w|\s*/)'
KM_IN_MILE = 1.609344
NOT_RUN = _before(r'запас\w? ход[уа]|заряд\w*|вистачає на|хватает на|по (?:україні|украине)')
NOT_RUN_AFTER = re.compile(r' ?(?:на (?:\w+ )?заряд|запас\w? ход|ходу(?!\w)|по (?:україні|украине))', re.IGNORECASE)
LABELLED_MILEAGE = re.compile(
    rf'(?<!\w)(?:(?:пробіг\w*|пробег\w*)\D{{0,12}}|(?:загальний|общий) ?[:\-–—]? ?){NUMBER}{THOUSANDS}(?:{KM})?',
    re.IGNORECASE)
BARE_THOUSANDS = re.compile(r'(?<![\d.,])(?P<number>\d{2,3})\s?(?P<thousands>(?:тис|тыс)(?!\w)\.?)', re.IGNORECASE)
MILEAGE = re.compile(rf'{NUMBER}{THOUSANDS}{KM}', re.IGNORECASE)

YEAR_NUMBER = r'(?<![\d.,])(?P<year>19[5-9]\d|20[0-4]\d)(?![\d]|[.,]\d)'
YEAR_WORD = r'р\.?\s?в|г\.?\s?в|рік|року|год|года|р|г'
LABELLED_YEAR = re.compile(
    rf'{YEAR_NUMBER}\s*(?:{YEAR_WORD})(?!\w)\.?|(?:рік|год)(?:\s+випуску|\s+выпуска)?\s*[:\-–—]?\s*(?P<after>(?:19[5-9]|20[0-4])\d)(?!\d)',
    re.IGNORECASE)
YEAR = re.compile(YEAR_NUMBER + r'(?!\s*(?:км|km|куб|см|cc|[$€₴]|грн|usd|дол|бакс|євро|евро))', re.IGNORECASE)
# The year of import or customs, a size of the engine, a sum behind its sign.
NOT_MADE = re.compile(
    rf'(?:(?<!\w)(?:(?:пригна|привез|привіз)\w*{NEAR}|(?:розмитнен|растаможен)\w* [ув] |в (?:україні|украине)(?: [зс])? ?'
    r'|(?:двигун|двигател|мотор|об.єм|объем)\w*\W{0,3})|[$€₴] ?)\Z', re.IGNORECASE)

ENGINE_CC = re.compile(r'(?<!\d)(?P<cc>\d{3,4})\s*(?:см\s?[3³]|куб\w*|cc)(?!\w)', re.IGNORECASE)
PER_HUNDRED = r'(?:/|на)\s*(?:100|сотн)'
# Litres of fuel or oil, years of age, the width of a wheel.
NOT_VOLUME = (rf'(?!\s*(?:%|км|тис|тыс|[$€₴кk]|j(?!\w)|рок[иу]|рока|года|лет(?!\w)|місяц|месяц'
              rf'|(?:л\w*\s*)?(?:{PER_HUNDRED}|масл|мастил|олив)))')
ENGINE = re.compile(
    rf'(?<![\d.,])(?P<litres>\d[.,]\d)(?![\d.,]*\d){NOT_VOLUME}\s*(?:(?:літр\w*|литр\w*|л|l)(?!\w)\.?)?'
    rf'|(?<![\d.,])(?P<whole>[1-8])\s*(?:літр\w*|литр\w*|л|l)(?!\w)(?!\s*(?:{PER_HUNDRED}|масл|мастил|олив))\.?',
    re.IGNORECASE)
NOT_ENGINE = _before(r'масл\w*|мастил\w*|олив\w*|бак[уа]?(?!\w)|диск\w*|по (?:місту|трасі|городу|трассе)|в (?:місті|городе)')
CONSUMPTION = re.compile(r'(?:витрат\w*|розхід|расход)[^,;\n]*(?:[,.]\d[^,;\n]*)?', re.IGNORECASE)

ENDING = r'(?:ий|ій|а|я|ого|ому|ый|ая|ой|его)(?!\w)'
# «чорний салон», «Біла Церква» are not the colour of the car
NOT_PAINT = (r'(?!\s+(?:салон|шкір|кож|стел|потол|диск|руль|керм|номер|ремен|супорт|суппорт|церкв))')


def _paint(stems: str) -> str:
    return rf'(?:{stems}){ENDING}{NOT_PAINT}'


# field -> value -> words. Two values of one field in a text cancel each other, unless SAME says otherwise.
WORDS: dict[str, dict] = {
    'fuel_type': {
        F.HYBRID: r'гібрид\w*|гибрид\w*|hybrid|phev',
        F.ELECTRIC: r'(?:електро|электро)(?:мобіль|мобиль|кар)?(?!\w|\s*[-,]?\s*(?:дзерк|зерк|скл|стекл|сид|привід|привод|пакет|люк|кришк))'
                    r'|електричн\w+ (?:авто|двигун|мотор)\w*|(?:bev|electric)',
        F.DIESEL: r'дизел\w*|diesel|(?:td|tdi|cdi|crdi|dci|hdi|tdci|d-?4d|jtd|cdti|bluehdi)',
        F.GAS: r'(?<!без )(?<!не на )(?<!не ставили )(?<!не було )(?<!не было )(?:газ|газу|гбо|lpg|метан|пропан)'
               r'(?! (?:(?:ніколи |никогда )?не (?:став|встановл|устанавл|стоя|стої|стои|було|было)))',
        F.PETROL: r'бензин\w*|petrol|tsi|tfsi|fsi|mpi|gdi|t-gdi|ecoboost',
    },
    'transmission': {
        T.ROBOT: r'робот\w*|dsg|дсг|s-?tronic|powershift|pdk',
        T.CVT: r'варіатор\w*|вариатор\w*|cvt',
        T.AUTO: r'автомат|автоматі|автомате|автоматичн\w+ (?:короб|трансм|кпп)\w*|автоматическ\w+ (?:короб|трансм|кпп)\w*'
                r'|акпп?|типтронік|типтроник|tiptronic',
        T.MANUAL: r'механіка|механіці|механика|механике|механічн\w+ (?:короб|трансм|кпп)\w*'
                  r'|механическ\w+ (?:короб|трансм|кпп)\w*|мкпп?|ручна (?:короб\w*|кпп)',
    },
    'body_type': {
        B.SEDAN: r'седан\w*|sedan', B.WAGON: r'універсал\w*|универсал\w*|wagon',
        B.HATCHBACK: r'хетчбек\w*|хечбек\w*|хэтчбек\w*|хетчбэк\w*|хэтчбэк\w*|hatchback', B.COUPE: r'купе|coupe',
        B.CONVERTIBLE: r'кабріолет\w*|кабриолет\w*|cabrio\w*', B.MINIVAN: r'мінівен\w*|минивэн\w*|минивен\w*|компактвен\w*',
        B.PICKUP: r'пікап\w*|пикап\w*|pickup',
        B.SUV: r'позашляховик\w*|кросовер\w*|кроссовер\w*|внедорожник\w*|suv',
    },
    'drive_type': {
        D.AWD: r'повн\w+ прив\w+|полн\w+ прив\w+|прив[іо]д\w*\s*[:\-–—]?\s*(?:повн|полн)\w+|4\s?[xх*]\s?4|awd|4wd|quattro|кватро'
               r'|xdrive|x-drive|4matic|4motion',
        D.FRONT: r'передн\w+ прив\w+|прив[іо]д\w*\s*[:\-–—]?\s*передн\w+|fwd',
        D.REAR: r'задн\w+ прив\w+|прив[іо]д\w*\s*[:\-–—]?\s*задн\w+|rwd',
    },
    'color': {
        C.BLACK: _paint('чорн|черн|чёрн'), C.WHITE: r'(?!біля(?!\w))' + _paint('біл|бел'), C.GRAY: _paint('сір|сер'),
        C.SILVER: _paint('сріблясн|сріблян|срібляст|сріблист|серебрян|серебрист') + r'|срібло|серебро',
        C.BLUE: _paint('син|голуб|блакитн') + rf'|синій{NOT_PAINT}|синий{NOT_PAINT}|синяя{NOT_PAINT}',
        C.RED: _paint('червон|красн|вишнев|вишнёв'), C.GREEN: _paint('зелен|зелён'), C.BROWN: _paint('коричнев'),
        C.BEIGE: _paint('бежев'), C.YELLOW: _paint('жовт|желт|жёлт'), C.ORANGE: _paint('помаранчев|оранжев'),
    },
    'customs_cleared': {
        False: r'(?:не|без)\s?розмитнен\w*|(?:не\s?|без\s)растамож\w*|(?:на\s)?(?:єврономер\w*|еврономер\w*)|євробляха|евробляха'
               r'|під розмитнення|под растаможку',
        True: r'розмитнен(?:ий|а|е|о)|растаможен\w*|українськ\w+ реєстрац\w+|украинск\w+ регистрац\w+',
    },
    'accident': {
        False: r'не\s?(?:(?:був|була|було|был|была|было) )?бит(?:ий|а|е|ый|ая|ое)'
               r'|бит(?:ий|а|е|ый|ая|ое) не (?:був|була|було|был|была|было)|без дтп|без аварій|без аварий|(?:не (?:був|була|было|был|была|брав|брала) (?:в|у) |не (?:в|у) )дтп'
               r'|дтп не (?:було|было)|не (?:брав|брала|принимал|принимала) участ\w+ (?:в|у) дтп|не участвовал\w* в дтп',
        True: r'бит(?:ий|а|ый|ая)|після (?:дтп|удару|аварії)|после (?:дтп|удара|аварии)|(?:був|була|был|была) (?:в|у) дтп',
    },
    'condition': {
        LocalListing.Condition.DAMAGED: r'під відновлення|под восстановление|на запчастини|на запчасти|не на ходу'
                                        r'|(?<!не )(?:потребує ремонту|требует ремонта)',
    },
    'import_origin': {
        ImportOrigin.USA: r'(?:з|зі|із|из|с) (?:сша|америки|штатів|штатов|usa)',
        ImportOrigin.EUROPE: r'(?:з|зі|із|из|с) (?:європи|европы|німеччини|германии|франції|франции|польщі|польши|італії|италии'
                             r'|бельгії|бельгии|голландії|голландии|нідерландів|литви|литвы|швеції|швеции|австрії|австрии)',
        ImportOrigin.KOREA: r'(?:з|зі|із|из|с) (?:кореї|кореи)',
    },
    'price_type': {
        P.FIXED: r'(?:без|немає|нема|нет|нету) торг(?:у|а|ів|ов)?'
                 r'|торг(?:у|а|ів|ов)? (?:немає|нема|нет|нету|не буде|не будет|не доречний|неуместен)',
        P.NEGOTIABLE: r'торг\w*|можливий торг|возможен торг',
    },
}
# «Газ/бензин» is a car on gas, «автомат DSG» is a robot, «мікрогібрид, бензин» is a hybrid: the first one
# wins.
SAME = {'fuel_type': [{F.GAS, F.PETROL}, {F.HYBRID, F.PETROL}, {F.HYBRID, F.DIESEL}],
        'transmission': [{T.ROBOT, T.AUTO}, {T.CVT, T.AUTO}]}
WORD_RULES = {
    name: [(value, re.compile(rf'(?<!\w)(?:{words})(?!\w)', re.IGNORECASE)) for value, words in values.items()]
    for name, values in WORDS.items()
}
# Answers in one word to «what is left»: the whole phrase, never a word inside a sentence.
WHOLE = {'drive_type': [(D.AWD, 'повний|полный'), (D.FRONT, 'передній|передний'), (D.REAR, 'задній|задний')]}

# Regional centres are written in any case and in two languages; other towns are matched by their exact name.
CENTRES = {
    'вінниця': 'вінниц|винниц', 'дніпро': 'дніпр|днепр', 'житомир': 'житомир', 'запоріжжя': 'запоріжж|запорож',
    'івано-франківськ': 'івано-франківськ|ивано-франковск', 'київ': 'київ|києв|киев', 'кропивницький': 'кропивницьк|кропивницк',
    'луцьк': 'луцьк|луцк', 'львів': 'львів|львов', 'миколаїв': 'миколаїв|миколаєв|николаев', 'одеса': 'одес|одесс',
    # «рівно», «сума» are ordinary words
    'полтава': 'полтав', 'рівне': r'рівн(?![оаі](?!\w))|ровн(?![оаыи](?!\w))|(?<=в )ровно', 'суми': r'сум(?![ау](?!\w))', 'тернопіль': 'тернопіл|тернопол', 'ужгород': 'ужгород',
    'харків': 'харків|харков|харьков', 'херсон': 'херсон', 'хмельницький': 'хмельницьк|хмельницк', 'черкаси': 'черкас',
    'чернівці': 'чернівц|черновц', 'чернігів': 'чернігів|чернигов',
}
CENTRE_RULES = [(name, re.compile(rf'(?<!\w)(?:{stems})(?:ь|я|і|ї|а|е|є|у|о|и|ы|ом|ах|ий|ому|ий|ой)?(?!\w)', re.IGNORECASE))
                for name, stems in CENTRES.items()]
CITY_LABEL = re.compile(r'(?<!\w)(?:місто|город|м\.|г\.|смт|село|с\.)\s*(?P<city>[^\W\d][\w\'’ʼ-]+(?: [^\W\d][\w\'’ʼ-]+)?)',
                        re.IGNORECASE)

# Popular models as people write them in Cyrillic; the catalogue holds the names of the makers.
MODEL_SPELLINGS = {
    'октавія': 'octavia', 'октавия': 'octavia', 'фабія': 'fabia', 'фабия': 'fabia', 'суперб': 'superb', 'рапід': 'rapid',
    'рапид': 'rapid', 'гольф': 'golf', 'пассат': 'passat', 'пасат': 'passat', 'джетта': 'jetta', 'джета': 'jetta',
    'тігуан': 'tiguan', 'тигуан': 'tiguan', 'туарег': 'touareg', 'поло': 'polo', 'камрі': 'camry', 'камри': 'camry',
    'королла': 'corolla', 'корола': 'corolla', 'авенсіс': 'avensis', 'авенсис': 'avensis', 'прадо': 'landcruiserprado',
    'фокус': 'focus', 'фієста': 'fiesta', 'фиеста': 'fiesta', 'мондео': 'mondeo', 'ескейп': 'escape', 'эскейп': 'escape',
    'астра': 'astra', 'вектра': 'vectra', 'зафіра': 'zafira', 'зафира': 'zafira', 'інсигнія': 'insignia', 'инсигния': 'insignia',
    'ланос': 'lanos', 'авео': 'aveo', 'лачетті': 'lacetti', 'лачетти': 'lacetti', 'круз': 'cruze', 'логан': 'logan',
    'дастер': 'duster', 'сандеро': 'sandero', 'меган': 'megane', 'сценік': 'scenic', 'сценик': 'scenic', 'трафік': 'trafic',
    'трафик': 'trafic', 'кашкай': 'qashqai', 'ліф': 'leaf', 'лиф': 'leaf', 'рог': 'rogue', 'туссан': 'tucson', 'туксон': 'tucson',
    'соната': 'sonata', 'акцент': 'accent', 'елантра': 'elantra', 'элантра': 'elantra', 'спортейдж': 'sportage',
    'спортедж': 'sportage', 'соренто': 'sorento', 'оптіма': 'optima', 'оптима': 'optima', 'аккорд': 'accord', 'акорд': 'accord',
    'фьюжн': 'fusion', 'фюжн': 'fusion', 'рав4': 'rav4', 'рав': 'rav4', 'цивік': 'civic', 'цивик': 'civic', 'лансер': 'lancer', 'аутлендер': 'outlander', 'форестер': 'forester',
}

# Makes that are ordinary words too, «газ/бензин», «джип», «Range Rover»: only together with their model.
WEAK_MAKES = {'газ', 'джип', 'міні', 'мини', 'смарт', 'rover', 'ровер', 'део', 'ds', 'ram', 'мерс'}
WEAK_TRIES = 5  # each asks the database: a message of one repeated word must not ask hundreds of times
SOUND_MIN = 4
TRANSLIT = str.maketrans({
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'ґ': 'g', 'д': 'd', 'е': 'e', 'є': 'e', 'ё': 'e', 'э': 'e', 'ж': 'j', 'з': 'z',
    'и': 'i', 'і': 'i', 'ї': 'i', 'й': 'i', 'ы': 'i', 'к': 'k', 'л': 'l', 'м': 'm', 'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r',
    'с': 's', 'т': 't', 'у': 'u', 'ф': 'f', 'х': 'h', 'ц': 'c', 'ч': 'ch', 'ш': 'sh', 'ь': '', 'ю': 'u', 'я': 'ia'})
LOOKALIKES = str.maketrans('авсенкмортхіу', 'abcehkmoptxiy')

# Words that only name a fact: alone they say nothing to a buyer.
FILLERS = set("""продам продаю продається продается продаж авто автомобіль автомобиль машина пробіг пробег двигун двигатель мотор
об'єм объем коробка кпп передач привід привод колір цвет ціна цена рік год випуску выпуска кузов паливо топливо стан состояние
місто город тип тис тыс вартість стоимость розмитнення тел телефон дзвоніть звоните писати пишіть вайбер viber telegram телеграм
знаходиться находится він vin номер контакти контакты""".split())


@dataclass
class Read:
    """``data``: field of the form -> answer, as the form keeps it. ``contacts``: a phone or a link was left out."""
    data: dict = field(default_factory=dict)
    contacts: bool = False

    @property
    def facts(self) -> set[str]:
        return set(self.data) - {'description'}

    @property
    def is_ad(self) -> bool:
        """A message about a car, not an answer to one question."""
        return len(self.facts) >= (2 if 'make_id' in self.data else 3)


class _Text:
    """The message; what has been understood is blanked out, the rest becomes the description."""

    def __init__(self, text: str):
        self.text = text

    def cut(self, start: int, end: int) -> None:
        self.text = self.text[:start] + '\0' * (end - start) + self.text[end:]

    def take(self, rule: re.Pattern, keep: Callable[[re.Match], bool] = lambda match: True) -> list[re.Match]:
        matches = [match for match in rule.finditer(self.text) if keep(match)]
        for match in matches:
            self.cut(*match.span())
        return matches


def _other(match, before: re.Pattern, after: re.Pattern | None = None) -> bool:
    """The words around the number say it is not what it looks like."""
    groups = match.groupdict()
    start = match.start(next(name for name in ('number', 'year', 'after', 'litres', 'whole') if groups.get(name)))
    return bool(before.search(match.string, max(0, start - CONTEXT), start)
                or after and after.match(match.string, match.end()))


def amount(match) -> str:
    raw = match['number']
    grouped = re.fullmatch(KILOGROUP, raw) is not None
    number = float(re.sub(r'\D', '', raw) if grouped else raw.replace(',', '.'))
    number *= 1000 if match['thousands'] else 1
    return f'{number:.2f}'.removesuffix('.00')


def currency_of(match) -> str | None:
    return next((code for code in CURRENCIES if match.groupdict().get(code)), None)


def _only(values):
    """The value everybody agrees on."""
    unique = list(dict.fromkeys(values))
    return unique[0] if len(unique) == 1 else None


def _price(text: _Text) -> dict:
    labelled = text.take(LABELLED_PRICE)
    amounts = [(amount(m), currency_of(m)) for m in labelled]
    others = [(amount(m), currency_of(m)) for rule in (SIGN_FIRST, PRICE)
              for m in text.take(rule, lambda m: not _other(m, PART_OF_PRICE, PART_OF_PRICE_AFTER))]
    amounts = amounts[:1] or [pair for pair in others if pair[1] == others[0][1]]  # «12500$ / 560 000 грн» is one price
    price = _only(amount for amount, _ in amounts)
    if price is None:
        return {}
    return {'price': price, **({'currency': amounts[0][1]} if amounts[0][1] else {})}


def _mileage(text: _Text, priced: bool) -> dict:
    def kilometres(match, short: bool = False) -> int:
        number = float(amount(match))
        if short and number < SHORT_MILEAGE and not match['thousands']:
            number *= 1000
        return round(number * KM_IN_MILE if match.groupdict().get('miles') else number)

    def taken(rule):
        return text.take(rule, lambda m: not _other(m, NOT_RUN, NOT_RUN_AFTER))

    labelled = [kilometres(m, short=True) for m in taken(LABELLED_MILEAGE)]
    plain = [kilometres(m) for m in taken(MILEAGE)]
    # «180 тис» next to a price in a currency is kilometres; without the price it may be hryvnias.
    bare = taken(BARE_THOUSANDS) if priced and not labelled and not plain else []
    value = labelled[0] if labelled else _only(plain or [kilometres(m) for m in bare])
    return {} if value is None else {'mileage_km': str(value)}


def _year(text: _Text) -> dict:
    def made(match) -> bool:
        return not _other(match, NOT_MADE)

    labelled = text.take(LABELLED_YEAR, made)
    if labelled:
        return {'year': labelled[0]['year'] or labelled[0]['after']}
    match = next(filter(made, YEAR.finditer(text.text)), None)  # the first one: «2016 …, продаю у 2022»
    if match is None:
        return {}
    text.cut(*match.span())
    return {'year': match['year']}


def _engine(text: _Text) -> dict:
    exact = text.take(ENGINE_CC)
    if exact:
        return {'engine_cc': str(int(exact[0]['cc']) / 1000)}
    match = next((m for m in ENGINE.finditer(text.text) if not _other(m, NOT_ENGINE)), None)
    if match is None:
        return {}
    text.cut(*match.span())
    return {'engine_cc': (match['litres'] or match['whole']).replace(',', '.')}


def _words(text: _Text) -> dict:
    data = {}
    for name, rules in WORD_RULES.items():
        found = []
        for value, rule in rules:  # a longer phrase is blanked first: «не битий» never leaves «битий»
            if text.take(rule):
                found.append(value)
        if len(found) > 1 and not any(set(found) == same for same in SAME.get(name, ())):
            continue
        if found:
            data[name] = str(found[0]).lower() if isinstance(found[0], bool) else str(found[0])
    for name, rules in WHOLE.items():
        for value, words in rules:
            if name not in data and text.take(re.compile(rf'(?:(?<=[,;\n])|^)\s*(?:{words})\s*(?=[,;.\n]|$)', re.IGNORECASE)):
                data[name] = str(value)
    return data


def _squash(name: str) -> str:
    return re.sub(r'[\W_]', '', name).casefold()


def _tokens(text: str) -> list[re.Match]:
    return list(re.finditer(r'[^\W_]+', text))


def _spelling(word: str) -> str:
    """«Х5» and «А6» typed on a Cyrillic keyboard look the same as in Latin."""
    if word in MODEL_SPELLINGS:
        return MODEL_SPELLINGS[word]
    return word.translate(LOOKALIKES) if any(char.isdigit() for char in word) else word


def _sound(key: str) -> str:
    """«кадди», «кадді» and «caddy» -> «kadi»: how a name sounds, for models written in Cyrillic."""
    latin = key.translate(TRANSLIT)
    for spelling, sound in (('ph', 'f'), ('ck', 'k'), ('c', 'k'), ('q', 'k'), ('x', 'ks'), ('y', 'i'), ('w', 'v')):
        latin = latin.replace(spelling, sound)
    return re.sub(r'(.)\1', r'\1', latin)


def _phrases(tokens: list, starts: range, longest: int = 3):
    """(key, first token, last token), nearer to the start first, longer first."""
    for start in starts:
        for size in range(min(longest, len(tokens) - start), 0, -1):
            yield ''.join(_spelling(token.group().casefold()) for token in tokens[start:start + size]), start, start + size - 1


def _named(rows) -> dict:
    """squashed name or alias -> ids"""
    names: dict[str, set] = {}
    for row in rows:
        for key in {_squash(row['search_key']), _squash(row['aliases__alias'] or '')} - {''}:
            names.setdefault(_spelling(key) if any(map(str.isdigit, key)) else key, set()).add(row['pk'])
    return names


def _cut_tokens(text: _Text, tokens: list, first: int, last: int) -> None:
    text.cut(tokens[first].start(), tokens[last].end())


def _pick_model(text: _Text, make_id: int, after: int) -> dict:
    """``after``: the token next to the make. A number or one letter is a model only right there: «Mazda 6»."""
    tokens = _tokens(text.text)
    names = _named(VehicleModel.objects.filter(make_id=make_id, is_active=True)
                   .values('pk', 'search_key', 'aliases__alias'))
    sounds: dict[str, set] = {}
    for name, ids in names.items():
        sounds.setdefault(_sound(name), set()).update(ids)
    end = min(len(tokens), after + MODEL_WORDS_AFTER_MAKE)
    for key, first, last in _phrases(tokens, range(after, end)):
        ids = names.get(key) or names.get(_series(key), set())
        if not ids and len(key) >= SOUND_MIN and re.fullmatch('[а-яёіїєґ]+', key):
            ids = sounds.get(_sound(key), set())
        if len(ids) == 1 and (first == after or not (key.isdigit() or len(key) == 1)):
            _cut_tokens(text, tokens, first, last)
            return {'model_id': next(iter(ids))}
    return {}


def _series(key: str) -> str:
    """«320d» -> «3series», «e220» -> «eclass»: BMW and Mercedes are sold by the engine index."""
    bmw = re.fullmatch(r'([1-8])\d{2}[a-z]{0,3}', key)
    mercedes = re.fullmatch(r'([abces])\d{2,3}[a-z]{0,3}', key)
    return f'{bmw[1]}series' if bmw else f'{mercedes[1]}class' if mercedes else ''


def _car(text: _Text, make_id: int | None) -> dict:
    tries = 0
    tokens = _tokens(text.text)
    makes = _named(VehicleMake.objects.filter(is_active=True).values('pk', 'search_key', 'aliases__alias'))
    for key, first, last in _phrases(tokens, range(len(tokens))):
        ids = makes.get(key, set())
        if len(ids) != 1 or key in WEAK_MAKES and tries == WEAK_TRIES:
            continue
        tries += key in WEAK_MAKES
        make, whole = next(iter(ids)), text.text
        _cut_tokens(text, tokens, first, last)
        model = _pick_model(text, make, first)  # the cut tokens are gone from the list
        if model or key not in WEAK_MAKES:
            return {'make_id': make, **model}
        text.text = whole
    if make_id:
        found = _pick_model(text, make_id, 0)
        if found:
            return found
    return _model_alone(text)


def _model_alone(text: _Text) -> dict:
    """«Golf 7, 2015»: the make is known when only one make has such a model."""
    tokens = _tokens(text.text)
    phrases = [phrase for phrase in _phrases(tokens, range(min(len(tokens), MODEL_WORDS_AFTER_MAKE)))
               if len(phrase[0]) >= 4 and not phrase[0].isdigit()]
    if not phrases:
        return {}
    models = list(VehicleModel.objects.filter(is_active=True, make__is_active=True).values('pk', 'make_id', 'search_key'))
    for key, first, last in phrases:
        found = [model for model in models if _squash(model['search_key']) == key]
        if len(found) == 1:
            _cut_tokens(text, tokens, first, last)
            return {'make_id': found[0]['make_id'], 'model_id': found[0]['pk']}
    return {}


def _city(text: _Text) -> dict:
    cities = City.objects.filter(is_active=True)
    for match in islice(CITY_LABEL.finditer(text.text), CITY_LABELS_MAX):
        name = normalize_place_name(match['city'])
        for candidate in (name, name.split(' ')[0]):
            ids = list(cities.filter(search_name=candidate).values_list('pk', flat=True)[:2])
            if len(ids) == 1:
                text.cut(match.start(), match.start('city') + len(candidate))
                return {'city': ids[0]}
    centres = [name for name, rule in CENTRE_RULES if text.take(rule)]
    if centres:
        ids = list(cities.filter(search_name=centres[0], is_major=True).values_list('pk', flat=True)[:2])
        return {'city': ids[0]} if len(centres) == len(ids) == 1 else {}
    return _town(text, cities)


def _town(text: _Text, cities) -> dict:
    """A town standing alone between commas; a small village is asked: «Нове», «Веселе» are ordinary words."""
    phrases = {normalize_place_name(match.group()): match.span()
               for match in re.finditer(r'[^\W\d][^,;.\n\0]*[^\W\d]', text.text) if len(match.group()) <= 40}
    found = list(cities.filter(search_name__in=phrases, is_major=True).values_list('pk', 'search_name')[:2])
    if len(found) != 1:
        return {}
    text.cut(*phrases[found[0][1]])
    return {'city': found[0][0]}


def _description(text: str) -> str:
    """What the fields do not say. A phrase that lost its fact stays only when it still says something."""
    lines = []
    for line in text.split('\n'):
        kept = []
        for phrase in re.split(r'[;•|]|[.,](?!\d)', line):
            cut = '\0' in phrase
            words = ' '.join(phrase.replace('\0', ' ').split()).strip(' -–—:/()*!')
            told = [word for word in re.findall(r"[^\W\d_][\w'’ʼ-]*", words) if len(word) > 2 and word.lower() not in FILLERS]
            if len(told) >= (2 if cut else 1):
                kept.append(words)
        if kept:
            joined = ', '.join(kept)
            lines.append(joined[0].upper() + joined[1:])
    return '\n'.join(lines)


def read(raw: str, known: dict | None = None) -> Read:
    """``known``: answers given already, the make among them helps to find the model."""
    plain = visible(raw[:TEXT_MAX]).replace('\0', ' ').replace('’', "'").replace('ʼ', "'")
    text = _Text(re.sub(r'[^\S\n]+', ' ', plain))  # one space: the rules look right behind and ahead
    answers: dict = {}
    vins = text.take(VIN)  # before the phones: a VIN may hold ten digits in a row
    contacts = any([text.take(pattern) for pattern in CONTACT_PATTERNS])
    if vins:
        answers['vin'] = vins[0].group().upper()
    answers |= _price(text)
    answers |= _mileage(text, priced='currency' in answers)
    text.take(CONSUMPTION)
    # The car goes before the year: «Peugeot 2008 2015».
    answers |= _car(text, (known or {}).get('make_id'))
    answers |= _year(text) | _engine(text) | _words(text) | _city(text)
    answers['description'] = _description(text.text)
    return Read(_checked(answers), contacts)


def _checked(answers: dict) -> dict:
    """Only what the form itself would accept."""
    data = {}
    for step in ad_form.STEPS:
        if answers.get(step.field) in (None, ''):
            continue
        try:
            data[step.field] = ad_form.read_answer(step, answers[step.field])
        except ValidationError:
            continue
    return data
