# Por qué estas decisiones

Cada decisión en una o dos frases: qué hace la integración y por qué.

## Material y control

Los cuatro primeros puntos se refieren a la calefacción de agua.

- **Termómetros de habitación separados, nunca la medición de los cabezales.** Montado en un tubo caliente, un cabezal mide el calor del tubo, no el de la habitación.
- **Cabezales a todo o nada (30 °C abierto, 5 °C cerrado).** Veranillo decide solo cuándo calentar. La regulación interna de un cabezal chocaría con la suya.
- **Un relé en lugar de la regulación de la caldera.** Un solo director de orquesta, que conoce la casa, evita dos regulaciones que se contradicen.
- **Nunca un relé encendido sin un cabezal confirmado como abierto.** Una bomba de circulación que trabaja contra válvulas cerradas se desgasta. Al parar, primero se apaga el relé.
- **El estado confirmado, no la temperatura objetivo mostrada.** Una orden perdida solo se nota en el estado real del dispositivo.
- **Temporizador interno del relé (opcional).** Si Home Assistant se bloquea, el relé se apaga solo en lugar de dejar la calefacción encendida.
- **Simulación por defecto.** Se leen las decisiones durante varios días antes de dejar que la integración tome el control.

## Calendario y precalentamiento

- **La cuadrícula para la semana, el calendario para las excepciones.** La semana se ajusta con un dedo en el teléfono. Las excepciones se quedan en un calendario que ya usas, y que la integración nunca modifica.
- **Prioridades.** Confort gana a Eco. Ausente y Antihielo tienen prioridad sobre los dos, y gana la temperatura objetivo más baja: es la lectura que más ahorra y la que menos sorprende.
- **Precalentamiento = diferencia / (velocidad + sol) + tiempo de reacción.** Cada término se mide. El sol previsto retrasa el arranque en lugar de calentar para nada.
- **Tolerancia a la hora prevista.** Un grado menos o una hora de retraso al empezar el Confort cuesta menos que un precalentamiento con mucha antelación.
- **Precalentamiento sin interrupción.** En la primera hora de calefacción no se nota ningún efecto: cortarla la haría inútil.
- **Parada antes del final.** El calor acumulado termina el trabajo. No se calienta nada para después.

## Aprendizaje

- **Medir o descartar.** Suponer la posición de una persiana falsea los cálculos sin que se note. Es mejor no apostar.
- **Olvido lento y exclusiones.** Las estaciones cambian, la casa también. Una ventana abierta o el calor de la cocina falsearían las pérdidas.
- **La inercia se usa desde la primera medición.** Esperar diez ciclos echa a perder los primeros días. La combinación con los valores iniciales da enseguida un resultado útil.
- **El modelo aprende, el código no cambia.** La inercia según el tiempo, el sol y las persianas se deduce de las mediciones.
- **Mediciones descartadas.** Un cambio de pila o una interferencia de radio produce un salto que no es térmico.
- **Dos depósitos.** El aire reacciona deprisa, el emisor de calor despacio. Un solo depósito se equivoca después de la parada.
- **Toma el relevo solo si el modelo es más preciso.** Debe demostrar con llegadas pasadas que lo hace mejor. Devuelve el control si empeora.

## Sol y previsión del tiempo

- **Espera del sol limitada.** Sin límite, un cielo que se nubla dejaría fría la habitación.
- **Persianas leídas, no supuestas.** Una persiana cerrada detiene casi todo el calor del sol.
- **Una segunda fuente para las nubes.** Las previsiones de sol por sí solas son demasiado optimistas.

## Averías y seguridad

- **Seguir a pesar de una avería parcial.** Una habitación cuyo termómetro ya no responde deja de calentarse; las demás siguen. La previsión del tiempo sustituye al termómetro exterior. Se conserva el último calendario leído.
- **Calentamiento sin efecto contado desde el mínimo.** Una habitación que todavía se enfría un poco al principio no cuenta como un fallo.
- **Una salvaguarda que alerta sin controlar.** Un segundo regulador crearía un segundo jefe.

## Bomba de calor

- **El mando a distancia decide.** La persona que está en la habitación sabe lo que siente: se acepta una diferencia de un grado; si es mayor, la temperatura objetivo vuelve después de 3 minutos.
- **Un solo modo por unidad exterior.** Dos unidades, una en calor y otra en frío, no pueden funcionar juntas.
- **La ventilación nunca se da por hecha.** Nadie ventila con toda seguridad, ni mientras funciona el aire acondicionado.

## Habitaciones y software

- **Habitaciones abiertas a otra.** Encender la caldera para una habitación pequeña cuesta más de lo que aporta.
- **Día del gas de 6:00 a 6:00.** GRDF mide el consumo de 6:00 a 6:00. Contar de medianoche a medianoche daría diferencias falsas.
- **Integración nativa en lugar de scripts.** Una persona sin conocimientos técnicos puede instalarla sin editar ningún archivo. El motor es el mismo código que la versión original: lo demuestran escenarios repetidos.
- **Constantes según el tipo de calefacción.** Un suelo radiante y un radiador se diferencian en un factor de 5 a 10. Unos valores iniciales del orden correcto evitan unos malos primeros días.
