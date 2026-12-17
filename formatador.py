import markdown
from bs4 import BeautifulSoup, NavigableString, Tag
from html import escape

TAGS_PERMITIDAS = {
    "b", "strong", "i", "em", "u", "s",
    "code", "pre", "a", "blockquote"
}

def formatar_telegram(texto: str) -> str:
    html = markdown.markdown(
        texto,
        extensions=["fenced_code", "tables"]
    )

    soup = BeautifulSoup(html, "html.parser")

    def converter(no):
        if isinstance(no, NavigableString):
            return escape(str(no))

        if not isinstance(no, Tag):
            return ""

        conteudo = "".join(
            converter(filho) for filho in no.children
        )

        if no.name in ("h1", "h2", "h3", "h4"):
            return f"<b>{conteudo}</b>\n\n"

        if no.name == "li":
            return f"• {conteudo}\n"

        if no.name in ("ul", "ol"):
            return conteudo + "\n"

        if no.name == "p":
            return conteudo + "\n\n"

        if no.name == "br":
            return "\n"

        if no.name == "hr":
            return "\n──────────\n"

        if no.name == "a":
            href = no.get("href", "")
            if isinstance(href, str) and href.startswith(
                ("https://", "http://")
            ):
                return (
                    f'<a href="{escape(href, quote=True)}">'
                    f"{conteudo}</a>"
                )
            return conteudo

        if no.name in TAGS_PERMITIDAS:
            tag = {
                "strong": "b",
                "em": "i"
            }.get(no.name, no.name)

            return f"<{tag}>{conteudo}</{tag}>"

        return conteudo

    resultado = "".join(
        converter(filho) for filho in soup.children
    )

    return resultado.strip()