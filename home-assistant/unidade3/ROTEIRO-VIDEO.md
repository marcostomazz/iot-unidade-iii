# Roteiro de gravação · cerca de 10 minutos

Antes de gravar, confirmem qual modo está ativo. Mostrem as arandelas reais somente se o interruptor NEO Avant tiver sido validado no Home Assistant. Se usarem as arandelas simuladas, deixem isso visível no painel e na narração. Evitem exibir credenciais, notificações pessoais e números completos.

| Tempo | O que mostrar |
| --- | --- |
| 0:00–1:00 | Apresentem a dupla. Abram o painel Unidade III no Tab S9 FE ou no PC. Mostrem temperatura, umidade, unidades e histórico. Expliquem que os dados climáticos são simulados e trafegam por MQTT. |
| 1:00–3:00 | Se a Uazapi estiver configurada, usem **Onda de calor** e mostrem o alerta real chegando no iPhone. Expliquem por que 29 °C não dispara e 30 °C dispara, inclusive com a Groq desativada. Se o WhatsApp real ainda estiver pendente, mostrem o alerta MQTT e identifiquem a limitação. |
| 3:00–5:00 | Demonstrem `/temperatura` e “Como ficou a umidade na última hora?”. Mostrem a cobertura do histórico. Abram **Dispositivos e modos**, enviem `/ligar bomba` e exibam o pedido de confirmação. Respondam **SIM** e comparem o estado no painel. |
| 5:00–8:00 | Com luz, ventilador e bomba simulados ligados e ar-condicionado desligado, enviem `/modo dormir`. Mostrem as três saídas desligarem e o ar ligar. Selecionem **Ar seco** e mostrem o umidificador ligar abaixo de 40% e desligar em 47%. Encerrem com `/modo normal`. |
| 8:00–9:00 | Alterem a iluminação do A53 e mostrem os lux no painel. Gravem “Qual é a luminosidade agora?” no WhatsApp e reproduzam a resposta de voz. Expliquem como Whisper, o agente e a ElevenLabs participam do fluxo. |
| 9:00–10:00 | Expliquem o diagrama, a separação do alerta fixo e do agente e o que foi validado na instalação. |

O fluxo local de 29 → 30 → 32 → 28 °C se repete sob demanda a cada seleção do cenário. Para mostrar uma leitura do celular com calma, ativem o Companion com antecedência e verifiquem o intervalo de publicação efetivo.
