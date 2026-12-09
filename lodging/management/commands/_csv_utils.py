import csv


def read_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as source:
        sample = source.read(4096)
        source.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=";,")
        except csv.Error:
            return list(csv.DictReader(source, delimiter=";"))
        return list(csv.DictReader(source, dialect=dialect))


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
