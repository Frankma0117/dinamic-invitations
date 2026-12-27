"""Greeting-card templates (Navidad, aniversario, etc.). Pure data: `scripts/gen_cards.py` turns each row into
`web/plantillas/<key>.json`. Keys are lowercase letters only (see `store.template_config`).

Row: key, label, category, tier, preset, primary, secondary, bg, seal icon, particles, title, message, signature, photo, countdown, font.
Tier is the default level (gratis | evento | pro); the administrator can change it from the catalog.
"""

CATEGORIES = [
    {"id": "navidad", "name": "Navidad y fin de año"},
    {"id": "amor", "name": "Amor y pareja"},
    {"id": "familia", "name": "Familia y fechas especiales"},
    {"id": "logros", "name": "Cumpleaños y logros"},
    {"id": "animo", "name": "Gratitud y apoyo"},
    {"id": "temporada", "name": "Fechas del año"},
    {"id": "eventos", "name": "Invitaciones de eventos"},
]

# Existing event invitations all default to category "eventos" and level gratis
EVENT_TEMPLATES = {}  # the event invitations stay free by default; the administrator can raise any of them

G, E, P = "gratis", "evento", "pro"
CARDS = [
    # key, label, cat, tier, preset, primary, secondary, bg, icon, particles, title, message, signature, photo, countdown, font
    ("navidad", "Feliz Navidad", "navidad", G, "gala", "#c0392b", "#d4af37", "#10281c", "tree", "sparkles",
     "Feliz Navidad", "Que esta Navidad llene tu casa de paz, tu mesa de alegría y tu corazón de gratitud.", "Con cariño", "", True, "Playfair Display"),
    ("nochebuena", "Nochebuena en familia", "navidad", E, "crema", "#9b2d30", "#2e6b4f", "#fbf4e8", "star", "sparkles",
     "Feliz Nochebuena", "Esta noche el mundo se detiene para abrazar a quienes más queremos. Gracias por ser parte de mi mesa.", "Con todo mi amor", "", True, "Cormorant Garamond"),
    ("anonuevo", "Feliz año nuevo", "navidad", G, "gala", "#e0b84a", "#f3e3a2", "#0b1530", "star", "confetti",
     "Feliz año nuevo", "Que este nuevo año traiga salud, abundancia y motivos para celebrar cada día.", "Un abrazo grande", "", True, "Cinzel"),
    ("brindis", "Brindis de medianoche", "navidad", P, "gala", "#d9b25f", "#f5e6b8", "#14101f", "balloon", "confetti",
     "¡Feliz año nuevo!", "Brindemos por lo vivido, por lo que viene y por quienes nos acompañan en el camino.", "¡Salud!", "brindis", True, "Italiana"),
    ("reyes", "Día de Reyes", "navidad", E, "infantil", "#7b4fa3", "#e6b422", "#fff7e0", "crown", "stars",
     "Feliz Día de Reyes", "Que la magia de los Reyes Magos te traiga ilusión, sorpresas y mucha dulzura.", "Con cariño", "", False, "Fredoka"),

    ("aniversario", "Feliz aniversario", "amor", G, "romantico", "#b83b5e", "#e8a0b4", "#fdf0f2", "heart", "petals",
     "Feliz aniversario", "Cada año a tu lado es mi regalo favorito. Gracias por elegirme todos los días.", "Te amo", "", False, "Great Vibes"),
    ("bodasplata", "Bodas de plata y oro", "amor", P, "gala", "#cfd3da", "#e0c36a", "#101521", "rings", "sparkles",
     "Bodas de plata", "Veinticinco años, mil recuerdos y el mismo amor del primer día. Brindemos por ustedes.", "Con admiración", "", False, "Cinzel Decorative"),
    ("sanvalentin", "San Valentín", "amor", E, "romantico", "#c2185b", "#f48fb1", "#fff0f5", "heart", "petals",
     "Feliz San Valentín", "No necesito una fecha para quererte, pero hoy te lo recuerdo con todo mi corazón.", "Tuyo siempre", "", False, "Parisienne"),
    ("amoramistad", "Día del amor y la amistad", "amor", G, "moderno", "#e84a5f", "#ff9a8b", "#fff5f3", "heart", "confetti",
     "Feliz día del amor y la amistad", "Gracias por las risas, los consejos y por estar siempre. Qué suerte tenerte.", "Tu amigo", "", False, "Poppins"),
    ("teamo", "Te amo", "amor", E, "romantico", "#a8324f", "#d98ca0", "#fbeef0", "heart", "sparkles",
     "Te amo", "Eres mi lugar favorito en el mundo. Hoy y siempre.", "Para ti", "", False, "Sacramento"),
    ("propuesta", "¿Quieres casarte conmigo?", "amor", P, "gala", "#e8c97a", "#fff2cf", "#16121f", "rings", "sparkles",
     "¿Te casas conmigo?", "Quiero despertar a tu lado cada mañana. ¿Aceptas ser mi compañera de vida?", "Siempre tuyo", "", False, "Italiana"),

    ("diamadre", "Día de la madre", "familia", G, "botanico", "#c2557a", "#e8a9bf", "#fdf1f4", "flower", "petals",
     "Feliz día, mamá", "Gracias por tu amor infinito, tus abrazos y por enseñarme todo lo bueno que soy.", "Tu hijo que te adora", "", False, "Dancing Script"),
    ("diapadre", "Día del padre", "familia", G, "moderno", "#1f4e79", "#6c9bc4", "#f1f6fb", "star", "none",
     "Feliz día, papá", "Gracias por ser mi ejemplo, mi apoyo y mi héroe de todos los días.", "Con orgullo, tu hijo", "", False, "Montserrat"),
    ("diaabuelos", "Día de los abuelos", "familia", E, "crema", "#8a6a3c", "#c9a66b", "#fbf5ea", "heart", "none",
     "Feliz día, abuelos", "Su cariño es el hogar al que siempre quiero volver. Gracias por tantas historias.", "Sus nietos", "", False, "Lora"),
    ("diaprofesor", "Día del profesor", "familia", E, "grado", "#264e86", "#e0b84a", "#0f1d36", "cap", "sparkles",
     "Gracias, profe", "Gracias por enseñar con paciencia, por creer en mí y por dejar huella en mi camino.", "Su alumno", "", False, "Libre Baskerville"),
    ("bienvenidobebe", "Bienvenido bebé", "familia", E, "botanico", "#5b9aa0", "#c9e4de", "#f2fafa", "balloon", "sparkles",
     "¡Bienvenido, pequeño!", "Llegaste para llenar de ternura cada rincón de casa. Bienvenido al mundo.", "Mamá y papá", "globos", False, "Quicksand"),
    ("anuncioembarazo", "Vamos a ser papás", "familia", P, "romantico", "#c98a9b", "#f1d3da", "#fff6f6", "heart", "sparkles",
     "¡Vamos a ser papás!", "Nuestra familia está creciendo y no podemos esperar a conocerte.", "Pronto, los tres", "", True, "Parisienne"),
    ("dianino", "Día del niño", "familia", G, "infantil", "#ff7043", "#ffca28", "#fff8e1", "balloon", "confetti",
     "¡Feliz día del niño!", "Hoy es tu día: a jugar, reír y soñar en grande.", "Con mucho cariño", "globos", False, "Fredoka"),
    ("diamujer", "Día de la mujer", "familia", E, "moderno", "#8e44ad", "#d7a4e6", "#faf2fd", "flower", "petals",
     "Feliz día de la mujer", "Por tu fuerza, tu valentía y todo lo que inspiras cada día. Gracias por ser tú.", "Con respeto y cariño", "", False, "Playfair Display"),

    ("cumpleanosfeliz", "Feliz cumpleaños", "logros", G, "infantil", "#e91e63", "#ffb300", "#fff3e0", "balloon", "confetti",
     "¡Feliz cumpleaños!", "Que este nuevo año de vida venga lleno de salud, risas y todo lo que sueñas.", "Con cariño", "pastel", False, "Pacifico"),
    ("cumpleanoselegante", "Cumpleaños elegante", "logros", P, "gala", "#d4af37", "#f1dd9a", "#12121c", "crown", "sparkles",
     "Feliz cumpleaños", "Un año más de elegancia, sabiduría y momentos que valen oro. Brindo por ti.", "Con admiración", "brindis", False, "Bodoni Moda"),
    ("felicitaciones", "Felicitaciones", "logros", E, "moderno", "#2e8b57", "#9bd3b0", "#f2fbf5", "star", "confetti",
     "¡Felicitaciones!", "Tu esfuerzo dio frutos y estamos muy orgullosos. ¡Esto apenas comienza!", "Tu equipo", "confeti", False, "Outfit"),
    ("nuevoempleo", "Nuevo empleo", "logros", E, "moderno", "#1565c0", "#90caf9", "#f0f7ff", "star", "confetti",
     "¡Éxitos en tu nuevo trabajo!", "Te lo mereces. Que esta nueva etapa venga cargada de aprendizaje y grandes logros.", "Tus amigos", "", False, "Inter"),
    ("jubilacion", "Feliz jubilación", "logros", P, "crema", "#7a5c2e", "#d1b27a", "#fbf6ea", "crown", "sparkles",
     "Feliz jubilación", "Años de entrega merecen un descanso a la altura. Ahora toca disfrutar sin prisa.", "Tus compañeros", "", False, "EB Garamond"),
    ("bienvenidacasa", "Bienvenida a casa", "logros", E, "crema", "#3d7a5c", "#a8d5ba", "#f3faf5", "heart", "none",
     "Bienvenido a casa", "Qué alegría tenerte de vuelta. La mesa está servida y los brazos abiertos.", "Tu familia", "", False, "Lora"),

    ("gracias", "Gracias", "animo", G, "crema", "#b5651d", "#e6b980", "#fdf6ec", "heart", "none",
     "Muchas gracias", "Tu gesto significó más de lo que imaginas. Gracias de corazón.", "Con gratitud", "", False, "Cormorant Garamond"),
    ("mejoral", "Pronta recuperación", "animo", G, "botanico", "#4a9d7a", "#b6e0cf", "#f2fbf7", "flower", "none",
     "Pronta recuperación", "Te enviamos fuerza, buenos deseos y un abrazo enorme. Aquí estamos para ti.", "Pensando en ti", "", False, "Nunito"),
    ("condolencias", "Mis condolencias", "animo", G, "crema", "#5c6b7a", "#aab4be", "#f4f6f8", "dove", "none",
     "Mis condolencias", "Lamentamos profundamente tu pérdida. Te acompañamos con cariño en este momento.", "Con respeto", "", False, "EB Garamond"),
    ("amistad", "Amistad", "animo", G, "moderno", "#f39c12", "#fad390", "#fffaf0", "star", "sparkles",
     "Gracias, amigo", "Los buenos amigos son familia que uno elige. Gracias por elegirme.", "Tu amigo", "", False, "Quicksand"),
    ("perdon", "Te pido perdón", "animo", E, "crema", "#6d5a8a", "#bfb0d6", "#f7f4fb", "dove", "none",
     "Perdóname", "Me equivoqué y lo siento de verdad. Valoro lo que somos y quiero hacerlo mejor.", "Con humildad", "", False, "Lora"),
    ("extrano", "Te extraño", "animo", E, "romantico", "#8c6a9f", "#d0b5de", "#faf4fd", "heart", "sparkles",
     "Te extraño", "La distancia pesa, pero los buenos recuerdos me acercan a ti. Pronto nos vemos.", "Pensándote", "", False, "Sacramento"),

    ("pascua", "Felices Pascuas", "temporada", G, "botanico", "#8e6bbf", "#f2c94c", "#fbf8ff", "flower", "petals",
     "Felices Pascuas", "Que la esperanza renazca en tu hogar y la paz te acompañe esta Semana Santa.", "Con cariño", "", False, "Cormorant Garamond"),
    ("halloween", "Halloween", "temporada", E, "gala", "#ff7a1a", "#7b2cbf", "#120a1c", "star", "stars",
     "Feliz Halloween", "Hoy se vale todo: disfraces, dulces y un susto de vez en cuando. ¡Disfruta la noche!", "Tu fantasma favorito", "", False, "Abril Fatface"),
    ("diatierra", "Día de la Tierra", "temporada", E, "botanico", "#2e7d32", "#a5d6a7", "#f1f8f2", "flower", "petals",
     "Cuidemos nuestro planeta", "Un pequeño gesto cada día hace grande la diferencia. Feliz día de la Tierra.", "Con esperanza", "", False, "Josefin Sans"),

    ("diasecretaria", "Día de la secretaria", "familia", G, "moderno", "#00796b", "#80cbc4", "#f0faf9", "flower", "sparkles",
     "Feliz día, secretaria", "Gracias por mantener todo en orden, por tu paciencia y por tu sonrisa de cada mañana.", "Tu equipo", "", False, "Outfit"),
    ("diaenfermera", "Gracias, personal de salud", "animo", E, "botanico", "#2a6f97", "#a9d6e5", "#f1f8fc", "heart", "none",
     "Gracias por cuidarnos", "Su entrega y su calidez nos dan tranquilidad. Gracias por estar siempre ahí.", "Con admiración", "", False, "Nunito"),
    ("amorlejos", "Amor a distancia", "amor", G, "romantico", "#8e3b5a", "#e0a3bb", "#fcf0f4", "heart", "sparkles",
     "Aunque estemos lejos", "Los kilómetros no pueden con lo que sentimos. Cuento los días para abrazarte.", "Tuyo", "", True, "Great Vibes"),
    ("primeravez", "Primer día de clases", "logros", G, "infantil", "#1e88e5", "#ffd54f", "#eef7ff", "cap", "stars",
     "¡Primer día de clases!", "Mochila lista, sonrisa puesta. Que este año aprendas, juegues y hagas grandes amigos.", "Tu familia", "", False, "Fredoka"),
    ("graduaciontarjeta", "Felicitación de grado", "logros", E, "grado", "#1b4332", "#d4af37", "#0d1f17", "cap", "confetti",
     "¡Felicidades, graduado!", "Hoy cierras una etapa con orgullo y abres otra llena de oportunidades. Lo lograste.", "Tu familia", "confeti", False, "Playfair Display"),
    ("cumpleanosmama", "Cumpleaños para mamá", "familia", E, "botanico", "#b5446e", "#f2b8cc", "#fff3f7", "flower", "petals",
     "Feliz cumpleaños, mamá", "Gracias por cada abrazo y cada consejo. Hoy toca celebrarte a ti.", "Tus hijos", "pastel", False, "Dancing Script"),
    ("fiestapatria", "Fiestas patrias", "temporada", G, "moderno", "#c62828", "#fdd835", "#fffdf0", "star", "confetti",
     "¡Viva la patria!", "Celebremos con orgullo nuestra historia, nuestra gente y nuestras raíces.", "Con orgullo", "", False, "Montserrat"),
    ("bendicion", "Bendiciones", "animo", G, "crema", "#7d6b4f", "#d9c7a3", "#faf6ee", "dove", "sparkles",
     "Muchas bendiciones", "Que la paz, la salud y la luz te acompañen hoy y en cada paso del camino.", "Con fe y cariño", "", False, "Cormorant Garamond"),
]
