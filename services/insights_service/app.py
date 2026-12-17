"""Stateless analysis of audfprint text output; this service has no DB access."""

import re

from flask import Flask, jsonify, request


MATCH_PATTERN = re.compile(
    r"Matched\s+(?P<query>.+?)\s+(?P<duration>\d+(?:\.\d+)?)\s+sec"
    r".*?\bas\s+(?P<track>.+?)\s+at\s+(?P<offset>\d+(?:\.\d+)?)\s+s(?:ec)?"
    r"\s+with\s+(?P<matched>\d+)\s+of\s+(?P<total>\d+)\s+(?:common\s+)?hashes",
    re.IGNORECASE,
)
MAX_OUTPUT_CHARS = 100_000


def analyze_output(output, query_filename=None, context=None):
    match = MATCH_PATTERN.search(output)
    if match:
        matched = int(match.group("matched"))
        total = int(match.group("total"))
        confidence = round(matched / total, 3) if total else 0.0
        track = match.group("track").strip()
        offset = float(match.group("offset"))
        if matched >= 6 and confidence >= 0.65:
            classification = "strong_match"
        elif matched >= 3:
            classification = "possible_match"
        else:
            classification = "weak_match"
        query = query_filename or match.group("query").strip()
        summary = f"{query} likely matches {track} at {offset:.3f}s ({matched}/{total} consistent hashes)."
        diagnostics = [
            f"{matched} of {total} reported consistent hashes (ratio {confidence:.3f}).",
            "Confidence is a deterministic heuristic based on audfprint's reported hash counts, not a calibrated probability.",
        ]
        if context:
            diagnostics.append(f"Context supplied: {context}")
        return {
            "classification": classification,
            "confidence": confidence,
            "matched_track": track,
            "offset_seconds": offset,
            "matched_hashes": matched,
            "total_hashes": total,
            "summary": summary,
            "diagnostics": diagnostics,
        }

    lowered = output.lower()
    if "no match" in lowered or "no matches" in lowered or "not matched" in lowered or "nomatch" in lowered:
        summary = f"No matching recording was reported for {query_filename or 'the query audio'}."
        classification = "no_match"
        diagnostics = ["audfprint output contains no-match wording."]
    else:
        summary = "audfprint output did not contain a recognizable match line."
        classification = "unparsed"
        diagnostics = ["Review the original audfprint output for details."]
    if context:
        diagnostics.append(f"Context supplied: {context}")
    return {
        "classification": classification,
        "confidence": None,
        "matched_track": None,
        "offset_seconds": None,
        "matched_hashes": None,
        "total_hashes": None,
        "summary": summary,
        "diagnostics": diagnostics,
    }


def create_app():
    app = Flask(__name__)

    @app.get("/health")
    def health():
        return jsonify(status="ok", service="insights")

    @app.post("/analyze")
    def analyze():
        if not request.is_json:
            return jsonify(status="error", error="Content-Type must be application/json"), 400
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify(status="error", error="JSON request body must be an object"), 400
        if "output" not in payload:
            return jsonify(status="error", error="output is required"), 400
        output = payload["output"]
        if not isinstance(output, str):
            return jsonify(status="error", error="output must be a string"), 422
        if len(output) > MAX_OUTPUT_CHARS:
            return jsonify(status="error", error=f"output exceeds {MAX_OUTPUT_CHARS} characters"), 422
        query_filename = payload.get("query_filename")
        context = payload.get("context")
        if query_filename is not None and not isinstance(query_filename, str):
            return jsonify(status="error", error="query_filename must be a string"), 422
        if context is not None and not isinstance(context, str):
            return jsonify(status="error", error="context must be a string"), 422
        result = analyze_output(output, query_filename=query_filename, context=context)
        return jsonify(status="ok", analysis=result)

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5001)
