#!/bin/bash
# Roda todos os benchmarks e amostra CPU/memória dos contêineres a cada 2 s.
# Uso: ./rodar_benchmarks.sh [duração do teste de ponta a ponta em s] [dias de carga]
# No Raspberry Pi 5: mesmo comando (as imagens são multiarquitetura).
set -euo pipefail
export MSYS_NO_PATHCONV=1   # Git Bash no Windows: não converter caminhos do contêiner
cd "$(dirname "$0")"
DUR=${1:-600}; DIAS=${2:-7}; DESDE=${3:-}
R=resultados; mkdir -p $R
dc() { docker compose "$@"; }

{ echo "{"
  echo "\"data\": \"$(date -u +%FT%TZ)\","
  echo "\"arquitetura\": \"$(docker info --format '{{.Architecture}}')\","
  echo "\"cpus\": $(docker info --format '{{.NCPU}}'),"
  echo "\"memoria_bytes\": $(docker info --format '{{.MemTotal}}'),"
  echo "\"docker\": \"$(docker info --format '{{.ServerVersion}}')\","
  echo "\"modelo\": \"$(dc exec -T app sh -c 'cat /proc/device-tree/model 2>/dev/null | tr -d "\0" || true')\""
  echo "}"; } > $R/ambiente.json

[ -n "$DESDE" ] || echo "fase,quando,conteiner,cpu_pct,mem_bytes" > $R/recursos.csv
amostrar() {   # $1 = fase
    while [ ! -f "$R/.parar" ]; do
        docker stats --no-stream --format '{{.Name}},{{.CPUPerc}},{{.MemUsage}}' | \
        awk -F, -v f="$1" -v t="$(date +%s)" '{split($3,m," / "); v=m[1]; u=v; gsub(/[0-9.]/,"",u); gsub(/[^0-9.]/,"",v);
            k=(u=="GiB")?1073741824:(u=="MiB")?1048576:(u=="KiB")?1024:1; gsub("%","",$2);
            print f","t","$1","$2","v*k}' >> $R/recursos.csv
        sleep 2
    done
}
fase() {   # $1 = nome, resto = comando dentro do contêiner app
    local nome=$1; shift
    if [ -n "$DESDE" ]; then [ "$nome" = "$DESDE" ] && DESDE= || { echo "### $nome (pulada)"; return 0; }; fi
    echo "### $nome"; rm -f "$R/.parar"; amostrar "$nome" &
    dc exec -T app "$@" | tee $R/$nome.log
    touch "$R/.parar"; wait   # o amostrador sai no próximo ciclo (kill não o alcança no Git Bash)
}
recriar_influx() {
    dc rm -sf influxdb >/dev/null; docker volume rm -f roboldo_dados_influx >/dev/null
    dc up -d influxdb >/dev/null
    for i in $(seq 60); do
        dc exec -T influxdb influxdb3 create database telemetria --retention-period 7d --host http://localhost:8181 2>/dev/null && return 0
        sleep 1
    done
    echo "InfluxDB não respondeu"; exit 1
}

dc up -d --wait telemetria privacidade broker >/dev/null; dc up -d app >/dev/null
[ -n "$DESDE" ] || recriar_influx
fase repouso sleep 30
fase testes_acesso python testes_acesso.py
fase ponta_a_ponta python ponta_a_ponta.py --duracao "$DUR"
[ -n "$DESDE" ] && [ "$DESDE" != carga ] || recriar_influx
fase carga python bench.py carga --dias "$DIAS"
sleep 60   # deixa o InfluxDB persistir os arquivos Parquet antes de medir o disco
dc exec -T influxdb du -sb /var/lib/influxdb3 | cut -f1 > $R/influx_disco_bytes.txt
fase consultas python bench.py consultas
fase privacidade python bench.py privacidade
fase local python bench.py local
echo "Concluído. Resultados em $R/"
