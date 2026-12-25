import { useCallback, useEffect, useRef, useState } from "react";
import "./App.css";
import { apiRequest } from "./api.js";
import ExplorePlaces from "./ExplorePlaces.jsx";
import TripIntelligence from "./TripIntelligence.jsx";
import TripComparison from "./TripComparison.jsx";
import PriceCompare from "./PriceCompare.jsx";
import ReadyTrip from "./ReadyTrip.jsx";
import { IMAGE_MANIFEST, attractionImage } from "./content/imageManifest.js";
import { restaurantPicksForDay } from "./content/restaurantPicks.js";
import { formatApproximateMoney, formatExactMoney } from "./formatters.js";

const SUPPORTED_DESTINATIONS = [
  { name: "Jaipur", state: "Rajasthan", supported: true },
  { name: "Delhi", state: "Delhi", supported: true },
  { name: "Agra", state: "Uttar Pradesh", supported: true },
  { name: "Goa", state: "Goa", supported: true },
  { name: "Manali", state: "Himachal Pradesh", supported: true },
  { name: "Udaipur", state: "Rajasthan", supported: true },
  { name: "Varanasi", state: "Uttar Pradesh", supported: true },
];
const SAVED_TRIPS_KEY = "travelmind:saved-trips:v1";

function setHashRoute(page) {
  if (window.location.hash !== `#/${page}`) window.location.hash = `/${page}`;
}

function readSavedTrips() {
  try {
    const saved = JSON.parse(window.localStorage.getItem(SAVED_TRIPS_KEY) || "[]");
    return Array.isArray(saved) ? saved.filter((item) => item?.id && item?.plan?.trip) : [];
  } catch {
    return [];
  }
}

const SUGGESTED_ACTIVITY_WINDOWS = [
  "Morning · suggested window",
  "Afternoon · suggested window",
  "Evening · suggested window",
];

const DEMO_CAB_RATE_CARDS = [
  { name: "Compact", lowBase: 50, highBase: 90, lowPerKm: 15, highPerKm: 24 },
  { name: "Sedan", lowBase: 70, highBase: 120, lowPerKm: 19, highPerKm: 30 },
  { name: "SUV / XL", lowBase: 100, highBase: 160, lowPerKm: 25, highPerKm: 40 },
];

function groupedActivities(attractions) {
  return (attractions || []).map((attraction, index) => ({
    attraction,
    window: SUGGESTED_ACTIVITY_WINDOWS[index] || "Flexible · suggested window",
  }));
}

function sourceDateLabel(timestamp) {
  if (!timestamp) return "source date not supplied";
  const date = new Date(timestamp);
  return Number.isNaN(date.getTime()) ? "source date not supplied" : `source updated ${date.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}`;
}

function HotelRecommendations({ tripPlan }) {
  const [result, setResult] = useState(null);
  const state = result?.plan === tripPlan ? result : { loading: true };

  useEffect(() => {
    if (!tripPlan?.trip) return undefined;
    const controller = new AbortController();
    const firstLocatedAttraction = tripPlan.itinerary
      ?.flatMap((day) => day.attractions || [])
      .find((attraction) => Array.isArray(attraction.coordinates) && attraction.coordinates.length === 2);
    const params = new URLSearchParams({
      destination: tripPlan.trip.destination,
      checkIn: tripPlan.trip.startDate,
      checkOut: tripPlan.trip.endDate,
      travellers: String(tripPlan.trip.travellers),
      accommodation_tier: tripPlan.trip.accommodationPreference,
      limit: "8",
    });
    if (tripPlan.accommodationGuidance?.totalAllocation) {
      params.set("accommodationBudgetAllowance", String(tripPlan.accommodationGuidance.totalAllocation));
    }
    if (firstLocatedAttraction) {
      params.set("latitude", String(firstLocatedAttraction.coordinates[0]));
      params.set("longitude", String(firstLocatedAttraction.coordinates[1]));
    }
    apiRequest(`/api/places/hotels/recommendations?${params}`, { signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted) setResult({ plan: tripPlan, data, error: "" });
      })
      .catch((error) => {
        if (!controller.signal.aborted && error?.name !== "AbortError") {
          setResult({ plan: tripPlan, data: null, error: error.message || "Hotel recommendations could not be loaded." });
        }
      });
    return () => controller.abort();
  }, [tripPlan]);

  return (
    <section className="hotel-recommendations" aria-labelledby="hotel-recommendations-title">
      <div className="hotel-recommendations-heading">
        <div>
          <span className="section-label">SOURCE-BACKED STAYS</span>
          <h3 id="hotel-recommendations-title">Recommended Places to Stay</h3>
          <p>Recommendations use source records only. The accommodation allowance above is illustrative and is not attached to a named hotel.</p>
        </div>
        <span className="manual-badge">OSM RECORDS ONLY</span>
      </div>
      {state.loading && <p className="hotel-recommendation-status" role="status">Checking source-backed hotel records…</p>}
      {!state.loading && state.error && <p className="hotel-recommendation-status error" role="alert">{state.error}</p>}
      {!state.loading && !state.error && state.data?.items?.length === 0 && (
        <div className="hotel-recommendation-empty">
          <strong>No source-backed hotel records are available for {tripPlan.trip.destination}.</strong>
          <p>{state.data.emptyMessage}</p>
          <p>TravelMind does not provide hotel prices, ratings, or availability. Browse source-listed stays in Explore places.</p>
        </div>
      )}
      {!state.loading && !state.error && state.data?.items?.length > 0 && (
        <div className="hotel-recommendation-grid">
          {state.data.items.map((hotel) => (
            <article className="hotel-recommendation-card" key={hotel.id}>
              <span className="explore-category">{hotel.city || tripPlan.trip.destination}</span>
              <h4>{hotel.name}</h4>
              {hotel.accommodationType && <p className="hotel-type">Source category: {hotel.accommodationType.replaceAll("_", " ")}</p>}
              {hotel.address && <p>{hotel.address}</p>}
              {hotel.amenities.length > 0 && <p>Source-listed details: {hotel.amenities.join(" · ")}</p>}
              <ul>{hotel.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>
              <p className="hotel-price-status">Price: unavailable · Availability: unavailable</p>
              <div className="hotel-links">
                {hotel.website && <a href={hotel.website} target="_blank" rel="noopener noreferrer">Open Website ↗</a>}
                {hotel.latitude != null && hotel.longitude != null && <a href={`https://www.openstreetmap.org/?mlat=${hotel.latitude}&mlon=${hotel.longitude}#map=16/${hotel.latitude}/${hotel.longitude}`} target="_blank" rel="noopener noreferrer">View on Map ↗</a>}
                {hotel.contactPhone && <a href={`tel:${hotel.contactPhone}`}>Source-listed phone</a>}
              </div>
              <small>{hotel.attribution || hotel.source} · No hotel price or booking link supplied</small>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

function CityCombobox({ id, name, label, value, onChange, onSelect, destination = false, error }) {
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [requestError, setRequestError] = useState("");
  const [cities, setCities] = useState([]);
  const [activeIndex, setActiveIndex] = useState(-1);

  useEffect(() => {
    if (!open) return undefined;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      setLoading(true);
      setRequestError("");
      try {
        const params = new URLSearchParams({ limit: "12", offset: "0" });
        if (value.trim()) params.set("query", value.trim());
        const response = await apiRequest(`/api/places/destinations/cities?${params}`, {
          signal: controller.signal,
        });
        if (!controller.signal.aborted) {
          setCities((response.items || []).map((item) => ({
            name: item.name,
            state: item.state,
            supported: false,
          })));
        }
      } catch (requestErrorValue) {
        if (!controller.signal.aborted && requestErrorValue?.name !== "AbortError") {
          setRequestError(requestErrorValue.message || "City suggestions are unavailable.");
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }, 180);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [open, value]);

  const typed = value.trim().toLowerCase();
  const supported = destination
    ? SUPPORTED_DESTINATIONS.filter((city) => !typed || city.name.toLowerCase().includes(typed))
    : [];
  const options = [...supported, ...cities.filter((city) => !supported.some(
    (supportedCity) => supportedCity.name.toLowerCase() === city.name.toLowerCase(),
  ))];

  function choose(option) {
    onChange(option.name);
    onSelect(option);
    setOpen(false);
    setActiveIndex(-1);
  }

  function handleKeyDown(event) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setOpen(true);
      setActiveIndex((current) => Math.min(current + 1, options.length - 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((current) => Math.max(current - 1, 0));
    } else if (event.key === "Enter" && open && options[activeIndex]) {
      event.preventDefault();
      choose(options[activeIndex]);
    } else if (event.key === "Escape") {
      setOpen(false);
      setActiveIndex(-1);
    }
  }

  return (
    <div className="city-combobox">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        name={name}
        value={value}
        placeholder={destination ? "Search a supported destination" : "Search an Indian city"}
        autoComplete="off"
        required
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={open}
        aria-controls={`${id}-suggestions`}
        aria-activedescendant={activeIndex >= 0 ? `${id}-option-${activeIndex}` : undefined}
        aria-invalid={Boolean(error)}
        aria-describedby={error ? `${id}-error` : undefined}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 120)}
        onKeyDown={handleKeyDown}
        onChange={(event) => {
          onChange(event.target.value);
          onSelect(null);
          setOpen(true);
        }}
      />
      {error && <small id={`${id}-error`} className="field-error">{error}</small>}
      {open && (
        <div className="city-suggestion-panel" id={`${id}-suggestions`} role="listbox">
          {loading && <p className="city-suggestion-status">Loading city suggestions…</p>}
          {!loading && requestError && <p className="city-suggestion-status field-error">{requestError}</p>}
          {!loading && !requestError && options.length === 0 && (
            <p className="city-suggestion-status">No source-backed cities match this search.</p>
          )}
          {options.map((option, index) => (
            <button
              type="button"
              role="option"
              aria-selected={index === activeIndex}
              id={`${id}-option-${index}`}
              className={index === activeIndex ? "city-suggestion active" : "city-suggestion"}
              key={`${option.name}-${option.state || ""}`}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => choose(option)}
            >
              <span>{option.name}</span>
              <small>{option.state || "India"} · {destination ? (option.supported ? "Trip planning supported" : "Explore only") : "Starting city"}</small>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

const destinations = [
  { ...IMAGE_MANIFEST.destinations.goa, tag: "BEACH ESCAPE" },
  { ...IMAGE_MANIFEST.destinations.manali, tag: "MOUNTAIN RETREAT" },
];

function ManifestImage({ src, alt, className, fallbackClassName = "destination-fallback" }) {
  const [failed, setFailed] = useState(false);
  if (!src || failed) return <div className={fallbackClassName} aria-label={alt} role="img" />;
  return <img className={className} src={src} alt={alt} loading="lazy" onError={() => setFailed(true)} />;
}

function HomeDestinations({ onExplore, onPlan }) {
  return (
    <section className="popular-destinations" id="home-destinations" aria-labelledby="home-destinations-title">
      <div className="section-heading">
        <div>
          <span className="section-label">FIND YOUR KIND OF INDIA</span>
          <h2 id="home-destinations-title">Seven places. A thousand ways to travel.</h2>
          <p>Start with a destination, explore real places, and shape a trip around the way you like to travel.</p>
        </div>
        <a className="home-section-link" href="#/explore" onClick={(event) => { event.preventDefault(); onExplore(); }}>Explore places <span>↗</span></a>
      </div>
      <div className="popular-destination-grid">
        {Object.values(IMAGE_MANIFEST.destinations).map((place) => (
          <article className={`popular-destination-card${place.verified ? " has-photo" : " fallback-photo"}`} key={place.name}>
            <ManifestImage src={place.image} alt={place.alt} />
            <div className="popular-destination-overlay">
              <span>{place.verified ? "SOURCE-ATTRIBUTED IMAGE" : "DESIGNED FALLBACK"}</span>
              <h3>{place.name}</h3>
              <p>{place.description}</p>
              <button type="button" onClick={() => onPlan(place.name)}>Plan a trip <span>↗</span></button>
            </div>
            <small className="popular-image-credit">{place.attribution}{place.sourceUrl && <> · <a href={place.sourceUrl} target="_blank" rel="noreferrer">source</a></>}</small>
          </article>
        ))}
      </div>
    </section>
  );
}

function HomeHowItWorks({ onExplore, onPlan }) {
  return (
    <section className="home-how-section" aria-labelledby="home-how-title">
      <div className="section-heading">
        <div>
          <span className="section-label">A CLEARER WAY TO PLAN</span>
          <h2 id="home-how-title">From “where next?” to a trip outline.</h2>
          <p>Keep the big decisions in one place, then use the details when you’re ready.</p>
        </div>
      </div>
      <div className="home-how-grid">
        <article className="home-how-card">
          <span className="home-how-number">01</span><span className="home-how-icon" aria-hidden="true">⌕</span>
          <h3>Find places worth seeing</h3><p>Search source-backed attractions, nature spots, heritage places, and stays.</p>
          <button type="button" onClick={onExplore}>Explore places <span>↗</span></button>
        </article>
        <article className="home-how-card home-how-featured">
          <span className="home-how-number">02</span><span className="home-how-icon" aria-hidden="true">✦</span>
          <h3>Make the trip yours</h3><p>Choose a supported destination, dates, group size, and travel preferences.</p>
          <button type="button" onClick={() => onPlan()}>Start planning <span>↗</span></button>
        </article>
        <article className="home-how-card">
          <span className="home-how-number">03</span><span className="home-how-icon" aria-hidden="true">↗</span>
          <h3>Review the outline</h3><p>See suggested activities and an estimated trip cost, with assumptions made clear.</p>
          <span className="home-how-note">Estimates are not live prices.</span>
        </article>
      </div>
    </section>
  );
}

function ReadyTripsPromotion({ onOpen }) {
  const image = IMAGE_MANIFEST.destinations.udaipur;
  return (
    <section className="ready-trips-promotion" aria-labelledby="ready-trips-promotion-title">
      <div className="ready-trips-promotion-copy">
        <span className="section-label">ALREADY AT YOUR DESTINATION?</span>
        <h2 id="ready-trips-promotion-title">Skip the complicated planning.</h2>
        <p>Explore ready-made two-day and three-day sightseeing guides for 25 destinations across India. Pick a place, choose your pace and start exploring.</p>
        <button type="button" onClick={onOpen}>Explore Ready Trips <span aria-hidden="true">→</span></button>
      </div>
      <div className="ready-trips-promotion-image">
        <ManifestImage src={image.image} alt={image.alt} className="ready-trips-promotion-photo" fallbackClassName="ready-trips-promotion-photo ready-trips-promotion-fallback" />
        <span>UDAIPUR · READY-TO-FOLLOW GUIDE</span>
      </div>
    </section>
  );
}

function DayRouteEstimate({ attractions }) {
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const stops = (attractions || []).filter((item) => Array.isArray(item.coordinates) && item.coordinates.length === 2);
  const routeLink = (() => {
    if (stops.length < 2) return "";
    const route = stops.map((item) => `${item.coordinates[0]},${item.coordinates[1]}`).join(";");
    return `https://www.openstreetmap.org/directions?engine=fossgis_osrm_car&route=${encodeURIComponent(route)}`;
  })();

  async function estimateRoute() {
    if (stops.length < 2) return;
    setLoading(true);
    setError("");
    setResult(null);
    const coordinates = stops.map((item) => `${item.coordinates[1]},${item.coordinates[0]}`).join(";");
    try {
      const response = await fetch(`https://router.project-osrm.org/route/v1/driving/${coordinates}?overview=false&alternatives=false&steps=false`);
      if (!response.ok) throw new Error("The route service is temporarily unavailable.");
      const data = await response.json();
      if (data.code !== "Ok" || !data.routes?.[0]) throw new Error("A route could not be found for these stops.");
      setResult({ distanceKm: data.routes[0].distance / 1000, durationMinutes: data.routes[0].duration / 60 });
    } catch (requestError) {
      setError(requestError.message || "A route estimate could not be loaded.");
    } finally {
      setLoading(false);
    }
  }

  if (stops.length < 2) return <p className="day-route-unavailable">Route estimate needs coordinates for at least two stops.</p>;
  return (
    <div className="day-route-summary">
      <div>
        {result ? <strong>Driving estimate · {result.distanceKm.toFixed(1)} km · {Math.round(result.durationMinutes)} min</strong> : <span>Mapped stops: {stops.length}</span>}
        {error && <small role="status">{error}</small>}
        <small>OSRM estimate; excludes traffic, parking, and time spent at stops.</small>
      </div>
      <div className="day-route-actions">
        <button type="button" onClick={estimateRoute} disabled={loading}>{loading ? "Estimating…" : result ? "Refresh estimate" : "Estimate drive"}</button>
        <a href={routeLink} target="_blank" rel="noopener noreferrer">Map route ↗</a>
      </div>
      {result && <div className="day-cab-estimates">
        <strong>Illustrative cab fare for one vehicle</strong>
        <div>{DEMO_CAB_RATE_CARDS.map((vehicle) => {
          const lowFare = vehicle.lowBase + result.distanceKm * vehicle.lowPerKm;
          const highFare = vehicle.highBase + result.distanceKm * vehicle.highPerKm;
          return <span key={vehicle.name}><b>{vehicle.name}</b> {formatApproximateMoney(lowFare)}–{formatApproximateMoney(highFare)}</span>;
        })}</div>
        <small>Demo rate bands per mapped route; excludes return-to-hotel travel, waiting, tolls, traffic, and surge. Not a cab-company quote.</small>
      </div>}
    </div>
  );
}

function DailyRestaurantSuggestions({ destination, dayNumber }) {
  const picks = restaurantPicksForDay(destination, dayNumber);
  if (!picks.length) return null;
  return (
    <section className="day-restaurant-picks" aria-label={`Restaurant suggestions for day ${dayNumber}`}>
      <div className="day-restaurant-heading"><div><span className="section-label">LOCAL FOOD IDEAS</span><h4>Restaurant picks · Day {dayNumber}</h4></div><small>Curated guide list · checked Dec 2026</small></div>
      <div className="day-restaurant-grid">
        {picks.map((place) => {
          const mapUrl = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${place.name}, ${destination}`)}`;
          return <article key={place.id}>
            <strong>{place.name}</strong>
            <span>{place.cuisine}</span>
            <small>{place.area}</small>
            <div><a href={mapUrl} target="_blank" rel="noopener noreferrer">Find on map ↗</a><a href={place.sourceUrl} target="_blank" rel="noopener noreferrer">Guide source ↗</a></div>
          </article>;
        })}
      </div>
      <p>Different suggestions are rotated across trip days. Opening times and current ratings aren’t live-checked; confirm before you go.</p>
    </section>
  );
}

function AddStopSearch({ destination, onAdd }) {
  const [query, setQuery] = useState("");
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function search(event) {
    event.preventDefault();
    if (query.trim().length < 2) return;
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams({ city: destination, query: query.trim(), limit: "8" });
      const response = await apiRequest(`/api/places?${params}`);
      setItems(response.items || []);
      if (!(response.items || []).length) setError("No imported places matched. Try a shorter name.");
    } catch (requestError) {
      setError(requestError.message || "Places could not be searched.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <details className="day-add-stop">
      <summary>Add a stop from Explore data</summary>
      <form onSubmit={search}>
        <input aria-label="Search for a place to add" value={query} onChange={(event) => setQuery(event.target.value)} placeholder={`Search ${destination} places`} />
        <button type="submit" disabled={loading || query.trim().length < 2}>{loading ? "Searching…" : "Search"}</button>
      </form>
      {error && <p role="status">{error}</p>}
      {items.length > 0 && <ul>{items.map((place) => (
        <li key={place.id}><span>{place.name} · {place.category.replaceAll("_", " ")}</span><button type="button" onClick={() => { onAdd(place); setItems([]); setQuery(""); }}>Add</button></li>
      ))}</ul>}
    </details>
  );
}

function CloudTripAccess({ plan, onOpen }) {
  const [token, setToken] = useState(() => window.sessionStorage.getItem("travelmind.session") || "");
  const [accountLoadedToken, setAccountLoadedToken] = useState("");
  const [account, setAccount] = useState(null);
  const [items, setItems] = useState([]);
  const [activeTripId, setActiveTripId] = useState("");
  const [members, setMembers] = useState([]);
  const [membersForTrip, setMembersForTrip] = useState("");
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [loginIdentifier, setLoginIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [inviteUsername, setInviteUsername] = useState("");
  const [inviteRole, setInviteRole] = useState("editor");
  const [registerMode, setRegisterMode] = useState(false);
  const [loading, setLoading] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const selectedTrip = items.find((item) => item.id === activeTripId);
  const busy = loading || Boolean(token && accountLoadedToken !== token);

  const authorized = useCallback(async (path, options = {}, currentToken = token) => {
    return apiRequest(path, {
      ...options,
      headers: { ...(options.headers || {}), Authorization: `Bearer ${currentToken}` },
    });
  }, [token]);

  async function refresh(currentToken = token) {
    if (!currentToken) return;
    const response = await authorized("/api/shared-trips", {}, currentToken);
    setItems(response.items || []);
  }

  useEffect(() => {
    if (!token) return undefined;
    let active = true;
    Promise.all([authorized("/api/accounts/me"), authorized("/api/shared-trips")])
      .then(([me, trips]) => {
        if (!active) return;
        setAccount(me);
        setItems(trips.items || []);
        setError("");
      })
      .catch((requestError) => {
        if (!active) return;
        setError(requestError.message || "Account data could not be loaded.");
        if (requestError.status === 401) {
          window.sessionStorage.removeItem("travelmind.session");
          setToken("");
          setAccount(null);
          setItems([]);
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
          setAccountLoadedToken(token);
        }
      });
    return () => { active = false; };
  }, [token, authorized]);

  useEffect(() => {
    if (!token || !activeTripId || selectedTrip?.role !== "owner") {
      return undefined;
    }
    let active = true;
    authorized(`/api/shared-trips/${encodeURIComponent(activeTripId)}/members`)
      .then((response) => {
        if (active) {
          setMembers(response.items || []);
          setMembersForTrip(activeTripId);
        }
      })
      .catch(() => { if (active) setMembers([]); });
    return () => { active = false; };
  }, [token, activeTripId, selectedTrip?.role, authorized]);

  async function signIn(event) {
    event.preventDefault();
    setLoading(true);
    setError("");
    try {
      const path = registerMode ? "/api/accounts/register" : "/api/accounts/login";
      const credentials = registerMode ? { username, email, password } : { email: loginIdentifier, password };
      const result = await apiRequest(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(credentials) });
      window.sessionStorage.setItem("travelmind.session", result.token);
      setAccount(result.user);
      setToken(result.token);
      setPassword("");
      setNotice(registerMode ? "Account created. You can now save trips and invite registered users." : "Signed in.");
    } catch (requestError) {
      setError(requestError.message || "Account access failed.");
    } finally {
      setLoading(false);
    }
  }

  async function saveToCloud() {
    if (!plan?.trip) return;
    setLoading(true);
    setError("");
    try {
      const saved = await authorized("/api/shared-trips", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ plan }) });
      setActiveTripId(saved.id);
      setNotice("Trip saved to your account. Invite an existing username to collaborate.");
      await refresh();
    } catch (requestError) {
      setError(requestError.message || "Trip could not be saved.");
    } finally {
      setLoading(false);
    }
  }

  async function saveCloudChanges() {
    if (!activeTripId || !plan) return;
    setLoading(true);
    setError("");
    try {
      await authorized(`/api/shared-trips/${encodeURIComponent(activeTripId)}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ plan, expectedUpdatedAt: selectedTrip.updatedAt }) });
      setNotice("Shared trip updated for collaborators.");
      await refresh();
    } catch (requestError) {
      setError(requestError.message || "Shared trip could not be updated.");
    } finally {
      setLoading(false);
    }
  }

  async function invite(event) {
    event.preventDefault();
    if (!activeTripId || !inviteUsername.trim()) return;
    setLoading(true);
    setError("");
    try {
      await authorized(`/api/shared-trips/${encodeURIComponent(activeTripId)}/members`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username: inviteUsername.trim(), role: inviteRole }) });
      setNotice(`Invitation created for ${inviteUsername.trim()}. They must sign in and accept it.`);
      setInviteUsername("");
      const response = await authorized(`/api/shared-trips/${encodeURIComponent(activeTripId)}/members`);
      setMembers(response.items || []);
    } catch (requestError) {
      setError(requestError.message || "Invite could not be created.");
    } finally {
      setLoading(false);
    }
  }

  async function acceptInvite(item) {
    setLoading(true);
    try {
      await authorized(`/api/shared-trips/${encodeURIComponent(item.id)}/accept`, { method: "POST" });
      await refresh();
      setNotice(`You now have ${item.role} access to ${item.title}.`);
    } catch (requestError) {
      setError(requestError.message || "Invitation could not be accepted.");
    } finally {
      setLoading(false);
    }
  }

  async function revoke(usernameToRemove) {
    try {
      await authorized(`/api/shared-trips/${encodeURIComponent(activeTripId)}/members/${encodeURIComponent(usernameToRemove)}`, { method: "DELETE" });
      const response = await authorized(`/api/shared-trips/${encodeURIComponent(activeTripId)}/members`);
      setMembers(response.items || []);
      setNotice(`Access removed for ${usernameToRemove}.`);
    } catch (requestError) {
      setError(requestError.message || "Access could not be removed.");
    }
  }

  async function logout() {
    try { await authorized("/api/accounts/session", { method: "DELETE" }); } catch { /* Clear the local session even if the API is offline. */ }
    window.sessionStorage.removeItem("travelmind.session");
    setToken(""); setAccount(null); setItems([]); setActiveTripId(""); setMembers([]);
    setNotice("Signed out.");
  }

  return (
    <details className="cloud-trip-panel">
      <summary>{account ? account.username : "Sign in"}<span>{account ? "Account & shared trips" : ""}</span></summary>
      <div className="cloud-trip-panel-content">
        {!account ? (
          <form className="cloud-account-form" onSubmit={signIn}>
            <p>{registerMode ? "Create an account with your email and a password of at least 12 characters. Invitees need an account before you can add them." : "Sign in with your email and password. Existing accounts can still use their username."}</p>
            {registerMode ? <>
              <label>EMAIL<input autoComplete="email" type="email" value={email} onChange={(event) => setEmail(event.target.value)} required maxLength={254} /></label>
              <label>USERNAME FOR TRIP INVITES<input autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)} required minLength={3} maxLength={24} /></label>
            </> : <label>EMAIL OR EXISTING USERNAME<input autoComplete="username" value={loginIdentifier} onChange={(event) => setLoginIdentifier(event.target.value)} required maxLength={254} /></label>}
            <label>PASSWORD<input autoComplete={registerMode ? "new-password" : "current-password"} type="password" value={password} onChange={(event) => setPassword(event.target.value)} required minLength={registerMode ? 12 : 1} maxLength={128} /></label>
            {error && <p className="cloud-message error" role="alert">{error}</p>}
            <button type="submit" disabled={busy}>{busy ? "Please wait…" : registerMode ? "Create account" : "Sign in"}</button>
            <button type="button" className="cloud-link-button" onClick={() => { setRegisterMode((current) => !current); setError(""); }}>{registerMode ? "Already have an account? Sign in" : "Create an account"}</button>
          </form>
        ) : (
          <>
            <div className="cloud-account-heading"><span>Signed in as <strong>{account.username}</strong></span><button type="button" onClick={logout}>Sign out</button></div>
            {plan?.trip && <div className="cloud-save-actions"><button type="button" onClick={saveToCloud} disabled={busy}>Save this trip to your account</button>{selectedTrip && selectedTrip.role !== "viewer" && <button type="button" onClick={saveCloudChanges} disabled={busy}>Sync current edits</button>}</div>}
            <h4>Your trips and invitations</h4>
            {busy && <p role="status">Loading account trips…</p>}
            {items.length === 0 && !busy && <p>No account trips yet. Save a generated itinerary to start.</p>}
            <ul className="cloud-trip-list">{items.map((item) => (
              <li key={item.id}>
                <div><strong>{item.title}</strong><small>{item.role} · {item.status === "pending" ? "invitation pending" : `updated ${new Date(item.updatedAt).toLocaleDateString("en-IN")}`}</small></div>
                {item.status === "pending" ? <button type="button" onClick={() => acceptInvite(item)} disabled={busy}>Accept</button> : <><button type="button" onClick={() => { setActiveTripId(item.id); onOpen(item.plan, item); }}>Open</button>{item.role === "owner" && <button type="button" onClick={() => setActiveTripId(item.id)}>Manage</button>}</>}
              </li>
            ))}</ul>
            {selectedTrip?.role === "owner" && (
              <div className="cloud-member-manager">
                <h4>Invite to {selectedTrip.title}</h4>
                <form onSubmit={invite}>
                  <input aria-label="Invite username" value={inviteUsername} onChange={(event) => setInviteUsername(event.target.value)} placeholder="Their registered username" required />
                  <select aria-label="Invitation role" value={inviteRole} onChange={(event) => setInviteRole(event.target.value)}><option value="editor">Can edit</option><option value="viewer">Can view</option></select>
                  <button type="submit" disabled={busy}>Invite</button>
                </form>
                {membersForTrip === activeTripId && <ul>{members.map((member) => <li key={member.username}><span>{member.username} · {member.role} · {member.status}</span><button type="button" onClick={() => revoke(member.username)}>Remove access</button></li>)}</ul>}
              </div>
            )}
            {selectedTrip?.role === "viewer" && <p className="cloud-message">You have view-only access. Ask the trip owner for edit access if needed.</p>}
          </>
        )}
        {notice && <p className="cloud-message" role="status">{notice}</p>}
      </div>
    </details>
  );
}

function changedDayNumbers(before, after) {
  const count = Math.max(before?.itinerary?.length || 0, after?.itinerary?.length || 0);
  return new Set(Array.from({ length: count }, (_, index) => {
    const oldNames = (before?.itinerary?.[index]?.attractions || []).map((item) => item.name).join("|");
    const newNames = (after?.itinerary?.[index]?.attractions || []).map((item) => item.name).join("|");
    return oldNames !== newNames ? index + 1 : null;
  }).filter(Boolean));
}

function TripUpdateSummary({ before, after, changed }) {
  const count = (plan) => (plan?.itinerary || []).reduce((total, day) => total + (day.attractions || []).length, 0);
  const oldEstimate = before?.budgetSummary?.estimatedTotal ?? before?.summary?.totalBudget;
  const newEstimate = after?.budgetSummary?.estimatedTotal ?? after?.summary?.totalBudget;
  const estimateDelta = Number.isFinite(Number(oldEstimate)) && Number.isFinite(Number(newEstimate)) ? Number(oldEstimate) - Number(newEstimate) : null;
  const days = [...changedDayNumbers(before, after)].map((day) => `Day ${day}`);
  return (
    <section className={`trip-update-summary${changed ? " is-changed" : ""}`} aria-live="polite">
      <div><span className="section-label">ASSISTANT RESULT</span><h3>{changed ? "Trip updated" : "Current itinerary retained"}</h3><p>{changed ? "The planner recalculated this trip from the accepted request." : "This response kept your existing dates, itinerary and budget."}</p></div>
      <div className="trip-update-metrics"><span><strong>{formatApproximateMoney(oldEstimate)}</strong><small>Previous estimate</small></span><span><strong>{formatApproximateMoney(newEstimate)}</strong><small>Updated estimate</small></span><span><strong>{estimateDelta == null || estimateDelta <= 0 ? "None" : formatApproximateMoney(estimateDelta)}</strong><small>{estimateDelta > 0 ? "Estimated savings" : "Estimated change"}</small></span><span><strong>{count(before)} → {count(after)}</strong><small>Attractions</small></span><span><strong>{before?.trip?.travelPace || "—"} → {after?.trip?.travelPace || "—"}</strong><small>Travel pace</small></span></div>
      <p className="trip-update-days">Changed itinerary days: {days.length ? days.join(", ") : "none confirmed"}. Costs are estimates, not confirmed prices.</p>
    </section>
  );
}

const POPULAR_PLACES = {
  Jaipur: [["Amber Fort", "A major Jaipur fort and palace complex for heritage-focused planning."], ["Hawa Mahal", "A recognizable Pink City landmark and photography interest."], ["City Palace", "A palace complex represented in the editorial Jaipur catalogue."]],
  Delhi: [["India Gate", "A public landmark and open-space option."], ["Qutub Minar", "A historic monument in the editorial Delhi catalogue."], ["Humayun's Tomb", "A garden-tomb setting for heritage interests."]],
  Agra: [["Taj Mahal", "A heritage landmark represented in the editorial Agra catalogue."], ["Agra Fort", "A fort complex for history and architecture interests."], ["Mehtab Bagh", "A garden and viewpoint-oriented option."]],
  Goa: [["Baga Beach", "A recognizable coastal area for beach and photography interests."], ["Fort Aguada", "A coastal fort represented in the editorial Goa catalogue."], ["Basilica of Bom Jesus", "A historic church for heritage and architecture interests."]],
  Manali: [["Hadimba Temple", "A temple and wooded setting in the editorial Manali catalogue."], ["Solang Valley", "An outdoor valley option; activities and access are not verified."], ["Old Manali", "A neighborhood option for cafes and independent exploration."]],
  Udaipur: [["City Palace", "A palace complex represented in the editorial Udaipur catalogue."], ["Lake Pichola", "A waterfront area; boat operations are not included or verified."], ["Jagdish Temple", "A temple option for culture and architecture interests."]],
  Varanasi: [["Dashashwamedh Ghat", "A ghat-area visit; ceremony schedules are not verified."], ["Assi Ghat", "A riverfront area in the editorial Varanasi catalogue."], ["Sarnath", "A heritage and cultural-area option outside the central riverfront."]],
};

function PopularPlaces({ onInclude }) {
  return (
    <section className="popular-places" aria-labelledby="popular-places-title">
      <div className="section-heading">
        <div><span className="section-label">START WITH A PLACE</span><h2 id="popular-places-title">Popular places to visit</h2><p>Choose a candidate attraction to prefill the existing planner. Hours, prices and availability are not inferred.</p></div>
      </div>
      <div className="popular-place-destinations">
        {Object.entries(POPULAR_PLACES).map(([destinationName, places]) => (
          <details key={destinationName}>
            <summary>{destinationName}<span>3 suggestions</span></summary>
            <div className="popular-place-list">
              {places.map(([name, description]) => {
                const visual = attractionImage(name, destinationName);
                return (
                  <article className="popular-place-card" key={name}>
                    <ManifestImage src={visual?.image} alt={visual?.alt || name} className="popular-place-image" fallbackClassName="popular-place-fallback" />
                    <div><h3>{name}</h3><p>{description}</p>{visual?.sourceUrl && <small className="popular-place-credit">{visual.attribution} · <a href={visual.sourceUrl} target="_blank" rel="noreferrer">source</a></small>}<button type="button" onClick={() => onInclude(destinationName, name)}>Include in my trip</button></div>
                  </article>
                );
              })}
            </div>
          </details>
        ))}
      </div>
    </section>
  );
}

function App() {
  const [origin, setOrigin] = useState("");
  const [originSelection, setOriginSelection] = useState(null);
  const [destination, setDestination] = useState("");
  const [destinationSelection, setDestinationSelection] = useState(null);
  const [formErrors, setFormErrors] = useState({});
  const [exploreQuery, setExploreQuery] = useState("");
  const [homeQuery, setHomeQuery] = useState("");
  const [excludedAttractions, setExcludedAttractions] = useState("");
  const assistantRequest = useRef(null);
  const [menuOpen, setMenuOpen] = useState(false);

  const [tripStatus, setTripStatus] = useState("");
  const [backendNotice, setBackendNotice] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [tripPlan, setTripPlan] = useState(null);
  const [savedTrips, setSavedTrips] = useState(readSavedTrips);
  const [savedTripNotice, setSavedTripNotice] = useState("");
  const [originalTripPlan, setOriginalTripPlan] = useState(null);
  const [assistantQuestion, setAssistantQuestion] = useState("");
  const [assistantAnswer, setAssistantAnswer] = useState("");
  const [assistantBusy, setAssistantBusy] = useState(false);
  const [assistantHistory, setAssistantHistory] = useState([]);
  const [assistantChanges, setAssistantChanges] = useState({ applied: [], rejected: [] });
  const [aiAvailable, setAiAvailable] = useState(null);
  const [assistantMode, setAssistantMode] = useState(null);
  const [assistantSuggestions, setAssistantSuggestions] = useState([]);
  const [assistantUpdateSummary, setAssistantUpdateSummary] = useState(null);
  const [mustVisitAttractions, setMustVisitAttractions] = useState("");
  const [activePage, setActivePage] = useState(() => {
    const page = window.location.hash.replace(/^#\/?/, "");
    const rootPage = page.split("/")[0];
    return ["plan", "explore", "compare", "ready"].includes(rootPage) ? rootPage : "home";
  });

  useEffect(() => {
    function syncPageFromHash() {
      const page = window.location.hash.replace(/^#\/?/, "");
      const rootPage = page.split("/")[0];
      setActivePage(["plan", "explore", "compare", "ready"].includes(rootPage) ? rootPage : "home");
      window.scrollTo({ top: 0, behavior: "instant" });
    }
    window.addEventListener("hashchange", syncPageFromHash);
    return () => window.removeEventListener("hashchange", syncPageFromHash);
  }, []);

  useEffect(() => {
    let isActive = true;

    async function checkBackendHealth() {
      try {
        const result = await apiRequest("/health");
        if (isActive) setAiAvailable(Boolean(result?.aiAvailable));
        if (isActive && result?.status !== "healthy") {
          setBackendNotice("Backend status is unclear. The planner may be unavailable.");
        }
      } catch {
        if (isActive) {
          setBackendNotice(
            "TravelMind backend is unavailable. Start the API server to use the trip planner."
          );
        }
      }
    }

    checkBackendHealth();

    return () => {
      isActive = false;
    };
  }, []);

  function navigateTo(page) {
    const rootPage = page.split("/")[0];
    setActivePage(rootPage);
    setMenuOpen(false);
    setHashRoute(page);
    window.scrollTo({ top: 0, behavior: "instant" });
  }

  function saveCurrentTrip() {
    if (!tripPlan?.trip) return;
    const savedTrip = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      savedAt: new Date().toISOString(),
      plan: tripPlan,
    };
    const nextTrips = [savedTrip, ...savedTrips.filter((item) => item.plan?.trip?.destination !== tripPlan.trip.destination || item.plan?.trip?.startDate !== tripPlan.trip.startDate)].slice(0, 5);
    try {
      window.localStorage.setItem(SAVED_TRIPS_KEY, JSON.stringify(nextTrips));
      setSavedTrips(nextTrips);
      setSavedTripNotice(`${tripPlan.trip.destination} trip saved on this device.`);
    } catch {
      setSavedTripNotice("This trip could not be saved in browser storage.");
    }
  }

  function reopenSavedTrip(savedTrip) {
    setTripPlan(savedTrip.plan);
    setOriginalTripPlan(savedTrip.plan);
    setAssistantUpdateSummary(null);
    setTripStatus(`Reopened your saved trip to ${savedTrip.plan.trip.destination}.`);
    navigateTo("plan");
  }

  async function shareTripSummary() {
    if (!tripPlan?.trip) return;
    const summary = [
      `${tripPlan.trip.origin} → ${tripPlan.trip.destination}`,
      `${tripPlan.trip.startDate} to ${tripPlan.trip.endDate} · ${tripPlan.summary.travellers} travellers`,
      `Approximate group estimate: ${formatApproximateMoney(tripPlan.summary.totalBudget)}`,
      tripPlan.suggestedBudget?.range ? `Planning range: ${formatApproximateMoney(tripPlan.suggestedBudget.range.low)}–${formatApproximateMoney(tripPlan.suggestedBudget.range.high)}` : "",
      "Planned with TravelMind. Costs are estimates, not live prices.",
    ].filter(Boolean).join("\n");
    try {
      if (navigator.share) {
        await navigator.share({ title: "My TravelMind trip", text: summary });
        setSavedTripNotice("Trip summary shared.");
      } else if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(summary);
        setSavedTripNotice("Trip summary copied to your clipboard.");
      } else {
        setSavedTripNotice("Sharing is unavailable in this browser.");
      }
    } catch (error) {
      if (error?.name !== "AbortError") setSavedTripNotice("The trip summary could not be shared.");
    }
  }

  function exploreDestination(name) {
    handleDestinationChange(name);
    navigateTo("plan");
  }

  function handleSearch(event) {
    event.preventDefault();
    setExploreQuery(homeQuery.trim());
    navigateTo("explore");
  }

  function openExplore(event) {
    event.preventDefault();
    navigateTo("explore");
  }

  function updateDayStops(dayNumber, change) {
    setTripPlan((current) => {
      if (!current) return current;
      const itinerary = current.itinerary.map((day) => {
        if (day.day !== dayNumber) return day;
        const attractions = change([...(day.attractions || [])]);
        return { ...day, attractions, activities: attractions.map((item) => item.name) };
      });
      return { ...current, itinerary, manuallyEdited: true };
    });
  }

  function moveDayStop(dayNumber, index, direction) {
    updateDayStops(dayNumber, (stops) => {
      const target = index + direction;
      if (target < 0 || target >= stops.length) return stops;
      [stops[index], stops[target]] = [stops[target], stops[index]];
      return stops;
    });
  }

  function removeDayStop(dayNumber, attractionId) {
    updateDayStops(dayNumber, (stops) => stops.filter((item) => item.id !== attractionId));
  }

  function addDayStop(dayNumber, place) {
    const attraction = {
      id: place.id,
      name: place.name,
      category: place.category,
      description: place.description || null,
      estimatedDurationMinutes: place.visit_duration_minutes || null,
      durationStatus: place.visit_duration_minutes ? "source_supplied" : "missing",
      estimatedCostPerPerson: place.estimated_cost ?? null,
      costStatus: place.estimated_cost == null ? "missing" : "source_supplied",
      interests: [],
      selectionReasons: ["Added by you from source-backed Explore records."],
      source: place.source?.source_name || "OpenStreetMap",
      sourceUrl: place.source?.source_url || null,
      verificationStatus: "source_record",
      lastVerified: place.source?.source_updated_at || null,
      crowdLevel: null,
      suitableTimeOfDay: null,
      coordinates: place.latitude != null && place.longitude != null ? [place.latitude, place.longitude] : null,
    };
    updateDayStops(dayNumber, (stops) => stops.some((item) => item.id === attraction.id) ? stops : [...stops, attraction]);
  }

  function includeAttraction(destinationName, attractionName) {
    handleDestinationChange(destinationName);
    setMustVisitAttractions((current) => {
      const names = parseCommaList(current);
      return names.some((name) => name.toLowerCase() === attractionName.toLowerCase())
        ? current
        : [...names, attractionName].join(", ");
    });
    navigateTo("plan");
  }

  function handleDestinationChange(value) {
    if (destination.trim().toLowerCase() !== value.trim().toLowerCase()) {
      setMustVisitAttractions("");
      setExcludedAttractions("");
    }
    setDestination(value);
    const supported = SUPPORTED_DESTINATIONS.find(
      (candidate) => candidate.name.toLowerCase() === value.trim().toLowerCase(),
    );
    setDestinationSelection(supported || null);
  }

  function parseCommaList(value) {
    return String(value || "")
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean);
  }

  function parseRelaxedDays(value) {
  return parseCommaList(value)
    .map((item) => Number(item))
    .filter((day) => Number.isInteger(day) && day >= 1 && day <= 30);
  }

    async function handleTripSubmit(event) {
    event.preventDefault();

    const formData = new FormData(event.currentTarget);
    const startDate = formData.get("startDate");
    const endDate = formData.get("endDate");

    const nextErrors = {};
    if (!originSelection || originSelection.name !== origin.trim()) {
      nextErrors.origin = "Choose a starting city from the suggestions.";
    }
    if (!destinationSelection || !destinationSelection.supported) {
      nextErrors.destination = "Choose one of the seven supported planning destinations.";
    }
    if (Object.keys(nextErrors).length > 0) {
      setFormErrors(nextErrors);
      setTripStatus("Select valid cities before generating an itinerary.");
      return;
    }
    setFormErrors({});

    if (!startDate || !endDate) {
      setTripStatus("Please enter your travel dates before planning.");
      return;
    }

    if (new Date(endDate) < new Date(startDate)) {
      setTripStatus("Return date must be on or after the departure date.");
      return;
    }

    setIsSubmitting(true);
    assistantRequest.current?.abort();
    setAssistantBusy(false);
    setTripStatus("");
    setTripPlan(null);
    setAssistantHistory([]);
    setAssistantAnswer("");
    setAssistantChanges({ applied: [], rejected: [] });
    setAssistantMode(null);
    setAssistantSuggestions([]);

    const tripData = {
      origin: String(formData.get("origin") || "").trim(),
      destination: String(formData.get("destination") || "").trim(),
      startDate,
      endDate,
      travellers: Number(formData.get("travellers")),
      budget: null,
      travelMode: formData.get("travelMode") || "flight",
      travelPreferences: String(formData.get("travelPreferences") || "").trim(),
      travelPace: formData.get("travelPace") || "moderate",
      mustVisitAttractions: parseCommaList(formData.get("mustVisitAttractions")),
      excludedAttractions: parseCommaList(formData.get("excludedAttractions")),
      sightseeingMinutesPerDay: Number(formData.get("sightseeingMinutesPerDay") || 360),
      relaxedDays: parseRelaxedDays(formData.get("relaxedDays")),
      accommodationPreference:
        formData.get("accommodationPreference") || "hotel",
    };

    try {
      const data = await apiRequest("/api/trips/plan", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(tripData),
      });

      setTripPlan(data);
      setOriginalTripPlan(data);
      setAssistantUpdateSummary(null);

      if (data.trip?.budgetStatus === "over_budget") {
        setTripStatus(
          `Your itinerary for ${data.trip.destination} has been created, but the estimate is above your planned budget. Consider adjusting the trip length or stay type.`
        );
      } else {
        setTripStatus(
          `Your itinerary for ${data.trip.destination} has been generated successfully!`
        );
      }
    } catch (error) {
      const message =
        error?.code === "BACKEND_UNREACHABLE"
          ? "The backend is unreachable. Please check that the TravelMind API server is running."
          : `Unable to submit your trip: ${error.message}`;
      setTripStatus(message);
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleAssistantSubmit(event) {
    event.preventDefault();
    if (!tripPlan || !assistantQuestion.trim()) return;

    const question = assistantQuestion.trim();
    const controller = new AbortController();
    assistantRequest.current?.abort();
    assistantRequest.current = controller;
    setAssistantBusy(true);
    setAssistantAnswer("");
    setAssistantChanges({ applied: [], rejected: [] });
    setAssistantUpdateSummary(null);
    try {
      const response = await apiRequest("/api/assistant/chat", {
        signal: controller.signal,
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question,
          plan: tripPlan,
          history: assistantHistory.slice(-12).map(({ role, content }) => ({
            role,
            content: Array.from(content).slice(0, 1000).join(""),
          })),
        }),
      });
      if (controller.signal.aborted) return;
      const answer = response.answer || "No assistant response was returned.";
      setAssistantAnswer(answer);
      setAiAvailable(Boolean(response.aiAvailable));
      setAssistantMode(response.mode || null);
      setAssistantSuggestions(response.suggestedRequests || []);
      setAssistantChanges({
        applied: response.actionsApplied || [],
        rejected: response.actionsRejected || [],
      });
      setAssistantHistory((current) => [
        ...current,
        { role: "user", content: question },
        { role: "assistant", content: answer },
      ].slice(-12));
      setAssistantQuestion("");
      if (response.changed && response.updatedPlan) {
        setAssistantUpdateSummary({ before: tripPlan, after: response.updatedPlan, changed: true });
        setTripPlan(response.updatedPlan);
      } else {
        setAssistantUpdateSummary({ before: tripPlan, after: tripPlan, changed: false });
      }
    } catch (error) {
      if (controller.signal.aborted) return;
      setAssistantAnswer(
        error?.code === "BACKEND_UNREACHABLE"
          ? "The backend is unreachable. Your trip was not changed."
          : `The assistant request failed. Your trip was not changed: ${error.message}`
      );
      setAssistantMode(null);
      setAssistantSuggestions([]);
      setAssistantChanges({ applied: [], rejected: [] });
      setAssistantUpdateSummary(null);
    } finally {
      if (!controller.signal.aborted) setAssistantBusy(false);
    }
  }

  const comparisonBefore = originalTripPlan;
  const highlightedDays = changedDayNumbers(comparisonBefore, tripPlan);

  return (
    <div className="travelmind">
      <header className="navbar">
        <a className="brand" href="#/home" aria-label="TravelMind home" onClick={(event) => { event.preventDefault(); navigateTo("home"); }}>
          <span className="brand-icon">✳</span>
          <span>
            Travel<span className="brand-highlight">Mind</span>
          </span>
        </a>

        <nav className={`nav-links page-tabs ${menuOpen ? "nav-open" : ""}`} aria-label="Main pages">
          <a href="#/home" aria-current={activePage === "home" ? "page" : undefined} onClick={(event) => { event.preventDefault(); navigateTo("home"); }}>
            Home
          </a>
          <a href="#/plan" aria-current={activePage === "plan" ? "page" : undefined} onClick={(event) => { event.preventDefault(); navigateTo("plan"); }}>
            Plan a trip
          </a>
          <a href="#/explore" aria-current={activePage === "explore" ? "page" : undefined} onClick={openExplore}>
            Explore places
          </a>
          <a href="#/compare" aria-current={activePage === "compare" ? "page" : undefined} onClick={(event) => { event.preventDefault(); navigateTo("compare"); }}>
            Compare prices
          </a>
          <a href="#/ready" aria-current={activePage === "ready" ? "page" : undefined} onClick={(event) => { event.preventDefault(); navigateTo("ready"); }}>
            Ready Trips
          </a>
        </nav>

        <div className="nav-actions">
          <a className="nav-cta" href="#/ready" onClick={(event) => { event.preventDefault(); navigateTo("ready"); }}>
            Ready Trips <span>↗</span>
          </a>
          <CloudTripAccess
            plan={tripPlan}
            onOpen={(savedPlan, sharedTrip) => {
              setTripPlan(savedPlan);
              setOriginalTripPlan(savedPlan);
              setAssistantUpdateSummary(null);
              setTripStatus(`Opened ${sharedTrip.title} from your account.`);
              navigateTo("plan");
            }}
          />
        </div>

        <button
          className="menu-toggle"
          type="button"
          aria-label="Toggle navigation menu"
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((open) => !open)}
        >
          {menuOpen ? "✕" : "☰"}
        </button>
      </header>

      <main>
        {activePage === "home" && (
        <>
        <section className="hero" id="home">
          <div className="hero-image" />

          <div className="hero-content">
            <div className="eyebrow">
              <span className="live-dot" />
              YOUR JOURNEY, REIMAGINED
            </div>

            <h1>
              DISCOVER
              <br />
              YOUR NEXT
              <br />
              <span>ADVENTURE.</span>
            </h1>

            <p className="hero-description">
              Explore destinations and build a practical trip
              outline around your dates and travel preferences.
            </p>

            <form className="destination-search" onSubmit={handleSearch}>
              <span className="search-icon">⌕</span>

              <input
                aria-label="Search destination"
                type="text"
                placeholder="Where do you want to go?"
                value={homeQuery}
                onChange={(event) => setHomeQuery(event.target.value)}
              />

              <button type="submit" aria-label="Explore destination">
                ↗
              </button>
            </form>

            <div className="hero-actions">
              <a className="primary-button" href="#/explore" onClick={openExplore}>
                Explore places <span>↗</span>
              </a>

              <a className="text-button" href="#/plan" onClick={(event) => { event.preventDefault(); navigateTo("plan"); }}>
                ✦ Start planning
              </a>
            </div>

            <div className="hero-proof">
              <span className="proof-symbol">✦</span>
              <div>
                <strong>Travel smarter, not harder.</strong>
                <span>Your preferences. Your journey.</span>
              </div>
            </div>
          </div>

          <div className="destination-showcase" id="destinations">
            <div className="showcase-heading">
              <span>HANDPICKED INSPIRATION</span>
              <span>01 — 02</span>
            </div>

            {destinations.map((place, index) => (
              <button
                className={`destination-card destination-card-${index + 1}`}
                key={place.name}
                type="button"
                onClick={() => exploreDestination(place.name)}
                style={{ "--card-image": place.image ? `url("${place.image}")` : "none" }}
              >
                <span className="destination-tag">{place.tag}</span>

                <span className="destination-card-bottom">
                  <span>
                    <strong>{place.name}</strong>
                    <small>{place.subtitle}</small>
                  </span>

                  <span className="destination-arrow">↗</span>
                </span>
              </button>
            ))}

            <p className="showcase-hint">
              CHOOSE A PLACE. WE'LL HELP WITH THE PLAN.
            </p>
          </div>

          <div className="hero-bottom">
            <span>01 / DISCOVER</span>
            <span>EXPLORE MORE. WORRY LESS.</span>
            <a href="#/plan" onClick={(event) => { event.preventDefault(); navigateTo("plan"); }}>YOUR NEXT JOURNEY ↘</a>
          </div>
        </section>

        <HomeDestinations onExplore={() => navigateTo("explore")} onPlan={exploreDestination} />
        <ReadyTripsPromotion onOpen={() => navigateTo("ready")} />
        <HomeHowItWorks onExplore={() => navigateTo("explore")} onPlan={() => navigateTo("plan")} />

        </>
        )}

        {activePage === "explore" && (
          <ExplorePlaces
            query={exploreQuery}
            onQueryChange={setExploreQuery}
            onPlanDestination={exploreDestination}
            popularPlaces={<PopularPlaces onInclude={includeAttraction} />}
          />
        )}

        {activePage === "compare" && <PriceCompare tripPlan={tripPlan} />}

        {activePage === "ready" && <ReadyTrip route={window.location.hash} onNavigate={navigateTo} />}

        {activePage === "plan" && <section className="planner-section" id="planner">
          <div className="section-heading">
            <div>
              <span className="section-label">YOUR ADVENTURE STARTS HERE</span>
              <h2>Let's plan something unforgettable.</h2>
              <p>
                Share your dates and group size for a destination-led
                activity outline and deterministic trip-cost estimate.
              </p>
            </div>

            <span className="ai-badge">✦ TRIP PLAN BUILDER</span>
          </div>

          {savedTrips.length > 0 && (
            <details className="saved-trips-panel">
              <summary>Saved trips <span>{savedTrips.length} on this device</span></summary>
              <div className="saved-trip-list">
                {savedTrips.map((savedTrip) => (
                  <button type="button" key={savedTrip.id} onClick={() => reopenSavedTrip(savedTrip)}>
                    <strong>{savedTrip.plan.trip.origin} → {savedTrip.plan.trip.destination}</strong>
                    <span>{savedTrip.plan.trip.startDate} to {savedTrip.plan.trip.endDate}</span>
                  </button>
                ))}
              </div>
            </details>
          )}

          {backendNotice && (
            <div className="form-message" role="alert">
              {backendNotice}
            </div>
          )}

          <form className="planner-card" onSubmit={handleTripSubmit}>
            <div className="planner-card-heading">
              <div>
                <span className="planner-step">01 <span> / YOUR TRIP</span></span>
                <h3>Where would you like to go?</h3>
                <p>Enter your route and dates. Add optional travel preferences under More options.</p>
              </div>
              <span className="planner-card-mark" aria-hidden="true">✦</span>
            </div>

            <div className="form-grid">
              <div className="field">
                <CityCombobox
                  id="origin"
                  name="origin"
                  label="STARTING CITY"
                  value={origin}
                  onChange={setOrigin}
                  onSelect={setOriginSelection}
                  error={formErrors.origin}
                />
              </div>

              <div className="field">
                <CityCombobox
                  id="tripDestination"
                  name="destination"
                  label="DESTINATION"
                  value={destination}
                  onChange={handleDestinationChange}
                  onSelect={setDestinationSelection}
                  destination
                  error={formErrors.destination}
                />
              </div>

              <div className="field">
                <label htmlFor="startDate">DEPARTURE</label>
                <input
                  id="startDate"
                  name="startDate"
                  type="date"
                  min={new Date().toLocaleDateString("en-CA")}
                  required
                />
              </div>

              <div className="field">
                <label htmlFor="endDate">RETURN</label>
                <input
                  id="endDate"
                  name="endDate"
                  type="date"
                  min={new Date().toLocaleDateString("en-CA")}
                  required
                />
              </div>

              <div className="field">
                <label htmlFor="travellers">TRAVELLERS</label>
                <select id="travellers" name="travellers" defaultValue="2">
                  {[1, 2, 3, 4, 5, 6, 7, 8].map((count) => (
                    <option value={count} key={count}>
                      {count} {count === 1 ? "traveller" : "travellers"}
                    </option>
                  ))}
                </select>
              </div>

              <div className="field">
                <label htmlFor="travelMode">TRAVEL BY</label>
                <select id="travelMode" name="travelMode" defaultValue="flight">
                  <option value="flight">Flight</option>
                  <option value="train">Train</option>
                  <option value="bus">Bus</option>
                </select>
              </div>

              <div className="field">
                <label htmlFor="accommodationPreference">ACCOMMODATION</label>
                <select id="accommodationPreference" name="accommodationPreference" defaultValue="hotel">
                  <option value="budget">Budget stay</option>
                  <option value="guesthouse">Guesthouse</option>
                  <option value="hotel">Mid-range hotel</option>
                  <option value="resort">Resort</option>
                  <option value="premium">Premium stay</option>
                </select>
              </div>

            </div>

            <details className="planner-advanced-options">
              <summary>More options <span>Travel pace, interests, and places to include or skip</span></summary>
              <div className="form-grid planner-advanced-grid">
                <div className="field">
                  <label htmlFor="travelPace">SIGHTSEEING PACE</label>
                  <select id="travelPace" name="travelPace" defaultValue="moderate">
                    <option value="relaxed">Relaxed · 1 suggestion/day</option>
                    <option value="moderate">Moderate · up to 2/day</option>
                    <option value="fast">Fast · up to 3/day</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="sightseeingMinutesPerDay">AVAILABLE SIGHTSEEING TIME</label>
                  <select id="sightseeingMinutesPerDay" name="sightseeingMinutesPerDay" defaultValue="360">
                    <option value="240">4 hours/day</option>
                    <option value="360">6 hours/day</option>
                    <option value="480">8 hours/day</option>
                    <option value="600">10 hours/day</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="relaxedDays">RELAXED DAYS (OPTIONAL)</label>
                  <input id="relaxedDays" name="relaxedDays" placeholder="e.g. 2, 4" inputMode="numeric" />
                </div>
                <div className="field field-wide">
                  <label htmlFor="travelPreferences">TRAVEL PREFERENCES (OPTIONAL)</label>
                  <input id="travelPreferences" name="travelPreferences" placeholder="e.g. heritage, museums, cafes, food, nature, adventure" defaultValue="" />
                </div>
                <div className="field">
                  <label htmlFor="mustVisitAttractions">MUST-VISIT ATTRACTIONS (OPTIONAL)</label>
                  <input id="mustVisitAttractions" name="mustVisitAttractions" placeholder="e.g. Amber Fort, City Palace" value={mustVisitAttractions} onChange={(event) => setMustVisitAttractions(event.target.value)} />
                </div>
                <div className="field">
                  <label htmlFor="excludedAttractions">EXCLUDE ATTRACTIONS (OPTIONAL)</label>
                  <input id="excludedAttractions" name="excludedAttractions" value={excludedAttractions} onChange={(event) => setExcludedAttractions(event.target.value)} placeholder="Comma-separated attraction names" />
                </div>
              </div>
            </details>

            <div className="planner-submit-row">
              <p className="planner-submit-note"><span aria-hidden="true">✦</span> We’ll estimate your budget from your dates, group size and travel mode.</p>
              <button
                className="submit-button"
                type="submit"
                disabled={isSubmitting}
              >
                {isSubmitting ? "Sending your trip..." : "Create my trip plan"}
                {!isSubmitting && <span aria-hidden="true">↗</span>}
              </button>
            </div>

            {tripStatus && (
              <div className="form-message" role="status" aria-live="polite">
                {tripStatus}
              </div>
            )}
          </form>

        {/* Generated itinerary results */}
        {tripPlan && (
          <div className="itinerary-results" aria-live="polite">
            <div className="itinerary-header">
              <div>
                <span className="section-label">
                  YOUR JOURNEY AT A GLANCE
                </span>

                <h2>
                  {tripPlan.trip.origin} → {tripPlan.trip.destination}
                </h2>

                <p>
                  {tripPlan.trip.startDate} to {tripPlan.trip.endDate}
                </p>
                {tripPlan.generationMetadata?.catalogueSource && (
                  <p className="itinerary-catalogue-source">
                    Attraction source: {tripPlan.generationMetadata.catalogueSource}
                  </p>
                )}
              </div>

              <span className="itinerary-status">
                ✓ Plan generated
              </span>
              <div className="itinerary-actions">
                <button type="button" onClick={saveCurrentTrip}>Save trip</button>
                <button type="button" onClick={shareTripSummary}>Share summary</button>
                <button type="button" onClick={() => window.print()}>Print itinerary</button>
              </div>
            </div>
            {savedTripNotice && <p className="saved-trip-notice" role="status">{savedTripNotice}</p>}

            <div className="itinerary-summary">
              <div className="summary-card">
                <span>TRAVELLERS</span>
                <strong>{tripPlan.summary.travellers}</strong>
              </div>

              <div className="summary-card">
                <span>DURATION</span>
                <strong>
                  {tripPlan.summary.totalDays} days
                </strong>
              </div>

            </div>

            <p className="budget-estimate-disclaimer">Trip totals are approximate estimates, not live prices. Intercity fares use illustrative mode and traveller assumptions; daily cab bands use mapped route distance and demo rate cards. Actual provider fares, waiting, tolls, and surge may differ.</p>
            {tripPlan.budgetAssessment?.plannedBudget != null && (
              <section className="budget-assessment" aria-labelledby="budget-assessment-title">
                <div className="budget-assessment-heading">
                  <div>
                    <span className="section-label">BUDGET ASSESSMENT</span>
                    <h3 id="budget-assessment-title">{tripPlan.budgetAssessment.label}</h3>
                    <p>{tripPlan.budgetAssessment.explanation}</p>
                  </div>
                  <span className={`budget-assessment-status ${tripPlan.budgetAssessment.status}`}>
                    {tripPlan.budgetAssessment.plannedBudget == null ? "Add a budget to compare" : tripPlan.budgetAssessment.status.replaceAll("_", " ")}
                  </span>
                </div>
                {tripPlan.budgetAssessment.plannedBudget != null && (
                  <div className="budget-assessment-numbers">
                    <div><span>Planned budget</span><strong>{formatExactMoney(tripPlan.budgetAssessment.plannedBudget)}</strong></div>
                    <div><span>Approximate estimate</span><strong>{formatApproximateMoney(tripPlan.budgetAssessment.estimatedTotal)}</strong></div>
                    <div><span>{tripPlan.budgetAssessment.difference >= 0 ? "Estimated remaining" : "Estimated shortfall"}</span><strong>{formatApproximateMoney(Math.abs(Number(tripPlan.budgetAssessment.difference)))}</strong></div>
                  </div>
                )}
                {tripPlan.budgetAssessment.recommendations?.length > 0 && (
                  <div className="budget-recommendations">
                    <h4>Illustrative ways to reduce the estimate</h4>
                    <div className="budget-recommendation-grid">
                      {tripPlan.budgetAssessment.recommendations.map((recommendation) => (
                        <article key={recommendation.label}>
                          <strong>{recommendation.label}</strong>
                          <span>Approx. total: {formatApproximateMoney(recommendation.estimatedTotal)}</span>
                          <span>Estimated savings: {formatApproximateMoney(recommendation.estimatedSavings)}</span>
                          <span>{recommendation.fitsBudget ? "Fits the selected budget under these assumptions" : `Estimated shortfall: ${formatApproximateMoney(Math.abs(Number(recommendation.remainingBudget)))}`}</span>
                          <small>{recommendation.note}</small>
                        </article>
                      ))}
                    </div>
                    {!tripPlan.budgetAssessment.recommendations.some((recommendation) => recommendation.fitsBudget) && (
                      <p className="budget-recommendation-note">No listed alternative reaches the selected budget. Consider fewer days, fewer travellers, or a higher budget; TravelMind has not changed your trip automatically.</p>
                    )}
                  </div>
                )}
                {tripPlan.budgetAssessment.recommendations?.length === 0 &&
                  ["over_budget", "substantially_over_budget"].includes(tripPlan.budgetAssessment.status) && (
                    <p className="budget-recommendation-note">No lower-cost accommodation or transport assumption is available in this model. Consider fewer days, fewer travellers, or a higher budget; TravelMind has not changed your trip automatically.</p>
                  )}
              </section>
            )}
            {tripPlan.suggestedBudget && (
              <section className="suggested-budget" aria-labelledby="suggested-budget-title">
                <div className="suggested-budget-heading">
                  <div>
                    <span className="section-label">TRIP COST ESTIMATE</span>
                    <h3 id="suggested-budget-title">Illustrative trip cost estimate</h3>
                    <p>Estimated from your stay, {tripPlan.trip.travelMode}, daily travel, meals and activities.</p>
                  </div>
                  <div className="suggested-budget-total">
                    <span>Estimated total</span>
                    <strong>{formatApproximateMoney(tripPlan.suggestedBudget.total)}</strong>
                  </div>
                </div>
                {tripPlan.suggestedBudget.range && (
                  <div className="estimated-cost-range">
                    <span>Planning range</span>
                    <strong>{formatApproximateMoney(tripPlan.suggestedBudget.range.low)}–{formatApproximateMoney(tripPlan.suggestedBudget.range.high)}</strong>
                    <small>{tripPlan.suggestedBudget.range.basis}</small>
                  </div>
                )}
                <details className="estimate-breakdown">
                  <summary>View cost breakdown and assumptions</summary>
                  {tripPlan.accommodationGuidance && (
                    <div className="accommodation-guidance">
                      <div>
                        <span className="section-label">ACCOMMODATION GUIDANCE</span>
                        <h4>{tripPlan.accommodationGuidance.destination} · {tripPlan.accommodationGuidance.nights} night{tripPlan.accommodationGuidance.nights === 1 ? "" : "s"}</h4>
                        <p>{tripPlan.accommodationGuidance.travellers} traveller{tripPlan.accommodationGuidance.travellers === 1 ? "" : "s"} · {tripPlan.accommodationGuidance.rooms} assumed room{tripPlan.accommodationGuidance.rooms === 1 ? "" : "s"} · {tripPlan.accommodationGuidance.tier} tier</p>
                      </div>
                      <div className="accommodation-guidance-amount">
                        <strong>{formatApproximateMoney(tripPlan.accommodationGuidance.nightlyRoomAllowance)}</strong>
                        <span>estimated per room/night</span>
                        <strong>{formatApproximateMoney(tripPlan.accommodationGuidance.totalAllocation)}</strong>
                        <span>estimated accommodation allocation</span>
                      </div>
                      <small>{tripPlan.accommodationGuidance.notice}</small>
                    </div>
                  )}
                  <div className="suggested-budget-grid">
                    {tripPlan.suggestedBudget.breakdown.map((item) => (
                      <div className="suggested-budget-item" key={item.name}>
                        <span>{item.name}</span>
                        <strong>{formatApproximateMoney(item.amount)}</strong>
                        <small>{item.description}</small>
                      </div>
                    ))}
                  </div>
                  <p className="suggested-budget-note">Illustrative estimate only, based on demo price assumptions. It is not a live quote; actual hotel and transport prices may differ.</p>
                </details>
              </section>
            )}
            {tripPlan.manuallyEdited && (
              <p className="itinerary-edit-notice" role="status">You edited the stop list. Route estimates use the current mapped stops; the original trip cost estimate does not automatically reprice manual edits.</p>
            )}
            <div className="itinerary-days">
              {tripPlan.itinerary.map((day) => (
                <article className={`itinerary-day${highlightedDays.has(day.day) ? " itinerary-day-changed" : ""}`} key={day.day}>
                  <div className="day-number">
                    {String(day.day).padStart(2, "0")}
                  </div>

                  <div className="day-content">
                    <span className="day-date">
                      {new Date(
                        `${day.date}T12:00:00`
                      ).toLocaleDateString("en-IN", {
                        day: "numeric",
                        month: "long",
                        year: "numeric",
                      })}
                    </span>

                    <h3>{day.title}</h3>

                    <DayRouteEstimate key={`${day.day}-${(day.attractions || []).map((item) => item.id).join("|")}`} attractions={day.attractions} />

                    <ul>
                      {groupedActivities(day.attractions).map(({ attraction, window }, index) => {
                        const visual = attractionImage(attraction.name, tripPlan.trip.destination);
                        return (
                        <li className="planned-attraction" key={attraction.id}>
                          {visual?.image && <ManifestImage src={visual.image} alt={visual.alt} className="attraction-thumb" fallbackClassName="attraction-thumb attraction-thumb-fallback" />}
                          <span className="activity-dot">•</span>
                          <span className="planned-attraction-content">
                            <span className="activity-window">{window}</span>
                            <strong>{attraction.name}</strong>
                            <span className="attraction-category">{attraction.category}</span>
                            <small>
                              Duration: {attraction.estimatedDurationMinutes == null
                                ? "not supplied"
                                : `${attraction.estimatedDurationMinutes} min`}
                              {" · "}
                              Entry cost/person: {attraction.estimatedCostPerPerson == null
                                ? "not supplied"
                                : formatApproximateMoney(attraction.estimatedCostPerPerson)}
                            </small>
                            {attraction.selectionReasons?.map((reason) => (
                              <small key={reason}>{reason}</small>
                            ))}
                            <small>
                              {attraction.source} · {attraction.verificationStatus} · {sourceDateLabel(attraction.lastVerified)}
                            </small>
                          </span>
                          <span className="planned-attraction-controls">
                            <button type="button" aria-label={`Move ${attraction.name} earlier`} disabled={index === 0} onClick={() => moveDayStop(day.day, index, -1)}>↑</button>
                            <button type="button" aria-label={`Move ${attraction.name} later`} disabled={index === (day.attractions || []).length - 1} onClick={() => moveDayStop(day.day, index, 1)}>↓</button>
                            <button type="button" aria-label={`Remove ${attraction.name}`} onClick={() => removeDayStop(day.day, attraction.id)}>Remove</button>
                          </span>
                        </li>
                        );
                      })}
                      {(!day.attractions || day.attractions.length === 0) && (
                        <li>No catalogue attractions are available for this day. TravelMind has not invented or repeated activities.</li>
                      )}
                    </ul>
                    {(day.attractions || []).length < (day.dailyActivityLimit || 0) && (
                      <p className="flexible-time-note">Flexible/rest time is suggested for the remaining part of this day. No exact duration or opening-hour claim is being made.</p>
                    )}
                    <AddStopSearch destination={tripPlan.trip.destination} onAdd={(place) => addDayStop(day.day, place)} />
                    <DailyRestaurantSuggestions destination={tripPlan.trip.destination} dayNumber={day.day} />
                  </div>

                  <div className="day-budget">
                    <span>AVERAGE DAILY ALLOCATION</span>
                    <strong>
                      {formatApproximateMoney(day.estimatedDailyBudget)}
                    </strong>
                    <small>Whole group · share of total trip estimate, including transport and reserve</small>
                  </div>
                </article>
              ))}
            </div>

            <HotelRecommendations tripPlan={tripPlan} />

            <TripIntelligence plan={tripPlan} />
            {assistantUpdateSummary && <TripUpdateSummary before={assistantUpdateSummary.before} after={assistantUpdateSummary.after} changed={assistantUpdateSummary.changed} />}
            <TripComparison original={comparisonBefore} revised={tripPlan} />

            <p className="itinerary-disclaimer">
              These are suggested activities and illustrative estimates. Stops with coordinates are ordered by proximity; optional driving routes use an external OpenStreetMap routing service and do not include traffic or time at each place. Opening hours and availability have not been verified.
            </p>
            {tripPlan.planningMetadata?.notice && (
              <p className="itinerary-disclaimer">{tripPlan.planningMetadata.notice}</p>
            )}
            {tripPlan.generationMetadata?.limitations?.length > 0 && (
              <div className="validation-panel" role="status">
                <h3>Planning limitations</h3>
                <ul>
                  {tripPlan.generationMetadata.limitations.map((limitation) => (
                    <li key={limitation}>{limitation}</li>
                  ))}
                </ul>
              </div>
            )}
            {((tripPlan.generationMetadata?.mustVisitStatus?.length > 0) || tripPlan.trip.excludedAttractions?.length > 0) && (
              <section className="constraint-summary" aria-label="Trip attraction constraints">
                {tripPlan.generationMetadata?.mustVisitStatus?.length > 0 && (
                  <div>
                    <strong>Must-visit requests</strong>
                    <ul>
                      {tripPlan.generationMetadata.mustVisitStatus.map((item) => (
                        <li key={item.name}>{item.name}: {item.status}{item.reason ? ` · ${item.reason}` : ""}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {tripPlan.trip.excludedAttractions?.length > 0 && (
                  <div>
                    <strong>Excluded attractions</strong>
                    <p>{tripPlan.trip.excludedAttractions.join(", ")} — excluded from deterministic selection.</p>
                  </div>
                )}
              </section>
            )}
            {tripPlan.scheduleValidation && (
              <section className="validation-panel validation-summary-panel" aria-labelledby="schedule-validation-title">
                <div className="validation-summary-line"><h3 id="schedule-validation-title">Trip checks</h3><span>{tripPlan.scheduleValidation.passedChecks.length} passed · {tripPlan.scheduleValidation.failedChecks.length} failed · {tripPlan.scheduleValidation.unverifiedChecks.length} unverified</span></div>
                <details>
                  <summary>View validation details</summary>
                  <p className="validation-status-note">Status: {tripPlan.scheduleValidation.status.replaceAll("_", " ")}. Unverified checks are not treated as passed.</p>
                  <div className="validation-columns">
                    {[
                      ["Passed", tripPlan.scheduleValidation.passedChecks],
                      ["Failed", tripPlan.scheduleValidation.failedChecks],
                      ["Unverified", tripPlan.scheduleValidation.unverifiedChecks],
                    ].map(([label, checks]) => (
                      <div key={label}>
                        <strong>{label} ({checks.length})</strong>
                        <ul>{checks.map((check) => <li key={check.check}>{check.message}</li>)}</ul>
                      </div>
                    ))}
                  </div>
                  {tripPlan.scheduleValidation.advisories.map((advisory) => <p className="validation-advisory" key={advisory}>{advisory}</p>)}
                </details>
              </section>
            )}

            <section className="trip-assistant" aria-labelledby="trip-assistant-title">
              <span className="section-label">
                {assistantMode === "provider_unavailable_fallback"
                  ? "GROQ UNAVAILABLE · RULE-BASED FALLBACK"
                  : aiAvailable === false
                    ? "AI UNAVAILABLE · RULE-BASED FALLBACK"
                    : "GROQ AI TRIP ASSISTANT"}
              </span>
              <h3 id="trip-assistant-title">Ask about this trip</h3>
              <p>
                {assistantMode === "provider_unavailable_fallback"
                  ? "Groq AI is temporarily unavailable. A limited local rule-based fallback handled this request; it does not provide live AI interpretation."
                  : aiAvailable === false
                    ? "Groq AI is not configured. A limited rule-based assistant is available; supported changes can still be applied safely."
                  : "Describe changes naturally. Requested actions are validated against your trip and catalogue before the itinerary and estimate are regenerated."}
              </p>
              <form onSubmit={handleAssistantSubmit}>
                <label className="sr-only" htmlFor="tripAssistantQuestion">
                  Ask about or change your itinerary
                </label>
                <input
                  id="tripAssistantQuestion"
                  name="tripAssistantQuestion"
                  value={assistantQuestion}
                  onChange={(event) => setAssistantQuestion(event.target.value)}
                  placeholder="e.g. Make this trip cheaper"
                  maxLength={1000}
                  autoComplete="off"
                  autoCorrect="off"
                  autoCapitalize="none"
                  spellCheck="false"
                  required
                  disabled={assistantBusy}
                />
                <div className="assistant-request-chips" aria-label="Suggested trip changes">
                  {["Make trip cheaper", "More sightseeing", "Relax the schedule", "Focus on nature"].map((suggestion) => <button type="button" key={suggestion} onClick={() => setAssistantQuestion(suggestion)} disabled={assistantBusy}>{suggestion}</button>)}
                </div>
                <button className="submit-button" type="submit" disabled={assistantBusy}>
                  {assistantBusy ? "Thinking…" : "Ask assistant"}
                </button>
              </form>
              {assistantAnswer && <p className="form-message" role="status">{assistantAnswer}</p>}
              {assistantSuggestions.length > 0 && (
                <div className="assistant-suggestions" aria-label="Supported assistant examples">
                  <span>Try a supported request:</span>
                  <div>{assistantSuggestions.map((suggestion) => <button type="button" key={suggestion} onClick={() => setAssistantQuestion(suggestion)}>{suggestion}</button>)}</div>
                </div>
              )}
              {(assistantChanges.applied.length > 0 || assistantChanges.rejected.length > 0) && (
                <div className="assistant-change-status" aria-live="polite">
                  {assistantChanges.applied.length > 0 && (
                    <div>
                      <strong>Applied</strong>
                      <ul>
                        {assistantChanges.applied.map((change, index) => (
                          <li key={`${change.kind}-${index}`}>{change.summary}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {assistantChanges.rejected.length > 0 && (
                    <div>
                      <strong>Not applied</strong>
                      <ul>
                        {assistantChanges.rejected.map((change, index) => (
                          <li key={`${change.kind}-${index}`}>{change.reason}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}
            </section>
          </div>
        )}
        </section>}

      </main>

      <footer className="footer">
        <a className="brand" href="#/home" onClick={(event) => { event.preventDefault(); navigateTo("home"); }}>
          <span className="brand-icon">✳</span>
          <span>
            Travel<span className="brand-highlight">Mind</span>
          </span>
        </a>

        <span>Discover more. Travel better.</span>
        <span>TravelMind · travel planning and budget estimates</span>
      </footer>
    </div>
  );
}

export default App;
