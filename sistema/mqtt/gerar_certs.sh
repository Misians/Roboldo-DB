#!/bin/bash
# Gera a AC de teste, o certificado do broker e um certificado por cliente.
# Uso: ./gerar_certs.sh <codigo_instancia> [mais códigos...]
set -euo pipefail
cd "$(dirname "$0")"; mkdir -p certs; cd certs
export MSYS_NO_PATHCONV=1
[ -f ca.key ] || openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes \
    -keyout ca.key -out ca.crt -days 365 -subj "/CN=Roboldo CA"
cliente() {   # $1 = CN, $2 = extensões
    printf "%s
" "$2" > "$1.ext"
    openssl req -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes \
        -keyout "$1.key" -out "$1.csr" -subj "/CN=$1"
    openssl x509 -req -in "$1.csr" -CA ca.crt -CAkey ca.key -CAcreateserial \
        -out "$1.crt" -days 90 -extfile "$1.ext"
    rm "$1.csr" "$1.ext"
}
cliente broker "subjectAltName=DNS:broker,DNS:localhost"
cliente svc_telemetria "extendedKeyUsage=clientAuth"
cliente orquestrador "extendedKeyUsage=clientAuth"
for c in "$@"; do cliente "$c" "extendedKeyUsage=clientAuth"; done
chmod 644 *.key   # leitura pelo contêiner do broker (só para o ambiente de teste)
