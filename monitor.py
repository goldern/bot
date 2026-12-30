import json
import os
import smtplib
from email.message import EmailMessage
from pathlib import Path

import requests
from bs4 import BeautifulSoup

URL = "https://www.linkedin.com/company/jones1/jobs/"
DESTINO = "golderng1@gmail.com"
ARQUIVO_VISTAS = Path("vistas.json")


def buscar_vagas() -> set[str]:
    resp = requests.get(
        URL,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
        timeout=30,
    )
    resp.raise_for_status()
    sopa = BeautifulSoup(resp.text, "html.parser")
    ignorar = {"Jobs at Jones Software", "Similar pages", "Browse jobs"}
    return {
        titulo
        for el in sopa.select("h3")
        if (titulo := el.get_text(strip=True)) and titulo not in ignorar
    }


def enviar_email(novas: list[str]) -> None:
    usuario = os.environ["GMAIL_USER"]
    senha = os.environ["GMAIL_APP_PASSWORD"]

    msg = EmailMessage()
    msg["Subject"] = f"Novas vagas na Jones ({len(novas)})"
    msg["From"] = usuario
    msg["To"] = DESTINO
    lista = "\n".join(f"- {vaga}" for vaga in novas)
    msg.set_content(f"Vagas novas detectadas em {URL}:\n\n{lista}\n")

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(usuario, senha)
        smtp.send_message(msg)


def main() -> None:
    vistas = set(json.loads(ARQUIVO_VISTAS.read_text(encoding="utf-8")))
    atuais = buscar_vagas()
    if not atuais:
        print("Nenhuma vaga retornada (possível bloqueio ou tela de login).")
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
