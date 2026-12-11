"""Configuração e conexões compartilhadas pelos serviços e benchmarks."""
import json
import os
import ssl
import time
import urllib.request

import psycopg
import paho.mqtt.client as mqtt

E = os.environ
INFLUX_URL = "http://influxdb:8181"
INFLUX_DB = "telemetria"


def conn_telemetria(papel="svc_telemetria", **kw):
    senhas = {"svc_telemetria": "SENHA_SVC_TELEMETRIA",
              "console_tecnico": "SENHA_CONSOLE_TECNICO",
              "admin_telemetria": "SENHA_ADMIN_TELEMETRIA"}
    return psycopg.connect(host="telemetria", dbname="db_robot_telemetry",
                           user=papel, password=E[senhas[papel]], **kw)


def conn_privacidade(admin=False, **kw):
    if admin:
        return psycopg.connect(host="privacidade", dbname="db_robot_user_privacy",
                               user="admin_privacidade",
                               password=E["SENHA_ADMIN_PRIVACIDADE"], **kw)
    return psycopg.connect(host="privacidade", dbname="db_robot_user_privacy",
                           user="api_privacidade", password=E["SENHA_API_PRIVACIDADE"], **kw)


def sessao(cur, perfil, usuario_id):
    """Identifica quem está pedindo (vale só para a transação corrente)."""
    cur.execute("SELECT set_config('app.perfil', %s, true),"
                " set_config('app.usuario_id', %s, true),"
                " set_config('app.chave_dados', %s, true)",
                (perfil, str(usuario_id), E["CHAVE_DADOS"]))


def cliente_mqtt(cn, client_id=None):
    """Cliente MQTT com TLS 1.3 e certificado próprio (mTLS)."""
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id or cn)
    ctx = ssl.create_default_context(cafile="/certs/ca.crt")
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.load_cert_chain(f"/certs/{cn}.crt", f"/certs/{cn}.key")
    c.tls_set_context(ctx)
    return c


def influx(caminho, corpo, tipo="text/plain"):
    dados = corpo if isinstance(corpo, bytes) else corpo.encode()
    req = urllib.request.Request(INFLUX_URL + caminho, data=dados,
                                 headers={"Content-Type": tipo}, method="POST")
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.read()


def influx_escrever(linhas):
    influx(f"/api/v3/write_lp?db={INFLUX_DB}&precision=nanosecond", "\n".join(linhas))


def influx_sql(q):
    corpo = json.dumps({"db": INFLUX_DB, "q": q, "format": "json"})
    return json.loads(influx("/api/v3/query_sql", corpo, "application/json") or b"[]")


def agora_ns():
    return time.time_ns()
