import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import TripIntelligence from "./TripIntelligence.jsx";

afterEach(cleanup);

it.each([false, true])("distinguishes planner insights from attraction provenance (OSM: %s)", (sourceBacked) => {
  render(<TripIntelligence plan={{ itineraryExplanation: { sourceBacked } }} />);
  expect(screen.getByText("PLANNER-DERIVED")).toBeTruthy();
  expect(screen.queryByText("SOURCE-BACKED")).toBeNull();
  fireEvent.click(screen.getByText("View planning insights"));
  expect(screen.getByText(sourceBacked
    ? "Selected places are source-backed OpenStreetMap records."
    : "Selected places use the available editorial catalogue.")).toBeTruthy();
});
