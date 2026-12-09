"""Valida o fluxo MQTT instalado sem acionar interruptor nem WhatsApp reais."""

import base64
import json
import os
import queue
import time
import urllib.error
from unittest.mock import patch

import paho.mqtt.client as mqtt

import app
import voice


def require(condition, explanation):
    if not condition:
        raise AssertionError(explanation)


def test_webhook_and_agent():
    require(app.parse_lux(json.dumps({"lux": 25, "timestamp": time.time()}), retained=True)[0] == 25,
            "Leitura retida válida deve ser recuperada após reinício")
    require(app.parse_lux(json.dumps({"lux": 25, "timestamp": time.time() - 180}), retained=True) is None,
            "Leitura retida antiga deve ser descartada")
    number = "5511999999999"
    payload = {"token": "fake", "EventType": "messages",
               "message": {"sender": number + "@s.whatsapp.net", "fromMe": False, "isGroup": False,
                           "id": "test", "text": "Qual é a temperatura?"}}
    with patch.multiple(app, TOKEN="fake", ALLOWED={number}, KEY="fake",
                        LID_ALIASES={"123456789@lid": number}):
        require(app.parse_event(payload)[0] == 202, "Webhook deve aceitar remetente autorizado")
        require(app.parse_event({**payload, "token": "bad"})[0] == 403, "Token inválido")
        group = {**payload["message"], "isGroup": True}
        require(app.parse_event({**payload, "message": group})[0] == 204, "Grupos ignorados")
        require(app.lookup_candidate({**payload, "message": group}) is None, "Não consultar grupos")
        incomplete = {**payload, "message": {"id": "test", "text": "/luz"}}
        require(app.parse_event(incomplete)[0] == 204, "Evento sem remetente exige consulta")
        require(app.lookup_candidate(incomplete) == ["test"], "Recuperação usa o ID exato da Uazapi")
        with patch.object(app, "UAZ_URL", "https://example.invalid"), patch.object(
            app, "http_json", return_value={"messages": [payload["message"]]},
        ), patch.object(app.time, "sleep"):
            require(app.resolve_event(["test"])["number"] == number, "Resposta autenticada recupera o remetente")
            require(app.resolve_event(["other"]) is None, "Resultado de outro ID é descartado")
        alternate = {**payload["message"], "messageid": "wa-id"}
        with patch.object(app, "UAZ_URL", "https://example.invalid"), patch.object(
            app, "http_json", side_effect=[{}, {}, {"wa_chatid": "chat"}, {"messages": [alternate]}],
        ), patch.object(app.time, "sleep"):
            require(app.resolve_event(["outra-conta:wa-id"])["number"] == number,
                    "Pesquisa na conversa autorizada correlaciona o ID original do WhatsApp")
        message = {**payload["message"], "sender": "5511888888888@s.whatsapp.net"}
        require(app.parse_event({**payload, "message": message})[0] == 204, "Remetente não autorizado")
        message = {**payload["message"], "sender": "123456789@lid"}
        require(app.parse_event({**payload, "message": message})[1]["number"] == number,
                "LID confirmado corresponde ao número autorizado")
        misleading_phone = "5511888888888@s.whatsapp.net"
        require(app.parse_event({**payload, "message": {**message, "sender_pn": misleading_phone}},
                                webhook=True)[1]["number"] == number,
                "Telefone alternativo divergente não invalida um LID já confirmado")
        require(app.parse_event({**payload, "message": {**message, "sender": "123456789:2@lid"}})[0] == 202,
                "LID com identificador de dispositivo mantém o vínculo autorizado")
        require(app.parse_event({**payload, "message": {**message, "sender": "987654321@lid"}})[0] == 204,
                "LID desconhecido deve ser ignorado")
        now = int(time.time() * 1_000)
        known_chat = "123456789@lid"
        early = {**message, "sender": "987654321@lid", "chatid": known_chat,
                 "messageTimestamp": now, "messageid": "wa-id"}
        with patch.object(app, "AUTHORIZED_CHAT_JIDS", {known_chat: number}):
            require(app.parse_event({**payload, "message": early}, webhook=True)[1]["id"] == "wa-id",
                    "Webhook recente em conversa privada confirmada pela Uazapi")
            require(app.parse_event({**payload, "message": {**early, "messageTimestamp": now // 1000}},
                                    webhook=True)[0] == 202, "Webhook com horário em segundos")
            require(app.parse_event({**payload, "message": {**early, "sender": "5511888888888@s.whatsapp.net"}},
                                    webhook=True)[0] == 204, "Chat conhecido não autoriza telefone diferente")
            require(app.parse_event({**payload, "message": {**early, "isGroup": True}}, webhook=True)[0] == 204,
                    "Chat conhecido não autoriza mensagens de grupo")
            require(app.parse_event({**payload, "message": {**early, "messageTimestamp": now - 180_000}},
                                    webhook=True)[0] == 204, "Webhook antigo não usa a autorização por chat")
            require(app.parse_event({**payload, "message": {**early, "sender_pn": misleading_phone}},
                                    webhook=True)[0] == 204, "LID desconhecido com telefone divergente é ignorado")
        recent = {**message, "messageTimestamp": now}
        with patch.object(app, "http_json", return_value={"messages": [
            {**recent, "id": "outbound", "fromMe": True},
            {**recent, "id": "stale", "messageTimestamp": now - 5_000},
            recent,
        ]}):
            recovered = app.recent_inbox_messages(number, "123456789@lid", now - 1_000)
            require(len(recovered) == 1 and recovered[0][1]["id"] == "test",
                    "Conciliação autoriza só a mensagem nova e recebida da conversa correspondente")
        tool_call = {"id": "call_temperature", "type": "function",
                     "function": {"name": "ler_sensor", "arguments": '{"sensor":"temperatura"}'}}
        replies = [{"choices": [{"message": message}]} for message in
                   ({"content": None, "tool_calls": [tool_call]}, {"content": "A temperatura simulada é 24 °C."})]
        with patch.object(app, "http_json", side_effect=replies) as api:
            require("24 °C" in app.generate_with_groq(number, payload["message"]["text"]),
                    "Agente deve retornar a resposta baseada na ferramenta")
            messages = api.call_args.args[1]["messages"]
            require(messages[2]["tool_calls"][0] == tool_call, "Chamada da ferramenta preservada")
            require(messages[3]["tool_call_id"] == tool_call["id"], "Resposta correlacionada à ferramenta")
            require(json.loads(messages[3]["content"])["origem"] == "simulação", "Leitura real do simulador")
        quota_error = urllib.error.HTTPError("https://api.groq.com", 429, "quota", {}, None)
        with patch.object(app, "http_json", side_effect=quota_error) as api:
            require("limite" in app.handle_command(number, "Está quente?"), "Falha de cota explicada")
            require("°C" in app.handle_command(number, "/temperatura"), "Comando direto funciona sem Groq")
            require(api.call_count == 1, "Fallback não consome outra requisição")
        with patch.object(app, "http_json", return_value={"choices": [{"message": {
            "content": "Já vou desligar as arandelas.",
        }}]}):
            require(app.generate_with_groq(number, "Faça o pedido anterior", spoken=True)
                    .startswith("Não executei nenhuma ação."), "Sem ferramenta, não promete acionamento")
        with patch.object(app, "PHYSICAL", True), patch.object(app, "change_device") as act:
            require("confirmacao" in app.request_control(number, "arandelas", "ligar"), "Confirmação")
            require(not act.called, "Sem acionamento antes de SIM")
            require("erro" in app.request_control(number, "tomada", "ligar"), "Bloqueio de dispositivo")
            app.PENDING.clear()
        with patch.object(app, "PHYSICAL", True), patch.object(
            app, "request_mqtt_confirmation", return_value="off",
        ) as confirm:
            require("Responda SIM" in app.handle_command(number, "Pode apagar as arandelas da garagem, por favor?",
                                                        spoken=True), "Voz pede confirmação para arandelas físicas")
            confirm.assert_not_called()
            require(app.handle_command(number, "SIM") == "As arandelas da garagem foram desligadas.",
                    "Confirmação de arandelas com linguagem natural")
            confirm.assert_called_once_with(app.PHYS_COMMAND, {"acao": "OFF", "minutos": 5})
            confirm.reset_mock()
            require("quatro luzes físicas" in app.handle_command(number, "desligar tudo"), "Grupo pede SIM")
            confirm.assert_not_called()
            require("quatro luzes da área estão desligadas" in app.handle_command(number, "SIM"),
                    "Grupo confirma o estado das quatro luzes")
            confirm.assert_called_once_with(app.PHYS_COMMAND, {"acao": "OFF", "minutos": 5, "grupo": True})
        with patch.object(app, "PHYSICAL", True), patch.object(
            app, "request_mqtt_confirmation", return_value="on",
        ) as confirm:
            require("até você desligar" in app.handle_command(number, "mantenha todas as luzes acesas", spoken=True),
                    "Iluminação contínua exige confirmação")
            confirm.assert_not_called()
            require("ficam acesas até você desligar" in app.handle_command(number, "SIM"),
                    "Confirmação descreve a iluminação contínua")
            confirm.assert_called_once_with(app.PHYS_COMMAND, {"acao": "ON", "minutos": 0, "grupo": True})
            require("erro" in app.request_control(number, "bomba", "ligar", 0), "Bomba mantém o limite")
        with patch.object(app, "PHYSICAL", False), patch.object(
            app, "request_mqtt_confirmation", side_effect=["on", "on", "on", "off"],
        ) as confirm:
            require("Ventilador: ON" in app.handle_command(number, "/ligar ventilador"), "Ventilador simulado")
            require("Ar-condicionado: ON" in app.handle_command(number, "/ligar ar-condicionado"), "Ar simulado")
            require("Responda SIM" in app.handle_command(number, "/ligar bomba"), "Bomba pede confirmação")
            require(confirm.call_count == 2, "Bomba ainda não recebeu comando")
            require("Bomba d’água: ON" in app.handle_command(number, "SIM"), "Bomba confirmou")
            require(confirm.call_args.args[0] == app.DEVICES["bomba"][3], "Confirmação aciona só a bomba")
            require("Modo Normal" in app.handle_command(number, "/modo normal"), "Comando de modo")
            require(confirm.call_args.args[0] == app.MODE_COMMAND, "Modo solicitado ao Home Assistant")
    print("OK: webhook, remetentes, ferramenta Groq simulada, fallback HTTP 429 e confirmação")


def test_custom_alerts():
    number = "5511999999999"
    with patch.multiple(app, ALERT=number, ALLOWED={number}), patch.object(
        app, "request_mqtt_confirmation", return_value=1000,
    ) as confirm:
        require("1000 lux" in app.handle_command(number, "/alerta luz 1000"), "Confirmação do limite")
        confirm.assert_called_once_with(app.ALERT_CONFIG, {"sensor": "luminosidade", "limite": 1000})
        require("erro" in app.configure_alert("5511888888888", "temperatura", 32), "Limite protegido")
        require("erro" in app.configure_alert(number, "temperatura", 61), "Faixa validada")
    require(app.alert_message({"temperatura": 30})[0].endswith("30 °C."), "Alerta fixo preservado")
    require(app.alert_message({"sensor": "temperatura", "valor": 32, "limite": 32})[0].endswith("(limite de 32 °C)."),
            "Texto do alerta personalizado de temperatura")
    require(app.alert_message({"sensor": "luminosidade", "valor": 999, "limite": 1000}) is None,
            "Leitura de luz abaixo do limite não gera mensagem")
    require("1000 lux" in app.alert_message({"sensor": "luminosidade", "valor": 1000, "limite": 1000})[0],
            "Limite de luz incluso")
    print("OK: configuração dos alertas, limite, destinatário e mensagens")


def test_voice():
    number = "5511999999999"
    event = {"EventType": "messages", "token": "fake", "message": {
        "sender": number + "@s.whatsapp.net", "fromMe": False, "isGroup": False,
        "id": "provider-id", "messageid": "wa-id", "messageType": "AudioMessage", "text": "",
    }}
    audio = b"OggS-test"
    download = json.dumps({"base64Data": base64.b64encode(audio).decode(), "mimetype": "audio/ogg; codecs=opus"})
    with patch.multiple(app, TOKEN="fake", KEY="fake", LIVE=True, ALLOWED={number}, VOICE_ENABLED=True,
                        ELEVEN_KEY="fake", ELEVEN_VOICE="abc123"), patch.object(
        voice, "post", side_effect=[download.encode(), b'{"text":"Qual a temperatura?"}', b"ID3-test"],
    ) as post, patch.object(app, "handle_command", return_value="A temperatura é 24 graus.") as command, patch.object(
        app, "answer",
    ) as reply, patch.object(app, "http_json", return_value={"status": "Pending"}) as send:
        status, job = app.parse_event(event)
        require(status == 202 and job["audio_id"] == "provider-id" and job["id"] == "wa-id", "Áudio sem texto")
        require(app.parse_event({**event, "message": {**event["message"], "sender": "5511888888888"}})[0] == 204,
                "Áudio de remetente não autorizado")
        app.process_voice(number, job["audio_id"])
        command.assert_called_once_with(number, "Qual a temperatura?", spoken=True)
        reply.assert_called_once_with(number, "A temperatura é 24 graus.", spoken=True)
        app.send_voice_or_text({"number": number, "text": "A temperatura é 24 graus.", "origem": "resposta"})
        require(send.call_args.args[0].endswith("/send/media"), "Resposta por áudio")
        require(send.call_args.args[1]["file"] == "data:audio/mpeg;base64,SUQzLXRlc3Q=", "MP3 no corpo do envio")
        require(b'filename="pedido.ogg"' in post.call_args_list[1].args[1], "Upload do áudio por multipart")
        payload = json.loads(post.call_args_list[2].args[1])
        require(payload["language_code"] == "pt" and payload["text"].startswith("[Brazilian Portuguese accent] "),
                "Idioma e sotaque da resposta falada")
        with patch.object(voice, "synthesize", side_effect=OSError), patch.object(app, "send_text") as fallback:
            app.send_voice_or_text({"number": number, "text": "Resposta", "origem": "resposta"})
            fallback.assert_called_once_with(number, "Resposta", "resposta")
    with patch.object(app, "read_sensor", return_value={"sensor": "temperatura", "valor": 24.5}):
        require(app.handle_command(number, "/temperatura", spoken=True)
                == "A temperatura simulada agora é de 24,5 graus Celsius.", "Temperatura adequada à fala")
    print("OK: áudio autorizado, download, Whisper, português brasileiro, frase de sensor e fallback em texto")


def test_mqtt():
    events = queue.Queue()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect = lambda conn, *_: conn.subscribe(
        [(topic, 1) for topic in (app.CLIMATE, app.ALERT_TOPIC, app.SIM_STATE)])
    client.on_message = lambda _, __, msg: events.put((msg.topic, msg.payload.decode()))
    client.connect(os.getenv("MQTT_HOST", "mosquitto"))
    client.loop_start()

    def wait_for(topic, predicate, seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                received_topic, value = events.get(timeout=max(0.1, deadline - time.monotonic()))
            except queue.Empty:
                break
            if received_topic == topic and predicate(value):
                return value
        raise AssertionError(f"Evento esperado ausente: {topic}")

    try:
        client.publish(app.SET_SCENARIO, "Normal", qos=1)
        wait_for(app.CLIMATE, lambda msg: json.loads(msg)["temperatura"] == 24, 14)
        client.publish(app.SIM_COMMAND, "ON", qos=1)
        wait_for(app.SIM_STATE, lambda value: value == "ON", 4)
        client.publish(app.SIM_COMMAND, "OFF", qos=1)
        wait_for(app.SIM_STATE, lambda value: value == "OFF", 4)
        client.publish(app.SET_SCENARIO, "Onda de calor", qos=1)
        deadline = time.monotonic() + 43
        readings = []
        alerts = []
        while time.monotonic() < deadline:
            try:
                topic, value = events.get(timeout=max(0.1, deadline - time.monotonic()))
            except queue.Empty:
                break
            if topic == app.CLIMATE:
                state = json.loads(value)
                readings.append(state["temperatura"])
                require(state["origem"] == "simulação" and 0 <= state["umidade"] <= 100,
                        "Leitura de umidade inválida")
            if topic == app.ALERT_TOPIC:
                alerts.append(json.loads(value)["temperatura"])
            if readings[-1:] == [28]:
                break
        require(readings[:4] == [29, 30, 32, 28], f"Cenário incorreto: {readings}")
        require(alerts == [30], f"Esperado um único alerta a 30 °C, observado {alerts}")
        print(f"OK: MQTT, arandelas simuladas, leituras {readings}, alerta único do HA a {alerts[0]} °C")
    finally:
        client.publish(app.SIM_COMMAND, "OFF", qos=1).wait_for_publish(timeout=3)
        client.disconnect()
        client.loop_stop()


if __name__ == "__main__":
    require(not app.LIVE and not app.PHYSICAL, "Desative integrações reais antes deste teste.")
    test_mqtt()
    test_webhook_and_agent()
    test_custom_alerts()
    test_voice()
