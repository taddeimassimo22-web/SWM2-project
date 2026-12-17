# audfprint Web Wrapper

## Project overview and architecture

A small Flask API around the upstream `audfprint` audio fingerprinting CLI. Flask handles HTTP and JSON; `common.py` validates input, creates safe CLI argument lists, runs audfprint, and removes temporary uploads. Docker packages Python, audfprint, and ffmpeg, with a persistent database volume.

```text
Client --HTTP--> Flask API (app.py) --dispatch--> common.py --subprocess argv--> audfprint
                                                     |                         |
                                                     +---- mounted /data <-----+
Docker Compose: Python + Flask + audfprint + ffmpeg; persistent named volume
```

## Product backlog

- As a maintainer, I want to add an uploaded audio track to a fingerprint database, so that later queries can identify it.
- As a maintainer, I want to create a database from an uploaded track, so that I can initialize a collection before adding more audio.
- As a client, I want to match an audio excerpt against a database, so that I can identify the source recording.
- As a maintainer, I want to list and remove database entries, so that I can manage stored fingerprints.
- As an operator, I want persistent database storage, so that fingerprints survive container restarts.
- As an operator, I want a health endpoint, so that I can check API availability.

## Round 1 MVP scope

**Must have and implemented:** `GET /health`; extensible `POST /api/<action>` dispatch; `add` and `new` actions accepting multipart audio and `dbase`; input validation; safe database paths; temporary upload cleanup; subprocess timeout and error handling; Docker packaging and persistent storage; unit tests.

**Deferred:** `match`, `list`, `remove`, authentication, asynchronous jobs, progress reporting, database browsing UI, and production deployment configuration.

`add` appends to an existing audfprint database. Use `new` once to initialize a database. Both actions are registered in `common.ACTION_HANDLERS`.

## Quickstart

Build and run the API:

```sh
docker compose up --build
```

Health check:

```sh
curl http://localhost:5000/health
```

Initialize a database, then add additional audio:

```sh
curl -X POST http://localhost:5000/api/new \
  -F 'dbase=demo.pklz' -F 'file=@./song-one.mp3'

curl -X POST http://localhost:5000/api/add \
  -F 'dbase=demo.pklz' -F 'file=@./song-two.mp3'
```

JSON requests are supported for future actions that do not need a file, for example:

```sh
curl -X POST http://localhost:5000/api/match \
  -H 'Content-Type: application/json' \
  -d '{"dbase":"demo.pklz"}'
```

Currently `match` is intentionally unregistered and returns 404.

## API responses

Successful actions return 201 with `status`, `action`, `dbase`, and `result`. Invalid request input returns 400, unknown actions 404, audfprint failures 422, and oversized uploads 413. `/health` returns 200. Database names are single safe filenames under `DATA_DIR`; uploads use multipart field `file`.

## Configuration

`DATA_DIR` defaults to `./data`; `UPLOAD_DIR` defaults to `./uploads`; `AUDFPRINT_COMMAND` defaults to `python /opt/audfprint/audfprint.py`; `COMMAND_TIMEOUT` defaults to 300 seconds; and `MAX_UPLOAD_BYTES` defaults to 100 MiB. Compose mounts the named `audfprint-data` volume at `/data`.

## Tests

```sh
python -m pip install -r requirements.txt
pytest
```

Tests mock subprocess execution, so they do not require ffmpeg or sample audio. The container installs `ffmpeg` and the Python dependencies listed by upstream audfprint. The verified CLI syntax for ingestion is `audfprint.py add --dbase <database> <file>`; initialization uses `new --dbase <database> <file>`. See the [upstream README](https://github.com/dpwe/audfprint/blob/master/README.md) and [upstream requirements](https://github.com/dpwe/audfprint/blob/master/requirements.txt).
