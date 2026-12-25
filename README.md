# TravelMind

TravelMind is a React/Vite and FastAPI application that creates deterministic trip outlines and illustrative INR budget estimates for a small static catalogue of Indian destinations.

The itinerary planner supports exactly seven destinations: Jaipur, Delhi, Agra, Goa, Manali, Udaipur, and Varanasi. Explore India is separate: it searches the imported, source-attributed OpenStreetMap place database nationwide, including accommodation records where available. A place found in Explore is not automatically a supported itinerary destination.


### Prerequisites

- Python 3.11 or newer
- Node.js and npm

### Backend

```powershell
cd backend
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The API is available at `http://127.0.0.1:8000`; OpenAPI documentation is at `http://127.0.0.1:8000/docs`.

Backend environment configuration is optional for local development. The assistant works in limited rule-based fallback mode when no Groq key is configured.

To enable the conversational AI after you receive your own Groq API key:

1. From the project root, copy the example configuration:
   ```powershell
   Copy-Item backend\.env.example backend\.env
   ```
2. Open `backend\.env` and set `GROQ_API_KEY` to your key. Keep the key only in this backend file; never put it in `frontend\.env`, source code, or a commit.
3. Keep `GROQ_MODEL=openai/gpt-oss-120b` and the provided Groq URL unless you intentionally need different provider configuration.
4. Restart the backend. Its `/health` response reports `aiAvailable`; it never returns the key.

`backend\.env` is ignored by git. `CORS_ORIGINS` can be set in this file if needed. By default, local localhost and 127.0.0.1 frontend ports are allowed.

### Import OpenStreetMap PBF data (manual operation)

The backend includes a streaming importer for tourism-relevant nodes, ways, and supported relation areas. It is never run during FastAPI startup. Importing the complete India extract may take substantial time and requires disk space for the PBF, the temporary node-location index, and the SQLite database.

Keep the downloaded source and index outside the repository. For example, create `D:\TravelMindData` and download the free India extract from [Geofabrik](https://download.geofabrik.de/asia/india-latest.osm.pbf):

```powershell
New-Item -ItemType Directory -Force D:\TravelMindData\work
Invoke-WebRequest `
  -Uri https://download.geofabrik.de/asia/india-latest.osm.pbf `
  -OutFile D:\TravelMindData\india-latest.osm.pbf
```

Install the pinned parser dependency from the backend directory:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`osmium==4.3.2` (pyosmium/libosmium) is the streaming parser. A CPython 3.13 Windows wheel is available. On platforms without a compatible wheel, installation may build native code; pyosmium's documented Debian/Ubuntu prerequisites are `build-essential`, `cmake`, `libexpat1-dev`, `zlib1g-dev`, and `libbz2-dev`.

First validate a bounded sample without creating or changing the place database:

```powershell
.\.venv\Scripts\python.exe -m app.tools.import_osm `
  --input "D:\TravelMindData\india-latest.osm.pbf" `
  --dry-run --limit 100000 `
  --report "D:\TravelMindData\dry-run-report.json" `
  --work-dir "D:\TravelMindData\work"
```

Run the full import only after reviewing the dry-run report:

```powershell
.\.venv\Scripts\python.exe -m app.tools.import_osm `
  --input "D:\TravelMindData\india-latest.osm.pbf" `
  --batch-size 1000 `
  --report "D:\TravelMindData\india-import-report.json" `
  --work-dir "D:\TravelMindData\work"
```

The importer upserts into the SQLite place store at `backend\travelmind.db` by default; `--database` can select another path. A run with `--limit` is partial and is not a substitute for the full import. The importer creates a unique `travelmind-osm-index-*` directory under the selected work directory (or the system temporary directory); remove that directory after the importer process has exited and released its files. The PBF and work directories are excluded by `.gitignore` (`*.pbf`, `/osm-data/`, and `/osm-import-work/`), but external storage is still recommended.

For a faster bounded development run, `--limit` stops after the requested source-entity callbacks and skips the full node-location index and multipolygon assembly. In that mode ways without coordinates are rejected and retained relations may lack coordinates. Use `--dry-run --limit ...` for smoke testing; use a full run to populate data with way/relation centroids.

The data is © OpenStreetMap contributors and is made available under the Open Database License (ODbL). Attribute OpenStreetMap when using the data and review ODbL share-alike requirements before redistributing a derivative database. OSM data is community-contributed and does not guarantee tourism accuracy, current operation, opening hours, or prices. The importer only copies source-backed tags and does not generate descriptions, ratings, costs, durations, or popularity values.

### Frontend

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

Open the Vite URL printed by the dev server, usually `http://localhost:5173`. The frontend defaults to `http://127.0.0.1:8000` as the API base. Set `VITE_API_URL` in `frontend/.env` to use another backend URL.

### Explore imported places

The Explore section reads from the SQLite place database through the read-only `/api/places` endpoints. It supports place-name/alternate-name search, state and category filters, pagination, and source-backed record details. It does not substitute the separate trip-planning attraction catalogue when the place database is empty or unavailable. Imported OpenStreetMap records are attributed to OpenStreetMap contributors; their presence does not guarantee that a place is currently operating or that its details are complete or accurate.

## Validation

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m compileall -q app tests

cd ..\frontend
npm.cmd run test
npm.cmd run lint
npm.cmd run build
```

## Current status

- The attraction catalogue is static and unverified editorial seed data.
- Trip ranking and itinerary allocation are deterministic heuristics, not live route or travel optimization.
- The assistant has a Groq provider integration using `openai/gpt-oss-120b`; without `GROQ_API_KEY`, it clearly reports that AI is unavailable and uses the limited rule-based fallback.
- AI conversation history is held in the current frontend session and sent with each request (up to 12 messages); it is lost on refresh and is not stored on the backend.
- Structured AI actions are validated and applied to the existing trip request, then the existing planner recalculates the itinerary, budget, and feasibility. The LLM does not generate an itinerary.
- Price search results are illustrative demo data, not live provider quotes.
- Manual quotes and price watches are stored in browser `localStorage`.
- Trip plans are not persisted by the planning API. The included SQLite place repository is populated with imported OSM records used by Explore, nearby discovery, and source-backed accommodation recommendations. The original PBF and importer are not needed for normal runtime.

