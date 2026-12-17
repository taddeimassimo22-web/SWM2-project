"""Flask HTTP adapter for the audfprint wrapper."""

from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import RequestEntityTooLarge

import common


def create_app():
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = common.MAX_UPLOAD_BYTES

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/health")
    def health():
        return jsonify(status="ok", message="service is running")

    @app.post("/api/<action>")
    def dispatch(action):
        payload = request.get_json(silent=True) if request.is_json else {}
        payload = payload or {}
        if not isinstance(payload, dict):
            return jsonify(status="error", action=action, error="JSON request body must be an object"), 400
        dbase = request.form.get("dbase") or request.args.get("dbase") or payload.get("dbase")
        upload = request.files.get("file")
        options = {key: value for key, value in payload.items() if key != "dbase"}
        options.update({key: value for key, value in request.form.items() if key != "dbase"})
        try:
            result = common.dispatch(action, dbase=dbase, upload=upload, options=options)
            response_status = 201 if action in {"new", "add"} else 200
            return jsonify(status="ok", action=action, dbase=result["dbase"], result=result["result"]), response_status
        except common.UnsupportedAction as exc:
            return jsonify(status="error", action=action, dbase=dbase, error=str(exc)), 404
        except common.ValidationError as exc:
            return jsonify(status="error", action=action, dbase=dbase, error=str(exc)), 400
        except common.AudfprintError as exc:
            return jsonify(status="error", action=action, dbase=dbase, error=str(exc)), 422
        except common.InsightsServiceError as exc:
            return jsonify(status="error", action=action, dbase=dbase, error=str(exc), service="insights"), 502

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(_error):
        return jsonify(status="error", error="uploaded file exceeds the configured size limit"), 413

    @app.errorhandler(500)
    def internal_error(_error):
        return jsonify(status="error", error="internal server error"), 500

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
