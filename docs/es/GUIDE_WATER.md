# Guía de la calefacción de agua

Suelo radiante o radiadores de agua, desde la compra hasta el control real. Radiadores eléctricos: [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md).

## 1. Lo que necesitas

Necesitas Home Assistant 2026.12 o posterior. Tus dispositivos ya están ahí, cada uno en su habitación (área).

![El principio: los termómetros y los cabezales informan a la integración, que controla los cabezales y el relé](../../custom_components/chauffage_predictif/schemas/es/principe.svg)

- Un adaptador Zigbee, por ejemplo SONOFF ZBDongle-E.
- Un termómetro por habitación, a unos 1,5 m de altura, lejos del sol directo, de las ventanas y de la calefacción. Mejor con pilas AA o AAA, que existen en versión recargable: SONOFF SNZB-02B o SNZB-02DR2 (AAA).
- Un cabezal termostático Zigbee por radiador o por circuito de suelo radiante, por ejemplo SONOFF TRVZB (3 pilas AA).
- Un relé, conectado en lugar del termostato de ambiente. El manual de la caldera indica cuál elegir:

| Entrada de termostato de la caldera | Relé |
|---|---|
| Contacto seco, sin tensión (lo más habitual) | SONOFF MINI-ZBD |
| 230 V | SONOFF ZBMINIR2 (con neutro) |

Si dudas, pregunta a un técnico de calefacción: un relé de 230 V en una entrada de muy baja tensión destruye la placa electrónica de la caldera.

Detalles, seguimiento del gas y errores que evitar: [WATER_HARDWARE.md](WATER_HARDWARE.md).

### Seguridad

Veranillo controla tu calefacción. No sustituye los dispositivos de seguridad de tu instalación: deben seguir en su sitio y funcionar sin Home Assistant (protección contra el sobrecalentamiento de la caldera, termostato de seguridad del suelo radiante, válvula de seguridad). Un ordenador puede bloquearse, un relé puede quedarse pegado, una conexión de radio puede caerse.

Instalas y usas esta integración bajo tu responsabilidad, sin garantía. Si dudas sobre tu caldera, pide consejo a un técnico de calefacción.

- Conecta el relé en lugar del termostato de ambiente, en la entrada prevista por el fabricante (contacto seco). Nunca en la alimentación eléctrica de la caldera.
- Elige un relé que se quede apagado (contacto abierto) al volver la corriente.
- Suelo radiante: agua de impulsión limitada a unos 35 °C, en la caldera o con una válvula mezcladora. Vuelve a poner el termostato de seguridad del suelo radiante en serie con el relé.
- Deja que la caldera gestione la temperatura de su agua y sus protecciones. No la fuerces a funcionar a mano durante el control real.
- Una bomba de circulación que trabaja con todas las válvulas cerradas se desgasta y puede calentarse. Hace falta una válvula de derivación (by-pass) o un radiador sin cabezal, salvo que la caldera pare su bomba por sí sola.

![La caldera conserva su protección interna; el termostato del suelo radiante está en serie con el relé](../../custom_components/chauffage_predictif/schemas/es/securite.svg)

## 2. Instalar

En **Ajustes, Marketplace**, añade el repositorio desde un enlace: `https://github.com/bf5v448m2b-lang/redoux-ha`. El Marketplace puede pedirte que conectes una cuenta de GitHub. Instala «Warm Spell (Redoux)» y reinicia Home Assistant si lo pide.

## 3. Responder al asistente

**Ajustes, Dispositivos y servicios, Añadir integración**, «Warm Spell (Redoux)»: 15 minutos. Desde cada pantalla puedes volver atrás sin perder lo que has introducido.

Algunas pantallas solo explican: lee y confirma. En estas, tienes algo que elegir:

1. «Te damos la bienvenida»: deja marcada la casilla **Empezar en observación (recomendado)**.
2. «Lo que quieres»: suelo radiante o radiadores de agua. Para las persianas: [SHUTTERS.md](SHUTTERS.md).
3. «Seguridad: léelo antes de continuar»: lee y marca la casilla.
4. «Caldera»: elige su relé, o **La caldera funciona sola**. Si el relé tiene un temporizador interno, marca **Activar el corte de seguridad**.
5. «Cabezales termostáticos»: conserva los valores encontrados.
6. «Servicio meteorológico»: elige la previsión del tiempo.
7. «Temperaturas iniciales»: Confort, Eco, Ausente, Antihielo.
8. «Habitaciones encontradas»: desmarca las que quieras añadir más adelante.
9. «Habitación 1 de N» y las siguientes: nombre, termómetro, cabezales, ventanas.
10. «Tus zonas de calefacción»: elige **Una zona para todas las habitaciones** si el horario es el mismo en toda la casa.
11. «Calendario de excepciones»: **Crear un calendario «Calefacción» para tus excepciones (recomendado)**.
12. «Opciones»: conserva las opciones propuestas. Todo se puede cambiar después en la página **Funciones**.

![El relé encendido cierra su contacto y la caldera se pone en marcha](../../custom_components/chauffage_predictif/schemas/es/chaudiere.svg)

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

En casa, con la vivienda ya caliente.

1. Relé apagado (contacto abierto), un cabezal abierto: la caldera no calienta.
2. Relé encendido (contacto cerrado), un cabezal abierto: la caldera arranca en unos minutos y el tubo de la habitación se calienta.
3. Justo después de calentar, con el relé apagado y todos los cabezales cerrados: si la bomba de circulación sigue funcionando al cabo de unos minutos, comprueba que el agua puede pasar (by-pass o radiador sin cabezal).
4. Corta la corriente del relé y vuelve a darla: el relé debe quedarse apagado.
5. Suelo radiante: mientras la calefacción funciona, el agua de impulsión no supera el límite ajustado.
6. Si tu relé tiene un temporizador interno, activa el corte de seguridad del relé (Configurar, Caldera) y luego detén Home Assistant mientras la calefacción funciona: el relé debe apagarse solo en el plazo ajustado.

La prueba de los cabezales se hace después desde Configurar, Prueba de los cabezales. Marca **Estoy cerca de los radiadores y puedo tocarlos**, elige los cabezales y confirma. Cada uno debe calentar en menos de 3 minutos y luego cerrarse.

![Se abre el cabezal, debe calentar en menos de 3 minutos, y luego se devuelve a su estado original](../../custom_components/chauffage_predictif/schemas/es/essai_tetes.svg)

Después, durante 30 minutos, comprueba que ningún cabezal se cierra solo cuando el radiador está caliente. No hagas esta prueba en una casa fría: con una desviación de temperatura de −6 °C, un cabezal a 11 °C cree estar a 5 °C y ya no se cierra.

## 7. Pasar al control real

Detén primero tu sistema anterior.

1. **Configurar**, **Puesta en servicio**: la prueba y los 3 días se comprueban solos. Marca lo demás solo si es verdad.
2. Página **Ajustes**: enciende **Control real**.

![Cuatro condiciones antes del control real](../../custom_components/chauffage_predictif/schemas/es/mise_en_service.svg)

Todo va bien si «¿En qué punto estás?» indica «Etapa 3 de 3: controlar». Apaga **Control real** para volver atrás. Veranillo apaga entonces la caldera y no envía nada más: vuelve a poner en marcha tu antigua calefacción.

## 8. Si algo no va bien

| Señal | Causa probable | Qué hacer |
|---|---|---|
| «Sin medición de temperatura» | Pila del termómetro baja | Cambia la pila. |
| Zona en Antihielo | Semana sin guardar | **Programa**, **Guardar**. |
| «Un cabezal no ha superado la prueba» | Cabezal fuera de alcance | Repite la prueba de cerca o confirma en **Puesta en servicio**. |
| La bomba de circulación sigue en marcha después de calentar | El agua ya no pasa | Añade un by-pass o un radiador sin cabezal. |
| «La calefacción está bloqueada por seguridad» | La calefacción funciona y la temperatura no sube | Revisa la caldera, las válvulas y los termómetros, y luego pulsa **Rearmar**. |
| Casa fría: los cabezales ya no se cierran | Desviación negativa demasiado grande | Sube la temperatura Ausente o reduce la desviación. |

Continúa en: [DAILY_USE.md](DAILY_USE.md).
