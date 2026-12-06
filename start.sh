#!/usr/bin/env bash
# ChainPulse AI: one-command start on macOS and Linux.
#
#   ./start.sh
#
# On the first run it creates backend/.env with freshly generated secrets and asks for
# your optional Gemini key. Then it builds and starts everything with Docker and opens
# the panel. Running it again only restarts; your settings and data are kept.
set -euo pipefail
cd "$(dirname "$0")"

ENV_FILE="backend/.env"
EXAMPLE="backend/.env.example"
EXAMPLE_JWT="fake-development-jwt-secret-change-me-please"
EXAMPLE_MASTER="Y2hhaW5wdWxzZS1kZXYtb25seS1mYWtlLWtleS0wMDA="
PANEL_URL="http://localhost:${WEB_HOST_PORT:-8080}"

random_base64() { head -c "$1" /dev/urandom | base64 | tr -d '\n'; }
new_master_key() { random_base64 32; }
new_jwt_secret() { random_base64 48 | tr '+/' '-_' | tr -d '='; }

# set_env NAME VALUE: replace the line, or append it; values never pass through sed.
set_env() {
  local name="$1" value="$2" tmp
  tmp="$(mktemp)"
  NAME="$name" VALUE="$value" awk '
    BEGIN { found = 0 }
    index($0, ENVIRON["NAME"] "=") == 1 { print ENVIRON["NAME"] "=" ENVIRON["VALUE"]; found = 1; next }
    { print }
    END { if (!found) print ENVIRON["NAME"] "=" ENVIRON["VALUE"] }
  ' "$ENV_FILE" > "$tmp"
  mv "$tmp" "$ENV_FILE"
}

echo
echo "ChainPulse AI"
echo "-------------"

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker bulunamadı. Önce Docker kurun: https://docs.docker.com/get-docker/"
  exit 1
fi
if ! docker info >/dev/null 2>&1; then
  echo "Docker çalışmıyor. Docker'ı başlatıp bir dakika bekleyin, sonra tekrar deneyin."
  exit 1
fi

if [ ! -f "$ENV_FILE" ]; then
  echo "İlk kurulum: ayar dosyası oluşturuluyor ($ENV_FILE)."
  cp "$EXAMPLE" "$ENV_FILE"
  chmod 600 "$ENV_FILE"
  set_env MASTER_ENCRYPTION_KEY "$(new_master_key)"
  set_env JWT_SECRET "$(new_jwt_secret)"

  echo
  echo "Gemini API anahtarı haberleri Türkçe özetler ve botun karar vermesini sağlar."
  echo "Ücretsiz alınır: https://aistudio.google.com/apikey  (boş bırakıp sonra da ekleyebilirsiniz)"
  read -r -p "Gemini API anahtarı (Enter = atla): " gemini || gemini=""
  if [ -n "${gemini// /}" ]; then set_env GEMINI_API_KEY "$(echo "$gemini" | xargs)"; fi

  echo
  echo "Panele kaydolacağınız e-posta adresi, belge ekleme gibi yönetici işlemlerini açar."
  read -r -p "E-posta (Enter = atla): " email || email=""
  if [ -n "${email// /}" ]; then
    set_env OPERATOR_EMAILS "$(echo "$email" | xargs | tr '[:upper:]' '[:lower:]')"
  fi
  echo "Ayar dosyası hazır. Gizli anahtarlar sizin için üretildi."
else
  # An older .env may still hold the public example secrets; the server refuses them.
  if grep -qx "JWT_SECRET=$EXAMPLE_JWT" "$ENV_FILE"; then set_env JWT_SECRET "$(new_jwt_secret)"; fi
  if grep -qx "MASTER_ENCRYPTION_KEY=$EXAMPLE_MASTER" "$ENV_FILE"; then
    set_env MASTER_ENCRYPTION_KEY "$(new_master_key)"
  fi
fi

echo
echo "Uygulama hazırlanıyor. İlk çalıştırma birkaç dakika sürebilir..."
docker compose up -d --build

echo "Panelin açılması bekleniyor..."
ready=0
for _ in $(seq 1 90); do
  if curl -fsS -o /dev/null "$PANEL_URL/api/v1/system" 2>/dev/null; then ready=1; break; fi
  sleep 2
done

echo
if [ "$ready" = 1 ]; then
  echo "Hazır: $PANEL_URL"
  if command -v open >/dev/null 2>&1; then open "$PANEL_URL" >/dev/null 2>&1 || true
  elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$PANEL_URL" >/dev/null 2>&1 || true
  fi
else
  echo "Panel henüz yanıt vermedi. Biraz sonra $PANEL_URL adresini deneyin."
  echo "Kayıtlar: docker compose logs -f api"
fi
echo "Durdurmak için:  docker compose down   (verileriniz silinmez)"
