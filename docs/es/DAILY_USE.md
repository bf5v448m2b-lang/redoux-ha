# Usar Veranillo

## Las páginas de Veranillo

Abre **Veranillo** en la barra lateral. El icono y las páginas cambian con la temporada: la calefacción o la protección contra el calor.

![Las páginas de Veranillo en temporada de calefacción y en temporada de protección, con lo que se hace en cada una](../images/es/panneau.svg)

La temporada cambia sola. Veranillo pasa a protección después de 5 días sin calefacción, si se acerca el calor. Vuelve a calefacción en cuanto una habitación se calienta. También puedes elegirla en **Ajustes**. La calefacción y las persianas funcionan igual en los dos casos.

Con una bomba de calor, la página **Bomba de calor** está siempre visible.

## Abrir las ventanas en el momento adecuado

En temporada de protección, la página **Inicio** indica la próxima franja en la que abrir refresca la casa. Si has elegido un teléfono, Veranillo envía:

- la previsión de la noche, a las 21:00 al principio. Si hay que abrir antes, llega 30 minutos antes de la apertura;
- una notificación en el momento justo, para abrir y después para cerrar.

Hasta 7 días antes de un calor intenso, te aconseja ventilar si la casa conserva ese fresco. Se puede desactivar en **Ajustes**.

## La semana habitual

Página **Programa**: elige la zona con los botones de arriba. Toca las medias horas en las que quieres la casa caliente, o desliza el dedo por encima, y pulsa **Guardar**. Una casilla naranja está en Confort; el resto, en Eco. **Cancelar** descarta tus cambios. La primera vez, usa una cuenta de administrador de Home Assistant.

Al principio se propone una semana tipo. De martes a viernes, los días copian el lunes; el domingo copia el sábado. Un día cambiado muestra «modificado» y un enlace «copiar el lunes» (o «copiar el sábado»). Ese enlace le devuelve el programa del lunes (o del sábado).

Una zona sin semana guardada se queda en Antihielo, con una alerta.

## Las excepciones

Debajo de la cuadrícula, el calendario recoge lo que se sale de lo habitual. La integración lo lee y nunca escribe en él.

![Arriba la cuadrícula, en el centro el calendario de excepciones, abajo el resultado](../../custom_components/chauffage_predictif/schemas/es/semaine.svg)

Crea un evento cuyo título sea un modo: Confort, Eco, Ausente o Antihielo.

- **Vacaciones**: un evento Ausente durante todo el periodo.
- **Festivo**: un evento Confort en las horas que quieras. Indica la hora a la que quieres la casa caliente, no la hora de encendido.
- Varias zonas: el título empieza por el código de la zona, por ejemplo «Día - Ausente».

Ausente y Antihielo tienen prioridad sobre la cuadrícula. Entre los dos, gana la temperatura objetivo más baja. Un título que no se reconoce se ignora y se avisa una vez.

Con un calendario en línea (iCloud, Google, CalDAV), añade o cambia el evento en la aplicación Calendario de tu teléfono.

## Ajustar las temperaturas

Página **Programa**, abajo: Confort, Eco, Ausente, Antihielo. La página **Ajustes** contiene **Calefacción general** (apagarlo todo), **Control real** y **Aprendizaje**, y después los ajustes finos: **Duración mínima de un ciclo**, **Bajada con ventana abierta**, **Duración con ventana abierta** y **Espera del sol**.

Con una bomba de calor, las temperaturas del aire acondicionado se ajustan en la página **Bomba de calor**.

## Las funciones opcionales

Página **Ajustes**, botón **Funciones**: una tarjeta por función, con su utilidad y lo que hace falta. Pulsa **Activar**, **Guardar la selección** o **Desactivar**. La integración se recarga en unos segundos, sin reiniciar Home Assistant. Si desactivas una función, se conserva lo que ha aprendido. Solo un administrador puede cambiar estas funciones.

- **Refrigeración** (bomba de calor): mira [GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md).
- **Persianas**: mira [SHUTTERS.md](SHUTTERS.md).
- **Presencia**, y **Límite de potencia** de los radiadores eléctricos: mira [PRESENCE.md](PRESENCE.md), con el Confort temporal.
- **Humedad**: detecta las duchas y las noches en las habitaciones que tienen un sensor de humedad.
- **Seguimiento de las pilas y de la señal**: avisa antes de que fallen. Tras un cambio de pila, pulsa el botón del dispositivo en la página **Pilas y señal**.
- **Pruebas durante la ausencia**: pruebas cortas de calefacción cuando la casa está vacía, con un límite de horas.
- **Termómetro exterior** y **Notificaciones**.

> **Calefacción de agua**
>
> **Seguimiento del gas**: consumo y coste por día, semana y mes, sin la cuota fija. Las lecturas de GRDF llegan 2 o 3 días después.

## Alertas y qué hacer

La tarjeta **Notificaciones** de la página **Ajustes** controla los mensajes del teléfono. Cada uno está desactivado, en normal o en urgente. Una notificación urgente aparece aunque tengas activado un modo de concentración (iPhone). Cada tipo está en «Activadas» (a cualquier hora) o en «Limitadas» (desactivadas a las horas indicadas). En ese caso, las urgentes pueden llegar como normales. Si hay una avería durante esas horas, el aviso sale después.

Las alertas aparecen en **Ajustes, Reparaciones**.

| Alerta | Qué hacer |
|---|---|
| No hay ningún calendario elegido, o el calendario ya no existe | Elige uno en la alerta. |
| Tu calendario ya no responde | Nada: desaparece cuando vuelve a responder. La calefacción sigue solo la cuadrícula. |
| Una habitación no está en ninguna zona | Ponla en una zona. |
| Un ajuste está más bajo de lo aconsejado | Súbelo en la página **Ajustes**, o ignora la alerta: no bloquea nada. |
| El aprendizaje lleva demasiado tiempo en pausa | Pulsa **Reanudar** cuando la alerta te lo proponga. |
| Muchas órdenes por radio | Revisa las pilas y la señal en la página **Pilas y señal**. |
| El cálculo ha dejado de funcionar | Recarga la integración desde su página. |
| Hace falta reiniciar | Reinicia Home Assistant. |

> **Calefacción de agua**
>
> | Alerta | Qué hacer |
> |---|---|
> | La calefacción está bloqueada por seguridad | Revisa la caldera, las válvulas y los termómetros, y luego pulsa **Rearmar**. |
> | La calefacción está en pausa por precaución | Espera: se reanuda sola. Después de tres fallos seguidos, se bloquea. |
> | Un cabezal no ha superado la prueba | Repite la prueba o confirma en **Puesta en servicio**. |
> | El relé rechaza el corte de seguridad | Elige **Desactivar** para quitar el corte, o actualiza el relé. |
> | Una automatización actúa sobre la caldera o los cabezales | Desactívala: contradice a la integración. |

> **Radiadores eléctricos**
>
> | Alerta | Qué hacer |
> |---|---|
> | Un radiador no ha superado la prueba | Repite la prueba o confirma en **Puesta en servicio**. |
> | La integración ya no funciona | Reactívala en **Ajustes, Dispositivos y servicios**. |
> | Veranillo apaga tus radiadores y ya no los controla | **Control real** se acaba de apagar: pon en marcha otra calefacción. |
> | Una automatización actúa sobre el relé de un radiador | Desactívala: contradice a la integración. |

> **Bomba de calor**
>
> | Alerta | Qué hacer |
> |---|---|
> | Una unidad no ha superado la prueba | Repite la prueba o confirma en **Puesta en servicio**. |
> | Una unidad no sigue las órdenes, o no responde | Prueba el mando a distancia y luego revisa el wifi y la conexión. |
> | Está encendida una programación o el modo vacaciones del fabricante | Apágalo en la aplicación del fabricante. |
> | Una automatización actúa sobre una unidad | Desactívala: contradice a la integración. |
> | Dos unidades están en modos opuestos | Ponlas en el mismo modo, o apaga una de las dos. |
> | El aire acondicionado funciona sin refrescar | Cierra ventanas y puertas, apaga Econo y el ojo inteligente. |
> | Una unidad ajustada a mano deja una habitación fría | **Devolver el control a Veranillo**, página **Bomba de calor**. |
> | Se ha alcanzado el límite de órdenes del día | Nada: todo se reanuda a medianoche. |
> | Veranillo ya no controla tus unidades | Reactiva la integración: las unidades mantienen su último ajuste. |

## Preguntas frecuentes

### ¿La habitación mantiene su temperatura?

Página **Habitaciones**, **Últimas 24 horas**: la diferencia habitual y el mayor exceso durante el Confort. La primera hora de cada Confort no cuenta.

### ¿Por qué no se calienta una habitación?

Página **Habitaciones**: la línea «¿Por qué?» da el motivo.

### Una avería o una prueba a mano falsea el aprendizaje

Enciende **Mediciones alteradas** (página **Ajustes**). Apágalo solo cuando no se esté calentando nada y la calefacción no tenga previsto arrancar en las próximas 2 horas.

### ¿Cómo mido la orientación de una ventana?

Pon la brújula del teléfono de cara al cristal y anota el ángulo.

![Una rosa de los vientos para elegir la orientación del cristal](../../custom_components/chauffage_predictif/schemas/es/orientation.svg)

### ¿Cómo añado una habitación o una ventana?

Desde la página de la integración: añade la habitación, o usa **Reconfigurar** en la que ya existe.

### ¿Cómo vuelvo a la simulación?

Apaga **Control real**. Veranillo detiene la calefacción y luego no envía más órdenes: vuelve a poner en marcha tu antigua calefacción; si no, la casa se queda sin calefacción. Con una bomba de calor, las unidades mantienen su último ajuste.

### ¿Cuánto tarda en aprender?

La integración parte de valores medios y se afina habitación por habitación, con las semanas. El modelo preciso solo se usa después de 7 días de aprendizaje.

### ¿Puedo conservar la memoria de un sistema de calefacción anterior?

Sí: **Configurar**, **Memoria aprendida**. No se borra nada, la memoria anterior se archiva.

### ¿Hace falta una cuenta de Claude?

No. Existe una ayuda opcional: [VOLET_CLAUDE.md](../VOLET_CLAUDE.md).

Para entender las decisiones: [HOW_IT_WORKS.md](HOW_IT_WORKS.md).
