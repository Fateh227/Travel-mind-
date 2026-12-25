from contextlib import contextmanager
from pathlib import Path
import re
import sqlite3
import math
from collections.abc import Iterable, Iterator

from app.core.config import settings
from app.schemas.place import PlaceQualityReport, PlaceRecord, assess_place_quality


SCHEMA_VERSION = 2


def _database_path(db_path: str | Path | None) -> Path:
    return Path(db_path or settings.database_path).expanduser().resolve()


def _connect(db_path: str | Path | None) -> sqlite3.Connection:
    path = _database_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


@contextmanager
def _connection(db_path: str | Path | None) -> Iterator[sqlite3.Connection]:
    connection = _connect(db_path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_place_store(db_path: str | Path | None = None) -> None:
    with _connection(db_path) as connection:
        previous_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        connection.executescript(
            f"""
            CREATE TABLE IF NOT EXISTS places (
                place_id TEXT PRIMARY KEY,
                source_name TEXT NOT NULL,
                source_identifier TEXT NOT NULL,
                name TEXT NOT NULL,
                state TEXT,
                city TEXT,
                district TEXT,
                latitude REAL,
                longitude REAL,
                category TEXT NOT NULL,
                active INTEGER NOT NULL CHECK(active IN (0, 1)),
                discoverable INTEGER NOT NULL CHECK(discoverable IN (0, 1)),
                payload_json TEXT NOT NULL,
                quality_json TEXT NOT NULL,
                UNIQUE(source_name, source_identifier),
                CHECK(latitude IS NULL OR (latitude >= -90 AND latitude <= 90)),
                CHECK(longitude IS NULL OR (longitude >= -180 AND longitude <= 180)),
                CHECK((latitude IS NULL) = (longitude IS NULL))
            );
            CREATE INDEX IF NOT EXISTS idx_places_city_category
                ON places(city, category, active, discoverable);
            CREATE INDEX IF NOT EXISTS idx_places_state_category
                ON places(state, category, active, discoverable);
            CREATE INDEX IF NOT EXISTS idx_places_coordinates
                ON places(latitude, longitude);
            CREATE INDEX IF NOT EXISTS idx_places_district_category
                ON places(district, category, active, discoverable);
            CREATE INDEX IF NOT EXISTS idx_places_source_status
                ON places(source_name, active, discoverable);
            CREATE INDEX IF NOT EXISTS idx_places_subcategory
                ON places(json_extract(payload_json, '$.subcategory'));
            CREATE INDEX IF NOT EXISTS idx_places_record_type
                ON places(json_extract(payload_json, '$.record_type'));
            CREATE TABLE IF NOT EXISTS place_search_tokens (
                place_id TEXT NOT NULL REFERENCES places(place_id) ON DELETE CASCADE,
                token TEXT NOT NULL,
                PRIMARY KEY (place_id, token)
            ) WITHOUT ROWID;
            CREATE INDEX IF NOT EXISTS idx_place_search_tokens_token
                ON place_search_tokens(token, place_id);
            """
        )
        if previous_version < 2:
            for row in connection.execute(
                "SELECT place_id, payload_json FROM places"
            ):
                _replace_search_tokens(
                    connection,
                    str(row["place_id"]),
                    PlaceRecord.model_validate_json(row["payload_json"]),
                )
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def _name_tokens(name: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", name.casefold(), flags=re.UNICODE))


_LOW_INFORMATION_NAMES = {
    "cave",
    "cave entrance",
    "entrance",
    "park",
    "place",
    "site",
    "unnamed",
    "unknown",
    "n/a",
    "na",
    "null",
}


def _is_low_information_name(value: object) -> int:
    text = " ".join(str(value or "").split()).strip()
    if not text:
        return 1
    normalized = re.sub(r"[^\w]+", " ", text, flags=re.UNICODE).strip().casefold()
    if normalized in _LOW_INFORMATION_NAMES:
        return 1
    if re.fullmatch(r"(?:cave|cave entrance|entrance)(?: \d+)?", normalized):
        return 1
    if not any(character.isalpha() for character in text):
        return 1
    if re.fullmatch(r"[\W_]*\d+[\W_]*", text, flags=re.UNICODE):
        return 1
    if re.match(r"^\s*#?\s*\d", text) and re.search(
        r"\b(?:main|cross|road|street|lane|block|plot|house|sector)\b",
        text,
        flags=re.IGNORECASE,
    ):
        return 1
    return 0


def _replace_search_tokens(
    connection: sqlite3.Connection,
    place_id: str,
    place: PlaceRecord,
) -> None:
    tokens = _name_tokens(place.name)
    for alternate_name in place.alternate_names:
        tokens.update(_name_tokens(alternate_name))
    connection.execute(
        "DELETE FROM place_search_tokens WHERE place_id = ?",
        (place_id,),
    )
    connection.executemany(
        "INSERT INTO place_search_tokens (place_id, token) VALUES (?, ?)",
        ((place_id, token) for token in sorted(tokens)),
    )


def _stored_id_for_source(
    connection: sqlite3.Connection,
    source_name: str,
    source_identifier: str,
) -> str | None:
    row = connection.execute(
        "SELECT place_id FROM places WHERE source_name = ? AND source_identifier = ?",
        (source_name, source_identifier),
    ).fetchone()
    return str(row["place_id"]) if row else None


def _upsert_with_connection(
    connection: sqlite3.Connection,
    place: PlaceRecord,
) -> PlaceRecord:
    existing_id = _stored_id_for_source(
        connection,
        place.provenance.source_name,
        place.provenance.source_identifier,
    )
    stored_place = (
        place.model_copy(update={"id": existing_id})
        if existing_id is not None
        else place
    )
    quality = assess_place_quality(stored_place)
    stored_place = stored_place.model_copy(update={"quality_flags": quality.flags})
    payload_json = stored_place.model_dump_json()
    quality_json = quality.model_dump_json()
    connection.execute(
        """
        INSERT INTO places (
            place_id, source_name, source_identifier, name, state, city, district,
            latitude, longitude, category, active, discoverable, payload_json, quality_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(source_name, source_identifier) DO UPDATE SET
            name = excluded.name,
            state = excluded.state,
            city = excluded.city,
            district = excluded.district,
            latitude = excluded.latitude,
            longitude = excluded.longitude,
            category = excluded.category,
            active = excluded.active,
            discoverable = excluded.discoverable,
            payload_json = excluded.payload_json,
            quality_json = excluded.quality_json
        """,
        (
            stored_place.id,
            stored_place.provenance.source_name,
            stored_place.provenance.source_identifier,
            stored_place.name,
            stored_place.state,
            stored_place.city,
            stored_place.district,
            stored_place.latitude,
            stored_place.longitude,
            stored_place.category.value,
            int(stored_place.active),
            int(stored_place.discoverable),
            payload_json,
            quality_json,
        ),
    )
    _replace_search_tokens(connection, stored_place.id, stored_place)
    return stored_place


def upsert_place(
    place: PlaceRecord,
    db_path: str | Path | None = None,
) -> PlaceRecord:
    initialize_place_store(db_path)
    with _connection(db_path) as connection:
        return _upsert_with_connection(connection, place)


def upsert_places(
    places: Iterable[PlaceRecord],
    db_path: str | Path | None = None,
) -> list[PlaceRecord]:
    records = list(places)
    initialize_place_store(db_path)
    with _connection(db_path) as connection:
        return [_upsert_with_connection(connection, place) for place in records]


def get_place_by_id(
    place_id: str,
    db_path: str | Path | None = None,
) -> PlaceRecord | None:
    initialize_place_store(db_path)
    with _connection(db_path) as connection:
        row = connection.execute(
            "SELECT payload_json FROM places WHERE place_id = ?",
            (place_id,),
        ).fetchone()
    return PlaceRecord.model_validate_json(row["payload_json"]) if row else None


def get_place_by_source_id(
    source_name: str,
    source_identifier: str,
    db_path: str | Path | None = None,
) -> PlaceRecord | None:
    initialize_place_store(db_path)
    with _connection(db_path) as connection:
        row = connection.execute(
            """
            SELECT payload_json FROM places
            WHERE source_name = ? AND source_identifier = ?
            """,
            (source_name, source_identifier),
        ).fetchone()
    return PlaceRecord.model_validate_json(row["payload_json"]) if row else None


def list_places(
    *,
    city: str | None = None,
    state: str | None = None,
    category: str | None = None,
    active_only: bool = True,
    discoverable_only: bool = False,
    limit: int = 100,
    offset: int = 0,
    db_path: str | Path | None = None,
) -> list[PlaceRecord]:
    if not 1 <= limit <= 1000:
        raise ValueError("limit must be between 1 and 1000.")
    if offset < 0:
        raise ValueError("offset must be nonnegative.")

    filters: list[str] = []
    values: list[object] = []
    if city is not None:
        filters.append("city = ? COLLATE NOCASE")
        values.append(city)
    if state is not None:
        filters.append("state = ? COLLATE NOCASE")
        values.append(state)
    if category is not None:
        filters.append("category = ?")
        values.append(category)
    if active_only:
        filters.append("active = 1")
    if discoverable_only:
        filters.append("discoverable = 1")
    where_clause = f"WHERE {' AND '.join(filters)}" if filters else ""
    initialize_place_store(db_path)
    with _connection(db_path) as connection:
        rows = connection.execute(
            f"""
            SELECT payload_json FROM places
            {where_clause}
            ORDER BY place_id
            LIMIT ? OFFSET ?
            """,
            (*values, limit, offset),
        ).fetchall()
    return [PlaceRecord.model_validate_json(row["payload_json"]) for row in rows]


def count_places(db_path: str | Path | None = None) -> int:
    initialize_place_store(db_path)
    with _connection(db_path) as connection:
        row = connection.execute("SELECT COUNT(*) AS count FROM places").fetchone()
    return int(row["count"])


def get_place_quality(
    place_id: str,
    db_path: str | Path | None = None,
) -> PlaceQualityReport | None:
    initialize_place_store(db_path)
    with _connection(db_path) as connection:
        row = connection.execute(
            "SELECT quality_json FROM places WHERE place_id = ?",
            (place_id,),
        ).fetchone()
    return PlaceQualityReport.model_validate_json(row["quality_json"]) if row else None


def _readonly_connection(db_path: str | Path | None) -> sqlite3.Connection | None:
    path = _database_path(db_path)
    if not path.is_file():
        return None
    connection = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    connection.create_function("is_low_information_name", 1, _is_low_information_name, deterministic=True)
    return connection


def _read_has_places(connection: sqlite3.Connection) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'places'"
    ).fetchone()
    return row is not None


def _prefix_range(token: str) -> tuple[str, str]:
    prefix = token.casefold()
    upper = list(prefix)
    while upper:
        codepoint = ord(upper[-1])
        if codepoint < 0x10FFFF:
            upper[-1] = chr(codepoint + 1)
            return prefix, "".join(upper)
        upper.pop()
    return prefix, prefix + "\U0010ffff"


def search_places(
    *,
    query: str | None = None,
    state: str | None = None,
    city: str | None = None,
    district: str | None = None,
    category: str | None = None,
    subcategory: str | None = None,
    record_type: str | None = None,
    source: str | None = None,
    include_low_quality: bool = False,
    active: bool = True,
    discoverable: bool = True,
    limit: int = 25,
    offset: int = 0,
    db_path: str | Path | None = None,
) -> tuple[int, list[PlaceRecord]]:
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100.")
    if offset < 0:
        raise ValueError("offset must be nonnegative.")
    query_tokens = _name_tokens(query.strip()) if query else set()
    if query and not query_tokens:
        raise ValueError("Search query must contain at least one letter or number.")
    if any(len(token) < 2 for token in query_tokens) and not include_low_quality:
        raise ValueError("Search terms must contain at least two letters or numbers.")

    filters: list[str] = []
    values: list[object] = []
    for column, value in (
        ("state", state),
        ("city", city),
        ("district", district),
        ("category", category),
        ("source_name", source),
    ):
        if value is not None:
            filters.append(f"p.{column} = ? COLLATE NOCASE")
            values.append(value)
    if subcategory is not None:
        filters.append("json_extract(p.payload_json, '$.subcategory') = ? COLLATE NOCASE")
        values.append(subcategory)
    if record_type is not None:
        filters.append("json_extract(p.payload_json, '$.record_type') = ?")
        values.append(record_type)
    filters.append("p.active = ?")
    values.append(int(active))
    filters.append("p.discoverable = ?")
    values.append(int(discoverable))
    if not include_low_quality:
        filters.append("is_low_information_name(p.name) = 0")
    for token in sorted(query_tokens):
        lower, upper = _prefix_range(token)
        filters.append(
            """(
            EXISTS (
                SELECT 1 FROM place_search_tokens AS search_token
                WHERE search_token.place_id = p.place_id
                  AND search_token.token >= ? AND search_token.token < ?
            )
            OR lower(coalesce(p.city, '')) LIKE '%' || ? || '%'
            OR lower(coalesce(p.state, '')) LIKE '%' || ? || '%'
            OR lower(coalesce(p.district, '')) LIKE '%' || ? || '%'
            )"""
        )
        values.extend((lower, upper, token.casefold(), token.casefold(), token.casefold()))
    where_clause = " AND ".join(filters)

    connection = _readonly_connection(db_path)
    if connection is None:
        return 0, []
    try:
        if not _read_has_places(connection):
            return 0, []
        token_table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'place_search_tokens'"
        ).fetchone()
        if query_tokens and token_table is None:
            raise sqlite3.OperationalError(
                "Place search index is not initialized; run the place repository migration."
            )
        total = int(
            connection.execute(
                f"SELECT COUNT(*) FROM places AS p WHERE {where_clause}",
                values,
            ).fetchone()[0]
        )
        order_values: list[object] = []
        if query:
            normalized_query = " ".join(str(query).casefold().split())
            order_clause = """
                CASE WHEN lower(trim(p.name)) = ? THEN 0
                     WHEN lower(trim(p.name)) LIKE ? || '%' THEN 1
                     WHEN lower(trim(p.name)) LIKE '%' || ? || '%' THEN 2
                     WHEN lower(coalesce(p.city, '')) LIKE '%' || ? || '%'
                       OR lower(coalesce(p.state, '')) LIKE '%' || ? || '%'
                       OR lower(coalesce(p.district, '')) LIKE '%' || ? || '%' THEN 3
                     ELSE 4 END,
                CASE WHEN (p.city IS NOT NULL AND trim(p.city) != '')
                           OR (p.state IS NOT NULL AND trim(p.state) != '') THEN 0 ELSE 1 END,
                p.name COLLATE NOCASE, p.place_id
            """
            order_values.extend((normalized_query, normalized_query, normalized_query, normalized_query, normalized_query, normalized_query))
        else:
            order_clause = """
                CASE WHEN (p.city IS NOT NULL AND trim(p.city) != '')
                           OR (p.state IS NOT NULL AND trim(p.state) != '')
                           OR (p.district IS NOT NULL AND trim(p.district) != '') THEN 0 ELSE 1 END,
                p.name COLLATE NOCASE, p.place_id
            """
        rows = connection.execute(
            f"""
            SELECT p.payload_json FROM places AS p
            WHERE {where_clause}
            ORDER BY {order_clause}
            LIMIT ? OFFSET ?
            """,
            (*values, *order_values, limit, offset),
        ).fetchall()
        return total, [PlaceRecord.model_validate_json(row["payload_json"]) for row in rows]
    finally:
        connection.close()


def nearby_places(
    *, latitude: float, longitude: float, radius_km: float = 5,
    category: str | None = None, limit: int = 25,
    db_path: str | Path | None = None,
) -> list[tuple[float, PlaceRecord]]:
    """Return source records within a bounded geographic radius."""
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("Coordinates are outside valid bounds.")
    if not 0 < radius_km <= 50 or not 1 <= limit <= 100:
        raise ValueError("radius_km must be between 0 and 50 and limit 1-100.")
    latitude_delta = radius_km / 111.0
    longitude_delta = radius_km / max(1.0, 111.0 * math.cos(math.radians(latitude)))
    filters = [
        "active = 1", "discoverable = 1", "latitude IS NOT NULL", "longitude IS NOT NULL",
        "latitude BETWEEN ? AND ?", "longitude BETWEEN ? AND ?",
    ]
    values: list[object] = [latitude - latitude_delta, latitude + latitude_delta,
                            longitude - longitude_delta, longitude + longitude_delta]
    if category is not None:
        filters.append("category = ?")
        values.append(category)
    connection = _readonly_connection(db_path)
    if connection is None:
        return []
    try:
        if not _read_has_places(connection):
            return []
        rows = connection.execute(
            f"SELECT payload_json FROM places WHERE {' AND '.join(filters)} LIMIT ?",
            (*values, max(limit * 5, 100)),
        ).fetchall()
    finally:
        connection.close()
    results: list[tuple[float, PlaceRecord]] = []
    for row in rows:
        place = PlaceRecord.model_validate_json(row["payload_json"])
        distance = 6371.0 * 2 * math.asin(math.sqrt(
            math.sin(math.radians(place.latitude - latitude) / 2) ** 2
            + math.cos(math.radians(latitude)) * math.cos(math.radians(place.latitude))
            * math.sin(math.radians(place.longitude - longitude) / 2) ** 2
        ))
        if distance <= radius_km:
            results.append((round(distance, 2), place))
    return sorted(results, key=lambda item: (item[0], item[1].name.casefold()))[:limit]


def get_place_by_id_readonly(
    place_id: str,
    db_path: str | Path | None = None,
) -> PlaceRecord | None:
    connection = _readonly_connection(db_path)
    if connection is None:
        return None
    try:
        if not _read_has_places(connection):
            return None
        row = connection.execute(
            "SELECT payload_json FROM places WHERE place_id = ?",
            (place_id,),
        ).fetchone()
        return PlaceRecord.model_validate_json(row["payload_json"]) if row else None
    finally:
        connection.close()


def list_destination_states(
    *,
    limit: int = 100,
    offset: int = 0,
    db_path: str | Path | None = None,
) -> tuple[int, list[tuple[str, int]]]:
    if not 1 <= limit <= 200:
        raise ValueError("limit must be between 1 and 200.")
    if offset < 0:
        raise ValueError("offset must be nonnegative.")
    connection = _readonly_connection(db_path)
    if connection is None:
        return 0, []
    try:
        if not _read_has_places(connection):
            return 0, []
        where = "WHERE active = 1 AND discoverable = 1 AND state IS NOT NULL AND trim(state) != ''"
        total = int(
            connection.execute(
                f"SELECT COUNT(DISTINCT state COLLATE NOCASE) FROM places {where}"
            ).fetchone()[0]
        )
        rows = connection.execute(
            f"""
            SELECT MIN(state) AS state, COUNT(*) AS place_count
            FROM places {where}
            GROUP BY state COLLATE NOCASE
            ORDER BY state COLLATE NOCASE
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ).fetchall()
        return total, [(str(row["state"]), int(row["place_count"])) for row in rows]
    finally:
        connection.close()


def list_destination_cities(
    *,
    state: str | None = None,
    query: str | None = None,
    limit: int = 100,
    offset: int = 0,
    db_path: str | Path | None = None,
) -> tuple[int, list[tuple[str, str | None, int]]]:
    if not 1 <= limit <= 200:
        raise ValueError("limit must be between 1 and 200.")
    if offset < 0:
        raise ValueError("offset must be nonnegative.")
    connection = _readonly_connection(db_path)
    if connection is None:
        return 0, []
    try:
        if not _read_has_places(connection):
            return 0, []
        filters = [
            "active = 1",
            "discoverable = 1",
            "city IS NOT NULL",
            "trim(city) != ''",
        ]
        values: list[object] = []
        if state is not None:
            filters.append("state = ? COLLATE NOCASE")
            values.append(state)
        if query is not None and query.strip():
            escaped_query = (
                query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            )
            filters.append("city LIKE ? COLLATE NOCASE ESCAPE '\\'")
            values.append(f"%{escaped_query}%")
        where = "WHERE " + " AND ".join(filters)
        total = int(
            connection.execute(
                f"""
                SELECT COUNT(*) FROM (
                    SELECT city COLLATE NOCASE, state COLLATE NOCASE
                    FROM places {where}
                    GROUP BY city COLLATE NOCASE, state COLLATE NOCASE
                )
                """,
                values,
            ).fetchone()[0]
        )
        rows = connection.execute(
            f"""
            SELECT MIN(city) AS city, MIN(state) AS state, COUNT(*) AS place_count
            FROM places {where}
            GROUP BY city COLLATE NOCASE, state COLLATE NOCASE
            ORDER BY state COLLATE NOCASE, city COLLATE NOCASE
            LIMIT ? OFFSET ?
            """,
            (*values, limit, offset),
        ).fetchall()
        return total, [
            (
                str(row["city"]),
                str(row["state"]) if row["state"] is not None else None,
                int(row["place_count"]),
            )
            for row in rows
        ]
    finally:
        connection.close()


def list_place_category_counts(
    *,
    active: bool = True,
    discoverable: bool = True,
    db_path: str | Path | None = None,
) -> dict[str, int]:
    connection = _readonly_connection(db_path)
    if connection is None:
        return {}
    try:
        if not _read_has_places(connection):
            return {}
        rows = connection.execute(
            """
            SELECT category, COUNT(*) AS place_count
            FROM places
            WHERE active = ? AND discoverable = ?
            GROUP BY category
            ORDER BY category
            """,
            (int(active), int(discoverable)),
        ).fetchall()
        return {str(row["category"]): int(row["place_count"]) for row in rows}
    finally:
        connection.close()


def get_place_quality_readonly(
    place_id: str,
    db_path: str | Path | None = None,
) -> PlaceQualityReport | None:
    connection = _readonly_connection(db_path)
    if connection is None:
        return None
    try:
        if not _read_has_places(connection):
            return None
        row = connection.execute(
            "SELECT quality_json FROM places WHERE place_id = ?",
            (place_id,),
        ).fetchone()
        return PlaceQualityReport.model_validate_json(row["quality_json"]) if row else None
    finally:
        connection.close()
