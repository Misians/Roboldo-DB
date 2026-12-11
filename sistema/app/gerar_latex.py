"""Gera, a partir de /resultados, os arquivos que o artigo inclui:
  latex/tab_desempenho.tex   tabela de carga, armazenamento e ponta a ponta
  latex/tab_privacidade.tex  tabela de RLS, pgcrypto e SQLCipher
  latex/cdf_<backend>.dat    curva de distribuição acumulada da latência
  latex/consultas.dat        mediana e p95 das consultas
  latex/ambiente.tex         descrição do hardware
Rodar de novo após os benchmarks no Raspberry Pi 5 atualiza o artigo."""
import csv
import json
import os
import statistics
from collections import defaultdict

R = "/resultados"
L = f"{R}/latex"
os.makedirs(L, exist_ok=True)
j = lambda n: json.load(open(f"{R}/{n}.json"))
br = lambda x, d=1: f"{x:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")
MB = 1024 * 1024

amb, carga, cons, priv, loc = j("ambiente"), j("carga"), j("consultas"), j("privacidade"), j("local")
pap = {p["backend"]: p for p in j("ponta_a_ponta")}
disco_influx = int(open(f"{R}/influx_disco_bytes.txt").read().split()[0])

# ------------------------------------------- recursos por contêiner e fase
rec = defaultdict(lambda: {"cpu": [], "mem": []})
# Na fase ponta a ponta, cada banco é medido só durante a própria execução de 10 min,
# que termina quando o seu CSV de latência é gravado (o amostrador da fase seguiu
# ativo depois dela e marcou amostras da carga como "ponta_a_ponta").
dur_pap = pap["timescale"].get("duracao_s", 600)
janela = {c: (os.path.getmtime(f"{R}/latencia_{b}.csv") - dur_pap, os.path.getmtime(f"{R}/latencia_{b}.csv"))
          for c, b in (("telemetria", "timescale"), ("influxdb", "influx"))}
for r in csv.DictReader(open(f"{R}/recursos.csv")):
    if not r["conteiner"].startswith("roboldo-"):
        continue                     # contêineres de outros projetos na mesma máquina
    try:
        cpu_v, mem_v = float(r["cpu_pct"]), float(r["mem_bytes"])
    except ValueError:               # '--' enquanto o contêiner inicia
        continue
    nome_c = r["conteiner"].replace("roboldo-", "").rsplit("-", 1)[0]
    if r["fase"] == "ponta_a_ponta":
        ini, fim = janela.get(nome_c, (0, float("inf")))
        if not ini <= float(r["quando"]) <= fim:
            continue
    k = (r["fase"], nome_c)
    rec[k]["cpu"].append(cpu_v)
    rec[k]["mem"].append(mem_v)
mem = lambda f, c: max(rec[(f, c)]["mem"] or [0]) / MB
cpu = lambda f, c: statistics.fmean(rec[(f, c)]["cpu"] or [0])

# ------------------------------------------------------------ ambiente
modelo = (amb.get("modelo") or f"{amb['arquitetura']}, {amb['cpus']} vCPUs").replace("_", r"\_")
open(f"{L}/ambiente.tex", "w").write(
    f"{modelo}, {br(amb['memoria_bytes'] / 1024**3)}~GB de RAM para o Docker {amb['docker']}")

# ---------------------------------------------------- tabela desempenho
ts, inf = carga["timescale"], carga["influx"]
la, li = pap["timescale"]["latencia_ms"], pap["influx"]["latencia_ms"]
linhas = [
    ("Vazão de inserção (mil linhas/s)", br(ts["linhas_por_s_gravacao"] / 1e3), br(inf["linhas_por_s_gravacao"] / 1e3)),
    ("Carga de 7 dias, com geração (s)", br(ts["tempo_total_s"], 0), br(inf["tempo_total_s"], 0)),
    ("Disco após a carga (MB)",
     f"{br(sum(ts['tamanho_antes_compressao'].values()) / MB, 0)} $\\to$ "
     f"{br(sum(ts['tamanho_apos_compressao'].values()) / MB, 0)}\\textsuperscript{{a}}",
     br(disco_influx / MB, 0)),
    ("Latência p50 / p95 (ms)", f"{br(la['p50'])} / {br(la['p95'])}", f"{br(li['p50'])} / {br(li['p95'])}"),
    ("Latência p99 / máx. (ms)", f"{br(la['p99'])} / {br(la['max'])}", f"{br(li['p99'])} / {br(li['max'])}"),
    ("Mensagens perdidas", f"{pap['timescale']['perdidas']} de {pap['timescale']['publicadas']:,}".replace(",", "."),
     f"{pap['influx']['perdidas']} de {pap['influx']['publicadas']:,}".replace(",", ".")),
    ("Memória máx. a 10 Hz (MB)", br(mem("ponta_a_ponta", "telemetria"), 0), br(mem("ponta_a_ponta", "influxdb"), 0)),
    ("CPU média a 10 Hz (\\%)", br(cpu("ponta_a_ponta", "telemetria")), br(cpu("ponta_a_ponta", "influxdb"))),
    ("Memória máx. na carga (MB)", br(mem("carga", "telemetria"), 0), br(mem("carga", "influxdb"), 0)),
]
with open(f"{L}/tab_desempenho.tex", "w") as f:
    for nome, a, b in linhas:
        f.write(f"{nome} & {a} & {b} \\\\\n")
    f.write("\\bottomrule\n")   # fecha aqui: \bottomrule logo após \input quebra o tabular

# --------------------------------------------------- tabela privacidade
m = lambda k: priv[k]
with open(f"{L}/tab_privacidade.tex", "w") as f:
    for nome, k in (("Rotinas, sem RLS (administrador)", "rotinas_sem_rls_ms"),
                    ("Rotinas, RLS como responsável", "rotinas_com_rls_responsavel_ms"),
                    ("Rotinas, RLS como robô", "rotinas_com_rls_robo_ms"),
                    ("Cadastro em texto claro", "insercao_texto_claro_ms"),
                    ("Cadastro cifrado (pgcrypto)", "insercao_pgcrypto_aes256_ms"),
                    ("Leitura decifrando 2 campos", "leitura_decifrando_2_campos_ms")):
        f.write(f"{nome} & {br(m(k)['p50'], 2)} & {br(m(k)['p95'], 2)} \\\\\n")
    s, c = loc["sqlite"], loc["sqlcipher"]
    f.write("\\midrule\n\\textbf{Robô} & \\textbf{SQLite} & \\textbf{SQLCipher} \\\\\n\\midrule\n")
    f.write(f"Transcrições (mil/s) & {br(s['insercao_transcricoes_por_s'] / 1e3)} & {br(c['insercao_transcricoes_por_s'] / 1e3)} \\\\\n")
    f.write(f"Áudios de 32 KB (por s) & {br(s['insercao_audios_por_s'], 0)} & {br(c['insercao_audios_por_s'], 0)} \\\\\n")
    f.write(f"Leitura p50 (ms) & {br(s['leitura_ms']['p50'], 2)} & {br(c['leitura_ms']['p50'], 2)} \\\\\n")
    f.write(f"Texto legível no arquivo & {'sim' if s['texto_legivel_no_arquivo'] else 'não'} & "
            f"{'sim' if c['texto_legivel_no_arquivo'] else 'não'} \\\\\n")
    f.write("\\bottomrule\n")

# -------------------------------------------------------- dados gráficos
for b in ("timescale", "influx"):
    v = sorted(float(r["latencia_ms"]) for r in csv.DictReader(open(f"{R}/latencia_{b}.csv")))
    n = len(v)
    with open(f"{L}/cdf_{b}.dat", "w") as f:
        f.write("ms pct\n")
        for i in range(0, 201):
            k = min(n - 1, round(i / 200 * (n - 1)))
            f.write(f"{max(v[k], 0.1):.3f} {100 * (k + 1) / n:.2f}\n")

with open(f"{L}/consultas.dat", "w") as f:
    f.write("q ts_p50 ts_p95 inf_p50 inf_p95\n")
    for i, nome in enumerate(k for k in cons if k.startswith("Q5_") or k[:2] in ("Q1", "Q2", "Q3", "Q4")):
        t, x = cons[nome]["timescale"]["ms"], cons[nome]["influx"]["ms"]
        f.write(f"{i + 1} {t['p50']:.3f} {t['p95']:.3f} {x['p50']:.3f} {x['p95']:.3f}\n")
    q5b = cons.get("Q5b_media_por_hora_7d_agregado_continuo", {}).get("timescale", {}).get("ms")
    if q5b:
        open(f"{L}/q5b.tex", "w").write(br(q5b["p50"], 2))
print("ok:", sorted(os.listdir(L)))
