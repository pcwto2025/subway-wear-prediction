"""Strict offline CSV/XLSX reader and SQL-file exporter. It never opens a DB.

XLSX support intentionally reads raw values from one named worksheet, rejects
formulas in import cells, and requires timestamps as timezone-bearing text.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import posixpath
from dataclasses import asdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from .model import HEADERS, Measurement, ValidationError, data_kind
from .validation import PRIMARY_KEYS, TABLE_COLUMNS, validate_dataset


MAX_FILE_BYTES = 30 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 150 * 1024 * 1024
MAX_ROWS = 100000
NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main',
      'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _xml(raw: bytes) -> ET.Element:
    if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():
        raise ValidationError('XML declarations/entities are not permitted in an import workbook')
    try:
        return ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValidationError('invalid XLSX XML') from exc


def _col_number(reference: str) -> int:
    letters = ''.join(character for character in reference if character.isalpha())
    if not letters or not reference[len(letters):].isdigit():
        raise ValidationError('invalid worksheet cell reference')
    result = 0
    for character in letters.upper():
        result = result * 26 + ord(character) - ord('A') + 1
    return result - 1


def read_xlsx(path: Path, sheet: str = 'Import') -> list[list[str]]:
    try:
        with ZipFile(path) as archive:
            if len(archive.infolist()) > 5000 or sum(info.file_size for info in archive.infolist()) > MAX_UNCOMPRESSED_BYTES:
                raise ValidationError('workbook exceeds safe uncompressed size')
            names = archive.namelist()
            if len(set(names)) != len(names):
                raise ValidationError('duplicate ZIP members are not permitted')
            workbook = _xml(archive.read('xl/workbook.xml'))
            rels = _xml(archive.read('xl/_rels/workbook.xml.rels'))
            targets = {item.attrib['Id']: item.attrib for item in rels}
            candidates = [item for item in workbook.findall('m:sheets/m:sheet', NS) if item.attrib.get('name') == sheet]
            if len(candidates) != 1:
                raise ValidationError(f'exactly one worksheet named {sheet!r} is required')
            rid = candidates[0].attrib.get(f"{{{NS['r']}}}id")
            target = targets.get(rid, {})
            if target.get('TargetMode') == 'External':
                raise ValidationError('external worksheet relationships are forbidden')
            member = target.get('Target', '')
            member = member.lstrip('/') if member.startswith('/') else posixpath.normpath('xl/' + member)
            if not member.startswith('xl/worksheets/') or '..' in member.split('/'):
                raise ValidationError('invalid worksheet target')
            strings = []
            if 'xl/sharedStrings.xml' in names:
                for item in _xml(archive.read('xl/sharedStrings.xml')).findall('m:si', NS):
                    strings.append(''.join(node.text or '' for node in item.findall('.//m:t', NS)))
            root = _xml(archive.read(member))
            parsed_rows: dict[int, list[str]] = {}
            for row in root.findall('m:sheetData/m:row', NS):
                number = int(row.attrib.get('r', '0'))
                if number < 1 or number > MAX_ROWS + 1 or number in parsed_rows:
                    raise ValidationError('invalid, duplicate or excessive worksheet row number')
                cells = [''] * len(HEADERS)
                occupied = set()
                for cell in row.findall('m:c', NS):
                    column = _col_number(cell.attrib.get('r', ''))
                    if column in occupied:
                        raise ValidationError('duplicate worksheet cell')
                    occupied.add(column)
                    if cell.find('m:f', NS) is not None:
                        raise ValidationError(f'row {number}: import formulas are forbidden; paste verified values')
                    value_node = cell.find('m:v', NS)
                    raw = value_node.text if value_node is not None and value_node.text is not None else ''
                    ctype = cell.attrib.get('t', 'n')
                    if ctype == 's':
                        try:
                            index = int(raw)
                            if index < 0 or index >= len(strings):
                                raise IndexError('shared string index out of bounds')
                            raw = strings[index]
                        except (ValueError, IndexError) as exc:
                            raise ValidationError('invalid shared string index') from exc
                    elif ctype == 'inlineStr':
                        raw = ''.join(node.text or '' for node in cell.findall('m:is//m:t', NS))
                    elif ctype in {'e', 'b', 'd'} and raw:
                        raise ValidationError(f'row {number}: Excel error, Boolean or automatic date cell is not an import value')
                    if column >= len(HEADERS):
                        if raw:
                            raise ValidationError(f'row {number}: unexpected data beyond the 23-column import schema')
                        continue
                    cells[column] = raw
                parsed_rows[number] = cells
            if 1 not in parsed_rows:
                raise ValidationError('machine headers must be in row 1')
            # Preserve row numbers for error reports, but ignore trailing styled empty rows.
            last = max((number for number, row in parsed_rows.items() if any(value != '' for value in row)), default=1)
            return [parsed_rows.get(number, [''] * len(HEADERS)) for number in range(1, last + 1)]
    except (BadZipFile, KeyError, OSError) as exc:
        raise ValidationError(f'cannot read XLSX: {type(exc).__name__}') from exc


def read_rows(path: Path, sheet: str = 'Import') -> list[dict[str, str]]:
    if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
        raise ValidationError('input file missing or larger than 30 MiB')
    if path.suffix.lower() == '.csv':
        try:
            with path.open('r', encoding='utf-8-sig', newline='') as handle:
                raw = list(csv.reader(handle))
        except (UnicodeError, csv.Error) as exc:
            raise ValidationError('CSV must be valid UTF-8 with comma delimiters') from exc
    elif path.suffix.lower() == '.xlsx':
        raw = read_xlsx(path, sheet)
    else:
        raise ValidationError('only .csv and .xlsx import files are supported')
    if not raw or tuple(raw[0]) != HEADERS:
        raise ValidationError('row 1 must match the exact 23 machine headers and order; no automatic legacy wear_value mapping')
    if len(raw) > MAX_ROWS + 1:
        raise ValidationError('more than 100000 import rows')
    result = []
    for number, values in enumerate(raw[1:], 2):
        if not any(value != '' for value in values):
            continue
        if len(values) != len(HEADERS):
            raise ValidationError(f'row {number}: expected 23 values; got {len(values)}')
        # Do not trim identity or provenance silently. Numeric parsing alone permits whitespace.
        result.append(dict(zip(HEADERS, values)))
    return result


def load_measurements(path: Path, expected_kind: str, *, sheet: str = 'Import') -> tuple[list[Measurement], dict[str, Any]]:
    data_kind(expected_kind)
    rows = read_rows(path, sheet)
    by_id: dict[str, Measurement] = {}
    exact_duplicates = 0
    for number, row in enumerate(rows, 2):
        try:
            record = Measurement.from_row(row, expected_kind)
        except ValidationError as exc:
            raise ValidationError(f'data row {number}: {exc}') from exc
        if record.record_id in by_id:
            if by_id[record.record_id] != record:
                raise ValidationError(f'data row {number}: record_id conflicts with a different payload')
            exact_duplicates += 1
        else:
            by_id[record.record_id] = record
    return list(by_id.values()), {
        'source_file': path.name, 'sha256': file_digest(path), 'worksheet': sheet if path.suffix.lower() == '.xlsx' else None,
        'input_rows': len(rows), 'unique_rows': len(by_id), 'exact_duplicates_skipped': exact_duplicates,
    }


def load_json(path: Path) -> dict[str, Any]:
    if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
        raise ValidationError('JSON file missing or excessive')
    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValidationError(f'duplicate JSON field {key}')
            result[key] = value
        return result
    try:
        result = json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=unique_object, parse_float=Decimal,
                            parse_constant=lambda text: (_ for _ in ()).throw(ValidationError(f'nonfinite JSON value {text}')))
    except (json.JSONDecodeError, UnicodeError) as exc:
        raise ValidationError('invalid UTF-8 JSON') from exc
    if not isinstance(result, dict):
        raise ValidationError('JSON root must be an object')
    return result


def sql_literal(value: Any, column: str) -> str:
    if value is None or (column in {'inspector', 'notes'} and value == ''):
        return 'NULL'
    if isinstance(value, bool):
        return 'TRUE' if value else 'FALSE'
    if isinstance(value, datetime):
        return "'" + value.isoformat() + "'::timestamptz"
    if column in {'diameter_mm', 'flange_thickness_mm', 'cumulative_mileage_km', 'start_mileage_km', 'end_mileage_km'}:
        # Validated plain decimal; still quote to keep the generated file purely data.
        return "'" + str(value).replace("'", "''") + "'::numeric"
    if column in {'axle_no', 'axle_count', 'car_no', 'expected_car_count'}:
        return str(value) + '::integer'
    if column in {'start_at', 'end_at', 'started_at', 'ended_at', 'effective_from', 'effective_to', 'measured_at'}:
        return "'" + str(value).replace("'", "''") + "'::timestamptz"
    if not isinstance(value, str):
        raise ValidationError(f'unsupported SQL value for {column}')
    if '\x00' in value:
        raise ValidationError('NUL in SQL text')
    # standard_conforming_strings is explicitly enabled in the generated transaction.
    return "'" + value.replace("'", "''") + "'::text"


def _insert_checked(table: str, row: dict[str, Any], columns: tuple[str, ...], keys: tuple[str, ...]) -> str:
    values = [sql_literal(row[name], name) for name in columns]
    predicates = ' AND '.join(f'{name} IS NOT DISTINCT FROM {value}' for name, value in zip(columns, values))
    key_predicates = ' AND '.join(f'{name} = {sql_literal(row[name], name)}' for name in keys)
    # A dollar tag is chosen outside the payload; source text cannot terminate the DO block.
    body = (
        f"BEGIN\n  IF NOT EXISTS (SELECT 1 FROM mmmsl.{table} WHERE {key_predicates} AND {predicates}) THEN\n"
        f"    RAISE EXCEPTION 'Conflicting {table} identifier; transaction cancelled';\n  END IF;\nEND"
    )
    tag = '$mmmsl_check$'
    while tag in body:
        tag = tag[:-1] + '_x$'
    return (
        f'INSERT INTO mmmsl.{table} ({", ".join(columns)}) VALUES ({", ".join(values)}) '
        f'ON CONFLICT ({", ".join(keys)}) DO NOTHING;\n'
        f'DO {tag}{body}{tag};\n'
    )


def export_sandbox_sql(records: list[Measurement], manifest: dict[str, Any]) -> str:
    """Generate a file for a fresh isolated mmmsl_test database, never connect."""
    validate_dataset(records, manifest, manifest.get('data_kind'))
    if manifest['data_kind'] != 'SIMULATED':
        raise ValidationError('sandbox SQL exporter accepts SIMULATED datasets only; OBSERVED writes are outside this package')
    pieces = [
        '-- SYNTHETIC DATA ONLY. Generated offline; this file does not open a connection.\n',
        'BEGIN;\nSET LOCAL standard_conforming_strings = on;\nSET LOCAL mmmsl.sandbox = \'on\';\n',
        "DO $guard$ BEGIN IF current_database() <> 'mmmsl_test' THEN RAISE EXCEPTION 'Only mmmsl_test is allowed'; END IF; END $guard$;\n",
    ]
    for table, columns in TABLE_COLUMNS.items():
        for row in manifest[table]:
            pieces.append(_insert_checked(table, row, columns, PRIMARY_KEYS[table]))
    for row in sorted(records, key=lambda item: (item.measured_at, item.record_id)):
        pieces.append(_insert_checked('measurements', asdict(row), HEADERS, ('record_id',)))
    pieces.append('COMMIT;\n')
    return ''.join(pieces)
