# allgreen-sdk-beans

Python library for a service that talks to an Allgreen stand. One install brings the SDK and the `mybootstrap_*` packages it is built on.

Import it as `src.allgreen`. The admin shell is `src.allgreen.adminui`.

Author: [Anton Itskovich](https://github.com/itskovichanton/)

## Install

```bash
python3.12 -m pip install allgreen-sdk-beans
```

The examples in this repository also need `fastcore`:

```bash
python3.12 -m pip install "allgreen-sdk-beans[examples]"
```

From a checkout, before the package is on PyPI:

```bash
python3.12 -m pip install ".[examples]"
```

That command builds a wheel. The build clones these repositories and copies their packages into the wheel, so they are not installed from PyPI:

| Repository | Package inside the wheel |
| --- | --- |
| [pycore](https://github.com/itskovichanton/pycore) | `src.mybootstrap_core_itskovichanton` |
| [pyioc](https://github.com/itskovichanton/pyioc) | `src.mybootstrap_ioc_itskovichanton` |
| [pymvc](https://github.com/itskovichanton/pymvc) | `src.mybootstrap_mvc_itskovichanton` |
| [pymvc-fastapi](https://github.com/itskovichanton/pymvc-fastapi) | `src.mybootstrap_mvc_fastapi_itskovichanton` |
| [pyauth](https://github.com/itskovichanton/pyauth) | `src.mybootstrap_pyauth_itskovichanton` |

Third-party libraries (`fastapi`, `redis`, `flet`, and the rest) are ordinary dependencies and come from PyPI.

`examples/` is not installed. It stays in the source tree.

## What you get

- `infra_middleware` mounts health, CORS, the HTTP log, paas files, and, when `infra.webui_on` is true, the admin UI
- `jwt` signs and checks PIN tokens (`jwt-generator.secret`)
- `db.peewee_log` writes each SQL statement to the service log
- `apis.alerts` posts to the alerts service (`alerts.url`)
- `err_sink` forwards 5xx responses to RabbitMQ when `infra.err_queue_url` is set
- `adminui` is the Flet admin shell: login, logs, files, users

A service still needs its own `main.py`, `@bean` application, and `config.yml`. Point `alerts.url`, Redis, `adminapi.url`, and `infra.err_queue_url` at the stand, and register the service in the Allgreen catalog so the stand can call its URL.

## Examples

| Directory | What it shows |
| --- | --- |
| [examples/example-fastapi-beans](examples/example-fastapi-beans/README.md) | FastAPI service: counter, healthcheck, admin home, files in `materials/paas` |
| [examples/adminui](examples/adminui/README.md) | The admin shell by itself on port 8550 |

## Publish

The workflow `.github/workflows/release.yml` runs on a tag `v*`. It builds the wheel and uploads it to PyPI with a trusted publisher. Before the first tag:

1. Create the project `allgreen-sdk-beans` on [pypi.org](https://pypi.org). The account needs two-factor authentication.
2. Add a trusted publisher: owner `itskovichanton`, repository of this checkout, workflow `release.yml`, environment `pypi`.
3. Create the GitHub environment `pypi` on the repository.
4. Set the same version in `pyproject.toml` and push a tag, for example `v0.0.1`. PyPI keeps every version; the next release needs a new number.

A local check before tagging:

```bash
python3.12 -m pip install build
python3.12 -m build
python3.12 -m venv .venv
.venv/bin/pip install dist/allgreen_sdk_beans-*.whl
.venv/bin/python -c "import src.allgreen.infra_middleware, src.mybootstrap_ioc_itskovichanton.ioc"
```
