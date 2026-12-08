# Monitoramento IoT da área externa

Projeto final de Internet das Coisas, Unidade III. **Marcos e Herick**.

Um Galaxy A53 envia a luminosidade real ao Home Assistant. Um simulador publica temperatura e umidade no Mosquitto. O painel acompanha as leituras e o Home Assistant dispara alertas pelo WhatsApp. O bot usa a Uazapi como canal e a Groq, com GPT-OSS 120B, para interpretar pedidos em linguagem natural.

A aba **Dispositivos e modos** reúne arandelas, ar-condicionado, ventilador, bomba d’água e umidificador simulados. O **Modo Dormir** aplica regras de contexto e reage à umidade. A demonstração pode ser executada pelo painel ou pelo WhatsApp, conforme o [guia do modo](home-assistant/unidade3/README.md#controlar-dispositivos-e-demonstrar-o-modo-dormir).

O recurso de voz recebe áudios pelo WhatsApp, transcreve com Whisper na Groq e gera uma resposta falada com a ElevenLabs. A [configuração de voz](home-assistant/unidade3/README.md#conversar-por-voz-no-whatsapp) usa a mesma lista de remetentes do bot.

## Entrega

| Material | Arquivo |
| --- | --- |
| Apresentação com arquitetura, fluxos, testes e instalação | [Apresentação em PDF](docs/Apresentacao-IoT-Marcos-e-Herick.pdf) |
| Relatório técnico de duas páginas | [Relatório em PDF](docs/Relatorio-Unidade-III.pdf) |
| Tutorial de instalação, configuração e operação | [Guia da Unidade III](home-assistant/unidade3/README.md) |
| Roteiro da demonstração | [Roteiro do vídeo](home-assistant/unidade3/ROTEIRO-VIDEO.md) |

## Executar no Windows

1. Abra o Docker Desktop e deixe o motor Linux em execução.
2. Clone ou baixe este repositório. Na raiz, abra o PowerShell e rode:

   ```powershell
   & ./home-assistant/unidade3/instalar.ps1
   ```

3. Abra o [Home Assistant local](http://127.0.0.1:8123). Na primeira instalação, conclua o cadastro e adicione a integração MQTT usando o broker `mosquitto`, porta `1883`.
4. Abra o painel **Unidade III**. Para ativar a Groq, o WhatsApp e o Galaxy A53 na rede local, siga o [guia de configuração](home-assistant/unidade3/README.md).

## Onde está cada parte

| Componente | Código ou configuração |
| --- | --- |
| Home Assistant e broker | [Compose](home-assistant/compose.yaml), [Mosquitto](home-assistant/mosquitto.conf) |
| Bot, agente e acesso do Samsung pela rede local | [Compose da Unidade III](home-assistant/compose.unidade3.yaml), [Compose da rede local](home-assistant/compose.lan.yaml) |
| Simulador, cliente MQTT, bot Uazapi e ferramentas Groq | [app.py](home-assistant/unidade3/app.py), [integração de voz](home-assistant/unidade3/voice.py) |
| Entidades auxiliares, automações, limites de alerta e painel | [Pacote do Home Assistant](home-assistant/unidade3/ha-package.yaml), [Dashboard](home-assistant/unidade3/dashboard.yaml) |
| Credenciais e webhook | [Exemplo de configuração](home-assistant/unidade3/.env.example), [Cadastro local](home-assistant/unidade3/configurar-contas.ps1), [Registro do webhook](home-assistant/unidade3/registrar-webhook.ps1) |
| Testes | [smoke_test.py](home-assistant/unidade3/smoke_test.py) |

## Estado da demonstração

- **Validado.** Os dados climáticos simulados chegaram ao painel. O alerta obrigatório de 30 °C e respostas do bot foram entregues pelo WhatsApp. O Galaxy A53 forneceu luminosidade real. A Groq consultou o histórico de umidade.
- **Luminosidade.** O limite ajustável e a lógica do alerta estão implementados. A apresentação registra separadamente a medição real e o teste de campo do alerta.
- **Interruptor físico.** O Home Assistant importou os quatro canais do NEO Avant INT NEO 4 pela integração Tuya. O teste pelo WhatsApp acionou a arandela no canal 1. O painel e o bot também oferecem comandos para as quatro luzes juntas. [Passo a passo da integração](home-assistant/unidade3/README.md#ligar-os-aparelhos-reais)

O Galaxy A53 usa o aplicativo oficial Home Assistant Companion. O vínculo do aparelho e as credenciais de cada instalação são configurados localmente. Os arquivos `.env`, `.env.groq` e `.env.elevenlabs` ficam fora do Git. O uso de ferramentas de IA no desenvolvimento e na preparação do material está descrito no guia e na apresentação.
