import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import ReadyTrip from "./ReadyTrip.jsx";
import { itineraryFor, READY_TRIPS, readyTripImage } from "./content/readyTrips.js";

afterEach(cleanup);

function ReadyTripHarness({ initialRoute = "#/ready" }) {
  const [route, setRoute] = useState(initialRoute);
  return <ReadyTrip route={route} onNavigate={(path) => setRoute(`#/${path}`)} />;
}

describe("Ready Trips data", () => {
  it("contains 25 unique destinations and complete two- and three-day schedules", () => {
    expect(READY_TRIPS).toHaveLength(25);
    expect(new Set(READY_TRIPS.map((item) => item.id)).size).toBe(25);
    expect(new Set(READY_TRIPS.map((item) => item.slug)).size).toBe(25);
    for (const destination of READY_TRIPS) {
      expect(destination.introduction.length).toBeGreaterThan(100);
      expect(destination.tagline.length).toBeGreaterThan(10);
      expect(destination.sources.length).toBeGreaterThan(0);
      expect(itineraryFor(destination, 2)).toHaveLength(2);
      expect(itineraryFor(destination, 3)).toHaveLength(3);
      expect(destination.practicalTips.length).toBeGreaterThan(0);
      for (const day of [...destination.twoDay, ...destination.threeDay]) {
        expect(day.title.length).toBeGreaterThan(8);
        expect(day.overview.length).toBeGreaterThan(25);
        for (const period of ["morning", "afternoon", "evening"]) {
          expect(day[period].title.length).toBeGreaterThan(5);
          expect(day[period].description.length).toBeGreaterThan(50);
          expect(day[period].visitorTips.length).toBeGreaterThan(10);
        }
        expect(day.practicalTips.length).toBeGreaterThan(10);
        expect(day.alternative.length).toBeGreaterThan(15);
        expect(day.summary.length).toBeGreaterThan(15);
      }
      expect(readyTripImage(destination) === null || readyTripImage(destination).verified).toBe(true);
    }
  });

  it("keeps nearby destinations distinct and provides current supported durations", () => {
    const bySlug = Object.fromEntries(READY_TRIPS.map((item) => [item.slug, item]));
    expect(bySlug["mcleod-ganj"].twoDay[0].title).not.toBe(bySlug.dharamshala.twoDay[0].title);
    expect(bySlug.rishikesh.twoDay[0].title).not.toBe(bySlug["rishikesh-haridwar"].twoDay[0].title);
    expect(itineraryFor(bySlug.udaipur, 2)).toHaveLength(2);
    expect(itineraryFor(bySlug.udaipur, 3)).toHaveLength(3);
    expect(itineraryFor(bySlug.udaipur, 4)).toBeNull();
  });
});

describe("Ready Trips interactions", () => {
  it("shows the complete destination gallery and opens a selected itinerary", () => {
    render(<ReadyTripHarness />);
    expect(screen.getByRole("heading", { name: "Your next adventure is already planned." })).toBeTruthy();
    expect(screen.getAllByRole("article")).toHaveLength(25);
    const udaipur = screen.getByRole("heading", { name: "Udaipur" }).closest("article");
    fireEvent.click(within(udaipur).getByRole("button", { name: "View 2-Day Trip" }));
    expect(screen.getByRole("heading", { name: "Royal Udaipur and Lake Pichola" })).toBeTruthy();
    expect(screen.getByRole("navigation", { name: "Jump to itinerary day" }).querySelectorAll("button")).toHaveLength(2);
  });

  it("searches by region and applies category filters", () => {
    render(<ReadyTripHarness />);
    fireEvent.change(screen.getByRole("searchbox", { name: "Search by place, state or interest" }), { target: { value: "kerala" } });
    expect(screen.getAllByRole("article")).toHaveLength(2);
    expect(screen.getByRole("heading", { name: "Munnar" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Heritage" }));
    expect(screen.queryByRole("heading", { name: "Munnar" })).toBeNull();
    expect(screen.getByText("No destinations match that search")).toBeTruthy();
  });

  it("switches duration, supports day links, and handles unknown routes", () => {
    const { rerender } = render(<ReadyTripHarness initialRoute="#/ready/mcleod-ganj/2" />);
    expect(screen.getByRole("navigation", { name: "Jump to itinerary day" }).querySelectorAll("button")).toHaveLength(2);
    const scrollIntoView = vi.fn();
    document.getElementById("ready-trip-day-2").scrollIntoView = scrollIntoView;
    fireEvent.click(screen.getByRole("button", { name: /Day 2/ }));
    expect(scrollIntoView).toHaveBeenCalledWith({ behavior: "smooth", block: "start" });
    fireEvent.click(screen.getByRole("button", { name: "3 Days" }));
    expect(screen.getByRole("heading", { name: "Dharamkot and mountain reflection" })).toBeTruthy();
    rerender(<ReadyTrip route="#/ready/not-a-place/2" onNavigate={() => {}} />);
    expect(screen.getByRole("heading", { name: "That Ready Trip isn't here." })).toBeTruthy();
  });
});
