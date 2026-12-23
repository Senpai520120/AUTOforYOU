"""
Lot sources (11.2): one adapter interface for where lots come from.

Only local data: a demo set and a CSV file uploaded by the owner. Network adapters for auction sites
wait for the owner and lawyer decision (11.1).
"""
import csv
import io
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from .providers import normalize_lot

STATE_ACTIVE = 'active'
STATE_REMOVED = 'removed'
STATE_SOLD = 'sold'
# The source says nothing reliable about the lot: leave it as it is.
STATE_UNKNOWN = 'unknown'

# The only fields a column mapping may target.
CSV_FIELDS = (
    'external_id', 'vin', 'make', 'model', 'year', 'fuel_type', 'engine_cc', 'mileage_km', 'price', 'auction',
    'lot_number', 'damage_type', 'source_url', 'state', 'photo_url',
)
CSV_REQUIRED_FIELDS = ('external_id', 'vin')
CSV_MAX_ROWS = 5000
EXTERNAL_ID_MAX_LENGTH = 64
SOURCE_URL_MAX_LENGTH = 500
DEMO_LOTS_TOTAL = 10


class SourceUnavailable(OSError):
    """
    The source gave no usable answer. Never read as "every lot is gone".

    An OSError, so ResilientTask retries it and the final failure reaches task_ledger.
    """


@dataclass(frozen=True)
class SourceLot:
    """One lot as a source describes it; `data` is validated later by LotDataSerializer."""

    external_id: str
    data: dict = field(default_factory=dict)
    source_url: str = ''
    state: str = STATE_ACTIVE


class LotAdapter(ABC):
    is_demo = False

    def __init__(self, source):
        self.source = source
        # Set by inventory(): an incomplete answer cannot prove that a lot is gone.
        self.complete = True
        self.rejected: list[str] = []

    @abstractmethod
    def inventory(self) -> list[SourceLot]:
        """Everything the source currently lists. Raises SourceUnavailable instead of returning nothing."""

    def fetch_new(self, known_ids):
        """Active lots not stored yet; the caller takes as many as its daily limit allows."""
        return (lot for lot in self.inventory() if lot.state == STATE_ACTIVE and lot.external_id not in known_ids)

    def check_alive(self, external_ids) -> dict:
        """{external_id: state}; an id a complete answer no longer lists is removed."""
        states = {lot.external_id: lot.state for lot in self.inventory()}
        missing = STATE_REMOVED if self.complete else STATE_UNKNOWN
        return {external_id: states.get(external_id, missing) for external_id in external_ids}

    def seen_at(self):
        """When the answer was true; None means now."""
        return None


class DemoLotAdapter(LotAdapter):
    """Fixed made-up lots for a demonstration: the make is DEMO so they never pass for real offers."""

    is_demo = True

    def inventory(self):
        return [
            SourceLot(
                external_id=f'DEMO-{n}',
                data={
                    'vin': f'DEMAUT{n:011d}', 'make': 'DEMO', 'model': f'Зразок {n}', 'year': 2020,
                    'fuel_type': 'petrol', 'engine_cc': 2000, 'mileage_km': 1000, 'price': '1',
                },
            )
            for n in range(1, DEMO_LOTS_TOTAL + 1)
        ]


class CsvLotAdapter(LotAdapter):
    """
    The latest uploaded CSV export (comma or semicolon), one row per lot.

    Columns are named like CSV_FIELDS unless the source maps them: {field: column name}.
    `state` is empty/active, sold or removed; `photo_url` may hold several links separated by spaces.
    A bad row goes to `rejected` and does not stop the others.
    """

    def inventory(self):
        self.complete, self.rejected = True, []
        text = self.source.csv_data.lstrip('\ufeff')
        header = text.split('\n', 1)[0]
        reader = csv.DictReader(io.StringIO(text), delimiter=';' if ';' in header else ',', strict=True)
        try:
            columns = self._columns(reader.fieldnames or ())
            lots, seen = [], set()
            for number, row in enumerate(reader, start=2):
                if number > CSV_MAX_ROWS + 1:
                    raise SourceUnavailable(f'CSV: більше {CSV_MAX_ROWS} рядків')
                lot = self._lot(number, row, columns)
                if lot is None:
                    continue
                if lot.external_id in seen:
                    self.rejected.append(f'рядок {number}: external_id «{lot.external_id}» повторюється')
                    continue
                seen.add(lot.external_id)
                lots.append(lot)
        except csv.Error as exc:
            raise SourceUnavailable(f'CSV не читається: {exc}') from exc
        if not lots:
            raise SourceUnavailable('CSV не містить жодного лота')
        return lots

    def seen_at(self):
        return self.source.csv_uploaded_at

    def _columns(self, header) -> dict:
        mapping = self.source.column_mapping or {}
        columns = {name: mapping.get(name, name) for name in CSV_FIELDS}
        missing = [columns[name] for name in CSV_REQUIRED_FIELDS if columns[name] not in header]
        missing += [column for column in mapping.values() if column not in header and column not in missing]
        if missing:
            raise SourceUnavailable(f'CSV без колонок: {", ".join(missing)}')
        return columns

    def _lot(self, number, row, columns):
        # A short or long row means a cut or shifted file: its lots cannot be trusted to be all there.
        if None in row or None in row.values():
            self.complete = False
            self.rejected.append(f'рядок {number}: кількість полів не збігається із заголовком')
            return None
        data = {name: row[column].strip() for name, column in columns.items() if (row.get(column) or '').strip()}
        external_id = data.pop('external_id', '')
        if not external_id or len(external_id) > EXTERNAL_ID_MAX_LENGTH:
            self.complete = False
            self.rejected.append(f'рядок {number}: порожній або задовгий external_id')
            return None
        state = data.pop('state', STATE_ACTIVE).lower()
        if state not in (STATE_ACTIVE, STATE_SOLD, STATE_REMOVED):
            self.rejected.append(f'рядок {number}: невідомий state «{state[:20]}»')
            state = STATE_UNKNOWN
        url = data.pop('source_url', '')
        if not url.startswith(('https://', 'http://')) or len(url) > SOURCE_URL_MAX_LENGTH:
            url = ''
        data['photos'] = data.pop('photo_url', '').split()
        if state == STATE_ACTIVE:
            error = normalize_lot(data).get('error')
            if error:
                self.rejected.append(f'рядок {number}: {error}')
        return SourceLot(external_id=external_id, data=data, source_url=url, state=state)


ADAPTERS = {'demo': DemoLotAdapter, 'csv': CsvLotAdapter}


def get_adapter(source) -> LotAdapter:
    return ADAPTERS[source.adapter](source)
