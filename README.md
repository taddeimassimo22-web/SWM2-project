# audfprint Web Wrapper — Checkpoint 3

## Project overview and architecture

The main Flask service provides a browser interface and owns all `audfprint` commands and persistent fingerprint databases. A second, stateless Flask service analyzes the text output of `audfprint match`. The services exchange JSON over HTTP on Compose's private network. The insights service receives only output text and request context; it has no database code, database mount, or shared filesystem volume.

```text
                         Docker Compose shared network
┌────────────────────────┐       HTTP + JSON        ┌──────────────────────────────┐
│ app container          │ ─── POST /analyze ─────> │ insights-service container  │
│ root Dockerfile         │ <── analysis JSON ────── │ services/.../Dockerfile      │
│ app image               │                          │ insights-service image       │
│ Flask + web UI + CLI   │                          │ Flask, stateless             │
│ /data volume attached  │                          │ NO DB volume                  │
└──────────┬─────────────┘                          └──────────────────────────────┘
           │
           └── audfprint CLI reads/writes fingerprints
               /data (named volume mounted only here)

Host :5000 -> app container :5000
Host 127.0.0.1:5001 -> insights-service :5001 (for direct health/API checks)
```

### Service responsibilities

- **Main service (`app.py`, `common/`, `templates/`, `static/`)**: serves the browser interface; handles `new`, `add`, `match`, `list`, and `remove`; sanitizes inputs; invokes `audfprint` with argument lists; owns the database volume; and calls the insights service for match analysis.
- **Insights service (`services/insights_service/`)**: classifies match output as `strong_match`, `possible_match`, `weak_match`, `no_match`, or `unparsed`, computes a deterministic hash-count ratio when available, and returns a short summary and diagnostics. It needs no database because all analysis inputs arrive in the request body.

## Checkpoint 3 HTTP/JSON contract

The main service sends `Content-Type: application/json` to `POST ${MICROSERVICE_URL}/analyze` with a configurable timeout.

Request:

```json
{
  "output": "Matched query.wav 5.573 sec as song.wav at 50.085 sec with 8 of 9 hashes",
  "query_filename": "query.wav",
  "context": "Optional client note"
}
```

Response:

```json
{
  "status": "ok",
  "analysis": {
    "classification": "strong_match",
    "confidence": 0.889,
    "matched_track": "song.wav",
    "offset_seconds": 50.085,
    "matched_hashes": 8,
    "total_hashes": 9,
    "summary": "query.wav likely matches song.wav at 50.085s (8/9 consistent hashes).",
    "diagnostics": ["..."]
  }
}
```

The confidence value is a deterministic ratio from audfprint's reported hash counts, not a calibrated probability. Missing output/body fields return 400; invalid field types return 422. If the service times out, is unavailable, or returns a non-success status, the main API responds with a JSON 502 error instead of crashing.

## Product backlog

- As a maintainer, I want to create a fingerprint database, so that I can initialize a collection.
- As a maintainer, I want to add tracks to a database, so that the collection recognizes more recordings.
- As a listener, I want to match a query clip against the database, so that I can identify its source recording.
- As a listener, I want a readable analysis of match evidence, so that I can understand audfprint's result.
- As a maintainer, I want to list and remove stored tracks, so that I can manage a database.
- As an operator, I want the API and stateless analyzer in separate containers, so that the analyzer has no database access.

## Round 1 and Checkpoint 3 scope

**Implemented:** browser UI at `/`; `GET /health`; `POST /api/new`, `/api/add`, `/api/match`, `/api/list`, `/api/remove`; database and filename validation; temporary upload cleanup; subprocess timeouts and error handling; deterministic match insights over HTTP/JSON; separate Dockerfiles; health checks; Compose orchestration; persistent database volume on the main service only; pytest coverage.

**Deferred:** authentication, asynchronous jobs/progress, LLM-backed summaries, and production deployment settings.

Uploaded tracks are assigned unique safe identifiers based on their sanitized filenames. The `list` response shows those stored identifiers; pass one or more identifiers in the `filenames` array to remove them.

## Quickstart

From the project directory:

```sh
docker compose up --build
```

Open [http://localhost:5000](http://localhost:5000) for the browser interface. Select an action, enter a database name, and choose an audio file when the action needs one. `list` and `remove` use database entries; for `remove`, copy the stored track identifier shown by `list`.

Check both service health endpoints:

```sh
curl http://localhost:5000/health
curl http://localhost:5001/health
```

Create a database, add another track, then match an excerpt. Replace the sample paths with local audio files:

```sh
curl -X POST http://localhost:5000/api/new \
  -F 'dbase=demo.pklz' -F 'file=@./song-one.mp3'

curl -X POST http://localhost:5000/api/add \
  -F 'dbase=demo.pklz' -F 'file=@./song-two.mp3'

curl -X POST http://localhost:5000/api/match \
  -F 'dbase=demo.pklz' -F 'file=@./query-clip.mp3'
```

The match response includes `result.audfprint` and `result.insights`. The main service makes the HTTP/JSON call itself. To check the insights endpoint directly:

```sh
curl -X POST http://localhost:5001/analyze \
  -H 'Content-Type: application/json' \
  -d '{"output":"Matched query.wav 5.573 sec as song.wav at 50.085 sec with 8 of 9 hashes","query_filename":"query.wav"}'
```

List database entries and remove one using its listed identifier:

```sh
curl -X POST http://localhost:5000/api/list \
  -H 'Content-Type: application/json' -d '{"dbase":"demo.pklz"}'

curl -X POST http://localhost:5000/api/remove \
  -H 'Content-Type: application/json' \
  -d '{"dbase":"demo.pklz","filenames":["upload_0123456789ab_song-two.mp3"]}'
```

## Configuration

- `DATA_DIR` defaults to `./data` and is `/data` in Compose. Only the main service mounts the named `audfprint-data` volume there.
- `UPLOAD_DIR` defaults to `./uploads`; request audio is staged in a temporary directory and removed after CLI processing.
- `AUDFPRINT_COMMAND` defaults to `python /opt/audfprint/audfprint.py`.
- `COMMAND_TIMEOUT` defaults to 300 seconds; `MAX_UPLOAD_BYTES` defaults to 100 MiB.
- `MICROSERVICE_URL` defaults to `http://insights-service:5001`; `MICROSERVICE_TIMEOUT` defaults to 5 seconds.

## Tests and verification

Run the unit tests locally:

```sh
python -m pip install -r requirements.txt
pytest
```

The tests mock audfprint and HTTP client responses. They do not need real audio, ffmpeg, or a running Compose stack. Compose health checks verify both containers at runtime. The CLI syntax for `match`, `list`, and `remove` was checked against the [upstream audfprint CLI](https://github.com/dpwe/audfprint/blob/master/audfprint.py); ingestion and match audio decoding use `ffmpeg` as documented in the [upstream README](https://github.com/dpwe/audfprint/blob/master/README.md).
