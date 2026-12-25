import { useMemo, useState } from "react";
import { apiRequest } from "./api.js";
import { formatApproximateMoney } from "./formatters.js";
import "./PriceCompare.css";

function localDate(date) {
  const offset = date.getTimezoneOffset();
  return new Date(date.getTime() - offset * 60_000).toISOString().slice(0, 10);
}

function dateAfter(value, days) {
  const date = new Date(`${value}T12:00:00`);
  date.setDate(date.getDate() + days);
  return localDate(date);
}

export default function PriceCompare({ tripPlan }) {
  const trip = tripPlan?.trip;
  const defaultStart = trip?.startDate || localDate(new Date());
  const [kind, setKind] = useState("hotel");
  const [mode, setMode] = useState(trip?.travelMode || "flight");
  const [origin, setOrigin] = useState(trip?.origin || "");
  const [destination, setDestination] = useState(trip?.destination || "");
  const [checkIn, setCheckIn] = useState(defaultStart);
  const [checkOut, setCheckOut] = useState(trip?.endDate && trip.endDate > defaultStart ? trip.endDate : dateAfter(defaultStart, 2));
  const [guests, setGuests] = useState(trip?.travellers || 2);
  const [result, setResult] = useState(null);
  const [selectedId, setSelectedId] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const offers = useMemo(() => [...(result?.offers || [])].sort((a, b) => Number(a.price) - Number(b.price)), [result]);
  const selected = offers.find((offer) => offer.id === selectedId);

  async function search(event) {
    event.preventDefault();
    setLoading(true);
    setError("");
    setResult(null);
    setSelectedId("");
    try {
      const response = await apiRequest("/api/prices/search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind, origin, destination, checkIn, checkOut, guests: Number(guests), mode }),
      });
      setResult(response);
      const best = [...(response.offers || [])].sort((a, b) => Number(a.price) - Number(b.price))[0];
      if (best) setSelectedId(best.id);
    } catch (requestError) {
      setError(requestError.message || "Price options could not be loaded.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="price-compare-page" aria-labelledby="price-compare-title">
      <header className="price-compare-intro">
        <span className="section-label">COMPARE BEFORE YOU BOOK</span>
        <h1 id="price-compare-title">Compare trip prices</h1>
        <p>Search accommodation or transport options for the same trip and sort sample offers from lowest to highest.</p>
      </header>

      <aside className="price-demo-banner" role="note">
        <strong>College demo mode</strong>
        <span>Prices below are generated sample data. TravelMind is not querying Agoda, MakeMyTrip, Booking.com, Skyscanner, or Cleartrip, and no offer is bookable.</span>
      </aside>

      <section className="price-search-card" aria-label="Price comparison search">
        <div className="price-kind-switch" role="group" aria-label="What to compare">
          <button type="button" className={kind === "hotel" ? "active" : ""} onClick={() => { setKind("hotel"); setResult(null); }}>Stays</button>
          <button type="button" className={kind === "transport" ? "active" : ""} onClick={() => { setKind("transport"); setResult(null); }}>Travel</button>
        </div>
        <form onSubmit={search}>
          {kind === "transport" && <label>FROM<input value={origin} onChange={(event) => setOrigin(event.target.value)} required minLength={2} placeholder="Starting city" /></label>}
          <label>TO<input value={destination} onChange={(event) => setDestination(event.target.value)} required minLength={2} placeholder="Destination" /></label>
          <label>{kind === "hotel" ? "CHECK-IN" : "DEPARTURE"}<input type="date" value={checkIn} onChange={(event) => { setCheckIn(event.target.value); if (checkOut <= event.target.value) setCheckOut(dateAfter(event.target.value, 1)); }} required /></label>
          <label>{kind === "hotel" ? "CHECK-OUT" : "RETURN DATE"}<input type="date" value={checkOut} min={dateAfter(checkIn, 1)} onChange={(event) => setCheckOut(event.target.value)} required /></label>
          <label>TRAVELLERS<input type="number" value={guests} min="1" max="20" onChange={(event) => setGuests(event.target.value)} required /></label>
          {kind === "transport" && <label>MODE<select value={mode} onChange={(event) => setMode(event.target.value)}><option value="flight">Flight</option><option value="train">Train</option><option value="bus">Bus</option></select></label>}
          <button className="price-search-button" type="submit" disabled={loading || (kind === "transport" && !origin.trim())}>{loading ? "Comparing…" : "Compare sample prices"}</button>
        </form>
      </section>

      {error && <p className="price-compare-error" role="alert">{error}</p>}
      {result && (
        <section className="price-results" aria-live="polite">
          <div className="price-results-heading"><div><span className="section-label">SAMPLE RESULTS · DEMO ONLY</span><h2>{kind === "hotel" ? `Stays in ${result.destination}` : `${result.mode} options · ${result.origin} to ${result.destination}`}</h2><p>{result.checkIn} to {result.checkOut} · {result.guests} traveller{result.guests === 1 ? "" : "s"}</p></div><span className="demo-chip">Not live</span></div>
          {offers.length === 0 ? <p>No sample offers are available for this search.</p> : <div className="price-offer-grid">{offers.map((offer, index) => (
            <article className={`price-offer-card${selectedId === offer.id ? " selected" : ""}`} key={offer.id}>
              <div className="price-offer-top"><span>{offer.provider}</span>{index === 0 && <strong className="best-price-chip">Lowest sample</strong>}</div>
              <h3>{offer.title}</h3>
              <p>{offer.details}</p>
              <strong className="price-offer-amount">{formatApproximateMoney(offer.price)}</strong>
              <span className="price-offer-unit">{offer.priceUnit}</span>
              {offer.rating && <span className="price-offer-detail">Sample rating · {offer.rating}</span>}
              <button type="button" onClick={() => setSelectedId(offer.id)}>{selectedId === offer.id ? "Selected for demo" : "Select this option"}</button>
            </article>
          ))}</div>}
          {selected && <p className="selected-price-note" role="status">Selected for this demo comparison: <strong>{selected.title}</strong> at {formatApproximateMoney(selected.price)}. No booking or external website was opened.</p>}
          <p className="price-provider-notice">{result.notice}</p>
        </section>
      )}

      <section className="price-provider-roadmap">
        <div><span className="section-label">PROVIDER CONNECTIONS</span><h2>Ready for approved API access</h2><p>Each provider can be connected through a backend adapter. API credentials stay on the server; live results will include source and retrieval time.</p></div>
        <ul><li><strong>Stays</strong><span>Agoda · MakeMyTrip · Booking.com</span></li><li><strong>Flights, trains, buses</strong><span>MakeMyTrip · Skyscanner · Cleartrip</span></li></ul>
        <small>Provider participation, API approval, rate limits, and display rules vary. A public API key alone may not provide search access.</small>
      </section>
    </section>
  );
}
