import csv
from io import StringIO


def read_rows(path):
    with open(path, "rb") as source:
        content = source.read()
    text = None
    for encoding in ("utf-8-sig", "utf-16", "cp1251"):
        try:
            text = content.decode(encoding)
            break
        except UnicodeError:
            continue
    if text is None:
        raise UnicodeError("Не удалось определить кодировку CSV. Сохраните файл в UTF-8.")

    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t")
    except csv.Error:
        delimiter = max((";", ",", "\t"), key=sample.count)
        rows = csv.DictReader(StringIO(text, newline=""), delimiter=delimiter)
    else:
        rows = csv.DictReader(StringIO(text, newline=""), dialect=dialect)
    return [row for row in rows if any(str(value or "").strip() for value in row.values())]


def value(row, *names, default=""):
    def normalize(text):
        return "".join(char.lower() for char in str(text).replace("ё", "е") if char.isalnum())

    normalized = {normalize(key): item for key, item in row.items() if key}
    for name in names:
        result = normalized.get(normalize(name))
        if result not in (None, ""):
            return str(result).strip()
    return default


def as_bool(value):
    return str(value).strip().lower() in {"1", "да", "yes", "true", "ж", "женский"}


def as_date(value):
    from datetime import datetime

    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(str(value).strip(), fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Некорректная дата: {value}")
