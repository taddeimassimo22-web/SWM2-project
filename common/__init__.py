"""Core audfprint command construction and execution, independent of Flask."""

import os
import re
import shlex
import subprocess
import tempfile
import uuid
from pathlib import Path

from werkzeug.utils import secure_filename

from .insights_client import InsightsServiceError, analyze_match


DATA_DIR = Path(os.environ.get("DATA_DIR", "./data")).expanduser().resolve()
UPLOAD_DIR = Path(os.environ.get("UPLOAD_DIR", "./uploads")).expanduser().resolve()
AUDFPRINT_COMMAND = shlex.split(os.environ.get("AUDFPRINT_COMMAND", "python /opt/audfprint/audfprint.py"))
COMMAND_TIMEOUT = int(os.environ.get("COMMAND_TIMEOUT", "300"))
MAX_UPLOAD_BYTES = int(os.environ.get("MAX_UPLOAD_BYTES", str(100 * 1024 * 1024)))
DBASE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
TRACK_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,254}$")
OPTION_FLAGS = {
    "density": "--density",
    "ncores": "--ncores",
    "max_matches": "--max-matches",
    "min_count": "--min-count",
}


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


def _option_args(options, *, match=False):
    args = []
    for key, value in options.items():
        if key == "context" and match:
            continue
        if key not in OPTION_FLAGS or key in {"max_matches", "min_count"} and not match:
            raise ValidationError(f"unsupported option: {key}")
        try:
            if key == "ncores":
                if isinstance(value, bool) or int(value) < 1:
                    raise ValueError
            elif key in {"max_matches", "min_count"}:
                if isinstance(value, bool) or int(value) < 1:
                    raise ValueError
            elif key == "density":
                if isinstance(value, bool) or float(value) <= 0:
                    raise ValueError
        except (TypeError, ValueError):
            raise ValidationError(f"invalid value for option: {key}") from None
        args.extend([OPTION_FLAGS[key], str(value)])
    return args


def _run_file_action(action, dbase, upload, options):
    if upload is None or not upload.filename:
        raise ValidationError("an audio file is required in multipart field 'file'")
    filename = secure_filename(upload.filename)
    if not filename or not TRACK_PATTERN.fullmatch(filename):
        raise ValidationError("uploaded filename must reduce to a simple filename")
    stored_filename = f"upload_{uuid.uuid4().hex[:12]}_{filename}"
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    db_path = resolve_dbase(dbase)
    with tempfile.TemporaryDirectory(prefix="audio-", dir=UPLOAD_DIR) as temp_dir:
        audio_path = Path(temp_dir) / stored_filename
        upload.save(audio_path)
        command = [
            *AUDFPRINT_COMMAND,
            action,
            "--dbase",
            str(db_path),
            *_option_args(options, match=(action == "match")),
            stored_filename,
        ]
        output = _run_cli(command, cwd=temp_dir)
    result = {"audfprint": output}
    if action == "match":
        try:
            result["insights"] = analyze_match(
                output=output,
                query_filename=filename,
                context=options.get("context"),
            )
        except InsightsServiceError:
            raise
    return {"dbase": dbase, "result": result}


def _run_cli(command, cwd=None):
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=COMMAND_TIMEOUT,
            check=False,
            cwd=cwd,
        )
    except subprocess.TimeoutExpired as exc:
        raise AudfprintError(f"audfprint timed out after {COMMAND_TIMEOUT} seconds") from exc
    except OSError as exc:
        raise AudfprintError(f"could not start audfprint: {exc}") from exc
    output = "\n".join(
        part.strip() for part in (completed.stdout, completed.stderr) if part and part.strip()
    )
    if completed.returncode:
        raise AudfprintError(output or f"audfprint exited with status {completed.returncode}")
    return output or "audfprint completed successfully"


def add(dbase, upload, options):
    return _run_file_action("add", dbase, upload, options)


def new(dbase, upload, options):
    return _run_file_action("new", dbase, upload, options)


def match(dbase, upload, options):
    return _run_file_action("match", dbase, upload, options)


def list_database(dbase, _upload, options):
    if options:
        raise ValidationError(f"unsupported option: {next(iter(options))}")
    db_path = resolve_dbase(dbase)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return {"dbase": dbase, "result": {"audfprint": _run_cli([*AUDFPRINT_COMMAND, "list", "--dbase", str(db_path)])}}


def remove(dbase, _upload, options):
    filenames = options.get("filenames")
    if not isinstance(filenames, list) or not filenames:
        raise ValidationError("filenames must be a non-empty JSON array")
    if len(filenames) > 100:
        raise ValidationError("at most 100 filenames may be removed per request")
    if set(options) != {"filenames"}:
        raise ValidationError(f"unsupported option: {next(key for key in options if key != 'filenames')}")
    safe_names = []
    for name in filenames:
        if not isinstance(name, str) or not TRACK_PATTERN.fullmatch(name) or secure_filename(name) != name:
            raise ValidationError("each filename must be a simple stored filename")
        safe_names.append(name)
    db_path = resolve_dbase(dbase)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    output = _run_cli([*AUDFPRINT_COMMAND, "remove", "--dbase", str(db_path), *safe_names])
    return {"dbase": dbase, "result": {"audfprint": output, "removed": safe_names}}


ACTION_HANDLERS = {
    "add": add,
    "new": new,
    "match": match,
    "list": list_database,
    "remove": remove,
}


def dispatch(action, *, dbase=None, upload=None, options=None):
    handler = ACTION_HANDLERS.get(action)
    if handler is None:
        raise UnsupportedAction(f"unsupported action: {action}")
    if not dbase:
        raise ValidationError("dbase is required")
    return handler(dbase, upload, options or {})
