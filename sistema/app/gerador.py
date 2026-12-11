"""Dados sintéticos de telemetria, determinísticos (mesma semente = mesmos dados)."""
import math
import random

TIPOS = ["expressao", "rotina_inicio", "rotina_fim", "toque_tablet", "pictograma"]
EXPRESSOES = ["alegre", "triste", "surpreso", "medo", "raiva", "nojo", "neutro"]


def amostra_atuadores(i, rnd):
    """Amostra i a 10 Hz: movimentos suaves dos servos e da base, com ruído."""
    t = i / 10.0
    return (
        round(45 + 40 * math.sin(t / 3.0) + rnd.gauss(0, 1), 2),        # braço esq.
        round(45 + 40 * math.sin(t / 3.0 + 1.2) + rnd.gauss(0, 1), 2),  # braço dir.
        round(30 * math.sin(t / 7.0) + rnd.gauss(0, 0.5), 2),           # cabeça pan
        round(10 * math.sin(t / 5.0) + rnd.gauss(0, 0.5), 2),           # cabeça tilt
        round(max(0.0, 0.25 * math.sin(t / 20.0)) + rnd.gauss(0, 0.01), 3),  # m/s
        round(0.4 * math.sin(t / 11.0) + rnd.gauss(0, 0.02), 3),        # rad/s
        round(max(5.0, 120 + 100 * math.sin(t / 13.0) + rnd.gauss(0, 3)), 1),  # cm
    )


def evento(rnd):
    tipo = rnd.choice(TIPOS)
    valor = {"expressao": rnd.choice(EXPRESSOES),
             "pictograma": f"pic-{rnd.randint(1, 120):03d}",
             "toque_tablet": f"botao-{rnd.randint(1, 12)}"}.get(tipo, f"rotina-{rnd.randint(1, 8)}")
    return tipo, valor, rnd.randint(50, 5000)


def serie(inicio_ns, n, semente=42, prob_evento=0.01):
    """Gera n amostras a 10 Hz a partir de inicio_ns. Eventos: ~1 a cada 10 s."""
    rnd = random.Random(semente)
    passo = 100_000_000  # 100 ms
    for i in range(n):
        ev = evento(rnd) if rnd.random() < prob_evento else None
        yield inicio_ns + i * passo, amostra_atuadores(i, rnd), ev
