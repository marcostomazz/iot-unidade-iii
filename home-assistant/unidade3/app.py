"""Unidade III: sensor simulado, ponte WhatsApp e agente com ferramentas."""

import base64
import hmac
import json
import logging
import math
import os
import queue
import re
import sqlite3
import statistics
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

import paho.mqtt.client as mqtt
import voice

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
LOG = logging.getLogger("unidade3")
DB = os.getenv("IOT_DB", "/dados/unidade3.sqlite")
KEY = os.getenv("GROQ_API_KEY", "")
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b") or "openai/gpt-oss-120b"
WHISPER_MODEL = os.getenv("GROQ_WHISPER_MODEL") or "whisper-large-v3-turbo"
VOICE_ENABLED = os.getenv("WHATSAPP_VOICE_ENABLED", "").lower() == "true"
ELEVEN_KEY = os.getenv("ELEVENLABS_API_KEY", "")
ELEVEN_VOICE = os.getenv("ELEVENLABS_VOICE_ID", "")
ELEVEN_MODEL = os.getenv("ELEVENLABS_MODEL") or "eleven_v4_turbo"
UAZ_URL = os.getenv("UAZAPI_URL", "").rstrip("/")
TOKEN = os.getenv("UAZAPI_TOKEN", "")
LIVE = os.getenv("WHATSAPP_ENABLED", "false").lower() == "true"
PHYSICAL = os.getenv("ACTUATOR_MODE", "simulation") == "physical"
ALLOWED = {
    value.strip() for value in os.getenv("ALLOWED_NUMBERS", "").split(",")
    if re.fullmatch(r"[1-9][0-9]{7,14}", value.strip())
}
LID_ALIASES = {
    lid: number for pair in os.getenv("WHATSAPP_LID_ALIASES", "").split(",")
    for lid, separator, number in [pair.strip().partition(":")]
    if separator and re.fullmatch(r"[0-9]+@lid", lid) and number in ALLOWED
}
AUTHORIZED_CHAT_JIDS = {}
ALERT = os.getenv("ALERT_NUMBER", "").strip() or next(iter(sorted(ALLOWED)), "")

ROOT = "unidade3/"
CLIMATE = ROOT + "clima/estado"
SCENARIO = ROOT + "cenario/estado"
SET_SCENARIO = ROOT + "cenario/comando"
SIM_STATE = ROOT + "arandelas/simuladas/estado"
SIM_COMMAND = ROOT + "arandelas/simuladas/comando"
DEVICES = {
    "arandelas": ("Arandelas", "arandelas_simuladas", SIM_STATE, SIM_COMMAND),
    "ar_condicionado": ("Ar-condicionado", "ar_condicionado_simulado",
                       ROOT + "dispositivos/ar_condicionado/estado", ROOT + "dispositivos/ar_condicionado/comando"),
    "ventilador": ("Ventilador", "ventilador_simulado",
                   ROOT + "dispositivos/ventilador/estado", ROOT + "dispositivos/ventilador/comando"),
    "bomba": ("Bomba d’água", "bomba_simulada",
              ROOT + "dispositivos/bomba/estado", ROOT + "dispositivos/bomba/comando"),
    "umidificador": ("Umidificador", "umidificador_simulado",
                     ROOT + "dispositivos/umidificador/estado", ROOT + "dispositivos/umidificador/comando"),
}
DEVICE_COMMANDS = {command: name for name, (_, _, _, command) in DEVICES.items()}
LIGHT_GROUP = "luzes_area"
MODE_COMMAND = ROOT + "modo/comando"
MODE_ACK = ROOT + "modo/confirmacao"
PHYS_COMMAND = ROOT + "arandelas/fisicas/comando"
PHYS_ACK = ROOT + "arandelas/fisicas/confirmacao"
ALERT_TOPIC = ROOT + "clima/alerta"
ALERT_CONFIG = ROOT + "alertas/configurar"
ALERT_ACK = ROOT + "alertas/confirmacao"
LUX_TOPIC = ROOT + "luz/estado"
BOT_IN = "bot/entrada"
BOT_OUT = "bot/saida"

SCENARIOS = {"Normal": ((24, 55),), "Onda de calor": ((29, 47), (30, 44), (32, 41), (28, 46)),
             "Ar seco": ((25, 39), (26, 34), (25, 47))}
SENSORS = {"temperatura": "°C", "umidade": "%"}
ALERT_LIMITS = {"temperatura": (0, 60, "°C"), "luminosidade": (1, 200_000, "lux")}
MAX_MINUTES = 5
PENDING = {}
MESSAGE_TIMES = defaultdict(deque)
JOBS = queue.Queue(maxsize=100)
OUTGOING = queue.Queue(maxsize=100)
VOICE_OUTGOING = queue.Queue(maxsize=20)
INBOX_WAKE = threading.Event()
ACKS = {}
ACK_CONDITION = threading.Condition()
LUX = None
client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="iot-unidade3")


def initialize_db():
    with sqlite3.connect(DB) as db:
        db.executescript("""
            PRAGMA journal_mode = WAL;
            CREATE TABLE IF NOT EXISTS readings (
                time REAL NOT NULL, temperatura REAL NOT NULL, umidade REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS readings_time ON readings(time);
            CREATE TABLE IF NOT EXISTS received (
                id TEXT PRIMARY KEY, time REAL NOT NULL
            );
        """)


def first_receipt(message_id):
    with sqlite3.connect(DB) as db:
        db.execute("DELETE FROM received WHERE time < ?", (time.time() - 7 * 86400,))
        return db.execute("INSERT OR IGNORE INTO received VALUES (?, ?)",
                          (message_id, time.time())).rowcount == 1


def publish(topic, payload, retain=False):
    if isinstance(payload, dict):
        payload = json.dumps(payload, ensure_ascii=False)
    result = client.publish(topic, payload, qos=1, retain=retain)
    if result.rc != mqtt.MQTT_ERR_SUCCESS:
        raise RuntimeError("MQTT indisponível")
    return result


def announce_entities():
    device = {"identifiers": ["unidade3_clima"], "name": "Unidade III"}
    entities = [
        ("sensor", "temperatura", "Temperatura simulada",
         {"state_topic": CLIMATE, "value_template": "{{ value_json.temperatura }}",
          "device_class": "temperature", "unit_of_measurement": "°C", "state_class": "measurement",
          "expire_after": 120}),
        ("sensor", "umidade", "Umidade simulada",
         {"state_topic": CLIMATE, "value_template": "{{ value_json.umidade }}",
          "device_class": "humidity", "unit_of_measurement": "%", "state_class": "measurement",
          "expire_after": 120}),
        ("select", "cenario", "Cenário", {"state_topic": SCENARIO, "command_topic": SET_SCENARIO,
                                        "options": list(SCENARIOS)}),
    ]
    entities.extend(("switch", slug, name, {"state_topic": state, "command_topic": command})
                    for name, slug, state, command in DEVICES.values())
    for domain, slug, name, properties in entities:
        publish(f"homeassistant/{domain}/unidade3_{slug}/config",
                {"unique_id": f"unidade3_{slug}", "default_entity_id": f"{domain}.unidade3_{slug}",
                 "name": name, "device": device, **properties}, retain=True)


def on_connect(mqtt_client, userdata, flags, reason, properties):
    if reason.is_failure:
        LOG.error("MQTT: %s", reason)
        return
    mqtt_client.subscribe([(topic, 1) for topic in
                           (SET_SCENARIO, *DEVICE_COMMANDS, PHYS_ACK, ALERT_ACK, MODE_ACK, ALERT_TOPIC, LUX_TOPIC,
                            BOT_IN, BOT_OUT)])
    announce_entities()
    LOG.info("MQTT conectado e entidades anunciadas")


def on_message(mqtt_client, userdata, message):
    global LUX
    try:
        raw = message.payload.decode()
        if message.topic in (PHYS_ACK, ALERT_ACK, MODE_ACK):
            payload = json.loads(raw)
            with ACK_CONDITION:
                if payload.get("id") in ACKS:
                    ACKS[payload["id"]] = payload.get("estado")
                    ACK_CONDITION.notify_all()
        elif message.topic == LUX_TOPIC:
            LUX = parse_lux(raw, retained=message.retain)
        elif message.topic in (ALERT_TOPIC, BOT_OUT):
            OUTGOING.put_nowait((message.topic, json.loads(raw)))
        elif message.topic in DEVICE_COMMANDS:
            if message.retain:
                return
            command = {"acao": raw, "minutos": MAX_MINUTES} if raw in {"ON", "OFF"} else json.loads(raw)
            minutes = command.get("minutos")
            if command.get("acao") in {"ON", "OFF"} and type(minutes) is int and 1 <= minutes <= MAX_MINUTES:
                on = command["acao"] == "ON"
                simulator.switch(DEVICE_COMMANDS[message.topic], on, minutes)
                with ACK_CONDITION:
                    if command.get("id") in ACKS:
                        ACKS[command["id"]] = "on" if on else "off"
                        ACK_CONDITION.notify_all()
        elif message.topic == SET_SCENARIO:
            simulator.select(raw)
        else:
            JOBS.put_nowait((message.topic, json.loads(raw)))
    except (ValueError, KeyError, TypeError, AttributeError, queue.Full):
        LOG.warning("Evento MQTT inválido ou fila cheia: %s", message.topic)


def parse_lux(raw, *, retained=False):
    try:
        sample = json.loads(raw)
        if isinstance(sample, dict):
            value = float(sample["lux"])
            age = time.time() - float(sample["timestamp"])
        elif not retained:
            value = float(sample)
            age = 0
        else:
            return None
        if math.isfinite(value) and value >= 0 and -5 <= age < 120:
            return value, time.monotonic() - max(age, 0)
    except (ValueError, TypeError, KeyError):
        pass
    return None


class Simulator:
    def __init__(self):
        self.lock = threading.Lock()
        self.scenario = "Normal"
        self.index = 0
        self.sim_until = dict.fromkeys(DEVICES, 0)
        self.wake = threading.Event()
        self.scenario_changed = False

    def select(self, name):
        if name in SCENARIOS:
            with self.lock:
                self.scenario = name
                self.index = 0
                self.scenario_changed = True
                self.wake.set()

    def switch(self, device, on, minutes=MAX_MINUTES):
        with self.lock:
            self.sim_until[device] = time.monotonic() + minutes * 60 if on else 0
            self.wake.set()
            publish(DEVICES[device][2], "ON" if on else "OFF", retain=True)

    def run(self):
        next_reading = 0
        while True:
            try:
                with self.lock:
                    self.wake.clear()
                    now = time.monotonic()
                    if client.is_connected():
                        for device, deadline in self.sim_until.items():
                            if 0 < deadline <= now:
                                publish(DEVICES[device][2], "OFF", retain=True)
                                self.sim_until[device] = 0
                    deadlines = [deadline for deadline in self.sim_until.values() if deadline > now]
                    sample_due = self.scenario_changed or now >= next_reading
                if client.is_connected():
                    if sample_due:
                        self.step()
                        next_reading = now + 10
                    self.wake.wait(max(0, min([next_reading, *deadlines]) - time.monotonic()))
                    continue
            except Exception as error:
                LOG.error("Simulador: %s", type(error).__name__)
            self.wake.wait(1)

    def step(self):
        with self.lock:
            self.scenario_changed = False
            name = self.scenario
            sequence = SCENARIOS[name]
            temperature, humidity = sequence[self.index]
            self.index = (self.index + 1) % len(sequence)
            if self.index == 0:
                self.scenario = "Normal"
            for device, deadline in self.sim_until.items():
                publish(DEVICES[device][2], "ON" if deadline > time.monotonic() else "OFF", retain=True)
        timestamp = time.time()
        publish(SCENARIO, name, retain=True)
        publish(CLIMATE, {"temperatura": temperature, "umidade": humidity,
                          "origem": "simulação", "timestamp": timestamp})
        with sqlite3.connect(DB) as db:
            db.execute("INSERT INTO readings VALUES (?, ?, ?)", (timestamp, temperature, humidity))
            db.execute("DELETE FROM readings WHERE time < ?", (timestamp - 7 * 86400,))


simulator = Simulator()


def http_json(url, body, headers, timeout=12):
    request = urllib.request.Request(url, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def send_text(number, text, source):
    if LIVE and number in ALLOWED:
        try:
            result = http_json(UAZ_URL + "/send/text", {"number": number, "text": text},
                               {"token": TOKEN})
            LOG.info("WhatsApp aceitou envio tipo=%s destinatário=%s", source, number[-4:])
            return result
        except urllib.error.HTTPError as error:
            LOG.error("Falha Uazapi tipo=%s HTTP=%s", source, error.code)
            return None
        except (OSError, ValueError) as error:
            LOG.error("Falha Uazapi tipo=%s erro=%s", source, type(error).__name__)
            return None
    LOG.info("Saída local (%s): %s", source, text)
    return None


def answer(number, text, source="resposta", *, spoken=False):
    publish(BOT_OUT, {"number": number, "text": text, "origem": source, "spoken": spoken})


def parse_event(payload, *, webhook=False):
    token = payload.get("token")
    if not TOKEN or not isinstance(token, str) or not hmac.compare_digest(TOKEN, token):
        return 403, None
    message = payload.get("message")
    if payload.get("EventType") != "messages" or not isinstance(message, dict):
        return 204, None
    if message.get("fromMe") is not False or message.get("isGroup") is not False:
        return 204, None
    if message.get("wasSentByApi"):
        return 204, None
    sender = message.get("sender")
    if not isinstance(sender, str):
        return 204, None
    direct = re.fullmatch(r"([1-9][0-9]{7,14})(?:@s\.whatsapp\.net)?", sender)
    number = direct[1] if direct else None
    if not number and (lid := re.fullmatch(r"([0-9]+)(?::[0-9]+)?@lid", sender)):
        # Uazapi pode incluir o JID telefônico alternativo em eventos com LID.
        alternate = message.get("sender_pn", "")
        if isinstance(alternate, str):
            direct = re.fullmatch(r"([1-9][0-9]{7,14})(?:@s\.whatsapp\.net)?", alternate)
        sender_lid = f"{lid[1]}@lid"
        alternate_number = direct[1] if direct else None
        known_number = LID_ALIASES.get(sender_lid)
        number = alternate_number if alternate_number in ALLOWED else known_number
        if number is None and webhook:
            # Use o chat confirmado pela API apenas em eventos privados e recentes.
            chatid = message.get("chatid")
            timestamp = message.get("messageTimestamp")
            message_id = message.get("messageid")
            if type(timestamp) is int and 0 < timestamp < 10_000_000_000:
                timestamp *= 1_000
            if (isinstance(chatid, str) and type(timestamp) is int
                    and -5_000 <= time.time() * 1_000 - timestamp <= 120_000
                    and isinstance(message_id, str) and 0 < len(message_id) <= 256):
                chat_number = AUTHORIZED_CHAT_JIDS.get(chatid)
                # Se o telefone alternativo divergir, exija que o LID do remetente
                # também tenha sido confirmado pela API como parte do mesmo chat.
                if alternate_number is None or AUTHORIZED_CHAT_JIDS.get(sender_lid) == chat_number:
                    number = chat_number
    text = message.get("text")
    message_id = message.get("messageid") or message.get("id")
    if number not in ALLOWED or not isinstance(message_id, str) or not 0 < len(message_id) <= 256:
        return 204, None
    event = {"number": number, "id": message_id}
    kinds = {str(message.get(field, "")).casefold() for field in ("messageType", "mediaType", "type")}
    if kinds.intersection({"audio", "audiomessage", "ptt", "voice", "voicemessage"}):
        download_id = message.get("id")
        event["audio_id"] = download_id if isinstance(download_id, str) and 0 < len(download_id) <= 256 else message_id
        return 202, event
    if not isinstance(text, str) or not text.strip():
        return 204, None
    return 202, {**event, "text": text.strip()[:500]}


def lookup_candidate(payload):
    """A entrega pode omitir campos que aparecem no registro da mensagem."""
    if payload.get("EventType") != "messages":
        return None
    message = payload.get("message")
    if not isinstance(message, dict) or any(
        message.get(field) is True for field in ("fromMe", "isGroup", "wasSentByApi")
    ):
        return None
    references = {
        value for field in ("id", "messageid")
        if isinstance(value := message.get(field), str) and 0 < len(value) <= 256
    }
    return sorted(references) or None


def resolve_event(references):
    if not TOKEN or not UAZ_URL:
        return None
    headers = {"token": TOKEN}
    identifiers = set(references)
    identifiers.update(value.rsplit(":", 1)[1] for value in references if ":" in value)

    def fetch(path, criteria):
        try:
            return http_json(UAZ_URL + path, criteria, headers)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return {}
            raise

    def identify(result):
        for message in result.get("messages") or []:
            if identifiers.intersection((message.get("id"), message.get("messageid"))):
                event = parse_event({"EventType": "messages", "token": TOKEN, "message": message})[1]
                if event:
                    return event
        return None

    for delay in (0, 1, 2, 4):
        if delay:
            time.sleep(delay)
        for reference in references:
            result = identify(fetch("/message/find", {"id": reference, "limit": 1}))
            if result:
                return result
        if delay == 0:
            continue
        # A referência do webhook pode usar outro JID. Correlacione pelo ID da
        # mensagem consultando apenas as conversas dos telefones autorizados.
        for number in sorted(ALLOWED):
            chat = fetch("/chat/details", {"number": number, "preview": False})
            for jid in dict.fromkeys((chat.get("wa_chatid"), chat.get("wa_chatlid"))):
                if jid:
                    result = identify(fetch("/message/find", {"chatid": jid, "limit": 12}))
                    if result:
                        return result
    LOG.info("Webhook: não foi possível confirmar uma mensagem autorizada no registro da Uazapi")
    return None


def recent_inbox_messages(number, chat_id, cutoff):
    records = http_json(UAZ_URL + "/message/find", {"chatid": chat_id, "limit": 20}, {"token": TOKEN})
    pending = []
    for message in records.get("messages") or []:
        timestamp = message.get("messageTimestamp")
        if type(timestamp) is not int or timestamp < cutoff or timestamp > time.time() * 1000 + 5_000:
            continue
        status, event = parse_event({"EventType": "messages", "token": TOKEN, "message": message})
        if status == 202 and event["number"] == number:
            pending.append((timestamp, event))
    return sorted(pending, key=lambda entry: entry[0])


def reconcile_inbox():
    # Não execute mensagens antigas ao ativar o serviço pela primeira vez.
    started_at = int(time.time() * 1_000)
    chat_ids = {}
    queued = {}
    while True:
        INBOX_WAKE.clear()
        delay = 4
        cutoff = max(started_at, int(time.time() * 1_000) - 120_000)
        queued = {key: timestamp for key, timestamp in queued.items() if timestamp >= cutoff}
        for number in sorted(ALLOWED):
            try:
                if number not in chat_ids:
                    chat = http_json(UAZ_URL + "/chat/details", {"number": number, "preview": False},
                                     {"token": TOKEN})
                    identifiers = [jid for key in ("wa_chatid", "wa_chatlid")
                                   if isinstance(jid := chat.get(key), str)
                                   and re.fullmatch(r"[0-9]+@(lid|s\.whatsapp\.net)", jid)]
                    if not identifiers:
                        continue
                    chat_ids[number] = identifiers[0]
                    for jid in identifiers:
                        AUTHORIZED_CHAT_JIDS[jid] = number
                for timestamp, event in recent_inbox_messages(number, chat_ids[number], cutoff):
                    if event["id"] not in queued:
                        JOBS.put_nowait((BOT_IN, {**event, "via": "consulta_uazapi"}))
                        queued[event["id"]] = timestamp
            except urllib.error.HTTPError as error:
                if error.code == 404:
                    chat_ids.pop(number, None)
                    for jid in [jid for jid, target in AUTHORIZED_CHAT_JIDS.items() if target == number]:
                        AUTHORIZED_CHAT_JIDS.pop(jid, None)
                elif error.code == 429:
                    retry_after = (error.headers or {}).get("Retry-After", "")
                    delay = max(15, int(retry_after)) if retry_after.isdecimal() else 30
                    LOG.warning("Consulta Uazapi limitada, retomando em %s s", delay)
                    break
                else:
                    LOG.warning("Reconciliação da caixa de entrada: HTTP %s", error.code)
            except (OSError, ValueError, TypeError, AttributeError, queue.Full) as error:
                LOG.warning("Reconciliação da caixa de entrada: %s", type(error).__name__)
        if delay == 4:
            INBOX_WAKE.wait(delay)
        else:
            time.sleep(delay)


class Webhook(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def finish_with(self, status, body=None):
        self.send_response(status)
        if body is not None:
            self.send_header("Content-Type", "application/json")
        self.end_headers()
        if body is not None:
            self.wfile.write(json.dumps(body).encode())

    def do_GET(self):
        if self.path == "/health":
            self.finish_with(200 if client.is_connected() else 503,
                             {"mqtt": client.is_connected()})
        else:
            self.finish_with(404)

    def do_POST(self):
        if self.path != "/webhook/uazapi":
            self.finish_with(404)
            return
        try:
            self.connection.settimeout(5)
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 65536:
                self.finish_with(413)
                return
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict):
                raise ValueError("payload")
            status, event = parse_event(payload, webhook=True)
            if status == 204 and (candidate := lookup_candidate(payload)):
                message = payload["message"]
                kind = message.get("messageType")
                kind = kind if isinstance(kind, str) and re.fullmatch(r"[A-Za-z]{1,40}", kind) else "-"
                sender = message.get("sender")
                chatid = message.get("chatid")
                timestamp = message.get("messageTimestamp")
                age = round(time.time() - timestamp / (1_000 if timestamp >= 10_000_000_000 else 1)) if type(timestamp) is int else None
                LOG.info("Webhook incompleto: tipo=%s remetente_lid=%s conversa_autorizada=%s idade_s=%s id_whatsapp=%s via_api=%s",
                         kind, isinstance(sender, str) and sender.endswith("@lid"),
                         isinstance(chatid, str) and chatid in AUTHORIZED_CHAT_JIDS,
                         age, bool(message.get("messageid")), type(message.get("wasSentByApi")).__name__)
                if LIVE:
                    INBOX_WAKE.set()
                else:
                    JOBS.put_nowait((BOT_IN, {"lookup": candidate}))
                status = 202
            if event is not None:
                delivery = publish(BOT_IN, {**event, "via": "webhook"})
                delivery.wait_for_publish(timeout=3)
                if not delivery.is_published():
                    raise RuntimeError("MQTT não confirmou o recebimento")
            self.finish_with(status)
        except (ValueError, TypeError, TimeoutError):
            self.finish_with(400)
        except (RuntimeError, OSError, queue.Full):
            self.finish_with(503)


def configure_broker():
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect_async(os.getenv("MQTT_HOST", "mosquitto"), 1883, 30)
    client.loop_start()


def read_sensor(sensor):
    if sensor == "luminosidade":
        sample = LUX
        if sample and time.monotonic() - sample[1] < 120:
            return {"sensor": sensor, "valor": sample[0], "unidade": "lux", "origem": "celular"}
        return {"erro": "O sensor do celular ainda não forneceu uma leitura disponível."}
    if sensor not in SENSORS:
        return {"erro": "Sensor fora da lista autorizada."}
    with sqlite3.connect(DB) as db:
        row = db.execute("SELECT temperatura, umidade, time FROM readings ORDER BY time DESC LIMIT 1").fetchone()
    if row is None or time.time() - row[2] > 120:
        return {"erro": "Leitura climática indisponível."}
    return {"sensor": sensor, "valor": row[list(SENSORS).index(sensor)], "unidade": SENSORS[sensor],
            "origem": "simulação"}


def read_history(sensor, hours):
    if sensor not in SENSORS or type(hours) is not int or not 1 <= hours <= 24:
        return {"erro": "Escolha temperatura ou umidade e um período de 1 a 24 horas."}
    with sqlite3.connect(DB) as db:
        rows = db.execute("SELECT temperatura, umidade, time FROM readings WHERE time >= ? ORDER BY time",
                          (time.time() - hours * 3600,)).fetchall()
    values = [row[list(SENSORS).index(sensor)] for row in rows]
    if not values:
        return {"erro": "Ainda não há dados nesse período."}
    change = values[-1] - values[0]
    return {"sensor": sensor, "horas_solicitadas": hours, "amostras": len(values),
            "minutos_cobertos": round((rows[-1][2] - rows[0][2]) / 60, 1),
            "media": round(statistics.mean(values), 2), "minimo": min(values), "maximo": max(values),
            "tendencia": ("dados insuficientes" if len(values) == 1 else "subindo" if change > 0
                         else "caindo" if change < 0 else "estável"),
            "unidade": SENSORS[sensor], "origem": "simulação"}


def request_mqtt_confirmation(topic, payload):
    request_id = uuid4().hex
    with ACK_CONDITION:
        ACKS[request_id] = None
        try:
            publish(topic, {**payload, "id": request_id})
            received = ACK_CONDITION.wait_for(lambda: ACKS[request_id] is not None, timeout=12)
            return ACKS[request_id] if received else None
        finally:
            ACKS.pop(request_id, None)


def change_device(device, action, minutes):
    turn_on = action == "ligar"
    group = device == LIGHT_GROUP
    physical = PHYSICAL and (group or device == "arandelas")
    if group and not physical:
        return {"erro": "O controle das quatro luzes físicas está desativado."}
    name, command = ("As quatro luzes da área", PHYS_COMMAND) if group else (DEVICES[device][0], DEVICES[device][3])
    payload = {"acao": "ON" if turn_on else "OFF", "minutos": minutes}
    if group:
        payload["grupo"] = True
    result = request_mqtt_confirmation(PHYS_COMMAND if physical else command, payload)
    if result != ("on" if turn_on else "off"):
        if group:
            return {"erro": "O Home Assistant não confirmou o estado dos quatro canais. Confira as luzes no painel."}
        return {"erro": f"Não foi possível confirmar o estado de {name}."}
    if group:
        return {"grupo_ligado": turn_on, "minutos": minutes}
    return {"dispositivo": name, "estado": "ON" if turn_on else "OFF",
            "origem": "interruptor físico" if physical else "simulação"}


def set_mode(number, mode):
    if number not in ALLOWED or mode not in ("dormir", "normal"):
        return {"erro": "Escolha o modo dormir ou normal."}
    expected = "on" if mode == "dormir" else "off"
    if request_mqtt_confirmation(MODE_COMMAND, {"modo": mode}) != expected:
        return {"erro": "O Home Assistant não confirmou o modo solicitado."}
    return {"modo": mode}


def configure_alert(number, sensor, limit):
    if number != ALERT or number not in ALLOWED:
        return {"erro": "Somente o destinatário configurado dos alertas pode alterar os limites pelo WhatsApp."}
    if sensor not in ALERT_LIMITS:
        return {"erro": "Escolha temperatura ou luminosidade para o alerta."}
    minimum, maximum, unit = ALERT_LIMITS[sensor]
    if type(limit) is not int or not minimum <= limit <= maximum:
        return {"erro": f"Use um valor inteiro entre {minimum:g} e {maximum:g} {unit}."}
    if request_mqtt_confirmation(ALERT_CONFIG, {"sensor": sensor, "limite": limit}) != limit:
        return {"erro": "O Home Assistant não confirmou a configuração do alerta."}
    return {"alerta": sensor, "limite": limit, "unidade": unit}


def request_control(number, device, action, minutes=MAX_MINUTES):
    if (number not in ALLOWED or not isinstance(device, str) or device not in (*DEVICES, LIGHT_GROUP)
            or action not in {"ligar", "desligar"}):
        return {"erro": "Dispositivo ou ação fora da lista autorizada."}
    continuous = device == LIGHT_GROUP and PHYSICAL and action == "ligar" and type(minutes) is int and minutes == 0
    if not continuous and (type(minutes) is not int or not 1 <= minutes <= MAX_MINUTES):
        return {"erro": f"Use um tempo de 1 a {MAX_MINUTES} minutos."}
    if device == LIGHT_GROUP and not PHYSICAL:
        return {"erro": "O controle das quatro luzes físicas está desativado."}
    if (PHYSICAL and device in ("arandelas", LIGHT_GROUP)) or (device == "bomba" and action == "ligar"):
        PENDING[number] = (time.monotonic() + 60, device, action, minutes)
        target = {"arandelas": "as arandelas físicas", LIGHT_GROUP: "as quatro luzes físicas da área",
                  "bomba": "a bomba d’água simulada"}[device]
        if continuous:
            return {"confirmacao": "Confirma manter as quatro luzes físicas acesas até você desligar? "
                                   "Responda SIM em até 60 segundos."}
        return {"confirmacao": f"Confirma {action} {target}? Responda SIM em até 60 segundos."}
    if action == "desligar" and device == "bomba" and PENDING.get(number, (None, None))[1] == "bomba":
        PENDING.pop(number, None)
    return change_device(device, action, minutes)


def declaration(name, description, fields, required):
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": fields, "required": required,
                           "additionalProperties": False}}}


def tool_enum(*values):
    return {"type": "string", "enum": list(values)}


TOOLS = [
    declaration("ler_sensor", "Lê a última medição disponível.",
                {"sensor": tool_enum(*SENSORS, "luminosidade")}, ["sensor"]),
    declaration("consultar_historico", "Resume medições simuladas em até 24 horas.",
                {"sensor": tool_enum(*SENSORS), "horas": {"type": "integer"}}, ["sensor", "horas"]),
    declaration("controlar_dispositivo", "Liga ou desliga luz (arandelas), ar-condicionado, "
                "ventilador, bomba d’água ou umidificador. Use luzes_area para as quatro luzes físicas juntas.",
                {"dispositivo": tool_enum(*DEVICES, LIGHT_GROUP), "acao": tool_enum("ligar", "desligar"),
                 "minutos": {"type": "integer"}}, ["dispositivo", "acao"]),
    declaration("ativar_modo", "Ativa o Modo Dormir ou retorna ao modo normal quando solicitado.",
                {"modo": tool_enum("dormir", "normal")}, ["modo"]),
    declaration("definir_alerta", "Configura o alerta quando o valor atravessa o limite para cima. "
                "Use apenas quando o usuário pedir um alerta acima de um valor inteiro explícito.",
                {"sensor": tool_enum(*ALERT_LIMITS), "limite": {"type": "integer"}}, ["sensor", "limite"]),
]


def tool_result(number, name, args):
    if not isinstance(args, dict):
        return {"erro": "Argumentos inválidos."}
    if name == "ler_sensor" and isinstance(args.get("sensor"), str):
        return read_sensor(args["sensor"])
    if name == "consultar_historico" and isinstance(args.get("sensor"), str):
        return read_history(args["sensor"], args.get("horas"))
    if name == "controlar_dispositivo" and isinstance(args.get("acao"), str):
        return request_control(number, args.get("dispositivo"), args["acao"], args.get("minutos", MAX_MINUTES))
    if name == "ativar_modo":
        return set_mode(number, args.get("modo"))
    if name == "definir_alerta" and isinstance(args.get("sensor"), str):
        return configure_alert(number, args["sensor"], args.get("limite"))
    return {"erro": "Ferramenta ou argumentos fora da lista autorizada."}


def generate_with_groq(number, text, *, spoken=False):
    messages = [
        {"role": "system", "content": (
            "Este é um laboratório de IoT. Responda em português e seja breve. Consulte as ferramentas "
            "para qualquer valor ou estado. Identifique medições simuladas. Controle somente quando "
            "o usuário pedir explicitamente. Para agir, chame a ferramenta correspondente. "
            "Pedidos negados ou condicionais não autorizam acionamento imediato. "
            "Não invente confirmação, cenários ou automações futuras. "
            "Ao resumir o histórico, informe a cobertura real em minutos e a quantidade de amostras."
            + (" Para a resposta falada use português brasileiro, frases completas e unidades por extenso."
               if spoken else "")
        )},
        {"role": "user", "content": text},
    ]
    for turn in range(2):
        response = http_json(
            "https://api.groq.com/openai/v1/chat/completions",
            {"model": MODEL, "messages": messages, "tools": TOOLS,
             "tool_choice": "none" if turn else "auto",
             "reasoning_effort": "low", "max_completion_tokens": 512},
            {"Authorization": f"Bearer {KEY}", "User-Agent": "IoT-Unidade-III/1.0"}, timeout=15,
        )
        message = response["choices"][0]["message"]
        calls = message.get("tool_calls") or []
        if not calls:
            if not turn:
                return ("Não executei nenhuma ação. Para controlar as luzes, diga qual luz quer ligar "
                        "ou desligar. Para consultar sensores, pergunte pela temperatura, umidade ou luminosidade.")
            return (message.get("content") or "").strip()
        if turn or len(calls) != 1:
            return "Faça um pedido por mensagem."
        call = calls[0]
        function = call["function"]
        name = function["name"]
        result = tool_result(number, name, json.loads(function["arguments"]))
        LOG.info("Remetente=%s ferramenta=%s resultado=%s", number[-4:], name, result)
        if name in {"controlar_dispositivo", "definir_alerta", "ativar_modo"}:
            return format_result(result)
        if spoken and name == "ler_sensor":
            return spoken_sensor(result)
        messages.extend([
            {"role": "assistant", "content": message.get("content"), "tool_calls": calls},
            {"role": "tool", "tool_call_id": call["id"], "content": json.dumps(result, ensure_ascii=False)},
        ])
    return ""


def format_result(result):
    if "erro" in result:
        return result["erro"]
    if "confirmacao" in result:
        return result["confirmacao"]
    if "grupo_ligado" in result:
        if result["grupo_ligado"] and result["minutos"] == 0:
            return "As quatro luzes da área estão ligadas e ficam acesas até você desligar."
        return (f"As quatro luzes da área estão ligadas por até {result['minutos']} minutos."
                if result["grupo_ligado"] else "As quatro luzes da área estão desligadas.")
    if "estado" in result:
        if result["dispositivo"] == "Arandelas" and result["origem"] == "interruptor físico":
            return "As arandelas da garagem foram ligadas." if result["estado"] == "ON" else (
                "As arandelas da garagem foram desligadas."
            )
        return f"{result['dispositivo']}: {result['estado']} ({result['origem']})."
    if "modo" in result:
        return "Modo Dormir ativo por até 5 minutos." if result["modo"] == "dormir" else "Modo Normal ativo."
    if "alerta" in result:
        return (f"Alerta de {result['alerta']} configurado para {result['limite']:g} {result['unidade']}. "
                "Avisarei quando a leitura subir de abaixo do limite até ele ou mais.")
    return f"{result['sensor'].capitalize()}: {result['valor']:g} {result['unidade']} ({result['origem']})."


def spoken_sensor(result):
    if "erro" in result:
        return result["erro"]
    value = f"{result['valor']:g}".replace(".", ",")
    templates = {
        "temperatura": "A temperatura simulada agora é de {value} graus Celsius.",
        "umidade": "A umidade simulada agora é de {value} por cento.",
        "luminosidade": "A luminosidade medida pelo celular agora é de {value} lux.",
    }
    return templates[result["sensor"]].format(value=value)


def handle_command(number, text, *, spoken=False):
    command = text.strip().casefold()
    if command == "sim":
        pending = PENDING.pop(number, None)
        if pending and pending[0] >= time.monotonic():
            result = change_device(*pending[1:])
            LOG.info("Remetente=%s confirmou dispositivo=%s ação=%s resultado=%s",
                     number[-4:], pending[1], pending[2], result)
            return format_result(result)
        return "Não há uma confirmação pendente."
    if command == "não":
        PENDING.pop(number, None)
        return "Pedido cancelado."
    keep_lights = re.fullmatch(
        r"(?:por favor,?\s+)?(?:(?:pode|poderia)\s+)?"
        r"(?:/manter luzes|(?:mantenha|manter|deixe|deixa|deixar)\s+(?:todas\s+)?as luzes\s+(?:acesas|ligadas)"
        r"|/?(?:ligar|ligue|acenda)\s+(?:tudo|todas as luzes)\s+sem temporizador)"
        r"(?:,?\s+por favor)?[.!?]*", command,
    )
    if keep_lights:
        return format_result(request_control(number, LIGHT_GROUP, "ligar", 0))
    group_action = re.fullmatch(r"/?(ligar|desligar)\s+(?:tudo|todas as luzes)[.!]?", command)
    if group_action:
        return format_result(request_control(number, LIGHT_GROUP, group_action[1]))
    garage_action = re.fullmatch(
        r"(?:por favor,?\s+)?(?:(?:você\s+)?(?:pode|poderia)\s+)?"
        r"(apague|apaga|apagar|desligue|desliga|desligar|acenda|acende|acender|ligue|liga|ligar)"
        r"\s+(?:(?:a|as)\s+)?arandelas?(?:\s+(?:físicas?(?:\s+da garagem)?|da garagem))?"
        r"(?:,?\s+por favor)?[.!?]*",
        command,
    )
    if garage_action:
        action = "desligar" if garage_action[1].startswith(("apag", "deslig")) else "ligar"
        return format_result(request_control(number, "arandelas", action))
    direct_action = re.fullmatch(r"/(ligar|desligar)\s+(.+)", command)
    if direct_action:
        device = {"luz": "arandelas", "ar": "ar_condicionado", "ar-condicionado": "ar_condicionado",
                  "ar condicionado": "ar_condicionado", "bomba d’água": "bomba",
                  "bomba d'água": "bomba", "bomba de água": "bomba"}.get(direct_action[2], direct_action[2])
        return format_result(request_control(number, device, direct_action[1]))
    direct_mode = re.fullmatch(r"/modo\s+(dormir|normal)", command)
    if direct_mode:
        return format_result(set_mode(number, direct_mode[1]))
    if command.startswith("/alerta"):
        direct_alert = re.fullmatch(r"/alerta (temperatura|luz|luminosidade) (\d{1,6})", command)
        if not direct_alert:
            return "Use /alerta temperatura 32 ou /alerta luz 1000."
        sensor = "temperatura" if direct_alert[1] == "temperatura" else "luminosidade"
        return format_result(configure_alert(number, sensor, int(direct_alert[2])))
    direct_sensor = {"/temperatura": "temperatura", "/umidade": "umidade", "/luz": "luminosidade"}
    if command in direct_sensor:
        result = read_sensor(direct_sensor[command])
        return spoken_sensor(result) if spoken else format_result(result)
    if KEY:
        try:
            reply = generate_with_groq(number, text, spoken=spoken)
            if reply:
                return reply
        except urllib.error.HTTPError as error:
            LOG.warning("Groq indisponível: HTTP %s", error.code)
            if error.code == 429:
                return "A Groq atingiu o limite de uso. Use /temperatura, /umidade, /luz ou /ligar arandelas enquanto isso."
        except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
            LOG.error("Groq indisponível: %s", type(error).__name__)
    return ("Comandos disponíveis: /temperatura, /umidade, /luz, /ligar luz, /ligar ar-condicionado, "
            "/ligar ventilador, /ligar bomba, /ligar umidificador e /modo dormir ou /modo normal. "
            "Use /desligar com os mesmos dispositivos.")


def process_voice(number, audio_id):
    if not VOICE_ENABLED or not KEY:
        answer(number, "O atendimento por áudio ainda não está ativo. Pode mandar a pergunta por texto?")
        return
    try:
        started = time.monotonic()
        audio, mime = voice.download(UAZ_URL, TOKEN, audio_id)
        downloaded = time.monotonic()
        transcript = voice.transcribe(audio, mime, KEY, WHISPER_MODEL)
    except (OSError, ValueError, TypeError, AttributeError) as error:
        LOG.warning("Transcrição indisponível: %s HTTP=%s", type(error).__name__, getattr(error, "code", "-"))
        answer(number, "Não consegui transcrever o áudio. Pode enviar um áudio curto ou escrever a pergunta?")
        return
    if re.fullmatch(r"(sim|não)[.!?]*", transcript, flags=re.IGNORECASE):
        transcript = transcript.rstrip(".!?")
    LOG.info("Remetente=%s áudio transcrito: download=%.2fs whisper=%.2fs",
             number[-4:], downloaded - started, time.monotonic() - downloaded)
    answer(number, handle_command(number, transcript, spoken=True), spoken=True)


def run_commands():
    while True:
        _, job = JOBS.get()
        try:
            if "lookup" in job:
                job = resolve_event(job["lookup"])
                if job is None:
                    continue
            number = job["number"]
            if number not in ALLOWED or not first_receipt("command:" + job["id"]):
                continue
            now = time.monotonic()
            recent = MESSAGE_TIMES[number]
            while recent and recent[0] <= now - 60:
                recent.popleft()
            if len(recent) >= 8:
                LOG.info("Limite por minuto aplicado ao remetente=%s", number[-4:])
                continue
            recent.append(now)
            LOG.info("Pedido aceito via=%s formato=%s", job.get("via", "mqtt"),
                     "áudio" if "audio_id" in job else "texto")
            if "audio_id" in job:
                process_voice(number, job["audio_id"])
                continue
            LOG.info("Remetente=%s pedido=%r", number[-4:], job["text"])
            reply = handle_command(number, job["text"])
            LOG.info("Remetente=%s resposta=%r", number[-4:], reply)
            answer(number, reply)
        except Exception as error:
            LOG.error("Processamento do comando falhou: %s", type(error).__name__)


def alert_message(job):
    if "temperatura" in job:
        temperature = float(job["temperatura"])
        if math.isfinite(temperature) and temperature >= 30:
            return f"Alerta: temperatura simulada atingiu {temperature:g} °C.", "alerta fixo"
        return None
    sensor = job.get("sensor")
    if sensor not in ALERT_LIMITS:
        return None
    minimum, maximum, unit = ALERT_LIMITS[sensor]
    value, limit = float(job["valor"]), float(job["limite"])
    if not (math.isfinite(value) and minimum <= limit <= maximum and value >= limit):
        return None
    label = "temperatura simulada" if sensor == "temperatura" else "luminosidade real do A53"
    return f"Alerta: {label} atingiu {value:g} {unit} (limite de {limit:g} {unit}).", "alerta personalizado"


def send_voice_or_text(job):
    number, text, source = job["number"], job["text"], job["origem"]
    if LIVE and VOICE_ENABLED and number in ALLOWED and ELEVEN_KEY and re.fullmatch(r"[A-Za-z0-9]+", ELEVEN_VOICE):
        try:
            started = time.monotonic()
            audio = voice.synthesize(text, ELEVEN_KEY, ELEVEN_VOICE, ELEVEN_MODEL)
            synthesized = time.monotonic()
            encoded = base64.b64encode(audio).decode("ascii")
            result = http_json(UAZ_URL + "/send/media",
                               {"number": number, "type": "audio", "file": "data:audio/mpeg;base64," + encoded},
                               {"token": TOKEN}, timeout=22)
            if not isinstance(result, dict) or result.get("error") or result.get("status") in {"error", "failed"}:
                raise ValueError("A Uazapi recusou o áudio")
            LOG.info("WhatsApp aceitou resposta de voz destinatário=%s síntese=%.2fs envio=%.2fs",
                     number[-4:], synthesized - started, time.monotonic() - synthesized)
            return
        except (OSError, ValueError, TypeError, AttributeError) as error:
            LOG.warning("Resposta de voz indisponível: %s HTTP=%s", type(error).__name__, getattr(error, "code", "-"))
    send_text(number, text, source)


def run_voice_outbox():
    while True:
        send_voice_or_text(VOICE_OUTGOING.get())


def run_outbox():
    while True:
        topic, job = OUTGOING.get()
        try:
            if topic == ALERT_TOPIC:
                message = alert_message(job)
                if message and first_receipt("heat:" + job["id"]):
                    send_text(ALERT, *message)
            elif job.get("spoken"):
                try:
                    VOICE_OUTGOING.put_nowait(job)
                except queue.Full:
                    send_text(job["number"], job["text"], job["origem"])
            else:
                send_text(job["number"], job["text"], job["origem"])
        except Exception as error:
            LOG.error("Processamento da saída falhou: %s", type(error).__name__)


def main():
    if LIVE and (not UAZ_URL.startswith("https://") or not TOKEN or not ALLOWED or ALERT not in ALLOWED):
        raise SystemExit("Configure URL HTTPS, token da instância e números autorizados.")
    initialize_db()
    configure_broker()
    for task in (simulator.run, run_commands, run_outbox, run_voice_outbox):
        threading.Thread(target=task, daemon=True).start()
    if LIVE:
        threading.Thread(target=reconcile_inbox, daemon=True).start()
    LOG.info("Projeto iniciado (WhatsApp real=%s, Groq configurada=%s, atuador físico=%s)",
             LIVE, bool(KEY), PHYSICAL)
    ThreadingHTTPServer(("0.0.0.0", 8765), Webhook).serve_forever()


if __name__ == "__main__":
    main()
