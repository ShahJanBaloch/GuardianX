import requests
from app.config import settings

class WhatsAppNotifier:
    def send_image(self, image_path, caption):
        if not settings.whatsapp_enabled:
            print("WhatsApp disabled; alert not sent:", caption)
            return False
        if not all([settings.whatsapp_token, settings.whatsapp_phone_id, settings.whatsapp_recipient]):
            print("WhatsApp configuration incomplete")
            return False
        base = f"https://graph.facebook.com/{settings.whatsapp_version}/{settings.whatsapp_phone_id}"
        headers = {"Authorization": f"Bearer {settings.whatsapp_token}"}
        try:
            with open(image_path, "rb") as f:
                upload = requests.post(f"{base}/media",
                    headers=headers,
                    data={"messaging_product": "whatsapp"},
                    files={"file": (image_path.name, f, "image/jpeg")}, timeout=30)
            upload.raise_for_status()
            media_id = upload.json()["id"]
            payload = {"messaging_product":"whatsapp", "to":settings.whatsapp_recipient,
                       "type":"image", "image":{"id":media_id, "caption":caption[:1024]}}
            response = requests.post(f"{base}/messages", headers={**headers, "Content-Type":"application/json"},
                                     json=payload, timeout=30)
            response.raise_for_status()
            return True
        except Exception as exc:
            print("WhatsApp send failed:", exc)
            return False
