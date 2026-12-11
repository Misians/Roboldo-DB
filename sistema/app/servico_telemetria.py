"""Serviço de Telemetria: assina os tópicos dos robôs e grava no banco de telemetria
(TimescaleDB ou InfluxDB 3 Core). Grava em lotes a cada 100 ms e registra, por mensagem,
a latência entre a publicação no robô e a confirmação da gravação no banco."""
import argparse
import csv
import json
import queue
import threading
import time

from comum import cliente_mqtt, conn_telemetria, influx_escrever, agora_ns
from robo_simulado import CAMPOS

SQL_ATU = ("INSERT INTO atuadores (tempo, codigo_instancia, " + ", ".join(CAMPOS) +
           ") VALUES (to_timestamp(%s / 1e9), %s" + ", %s" * len(CAMPOS) + ")")
SQL_EV = ("INSERT INTO eventos_atividade (tempo, codigo_instancia, tipo, valor, duracao_ms)"
          " VALUES (to_timestamp(%s / 1e9), %s, %s, %s, %s)")


class Timescale:
    def __init__(self):
        self.c = conn_telemetria()

    def gravar(self, lote):
        with self.c.cursor() as cur:
            atu = [(m["t"], cod, *[m[k] for k in CAMPOS]) for cod, tipo, m in lote if tipo == "atuadores"]
            ev = [(m["t"], cod, m["tipo"], m["valor"], m["duracao_ms"]) for cod, tipo, m in lote if tipo == "atividade"]
            if atu:
                cur.executemany(SQL_ATU, atu)
            if ev:
                cur.executemany(SQL_EV, ev)
        self.c.commit()


class Influx:
    def gravar(self, lote):
        linhas = []
        for cod, tipo, m in lote:
            if tipo == "atuadores":
                campos = ",".join(f"{k}={m[k]}" for k in CAMPOS)
                linhas.append(f"atuadores,codigo_instancia={cod} {campos} {m['t']}")
            else:
                linhas.append(f"eventos_atividade,codigo_instancia={cod},tipo={m['tipo']} "
                              f"valor=\"{m['valor']}\",duracao_ms={m['duracao_ms']}i {m['t']}")
        influx_escrever(linhas)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=["timescale", "influx"], default="timescale")
    ap.add_argument("--duracao", type=float, default=60)
    ap.add_argument("--saida", default=None, help="CSV com a latência de cada mensagem")
    a = ap.parse_args()

    banco = Timescale() if a.backend == "timescale" else Influx()
    fila = queue.Queue()

    def ao_receber(_c, _u, msg):
        partes = msg.topic.split("/")          # roboldo/<codigo>/<grupo>/<tipo>
        fila.put((partes[1], partes[3], json.loads(msg.payload)))

    c = cliente_mqtt("svc_telemetria")
    c.on_message = ao_receber
    c.on_connect = lambda cl, *_: cl.subscribe([("roboldo/+/telemetria/#", 1),
                                                ("roboldo/+/eventos/#", 1)])
    pronto = threading.Event()
    c.on_subscribe = lambda *_: pronto.set()
    c.connect("broker", 8883)
    c.loop_start()
    if not pronto.wait(10):
        raise SystemExit("sem inscrição no broker")
    open("/tmp/svc_pronto", "w").close()   # sinal para o robô começar

    registros, fim = [], time.time() + a.duracao
    while time.time() < fim or not fila.empty():
        time.sleep(0.1)
        lote = []
        while not fila.empty():
            lote.append(fila.get())
        if not lote:
            continue
        banco.gravar(lote)
        t_commit = agora_ns()
        registros += [(tipo, m["seq"], (t_commit - m["t"]) / 1e6) for _, tipo, m in lote]
    if a.saida:
        with open(a.saida, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["tipo", "seq", "latencia_ms"])
            w.writerows(registros)
    print(json.dumps({"recebidas": len(registros)}))
    c.disconnect()
    try:
        c.loop_stop()
    except AttributeError:   # a thread do paho já tinha terminado
        pass


if __name__ == "__main__":
    main()
