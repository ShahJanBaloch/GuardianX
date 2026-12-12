"""Serial bridges for the GUARDIAN-X Mega.

Both firmwares share the same public interface; ``ARDUINO_PROTOCOL`` selects
the one that matches the firmware flashed on the board.
"""

from app.config import settings

if settings.arduino_protocol == "json":
    from app.hardware.arduino_serial import arduino_service
else:
    from app.hardware.arduino_text_bridge import arduino_service

__all__ = ["arduino_service"]
