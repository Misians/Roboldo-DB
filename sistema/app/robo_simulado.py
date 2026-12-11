"""Robô simulado: publica a telemetria dos atuadores a 10 Hz e os eventos de atividade.
Só o código de instância opaco aparece nos tópicos e nas mensagens."""
import argparse
import json
import random
import threading
import time

from comum import cliente_mqtt, agora_ns
from gerador import amostra_atuadores, evento

CAMPOS = ["braco_esq_graus", "braco_dir_graus", "cabeca_pan_graus", "cabeca_tilt_graus",
          "vel_linear_ms", "vel_angular_rads", "obstaculo_cm"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--codigo", default="rb-7f3a9c2e")
    ap.add_argument("--duracao", type=float, default=60, help="segundos")
    ap.add_argument("--hz", type=float, default=10)
    a = ap.parse_args()

    c = cliente_mqtt(a.codigo)
    conectado = threading.Event()
    c.on_connect = lambda *_: conectado.set()
    c.connect("broker", 8883)
    c.loop_start()
    if not conectado.wait(10):
        raise SystemExit("sem conexão com o broker")
    base = f"roboldo/{a.codigo}"
    rnd = random.Random(7)
    periodo = 1 / a.hz
    n = int(a.duracao * a.hz)
    prox = time.perf_counter()
    seq_ev = 0
    for i in range(n):
        msg = dict(zip(CAMPOS, amostra_atuadores(i, rnd)), seq=i, t=agora_ns())
        c.publish(f"{base}/telemetria/atuadores", json.dumps(msg), qos=1)
        if rnd.random() < 0.01:
            tipo, valor, dur = evento(rnd)
            c.publish(f"{base}/eventos/atividade", json.dumps(
                {"seq": seq_ev, "t": agora_ns(), "tipo": tipo, "valor": valor,
                 "duracao_ms": dur}), qos=1)
            seq_ev += 1
        prox += periodo
        espera = prox - time.perf_counter()
        if espera > 0:
            time.sleep(espera)
    time.sleep(1)
    c.loop_stop()
    c.disconnect()
    print(json.dumps({"publicadas_atuadores": n, "publicados_eventos": seq_ev}))


if __name__ == "__main__":
    main()
