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

## Modo IA (Festix IA)

Add-on aparte (no incluido en Evento ni Pro): la IA anima las fotos y narra el video. Se compra por invitación (`festix-ia`,
`FESTIX_IA_CREDITS` videos por compra, precio `FESTIX_IA_PRICE`); el saldo vive en el evento (`ia_credits`) y el admin lo ajusta con
`POST /api/admin/events/{id}/ia-credits {qty}`.

- API: `POST /api/events/{id}/video {mode:"ia"}`. 403 `ia_plan` sin créditos, 503 `ia_down` sin `FAL_KEY`. Voz y música van activas.
  Cada generación resta 1 crédito al encolar; se devuelve si el servicio falla de inmediato o el job termina en error. 1 job activo por evento.
- Servicio `video/`: `ai.py` pide a fal un clip de 5 s por foto (máx. 6, modelo `FAL_VIDEO_MODEL`), con caché `voicecache/ai-<sha256>.mp4`.
  Los clips se pasan a JPEG (25 fps) en `aiframes/<job>/<n>/` y el escenario los muestra con `window.stageAt(t)` (el Chromium de Playwright
  no reproduce H.264, por eso no se usa `<video>`). Si un clip falla, esa foto queda con su Ken Burns y el job lleva un aviso en español.
  Progreso: IA 0-20 %, render 20-100 %. Los cuadros se borran al terminar.
- Guion: `backend/app/ai_script.py` mejora solo portada, frases de fotos y cierre con un LLM compatible OpenAI (`AI_*`); valida JSON,
  máx. 140 caracteres, sin cifras, fechas ni enlaces; cualquier fallo vuelve a la plantilla.
- No verificado sin clave: la llamada real a fal y los campos de modelos distintos de Kling (solo se envía `duration` a la familia Kling).
