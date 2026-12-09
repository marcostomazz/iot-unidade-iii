# Unidade III · Monitoramento da área externa

Projeto final de IoT em dupla, com Herick. O sensor simula temperatura e umidade, o Home Assistant exibe e registra as leituras, e o agente interpreta mensagens de WhatsApp pela Groq. O sensor de luz do Galaxy A53 é a integração adicional prevista. O Tab S9 FE pode mostrar o painel e o iPhone pode enviar os comandos.

## Iniciar no Windows

Com Docker Desktop ligado, execute da raiz deste repositório:

```powershell
& ./home-assistant/unidade3/instalar.ps1
```

Na primeira instalação em uma máquina nova, crie a conta em http://127.0.0.1:8123/ e adicione a integração **MQTT**, broker `mosquitto`, porta `1883`. O painel fica em **Unidade III**, em http://127.0.0.1:8123/unidade-iii/area. O instalador preserva a configuração anterior, valida o YAML e reinicia o Home Assistant. Se já existir uma seção `lovelace` ou `homeassistant` personalizada, o instalador pede integração manual para evitar duplicação.

```powershell
$compose = @('-f', 'home-assistant/compose.yaml', '-f', 'home-assistant/compose.unidade3.yaml')
docker compose @compose ps
docker compose @compose logs --tail 50 unidade3
docker compose @compose exec -T unidade3 python /projeto/smoke_test.py
```

O teste de fumaça usa arandelas simuladas e WhatsApp desativado. Observa o cenário 29, 30, 32 e 28 °C, verifica um único alerta MQTT a 30 °C, testa o retorno de estado do atuador simulado e usa respostas simuladas da Groq para testar o protocolo das ferramentas.

## Ativar Groq e Uazapi

Para cadastrar a chave da Groq com entrada oculta, execute `& ./home-assistant/unidade3/configurar-contas.ps1 -ConfigurarGroq`. O arquivo local `.env.groq` prevalece sobre a configuração de modelo em `.env` e é ignorado pelo Git. O modelo padrão é `openai/gpt-oss-120b`. A consulta em linguagem natural pode usar duas requisições, uma para escolher a ferramenta e outra para apresentar o resultado. Consulte a [cota da sua organização](https://console.groq.com/settings/limits). Se a API devolver HTTP 429, o bot informa o limite e os comandos diretos seguem disponíveis.

1. Execute `& ./home-assistant/unidade3/configurar-contas.ps1` para usar uma instância existente. Para criar uma instância exclusiva, passe `-CriarInstancia`, digite o token administrativo com entrada oculta e confirme o pareamento no WhatsApp. O token administrativo é usado apenas na criação. O arquivo `home-assistant/unidade3/.env` é ignorado pelo Git. O número do remetente da demonstração precisa ser distinto do número conectado à instância.
2. Aponte um endpoint HTTPS acessível à Uazapi para o bot em `127.0.0.1:8765`. A URL de destino termina em `/webhook/uazapi`. Pode ser um túnel HTTPS ou um relé já usado na sua infraestrutura. A URL precisa chegar ao serviço deste computador. Para demonstração com cloudflared instalado, `cloudflared tunnel --url http://127.0.0.1:8765` fornece uma URL temporária. Exponha apenas o serviço do bot.
3. Passe a URL completa a `& ./home-assistant/unidade3/registrar-webhook.ps1 -WebhookUrl 'https://SEU-ENDERECO/webhook/uazapi'`. O script acrescenta o destino para o evento `messages`, preservando o webhook anterior caso a instância já atenda outro sistema. O receptor valida o token, ignora mensagens próprias e de grupos, e confere o remetente com a lista autorizada.
4. Recrie o serviço com `docker compose @compose up -d --force-recreate unidade3`. Com `WHATSAPP_ENABLED=false`, uma mensagem recebida pode ser exercitada e a resposta sai apenas no log. Para validar envios reais, altere o valor para `true` e recrie o serviço novamente.
5. De um número autorizado, teste `/temperatura`, “Qual foi a umidade na última hora?” e `/ligar arandelas`. Depois, selecione **Onda de calor** no painel e confirme a entrega do alerta. Desativar a Groq deve preservar os comandos com barra e o alerta.

## Configurar e testar alertas

No cartão **Limites de alerta no WhatsApp**, ajuste a temperatura em °C e a luminosidade em lux e ligue o controle de cada alerta. O destinatário configurado em `ALERT_NUMBER` também pode enviar “Me avisa quando a luminosidade chegar a 1000 lux” ou usar `/alerta luz 1000`. Para temperatura, use `/alerta temperatura 32`. A resposta é enviada após o Home Assistant confirmar a alteração. Os limites ficam salvos no Home Assistant.

Os alertas saem quando uma leitura válida sobe de abaixo do limite até o limite ou mais. Não há novo alerta enquanto as leituras permanecem acima do limiar. Alterar um limite, por si só, não envia uma mensagem. A regra obrigatória de 30 °C continua ativa. Quando o limite personalizado também é 30 °C, vale apenas o alerta obrigatório.

- **Temperatura simulada.** Com o limite personalizado em 30 °C, selecione **Onda de calor** e confirme uma mensagem quando a sequência chegar a 30 °C. Com o limite em 32 °C, o mesmo cenário permite observar também o alerta personalizado.
- **Luminosidade real.** Com limite de 1.000 lux, mantenha o A53 em um local pouco iluminado até o painel registrar um valor abaixo desse limite. Depois leve o aparelho para um ponto bem claro e aguarde a próxima medição. Confira que o alerta mostra o valor em lux e o limite escolhido.

Se a Uazapi entregar um identificador `@lid` sem o número alternativo do remetente, confirme a correspondência com o telefone autorizado na API da própria instância antes de preencher `WHATSAPP_LID_ALIASES` no `.env`. Use o formato `ID@lid:NUMERO`; mantenha os números dessa lista também em `ALLOWED_NUMBERS`.

Com o WhatsApp ativo, o bot também verifica as mensagens recentes das conversas dos números autorizados a cada quatro segundos. Um webhook autenticado com metadados incompletos antecipa essa verificação. O filtro de horário evita executar mensagens antigas ao iniciar o serviço, e a mesma deduplicação vale para o webhook e a consulta à Uazapi. Se a Uazapi limitar as consultas, o bot pausa a consulta periódica e continua aceitando webhooks.

Se o túnel temporário da Cloudflare mudar de URL, valide o novo destino em `/health` e rode `registrar-webhook.ps1` com o novo `-WebhookUrl` e a opção `-RenovarTunelTemporario`. Essa opção substitui o destino temporário anterior do projeto quando há somente um.

## Conversar por voz no WhatsApp

Uma mensagem de áudio de um número autorizado é baixada pela Uazapi. A Groq transcreve a fala em português com `whisper-large-v3-turbo`, e o agente usa a transcrição para chamar as mesmas ferramentas dos comandos escritos. A ElevenLabs sintetiza a resposta e a Uazapi a entrega como áudio reproduzível na conversa. Mensagens escritas e alertas continuam em texto. Se a síntese ou o envio por áudio falhar, o bot tenta entregar a resposta escrita. A confirmação da bomba e das arandelas físicas continua valendo.

1. Na ElevenLabs, selecione uma voz que você possa usar em português, copie o **Voice ID** e crie uma chave com permissão **Text to Speech**. A Groq usa a chave já cadastrada no projeto.
2. Na raiz do projeto, execute `& ./home-assistant/unidade3/configurar-contas.ps1 -ConfigurarElevenLabs`. Informe o Voice ID e cole a chave na entrada oculta. O arquivo `.env.elevenlabs` fica local.
3. Execute `docker compose -f home-assistant/compose.yaml -f home-assistant/compose.unidade3.yaml up -d --no-deps --force-recreate unidade3`.
4. Do WhatsApp autorizado, grave “Qual é a luminosidade agora?”. Depois grave “Ative o Modo Dormir” e confira o estado no painel. Prefira uma solicitação por áudio. O bot aceita arquivos de até 5 MiB e mantém o áudio em memória durante o processamento.

Para testar a transcrição com respostas em texto antes de cadastrar a ElevenLabs, defina `WHATSAPP_VOICE_ENABLED=true` no `.env` da Unidade III e recrie o serviço. O padrão é `eleven_v4_turbo`, com indicação de sotaque brasileiro e idioma português. Para leituras de sensores, o bot monta uma frase com a unidade por extenso. Para trocar o timbre, configure `ELEVENLABS_VOICE_ID` com uma voz disponível para sua conta. Consulte os contratos e as cotas nas documentações. [Groq](https://console.groq.com/docs/speech-to-text) · [ElevenLabs](https://elevenlabs.io/docs/api-reference/text-to-speech/convert) · [Uazapi](https://www.postman.com/augustofcs/uazapi-v2/request/enerb9a/enviar-media)

## Controlar dispositivos e demonstrar o Modo Dormir

Na aba [Dispositivos e modos](http://127.0.0.1:8123/unidade-iii/dispositivos), controle as arandelas, o ar-condicionado, o ventilador, a bomba d’água e o umidificador simulados. Cada acionamento dura até cinco minutos. O botão que liga a bomba pede confirmação no painel. No WhatsApp, envie `/ligar bomba` e responda `SIM` em até 60 segundos. Para cancelar, responda `NÃO` ou peça `/desligar bomba`.

No WhatsApp, aceitamos `/ligar luz`, `/ligar ar-condicionado`, `/ligar ventilador`, `/ligar bomba` e `/ligar umidificador`. Use `/desligar` com os mesmos nomes. A Groq pode interpretar pedidos como “Ligue o ventilador por dois minutos”. O modo pode ser escolhido pelo botão no painel ou por `/modo dormir` e `/modo normal`.

1. Acenda a luz simulada e ligue o ventilador. Deixe o ar-condicionado desligado.
2. Ative o **Modo Dormir**. Observe a luz, o ventilador e a bomba desligarem e o ar-condicionado ligar se estiver desligado.
3. Selecione **Ar seco** no cartão do modo. A sequência simulada de 39%, 34% e 47% liga o umidificador abaixo de 40% e o desliga a partir de 45%. Entre esses valores, o estado é preservado para evitar comutações repetidas.
4. Encerre pelo **Modo Normal** ou aguarde os cinco minutos da demonstração. O umidificador desliga e o ar-condicionado também desliga se foi ligado pelo modo. Os dispositivos desligados ao entrar no modo permanecem desligados. Um ar-condicionado já ligado mantém seu próprio tempo de acionamento.

As regras do modo são executadas pelo Home Assistant e atuam sobre os dispositivos simulados. O Modo Dormir atende à opção de criatividade **cenários por contexto** e pode ser demonstrado no painel mesmo sem a Groq.

## Ligar os aparelhos reais

- **NEO Avant INT NEO 4.** Na instalação de demonstração, a integração **Tuya** do Home Assistant encontrou o módulo `INT NEO 4` e importou seus quatro canais como entidades de interruptor. Para reproduzir, associe a conta do app compatível à integração em **Configurações → Dispositivos e serviços → Tuya**, abra a lista de entidades e confira o estado de cada canal enquanto usa o interruptor.
- **Arandelas físicas.** Depois do teste da entidade real, copie seu ID `switch.*` ou `light.*` para **Entidade física das arandelas**. Altere `ACTUATOR_MODE=physical` no `.env`, recrie o serviço e habilite **autorizar controle das arandelas físicas** no painel. O comando por WhatsApp pede **SIM** em até 60 segundos e confirma o estado reportado pelo HA. O acionamento do agente tem limite de cinco minutos.
- **Quatro luzes físicas da área.** No painel **Área externa**, informe os três IDs dos LEDs separados por vírgula em **Entidades dos três LEDs da área**. O primeiro canal vem do campo das arandelas. Use **Ligar as quatro luzes** e **Desligar as quatro luzes** no painel ou envie `/ligar tudo` e `/desligar tudo` no WhatsApp. O WhatsApp confirma o sucesso quando o Home Assistant relata os quatro estados pedidos. O acionamento conjunto dura até cinco minutos. Após reiniciar o Home Assistant, reative a autorização da ponte física no painel.
- **Iluminação contínua.** Envie `/manter luzes` ou diga “Mantenha todas as luzes acesas” em texto ou áudio e responda **SIM** em até 60 segundos. O Home Assistant cancela os temporizadores das quatro luzes físicas, inclusive os iniciados por um comando anterior. Use `/desligar tudo` e confirme para apagar o grupo. Os comandos comuns continuam temporizados.
- **Galaxy A53.** Com o PC e o celular na mesma rede doméstica, execute `& ./home-assistant/unidade3/ativar-rede-local.ps1`. Se houver mais de uma interface com gateway, passe `-Ip` seguido do IPv4 da rede doméstica mostrado por `ipconfig`. Use o endereço informado como URL interna no Home Assistant Companion. No app Android, ative **Light/Luminosidade** em **Gerenciar sensores**. No HA, copie o ID da entidade para **Entidade de luminosidade do celular**. O painel mostra a leitura em lux e o comando `/luz` consulta a leitura. Ao mudar de rede, rode o script novamente. O WhatsApp usa internet e depende da Uazapi e do bot em execução, inclusive quando o celular está fora da rede do painel.

## Arquitetura e segurança

- **Sensor → MQTT → Home Assistant.** Dados em `unidade3/clima/estado`. O HA publica alertas fixos em `unidade3/clima/alerta`. O acionamento usa um tópico por dispositivo e a seleção do modo usa `unidade3/modo/comando`.
- **WhatsApp ↔ Uazapi ↔ bot ↔ MQTT ↔ agente.** Entradas circulam por `bot/entrada`, respostas por `bot/saida`. O SQLite guarda o histórico de leituras simuladas e IDs processados. O agente oferece `ler_sensor`, `consultar_historico`, `controlar_dispositivo`, `definir_alerta` e `ativar_modo`.
- O agente limita oito comandos por minuto por número autorizado, valida ferramentas, limita a duração dos acionamentos e registra os pedidos e resultados nos logs locais. Em modo físico, exige confirmação do mesmo remetente. O alerta usa uma fila de saída independente da Groq.
- O Home Assistant repassa a última leitura de luz em um tópico MQTT retido, com horário da publicação. Ao reconectar, o bot aceita a leitura retida recente e descarta publicações com dois minutos ou mais.
- A regra de 30 °C, o MQTT, o dashboard e o atuador simulado passaram pelo teste integrado. A Uazapi confirmou a entrega do alerta de 30 °C, da resposta a `/temperatura`, dos 164 lux em um `/luz` recuperado e do resumo Groq para a pergunta de umidade recuperada. O Galaxy A53 também enviou luminosidade ao painel. O teste do canal 1 confirmou o acionamento da arandela física pelo WhatsApp. Na instalação de demonstração, o canal 2 é o LED externo de baixo, o canal 3 é o LED interno de cima e o canal 4 é o LED externo de cima.

## Uso de assistentes de IA

O Codex auxiliou na leitura do enunciado, na organização da arquitetura, na implementação do simulador, do bot e do agente, na automação do Home Assistant e na preparação dos testes e do material de entrega. O relatório de testes distingue execução local, respostas simuladas e integrações de conta ou aparelho.
