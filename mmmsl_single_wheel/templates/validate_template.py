"""Read-only structural checks for the delivered XLSX; Python standard library only."""
from __future__ import annotations
import csv
import json
import posixpath
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS = {"m": MAIN}

def inspect_template(xlsx: Path, fixture: Path) -> dict:
    with fixture.open(encoding="utf-8-sig", newline="") as stream:
        expected = list(csv.reader(stream))
    with zipfile.ZipFile(xlsx) as archive:
        names = set(archive.namelist())
        assert not any("externalLinks/" in n or n.endswith("vbaProject.bin") for n in names)
        strings = []
        if "xl/sharedStrings.xml" in names:
            strings = ["".join(si.itertext()) for si in ET.fromstring(archive.read("xl/sharedStrings.xml"))]
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        relationships = {r.get("Id"): r.get("Target") for r in ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))}
        sheets = {}
        for sheet in workbook.find("m:sheets", NS):
            target = relationships[sheet.get(f"{{{REL}}}id")]
            member = target.lstrip("/") if target.startswith("/") else posixpath.normpath("xl/" + target)
            sheets[sheet.get("name")] = ET.fromstring(archive.read(member))
        assert list(sheets) == ["Import", "Simulation", "Parameters", "SIM_Example", "Fields", "START.HERE"]

        def cell_value(cell):
            if cell is None:
                return ""
            if cell.get("t") == "inlineStr":
                return "".join(cell.find("m:is", NS).itertext())
            value = cell.findtext("m:v", default="", namespaces=NS)
            return strings[int(value)] if cell.get("t") == "s" else value

        def rows(sheet):
            parsed = []
            for row in sheet.findall("m:sheetData/m:row", NS):
                values = [""] * 23
                for cell in row.findall("m:c", NS):
                    letters = "".join(c for c in cell.get("r", "") if c.isalpha())
                    column = 0
                    for letter in letters:
                        column = column * 26 + ord(letter) - 64
                    if 1 <= column <= 23:
                        values[column - 1] = cell_value(cell)
                    else:
                        assert not cell_value(cell), "Unexpected extra populated column"
                if any(values):
                    parsed.append(values)
            return parsed

        assert rows(sheets["Import"]) == [expected[0]], "Import must contain the exact header and zero records"
        assert rows(sheets["SIM_Example"]) == expected, "Fixture text must survive XLSX export exactly"
        for name in ["Import", "SIM_Example"]:
            assert not sheets[name].findall(".//m:f", NS), "Importable data must not contain formulas"
            rules = sheets[name].find("m:dataValidations", NS)
            assert rules is not None and len(rules) == 4
            assert all(rule.get("type") == "list" for rule in rules)
        errors = []
        for name, root in sheets.items():
            for cell in root.findall(".//m:c", NS):
                if cell.get("t") == "e":
                    errors.append((name, cell.get("r"), cell_value(cell)))
        assert not errors, errors
        sim = {c.get("r"): c for c in sheets["Simulation"].findall(".//m:c", NS)}
        expected_cached = {"C13": "S2_TARGET_MET", "F13": "S1_TARGET_MET", "F9": "96", "F10": "48", "E21": "BELOW_LIMIT", "F22": "BELOW_LIMIT", "G20": "BLOCKED_AT_LIMIT_REVIEW", "G23": "BLOCKED_AT_LIMIT_REVIEW", "J31": "INVALID_INTERVAL", "J37": "INPUT_REQUIRED", "K20": "TARGET_ONLY_NOT_MET"}
        for address, expected_value in expected_cached.items():
            assert cell_value(sim[address]) == expected_value, (address, cell_value(sim[address]))
            assert sim[address].find("m:f", NS) is not None, f"{address} must remain a live formula"
        calc = workbook.find("m:calcPr", NS)
        assert calc is not None and calc.get("calcMode") == "autoNoTable"
        return {"status": "passed", "sheets": list(sheets), "import_records": 0, "fixture_records": len(expected) - 1, "exact_fixture_round_trip": True, "enum_validation_rules_per_source_sheet": 4, "cached_formula_error_count": 0, "formula_caches_verified": expected_cached, "native_excel_execution_verified": False}

if __name__ == "__main__":
    folder = Path(__file__).resolve().parent
    file = Path(sys.argv[1]) if len(sys.argv) > 1 else folder / "MMMSL_Single_Wheel_Import_Template.xlsx"
    result = inspect_template(file, folder.parent / "fixtures" / "simulated_measurements.csv")
    print(json.dumps(result, ensure_ascii=False, indent=2))
