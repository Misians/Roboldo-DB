"""Benchmarks dos bancos do Roboldo.

Fases (python bench.py <fase> ...):
  carga        carga de N dias de telemetria a 10 Hz (TimescaleDB e InfluxDB 3 Core)
  consultas    consultas típicas do Console Técnico e dos relatórios
  privacidade  custo do row-level security e da cifragem com pgcrypto
  local        SQLite puro x SQLite + SQLCipher no robô
Resultados brutos em /resultados/<fase>_*.csv e resumo em /resultados/<fase>.json.
"""
import argparse
import csv
import datetime as dt
import io
import json
import os
import random
import time

from comum import (conn_telemetria, conn_privacidade, sessao, influx_escrever,
                   influx_sql, influx, E, INFLUX_DB)
from estat import resumo
from gerador import serie
from robo_simulado import CAMPOS

ROBO = "rb-7f3a9c2e"
FIM_NS = (time.time_ns() // 1_000_000_000) * 1_000_000_000   # mesmo intervalo para os dois bancos
UTC = dt.timezone.utc
CAMPOS_SQL = ", ".join(CAMPOS)


def salvar(fase, resumo_fase, brutos=None, cab=None):
    json.dump(resumo_fase, open(f"/resultados/{fase}.json", "w"), indent=2, default=str)
    if brutos:
        with open(f"/resultados/{fase}_bruto.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(cab)
            w.writerows(brutos)
    print(json.dumps(resumo_fase, indent=2, default=str))


def iso(ns):
    return dt.datetime.fromtimestamp(ns / 1e9, UTC).isoformat()


# ------------------------------------------------------------------ carga
def lotes(dias, tam):
    n = int(dias * 86400 * 10)
    fim = FIM_NS
    inicio = fim - n * 100_000_000
    lote = []
    for item in serie(inicio, n):
        lote.append(item)
        if len(lote) == tam:
            yield lote
            lote = []
    if lote:
        yield lote


def carga_timescale(dias, tam):
    with conn_telemetria("admin_telemetria", autocommit=True) as c:
        c.execute("TRUNCATE atuadores, eventos_atividade")
    tempos, n_total = [], 0
    with conn_telemetria() as c, c.cursor() as cur:
        for lote in lotes(dias, tam):
            atu = io.StringIO()
            ev = io.StringIO()
            for t, a, e in lote:
                atu.write(f"{iso(t)}\t{ROBO}\t" + "\t".join(map(str, a)) + "\n")
                if e:
                    ev.write(f"{iso(t)}\t{ROBO}\t{e[0]}\t{e[1]}\t{e[2]}\n")
            t0 = time.perf_counter()
            with cur.copy(f"COPY atuadores (tempo, codigo_instancia, {CAMPOS_SQL}) FROM STDIN") as cp:
                cp.write(atu.getvalue())
            with cur.copy("COPY eventos_atividade (tempo, codigo_instancia, tipo, valor, duracao_ms)"
                          " FROM STDIN") as cp:
                cp.write(ev.getvalue())
            c.commit()
            tempos.append(time.perf_counter() - t0)
            n_total += len(lote)
    return tempos, n_total


def carga_influx(dias, tam):
    tempos, n_total = [], 0
    for lote in lotes(dias, tam):
        linhas = []
        for t, a, e in lote:
            linhas.append(f"atuadores,codigo_instancia={ROBO} " +
                          ",".join(f"{k}={v}" for k, v in zip(CAMPOS, a)) + f" {t}")
            if e:
                linhas.append(f"eventos_atividade,codigo_instancia={ROBO},tipo={e[0]} "
                              f"valor=\"{e[1]}\",duracao_ms={e[2]}i {t}")
        corpo = "\n".join(linhas)
        t0 = time.perf_counter()
        influx_escrever([corpo])
        tempos.append(time.perf_counter() - t0)
        n_total += len(lote)
    return tempos, n_total


def tamanhos_timescale():
    with conn_telemetria("admin_telemetria") as c, c.cursor() as cur:
        cur.execute("SELECT hypertable_size('atuadores'), hypertable_size('eventos_atividade')")
        return dict(zip(["atuadores_bytes", "eventos_bytes"], cur.fetchone()))


def fase_carga(a):
    res, brutos = {"dias": a.dias, "amostras": int(a.dias * 864000), "lote": a.lote}, []
    for nome, fn in (("timescale", carga_timescale), ("influx", carga_influx)):
        if nome not in a.backends:
            continue
        t0 = time.perf_counter()
        tempos, n = fn(a.dias, a.lote)
        total = time.perf_counter() - t0
        tx = [a.lote / t for t in tempos]
        res[nome] = {"linhas": n, "tempo_total_s": total,
                     "tempo_gravacao_s": sum(tempos),
                     "linhas_por_s_gravacao": n / sum(tempos),
                     "linhas_por_s_lote": resumo(tx)}
        brutos += [(nome, i, t) for i, t in enumerate(tempos)]
    if "timescale" in a.backends:
        res["timescale"]["tamanho_antes_compressao"] = tamanhos_timescale()
        with conn_telemetria("admin_telemetria", autocommit=True) as c:
            t0 = time.perf_counter()
            c.execute("SELECT count(compress_chunk(ch, true)) FROM show_chunks('atuadores', older_than => INTERVAL '1 day') ch")
            c.execute("SELECT count(compress_chunk(ch, true)) FROM show_chunks('eventos_atividade', older_than => INTERVAL '1 day') ch")
            res["timescale"]["tempo_compressao_s"] = time.perf_counter() - t0
            c.execute("CALL refresh_continuous_aggregate('atuadores_1h', NULL, NULL)")
        res["timescale"]["tamanho_apos_compressao"] = tamanhos_timescale()
    salvar("carga", res, brutos, ["backend", "lote", "segundos"])


# ------------------------------------------------------------- consultas
def consultas(fim):
    h1, d1, d7 = fim - dt.timedelta(hours=1), fim - dt.timedelta(days=1), fim - dt.timedelta(days=7)
    s60 = fim - dt.timedelta(seconds=60)
    f = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "Q1_ultimo_estado": (
            f"SELECT * FROM atuadores WHERE codigo_instancia = '{ROBO}' ORDER BY tempo DESC LIMIT 1",
            f"SELECT * FROM atuadores WHERE codigo_instancia = '{ROBO}' ORDER BY time DESC LIMIT 1"),
        "Q2_ultimos_60s": (
            f"SELECT * FROM atuadores WHERE codigo_instancia = '{ROBO}' AND tempo >= '{f(s60)}'",
            f"SELECT * FROM atuadores WHERE codigo_instancia = '{ROBO}' AND time >= '{f(s60)}'"),
        "Q3_media_por_minuto_1h": (
            f"SELECT time_bucket('1 minute', tempo) m, avg(vel_linear_ms), min(obstaculo_cm) FROM atuadores"
            f" WHERE codigo_instancia = '{ROBO}' AND tempo >= '{f(h1)}' GROUP BY m ORDER BY m",
            f"SELECT date_bin(INTERVAL '1 minute', time) m, avg(vel_linear_ms), min(obstaculo_cm) FROM atuadores"
            f" WHERE codigo_instancia = '{ROBO}' AND time >= '{f(h1)}' GROUP BY m ORDER BY m"),
        "Q4_eventos_por_tipo_24h": (
            f"SELECT tipo, count(*) FROM eventos_atividade WHERE codigo_instancia = '{ROBO}'"
            f" AND tempo >= '{f(d1)}' GROUP BY tipo",
            f"SELECT tipo, count(*) FROM eventos_atividade WHERE codigo_instancia = '{ROBO}'"
            f" AND time >= '{f(d1)}' GROUP BY tipo"),
        "Q5_media_por_hora_7d": (
            f"SELECT time_bucket('1 hour', tempo) h, avg(vel_linear_ms), min(obstaculo_cm) FROM atuadores"
            f" WHERE codigo_instancia = '{ROBO}' AND tempo >= '{f(d7)}' GROUP BY h ORDER BY h",
            f"SELECT date_bin(INTERVAL '1 hour', time) h, avg(vel_linear_ms), min(obstaculo_cm) FROM atuadores"
            f" WHERE codigo_instancia = '{ROBO}' AND time >= '{f(d7)}' GROUP BY h ORDER BY h"),
        "Q5b_media_por_hora_7d_agregado_continuo": (
            f"SELECT hora, vel_linear_media, obstaculo_min_cm FROM atuadores_1h"
            f" WHERE codigo_instancia = '{ROBO}' AND hora >= '{f(d7)}' ORDER BY hora", None),
    }


def fase_consultas(a):
    res, brutos = {"repeticoes": a.reps, "aquecimento": 3}, []
    with conn_telemetria("console_tecnico") as c, c.cursor() as cur:
        # janela ancorada no fim da carga (mesmo FIM para os dois bancos), não em now()
        cur.execute("SELECT max(tempo) FROM atuadores")
        fim = cur.fetchone()[0] + dt.timedelta(milliseconds=1)
        res["fim"] = fim.isoformat()
        for nome, (sql_ts, sql_inf) in consultas(fim).items():
            for alvo, sql in (("timescale", sql_ts), ("influx", sql_inf)):
                if sql is None or alvo not in a.backends:
                    continue
                tempos = []
                for i in range(a.reps + 3):
                    t0 = time.perf_counter()
                    if alvo == "timescale":
                        cur.execute(sql)
                        linhas = len(cur.fetchall())
                    else:
                        linhas = len(influx_sql(sql))
                    ms = (time.perf_counter() - t0) * 1000
                    if i >= 3:
                        tempos.append(ms)
                        brutos.append((nome, alvo, i - 3, ms))
                res.setdefault(nome, {})[alvo] = {"linhas": linhas, "ms": resumo(tempos)}
    salvar("consultas", res, brutos, ["consulta", "backend", "rep", "ms"])


# ----------------------------------------------------------- privacidade
def fase_privacidade(a):
    from semear_privacidade import semear
    t0 = time.perf_counter()
    ids, prof = semear(n_criancas=a.criancas)
    res = {"criancas": a.criancas, "tempo_semear_s": time.perf_counter() - t0}
    rnd = random.Random(3)
    brutos = []

    def medir(nome, fn, reps=a.reps):
        v = []
        for i in range(reps + 3):
            t0 = time.perf_counter()
            fn()
            if i >= 3:
                v.append((time.perf_counter() - t0) * 1000)
        brutos.extend((nome, i, x) for i, x in enumerate(v))
        res[nome] = resumo(v)

    q_rot = "SELECT r.nome, r.horario, r.passos FROM rotinas r WHERE r.crianca_id = %s AND r.ativa"
    with conn_privacidade(admin=True) as adm, adm.cursor() as ca, \
         conn_privacidade() as api, api.cursor() as cp:
        ca.execute("SELECT set_config('app.chave_dados', %s, false)", (E["CHAVE_DADOS"],))

        def sem_rls():
            ca.execute(q_rot, (rnd.choice(ids)[0],))
            ca.fetchall()

        def com_rls():
            cri, resp = rnd.choice(ids)
            sessao(cp, "responsavel", resp)
            cp.execute(q_rot, (cri,))
            cp.fetchall()
            api.commit()

        def robo_rls():
            sessao(cp, "robo", ROBO)
            cp.execute("SELECT r.nome FROM rotinas r")
            cp.fetchall()
            api.commit()

        def cadastro_claro():
            ca.execute("INSERT INTO bench_claro VALUES (%s, %s)", ("Nome Teste", "2019-05-04"))

        def cadastro_cifrado():
            ca.execute("INSERT INTO bench_cifrado VALUES (cifrar(%s), cifrar(%s))", ("Nome Teste", "2019-05-04"))

        def ler_decifrado():
            ca.execute("SELECT decifrar(nome_cifrado), decifrar(nascimento_cifrado)"
                       " FROM usuarios_assistidos WHERE id = %s", (rnd.choice(ids)[0],))
            ca.fetchall()

        medir("rotinas_sem_rls_ms", sem_rls)
        medir("rotinas_com_rls_responsavel_ms", com_rls)
        medir("rotinas_com_rls_robo_ms", robo_rls)
        ca.execute("CREATE TEMP TABLE bench_claro (nome TEXT, nascimento TEXT)")
        ca.execute("CREATE TEMP TABLE bench_cifrado (nome BYTEA, nascimento BYTEA)")
        medir("insercao_texto_claro_ms", cadastro_claro)
        medir("insercao_pgcrypto_aes256_ms", cadastro_cifrado)
        medir("leitura_decifrando_2_campos_ms", ler_decifrado)
        adm.rollback()
    salvar("privacidade", res, brutos, ["medida", "rep", "ms"])


# ----------------------------------------------------------------- local
def fase_local(a):
    import sqlite3
    import sqlcipher3
    esquema = open("/db_robo/schema_local.sql").read()
    rnd = random.Random(5)
    audio = bytes(rnd.getrandbits(8) for _ in range(32 * 1024))   # ~2 s de Opus a 128 kbit/s
    res, brutos = {"transcricoes": a.transcricoes, "audios": a.audios, "audio_bytes": len(audio)}, []
    for nome, mod in (("sqlite", sqlite3), ("sqlcipher", sqlcipher3)):
        arq = f"/tmp/robo_{nome}.db"
        for sufixo in ("", "-wal", "-shm"):
            if os.path.exists(arq + sufixo):
                os.remove(arq + sufixo)
        c = mod.connect(arq)
        if nome == "sqlcipher":
            c.execute(f"PRAGMA key = \"x'{E['CHAVE_ROBO']}{E['CHAVE_ROBO']}'\"")   # chave de 256 bits
        c.executescript(esquema)
        r = {}
        t0 = time.perf_counter()
        for i in range(0, a.transcricoes, 100):
            with c:
                c.executemany("INSERT INTO transcricoes (inicio, fim, falante, texto, confianca)"
                              " VALUES (?, ?, ?, ?, ?)",
                              [(f"2026-12-09T10:{j // 600 % 60:02d}:{j // 10 % 60:02d}",
                                f"2026-12-09T10:{j // 600 % 60:02d}:{j // 10 % 60:02d}",
                                "crianca" if j % 2 else "robo",
                                "vamos escovar os dentes agora " * 2, 0.9) for j in range(i, i + 100)])
        r["insercao_transcricoes_por_s"] = a.transcricoes / (time.perf_counter() - t0)
        t0 = time.perf_counter()
        for i in range(a.audios):
            with c:
                c.execute("INSERT INTO audios (transcricao_id, inicio, duracao_ms, dados) VALUES (?, ?, ?, ?)",
                          (i + 1, "2026-12-09T10:00:00", 2000, audio))
        r["insercao_audios_por_s"] = a.audios / (time.perf_counter() - t0)
        v = []
        for i in range(a.reps + 3):
            t0 = time.perf_counter()
            c.execute("SELECT texto FROM transcricoes ORDER BY inicio DESC LIMIT 200").fetchall()
            c.execute("SELECT dados FROM audios WHERE id = ?", (rnd.randint(1, a.audios),)).fetchone()
            if i >= 3:
                v.append((time.perf_counter() - t0) * 1000)
        brutos += [(nome, i, x) for i, x in enumerate(v)]
        r["leitura_ms"] = resumo(v)
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        c.close()
        r["arquivo_bytes"] = os.path.getsize(arq)
        r["texto_legivel_no_arquivo"] = b"escovar os dentes" in open(arq, "rb").read()
        res[nome] = r
    salvar("local", res, brutos, ["banco", "rep", "ms"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("fase", choices=["carga", "consultas", "privacidade", "local"])
    ap.add_argument("--backends", nargs="+", default=["timescale", "influx"])
    ap.add_argument("--dias", type=float, default=7)
    ap.add_argument("--lote", type=int, default=10_000)
    ap.add_argument("--reps", type=int, default=30)
    ap.add_argument("--criancas", type=int, default=1000)
    ap.add_argument("--transcricoes", type=int, default=10_000)
    ap.add_argument("--audios", type=int, default=500)
    a = ap.parse_args()
    {"carga": fase_carga, "consultas": fase_consultas,
     "privacidade": fase_privacidade, "local": fase_local}[a.fase](a)
