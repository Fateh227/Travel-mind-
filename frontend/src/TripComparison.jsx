import "./TripComparison.css";
import { formatApproximateMoney, formatExactMoney } from "./formatters.js";

const norm = (value) => String(value || "").trim().toLowerCase();
function attractions(plan) {
  return (plan?.itinerary || []).flatMap((day) => (day.attractions || []).map((item) => item.name)).filter(Boolean);
}
function changedDays(original, revised) {
  const days = Math.max(original?.itinerary?.length || 0, revised?.itinerary?.length || 0);
  return Array.from({ length: days }, (_, index) => {
    const before = (original?.itinerary?.[index]?.attractions || []).map((item) => norm(item.name));
    const after = (revised?.itinerary?.[index]?.attractions || []).map((item) => norm(item.name));
    return JSON.stringify(before) !== JSON.stringify(after) ? index + 1 : null;
  }).filter(Boolean);
}

export default function TripComparison({ original, revised }) {
  if (!original || !revised) return null;
  const before = attractions(original);
  const after = attractions(revised);
  const beforeSet = new Set(before.map(norm));
  const afterSet = new Set(after.map(norm));
  const added = after.filter((name) => !beforeSet.has(norm(name)));
  const removed = before.filter((name) => !afterSet.has(norm(name)));
  const daysChanged = changedDays(original, revised);
  const changed = JSON.stringify(original.trip) !== JSON.stringify(revised.trip) || added.length > 0 || removed.length > 0 || daysChanged.length > 0;
  const values = (plan) => ({
    budget: plan.budgetSummary?.plannedBudget,
    estimate: plan.budgetSummary?.estimatedTotal ?? plan.summary?.totalBudget,
    feasibility: plan.budgetAssessment?.label || plan.feasibility?.status || "Unavailable",
    count: attractions(plan).length,
    days: plan.summary?.totalDays ?? plan.itinerary?.length,
  });
  const rows = [
    ["User budget", values(original).budget == null ? "Not provided" : formatExactMoney(values(original).budget), values(revised).budget == null ? "Not provided" : formatExactMoney(values(revised).budget)],
    ["Estimated cost", formatApproximateMoney(values(original).estimate), formatApproximateMoney(values(revised).estimate)],
    ["Feasibility", values(original).feasibility, values(revised).feasibility],
    ["Selected attractions", values(original).count, values(revised).count],
    ["Travel pace", original.trip?.travelPace || "Not provided", revised.trip?.travelPace || "Not provided"],
    ["Trip duration", `${values(original).days} day(s)`, `${values(revised).days} day(s)`],
  ];
  return (
    <section className="trip-comparison" aria-labelledby="trip-comparison-title">
      <div className="trip-comparison-heading"><div><h3 id="trip-comparison-title">Original trip vs current trip</h3><p>Compare the first itinerary you generated with your current plan.</p></div><span className={changed ? "comparison-state changed" : "comparison-state"}>{changed ? "CHANGED" : "NO CHANGE"}</span></div>
      <div className="comparison-table-wrap" tabIndex={0} role="region" aria-label="Trip comparison table"><table><thead><tr><th>Actual value</th><th>Original trip</th><th>Current trip</th></tr></thead><tbody>{rows.map(([label, oldValue, newValue]) => <tr key={label}><th>{label}</th><td>{oldValue}</td><td>{newValue}</td></tr>)}</tbody></table></div>
      <div className="comparison-differences"><div><strong>What changed and why?</strong><p>{changed ? "The updated column reflects only backend-controlled replanning results." : "No itinerary changes were needed."}</p></div><div><span>Added</span><p>{added.length ? added.join(", ") : "None confirmed"}</p></div><div><span>Removed</span><p>{removed.length ? removed.join(", ") : "None confirmed"}</p></div><div><span>Days changed</span><p>{daysChanged.length ? daysChanged.map((day) => `Day ${day}`).join(", ") : "None confirmed"}</p></div></div>
      <p className="comparison-estimate-note">Costs are estimates from the planner, not confirmed prices.</p>
    </section>
  );
}
