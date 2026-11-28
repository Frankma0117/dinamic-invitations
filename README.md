# Invitaciones digitales animadas

Plataforma para crear invitaciones animadas (grados, prom, bodas, quince años, cumpleaños, baby showers,
corporativos…). Pensadas para abrirse desde WhatsApp en el celular: sobre con sello de cera que se abre en 3D,
video o imagen, música, cuenta regresiva, confirmación por WhatsApp y **un enlace por invitado** con su nombre
(y, si quieres, su propio video, imagen, saludo, mensaje y cupos).

- **Panel:** `https://invit.cania.app` → tus invitaciones, crear desde plantilla, duplicar, eliminar.
- **Editor:** vista previa en vivo; guarda solo en el servidor; sube imágenes y videos (se optimizan solos).
- **Invitación:** `/<invitación>/` (general) y `/<invitación>/<invitado>/`; cada enlace con su vista previa en WhatsApp.
  Para alguien que no esté en la lista: `/<invitación>/?para=Ana%20Ruiz`.

## Probar en tu PC
```
cd backend
pip install -r requirements.txt
python -m uvicorn app.main:app --port 5700
```
Abre http://localhost:5700 — la contraseña inicial queda en `data/admin-password.txt`.
(Sin ffmpeg instalado, los videos MP4/WebM se guardan sin optimizar.)

## Servidor (VPS)
Primera vez: `cd /opt && git clone <repo> invit && cd invit && bash scripts/deploy.sh`
y `sudo bash scripts/sudo-setup.sh invit.cania.app` (sitio nginx + HTTPS).
Actualizar: `cd /opt/invit && bash scripts/deploy.sh`.
Los datos (invitaciones, archivos, contraseña) viven en `/opt/invit/data/` (no van a git).

## Migración Festix -> Invit (2026-11-28)
El producto pasó a llamarse **Invit** (`https://invit.cania.app`, carpeta `/opt/invit`, proyecto compose `invit`, puerto 5700).
En el VPS, una sola vez, tras el push: `ssh -t manuel@169.58.79.154 "bash /opt/invitaciones/scripts/migrar-a-invit.sh"`
(pide sudo). Mueve la carpeta conservando `data/` y `.env`, crea el sitio nginx + HTTPS de `invit.cania.app` y deja
`invitaciones.cania.app` como redirección 301 (los enlaces ya compartidos siguen funcionando). Idempotente.
Las variables `FESTIX_IA_PRICE/CREDITS` siguen aceptándose como respaldo de `INVIT_IA_PRICE/CREDITS`; los pedidos viejos del extra `festix-ia` siguen válidos.
