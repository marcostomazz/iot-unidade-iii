# Roteiro de gravação · cerca de 10 minutos

Antes de gravar, confirmem qual modo está ativo. Mostrem as arandelas reais somente se o interruptor NEO Avant tiver sido validado no Home Assistant. Se usarem as arandelas simuladas, deixem isso visível no painel e na narração. Evitem exibir credenciais, notificações pessoais e números completos.

| Tempo | O que mostrar |
| --- | --- |
| 0:00–1:00 | Apresentem a dupla. Abram o painel Unidade III no Tab S9 FE ou no PC. Mostrem temperatura, umidade, unidades e histórico. Expliquem que os dados climáticos são simulados e trafegam por MQTT. |
| 1:00–3:00 | Se a Uazapi estiver configurada, usem **Onda de calor** e mostrem o alerta real chegando no iPhone. Expliquem por que 29 °C não dispara e 30 °C dispara, inclusive com a Groq desativada. Se o WhatsApp real ainda estiver pendente, mostrem o alerta MQTT e identifiquem a limitação. |
| 3:00–6:00 | Demonstrem `/temperatura`, depois “Como ficou a umidade na última hora?”. Apontem o intervalo efetivamente coberto pelo histórico. Mandem “Acenda as arandelas”, mostrem a confirmação no modo físico e comparem o estado no painel. |
| 6:00–7:00 | Demonstrem a proteção com remetente não autorizado ou tentando controlar um dispositivo fora da lista. Mostrem uma evidência do log com eventual dado pessoal oculto. Usem um comando curto pela Groq indisponível se ele já tiver sido validado com credenciais. |
| 7:00–9:00 | Se o A53 estiver pareado, cubram e descubram o sensor e mostrem a leitura de lux no painel. Consultem `/luz` no WhatsApp se a integração estiver ativa. |
| 9:00–10:00 | Expliquem o diagrama, a separação do alerta fixo e do agente e o que foi validado na instalação. |

O fluxo local de 29 → 30 → 32 → 28 °C se repete sob demanda a cada seleção do cenário. Para mostrar uma leitura do celular com calma, ativem o Companion com antecedência e verifiquem o intervalo de publicação efetivo.
