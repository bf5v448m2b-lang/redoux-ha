# Guía de los radiadores eléctricos

Un relé por radiador, desde la compra hasta el control real. Calefacción de agua (suelo radiante, caldera): [GUIDE_WATER.md](GUIDE_WATER.md). Bomba de calor aire-aire: [GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md).

## 1. Lo que necesitas

Home Assistant 2026.12 o posterior, con tus dispositivos ordenados por habitación (área).

![Para todos, un adaptador Zigbee y un termómetro por habitación; para los radiadores, un relé Zigbee por radiador](../../custom_components/chauffage_predictif/schemas/es/prerequis_electrique.svg)

- Un adaptador Zigbee, por ejemplo SONOFF ZBDongle-E.
- Un termómetro por habitación, a unos 1,5 m de altura, lejos del sol directo, de las ventanas y del radiador. Mejor con pilas AA o AAA, que existen en versión recargable: SONOFF SNZB-02B o SNZB-02DR2 (AAA).
- Un relé Zigbee por radiador, elegido según su potencia:

| Radiador | Relé |
|---|---|
| Hasta 1500 W | SONOFF ZBMINIR2 (10 A, con neutro) |
| Hasta 2500 W | SONOFF MINI-ZB1GS (16 A) |
| Conectado a un enchufe | enchufe SONOFF S60ZBTPF (16 A, enchufe francés) |

Un radiador calienta durante horas sin parar: deja margen. Un modelo de 2000 W consume 8,7 A. No uses regletas ni alargadores.

### Seguridad

Veranillo controla tu calefacción. No sustituye los dispositivos de seguridad de tu instalación: deben seguir en su sitio y funcionar sin Home Assistant (protección contra el sobrecalentamiento del radiador). Un ordenador puede bloquearse, un relé puede quedarse pegado, una conexión de radio puede caerse.

Instalas y usas esta integración bajo tu responsabilidad, sin garantía. Si dudas sobre tu instalación, pide consejo a un electricista.

- Ajusta el termostato de cada radiador a una temperatura fija, por encima de tu temperatura Confort: por ejemplo, 23 °C. El relé regula; el termostato del radiador corta a 23 °C si el relé se queda pegado.
- El relé debe soportar la corriente del radiador, con margen: no superes el 80 % de la corriente indicada en el relé. Corriente = potencia ÷ 230.
- Al volver la corriente, el relé debe quedarse apagado. Ajústalo así en Home Assistant (comportamiento al encender: apagado).
- La conexión a 230 V debe cumplir la normativa eléctrica de tu país (en Francia, la NF C 15-100). Encárgasela a un electricista si no estás cualificado.

![El relé enciende o apaga el radiador; su termostato, ajustado a una temperatura fija, sigue siendo la protección](../../custom_components/chauffage_predictif/schemas/es/securite_electrique.svg)

## 2. Instalar

En **Ajustes, Marketplace**, añade el repositorio desde un enlace: `https://github.com/bf5v448m2b-lang/redoux-ha`. El Marketplace puede pedirte que conectes una cuenta de GitHub. Instala «Warm Spell (Redoux)» y reinicia Home Assistant si lo pide.

## 3. Responder al asistente

**Ajustes, Dispositivos y servicios, Añadir integración**, «Warm Spell (Redoux)»: 15 minutos. Desde cada pantalla puedes volver atrás sin perder lo que has introducido.

![Los termómetros informan a la integración, que controla los relés de los radiadores](../../custom_components/chauffage_predictif/schemas/es/principe_electrique.svg)

Algunas pantallas solo explican: lee y confirma. En estas, tienes algo que elegir:

1. «Te damos la bienvenida»: deja marcada la casilla **Empezar en observación (recomendado)**.
2. «Lo que quieres»: radiadores eléctricos. Para las persianas: [SHUTTERS.md](SHUTTERS.md).
3. «Seguridad: léelo antes de continuar»: lee y marca la casilla.
4. «Servicio meteorológico»: elige la previsión del tiempo.
5. «Temperaturas iniciales»: Confort, Eco, Ausente, Antihielo.
6. «Habitaciones encontradas»: desmarca las que quieras añadir más adelante.
7. «Habitación 1 de N» y las siguientes: nombre, termómetro, **Relés de los radiadores de esta habitación**, ventanas.
8. «Tus zonas de calefacción»: elige **Una zona para todas las habitaciones** si el horario es el mismo en toda la casa.
9. «Calendario de excepciones»: **Crear un calendario «Calefacción» para tus excepciones (recomendado)**.
10. «Opciones»: conserva las opciones propuestas. Todo se puede cambiar después en la página **Funciones**.

Todo va bien si **Veranillo** aparece en la barra lateral.

## 4. Ajustar la semana

1. Abre **Veranillo** en la barra lateral, página **Programa**. Ya hay una semana propuesta.
2. Toca las medias horas en las que quieres la casa caliente, o desliza el dedo por encima. Naranja: Confort. El resto: Eco.
3. Pulsa **Guardar**. Si no lo haces, la casa se queda en Antihielo. La primera vez, usa una cuenta de administrador de Home Assistant.

Todo va bien si «¿En qué punto estás?», en la página **Inicio**, ya no te pide que guardes la semana.

## 5. Deja que simule 3 días

La integración lo calcula todo, pero no enciende ni apaga nada. Tu calefacción actual sigue funcionando.

En la página de la integración, abre **Configurar**, luego **Modo de funcionamiento**, y marca **Pasar a la simulación**.

![Etapa 2 de 3: simular las decisiones](../../custom_components/chauffage_predictif/schemas/es/trois_temps_simulation.svg)

«¿En qué punto estás?» muestra el tiempo que falta. En **Habitaciones**, «¿Por qué?» explica cada decisión: si una te parece absurda, revisa primero el termómetro.

## 6. Hacer las pruebas

1. Relé apagado: el radiador se queda frío.
2. Relé encendido: el radiador calienta en unos minutos.
3. Corta la corriente del relé y vuelve a darla: el relé debe quedarse apagado.
4. Tras una hora de funcionamiento, toca el relé o su enchufe: deben estar solo tibios. Si están calientes, apágalo todo y usa un relé más potente.

La prueba de los radiadores se hace después desde Configurar, Prueba de los radiadores. Marca **Estoy cerca de los radiadores y puedo tocarlos**, elige los radiadores y confirma. Cada uno debe calentar en menos de 3 minutos y luego apagarse.

![Se enciende el radiador: el relé debe responder en menos de 3 minutos, y luego se devuelve a su estado original](../../custom_components/chauffage_predictif/schemas/es/essai_radiateurs.svg)

## 7. Pasar al control real

Detén primero tu sistema anterior.

1. **Configurar**, **Puesta en servicio**: la prueba y los 3 días se comprueban solos. Marca la casilla de los relés solo si están instalados y probados.
2. Página **Ajustes**: enciende **Control real**.

![Tres condiciones antes del control real](../../custom_components/chauffage_predictif/schemas/es/mise_en_service_electrique.svg)

Todo va bien si «¿En qué punto estás?» indica «Etapa 3 de 3: controlar». Apaga **Control real** para volver atrás. Veranillo apaga entonces tus radiadores y no envía nada más: vuelve a poner en marcha tu antigua calefacción; si no, la casa se queda sin calefacción.

## 8. Si algo no va bien

| Señal | Causa probable | Qué hacer |
|---|---|---|
| «Sin medición de temperatura» | Pila del termómetro baja | Cambia la pila. |
| Zona en Antihielo | Semana sin guardar | **Programa**, **Guardar**. |
| «Un radiador no ha superado la prueba» | El relé no responde | Repite la prueba o confirma en **Puesta en servicio**. |
| «Los radiadores se han apagado por seguridad» | La integración está desactivada | Reactívala en **Ajustes, Dispositivos y servicios**. |

¿Salta a menudo el interruptor automático? Mira el límite de potencia en [PRESENCE.md](PRESENCE.md).

Continúa en: [DAILY_USE.md](DAILY_USE.md).
