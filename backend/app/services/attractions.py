"""Static editorial seed catalogue; records are not externally verified."""

import re
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Literal


def _record(
    attraction_id: str,
    name: str,
    destination: str,
    category: str,
    interests: list[str],
    description: str,
    *,
    record_type: str = "place",
) -> dict[str, Any]:
    return {
        "id": attraction_id,
        "name": name,
        "destination": destination,
        "record_type": record_type,
        "category": category,
        "interests": interests,
        "description": description,
        "estimated_duration_minutes": None,
        "duration_status": "missing",
        "estimated_cost_per_person": None,
        "cost_status": "missing",
        "crowd_level": None,
        "suitable_time_of_day": None,
        "coordinates": None,
        "source": "TravelMind editorial seed",
        "source_url": None,
        "verification_status": "unverified_editorial",
        "last_verified": None,
    }


ATTRACTION_CATALOG: dict[str, list[dict[str, Any]]] = {
    "jaipur": [
        _record("jaipur-amber-fort", "Amber Fort", "Jaipur", "heritage", ["heritage", "history", "architecture"], "Fort and palace complex listed as a heritage-oriented visit."),
        _record("jaipur-city-palace", "City Palace", "Jaipur", "heritage", ["heritage", "history", "museum", "architecture"], "Palace complex suitable for heritage and museum interests."),
        _record("jaipur-jantar-mantar", "Jantar Mantar", "Jaipur", "museum", ["heritage", "history", "science", "museum"], "Historic observatory included as a heritage and science-interest stop."),
        _record("jaipur-hawa-mahal", "Hawa Mahal", "Jaipur", "architecture", ["heritage", "history", "architecture", "photography"], "Architectural landmark for a short city sightseeing stop."),
        _record("jaipur-nahargarh-fort", "Nahargarh Fort", "Jaipur", "viewpoint", ["heritage", "history", "nature", "photography"], "Fort and viewpoint option; travel time is not catalogued."),
        _record("jaipur-albert-hall", "Albert Hall Museum", "Jaipur", "museum", ["museum", "history", "culture", "art"], "Museum-oriented option for culture and collection interests."),
        _record("jaipur-bapu-bazaar", "Bapu Bazaar", "Jaipur", "market", ["shopping", "food", "culture"], "Market-oriented browse for shopping and local food interests."),
        _record("jaipur-old-city-food", "Old City Food Walk", "Jaipur", "food", ["food", "cafes", "culture"], "Editorial food-experience category; no specific operator or venue is asserted.", record_type="experience"),
    ],
    "delhi": [
        _record("delhi-red-fort", "Red Fort", "Delhi", "heritage", ["heritage", "history", "architecture"], "Historic fort included for heritage-focused city visits."),
        _record("delhi-humayun-tomb", "Humayun's Tomb", "Delhi", "heritage", ["heritage", "history", "architecture", "nature"], "Historic garden-tomb setting for heritage and outdoor interests."),
        _record("delhi-qutub-minar", "Qutub Minar", "Delhi", "heritage", ["heritage", "history", "architecture"], "Historic monument included as a heritage stop."),
        _record("delhi-national-museum", "National Museum", "Delhi", "museum", ["museum", "history", "culture", "art"], "Museum option for history and culture interests."),
        _record("delhi-india-gate", "India Gate", "Delhi", "landmark", ["history", "architecture", "photography", "nature"], "Public landmark and surrounding open-space option."),
        _record("delhi-chandni-chowk", "Chandni Chowk", "Delhi", "market", ["food", "shopping", "culture", "cafes"], "Market district option for food and shopping interests.", record_type="area"),
        _record("delhi-lodhi-garden", "Lodhi Garden", "Delhi", "park", ["nature", "relax", "photography"], "Garden and open-space option for nature and relaxed interests."),
        _record("delhi-dilli-haat", "Dilli Haat", "Delhi", "market", ["shopping", "food", "culture"], "Market-style option for food, crafts, and shopping interests."),
    ],
    "agra": [
        _record("agra-taj-mahal", "Taj Mahal", "Agra", "heritage", ["heritage", "history", "architecture", "photography"], "Mausoleum and heritage landmark included in the Agra seed set."),
        _record("agra-fort", "Agra Fort", "Agra", "heritage", ["heritage", "history", "architecture"], "Fort complex included for heritage-focused visits."),
        _record("agra-itimad-ud-daulah", "Itimad-ud-Daulah", "Agra", "heritage", ["heritage", "history", "architecture"], "Historic tomb included as an architectural heritage option."),
        _record("agra-mehtab-bagh", "Mehtab Bagh", "Agra", "garden", ["nature", "relax", "photography"], "Garden and viewpoint-oriented option."),
        _record("agra-akbar-tomb", "Akbar's Tomb", "Agra", "heritage", ["heritage", "history", "architecture"], "Historic tomb included for heritage interests."),
        _record("agra-sadar-bazaar", "Sadar Bazaar", "Agra", "market", ["shopping", "food", "culture"], "Market-oriented browse for shopping and food interests."),
        _record("agra-local-food", "Agra Local Food Trail", "Agra", "food", ["food", "cafes", "culture"], "Editorial food-experience category; no specific operator or venue is asserted.", record_type="experience"),
    ],
    "goa": [
        _record("goa-basilica-bom-jesus", "Basilica of Bom Jesus", "Goa", "heritage", ["heritage", "history", "architecture", "culture"], "Historic church included as a heritage and architecture option."),
        _record("goa-se-cathedral", "Sé Cathedral", "Goa", "heritage", ["heritage", "history", "architecture", "culture"], "Historic church included as a heritage-oriented visit."),
        _record("goa-fort-aguada", "Fort Aguada", "Goa", "heritage", ["heritage", "history", "architecture", "nature"], "Fort and coastal setting included as an outdoor heritage option."),
        _record("goa-colva-beach", "Colva Beach", "Goa", "beach", ["beach", "nature", "relax", "photography"], "Coastal open-space option; current conditions are not checked."),
        _record("goa-palolem-beach", "Palolem Beach", "Goa", "beach", ["beach", "nature", "relax", "photography"], "Coastal open-space option; current conditions are not checked."),
        _record("goa-panaji-quarter", "Fontainhas, Panaji", "Goa", "neighborhood", ["heritage", "culture", "architecture", "photography"], "Neighborhood walk option for architecture and culture interests.", record_type="area"),
        _record("goa-mapusa-market", "Mapusa Market", "Goa", "market", ["shopping", "food", "culture"], "Market option for local shopping and food interests."),
        _record("goa-local-food", "Goan Local Food Trail", "Goa", "food", ["food", "cafes", "culture"], "Editorial food-experience category; no specific operator or venue is asserted.", record_type="experience"),
    ],
    "manali": [
        _record("manali-hadimba-temple", "Hadimba Devi Temple", "Manali", "heritage", ["heritage", "culture", "architecture", "nature"], "Temple and wooded setting listed as a heritage and nature option."),
        _record("manali-vashisht", "Vashisht Village", "Manali", "neighborhood", ["culture", "heritage", "nature", "relax"], "Village-area exploration option; access and current services are not checked.", record_type="area"),
        _record("manali-solang-valley", "Solang Valley", "Manali", "outdoors", ["nature", "adventure", "photography"], "Outdoor valley option; activities and seasonal access are not verified."),
        _record("manali-old-manali", "Old Manali", "Manali", "neighborhood", ["cafes", "food", "culture", "relax"], "Neighborhood option for cafes and independent exploration.", record_type="area"),
        _record("manali-mall-road", "Mall Road", "Manali", "market", ["shopping", "food", "cafes", "culture"], "Town-centre browse option for food and shopping interests."),
        _record("manali-jogini-falls", "Jogini Falls", "Manali", "outdoors", ["nature", "adventure", "photography"], "Outdoor waterfall-area option; trail condition and duration are not verified."),
        _record("manali-naggar-castle", "Naggar Castle", "Manali", "heritage", ["heritage", "history", "architecture", "culture"], "Historic building option for heritage and architecture interests."),
    ],
    "udaipur": [
        _record("udaipur-city-palace", "City Palace", "Udaipur", "heritage", ["heritage", "history", "museum", "architecture"], "Palace complex included for heritage and museum interests."),
        _record("udaipur-jagdish-temple", "Jagdish Temple", "Udaipur", "heritage", ["heritage", "culture", "architecture"], "Temple included for culture and architecture interests."),
        _record("udaipur-saheliyon-ki-bari", "Saheliyon Ki Bari", "Udaipur", "garden", ["nature", "relax", "history"], "Garden option for relaxed outdoor exploration."),
        _record("udaipur-bagore-ki-haveli", "Bagore Ki Haveli", "Udaipur", "museum", ["heritage", "history", "culture", "museum"], "Haveli and cultural-collection option."),
        _record("udaipur-lake-pichola", "Lake Pichola Waterfront", "Udaipur", "waterfront", ["nature", "relax", "photography"], "Waterfront area option; boat operations are not included or verified.", record_type="area"),
        _record("udaipur-old-city-food", "Udaipur Old City Food Trail", "Udaipur", "food", ["food", "cafes", "culture"], "Editorial food-experience category; no specific operator or venue is asserted.", record_type="experience"),
    ],
    "varanasi": [
        _record("varanasi-dashashwamedh-ghat", "Dashashwamedh Ghat", "Varanasi", "waterfront", ["culture", "heritage", "photography"], "Ghat-area visit option; ceremony schedules are not verified."),
        _record("varanasi-assi-ghat", "Assi Ghat", "Varanasi", "waterfront", ["culture", "heritage", "relax"], "Riverfront area option; events and current conditions are not checked."),
        _record("varanasi-sarnath", "Sarnath", "Varanasi", "heritage", ["heritage", "history", "culture", "nature"], "Heritage and cultural-area option outside the central riverfront."),
        _record("varanasi-bharat-kala-bhavan", "Bharat Kala Bhavan", "Varanasi", "museum", ["museum", "history", "culture", "art"], "Museum option for art and cultural-history interests."),
        _record("varanasi-old-city-market", "Varanasi Old City Market", "Varanasi", "market", ["shopping", "food", "culture"], "Market-area browse for food and shopping interests.", record_type="area"),
        _record("varanasi-local-food", "Varanasi Local Food Trail", "Varanasi", "food", ["food", "cafes", "culture"], "Editorial food-experience category; no specific operator or venue is asserted.", record_type="experience"),
    ],
}

DESTINATION_ALIASES = {
    "jaipur": (),
    "delhi": ("new delhi",),
    "agra": (),
    "goa": (),
    "manali": (),
    "udaipur": (),
    "varanasi": ("banaras", "kashi"),
}

_PARTIAL_CONTEXT_WORDS = {
    "a", "an", "the", "trip", "travel", "to", "in", "for", "please", "plan",
    "planning", "visit", "visiting", "go", "going", "i", "want", "would",
    "like", "destination", "city", "vacation", "holiday", "tour", "around",
    "near", "at", "itinerary", "explore", "exploring", "show", "me", "of",
    "and", "or",
}


@dataclass(frozen=True)
class DestinationResolution:
    status: Literal["resolved", "ambiguous", "unsupported"]
    destination_key: str | None = None
    candidates: tuple[str, ...] = ()


def _normalize_destination(destination: str) -> str:
    normalized = re.sub(r"[\W_]+", " ", destination.casefold(), flags=re.UNICODE)
    return " ".join(normalized.split())


def _contains_phrase(tokens: list[str], phrase: str) -> list[int]:
    phrase_tokens = phrase.split()
    matched_positions: list[int] = []
    for start in range(len(tokens) - len(phrase_tokens) + 1):
        if tokens[start:start + len(phrase_tokens)] == phrase_tokens:
            matched_positions.extend(range(start, start + len(phrase_tokens)))
    return matched_positions


def resolve_destination(destination: str) -> DestinationResolution:
    """Resolve canonical names and explicit aliases before safe contextual matches."""
    normalized = _normalize_destination(destination or "")
    if not normalized:
        return DestinationResolution(status="unsupported")

    canonical_keys = set(ATTRACTION_CATALOG)
    if normalized in canonical_keys:
        return DestinationResolution(
            status="resolved",
            destination_key=normalized,
        )

    exact_alias_matches = sorted(
        key
        for key, aliases in DESTINATION_ALIASES.items()
        if normalized in {_normalize_destination(alias) for alias in aliases}
    )
    if len(exact_alias_matches) == 1:
        return DestinationResolution(
            status="resolved",
            destination_key=exact_alias_matches[0],
        )
    if exact_alias_matches:
        return DestinationResolution(
            status="ambiguous",
            candidates=tuple(exact_alias_matches),
        )

    tokens = normalized.split()
    matched_positions: set[int] = set()
    partial_matches: set[str] = set()
    for key in sorted(canonical_keys):
        phrases = (key, *DESTINATION_ALIASES.get(key, ()))
        key_positions: set[int] = set()
        for phrase in phrases:
            key_positions.update(_contains_phrase(tokens, _normalize_destination(phrase)))
        if key_positions:
            partial_matches.add(key)
            matched_positions.update(key_positions)

    unmatched_words = {
        token for index, token in enumerate(tokens) if index not in matched_positions
    }
    if not partial_matches or not unmatched_words.issubset(_PARTIAL_CONTEXT_WORDS):
        return DestinationResolution(status="unsupported")
    if len(partial_matches) > 1:
        return DestinationResolution(
            status="ambiguous",
            candidates=tuple(sorted(partial_matches)),
        )
    return DestinationResolution(
        status="resolved",
        destination_key=next(iter(partial_matches)),
    )


def resolve_destination_key(destination: str) -> str | None:
    """Compatibility helper returning a key only for unambiguous resolution."""
    resolution = resolve_destination(destination)
    return resolution.destination_key if resolution.status == "resolved" else None


def get_attractions(destination: str) -> list[dict[str, Any]]:
    key = resolve_destination_key(destination)
    return deepcopy(ATTRACTION_CATALOG.get(key, []))
