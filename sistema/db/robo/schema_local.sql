-- Banco local do robô (SQLite + SQLCipher, AES-256 no arquivo inteiro).
-- Guarda a cópia do perfil e das rotinas para funcionar sem rede, as
-- transcrições e o áudio. Nada daqui é publicado por MQTT.
-- A chave vem do cofre de chaves do robô (PRAGMA key) ao abrir o banco.

PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

-- Cópia do perfil sensorial recebido do Serviço de Perfil e Privacidade.
CREATE TABLE IF NOT EXISTS perfil_local (
    id                      INTEGER PRIMARY KEY CHECK (id = 1),   -- uma criança por robô
    sensibilidade_som       INTEGER,
    sensibilidade_luz       INTEGER,
    sensibilidade_toque     INTEGER,
    gatilhos                TEXT NOT NULL DEFAULT '[]',          -- JSON
    estrategias_regulacao   TEXT NOT NULL DEFAULT '[]',
    pictogramas_preferidos  TEXT NOT NULL DEFAULT '[]',
    sincronizado_em         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rotinas_local (
    id           TEXT PRIMARY KEY,         -- mesmo UUID do servidor
    nome         TEXT NOT NULL,
    horario      TEXT NOT NULL,            -- HH:MM
    dias_semana  TEXT NOT NULL,            -- JSON, 0 = domingo
    passos       TEXT NOT NULL,            -- JSON
    ativa        INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS lembretes_local (
    id                TEXT PRIMARY KEY,
    rotina_id         TEXT NOT NULL REFERENCES rotinas_local(id) ON DELETE CASCADE,
    antecedencia_min  INTEGER NOT NULL
);

-- Transcrições de fala (só com consentimento 'gravacao_audio').
CREATE TABLE IF NOT EXISTS transcricoes (
    id         INTEGER PRIMARY KEY,
    inicio     TEXT NOT NULL,              -- ISO 8601
    fim        TEXT NOT NULL,
    falante    TEXT NOT NULL CHECK (falante IN ('crianca', 'robo')),
    texto      TEXT NOT NULL,
    confianca  REAL
);
CREATE INDEX IF NOT EXISTS transcricoes_inicio ON transcricoes (inicio);

-- Trechos de áudio (só com consentimento 'gravacao_audio').
CREATE TABLE IF NOT EXISTS audios (
    id              INTEGER PRIMARY KEY,
    transcricao_id  INTEGER REFERENCES transcricoes(id) ON DELETE SET NULL,
    inicio          TEXT NOT NULL,
    duracao_ms      INTEGER NOT NULL,
    formato         TEXT NOT NULL DEFAULT 'opus',
    dados           BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS audios_inicio ON audios (inicio);
