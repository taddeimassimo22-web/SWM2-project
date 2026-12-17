"""Shared, Flask-independent audfprint command construction and execution."""

import os
import re
import shlex
import subprocess
import tempfile
from pathlib import Path
from werkzeug.utils import secure_filename


DATA_DIR = Path(os.environ.get("DATA_DIR", "./data")).expanduser().resolve()
UPLOAD_DIR = Path(os.environ.get("UPLOAD_DIR", "./uploads")).expanduser().resolve()
AUDPRINT_COMMAND = shlex.split(os.environ.get("AUDFPRINT_COMMAND", "python /opt/audfprint/audfprint.py"))
COMMAND_TIMEOUT = int(os.environ.get("COMMAND_TIMEOUT", "300"))
MAX_UPLOAD_BYTES = int(os.environ.get("MAX_UPLOAD_BYTES", str(100 * 1024 * 1024)))
DBASE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
OPTION_FLAGS = {"density": "--density", "ncores": "--ncores"}


class ValidationError(ValueError):
    """Invalid or unsafe request input."""


class UnsupportedAction(LookupError):
    """Action is not registered."""


class AudfprintError(RuntimeError):
    """The audfprint subprocess failed or timed out."""


def resolve_dbase(name):
    if not isinstance(name, str) or not DBASE_PATTERN.fullmatch(name) or name in {".", ".."}:
        raise ValidationError("dbase must be a simple filename containing letters, digits, dot, underscore, or hyphen")
    root = DATA_DIR.resolve()
    path = (root / name).resolve()
    if path.parent != root:
        raise ValidationError("dbase must stay inside the configured database directory")
    return path


def _option_args(options):
    args = []
    for key, value in options.items():
        if key not in OPTION_FLAGS:
            raise ValidationError(f"unsupported option: {key}")
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise ValidationError(f"invalid value for option: {key}")
        if key == "ncores":
            try:
                if int(value) < 1:
                    raise ValueError
            except (TypeError, ValueError):
                raise ValidationError("ncores must be a positive integer") from None
        if key == "density":
            try:
                if float(value) <= 0:
                    raise ValueError
            except (TypeError, ValueError):
                raise ValidationError("density must be a positive number") from None
        args.extend([OPTION_FLAGS[key], str(value)])
    return args


def _run_add_or_new(action, dbase, upload, options):
    if upload is None or not upload.filename:
        raise ValidationError("an audio file is required in multipart field 'file'")
    filename = secure_filename(upload.filename)
    if not filename or filename in {".", ".."}:
        raise ValidationError("uploaded filename is invalid")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    db_path = resolve_dbase(dbase)
    suffix = Path(filename).suffix.lower()
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(prefix="audio-", suffix=suffix, dir=UPLOAD_DIR, delete=False) as temp:
            temp_path = Path(temp.name)
        upload.save(temp_path)
        command = [*AUDPRINT_COMMAND, action, "--dbase", str(db_path), * _option_args(options), str(temp_path)]
        try:
            completed = subprocess.run(command, capture_output=True, text=True, timeout=COMMAND_TIMEOUT, check=False)
        except subprocess.TimeoutExpired as exc:
            raise AudfprintError(f"audfprint timed out after {COMMAND_TIMEOUT} seconds") from exc
        except OSError as exc:
            raise AudfprintError(f"could not start audfprint: {exc}") from exc
        output = "\n".join(part.strip() for part in (completed.stdout, completed.stderr) if part and part.strip())
        if completed.returncode:
            raise AudfprintError(output or f"audfprint exited with status {completed.returncode}")
        return {"dbase": dbase, "result": output or "audio processed successfully"}
    finally:
        if temp_path:
            temp_path.unlink(missing_ok=True)


def add(dbase, upload, options):
    return _run_add_or_new("add", dbase, upload, options)


def new(dbase, upload, options):
    return _run_add_or_new("new", dbase, upload, options)


ACTION_HANDLERS = {"add": add, "new": new}


def dispatch(action, *, dbase=None, upload=None, options=None):
    handler = ACTION_HANDLERS.get(action)
    if handler is None:
        raise UnsupportedAction(f"unsupported action: {action}")
    if not dbase:
        raise ValidationError("dbase is required")
    return handler(dbase, upload, options or {})
