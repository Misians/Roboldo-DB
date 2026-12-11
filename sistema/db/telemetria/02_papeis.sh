#!/bin/bash
# Papéis do db_robot_telemetry, conforme a matriz de acesso:
#   Serviço de Telemetria -> leitura/escrita
#   Console Técnico       -> somente leitura
# Executado pelo entrypoint do contêiner na primeira inicialização.
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    CREATE ROLE svc_telemetria LOGIN PASSWORD '${SENHA_SVC_TELEMETRIA}';
    CREATE ROLE console_tecnico LOGIN PASSWORD '${SENHA_CONSOLE_TECNICO}';

    GRANT CONNECT ON DATABASE ${POSTGRES_DB} TO svc_telemetria, console_tecnico;
    GRANT USAGE ON SCHEMA public TO svc_telemetria, console_tecnico;

    GRANT SELECT, INSERT ON atuadores, eventos_atividade TO svc_telemetria;
    GRANT SELECT ON atuadores_1h TO svc_telemetria;

    GRANT SELECT ON atuadores, eventos_atividade, atuadores_1h TO console_tecnico;
EOSQL
