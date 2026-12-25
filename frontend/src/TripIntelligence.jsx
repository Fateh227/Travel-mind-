import "./TripIntelligence.css";

function statusLabel(value) {
  return String(value || "unavailable").replaceAll("_", " ");
}

export default function TripIntelligence({ plan }) {
  if (!plan) return null;
  const intelligence = plan.intelligence || {};
  const explanation = plan.itineraryExplanation || {};
  const cards = [
    ["Budget", intelligence.budget],
    ["Your interests", intelligence.preferenceAlignment],
    ["Schedule", intelligence.scheduleBalance],
  ];
  return (
    <section className="trip-intelligence" aria-labelledby="trip-intelligence-title">
      <div className="trip-intelligence-heading">
        <div>
          <span className="section-label">YOUR TRIP INSIGHTS</span>
          <h3 id="trip-intelligence-title">Why this trip works for you</h3>
          <p>Three plain-language summaries based on your budget, interests, and the generated schedule.</p>
        </div>
        <span className="intelligence-mark">PLANNER-DERIVED</span>
      </div>
      <div className="intelligence-grid">
        {cards.map(([title, card]) => (
          <article className="intelligence-card" key={title}>
            <span>{title}</span>
            <strong>{card?.label || "Unavailable"}</strong>
            <small>{card?.detail || "This signal could not be computed from the available plan data."}</small>
            <em>{statusLabel(card?.status)}</em>
          </article>
        ))}
      </div>
      <details className="why-itinerary">
        <summary>View planning insights</summary>
        <div className="why-columns">
          <div><strong>Budget feasibility</strong><ul><li>{explanation.budget || "Budget assessment unavailable."}</li><li>{explanation.costNote || "Cost coverage is unavailable."}</li></ul></div>
          <div><strong>Preferences and schedule</strong><ul>{(explanation.preferenceInfluences || []).map((item) => <li key={item}>{item}</li>)}{(explanation.constraintsApplied || []).map((item) => <li key={item}>{item}</li>)}</ul></div>
          <div><strong>Why This Itinerary?</strong><ul><li>{intelligence.dataConfidence?.detail || "Data provenance is unavailable."}</li><li>{explanation.sourceBacked ? "Selected places are source-backed OpenStreetMap records." : "Selected places use the available editorial catalogue."}</li></ul></div>
        </div>
      </details>
    </section>
  );
}
