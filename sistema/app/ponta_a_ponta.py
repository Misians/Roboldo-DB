"""Teste de ponta a ponta: robô simulado (10 Hz) -> broker MQTT (mTLS) ->
Serviço de Telemetria -> banco. Mede a latência até a gravação e a perda de mensagens."""
import argparse
import csv
import json
import os
import subprocess
import sys
import time

from estat import resumo


def rodar(backend, duracao):
    if os.path.exists("/tmp/svc_pronto"):
        os.remove("/tmp/svc_pronto")
    saida = f"/resultados/latencia_{backend}.csv"
    svc = subprocess.Popen([sys.executable, "servico_telemetria.py", "--backend", backend,
                            "--duracao", str(duracao + 5), "--saida", saida])
    while not os.path.exists("/tmp/svc_pronto"):
        time.sleep(0.1)
    robo = subprocess.run([sys.executable, "robo_simulado.py", "--duracao", str(duracao)],
                          capture_output=True, text=True, check=True)
    svc.wait()
    pub = json.loads(robo.stdout.strip().splitlines()[-1])
    lat = [(r["tipo"], int(r["seq"]), float(r["latencia_ms"])) for r in csv.DictReader(open(saida))]
    atu = [x for x in lat if x[0] == "atuadores"]
    ev = [x for x in lat if x[0] == "atividade"]
    return {"backend": backend, "duracao_s": duracao,
            "publicadas": pub["publicadas_atuadores"] + pub["publicados_eventos"],
            "gravadas": len(lat),
            "perdidas": pub["publicadas_atuadores"] - len({s for _, s, _ in atu})
                        + pub["publicados_eventos"] - len({s for _, s, _ in ev}),
            "latencia_ms": resumo([l for *_, l in lat])}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--duracao", type=float, default=600)
    ap.add_argument("--backends", nargs="+", default=["timescale", "influx"])
    a = ap.parse_args()
    res = [rodar(b, a.duracao) for b in a.backends]
    json.dump(res, open("/resultados/ponta_a_ponta.json", "w"), indent=2)
    print(json.dumps(res, indent=2))
