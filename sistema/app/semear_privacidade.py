"""Popula o db_robot_user_privacy com dados fictícios (sem pessoas reais)."""
import json
import random

from comum import conn_privacidade, E


def semear(n_criancas=1000, rotinas_por_crianca=5, semente=1):
    rnd = random.Random(semente)
    with conn_privacidade(admin=True) as c, c.cursor() as cur:
        cur.execute("SELECT set_config('app.chave_dados', %s, false)", (E["CHAVE_DADOS"],))
        cur.execute("TRUNCATE responsaveis, usuarios_assistidos, profissionais, termos_consentimento,"
                    " log_auditoria RESTART IDENTITY CASCADE")
        cur.execute("INSERT INTO termos_consentimento (versao, texto_sha256, vigente_desde)"
                    " VALUES ('1.0', repeat('0', 64), '2026-01-01') RETURNING id")
        termo = cur.fetchone()[0]
        cur.execute("INSERT INTO profissionais (nome_cifrado, tipo) VALUES (cifrar('Profissional 1'), 'terapeuta')"
                    " RETURNING id")
        prof = cur.fetchone()[0]
        ids = []
        for i in range(n_criancas):
            cur.execute("INSERT INTO usuarios_assistidos (nome_cifrado, nascimento_cifrado, codigo_instancia)"
                        " VALUES (cifrar(%s), cifrar(%s), %s) RETURNING id",
                        (f"Criança {i}", f"2019-{rnd.randint(1, 12):02d}-{rnd.randint(1, 28):02d}",
                         "rb-7f3a9c2e" if i == 0 else "rb-0d41b8aa" if i == 1 else f"rb-{i:08x}"))
            cri = cur.fetchone()[0]
            cur.execute("INSERT INTO responsaveis (nome_cifrado, email_cifrado) VALUES"
                        " (cifrar(%s), cifrar(%s)) RETURNING id", (f"Responsável {i}", f"r{i}@exemplo.org"))
            resp = cur.fetchone()[0]
            cur.execute("INSERT INTO responsavel_crianca VALUES (%s, %s, 'mãe', true)", (resp, cri))
            for f in ("interacao", "telemetria", "relatorios_terapeuta"):
                cur.execute("INSERT INTO consentimentos (crianca_id, responsavel_id, finalidade, termo_id)"
                            " VALUES (%s, %s, %s, %s)", (cri, resp, f, termo))
            cur.execute("INSERT INTO perfis_sensoriais (crianca_id, sensibilidade_som, sensibilidade_luz,"
                        " sensibilidade_toque, gatilhos) VALUES (%s, %s, %s, %s, %s)",
                        (cri, rnd.randint(1, 5), rnd.randint(1, 5), rnd.randint(1, 5), ["barulho alto"]))
            for r in range(rotinas_por_crianca):
                cur.execute("INSERT INTO rotinas (crianca_id, nome, horario, dias_semana, passos)"
                            " VALUES (%s, %s, %s, %s, %s)",
                            (cri, f"rotina {r}", f"{7 + 2 * r:02d}:00", [1, 2, 3, 4, 5],
                             json.dumps([{"passo": k, "pictograma": f"pic-{k:03d}"} for k in range(4)])))
            if i < 10:
                cur.execute("INSERT INTO profissional_crianca (profissional_id, crianca_id) VALUES (%s, %s)",
                            (prof, cri))
            ids.append((cri, resp))
        c.commit()
    return ids, prof
