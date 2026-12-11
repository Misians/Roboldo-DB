-- Matriz de acesso do db_robot_user_privacy.
-- Só o Serviço de Perfil e Privacidade se conecta ao banco, com o papel
-- api_privacidade (sem BYPASSRLS). Os demais sistemas da Tabela I acessam
-- por meio da API desse serviço, que identifica quem pede em cada transação:
--   SET LOCAL app.perfil     = 'responsavel' | 'profissional' | 'robo'
--                            | 'agendador'  | 'encarregado'
--   SET LOCAL app.usuario_id = <id do usuário ou código de instância do robô>
-- As políticas abaixo decidem, linha a linha, o que cada perfil enxerga.

-- Crianças que o perfil da sessão pode ver.
CREATE FUNCTION criancas_visiveis() RETURNS UUID[]
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public AS $$
DECLARE
    p   TEXT := current_setting('app.perfil', true);
    u   TEXT := current_setting('app.usuario_id', true);
    res UUID[];
BEGIN
    IF p = 'responsavel' THEN
        SELECT array_agg(crianca_id) INTO res
        FROM responsavel_crianca WHERE responsavel_id = u::uuid;
    ELSIF p = 'profissional' THEN
        -- só com vínculo ativo e consentimento para relatórios
        SELECT array_agg(pc.crianca_id) INTO res
        FROM profissional_crianca pc
        WHERE pc.profissional_id = u::uuid
          AND (pc.ate IS NULL OR pc.ate >= current_date)
          AND tem_consentimento(pc.crianca_id, 'relatorios_terapeuta');
    ELSIF p = 'robo' THEN
        -- o robô só vê a criança vinculada ao seu código, com consentimento
        SELECT array_agg(id) INTO res
        FROM usuarios_assistidos
        WHERE codigo_instancia = u AND tem_consentimento(id, 'interacao');
    ELSIF p = 'agendador' THEN
        -- Agendador de Lembretes: todas com consentimento para interação
        SELECT array_agg(id) INTO res
        FROM usuarios_assistidos WHERE tem_consentimento(id, 'interacao');
    END IF;
    RETURN coalesce(res, '{}');
END $$;

CREATE FUNCTION perfil() RETURNS TEXT LANGUAGE sql STABLE AS
$$ SELECT current_setting('app.perfil', true) $$;

-- ----------------------------------------------------------------- papel
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'api_privacidade') THEN
        CREATE ROLE api_privacidade LOGIN NOBYPASSRLS;
    END IF;
END $$;
GRANT USAGE ON SCHEMA public TO api_privacidade;
GRANT SELECT, INSERT, UPDATE, DELETE ON
    responsaveis, usuarios_assistidos, responsavel_crianca, profissionais,
    profissional_crianca, consentimentos, perfis_sensoriais, rotinas, lembretes
    TO api_privacidade;
GRANT SELECT ON termos_consentimento, log_auditoria TO api_privacidade;
GRANT EXECUTE ON FUNCTION decifrar(BYTEA), cifrar(TEXT), tem_consentimento(UUID, finalidade_tratamento),
    criancas_visiveis(), perfil() TO api_privacidade;

-- ------------------------------------------------------- ativar RLS
ALTER TABLE usuarios_assistidos  ENABLE ROW LEVEL SECURITY;
ALTER TABLE responsaveis         ENABLE ROW LEVEL SECURITY;
ALTER TABLE responsavel_crianca  ENABLE ROW LEVEL SECURITY;
ALTER TABLE profissionais        ENABLE ROW LEVEL SECURITY;
ALTER TABLE profissional_crianca ENABLE ROW LEVEL SECURITY;
ALTER TABLE consentimentos       ENABLE ROW LEVEL SECURITY;
ALTER TABLE perfis_sensoriais    ENABLE ROW LEVEL SECURITY;
ALTER TABLE rotinas              ENABLE ROW LEVEL SECURITY;
ALTER TABLE lembretes            ENABLE ROW LEVEL SECURITY;
ALTER TABLE log_auditoria        ENABLE ROW LEVEL SECURITY;

-- ---------------------------------------------------- políticas
-- Criança: leitura por quem tem acesso; alteração só pelo responsável.
CREATE POLICY ler ON usuarios_assistidos FOR SELECT
    USING (id = ANY ((SELECT criancas_visiveis())::uuid[]));
CREATE POLICY alterar ON usuarios_assistidos FOR UPDATE
    USING ((SELECT perfil()) = 'responsavel' AND id = ANY ((SELECT criancas_visiveis())::uuid[]));

-- Responsável: vê o próprio cadastro.
CREATE POLICY proprio ON responsaveis FOR ALL
    USING ((SELECT perfil()) = 'responsavel' AND id::text = current_setting('app.usuario_id', true));

CREATE POLICY vinculo ON responsavel_crianca FOR SELECT
    USING ((SELECT perfil()) = 'responsavel' AND responsavel_id::text = current_setting('app.usuario_id', true));

-- Profissional: vê o próprio cadastro; o responsável vê os profissionais da criança.
CREATE POLICY ler ON profissionais FOR SELECT
    USING (((SELECT perfil()) = 'profissional' AND id::text = current_setting('app.usuario_id', true))
        OR ((SELECT perfil()) = 'responsavel' AND id IN (
               SELECT profissional_id FROM profissional_crianca
               WHERE crianca_id = ANY ((SELECT criancas_visiveis())::uuid[]))));
CREATE POLICY ler ON profissional_crianca FOR SELECT
    USING (crianca_id = ANY ((SELECT criancas_visiveis())::uuid[]));
CREATE POLICY gerir ON profissional_crianca FOR ALL
    USING ((SELECT perfil()) = 'responsavel' AND crianca_id = ANY ((SELECT criancas_visiveis())::uuid[]));

-- Consentimento: o responsável concede e revoga; o encarregado audita.
CREATE POLICY responsavel ON consentimentos FOR ALL
    USING ((SELECT perfil()) = 'responsavel' AND crianca_id = ANY ((SELECT criancas_visiveis())::uuid[]))
    WITH CHECK ((SELECT perfil()) = 'responsavel' AND crianca_id = ANY ((SELECT criancas_visiveis())::uuid[])
                AND responsavel_id::text = current_setting('app.usuario_id', true));
CREATE POLICY encarregado ON consentimentos FOR SELECT
    USING ((SELECT perfil()) = 'encarregado');

-- Perfil sensorial e rotinas: leitura por quem vê a criança; escrita pelo responsável.
CREATE POLICY ler ON perfis_sensoriais FOR SELECT
    USING (crianca_id = ANY ((SELECT criancas_visiveis())::uuid[]));
CREATE POLICY escrever ON perfis_sensoriais FOR ALL
    USING ((SELECT perfil()) = 'responsavel' AND crianca_id = ANY ((SELECT criancas_visiveis())::uuid[]));

CREATE POLICY ler ON rotinas FOR SELECT
    USING (crianca_id = ANY ((SELECT criancas_visiveis())::uuid[]));
CREATE POLICY escrever ON rotinas FOR ALL
    USING ((SELECT perfil()) = 'responsavel' AND crianca_id = ANY ((SELECT criancas_visiveis())::uuid[]));

CREATE POLICY ler ON lembretes FOR SELECT
    USING (rotina_id IN (SELECT id FROM rotinas));   -- herda a política de rotinas
CREATE POLICY escrever ON lembretes FOR ALL
    USING ((SELECT perfil()) = 'responsavel' AND rotina_id IN (SELECT id FROM rotinas));

-- Auditoria: só o encarregado lê; ninguém altera (o gatilho grava como dono).
CREATE POLICY encarregado ON log_auditoria FOR SELECT
    USING ((SELECT perfil()) = 'encarregado');
