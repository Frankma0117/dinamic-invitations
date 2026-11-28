#!/usr/bin/env bash
# Migra el proyecto del VPS de "invitaciones" a "invit" (rebrand Festix -> Invit). Idempotente: se puede repetir.
#
# Cómo correrlo (desde tu PC; -t es necesario porque pide la contraseña de sudo):
#   ssh -t manuel@169.58.79.154 "bash /opt/invitaciones/scripts/migrar-a-invit.sh"
# (si ya se movió la carpeta, usa:  ssh -t manuel@169.58.79.154 "bash /opt/invit/scripts/migrar-a-invit.sh")
# Antes: haz push del rebrand a GitHub (el script hace git pull dentro de /opt/invit).
#
# Qué hace:
#  (a) para los contenedores de /opt/invitaciones, mueve la carpeta a /opt/invit (conserva data/ y .env),
#      pone BASE_URL=https://invit.cania.app, git pull y `docker compose up -d --build` (puerto 5700; proyecto compose "invit").
#  (b) [sudo] crea el sitio nginx invit-invit.cania.app (proxy a 127.0.0.1:5700), lo activa, nginx -t + reload y HTTPS con certbot.
#  (c) [sudo] deja invitaciones.cania.app como REDIRECCIÓN 301 permanente a https://invit.cania.app$request_uri
#      (así siguen vivos los enlaces de invitaciones ya compartidas). NO se borra el sitio viejo y conserva su certificado.
#  (d) verifica /healthz por https en el dominio nuevo y el 301 del viejo.
# No toca otros proyectos del servidor ni sus archivos de nginx.
set -euo pipefail

OLD_DIR=/opt/invitaciones
NEW_DIR=/opt/invit
OLD_HOST=invitaciones.cania.app
NEW_HOST=invit.cania.app
PORT=5700
OLD_CONF="/etc/nginx/sites-available/invitaciones-$OLD_HOST"
NEW_CONF="/etc/nginx/sites-available/invit-$NEW_HOST"

say() { printf '\n== %s\n' "$*"; }
count_data() { find "$1/data" -type f 2>/dev/null | wc -l; }

say "Permisos: se pedirá la contraseña de sudo (una vez)"
sudo -v

# ---------- (a) carpeta, .env y contenedores ----------
say "(a) Carpeta del proyecto"
if [ -d "$OLD_DIR" ] && [ -d "$NEW_DIR" ]; then
  echo "ERROR: existen $OLD_DIR y $NEW_DIR a la vez. Revisa a mano cuál es la buena y deja solo una." >&2; exit 1
fi
if [ -d "$OLD_DIR" ]; then
  before="$(count_data "$OLD_DIR")"
  echo "Archivos en data/ antes: $before"
  echo "Parando contenedores del proyecto actual (sin borrar volúmenes)…"
  ( cd "$OLD_DIR" && docker compose down --remove-orphans ) || echo "(no había contenedores corriendo)"
  mv "$OLD_DIR" "$NEW_DIR" 2>/dev/null || sudo mv "$OLD_DIR" "$NEW_DIR"
  echo "Movido: $OLD_DIR -> $NEW_DIR"
  after="$(count_data "$NEW_DIR")"
  if [ "$before" != "$after" ]; then echo "ERROR: data/ cambió ($before -> $after archivos). Detenido." >&2; exit 1; fi
  echo "data/ conservado ($after archivos)."
elif [ -d "$NEW_DIR" ]; then
  echo "Ya está en $NEW_DIR (paso omitido)."
else
  echo "ERROR: no existe ni $OLD_DIR ni $NEW_DIR." >&2; exit 1
fi

cd "$NEW_DIR"
touch .env && chmod 600 .env
if grep -q '^BASE_URL=' .env; then sed -i "s#^BASE_URL=.*#BASE_URL=https://$NEW_HOST#" .env
else echo "BASE_URL=https://$NEW_HOST" >> .env; fi
grep -q '^APP_PORT=' .env || echo "APP_PORT=$PORT" >> .env
echo "BASE_URL ajustado a https://$NEW_HOST (las variables FESTIX_IA_* viejas siguen funcionando como respaldo)."

say "(a) Código y contenedores (proyecto compose: invit)"
git pull --ff-only || echo "(sin cambios remotos o sin red; sigo con lo local)"
mkdir -p data
docker compose up -d --build --remove-orphans
port="$(grep -E '^APP_PORT=' .env | cut -d= -f2-)"
ok=0
for i in $(seq 1 45); do
  [ "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$port/healthz")" = 200 ] && { ok=1; break; }; sleep 2
done
[ "$ok" = 1 ] || { echo "ERROR: la app no responde en el puerto $port"; docker compose logs --tail 40 web; exit 1; }
echo "App OK en 127.0.0.1:$port; archivos en data/: $(count_data "$NEW_DIR")"

# ---------- (b) nginx + HTTPS del dominio nuevo ----------
say "(b) Sitio nginx $NEW_HOST"
if [ ! -e "$NEW_CONF" ]; then
  maxbody="$(grep -hoE 'client_max_body_size +[^;]+' "$OLD_CONF" 2>/dev/null | head -1 | awk '{print $2}')"
  maxbody="${maxbody:-5m}"
  sudo tee "$NEW_CONF" >/dev/null <<NGINX
server {
    listen 80;
    listen [::]:80;
    server_name $NEW_HOST;
    client_max_body_size $maxbody;          # los archivos grandes llegan por partes de 4 MB
    location / {
        proxy_pass http://127.0.0.1:$port;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
    }
}
NGINX
  echo "Sitio creado: $NEW_CONF"
else
  echo "Ya existía $NEW_CONF (se conserva)."
fi
sudo ln -sf "$NEW_CONF" "/etc/nginx/sites-enabled/invit-$NEW_HOST"
sudo nginx -t
sudo systemctl reload nginx

say "(b) HTTPS con certbot"
if sudo certbot certificates 2>/dev/null | grep -q "Domains:.*\b$NEW_HOST\b"; then
  echo "Ya hay certificado para $NEW_HOST."
fi
# Si el servidor ya tiene cuenta de Let's Encrypt (con su email) certbot la reutiliza; si no, registra sin email.
sudo certbot --nginx -d "$NEW_HOST" --non-interactive --agree-tos --redirect --keep-until-expiring --register-unsafely-without-email
sudo nginx -t
sudo systemctl reload nginx

# ---------- (c) el dominio viejo pasa a redirección 301 ----------
say "(c) $OLD_HOST -> redirección 301 permanente a https://$NEW_HOST (NO se borra)"
if [ -e "$OLD_CONF" ] && ! sudo grep -q "return 301 https://$NEW_HOST" "$OLD_CONF"; then
  sudo cp -n "$OLD_CONF" "$OLD_CONF.bak-pre-invit"
  cert="/etc/letsencrypt/live/$OLD_HOST"
  {
    cat <<NGINX
# $OLD_HOST: redirección permanente a $NEW_HOST (rebrand Festix -> Invit). Mantiene vivos los enlaces ya compartidos.
server {
    listen 80;
    listen [::]:80;
    server_name $OLD_HOST;
    return 301 https://$NEW_HOST\$request_uri;
}
NGINX
    if sudo test -f "$cert/fullchain.pem"; then
      cat <<NGINX
server {
    listen 443 ssl;
    listen [::]:443 ssl;
    server_name $OLD_HOST;
    ssl_certificate $cert/fullchain.pem;
    ssl_certificate_key $cert/privkey.pem;
    include /etc/letsencrypt/options-ssl-nginx.conf;
    ssl_dhparam /etc/letsencrypt/ssl-dhparams.pem;
    return 301 https://$NEW_HOST\$request_uri;
}
NGINX
    fi
  } | sudo tee "$OLD_CONF" >/dev/null
  if sudo nginx -t; then sudo systemctl reload nginx; echo "Redirección activa."
  else
    echo "nginx -t falló: restauro el sitio viejo y no toco nada más." >&2
    sudo cp "$OLD_CONF.bak-pre-invit" "$OLD_CONF"; sudo nginx -t && sudo systemctl reload nginx; exit 1
  fi
else
  echo "Nada que hacer (ya era redirección o el sitio viejo no existe)."
fi

# ---------- (d) verificación ----------
say "(d) Verificación"
h="$(curl -s -o /dev/null -w '%{http_code}' "https://$NEW_HOST/healthz" || true)"
echo "https://$NEW_HOST/healthz -> $h (esperado 200)"
r="$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' "https://$OLD_HOST/prueba/" || true)"
echo "https://$OLD_HOST/prueba/ -> $r (esperado 301 https://$NEW_HOST/prueba/)"
if [ "$h" = 200 ] && [ "${r%% *}" = 301 ]; then echo "Listo: migración completa."
else echo "AVISO: alguna verificación no dio lo esperado (el DNS puede tardar unos minutos)." >&2; exit 1; fi
