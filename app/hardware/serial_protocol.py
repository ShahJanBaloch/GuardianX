"""Validation and framing helpers for the Mega newline-delimited protocol."""

from __future__ import annotations

import json
from typing import Any


MAX_FRAME_BYTES = 512
MAX_FRAME_PAYLOAD_BYTES = MAX_FRAME_BYTES - 1
MAX_PROTOCOL_ID_LENGTH = 47
MIN_PROTOCOL_ID_LENGTH = 8
MAX_PIN_LENGTH = 8
MIN_PIN_LENGTH = 4

INBOUND_TYPES = {
    "SYSTEM_READY",
    "HARDWARE_STATUS",
    "HEARTBEAT",
    "FINGERPRINT_MATCH",
    "FINGERPRINT_FAILED",
    "PIN_SUBMITTED",
    "ENROLL_SUCCESS",
    "ENROLL_FAILED",
    "ENROLL_REJECTED",
    "ENROLL_CANCEL_ACK",
    "HARDWARE_FAULT",
    "MOTION_DETECTED",
    "DOOR_OPENED",
    "DOOR_CLOSED",
    "DOOR_OPENED_AFTER_UNLOCK",
    "UNAUTHORIZED_ENTRY",
    "AUTH_FAILED",
    "ALARM_ON",
    "ALARM_RESET_ACK",
}


def encode_frame(payload: dict[str, Any]) -> bytes:
    """Encode one ASCII JSON frame with a newline terminator."""
    if not isinstance(payload, dict):
        raise ValueError("serial payload must be an object")
    frame = (json.dumps(payload, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")
    if len(frame) > MAX_FRAME_BYTES:
        raise ValueError("serial frame is too large")
    return frame


def decode_frame(raw: bytes | str) -> dict[str, Any]:
    """Decode and validate one complete newline-delimited inbound frame."""
    if isinstance(raw, bytes):
        if len(raw) > MAX_FRAME_BYTES:
            raise ValueError("serial frame is too large")
        try:
            text = raw.decode("ascii")
        except UnicodeDecodeError as exc:
            raise ValueError("serial frame must be ASCII JSON") from exc
    elif isinstance(raw, str):
        text = raw
    else:
        raise ValueError("serial frame must be bytes or text")
    text = text.strip("\r\n")
    try:
        encoded_text = text.encode("ascii")
    except UnicodeEncodeError as exc:
        raise ValueError("serial frame must be ASCII JSON") from exc
    if not text or len(encoded_text) > MAX_FRAME_PAYLOAD_BYTES:
        raise ValueError("empty or oversized serial frame")
    try:
        message = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("malformed JSON frame") from exc
    valid, reason = validate_inbound(message)
    if not valid:
        raise ValueError(reason)
    return message


def _integer(value: Any, minimum: int, maximum: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and minimum <= value <= maximum


def valid_request_id(value: Any) -> bool:
    return (
        isinstance(value, str)
        and MIN_PROTOCOL_ID_LENGTH <= len(value) <= MAX_PROTOCOL_ID_LENGTH
        and all(33 <= ord(char) <= 126 for char in value)
    )


def validate_inbound(message: Any) -> tuple[bool, str]:
    """Validate type, required fields and bounded values before dispatch."""
    if not isinstance(message, dict):
        return False, "message must be a JSON object"
    message_type = message.get("type")
    if not isinstance(message_type, str) or message_type not in INBOUND_TYPES:
        return False, "unsupported message type"
    if message_type == "HEARTBEAT" and not _integer(message.get("uptime_ms"), 0, 2**63 - 1):
        return False, "invalid heartbeat uptime"
    if message_type in {"FINGERPRINT_MATCH", "ENROLL_SUCCESS"} and not _integer(message.get("fingerprint_id"), 1, 127):
        return False, "invalid fingerprint ID"
    if message_type in {"FINGERPRINT_MATCH", "FINGERPRINT_FAILED", "PIN_SUBMITTED", "AUTH_FAILED"} and not valid_request_id(message.get("request_id")):
        return False, "invalid authentication request ID"
    if message_type == "PIN_SUBMITTED":
        pin = message.get("pin")
        challenge_id = message.get("challenge_id")
        if not isinstance(pin, str) or not pin.isascii() or not pin.isdigit() or not MIN_PIN_LENGTH <= len(pin) <= MAX_PIN_LENGTH:
            return False, "invalid PIN shape"
        if not valid_request_id(challenge_id):
            return False, "invalid authentication challenge ID"
    if message_type == "AUTH_FAILED" and not _integer(message.get("attempt"), 1, 255):
        return False, "invalid authentication attempt"
    if message_type == "DOOR_OPENED" and not isinstance(message.get("authorized"), bool):
        return False, "invalid door authorization flag"
    if message_type == "HARDWARE_STATUS":
        status_keys = [key for key in ("fingerprint_ready", "door_closed") if key in message]
        if len(status_keys) != 1 or len(message) != 2:
            return False, "hardware status must contain exactly one boolean field"
        if not isinstance(message[status_keys[0]], bool):
            return False, f"invalid hardware status field: {status_keys[0]}"
    return True, "ok"


class FrameBuffer:
    """Bounded newline framer used by tests and by the serial worker."""

    def __init__(self, maximum: int = MAX_FRAME_PAYLOAD_BYTES):
        self.maximum = maximum
        self._buffer = bytearray()
        self._discarding = False

    def feed(self, data: bytes) -> list[bytes]:
        frames: list[bytes] = []
        for byte in data:
            if byte == 10:  # LF
                if not self._discarding and self._buffer:
                    frames.append(bytes(self._buffer))
                self._buffer.clear()
                self._discarding = False
                continue
            if byte == 13 and not self._buffer:
                continue
            if self._discarding:
                continue
            if len(self._buffer) >= self.maximum:
                self._buffer.clear()
                self._discarding = True
                continue
            self._buffer.append(byte)
        return frames
