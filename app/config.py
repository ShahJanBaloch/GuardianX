import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(override=True)
BASE_DIR = Path(__file__).resolve().parents[1]

def env_path(name: str, default: str) -> Path:
    p = Path(os.getenv(name, default))
    return p if p.is_absolute() else BASE_DIR / p

class Settings:
    app_name = os.getenv("APP_NAME", "GUARDIAN-X")
    secret_key = os.getenv("SECRET_KEY", "")
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    database_url = os.getenv("DATABASE_URL", "").strip()
    app_timezone = os.getenv("APP_TIMEZONE", "Asia/Karachi")
    device_api_token = os.getenv("DEVICE_API_TOKEN", "")
    session_https_only = os.getenv("SESSION_HTTPS_ONLY", "false").lower() == "true"
    access_challenge_ttl = max(10, min(120, int(os.getenv("ACCESS_CHALLENGE_TTL", "30"))))
    access_lockout_seconds = max(1, min(60, int(os.getenv("ACCESS_LOCKOUT_SECONDS", "10"))))
    threat_clear_seconds = max(5, min(300, int(os.getenv("THREAT_CLEAR_SECONDS", "30"))))
    camera_autostart = os.getenv("CAMERA_AUTOSTART", "false").lower() == "true"
    camera_indices = [int(x.strip()) for x in os.getenv("CAMERA_INDICES", "0,1").split(",") if x.strip()]
    camera_width = int(os.getenv("CAMERA_WIDTH", "1280"))
    camera_height = int(os.getenv("CAMERA_HEIGHT", "720"))
    camera_fps = max(1, int(os.getenv("CAMERA_FPS", "20")))
    camera_frame_timeout_seconds = max(1, min(30, int(os.getenv("CAMERA_FRAME_TIMEOUT_SECONDS", "5"))))
    camera_open_attempts = max(1, min(10, int(os.getenv("CAMERA_OPEN_ATTEMPTS", "5"))))
    ai_every_n_frames = max(1, int(os.getenv("AI_EVERY_N_FRAMES", "3")))
    event_cooldown = max(1, min(300, int(os.getenv("EVENT_COOLDOWN_SECONDS", "30"))))
    unknown_face_cooldown = max(1, min(300, int(os.getenv("UNKNOWN_FACE_COOLDOWN_SECONDS", "10"))))
    event_video_seconds = max(3, int(os.getenv("EVENT_VIDEO_SECONDS", "10")))
    event_prebuffer_seconds = max(1, int(os.getenv("EVENT_PREBUFFER_SECONDS", "3")))
    surveillance_zone = os.getenv("SURVEILLANCE_ZONE", "0,0,1,1")
    evidence_retention_days = max(1, int(os.getenv("EVIDENCE_RETENTION_DAYS", "30")))
    evidence_storage_limit_mb = max(100, int(os.getenv("EVIDENCE_STORAGE_LIMIT_MB", "2048")))
    person_photo_interval_ms = max(100, min(60000, int(os.getenv("PERSON_PHOTO_INTERVAL_MS", "2000"))))
    person_absence_timeout_ms = max(500, min(30000, int(os.getenv("PERSON_ABSENCE_TIMEOUT_MS", "3000"))))
    person_max_photos_per_session = max(1, min(1000, int(os.getenv("PERSON_MAX_PHOTOS_PER_SESSION", "30"))))
    face_threshold = min(1.0, max(-1.0, float(os.getenv("FACE_MATCH_THRESHOLD", "0.363"))))
    face_detection_score = min(0.99, max(0.1, float(os.getenv("FACE_DETECTION_SCORE", "0.8"))))
    face_every_n_frames = max(1, int(os.getenv("FACE_EVERY_N_FRAMES", "6")))
    person_every_n_frames = max(1, int(os.getenv("PERSON_EVERY_N_FRAMES", "3")))
    mask_every_n_frames = max(1, int(os.getenv("MASK_EVERY_N_FRAMES", "12")))
    weapon_every_n_frames = max(1, int(os.getenv("WEAPON_EVERY_N_FRAMES", "12")))
    person_backend = os.getenv("PERSON_BACKEND", "auto").strip().lower()
    person_confidence = min(1.0, max(0.05, float(os.getenv("PERSON_CONFIDENCE", "0.5"))))
    mask_confidence = min(1.0, max(0.05, float(os.getenv("MASK_CONFIDENCE", "0.6"))))
    mask_min_margin = min(1.0, max(0.0, float(os.getenv("MASK_MIN_MARGIN", "0.15"))))
    mask_min_face_size = max(16, int(os.getenv("MASK_MIN_FACE_SIZE", "32")))
    onnx_input_size = max(320, int(os.getenv("ONNX_INPUT_SIZE", "640")))
    yunet_model = env_path("YUNET_MODEL", "models/face_detection_yunet_2023mar.onnx")
    sface_model = env_path("SFACE_MODEL", "models/face_recognition_sface_2021dec.onnx")
    person_model_xml = env_path("PERSON_MODEL_XML", "models/person-detection-retail-0013.xml")
    person_model_bin = env_path("PERSON_MODEL_BIN", "models/person-detection-retail-0013.bin")
    model_manifest = env_path("MODEL_MANIFEST", "models/model_manifest.json")
    pretrained_catalog = env_path("PRETRAINED_CATALOG", "models/pretrained_catalog.json")
    face_enrollment_dir = env_path("FACE_ENROLLMENT_DIR", "data/registered_faces/shah_jan")
    face_gallery = env_path("FACE_GALLERY", "data/face_gallery.json")
    face_profile_storage_dir = env_path("FACE_PROFILE_STORAGE_DIR", "storage/face_profiles")
    face_upload_max_bytes = max(1024, min(10 * 1024 * 1024, int(os.getenv("FACE_UPLOAD_MAX_MB", "5")) * 1024 * 1024))
    face_max_samples = max(1, min(20, int(os.getenv("FACE_MAX_SAMPLES", "10"))))
    face_min_face_size = max(32, int(os.getenv("FACE_MIN_FACE_SIZE", "80")))
    face_min_face_sharpness = max(1.0, float(os.getenv("FACE_MIN_FACE_SHARPNESS", "60")))
    recognized_face_events = os.getenv("RECOGNIZED_FACE_EVENTS", "true").lower() == "true"
    unknown_face_events = os.getenv("UNKNOWN_FACE_EVENTS", "true").lower() == "true"
    mask_events = os.getenv("MASK_EVENTS", "true").lower() == "true"
    mask_event_classes = [x.strip().lower() for x in os.getenv("MASK_EVENT_CLASSES", "no_mask").split(",") if x.strip()]
    weapon_events = os.getenv("WEAPON_EVENTS", "true").lower() == "true"
    intrusion_events = os.getenv("INTRUSION_EVENTS", "true").lower() == "true"
    intrusion_requires_sensor = os.getenv("INTRUSION_REQUIRE_SENSOR", "false").lower() == "true"
    auth_failure_threshold = max(1, int(os.getenv("AUTH_FAILURE_THRESHOLD", "2")))
    sensor_motion_ttl = max(1, int(os.getenv("SENSOR_MOTION_TTL", "5")))
    sensor_door_ttl = max(1, int(os.getenv("SENSOR_DOOR_TTL", "30")))
    storage_root = env_path("STORAGE_ROOT", "storage")
    captures_dir = env_path("CAPTURES_DIR", "storage/captures")
    recordings_dir = env_path("VIDEOS_DIR", "storage/videos")
    thumbnails_dir = env_path("THUMBNAILS_DIR", "storage/thumbnails")
    arduino_port = os.getenv("ARDUINO_PORT", "auto")
    # "text" = plain-text firmware (9600 baud), "json" = newline-delimited JSON firmware (115200 baud).
    arduino_protocol = os.getenv("ARDUINO_PROTOCOL", "text").strip().lower()
    if arduino_protocol not in {"text", "json"}:
        arduino_protocol = "text"
    arduino_baud = int(os.getenv("ARDUINO_BAUD", "115200" if arduino_protocol == "json" else "9600"))
    arduino_reconnect_seconds = max(1, int(os.getenv("ARDUINO_RECONNECT_SECONDS", "5")))
    arduino_heartbeat_timeout = max(3, int(os.getenv("ARDUINO_HEARTBEAT_TIMEOUT", "10")))
    arduino_enrollment_timeout = max(30, int(os.getenv("ARDUINO_ENROLLMENT_TIMEOUT", "120")))
    unlock_seconds = int(os.getenv("DOOR_UNLOCK_SECONDS", "5"))
    whatsapp_enabled = os.getenv("WHATSAPP_ENABLED", "false").lower() == "true"
    whatsapp_token = os.getenv("WHATSAPP_ACCESS_TOKEN", "")
    whatsapp_phone_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
    whatsapp_recipient = os.getenv("WHATSAPP_RECIPIENT", "")
    whatsapp_version = os.getenv("WHATSAPP_GRAPH_API_VERSION", "v23.0")
    mask_names = [x.strip().lower() for x in os.getenv("MASK_CLASS_NAMES", "mask,with_mask").split(",")]
    no_mask_names = [x.strip().lower() for x in os.getenv("NO_MASK_CLASS_NAMES", "no_mask,without_mask").split(",")]
    weapon_names = [x.strip().lower() for x in os.getenv("WEAPON_CLASS_NAMES", "grenade,knife,pistol,rifle,shotgun").split(",")]
    yolo_confidence = min(1.0, max(0.05, float(os.getenv("YOLO_CONFIDENCE", "0.45"))))
    weapon_confidence = min(1.0, max(0.05, float(os.getenv("WEAPON_CONFIDENCE", "0.65"))))

settings = Settings()
for folder in [
    settings.storage_root,
    settings.captures_dir,
    settings.recordings_dir,
    settings.thumbnails_dir,
    settings.face_gallery.parent,
    settings.face_profile_storage_dir,
]:
    folder.mkdir(parents=True, exist_ok=True)
