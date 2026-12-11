"""Prints das interfaces de administração (Adminer) para o artigo.

Requer o perfil admin no ar (docker compose --profile admin up -d) e o
Playwright no contêiner app:
    pip install playwright && python -m playwright install --with-deps chromium
Uso:
    docker compose exec app python prints.py
Grava PNGs em resolução 2x em /resultados/prints.
"""
import os

from playwright.sync_api import sync_playwright

SAIDA = "/resultados/prints"
os.makedirs(SAIDA, exist_ok=True)

TEL = {"url": "http://adminer-telemetria:8080", "server": "telemetria", "db": "db_robot_telemetry"}
PRIV = {"url": "http://adminer-privacidade:8080", "server": "privacidade", "db": "db_robot_user_privacy"}

# posições das tabelas no diagrama do Adminer: tabela:TOPOxESQUERDA (em)
POS_TEL = "atuadores:0x0_eventos_atividade:0x16"
# colunas: referenciadas à esquerda, vínculos no meio, criança e dependentes à direita
POS_PRIV = "_".join([
    "responsaveis:0x0", "termos_consentimento:11x0", "profissionais:22x0", "log_auditoria:31x0",
    "responsavel_crianca:0x17", "consentimentos:9.5x17", "profissional_crianca:22x17",
    "usuarios_assistidos:0x34", "perfis_sensoriais:11x34",
    "rotinas:0x52", "lembretes:13x52",
])


def entrar(pagina, alvo, usuario, senha):
    pagina.goto(alvo["url"] + "/")
    pagina.select_option('select[name="auth[driver]"]', "pgsql")
    pagina.fill('input[name="auth[server]"]', alvo["server"])
    pagina.fill('input[name="auth[username]"]', usuario)
    pagina.fill('input[name="auth[password]"]', senha)
    pagina.fill('input[name="auth[db]"]', alvo["db"])
    pagina.click('input[type="submit"]')
    pagina.wait_for_load_state("networkidle")


def base(alvo, usuario):
    return f'{alvo["url"]}/?pgsql={alvo["server"]}&username={usuario}&db={alvo["db"]}&ns=public'


def foto(pagina, nome, seletor=None, margem=12):
    caminho = f"{SAIDA}/{nome}.png"
    if seletor:
        # o contêiner do diagrama é mais estreito que as tabelas: recorta pela união das caixas
        pagina.add_style_tag(content=f"{seletor} ~ p, {seletor} + p {{display:none}}")
        medir = """s => {
            const r = [...document.querySelectorAll(s + ' div.table')].map(e => e.getBoundingClientRect());
            const x = Math.min(...r.map(b => b.left)), y = Math.min(...r.map(b => b.top)) + window.scrollY;
            return {x, y, width: Math.max(...r.map(b => b.right)) - x,
                    height: Math.max(...r.map(b => b.bottom)) + window.scrollY - y};
        }"""
        caixa = pagina.evaluate(medir, seletor)
        pagina.set_viewport_size({"width": int(caixa["x"] + caixa["width"] + 200), "height": 720})
        caixa = pagina.evaluate(medir, seletor)     # remede: o layout muda com a largura
        pagina.screenshot(path=caminho, full_page=True, clip={
            "x": max(caixa["x"] - margem - 16, 0), "y": max(caixa["y"] - margem, 0),
            "width": caixa["width"] + 2 * margem + 16, "height": caixa["height"] + 2 * margem})
        pagina.set_viewport_size({"width": 1280, "height": 720})
    else:
        # janela da altura da página: com full_page o rodapé fixo do Adminer flutua sobre a tabela
        pagina.set_viewport_size({"width": 1800, "height": 720})
        altura = pagina.evaluate("document.documentElement.scrollHeight")
        pagina.set_viewport_size({"width": 1800, "height": altura})
        pagina.screenshot(path=caminho)
        pagina.set_viewport_size({"width": 1280, "height": 720})
    print("ok", caminho)


def recorte(pagina, nome, seletores="table#table, #content .message", margem=6, contendo=None):
    """Só a tabela de resultados (ou a mensagem), sem menu nem coluna 'editar':
    estreito o bastante para ficar legível na largura de uma coluna do artigo."""
    pagina.add_style_tag(content="""
        table#table td:first-child, table#table th:first-child {display:none}
        #content .message {display:inline-block; padding-right:2em}""")
    pagina.set_viewport_size({"width": 1280, "height": 720})
    altura = pagina.evaluate("document.documentElement.scrollHeight")
    pagina.set_viewport_size({"width": 1280, "height": altura})   # tira o rodapé fixo de cima da tabela
    caixa = pagina.evaluate("""([s, contendo]) => {
        let el = [...document.querySelectorAll(s)];
        if (contendo) el = el.filter(e => e.textContent.includes(contendo)).slice(-1);
        const r = el.map(e => e.getBoundingClientRect());
        const x = Math.min(...r.map(b => b.left)), y = Math.min(...r.map(b => b.top)) + window.scrollY;
        return {x, y, width: Math.max(...r.map(b => b.right)) - x,
                height: Math.max(...r.map(b => b.bottom)) + window.scrollY - y};
    }""", [seletores, contendo])
    caminho = f"{SAIDA}/{nome}.png"
    pagina.screenshot(path=caminho, full_page=True, clip={
        "x": caixa["x"] - margem, "y": caixa["y"] - margem,
        "width": caixa["width"] + 2 * margem, "height": caixa["height"] + 2 * margem})
    print("ok", caminho)


# colunas da figura do artigo: o código de instância e os dois campos cifrados
COLS_CIFRA = "&".join(f"columns%5B{i}%5D%5Bcol%5D={c}&columns%5B{i}%5D%5Bfun%5D="
                      for i, c in enumerate(["codigo_instancia", "nome_cifrado", "nascimento_cifrado"]))


def sessao(navegador):
    ctx = navegador.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=2)
    for host in ("adminer-telemetria", "adminer-privacidade"):
        ctx.add_cookies([{"name": "adminer_lang", "value": "pt-br", "domain": host, "path": "/"}])
    return ctx, ctx.new_page()


with sync_playwright() as p:
    nav = p.chromium.launch()

    # Telemetria, com o papel do Console Técnico (somente leitura)
    ctx, pg = sessao(nav)
    entrar(pg, TEL, "console_tecnico", os.environ["SENHA_CONSOLE_TECNICO"])
    b = base(TEL, "console_tecnico")
    pg.goto(f"{b}&schema={POS_TEL}")
    foto(pg, "01_telemetria_esquema", "#schema")
    pg.goto(f"{b}&select=atuadores&order%5B0%5D=tempo&desc%5B0%5D=1&limit=15")
    foto(pg, "02_telemetria_atuadores")
    pg.goto(f"{b}&select=eventos_atividade&order%5B0%5D=tempo&desc%5B0%5D=1&limit=15")
    foto(pg, "03_telemetria_eventos")
    ctx.close()

    # Privacidade, com o administrador: vê as linhas, mas os campos pessoais estão cifrados
    ctx, pg = sessao(nav)
    entrar(pg, PRIV, "admin_privacidade", os.environ["SENHA_ADMIN_PRIVACIDADE"])
    b = base(PRIV, "admin_privacidade")
    pg.goto(f"{b}&schema={POS_PRIV}")
    foto(pg, "04_privacidade_esquema", "#schema")
    pg.goto(f"{b}&select=usuarios_assistidos&limit=12")
    foto(pg, "05_privacidade_criancas_cifradas")
    pg.goto(f"{b}&select=usuarios_assistidos&{COLS_CIFRA}&limit=5")
    recorte(pg, "fig_a_admin_cifrado")
    pg.goto(f"{b}&select=consentimentos&limit=12")
    foto(pg, "06_privacidade_consentimentos")
    pg.goto(f"{b}&select=log_auditoria&order%5B0%5D=quando&desc%5B0%5D=1&limit=12")
    foto(pg, "07_privacidade_auditoria")
    ctx.close()

    # Privacidade, com o papel da API: sem perfil informado, o RLS não libera nenhuma linha
    ctx, pg = sessao(nav)
    entrar(pg, PRIV, "api_privacidade", os.environ["SENHA_API_PRIVACIDADE"])
    pg.goto(f"{base(PRIV, 'api_privacidade')}&select=usuarios_assistidos&limit=12")
    foto(pg, "08_privacidade_api_sem_perfil_rls")
    pg.goto(f"{base(PRIV, 'api_privacidade')}&select=usuarios_assistidos&{COLS_CIFRA}&limit=5")
    recorte(pg, "fig_b_api_rls")

    # A mesma API, agora informando o perfil do robô rb-7f3a9c2e, como faz o Orquestrador:
    # o RLS libera só a criança vinculada a esse código
    pg.goto(f"{base(PRIV, 'api_privacidade')}&sql=")
    # o textarea fica oculto atrás do editor com realce (pre editável): digita no editor
    pg.click("pre.sqlarea")
    pg.keyboard.insert_text(
        "SELECT set_config('app.perfil', 'robo', false), set_config('app.usuario_id', 'rb-7f3a9c2e', false);\n"
        "SELECT codigo_instancia, nome_cifrado, nascimento_cifrado FROM usuarios_assistidos;")
    pg.click('input[type="submit"][value="Executar"], input[type="submit"][value="Execute"]')
    pg.wait_for_load_state("networkidle")
    recorte(pg, "fig_c_api_robo", seletores="#content table", contendo="nascimento_cifrado", margem=2)
    ctx.close()

    nav.close()
