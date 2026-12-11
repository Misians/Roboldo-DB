-- db_robot_telemetry (TimescaleDB)
-- Telemetria operacional do Roboldo. Nenhum dado pessoal: o robô é identificado
-- apenas pelo código de instância opaco. A ligação código -> criança existe só
-- em db_robot_user_privacy.

CREATE EXTENSION IF NOT EXISTS timescaledb;

-- Estado dos atuadores e da locomoção, publicado a 10 Hz.
CREATE TABLE atuadores (
    tempo              TIMESTAMPTZ NOT NULL,
    codigo_instancia   TEXT        NOT NULL,
    braco_esq_graus    REAL,
    braco_dir_graus    REAL,
    cabeca_pan_graus   REAL,
    cabeca_tilt_graus  REAL,
    vel_linear_ms      REAL,          -- velocidade linear (m/s)
    vel_angular_rads   REAL,          -- velocidade angular (rad/s)
    obstaculo_cm       REAL           -- distância ao obstáculo mais próximo
);
SELECT create_hypertable('atuadores', by_range('tempo', INTERVAL '1 hour'));
CREATE INDEX ON atuadores (codigo_instancia, tempo DESC);

-- Eventos de atividade, sem identificação da criança.
CREATE TABLE eventos_atividade (
    tempo             TIMESTAMPTZ NOT NULL,
    codigo_instancia  TEXT        NOT NULL,
    tipo              TEXT        NOT NULL CHECK (tipo IN
                        ('expressao', 'rotina_inicio', 'rotina_fim',
                         'toque_tablet', 'pictograma')),
    valor             TEXT,           -- ex.: 'alegre', id da rotina, id do pictograma
    duracao_ms        INTEGER
);
SELECT create_hypertable('eventos_atividade', by_range('tempo', INTERVAL '1 day'));
CREATE INDEX ON eventos_atividade (codigo_instancia, tipo, tempo DESC);

-- Compressão dos dados com mais de 1 dia.
ALTER TABLE atuadores SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'codigo_instancia',
    timescaledb.compress_orderby   = 'tempo DESC');
SELECT add_compression_policy('atuadores', INTERVAL '1 day');

ALTER TABLE eventos_atividade SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'codigo_instancia, tipo',
    timescaledb.compress_orderby   = 'tempo DESC');
SELECT add_compression_policy('eventos_atividade', INTERVAL '1 day');

-- Agregado por hora, mantido depois que os dados brutos expiram.
CREATE MATERIALIZED VIEW atuadores_1h
WITH (timescaledb.continuous) AS
SELECT time_bucket(INTERVAL '1 hour', tempo) AS hora,
       codigo_instancia,
       count(*)                AS amostras,
       avg(vel_linear_ms)      AS vel_linear_media,
       max(abs(vel_linear_ms)) AS vel_linear_max,
       min(obstaculo_cm)       AS obstaculo_min_cm,
       avg(cabeca_pan_graus)   AS cabeca_pan_media
FROM atuadores
GROUP BY hora, codigo_instancia
WITH NO DATA;
SELECT add_continuous_aggregate_policy('atuadores_1h',
    start_offset      => INTERVAL '3 hours',
    end_offset        => INTERVAL '1 hour',
    schedule_interval => INTERVAL '1 hour');

-- Retenção: dados brutos por 7 dias; agregados por 365 dias.
SELECT add_retention_policy('atuadores',         INTERVAL '7 days');
SELECT add_retention_policy('eventos_atividade', INTERVAL '7 days');
SELECT add_retention_policy('atuadores_1h',      INTERVAL '365 days');

-- Matriz de acesso (Tabela I do artigo), no nível do banco.
-- As senhas vêm do ambiente; ver 02_papeis.sh.
REVOKE ALL ON SCHEMA public FROM PUBLIC;
