import { useMemo, useRef, useState } from "react";
import {
  findReadyTrip,
  itineraryFor,
  READY_TRIPS,
  READY_TRIP_FILTERS,
  readyTripImage,
} from "./content/readyTrips.js";
import "./ReadyTrip.css";

const POPULAR_PICKS = new Set(["jaipur", "delhi", "agra", "goa", "udaipur", "varanasi", "amritsar", "rishikesh", "srinagar", "hampi"]);

function routeParts(route) {
  const parts = String(route || "").replace(/^#\/?/, "").split("/").filter(Boolean);
  return parts[0] === "ready" ? parts.slice(1) : [];
}

function DestinationPhoto({ destination, className = "ready-trip-photo", loading = "lazy" }) {
  const photo = readyTripImage(destination);
  if (photo?.verified && photo.image) {
    return <img className={className} src={photo.image} alt={photo.alt || `${destination.name} landmark`} loading={loading} onError={(event) => { event.currentTarget.hidden = true; event.currentTarget.nextElementSibling?.removeAttribute("hidden"); }} />;
  }
  return (
    <div className={`${className} ready-trip-photo-fallback`} role="img" aria-label={`${destination.name}, ${destination.state} — illustrated destination card`}>
      <span className="ready-trip-fallback-sky" aria-hidden="true" />
      <span className="ready-trip-fallback-mark" aria-hidden="true">✳</span>
      <span className="ready-trip-fallback-place">{destination.name}</span>
      <span className="ready-trip-fallback-state">{destination.state}</span>
      <span className="ready-trip-fallback-caption">ILLUSTRATED PLACEHOLDER · NO PHOTO YET</span>
    </div>
  );
}

function PhotoFallback({ destination, className }) {
  return <div hidden className={`${className} ready-trip-photo-fallback`} role="img" aria-label={`${destination.name}, ${destination.state} — illustrated destination card`}><span className="ready-trip-fallback-sky" aria-hidden="true" /><span className="ready-trip-fallback-mark" aria-hidden="true">✳</span><span className="ready-trip-fallback-place">{destination.name}</span><span className="ready-trip-fallback-state">{destination.state}</span><span className="ready-trip-fallback-caption">ILLUSTRATED PLACEHOLDER · PHOTO UNAVAILABLE</span></div>;
}

function DestinationCard({ destination, onOpen }) {
  const photo = readyTripImage(destination);
  return (
    <article className="ready-trip-card">
      <div className="ready-trip-card-media">
        <DestinationPhoto destination={destination} />
        {photo?.verified && <PhotoFallback destination={destination} className="ready-trip-photo" />}
        <span className="ready-trip-card-category">{destination.category}</span>
        {photo?.verified && <small className="ready-trip-card-photo-credit">{photo.attribution} · <a href={photo.sourceUrl} target="_blank" rel="noreferrer">source</a></small>}
      </div>
      <div className="ready-trip-card-body">
        <span className="ready-trip-card-region">{destination.state}</span>
        <h2>{destination.name}</h2>
        <p>{destination.tagline}</p>
        <div className="ready-trip-card-actions">
          <button type="button" onClick={() => onOpen(destination.slug, 2)}>View 2-Day Trip</button>
          <button type="button" onClick={() => onOpen(destination.slug, 3)}>View 3-Day Trip</button>
        </div>
      </div>
    </article>
  );
}

function DestinationGallery({ onOpen }) {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("All destinations");
  const destinations = useMemo(() => {
    const search = query.trim().toLocaleLowerCase();
    return READY_TRIPS.filter((place) => {
      const matchesCategory = category === "All destinations" || place.category === category;
      const searchable = [place.name, place.state, place.category, place.tagline, ...place.tags, ...place.keywords].join(" ").toLocaleLowerCase();
      return matchesCategory && (!search || searchable.includes(search));
    });
  }, [query, category]);

  return (
    <section className="ready-trips-gallery" aria-labelledby="ready-trips-heading">
      <header className="ready-trips-gallery-hero">
        <span className="section-label">READY-MADE INDIA GUIDES</span>
        <h1 id="ready-trips-heading">Your next adventure is already planned.</h1>
        <p>Choose one of 25 destinations, pick two or three days, and open a detailed sightseeing guide. No account, AI or trip form needed.</p>
        <div className="ready-trips-count"><strong>25</strong><span>destinations</span><i aria-hidden="true" /><strong>50</strong><span>ready itineraries</span></div>
      </header>

      <div className="ready-trips-tools">
        <label htmlFor="ready-trips-search">Search by place, state or interest</label>
        <input id="ready-trips-search" type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Try ‘Rajasthan’, ‘beach’ or ‘temples’" />
        <div className="ready-trips-filters" role="group" aria-label="Filter destinations by type">
          {READY_TRIP_FILTERS.map((filter) => <button type="button" key={filter} className={category === filter ? "active" : ""} aria-pressed={category === filter} onClick={() => setCategory(filter)}>{filter}</button>)}
        </div>
      </div>

      {category === "All destinations" && !query.trim() && (
        <section className="ready-trips-picks" aria-labelledby="ready-trips-picks-heading">
          <div><span className="section-label">A HAND-PICKED STARTING POINT</span><h2 id="ready-trips-picks-heading">Popular Picks</h2><p>An editorial selection of well-known places, not a visitor ranking.</p></div>
          <div className="ready-trips-pick-links">{READY_TRIPS.filter((place) => POPULAR_PICKS.has(place.slug)).map((place) => <button key={place.slug} type="button" onClick={() => onOpen(place.slug, 2)}>{place.name}<span aria-hidden="true">↗</span></button>)}</div>
        </section>
      )}

      {destinations.length ? (
        <div className="ready-trips-grid" aria-live="polite">{destinations.map((destination) => <DestinationCard key={destination.id} destination={destination} onOpen={onOpen} />)}</div>
      ) : (
        <div className="ready-trips-empty" role="status"><span aria-hidden="true">⌕</span><h2>No destinations match that search</h2><p>Try another place name, region or interest.</p><button type="button" onClick={() => { setQuery(""); setCategory("All destinations"); }}>Show all destinations</button></div>
      )}
      <p className="ready-trips-editorial-note">These itineraries are independent editorial suggestions, not a verified ranking. Site access, opening arrangements and travel conditions can change; confirm locally before you go.</p>
    </section>
  );
}

function ActivityCard({ activity, slot }) {
  return <article className="ready-trip-activity"><span className="ready-trip-slot">{slot}</span><h4>{activity.title}</h4><p>{activity.description}</p><small><strong>Visitor tip:</strong> {activity.visitorTips}</small></article>;
}

function ItineraryDetail({ destination, duration, onOpen }) {
  const days = itineraryFor(destination, duration);
  const dayNav = useRef(null);
  if (!days) return <section className="ready-trip-invalid" role="alert"><span className="section-label">TRIP NOT AVAILABLE</span><h1>We couldn't find that itinerary.</h1><p>Choose one of the prepared two- or three-day guides instead.</p><button type="button" onClick={() => onOpen(null)}>Back to Ready Trips</button></section>;
  const photo = readyTripImage(destination);

  return (
    <article className="ready-trip-detail">
      <button className="ready-trip-back" type="button" onClick={() => onOpen(null)}>← All Ready Trips</button>
      <header className="ready-trip-detail-hero">
        <div className="ready-trip-detail-visual"><DestinationPhoto destination={destination} className="ready-trip-detail-photo" loading="eager" />{photo?.verified && <PhotoFallback destination={destination} className="ready-trip-detail-photo" />}{photo?.verified && <small>{photo.attribution} · <a href={photo.sourceUrl} target="_blank" rel="noreferrer">image source</a></small>}</div>
        <div className="ready-trip-detail-intro"><span className="section-label">{destination.category.toUpperCase()} · {destination.state.toUpperCase()}</span><h1>{destination.name}</h1><p className="ready-trip-detail-tagline">{destination.tagline}</p><span className="ready-trip-duration-label">{duration} day{duration === 1 ? "" : "s"} · ready-to-follow itinerary</span><p>{destination.introduction}</p><div className="ready-trip-duration-switch" role="group" aria-label="Choose itinerary length"><button type="button" className={duration === 2 ? "active" : ""} aria-pressed={duration === 2} onClick={() => onOpen(destination.slug, 2)}>2 Days</button><button type="button" className={duration === 3 ? "active" : ""} aria-pressed={duration === 3} onClick={() => onOpen(destination.slug, 3)}>3 Days</button></div></div>
      </header>
      <nav className="ready-trip-day-nav" ref={dayNav} aria-label="Jump to itinerary day">{days.map((item, index) => <button key={item.title} type="button" onClick={() => document.getElementById(`ready-trip-day-${index + 1}`)?.scrollIntoView({ behavior: "smooth", block: "start" })}>Day {index + 1}<span>{item.title}</span></button>)}</nav>
      <div className="ready-trip-days">{days.map((item, index) => (
        <section className="ready-trip-day" key={`${destination.slug}-${duration}-${item.title}`} id={`ready-trip-day-${index + 1}`} aria-labelledby={`ready-trip-day-heading-${index + 1}`}>
          <div className="ready-trip-day-heading"><span className="ready-trip-day-number">DAY {String(index + 1).padStart(2, "0")}</span><h2 id={`ready-trip-day-heading-${index + 1}`}>{item.title}</h2><p>{item.overview}</p></div>
          <div className="ready-trip-schedule"><ActivityCard activity={item.morning} slot="Morning" /><ActivityCard activity={item.afternoon} slot="Afternoon" /><ActivityCard activity={item.evening} slot="Evening" /></div>
          <div className="ready-trip-day-notes"><section><h3>Practical tips</h3><ul>{item.practicalTips.split("; ").map((tip) => <li key={tip}>{tip}</li>)}</ul></section><section><h3>Want a different pace?</h3><p>{item.alternative}</p></section></div>
          <p className="ready-trip-day-summary"><strong>End of day:</strong> {item.summary}</p>
        </section>
      ))}</div>
      <aside className="ready-trip-practical"><div><span className="section-label">BEFORE YOU GO</span><h2>A few useful reminders</h2></div><ul>{destination.practicalTips.map((tip) => <li key={tip}>{tip}</li>)}</ul><p>Schedules, prices, access and conditions are not live-verified. Check official site information and local guidance before travelling.</p></aside>
      {destination.sources.length > 0 && <section className="ready-trip-sources" aria-label="Destination references"><h2>Destination references</h2><ul>{destination.sources.map((source) => <li key={source.url}><a href={source.url} target="_blank" rel="noreferrer">{source.label} ↗</a></li>)}</ul></section>}
      <button className="ready-trip-back ready-trip-bottom-back" type="button" onClick={() => onOpen(null)}>← Back to all destinations</button>
    </article>
  );
}

export default function ReadyTrip({ route = "#/ready", onNavigate = () => {} }) {
  const [slug, durationParam] = routeParts(route);
  const destination = slug ? findReadyTrip(slug) : null;
  const duration = Number(durationParam);
  const open = (nextSlug, nextDuration = 2) => onNavigate(nextSlug ? `ready/${nextSlug}/${nextDuration}` : "ready");
  if (!slug) return <DestinationGallery onOpen={open} />;
  if (!destination) return <section className="ready-trip-invalid" role="alert"><span className="section-label">DESTINATION NOT FOUND</span><h1>That Ready Trip isn't here.</h1><p>Browse the destination gallery to choose an available guide.</p><button type="button" onClick={() => open(null)}>Browse all destinations</button></section>;
  return <ItineraryDetail destination={destination} duration={duration} onOpen={open} />;
}
