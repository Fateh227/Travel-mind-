import { useEffect, useMemo, useRef, useState } from "react";
import { apiRequest } from "./api.js";
import { destinationImage } from "./content/imageManifest.js";
import "./ExplorePlaces.css";

const PAGE_SIZE = 20;
const PLANNING_DESTINATIONS = new Set([
  "jaipur", "delhi", "new delhi", "agra", "goa", "manali", "udaipur",
  "varanasi", "banaras", "kashi",
]);

const categoryLabels = {
  hotel: "Hotels & stays",
  religious_temple: "Religious places",
  historic_monument: "Historic monuments",
  fort_palace: "Forts & palaces",
  museum: "Museums",
  nature: "Nature",
  mountain_hill: "Mountains & hills",
  beach_coastal: "Beaches & coast",
  lake_waterfall: "Lakes & waterfalls",
  park_garden: "Parks & gardens",
  wildlife_national_park: "Wildlife & national parks",
  viewpoint: "Viewpoints",
  trekking_adventure: "Trekking & adventure",
  market_shopping: "Markets & shopping",
  restaurant: "Restaurants",
  cafe: "Cafes",
  experience_activity: "Experiences & activities",
  other_tourism: "Other tourism",
};

const categoryChips = [
  ["All Places", ""],
  ["Attractions", "other_tourism"],
  ["Nature", "nature"],
  ["Heritage", "historic_monument"],
  ["Food", "restaurant"],
  ["Hotels & Stays", "hotel"],
];

const exploreDestinations = ["Jaipur", "Delhi", "Agra", "Goa", "Manali", "Udaipur", "Varanasi"];

function formatCategory(category) {
  return categoryLabels[category] || category.replaceAll("_", " ");
}

function sourceFreshness(source) {
  const timestamp = source?.source_updated_at || source?.imported_at;
  if (!timestamp) return "Source update date unavailable";
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) return "Source update date unavailable";
  const label = date.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
  return source.source_updated_at ? `Source updated ${label}` : `Imported ${label} · source date unavailable`;
}

function planningDestination(city) {
  return PLANNING_DESTINATIONS.has(String(city || "").trim().toLowerCase());
}

function PlaceCard({ place, onOpen, onPlan }) {
  const coordinates =
    place.latitude != null && place.longitude != null
      ? `${place.latitude.toFixed(5)}, ${place.longitude.toFixed(5)}`
      : null;
  const mapUrl = coordinates
    ? `https://www.openstreetmap.org/?mlat=${place.latitude}&mlon=${place.longitude}#map=16/${place.latitude}/${place.longitude}`
    : null;

  return (
    <article className="explore-place-card">
      <div className="explore-place-card-top">
        <span className="explore-category">
          {formatCategory(place.category)}
          {place.subcategory && <span> · {place.subcategory.replaceAll("_", " ")}</span>}
        </span>
        {place.quality_completeness < 0.4 && (
          <span className="explore-data-note" title="This measures optional record fields, not factual accuracy.">
            Limited record fields
          </span>
        )}
      </div>
      <h3>{place.name}</h3>
      {place.alternate_names.length > 0 && (
        <p className="explore-alternate-names">
          Also listed as {place.alternate_names.slice(0, 3).join(", ")}
        </p>
      )}
      <p className="explore-place-location">
        {[place.city, place.district, place.state].filter(Boolean).join(", ") ||
          "Location details unavailable"}
      </p>
      {coordinates && (
        <a className="explore-map-link" href={mapUrl} target="_blank" rel="noopener noreferrer">
          View on Map <span aria-label={`Coordinates ${coordinates}`}>↗</span>
        </a>
      )}
      <div className="explore-place-card-footer">
        <div className="explore-place-source-meta">
          {place.source.attribution && <small>{place.source.attribution}</small>}
          <small>{sourceFreshness(place.source)}</small>
        </div>
        <div className="explore-place-actions">
          <button type="button" onClick={() => onOpen(place.id)}>Details</button>
          {place.city && planningDestination(place.city) ? (
            <button type="button" onClick={() => onPlan?.(place.city)}>Plan this destination</button>
          ) : (
            <small className="explore-only-label">Explore only</small>
          )}
        </div>
      </div>
    </article>
  );
}

function DestinationShortcut({ name, onSelect }) {
  const image = destinationImage(name);
  return (
    <button className="explore-destination-shortcut" type="button" onClick={() => onSelect(name)}>
      {image?.image ? <img src={image.image} alt="" loading="lazy" /> : <span className="explore-shortcut-fallback" aria-hidden="true" />}
      <span><strong>{name}</strong><small>Explore source records</small></span>
    </button>
  );
}

function PlaceDetailDialog({ placeId, onClose }) {
  const nearbyRequest = useRef(null);
  const dialog = useRef(null);
  const [place, setPlace] = useState(null);
  const [nearby, setNearby] = useState(null);
  const [nearbyCategory, setNearbyCategory] = useState("");
  const [nearbyLoading, setNearbyLoading] = useState(false);
  const [nearbyError, setNearbyError] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    function handleKeyDown(event) {
      if (event.key === "Escape") onClose();
      if (event.key === "Tab") {
        const controls = dialog.current.querySelectorAll('button:not(:disabled), a[href]');
        const first = controls[0], last = controls[controls.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    }

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

  useEffect(() => {
    const controller = new AbortController();

    apiRequest(`/api/places/${encodeURIComponent(placeId)}`, {
      signal: controller.signal,
    })
      .then(setPlace)
      .catch((requestError) => {
        if (!controller.signal.aborted && requestError?.name !== "AbortError") {
          setError(requestError.message || "Place details could not be loaded.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });

    return () => controller.abort();
  }, [placeId]);

  async function loadNearby(category) {
    if (place?.latitude == null || place?.longitude == null) return;
    nearbyRequest.current?.abort();
    const controller = new AbortController();
    nearbyRequest.current = controller;
    setNearby(null);
    setNearbyCategory(category);
    setNearbyLoading(true);
    setNearbyError("");
    try {
      const params = new URLSearchParams({
        latitude: String(place.latitude), longitude: String(place.longitude),
        radius_km: "5", limit: "12",
      });
      if (category) params.set("category", category);
      const result = await apiRequest(`/api/places/nearby?${params}`, { signal: controller.signal });
      if (!controller.signal.aborted) setNearby(result);
    } catch (requestError) {
      if (!controller.signal.aborted) setNearbyError(requestError.message || "Nearby records could not be loaded.");
    } finally {
      if (!controller.signal.aborted) setNearbyLoading(false);
    }
  }

  useEffect(() => () => nearbyRequest.current?.abort(), []);

  return (
    <div className="explore-dialog-backdrop" onMouseDown={onClose}>
      <section
        className="explore-dialog"
        ref={dialog}
        role="dialog"
        aria-modal="true"
        aria-labelledby="explore-detail-title"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <button className="explore-dialog-close" type="button" onClick={onClose} aria-label="Close place details" autoFocus>
          ×
        </button>
        <h2 id="explore-detail-title">{place?.name || "Place details"}</h2>
        {loading && <p role="status">Loading place details…</p>}
        {error && <p className="explore-error" role="alert">{error}</p>}
        {place && (
          <>
            <span className="explore-category">{formatCategory(place.category)}</span>
            <p className="explore-place-location">
              {[place.city, place.district, place.state].filter(Boolean).join(", ") ||
                "Location details unavailable"}
            </p>
            {place.alternate_names.length > 0 && (
              <p>Also listed as {place.alternate_names.join(", ")}</p>
            )}
            {place.description && <p>{place.description}</p>}
            {place.opening_hours && <p>Source-listed hours: {place.opening_hours}</p>}
            {place.website && <p><a href={place.website} target="_blank" rel="noopener noreferrer">Open Website ↗</a></p>}
            {place.contact_phone && <p>Source-listed contact: {place.contact_phone}</p>}
            <dl className="explore-detail-metadata">
              <div>
                <dt>Record-field coverage</dt>
                <dd>{Math.round(place.quality_completeness * 100)}% of optional fields present</dd>
              </div>
              {place.license && (
                <div>
                  <dt>Data license</dt>
                  <dd>{place.license}</dd>
                </div>
              )}
              {place.source.attribution && (
                <div>
                  <dt>Attribution</dt>
                  <dd>{place.source.attribution}</dd>
                </div>
              )}
              <div>
                <dt>Source updated</dt>
                <dd>{place.source.source_updated_at
                  ? new Date(place.source.source_updated_at).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" })
                  : `Date not supplied · imported ${new Date(place.source.imported_at).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" })}`}</dd>
              </div>
              {place.source.source_url && (
                <div>
                  <dt>Source record</dt>
                  <dd><a href={place.source.source_url} target="_blank" rel="noopener noreferrer">View Source Record ↗</a></dd>
                </div>
              )}
              {place.source_identifier && (
                <div>
                  <dt>Source identifier</dt>
                  <dd>{place.source_identifier}</dd>
                </div>
              )}
            </dl>
            {place.latitude != null && place.longitude != null && (
              <div className="explore-nearby">
                <h3>Nearby source records</h3>
                <p className="explore-nearby-note">Names and coordinates come from imported OpenStreetMap data. Prices, ratings and availability are not provided.</p>
                <div className="explore-nearby-actions">
                  <button type="button" onClick={() => loadNearby("hotel")}>Hotels</button>
                  <button type="button" onClick={() => loadNearby("restaurant")}>Restaurants</button>
                  <button type="button" onClick={() => loadNearby("cafe")}>Cafes</button>
                </div>
                {nearbyLoading && <p role="status">Loading nearby records…</p>}
                {nearbyError && <p className="explore-error" role="alert">{nearbyError}</p>}
                {!nearbyLoading && nearby && nearby.items.length === 0 && (
                  <p>
                    {nearbyCategoryLabel(nearbyCategory)
                      ? `No imported ${nearbyCategoryLabel(nearbyCategory)} records are available within 5 km.`
                      : "No imported records are available within 5 km."}
                  </p>
                )}
                {nearby?.items?.length > 0 && <ul className="explore-nearby-list">
                  {nearby.items.map((item) => <li key={item.id}><strong>{item.name}</strong><span>{formatCategory(item.category)} · {item.distance_km} km</span></li>)}
                </ul>}
              </div>
            )}
          </>
        )}
      </section>
    </div>
  );
}

function nearbyCategoryLabel(category) {
  return category === "hotel" ? "hotel" : category === "restaurant" ? "restaurant" : category === "cafe" ? "café" : "";
}

function ExplorePlaces({ query, onQueryChange, onPlanDestination, popularPlaces }) {
  const [stateFilter, setStateFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [includeLowQuality, setIncludeLowQuality] = useState(false);
  const [categories, setCategories] = useState([]);
  const [states, setStates] = useState([]);
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [loadingFilters, setLoadingFilters] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filterError, setFilterError] = useState("");
  const [completedSearch, setCompletedSearch] = useState(null);
  const searchKey = JSON.stringify([query, stateFilter, categoryFilter, includeLowQuality, offset]);
  const searching = loading || completedSearch !== searchKey;
  const [selectedPlaceId, setSelectedPlaceId] = useState(null);
  const detailsTrigger = useRef(null);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      apiRequest("/api/places/categories", { signal: controller.signal }),
      apiRequest("/api/places/destinations/states?limit=200", {
        signal: controller.signal,
      }),
    ])
      .then(([categoryResponse, stateResponse]) => {
        setCategories(categoryResponse.items || []);
        setStates(stateResponse.items || []);
        setFilterError("");
      })
      .catch((requestError) => {
        if (!controller.signal.aborted && requestError?.name !== "AbortError") {
          setFilterError(requestError.message || "Discovery filters could not be loaded.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingFilters(false);
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const timerId = setTimeout(async () => {
      const trimmedQuery = query.trim();
      if (trimmedQuery.length === 1 && !includeLowQuality) {
        setItems([]);
        setTotal(0);
        setLoading(false);
        setCompletedSearch(searchKey);
        setError("");
        return;
      }

      setLoading(true);
      setError("");
      const params = new URLSearchParams({
        limit: String(PAGE_SIZE),
        offset: String(offset),
      });
      if (trimmedQuery) params.set("query", trimmedQuery);
      if (stateFilter) params.set("state", stateFilter);
      if (categoryFilter) params.set("category", categoryFilter);
      if (includeLowQuality) params.set("includeLowQuality", "true");

      try {
        const response = await apiRequest(`/api/places?${params}`, {
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        setItems(response.items || []);
        setTotal(response.total || 0);
      } catch (requestError) {
        if (!controller.signal.aborted && requestError?.name !== "AbortError") {
          setError(requestError.message || "Places could not be loaded.");
          setItems([]);
          setTotal(0);
        }
      } finally {
        if (!controller.signal.aborted) {
          setCompletedSearch(searchKey);
          setLoading(false);
        }
      }
    }, 250);
    return () => {
      clearTimeout(timerId);
      controller.abort();
    };
  }, [query, stateFilter, categoryFilter, includeLowQuality, offset, searchKey]);

  const hasImportedRecords = useMemo(
    () => categories.some((category) => category.count > 0),
    [categories],
  );
  const hasShortSearch = query.trim().length === 1 && !includeLowQuality;

  function updateFilter(setter, value) {
    setter(value);
    setOffset(0);
  }

  function changePage(nextOffset) {
    setLoading(true);
    setOffset(nextOffset);
  }

  function resetFilters() {
    onQueryChange("");
    setStateFilter("");
    setCategoryFilter("");
    setIncludeLowQuality(false);
    setOffset(0);
  }

  return (
    <section className="explore-section" id="explore">
      <div className="explore-heading">
        <div>
          <span className="section-label">REAL PLACE DATA</span>
          <h2>Explore India</h2>
          <p>Discover attractions, nature spots, heritage sites, and stays across India.</p>
        </div>
        <span className="explore-results-count" aria-live="polite">
            {searching
              ? "Searching…"
              : hasShortSearch
                ? "Search needs 2+ characters"
                : `${total.toLocaleString("en-IN")} ${total === 1 ? "place" : "places"}`}
        </span>
      </div>
      {categoryFilter === "hotel" && (
        <p className="explore-data-note explore-hotel-note">
          Hotel records are searchable nationwide. Some source records have coordinates but no city label, so use a name, state, or place detail map to find them.
        </p>
      )}

      <form className="explore-filters" onSubmit={(event) => event.preventDefault()}>
        <label className="explore-search-field">
          <span>Search places</span>
          <input
            type="search"
            aria-label="Search place name"
            placeholder="Search places, cities, or attractions…"
            value={query}
            onChange={(event) => updateFilter(onQueryChange, event.target.value)}
          />
          {query && <button type="button" className="explore-clear-search" onClick={() => updateFilter(onQueryChange, "")}>Clear</button>}
        </label>
        <label>
          <span>State</span>
          <select
            aria-label="Filter by state"
            value={stateFilter}
            onChange={(event) => updateFilter(setStateFilter, event.target.value)}
            disabled={loadingFilters || states.length === 0}
          >
            <option value="">All available states</option>
            {states.map((state) => (
              <option value={state.name} key={state.name}>{state.name}</option>
            ))}
          </select>
        </label>
        <label>
          <span>Category</span>
          <select
            aria-label="Filter by category"
            value={categoryFilter}
            onChange={(event) => updateFilter(setCategoryFilter, event.target.value)}
          >
            <option value="">All categories</option>
            {categories
              .filter((category) => category.count > 0)
              .map((category) => (
                <option value={category.category} key={category.category}>
                  {formatCategory(category.category)} ({category.count.toLocaleString("en-IN")})
                </option>
              ))}
          </select>
        </label>
        <label className="explore-quality-toggle"><span>Result quality</span><span><input type="checkbox" checked={includeLowQuality} onChange={(event) => updateFilter(setIncludeLowQuality, event.target.checked)} /> Include low-information source records</span></label>
        <button type="button" className="explore-reset-button" onClick={resetFilters}>Reset filters</button>
      </form>

      <div className="explore-chip-row" aria-label="Explore categories">
        {categoryChips.filter(([, value]) => !value || categories.some((item) => item.category === value && item.count > 0)).map(([label, value]) => (
          <button className={categoryFilter === value ? "active" : ""} type="button" key={label} onClick={() => updateFilter(setCategoryFilter, value)}>{label}</button>
        ))}
      </div>
      <div className="explore-destination-shortcuts" aria-label="Supported destination shortcuts">
        <span className="explore-shortcuts-label">Seven planner destinations</span>
        <div>{exploreDestinations.map((name) => <DestinationShortcut key={name} name={name} onSelect={(value) => { updateFilter(onQueryChange, value); }} />)}</div>
      </div>

      {filterError && <p className="explore-error" role="alert">{filterError}</p>}
      {!searching && error && <p className="explore-error" role="alert">{error}</p>}
      {searching && <p className="explore-loading" role="status">Loading place records…</p>}
      {!searching && hasShortSearch && (
        <p className="explore-loading" role="status">Enter at least two characters to search place names.</p>
      )}

      {!searching && !error && !hasShortSearch && items.length === 0 && (
        <div className="explore-empty" role="status">
          <span aria-hidden="true">⌕</span>
          <h3>{hasImportedRecords ? "No matching places found" : "Place data is not available yet"}</h3>
          <p>
            {hasImportedRecords
              ? "Try a place name or clear the state filter. Many source records have coordinates but no state label."
              : "No imported place records are available. Explore will not substitute the separate trip-planning catalogue."}
          </p>
        </div>
      )}

      {!searching && items.length > 0 && (
        <>
          <section className="explore-place-grid" aria-label="Place search results">
            {items.map((place) => (
              <PlaceCard key={place.id} place={place} onOpen={(id) => {
                detailsTrigger.current = document.activeElement;
                setSelectedPlaceId(id);
              }} onPlan={onPlanDestination} />
            ))}
          </section>
          <nav className="explore-pagination" aria-label="Search result pages">
            <span>
              Showing {offset + 1}–{Math.min(offset + items.length, total)} of {total.toLocaleString("en-IN")}
            </span>
            <div>
              <button
                type="button"
                onClick={() => changePage(Math.max(0, offset - PAGE_SIZE))}
                disabled={offset === 0 || loading}
              >
                Previous
              </button>
              <button
                type="button"
                onClick={() => changePage(offset + PAGE_SIZE)}
                disabled={offset + items.length >= total || loading}
              >
                Next
              </button>
            </div>
          </nav>
        </>
      )}

      {popularPlaces}

      <p className="explore-attribution">
        OpenStreetMap data © OpenStreetMap contributors · ODbL. Community data may be incomplete or out of date.
      </p>

      {selectedPlaceId && (
        <PlaceDetailDialog
          placeId={selectedPlaceId}
          onClose={() => {
            setSelectedPlaceId(null);
            detailsTrigger.current?.focus();
          }}
        />
      )}
    </section>
  );
}

export default ExplorePlaces;
