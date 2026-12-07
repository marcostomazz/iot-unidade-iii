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

Com o WhatsApp ativo, o bot também verifica as mensagens recentes das conversas dos números autorizados. Um webhook autenticado com metadados incompletos antecipa essa verificação. O filtro de horário evita executar mensagens antigas ao iniciar o serviço, e a mesma deduplicação vale para o webhook e a consulta à Uazapi.

## Ligar os aparelhos reais

- **NEO Avant.** A fabricante confirma compatibilidade da linha com Tuya Smart e Smart Life. Verifique se o interruptor é Wi-Fi ou se depende de um hub Zigbee. Se puder acessá-lo em uma conta Tuya Smart ou Smart Life, conecte a conta ao Home Assistant pela integração **Tuya** e confirme liga, desliga e retorno do estado no painel. A compatibilidade do modelo e a migração a partir do app NEO precisam de teste. Caso seja necessário parear novamente, combine com quem usa as luzes antes.
- **Arandelas físicas.** Depois do teste da entidade real, copie seu ID `switch.*` ou `light.*` para **Entidade física das arandelas**. Altere `ACTUATOR_MODE=physical` no `.env`, recrie o serviço e habilite **autorizar controle das arandelas físicas** no painel. O comando por WhatsApp pede **SIM** em até 60 segundos e confirma o estado reportado pelo HA. O acionamento do agente tem limite de cinco minutos.
- **Galaxy A53.** Na rede Wi-Fi de confiança, configure `$env:HA_LAN_IP='IP-WI-FI-DO-PC'` no PowerShell e execute `docker compose @compose -f home-assistant/compose.lan.yaml up -d --no-deps homeassistant`. No celular, use `http://IP-WI-FI-DO-PC:8123` como endereço interno do Home Assistant Companion. No app Android, ative **Light/Luminosidade** em **Gerenciar sensores**. No HA, copie o ID da entidade para **Entidade de luminosidade do celular**. O painel mostra a leitura em lux e o comando `/luz` consulta a leitura. Ao reconfigurar a pilha inteira, use também o arquivo Compose da LAN para manter o acesso pelo celular.

## Arquitetura e segurança

- **Sensor → MQTT → Home Assistant.** Dados em `unidade3/clima/estado`. O HA publica alertas fixos em `unidade3/clima/alerta`. O acionamento usa tópicos específicos das arandelas.
- **WhatsApp ↔ Uazapi ↔ bot ↔ MQTT ↔ agente.** Entradas circulam por `bot/entrada`, respostas por `bot/saida`. O SQLite guarda o histórico de leituras simuladas e IDs processados. O agente oferece `ler_sensor`, `consultar_historico` e `controlar_dispositivo`.
- O agente limita oito comandos por minuto por número autorizado, valida ferramentas, limita a duração dos acionamentos e registra os pedidos e resultados nos logs locais. Em modo físico, exige confirmação do mesmo remetente. O alerta usa uma fila de saída independente da Groq.
- O Home Assistant repassa a última leitura de luz em um tópico MQTT retido, com horário da publicação. Ao reconectar, o bot aceita a leitura retida recente e descarta publicações com dois minutos ou mais.
- A regra de 30 °C, o MQTT, o dashboard e o atuador simulado passaram pelo teste integrado. A Uazapi confirmou a entrega do alerta de 30 °C, da resposta a `/temperatura`, dos 164 lux em um `/luz` recuperado e do resumo Groq para a pergunta de umidade recuperada. O Galaxy A53, registrado como Samsung Bot, também enviou 25 lx ao painel. O interruptor NEO Avant depende de pareamento e teste local.

## Uso de assistentes de IA

O Codex auxiliou na leitura do enunciado, na organização da arquitetura, na implementação do simulador, do bot e do agente, na automação do Home Assistant e na preparação dos testes e do material de entrega. O relatório de testes distingue execução local, respostas simuladas e integrações de conta ou aparelho.
