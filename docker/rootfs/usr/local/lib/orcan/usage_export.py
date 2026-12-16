"""Orcan review metadata export over the diagnostic Collector."""

import http.client
import json
import re
import socket
from dataclasses import fields

from orcan import diagnostics

EVENT_FIELDS = frozenset(field.name for field in fields(diagnostics.ReviewEvent))
CAPABILITY = re.compile(r"[a-f0-9]{48}")
LOG_BODY = "orcan.review"


def review_capability(state):
    with socket.socket(socket.AF_UNIX) as transport:
        transport.settimeout(0.25)
        transport.connect(str(state / "usage-launch.sock"))
        transport.sendall(b'{"kind":"review"}\n')
        with transport.makefile("rb") as stream:
            capability = stream.readline(64).decode().strip()
    if not CAPABILITY.fullmatch(capability):
        raise ValueError("Collector unavailable")
    return capability


def export_review_event(state, event):
    diagnostics.review_values("collector", event)
    capability = review_capability(state)
    attributes = []
    for key in sorted(EVENT_FIELDS):
        value = getattr(event, key)
        if value is not None:
            if isinstance(value, str):
                encoded = {"stringValue": value}
            elif type(value) is int:
                encoded = {"intValue": str(value)}
            else:
                encoded = {"doubleValue": value}
            attributes.append({"key": key, "value": encoded})
    body = {
        "resourceLogs": [
            {
                "resource": {
                    "attributes": [
                        {"key": "orcan.review", "value": {"stringValue": capability}}
                    ]
                },
                "scopeLogs": [
                    {
                        "logRecords": [
                            {
                                "body": {"stringValue": LOG_BODY},
                                "attributes": attributes,
                            }
                        ],
                    }
                ],
            }
        ],
    }
    conn = http.client.HTTPConnection("127.0.0.1", 14317, timeout=0.25)
    try:
        conn.request(
            "POST", "/v1/logs", json.dumps(body), {"Content-Type": "application/json"}
        )
        conn.getresponse().close()
    except http.client.HTTPException:
        return
    finally:
        conn.close()
