import json
import os
import re
import smtplib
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


def limpar_titulo(texto: str) -> str:
    return re.sub(r"\s+", " ", texto).strip()


def buscar_vagas_linkedin() -> set[str]:
    resp = requests.get(URL_LINKEDIN, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    sopa = BeautifulSoup(resp.text, "html.parser")

    titulos = {
        limpar_titulo(el.get_text(" ", strip=True))
        for el in sopa.select("h3.base-search-card__title")
        if el.get_text(strip=True)
    }
    if titulos:
        return titulos

    outros = set()
    for a in sopa.select('a[href*="/jobs/view/"]'):
        alvo = a.select_one("h3") or a
        t = limpar_titulo(alvo.get_text(" ", strip=True))
        if t and t.lower() not in {"apply", "apply now"}:
            outros.add(t)
    return outros


def extrair_titulos_feed(dados) -> set[str]:
    chaves_titulo = ("job_title", "title", "position", "role")
    ignorar = {"bio", "settings", "solution_info", "last_sync_info"}
    encontrados = set()

    if isinstance(dados, list):
        for item in dados:
            if isinstance(item, dict):
                for chave in chaves_titulo:
                    valor = item.get(chave)
                    if isinstance(valor, str) and valor.strip():
                        encontrados.add(limpar_titulo(valor))
                        break
            encontrados |= extrair_titulos_feed(item)
    elif isinstance(dados, dict):
        for k, v in dados.items():
            if k not in ignorar:
                encontrados |= extrair_titulos_feed(v)

    return encontrados


def buscar_vagas_site() -> set[str]:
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
    return extrair_titulos_feed(resp.json())


def enviar_email(novas: list[str]) -> None:
    usuario = os.environ["GMAIL_USER"].strip()
    senha = os.environ["GMAIL_APP_PASSWORD"].strip()

    msg = EmailMessage()
    msg["Subject"] = f"Novas vagas na Jones ({len(novas)})"
    msg["From"] = usuario
    msg["To"] = DESTINO
    lista = "\n".join(f"- {vaga}" for vaga in novas)
    msg.set_content(
        f"Vagas novas detectadas em:\n- {URL_LINKEDIN}\n- {URL_SITE}\n\n{lista}\n"
    )

    smtp_host = ".".join(["smtp", "gmail", "com"])
    with smtplib.SMTP_SSL(smtp_host, 465) as smtp:
        smtp.login(usuario, senha)
        smtp.send_message(msg)


def main() -> None:
    vistas = set(json.loads(ARQUIVO_VISTAS.read_text(encoding="utf-8")))
    vagas_linkedin = buscar_vagas_linkedin()
    vagas_site = buscar_vagas_site()
    print(f"LinkedIn: {len(vagas_linkedin)} {sorted(vagas_linkedin)}")
    print(f"Site: {len(vagas_site)} {sorted(vagas_site)}")

    atuais = vagas_linkedin | vagas_site
    if not atuais:
        print("Nenhuma vaga retornada.")
        return

    novas = sorted(atuais - vistas)
    if novas:
        enviar_email(novas)
        ARQUIVO_VISTAS.write_text(
            json.dumps(sorted(vistas | atuais), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print("E-mail enviado com:", novas)
    else:
        print("Sem vagas novas.")


if __name__ == "__main__":
    main()
