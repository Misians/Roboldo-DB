-- db_robot_user_privacy (PostgreSQL)
-- Único lugar onde existe a relação código de instância -> criança.
-- Dados identificáveis (nomes, contatos, data de nascimento) ficam cifrados com
-- pgcrypto; a chave é fornecida pelo Gerenciador de Chaves a cada sessão
-- (app.chave_dados) e nunca é gravada no banco.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- ---------------------------------------------------------------- pessoas
CREATE TABLE responsaveis (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    nome_cifrado    BYTEA NOT NULL,
    email_cifrado   BYTEA NOT NULL,
    telefone_cifrado BYTEA,
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE usuarios_assistidos (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    nome_cifrado         BYTEA NOT NULL,
    nascimento_cifrado   BYTEA NOT NULL,
    codigo_instancia     TEXT UNIQUE,      -- robô vinculado (código opaco)
    criado_em            TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE responsavel_crianca (
    responsavel_id  UUID NOT NULL REFERENCES responsaveis(id) ON DELETE CASCADE,
    crianca_id      UUID NOT NULL REFERENCES usuarios_assistidos(id) ON DELETE CASCADE,
    parentesco      TEXT NOT NULL,
    responsavel_legal BOOLEAN NOT NULL DEFAULT true,
    PRIMARY KEY (responsavel_id, crianca_id)
);

CREATE TABLE profissionais (
    id                     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    nome_cifrado           BYTEA NOT NULL,
    registro_profissional  TEXT,
    tipo                   TEXT NOT NULL CHECK (tipo IN ('terapeuta', 'educador'))
);

CREATE TABLE profissional_crianca (
    profissional_id UUID NOT NULL REFERENCES profissionais(id) ON DELETE CASCADE,
    crianca_id      UUID NOT NULL REFERENCES usuarios_assistidos(id) ON DELETE CASCADE,
    desde           DATE NOT NULL DEFAULT current_date,
    ate             DATE,
    PRIMARY KEY (profissional_id, crianca_id)
);

-- --------------------------------------------- consentimento (LGPD Art. 14)
CREATE TABLE termos_consentimento (
    id              SERIAL PRIMARY KEY,
    versao          TEXT NOT NULL UNIQUE,
    texto_sha256    TEXT NOT NULL,
    vigente_desde   DATE NOT NULL
);

CREATE TYPE finalidade_tratamento AS ENUM (
    'interacao',              -- uso do perfil e das rotinas pelo robô
    'telemetria',             -- envio de telemetria anonimizada
    'relatorios_terapeuta',   -- compartilhamento de relatórios com profissionais
    'gravacao_audio',         -- guarda de áudio e transcrições no robô
    'pesquisa_anonimizada'    -- exportação anonimizada para pesquisa
);

CREATE TABLE consentimentos (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    crianca_id      UUID NOT NULL REFERENCES usuarios_assistidos(id) ON DELETE CASCADE,
    responsavel_id  UUID NOT NULL REFERENCES responsaveis(id),
    finalidade      finalidade_tratamento NOT NULL,
    termo_id        INTEGER NOT NULL REFERENCES termos_consentimento(id),
    concedido_em    TIMESTAMPTZ NOT NULL DEFAULT now(),
    revogado_em     TIMESTAMPTZ,
    CHECK (revogado_em IS NULL OR revogado_em >= concedido_em)
);
-- No máximo um consentimento ativo por criança e finalidade.
CREATE UNIQUE INDEX consentimento_ativo
    ON consentimentos (crianca_id, finalidade) WHERE revogado_em IS NULL;

-- --------------------------------------------- perfil sensorial e rotinas
CREATE TABLE perfis_sensoriais (
    crianca_id              UUID PRIMARY KEY REFERENCES usuarios_assistidos(id) ON DELETE CASCADE,
    sensibilidade_som       SMALLINT CHECK (sensibilidade_som BETWEEN 1 AND 5),
    sensibilidade_luz       SMALLINT CHECK (sensibilidade_luz BETWEEN 1 AND 5),
    sensibilidade_toque     SMALLINT CHECK (sensibilidade_toque BETWEEN 1 AND 5),
    gatilhos                TEXT[] NOT NULL DEFAULT '{}',
    estrategias_regulacao   TEXT[] NOT NULL DEFAULT '{}',
    pictogramas_preferidos  TEXT[] NOT NULL DEFAULT '{}',
    atualizado_em           TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE rotinas (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    crianca_id   UUID NOT NULL REFERENCES usuarios_assistidos(id) ON DELETE CASCADE,
    nome         TEXT NOT NULL,
    horario      TIME NOT NULL,
    dias_semana  SMALLINT[] NOT NULL,      -- 0 = domingo ... 6 = sábado
    passos       JSONB NOT NULL,           -- sequência de passos com pictogramas
    ativa        BOOLEAN NOT NULL DEFAULT true
);
CREATE INDEX ON rotinas (crianca_id) WHERE ativa;

CREATE TABLE lembretes (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rotina_id         UUID NOT NULL REFERENCES rotinas(id) ON DELETE CASCADE,
    antecedencia_min  SMALLINT NOT NULL CHECK (antecedencia_min >= 0),
    canal             TEXT NOT NULL CHECK (canal IN ('robo', 'painel'))
);

-- ------------------------------------------------------------- auditoria
CREATE TABLE log_auditoria (
    id          BIGSERIAL PRIMARY KEY,
    quando      TIMESTAMPTZ NOT NULL DEFAULT now(),
    perfil      TEXT,          -- perfil da sessão (responsavel, profissional, ...)
    usuario_id  TEXT,          -- id do usuário do painel, nunca o nome
    operacao    TEXT NOT NULL,
    tabela      TEXT NOT NULL,
    registro    TEXT
);
CREATE INDEX ON log_auditoria (quando DESC);

CREATE FUNCTION registrar_auditoria() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    INSERT INTO log_auditoria (perfil, usuario_id, operacao, tabela, registro)
    VALUES (current_setting('app.perfil', true),
            current_setting('app.usuario_id', true),
            TG_OP, TG_TABLE_NAME,
            CASE WHEN TG_OP = 'DELETE' THEN to_jsonb(OLD) ->> 'id'
                 ELSE to_jsonb(NEW) ->> 'id' END);
    RETURN NULL;
END $$;

CREATE TRIGGER aud_usuarios_assistidos AFTER INSERT OR UPDATE OR DELETE ON usuarios_assistidos
    FOR EACH ROW EXECUTE FUNCTION registrar_auditoria();
CREATE TRIGGER aud_responsaveis AFTER INSERT OR UPDATE OR DELETE ON responsaveis
    FOR EACH ROW EXECUTE FUNCTION registrar_auditoria();
CREATE TRIGGER aud_consentimentos AFTER INSERT OR UPDATE OR DELETE ON consentimentos
    FOR EACH ROW EXECUTE FUNCTION registrar_auditoria();
CREATE TRIGGER aud_perfis AFTER INSERT OR UPDATE OR DELETE ON perfis_sensoriais
    FOR EACH ROW EXECUTE FUNCTION registrar_auditoria();
CREATE TRIGGER aud_rotinas AFTER INSERT OR UPDATE OR DELETE ON rotinas
    FOR EACH ROW EXECUTE FUNCTION registrar_auditoria();

-- --------------------------------------------- funções de apoio
-- Decifra um campo com a chave da sessão.
CREATE FUNCTION decifrar(dado BYTEA) RETURNS TEXT
LANGUAGE sql STABLE AS $$
    SELECT pgp_sym_decrypt(dado, current_setting('app.chave_dados'))
$$;

CREATE FUNCTION cifrar(texto TEXT) RETURNS BYTEA
LANGUAGE sql VOLATILE AS $$
    SELECT pgp_sym_encrypt(texto, current_setting('app.chave_dados'), 'cipher-algo=aes256')
$$;

-- Há consentimento ativo para a finalidade?
CREATE FUNCTION tem_consentimento(c UUID, f finalidade_tratamento) RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT EXISTS (SELECT 1 FROM consentimentos
                   WHERE crianca_id = c AND finalidade = f AND revogado_em IS NULL)
$$;
