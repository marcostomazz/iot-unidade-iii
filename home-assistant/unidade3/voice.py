"""Download de mídia do WhatsApp e APIs de fala, sem gravar áudio em disco."""

import base64
import json
import re
import urllib.request
from uuid import uuid4

MAX_AUDIO_BYTES = 5 * 1024 * 1024
AUDIO_FILES = {
    "audio/ogg": "pedido.ogg",
    "audio/opus": "pedido.ogg",
    "audio/mpeg": "pedido.mp3",
    "audio/mp3": "pedido.mp3",
    "audio/mp4": "pedido.m4a",
    "audio/aac": "pedido.m4a",
    "audio/wav": "pedido.wav",
    "audio/x-wav": "pedido.wav",
    "audio/webm": "pedido.webm",
    "audio/flac": "pedido.flac",
}


def post(url, body, headers, limit):
    request = urllib.request.Request(url, data=body, headers=headers)
    with urllib.request.urlopen(request, timeout=20) as response:
        payload = response.read(limit + 1)
    if not payload or len(payload) > limit:
        raise ValueError("Resposta de áudio vazia ou acima do limite")
    return payload


def download(url, token, message_id):
    body = json.dumps({"id": message_id, "return_base64": True, "return_link": False,
                       "transcribe": False, "download_quoted": False}).encode()
    payload = json.loads(post(url + "/message/download", body,
                              {"Content-Type": "application/json", "token": token},
                              MAX_AUDIO_BYTES * 4 // 3 + 4096))
    encoded = payload.get("base64Data")
    if not isinstance(encoded, str):
        raise ValueError("A Uazapi não devolveu o áudio")
    if encoded.startswith("data:"):
        encoded = encoded.partition(",")[2]
    audio = base64.b64decode(encoded, validate=True)
    mime = payload.get("mimetype", "").split(";")[0].strip().lower()
    if audio.startswith(b"OggS"):
        mime = "audio/ogg"
    if not audio or len(audio) > MAX_AUDIO_BYTES or mime not in AUDIO_FILES:
        raise ValueError("Formato ou tamanho de áudio inválido")
    return audio, mime


def transcribe(audio, mime, key, model):
    boundary = uuid4().hex
    fields = {"model": model, "language": "pt", "response_format": "json", "temperature": "0"}
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
             for key, value in fields.items()]
    filename = AUDIO_FILES[mime]
    parts.extend([
        (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
         f'Content-Type: {mime}\r\n\r\n').encode(),
        audio,
        f"\r\n--{boundary}--\r\n".encode(),
    ])
    payload = post("https://api.groq.com/openai/v1/audio/transcriptions", b"".join(parts),
                   {"Content-Type": f"multipart/form-data; boundary={boundary}",
                    "Authorization": f"Bearer {key}", "User-Agent": "IoT-Unidade-III/1.0"}, 65_536)
    text = json.loads(payload).get("text")
    if not isinstance(text, str) or not text.strip() or len(text.strip()) > 500:
        raise ValueError("Transcrição vazia ou longa demais")
    return text.strip()


def synthesize(text, key, voice_id, model):
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128"
    text = text.replace("°C", " graus Celsius").replace("%", " por cento").replace("**", "").replace("`", "")
    text = re.sub(r"(?<=\d)\.(?=\d)", ",", text)
    text = re.sub(r"\s+(?=[.,;!?])", "", text)
    text = re.sub(r" {2,}", " ", text)
    if model in {"eleven_v3", "eleven_v4", "eleven_v4_turbo"}:
        text = "[Brazilian Portuguese accent] " + text
    payload = {"text": text, "model_id": model}
    if model != "eleven_multilingual_v2":
        payload["language_code"] = "pt"
    body = json.dumps(payload, ensure_ascii=False).encode()
    return post(url, body, {"Content-Type": "application/json", "Accept": "audio/mpeg", "xi-api-key": key},
                MAX_AUDIO_BYTES)
