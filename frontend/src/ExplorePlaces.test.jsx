import { useState } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ExplorePlaces from "./ExplorePlaces.jsx";
import { apiRequest } from "./api.js";

vi.mock("./api.js", () => ({
  apiRequest: vi.fn(),
}));

const firstPlace = {
  id: "osm-node-11",
  name: "Old Fort",
  alternate_names: ["Purana Qila"],
  state: "Delhi",
  city: "New Delhi",
  district: null,
  latitude: 28.61,
  longitude: 77.24,
  category: "historic_monument",
  subcategory: "fort",
  record_type: "node",
  quality_completeness: 0.8,
  source: {
    source_name: "OpenStreetMap",
    attribution: "© OpenStreetMap contributors",
    source_url: "https://www.openstreetmap.org/node/11",
  },
};

const secondPlace = { ...firstPlace, id: "osm-node-12", name: "Second Fort" };
const placeDetail = {
  ...firstPlace,
  description: null,
  opening_hours: null,
  website: null,
  source_identifier: "node/11",
  license: "ODbL-1.0",
};

function configureApi({ results = [firstPlace], total = results.length, detail = placeDetail } = {}) {
  apiRequest.mockImplementation((path) => {
    if (path === "/api/places/categories") {
      return Promise.resolve({
        items: [{ category: "historic_monument", count: 25 }],
      });
    }
    if (path.startsWith("/api/places/destinations/states")) {
      return Promise.resolve({
        items: [{ name: "Delhi", place_count: 25 }],
      });
    }
    if (path.startsWith("/api/places?")) {
      const offset = Number(new URLSearchParams(path.split("?")[1]).get("offset") || 0);
      return Promise.resolve({
        items: offset ? [secondPlace] : results,
        total,
        limit: 20,
        offset,
        has_more: offset + 1 < total,
      });
    }
    if (path === `/api/places/${firstPlace.id}`) return Promise.resolve(detail);
    throw new Error(`Unexpected API request: ${path}`);
  });
}

function renderExplore(initialQuery = "") {
  function ExploreHarness() {
    const [query, setQuery] = useState(initialQuery);
    return <ExplorePlaces query={query} onQueryChange={setQuery} />;
  }

  return render(<ExploreHarness />);
}

describe("ExplorePlaces", () => {
  beforeEach(() => {
    configureApi();
  });

  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("shows imported place data and applies state and category filters", async () => {
    renderExplore();
    expect(await screen.findByRole("heading", { name: "Old Fort" })).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Filter by state"), {
      target: { value: "Delhi" },
    });
    fireEvent.change(screen.getByLabelText("Filter by category"), {
      target: { value: "historic_monument" },
    });

    await waitFor(() => {
      expect(apiRequest).toHaveBeenCalledWith(
        expect.stringContaining("state=Delhi&category=historic_monument"),
        expect.objectContaining({ signal: expect.any(AbortSignal) }),
      );
    });
    expect(screen.getByText("Also listed as Purana Qila")).toBeTruthy();
    expect(screen.getByText("© OpenStreetMap contributors")).toBeTruthy();
  });

  it("sends a name search and displays a clear empty state", async () => {
    configureApi({ results: [], total: 0 });
    renderExplore("Hampi");

    expect(await screen.findByText("No matching places found")).toBeTruthy();
    await waitFor(() => {
      expect(apiRequest).toHaveBeenCalledWith(
        expect.stringContaining("query=Hampi"),
        expect.any(Object),
      );
    });
  });

  it("does not turn a one-character search into an unfiltered request", async () => {
    renderExplore("H");
    expect(
      await screen.findByText("Enter at least two characters to search place names."),
    ).toBeTruthy();
    expect(apiRequest).not.toHaveBeenCalledWith(
      expect.stringMatching(/^\/api\/places\?/),
      expect.any(Object),
    );
  });

  it("paginates through server results", async () => {
    configureApi({ results: [firstPlace], total: 21 });
    renderExplore();
    expect(await screen.findByRole("heading", { name: "Old Fort" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByRole("heading", { name: "Second Fort" })).toBeTruthy();
    expect(apiRequest).toHaveBeenCalledWith(
      expect.stringContaining("offset=20"),
      expect.any(Object),
    );
  });

  it("keeps settled results when the active category is selected again", async () => {
    renderExplore();
    await screen.findByRole("heading", {name: "Old Fort"});
    fireEvent.click(screen.getByRole("button", {name: "All Places"}));
    expect(screen.getByText("1 place")).toBeTruthy();
  });

  it("allows single-character source searches only after opt-in", async () => {
    renderExplore("1");
    await screen.findByText("Enter at least two characters to search place names.");
    fireEvent.click(screen.getByRole("checkbox"));
    await screen.findByRole("heading", {name: "Old Fort"});
    expect(apiRequest).toHaveBeenCalledWith(expect.stringContaining("query=1&includeLowQuality=true"), expect.anything());
  });

  it("ignores a late response after the search changes", async () => {
    let finishOldSearch;
    const normally = apiRequest.getMockImplementation();
    apiRequest.mockImplementation((path, options) => (
      path.includes("query=Old") ? new Promise((resolve) => { finishOldSearch = resolve; })
        : normally(path, options)
    ));
    renderExplore("Old");
    await waitFor(() => expect(finishOldSearch).toBeTypeOf("function"));
    fireEvent.change(screen.getByLabelText("Search place name"), { target: { value: "Fort" } });
    await screen.findByRole("heading", { name: "Old Fort" });
    await act(async () => {
      finishOldSearch({ items: [secondPlace], total: 1 });
    });
    expect(screen.queryByRole("heading", {name: "Second Fort"})).toBeNull();
    expect(screen.getByRole("heading", {name: "Old Fort"})).toBeTruthy();
  });

  it("loads source-backed detail and attribution", async () => {
    renderExplore();
    expect(await screen.findByRole("heading", { name: "Old Fort" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Details" }));

    expect(await screen.findByRole("dialog")).toBeTruthy();
    expect(await screen.findByText("ODbL-1.0")).toBeTruthy();
    expect(screen.getByText("node/11")).toBeTruthy();

    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("reports API errors without substituting legacy catalogue results", async () => {
    apiRequest.mockImplementation((path) => {
      if (path.includes("/destinations/states")) {
        return Promise.resolve({ items: [] });
      }
      if (path.endsWith("/categories")) return Promise.resolve({ items: [] });
      return Promise.reject(new Error("Place data is temporarily unavailable."));
    });

    renderExplore();
    expect(
      await screen.findByText("Place data is temporarily unavailable."),
    ).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Old Fort" })).toBeNull();
  });

  it("names the dialog while details load and after a failed request", async () => {
    let rejectDetail;
    const normally = apiRequest.getMockImplementation();
    apiRequest.mockImplementation((path, options) => path === `/api/places/${firstPlace.id}`
      ? new Promise((resolve, reject) => { rejectDetail = reject; }) : normally(path, options));
    renderExplore();
    const trigger = await screen.findByRole("button", { name: "Details" });
    trigger.focus();
    fireEvent.click(trigger);
    expect(screen.getByRole("dialog", { name: "Place details" })).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Close place details" }));
    await act(async () => rejectDetail(new Error("Details unavailable.")));
    expect(screen.getByRole("dialog", { name: "Place details" })).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toBe("Details unavailable.");
    fireEvent.keyDown(window, { key: "Escape" });
    expect(document.activeElement).toBe(trigger);
  });

  it("wraps dialog focus in both directions and restores the trigger", async () => {
    renderExplore();
    const trigger = await screen.findByRole("button", { name: "Details" });
    trigger.focus();
    fireEvent.click(trigger);
    await screen.findByText("ODbL-1.0");
    const close = screen.getByRole("button", { name: "Close place details" });
    const last = screen.getByRole("button", { name: "Cafes" });
    expect(document.activeElement).toBe(close);
    fireEvent.keyDown(window, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(last);
    fireEvent.keyDown(window, { key: "Tab" });
    expect(document.activeElement).toBe(close);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(trigger);
  });
});
