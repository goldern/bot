import html
import json
import os
import re
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

import requests
from bs4 import BeautifulSoup

LINKEDIN_HOST = ".".join(["www", "linkedin", "com"])
URL_LINKEDIN = f"https://{LINKEDIN_HOST}/company/jones1/jobs/"
SITE_HOST = ".".join(["getjones", "com"])
URL_SITE = f"https://{SITE_HOST}/careers/"
FEED_HOST = ".".join(["data", "accentapi", "com"])
EMBED_ID_PADRAO = "25713945"

DESTINO = "golderng1@gmail.com"
ARQUIVO_VISTAS = Path("vistas.json")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}
FUSO_BRT = timezone(timedelta(hours=-3))


def limpar_texto(texto: str) -> str:
    return re.sub(r"\s+", " ", texto).strip()


def buscar_vagas_linkedin() -> dict[str, dict[str, str]]:
    resp = requests.get(URL_LINKEDIN, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    sopa = BeautifulSoup(resp.text, "html.parser")
    vagas: dict[str, dict[str, str]] = {}

    for a in sopa.select('a[href*="/jobs/view/"]'):
        card = a.find_parent(["li", "div", "article"]) or a
        titulo_el = card.select_one("h3") or a.select_one("h3") or a
        titulo = limpar_texto(titulo_el.get_text(" ", strip=True))
        if not titulo or titulo.lower() in {"apply", "apply now"}:
            continue

        local_el = card.select_one(
            ".job-search-card__location, [class*='location']"
        )
        local = limpar_texto(local_el.get_text(" ", strip=True)) if local_el else ""
        link = (a.get("href") or URL_LINKEDIN).split("?")[0]
        vagas[titulo] = {"link": link, "local": local}

    return vagas


def extrair_link_item(item: dict) -> str:
    for valor in item.values():
        if isinstance(valor, str) and "/jobs/view/" in valor:
            return valor.split("?")[0]

    for chave, valor in item.items():
        if (
            isinstance(valor, str)
            and valor.startswith("http")
            and any(p in chave.lower() for p in ("url", "link", "href", "apply"))
        ):
            return valor.split("?")[0]

    for chave in ("job_id", "post_id", "data_id", "id"):
        valor = str(item.get(chave, "")).strip()
        if re.fullmatch(r"\d{8,12}", valor):
            return f"https://{LINKEDIN_HOST}/jobs/view/{valor}/"

    return URL_SITE


def extrair_vagas_feed(dados) -> dict[str, dict[str, str]]:
    chaves_titulo = ("job_title", "title", "position", "role")
    chaves_local = ("location", "job_location", "city")
    ignorar = {"bio", "settings", "solution_info", "last_sync_info"}
    encontradas: dict[str, dict[str, str]] = {}

    if isinstance(dados, list):
        for item in dados:
            if isinstance(item, dict):
                titulo = ""
                for chave in chaves_titulo:
                    valor = item.get(chave)
                    if isinstance(valor, str) and valor.strip():
                        titulo = limpar_texto(valor)
                        break
                if titulo:
                    local = next(
                        (
                            limpar_texto(item[c])
                            for c in chaves_local
                            if isinstance(item.get(c), str) and item[c].strip()
                        ),
                        "",
                    )
                    encontradas[titulo] = {
                        "link": extrair_link_item(item),
                        "local": local,
                    }
            encontradas.update(extrair_vagas_feed(item))
    elif isinstance(dados, dict):
        for k, v in dados.items():
            if k not in ignorar:
                encontradas.update(extrair_vagas_feed(v))

    return encontradas


def buscar_vagas_site() -> dict[str, dict[str, str]]:
    embed_id = EMBED_ID_PADRAO
    try:
        resp_site = requests.get(URL_SITE, headers=HEADERS, timeout=30)
        resp_site.raise_for_status()
        match = re.search(r'data-embed-id=["\'](\d+)["\']', resp_site.text)
        if match:
            embed_id = match.group(1)
    except requests.RequestException:
        pass

    feed_url = f"https://{FEED_HOST}/feed/{embed_id}.json"
    resp = requests.get(feed_url, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    return extrair_vagas_feed(resp.json())


def mesclar_fontes(
    vagas_linkedin: dict[str, dict[str, str]],
    vagas_site: dict[str, dict[str, str]],
) -> dict[str, dict]:
    catalogo: dict[str, dict] = {}
    todos_titulos = sorted(set(vagas_linkedin) | set(vagas_site))

    for titulo in todos_titulos:
        li = vagas_linkedin.get(titulo)
        st = vagas_site.get(titulo)
        fontes = []
        if li:
            fontes.append("LinkedIn")
        if st:
            fontes.append("Site da Jones")

        catalogo[titulo] = {
            "fontes": fontes,
            "local": (li and li["local"]) or (st and st["local"]) or "",
            "link_linkedin": li["link"] if li else "",
            "link_site": st["link"] if st else "",
        }
    return catalogo


def enviar_email(novas: list[str], catalogo: dict[str, dict]) -> None:
    usuario = os.environ["GMAIL_USER"].strip()
    senha = os.environ["GMAIL_APP_PASSWORD"].strip()
    agora = datetime.now(FUSO_BRT).strftime("%d/%m/%Y às %H:%M (BRT)")
    qtd = len(novas)
    rotulo = "1 nova vaga" if qtd == 1 else f"{qtd} novas vagas"
    em_github = os.environ.get("GITHUB_ACTIONS") == "true"
    executor = "GitHub Actions" if em_github else "PC Local"
    cor_executor_bg = "#ede9fe" if em_github else "#fef3c7"
    cor_executor_fg = "#5b21b6" if em_github else "#92400e"

    linhas_texto = [f"Jones Software — {rotulo} ({agora})", ""]
    cartoes_html = []

    for idx, titulo in enumerate(novas, start=1):
        info = catalogo[titulo]
        local = info["local"] or "Local não informado"
        fontes_txt = " + ".join(info["fontes"])

        selos_html = "".join(
            f'<span style="display:inline-block;font-size:11px;font-weight:600;padding:2px 8px;'
            f'border-radius:999px;margin-right:6px;'
            f'background:{"#dbeafe" if f == "LinkedIn" else "#dcfce7"};'
            f'color:{"#1e40af" if f == "LinkedIn" else "#166534"};">'
            f"{html.escape(f)}</span>"
            for f in info["fontes"]
        )

        botoes_html = []
        if info["link_linkedin"]:
            botoes_html.append(
                f'<a href="{html.escape(info["link_linkedin"], quote=True)}" '
                f'style="display:inline-block;background:#111827;color:#ffffff;text-decoration:none;'
                f'font-size:12px;font-weight:600;padding:7px 12px;border-radius:6px;margin-right:8px;">'
                f"Abrir no LinkedIn</a>"
            )
        if info["link_site"]:
            botoes_html.append(
                f'<a href="{html.escape(info["link_site"], quote=True)}" '
                f'style="display:inline-block;background:#ffffff;color:#111827;text-decoration:none;'
                f'font-size:12px;font-weight:600;padding:6px 12px;border-radius:6px;'
                f'border:1px solid #d1d5db;">Abrir no Site</a>'
            )

        linhas_texto.append(f"{idx}. {titulo} [{fontes_txt}]")
        linhas_texto.append(f"   Local: {local}")
        if info["link_linkedin"]:
            linhas_texto.append(f"   LinkedIn: {info['link_linkedin']}")
        if info["link_site"]:
            linhas_texto.append(f"   Site: {info['link_site']}")
        linhas_texto.append("")

        cartoes_html.append(
            f"""
            <div style="border:1px solid #e5e7eb;border-radius:10px;padding:14px 16px;margin-bottom:12px;background:#ffffff;">
              <div style="margin-bottom:6px;">{selos_html}</div>
              <div style="font-size:15px;font-weight:700;color:#111827;margin-bottom:4px;">
                {html.escape(titulo)}
              </div>
              <div style="font-size:13px;color:#4b5563;margin-bottom:12px;">
                {html.escape(local)}
              </div>
              <div>{''.join(botoes_html)}</div>
            </div>
            """
        )

    corpo_html = f"""
    <html>
      <body style="margin:0;padding:24px;background:#f3f4f6;font-family:Arial,Helvetica,sans-serif;color:#111827;">
        <div style="max-width:560px;margin:0 auto;">
          <div style="margin-bottom:16px;">
            <div style="font-size:18px;font-weight:700;color:#111827;">
              Jones Software &mdash; {html.escape(rotulo)}
            </div>
            <div style="font-size:12px;color:#6b7280;margin-top:4px;">
              <span style="display:inline-block;font-size:11px;font-weight:600;padding:2px 8px;border-radius:999px;margin-right:6px;background:{cor_executor_bg};color:{cor_executor_fg};">
                {html.escape(executor)}
              </span>
              Verificado em {html.escape(agora)}
            </div>
          </div>

          {''.join(cartoes_html)}

          <div style="border-top:1px solid #d1d5db;padding-top:12px;margin-top:16px;font-size:12px;color:#6b7280;">
            Fontes monitoradas:
            <a href="{html.escape(URL_LINKEDIN, quote=True)}" style="color:#2563eb;text-decoration:none;">LinkedIn</a>
            &middot;
            <a href="{html.escape(URL_SITE, quote=True)}" style="color:#2563eb;text-decoration:none;">Carreiras Jones</a>
          </div>
        </div>
      </body>
    </html>
    """

    msg = EmailMessage()
    msg["Subject"] = f"[{executor}] Jones: {rotulo}"
    msg["From"] = usuario
    msg["To"] = DESTINO
    msg.set_content("\n".join(linhas_texto))
    msg.add_alternative(corpo_html, subtype="html")

    smtp_host = ".".join(["smtp", "gmail", "com"])
    with smtplib.SMTP_SSL(smtp_host, 465) as smtp:
        smtp.login(usuario, senha)
        smtp.send_message(msg)


def main() -> None:
    vistas = set(json.loads(ARQUIVO_VISTAS.read_text(encoding="utf-8")))
    vagas_linkedin = buscar_vagas_linkedin()
    vagas_site = buscar_vagas_site()
    catalogo = mesclar_fontes(vagas_linkedin, vagas_site)

    print(f"LinkedIn: {len(vagas_linkedin)} | Site: {len(vagas_site)}")
    if not catalogo:
        print("Nenhuma vaga retornada.")
        return

    novas = sorted(set(catalogo) - vistas)
    if novas:
        enviar_email(novas, catalogo)
        ARQUIVO_VISTAS.write_text(
            json.dumps(sorted(vistas | set(catalogo)), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print("E-mail enviado com:", novas)
    else:
        print("Sem vagas novas.")


if __name__ == "__main__":
    main()
