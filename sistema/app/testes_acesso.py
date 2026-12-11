"""Verifica, no banco e no broker, a matriz de acesso da Tabela I.
Cada caso imprime OK ou FALHOU; o código de saída é o número de falhas."""
import json
import threading
import time

import psycopg

from comum import conn_telemetria, conn_privacidade, sessao, cliente_mqtt
from semear_privacidade import semear

falhas = 0


def caso(nome, esperado, fn):
    global falhas
    try:
        obtido = fn()
    except psycopg.errors.InsufficientPrivilege:
        obtido = "negado"
    ok = obtido == esperado
    falhas += not ok
    print(f"{'OK     ' if ok else 'FALHOU '} {nome}: esperado={esperado} obtido={obtido}")


def tel(papel, sql):
    with conn_telemetria(papel) as c, c.cursor() as cur:
        cur.execute(sql)
        r = cur.rowcount if cur.description is None else "permitido"
        c.rollback()
        return "permitido" if r is not None else r


def priv(perfil, uid, sql, args=()):
    with conn_privacidade() as c, c.cursor() as cur:
        if perfil:
            sessao(cur, perfil, uid)
        cur.execute(sql, args)
        n = cur.rowcount
        c.rollback()
        return n


print("== db_robot_telemetry")
ins = "INSERT INTO atuadores (tempo, codigo_instancia) VALUES (now(), 'rb-teste')"
caso("Serviço de Telemetria grava", "permitido", lambda: tel("svc_telemetria", ins))
caso("Serviço de Telemetria lê", "permitido", lambda: tel("svc_telemetria", "SELECT 1 FROM atuadores LIMIT 1"))
caso("Serviço de Telemetria não apaga", "negado", lambda: tel("svc_telemetria", "DELETE FROM atuadores"))
caso("Console Técnico lê", "permitido", lambda: tel("console_tecnico", "SELECT 1 FROM atuadores_1h LIMIT 1"))
caso("Console Técnico não grava", "negado", lambda: tel("console_tecnico", ins))

print("== db_robot_user_privacy (row-level security)")
ids, prof = semear(n_criancas=20, rotinas_por_crianca=2)
(cA, rA), (cB, rB) = ids[0], ids[1]
q = "SELECT id FROM usuarios_assistidos"
caso("Sem perfil na sessão não vê crianças", 0, lambda: priv(None, None, q))
caso("Responsável vê só a própria criança", 1, lambda: priv("responsavel", rA, q))
caso("Responsável não vê outra criança", 0,
     lambda: priv("responsavel", rA, q + " WHERE id = %s", (cB,)))
caso("Responsável não altera outra criança", 0,
     lambda: priv("responsavel", rA, "UPDATE usuarios_assistidos SET codigo_instancia = 'x' WHERE id = %s", (cB,)))
caso("Robô vê só a criança do seu código", 1, lambda: priv("robo", "rb-7f3a9c2e", q))
caso("Robô lê as rotinas da sua criança", 2, lambda: priv("robo", "rb-7f3a9c2e", "SELECT id FROM rotinas"))
caso("Robô não altera rotinas", 0, lambda: priv("robo", "rb-7f3a9c2e", "UPDATE rotinas SET ativa = false"))
caso("Profissional vê as 10 crianças vinculadas", 10, lambda: priv("profissional", prof, q))
caso("Agendador vê todas com consentimento", 20, lambda: priv("agendador", "", "SELECT id FROM rotinas") // 2)
caso("Responsável não lê a auditoria", 0, lambda: priv("responsavel", rA, "SELECT 1 FROM log_auditoria"))
caso("Encarregado lê a auditoria", True, lambda: priv("encarregado", "", "SELECT 1 FROM log_auditoria") > 0)
caso("Encarregado não vê dados das crianças", 0, lambda: priv("encarregado", "", q))
caso("API não apaga a auditoria", "negado", lambda: priv("encarregado", "", "DELETE FROM log_auditoria"))


def revogar_e_contar():
    with conn_privacidade() as c, c.cursor() as cur:
        sessao(cur, "responsavel", rA)
        cur.execute("UPDATE consentimentos SET revogado_em = now()"
                    " WHERE crianca_id = %s AND finalidade = 'relatorios_terapeuta'", (cA,))
        sessao(cur, "profissional", prof)
        cur.execute(q)
        n = cur.rowcount
        c.rollback()
        return n


caso("Revogar consentimento tira a criança do profissional", 9, revogar_e_contar)
def auditoria_registra():
    with conn_privacidade() as c, c.cursor() as cur:
        sessao(cur, "responsavel", rA)
        cur.execute("UPDATE rotinas SET ativa = false WHERE crianca_id = %s", (cA,))
        sessao(cur, "encarregado", "")
        cur.execute("SELECT 1 FROM log_auditoria WHERE perfil = 'responsavel' AND usuario_id = %s"
                    " AND operacao = 'UPDATE' AND tabela = 'rotinas'", (str(rA),))
        n = cur.rowcount
        c.rollback()
        return n


caso("Auditoria registra perfil, usuário e operação", 2, auditoria_registra)

print("== broker MQTT (ACL por prefixo)")
recebidas = []
svc = cliente_mqtt("svc_telemetria", "svc_teste")
pronto = threading.Event()
svc.on_connect = lambda cl, *_: cl.subscribe("roboldo/#", 1)
svc.on_subscribe = lambda *_: pronto.set()
svc.on_message = lambda _c, _u, m: recebidas.append(m.topic)
svc.connect("broker", 8883)
svc.loop_start()
pronto.wait(10)
rob = cliente_mqtt("rb-0d41b8aa")
con = threading.Event()
rob.on_connect = lambda *_: con.set()
rob.connect("broker", 8883)
rob.loop_start()
con.wait(10)
rob.publish("roboldo/rb-0d41b8aa/telemetria/atuadores", json.dumps({"x": 1}), qos=1).wait_for_publish()
rob.publish("roboldo/rb-7f3a9c2e/telemetria/atuadores", json.dumps({"x": 2}), qos=1).wait_for_publish()
time.sleep(2)
caso("Robô publica no próprio prefixo", True, lambda: "roboldo/rb-0d41b8aa/telemetria/atuadores" in recebidas)
caso("Robô não publica no prefixo de outro robô", False,
     lambda: "roboldo/rb-7f3a9c2e/telemetria/atuadores" in recebidas)
for cl in (svc, rob):
    cl.loop_stop()
    cl.disconnect()

print(f"\n{falhas} falha(s)")
raise SystemExit(falhas)
