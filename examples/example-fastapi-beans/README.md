# Example service (FastAPI, `@bean`)

A small Python service that shows how an Allgreen service is put together. The directory is `examples/example-fastapi-beans`. The catalog name on a stand is still `example`.

## What to look at

- `main.py` puts this directory on `sys.path`, and the SDK checkout too when you run it from this repository. Then it asks the IoC container for `ExampleApp`.
- `app.py` is the `@bean` application. The `counter` field is why the background thread exists: the container creates every field.
- `frontend/server.py` builds a FastAPI app and calls `InfraFastAPISupport.mount`. That one call adds `/healthcheck`, error handling, request logging, and, because `infra.webui_on` is true, the admin UI.
- `frontend/home.py` is the product body of that admin. It is a `MainContent` bean registered after `adminui` bootstrap, so the home page shows Start and Stop instead of the default gallery. The buttons call the same `Counter` the HTTP routes use.
- `backend/counter.py` is a `@threaded` loop. While the counter is started it moves from 1 to 100 and back to 1, once every 10 seconds, and records a moment. Moments live in Redis. `/healthcheck` warns when the moment is older than 10 seconds. The warning text is `Counter has not been updated for 10 seconds`.
- `backend/pulse.py` registers its own check, `example_pulse`, on the same health object. For five minutes the output starts with `warning:` and the check still passes. The next five minutes the output is a plain healthy message. Then it repeats. The clock starts when the process starts. `POST /killme` stops that cycle: the check returns false and the message you sent, so the service is asking to be restarted. Restart the process to clear it.
- `backend/status_demo.py` writes a `demo-interval` moment every 30 minutes, from midnight today through the end of tomorrow. Slots still ahead are waiting. Each slot the clock has already reached takes the next final status: success, then error, then overdue. The card title stays `demo-interval`. The old single interval mark and the daily status-cycle steps are removed on startup.
- `backend/cron_demo.py` registers one cron moment, `30 8,14,21 * * *` (08:30, 14:30, and 21:30 every day). The checklist draws each fire from today through the next week. A fire still ahead is waiting. A fire the clock has reached is success, except the second fire from local midnight today, which stays missed.
- `moments` in `config.yml` turns registration on or off: `interval` (the counter), `calendar` (the 30-minute card), and `cron`. A false value removes that kind and stops writing it. Omitted keys stay on.
- `materials/paas/` is the published file set. `InfraFastAPISupport` mounts `PaasFastAPISupport`, which serves that directory at `GET /paas/files` and `GET /paas/files/{path}` with no sign-in. serviceapi copies those bytes into S3 about once a minute. The service page then lists them under Files. `overview.txt` and `notes/counter.txt` are the sample.

## HTTP

| Method | Path | What it does |
| --- | --- | --- |
| POST | `/counter/start` | Start the counter and record the moment |
| POST | `/counter/stop` | Stop the counter. After 10 seconds `/healthcheck` shows the warning |
| GET | `/healthcheck` | Readiness, overdue moments, and `example_pulse` (5 minutes warning, 5 minutes healthy) |
| POST | `/killme` | Optional JSON `{"msg": "..."}`. `example_pulse` then fails with that phrase until the process restarts |
| GET | `/` | Admin UI. Sign in with an Allgreen username and PIN (permission `service_adminui`), or with a local account added on the Users page. Home has Start and Stop for the counter |
| GET | `/paas/files` | JSON list of `materials/paas`: name, size, sha256 |
| GET | `/paas/files/{path}` | One file from that directory |

## Run

From the repository root, with Redis on `localhost:6379`:

```bash
python3.12 -m pip install ".[examples]"
cd examples/example-fastapi-beans
cp config.template.yml config.yml
python3.12 main.py
```

The process listens on port 8090. On a stand, register this service in the catalog so Allgreen can call its URL. The user `admin` needs the role `admin` on it.
