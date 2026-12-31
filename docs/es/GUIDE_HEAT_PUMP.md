# Guía de la bomba de calor aire-aire

Unidades de pared o de suelo («splits»), en calefacción en invierno y como aire acondicionado en verano, si quieres. Otros tipos de calefacción: [GUIDE_WATER.md](GUIDE_WATER.md), [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md).

> Este tipo de calefacción se ha probado en simulación, nunca con un aparato real. Revisa las decisiones de Veranillo antes de confiarle tus unidades y ten a mano un mando a distancia.

## 1. Lo que necesitas

Home Assistant 2026.12 o posterior, con tus dispositivos ordenados por habitación (área).

![Para todos, un adaptador Zigbee y un termómetro por habitación; para la bomba de calor, unidades conectadas a Home Assistant](../../custom_components/chauffage_predictif/schemas/es/prerequis_pac.svg)

- Unidades visibles en Home Assistant como termostatos. Sirve cualquier marca si su integración permite encenderlas, apagarlas y ajustarlas.
- Un termómetro por habitación, a unos 1,5 m de altura, lejos del sol directo y del aire que echa la unidad. El de la unidad mide el aire cerca del techo: Veranillo aprende la diferencia y corrige la temperatura objetivo.

### Seguridad

Veranillo actúa como un mando a distancia. Las protecciones de la bomba de calor siguen en el aparato y funcionan sin Home Assistant.

- Si Home Assistant o Internet dejan de funcionar, cada unidad mantiene su último ajuste. Nada la apaga por ti.
- El mantenimiento, la conexión y el refrigerante son cosa de un profesional.

Instalas y usas esta integración bajo tu responsabilidad, sin garantía.

## 2. Conectar las unidades a Home Assistant

### Unidades Daikin recientes: por Onecta

Es el caso normal de las unidades FTXA-C (Stylish). Su wifi integrado, en las versiones conocidas hasta hoy (hasta la 2.6.3), no permite ningún control directo por tu red. Las órdenes pasan por Internet.

![Las órdenes van de Veranillo a Home Assistant, a los servidores de Daikin y luego a las unidades; el estado vuelve por el mismo camino](../images/es/pac_liaison.svg)

1. En la aplicación Onecta, añade cada unidad. Usa el wifi de 2,4 GHz y una contraseña sin caracteres especiales.
2. Crea una cuenta en `developer.cloud.daikineurope.com`, con la misma dirección y la misma forma de iniciar sesión que en Onecta.
3. En ese sitio, crea una aplicación. Dirección de retorno: `https://my.home-assistant.io/redirect/oauth`. Anota el identificador y el secreto, y no se los des a nadie.
4. En el Marketplace de Home Assistant, instala «Daikin Onecta», versión 6 o posterior, y reinicia Home Assistant.
5. **Ajustes, Dispositivos y servicios, Añadir integración**, «Daikin Onecta»: escribe el identificador y el secreto, y acepta el acceso.

Todo va bien si cada unidad aparece en Home Assistant y puedes cambiar su temperatura desde ahí.

Daikin permite 200 intercambios al día. Leer el estado de las unidades gasta más o menos la mitad, con los ajustes de origen de la integración. Veranillo se limita a 60 para sus órdenes y reserva 10 para las ventanas abiertas y las heladas. Un cambio hecho con el mando a distancia puede tardar de 10 a 30 minutos en aparecer.

### Otras unidades

Algunas unidades Daikin más antiguas y otras marcas se controlan directamente por tu red. Es más rápido y funciona sin Internet. Prueba la integración de tu marca en Home Assistant.

La versión del wifi, o «firmware», se ve en la información de la unidad en Onecta y, una vez conectada la unidad, en la página del dispositivo en Home Assistant.

## 3. Apagar las demás programaciones

1. Apaga las programaciones horarias en la aplicación del fabricante y los temporizadores de cada mando a distancia (piloto naranja). Veranillo no ve esos temporizadores.
2. Apaga el ojo inteligente (detector de movimiento) en cada unidad Daikin: tras 20 minutos sin movimiento, cambia la temperatura 2 °C en calefacción y 1 o 2 °C en refrigeración, sin decírselo a Home Assistant.
3. Apaga el modo vacaciones de Onecta. Para tus ausencias, usa **Ausente** en tu programa.
4. Pide a tu instalador que deje apagada la función «habitación prioritaria». Encendida, da a una sola unidad la elección del modo.

Las unidades conectadas a una misma unidad exterior calientan o enfrían todas a la vez. La primera que se enciende impone su modo. Por eso, Veranillo para todas las unidades antes de cambiar de modo.

![Para pasar de frío a calor, todas las unidades se paran y luego las necesarias vuelven a arrancar en calor](../images/es/pac_un_mode.svg)

Un piloto que parpadea en una unidad encendida en el otro modo no es una avería: la unidad espera.

## 4. Instalar y responder al asistente

Instala «Warm Spell (Redoux)» como en el [capítulo 2 de la guía eléctrica](GUIDE_ELECTRIC.md#2-instalar). Luego, **Ajustes, Dispositivos y servicios, Añadir integración**, «Warm Spell (Redoux)»: 15 minutos.

1. «Te damos la bienvenida»: deja marcada la casilla **Empezar en observación (recomendado)**.
2. «Lo que quieres»: **Bomba de calor aire-aire (splits)**.
3. «Seguridad: léelo antes de continuar»: lee y marca la casilla.
4. «Habitación 1 de N» y las siguientes: nombre, termómetro, **Unidades de esta habitación**, ventanas.
5. «Unidad exterior»: deja la casilla sin marcar si todas tus unidades están conectadas al mismo aparato exterior.
6. En las demás pantallas, conserva las opciones propuestas.

Después, abre **Veranillo** en la barra lateral, página **Programa**. Toca las medias horas de Confort y luego **Guardar**. Si no lo haces, la casa se queda en Antihielo. La primera vez, usa una cuenta de administrador de Home Assistant.

## 5. Simular, probar, controlar

1. **Configurar**, **Modo de funcionamiento**, marca **Pasar a la simulación**. Durante 3 días, Veranillo anota lo que habría hecho. Tú sigues ajustando tus unidades.
2. Lee la página **Bomba de calor**: el modo, una línea por unidad con su motivo, las órdenes del día y el registro.
3. **Configurar**, **Prueba de las unidades**, con menos de 24 °C fuera y sin ninguna unidad en refrigeración. Quédate al lado para notar el aire caliente.
4. **Configurar**, **Puesta en servicio**: marca que las programaciones están apagadas, si es verdad.
5. Página **Ajustes**: enciende **Control real**.

![Se pide a la unidad que caliente, muestra la orden recibida y luego recupera su estado anterior](../../custom_components/chauffage_predictif/schemas/es/essai_pac.svg)

Apaga **Control real** para volver atrás: las unidades mantienen su último ajuste, y te toca a ti cambiarlo.

### Puedes seguir usando el mando a distancia

| Tú cambias | Qué hace Veranillo |
|---|---|
| Apagado | La unidad sigue apagada hasta el próximo Confort, o hasta que la vuelvas a encender. |
| Modo | Lo respeta y solo ajusta la temperatura. Retoma el control al empezar una ausencia, o después de 2 horas si ese modo deja habitaciones sin calefacción o sin fresco. |
| Modo automático | Después de 3 minutos, pone la calefacción o la refrigeración: el automático del fabricante cambiaría de modo por su cuenta. |
| Temperatura, 1 °C de diferencia como máximo | La respeta hasta el próximo cambio de periodo. |
| Temperatura, más de 1 °C de diferencia | Vuelve a poner su temperatura objetivo después de 3 minutos. |
| Ventilador | Lo respeta. |
| Potencia máxima (Powerful) | Espera a que termine. |

- Por Onecta, Veranillo ve tu ajuste con 10 minutos de retraso como máximo de día, y 30 de noche. Los 3 minutos empiezan cuando lo ve. Si envía una orden en ese mismo momento, repite tu ajuste.
- La diferencia se cuenta con respecto a la temperatura enviada a la unidad, visible en Home Assistant. Suele ser más alta que la de la habitación: la unidad mide el aire cerca del techo.
- Con cada pulsación, un mando a distancia puede reenviar todos sus ajustes. Mira antes su pantalla.
- **Devolver el control a Veranillo**, en la página **Bomba de calor**, borra todo lo que hayas elegido.
- **Reanudar en el Confort** está encendido al principio. Si lo apagas, la unidad espera a que la vuelvas a encender, con un recordatorio después de 24 horas si la habitación necesita calefacción.
- **Unidades controladas**: apaga el interruptor de una unidad y Veranillo deja de enviarle órdenes, incluso con mucho frío.
- **Ventilador silencioso** elige la velocidad más silenciosa de 22:00 a 7:00. No toca una velocidad que hayas elegido tú.
- Por debajo de 8 °C en una habitación, una unidad controlada vuelve a arrancar en calefacción pase lo que pase.

## 6. En invierno, en verano

### En invierno

Cada unidad calienta antes de la hora que quieres y luego mantiene su temperatura objetivo reduciendo la potencia. Se para si la habitación supera el objetivo en 1 °C. El desescarche corta el aire caliente unos minutos: es normal.

### En verano

El aire acondicionado está apagado al principio. Actívalo en la página **Funciones** y luego ajusta Confort y Eco en la página **Bomba de calor** (26 y 28 °C al principio). La misma cuadrícula sirve todo el año: en verano, Confort significa fresco. Si el calendario prevé una ausencia, no se enciende nada.

¿Prefieres encenderlo tú? Apaga **Arranque automático**: Veranillo mantiene entonces la temperatura de las unidades que enciendas con el mando a distancia.

No ventiles mientras funciona. Las FTXA-C no detectan una ventana abierta. Si la habitación tiene un contacto de ventana indicado, la unidad se para después de 2 minutos y vuelve a arrancar al cerrar. Si no, Veranillo avisa cuando la habitación deja de enfriarse.

Si Veranillo controla también tus [persianas](SHUTTERS.md), las cierra antes de enfriar.

¿Dejas la función apagada? El aire acondicionado queda del todo en tus manos, temperatura incluida. Veranillo solo lo para si una habitación necesita calefacción cuando hace fresco.

### Entre las dos temporadas

Veranillo espera 6 horas entre la calefacción y la refrigeración. Después de una mañana con calefacción, el fresco puede tardar hasta la noche: cierra las persianas o ventila. Si la media prevista para 24 horas es inferior a 10 °C, no enfría, ni siquiera en una habitación al sol, y la calefacción no espera.

## 7. Los límites

- Hasta hoy, ninguna prueba con un aparato real. El modelo de casa de las pruebas es sencillo.
- Por Onecta, una orden depende de Internet y de los servidores de Daikin. Una ventana abierta no para la unidad al instante.
- Una unidad exterior con varias unidades interiores no baja a una potencia muy pequeña. En primavera y en otoño, puede funcionar a ratos cortos. Veranillo solo enciende las habitaciones que lo piden.
- El sensor térmico de las FTXA, que detecta las zonas cálidas y frías de la habitación, sirve a la unidad para dirigir el aire. Onecta no transmite ese mapa, y Veranillo no toca la dirección del aire.
- Una habitación sin medición de temperatura no se enfría. En invierno, su unidad regula sola.

| Señal | Causa probable | Qué hacer |
|---|---|---|
| Piloto que parpadea, no sale aire | Otra unidad funciona en el otro modo | Ponlas en el mismo modo. |
| «Una unidad no sigue las órdenes» | Conexión o programación del fabricante | Prueba el mando a distancia y luego revisa la conexión y las programaciones. |
| «Una unidad no responde desde hace más de una hora» | Wifi, corriente o servidores del fabricante | Revisa Onecta y luego el wifi. |
| «Se ha alcanzado el límite de órdenes del día» | Otro programa cambia los ajustes | Apágalo. Todo se reanuda a medianoche. |

Continúa en: [DAILY_USE.md](DAILY_USE.md).
