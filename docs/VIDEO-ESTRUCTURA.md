# Estructura del video de cada invitación

Un solo módulo de datos: `backend/app/video_kinds.py`. Cada plantilla de `store.TEMPLATES` se asocia a un tipo
(`KIND_OF_TEMPLATE`); lo desconocido usa `default`, que conserva el comportamiento original. De ahí salen las
escenas del video (`videos.build_spec`), el guion (`build_script`), las fotos recomendadas del editor y los textos
de las tarjetas imprimibles (`web/js/print.js`, vía `GET /api/events/{id}` -> `kind`).

Escenas: `cover` portada, `photo` una foto, `countdown` cuenta regresiva (fecha futura), `details` lugar y hora,
`program` itinerario (solo si está activo), `dress` vestimenta (solo si hay texto o colores), `date` cuenta regresiva
y detalles juntos (solo `default`), `closing` cierre con el sobre. Una escena sin datos se omite.

| Tipo (plantillas) | Escenas, en orden | Fotos recomendadas | Tono |
|---|---|---|---|
| boda | portada, fotos, cuenta, fotos, detalles, programa, vestimenta, cierre | 5: los novios, historia x2, momentos x2 | romántico |
| quince | portada, fotos, cuenta, fotos, detalles, programa, vestimenta, cierre | 5: la quinceañera, su vestido, familia, recuerdo, amigas | cálido |
| cumpleanos | portada, fotos, cuenta, detalles, programa, fotos, cierre | 4: el festejado, familia, momentos, otras fiestas | festivo |
| babyshower | portada, fotos, cuenta, detalles, programa, vestimenta, cierre | 3: futuros papás, la espera, familia | tierno |
| graduacion (grado, prom) | portada, fotos, cuenta, detalles, programa, vestimenta, fotos, cierre | 4: quien se gradúa, familia, compañeros, recuerdo | orgulloso |
| corporativo | portada, cuenta, detalles, programa, fotos, vestimenta, cierre | 2: el equipo, el lugar | formal |
| default (blanco y desconocidas) | portada, fotos (hasta 8), fecha, cierre | hasta 8 | cálido |

Reglas: máximo 8 fotos; si hay más que las recomendadas, las sobrantes van al último tramo de fotos. Las fotos son
las propias (`config.video.photos`, con pie opcional de 60 caracteres) y, si no hay ninguna, las de portada, galería
y álbum. El pie que sale en el video es solo el que escribe el usuario.

Publicación: `config.video.show` (interruptor del editor) y que exista el video. Entonces `GET /api/i/{slug}` añade
`_video` y la invitación sirve `/api/i/{slug}/video/{9x16|16x9}.mp4` y `poster.jpg` (solo lectura, con Range y caché).
Sin video o con el interruptor apagado responde 404 y la invitación no pinta nada.
