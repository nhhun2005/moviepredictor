"""Parse the CSV template into the same validated input as manual entry."""

import csv
from io import StringIO

from pydantic import ValidationError

from app.ml.feature_builder import FeatureBuilder, UnsupportedGenreError
from app.schemas.training import TrainingMovie

TEXT_COLUMNS = ("title", "company", "director", "actor")
INTEGER_COLUMNS = ("release_year", "release_month", "runtime")
MONEY_COLUMNS = ("budget_adj", "revenue_adj")
CSV_COLUMNS = (*TEXT_COLUMNS, *INTEGER_COLUMNS, *MONEY_COLUMNS, "genres")
MAX_ROWS = 1000
MAX_BYTES = 2 * 1024 * 1024


class CsvImportError(ValueError):
    def __init__(self, code: str, line: int | None = None, field: str | None = None):
        self.detail = {"code": code, "line": line, "field": field}


def parse_movies(content: bytes, features: FeatureBuilder) -> list[TrainingMovie]:
    try:
        source = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CsvImportError("encoding") from exc
    reader = csv.reader(StringIO(source, newline=""), strict=True)
    movies = []
    try:
        header = [name.strip() for name in next(reader, [])]
        if len(header) != len(CSV_COLUMNS) or set(header) != set(CSV_COLUMNS):
            raise CsvImportError("header")
        while True:
            line = reader.line_num + 1
            values = next(reader, None)
            if values is None:
                break
            if not values or (len(values) == 1 and not values[0].strip()):
                continue
            if len(movies) == MAX_ROWS:
                raise CsvImportError("too_many_rows")
            if len(values) != len(header):
                raise CsvImportError("row", line)
            record = dict(zip(header, values))
            for columns, convert in ((INTEGER_COLUMNS, int), (MONEY_COLUMNS, float)):
                for field in columns:
                    try:
                        record[field] = convert(record[field])
                    except ValueError as exc:
                        raise CsvImportError("field", line, field) from exc
            record["genres"] = record["genres"].split("|")
            try:
                movie = TrainingMovie.model_validate(record)
                features.validate_genres(movie.genres)
            except ValidationError as exc:
                raise CsvImportError("field", line, exc.errors()[0]["loc"][0]) from exc
            except UnsupportedGenreError as exc:
                raise CsvImportError("field", line, "genres") from exc
            movies.append(movie)
    except csv.Error as exc:
        raise CsvImportError("row", max(1, reader.line_num)) from exc
    if not movies:
        raise CsvImportError("empty")
    return movies
