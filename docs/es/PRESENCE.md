# Presencia, Confort temporal y límite de potencia

## Confort temporal

Página **Inicio**, tarjeta «Confort temporal»: un interruptor por zona. Pone la zona en Confort durante la **Duración solicitada**, incluso durante una ausencia. Apágalo para volver al programa.

Si un Confort previsto empieza menos de una hora después, la zona sigue en Confort entre los dos.

Con suelo radiante, la duración propuesta es de 4 horas: el calor tarda varias horas en llegar. Con los demás tipos de calefacción, 2 horas.

No se escribe nada en tus calendarios.

## Presencia

Función opcional. Cuando hay alguien en casa fuera de las horas de Confort, su zona pasa a Confort:

- **por la mañana**, hasta las 14:00;
- **por la tarde**, hasta el Confort de la noche, sin parar entre los dos. Si no hay ningún Confort previsto por la noche, hasta las 22:00.

Una presencia detectada entre las 13:00 y las 14:00 cuenta para la tarde: una hora de calefacción no serviría de nada. Si ya había alguien por la mañana, lo que pasa después de las 14:00 decide el resto. Esta hora, las 14:00 al principio, es el ajuste **Inicio de la tarde** en **Configurar**, **Presencia**.

### Qué indica una presencia

- **Una persiana accionada en casa.** Las persianas declaradas en tus ventanas se tienen en cuenta sin ajustar nada.
- **Otro dispositivo accionado en casa**, si lo añades: interruptor, luz, botón, puerta o ventana que se abre.
- **Un sensor de presencia**, activo 5 minutos, o dos veces en media hora. Un paso rápido no cuenta.

Cada dispositivo cuenta para la zona de su habitación. Si no está en una ventana declarada, ponlo en el área correcta de Home Assistant.

### Qué no cuenta

- Una orden dada a través de Home Assistant: pantalla, aplicación Home Assistant, asistente de voz, automatización, escena, otra integración. La persona puede estar en otro sitio.
- Un dispositivo que actúa en el mismo minuto casi todos los días. Es un horario automático.
- Lo que pasa de noche, después del Confort de la noche, en la media hora que sigue a un Confort (te vas) y en la hora anterior a otro (ya se está preparando).
- Lo que pasa durante una ausencia prevista, salvo que marques **Detectar también durante una ausencia prevista**.
- Una casa vacía, si indicas las **Personas de la casa**: el programa se reanuda un cuarto de hora después de que salga la última persona.

Si apagas el Confort temporal de una zona, también se detiene la presencia, hasta la siguiente media jornada.

### Los límites

Una persiana abierta justo al salir, más de media hora después del final del Confort, calienta la zona para nada hasta las 14:00. Alarga **Espera después de un Confort**, o indica las personas de la casa.

Una orden dada en la aplicación del fabricante de la persiana, o por sus propias programaciones, no pasa por Home Assistant. Veranillo cree entonces que alguien la ha movido en casa. Es mejor controlar esas persianas desde Home Assistant. Un temporizador integrado en una persiana se toma por una persona los tres primeros días.

> **Radiadores eléctricos**
>
> ## Límite de potencia
>
> Cuando la casa supera la potencia elegida, Veranillo pone radiadores en espera, empezando por las habitaciones menos frías. Los vuelve a encender de uno en uno, después de 3 minutos como mínimo. Si la casa consume mucho durante mucho tiempo, las habitaciones se calientan por turnos.
>
> Hace falta un contador que envíe a Home Assistant la potencia de toda la casa, al menos una vez por minuto. Elígelo en **Configurar**, **Límite de potencia**, con un límite un poco más bajo que tu potencia contratada.
>
> Si el contador deja de responder durante 10 minutos, el límite de potencia se detiene y una alerta te lo indica. El interruptor automático del cuadro eléctrico sigue siendo la única protección de tu instalación. En simulación, el límite de potencia no toca ningún radiador.

Estas funciones se han probado en simulación. Mira su registro los primeros días.
