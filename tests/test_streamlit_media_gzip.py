"""Regresión: el middleware de gzip de Streamlit debe emitir `http.response.start` también para imágenes.

Qué demuestra: con `streamlit==1.57.0` y `starlette>=1.8`, las respuestas de los tipos que Streamlit excluye de la
compresión a propósito (imágenes, audio, vídeo) nunca envían `http.response.start` y uvicorn aborta con
`RuntimeError: Expected ASGI message 'http.response.start', but got 'http.response.body'`. En la app eso es un HTTP 500
en `/media/<hash>.png`: la imagen del árbol del Random Forest (hoy un `st.image`) se veía rota. Starlette 1.8
cambió `GZipMiddleware` para enviar el arranque de inmediato, y `_handle_response_start` de Streamlit 1.57 sobrescribe esa
rama sin enviar nada. `requirements.txt` ancla `starlette==1.6.0` por esto.

Por qué importa: `AppTest` no levanta el servidor HTTP, así que el resto de la suite pasa en verde con la imagen rota.
Este test habla ASGI directamente con el middleware real, sin navegador y sin `starlette.testclient`. `TestClient`
también serviría: con starlette 1.6.0 falla si llega un cuerpo sin `http.response.start` previo. Pero exige `httpx2` o,
como opción obsoleta que avisa, `httpx`, y `httpx` solo está en `requirements-dev.txt` (>=0.27, por `tests/test_api.py`),
no en `requirements.txt`. Hablando ASGI, esta regresión de una dependencia de producción se comprueba sin añadir nada a
ella salvo pytest, y la aserción que importa (el ORDEN de los mensajes: el arranque antes del primer cuerpo) queda
escrita aquí, en `_arranque`, en vez de depender de un `assert` interno del cliente.

Importa un módulo PRIVADO de Streamlit (`streamlit.web.server.starlette.starlette_gzip_middleware`). Si Streamlit lo
mueve o lo renombra, este test romperá con un `ImportError`, y romper ahí es DESEABLE: es la señal de que hay que revisar
esta incompatibilidad (quizá ya se puede quitar el anclaje de starlette). Por eso NO lleva `skipif` ni `importorskip`:
un salto silencioso nos dejaría otra vez ciegos, que es justo el problema que este test evita.
"""

import asyncio
import gzip

import pytest
from streamlit.web.server.starlette import starlette_gzip_middleware as mod

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 4000
HTML = b"<p>hola</p>" * 500


def _app_trivial(content_type: bytes, body: bytes):
    """App ASGI mínima que responde 200 con el cuerpo dado, en dos mensajes como cualquier respuesta real."""

    async def app(scope, receive, send):
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", content_type), (b"content-length", str(len(body)).encode())],
            }
        )
        await send({"type": "http.response.body", "body": body, "more_body": False})

    return app


def _pedir(path: str, content_type: bytes, body: bytes, accept_encoding: bytes) -> list[dict]:
    """Envía un GET al middleware real envolviendo `_app_trivial` y devuelve los mensajes ASGI que emitió."""
    app = mod.SelectiveGZipMiddleware(_app_trivial(content_type, body))
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [(b"accept-encoding", accept_encoding), (b"host", b"localhost")],
        "scheme": "http",
        "server": ("localhost", 8501),
        "client": ("127.0.0.1", 1234),
    }
    enviados: list[dict] = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        enviados.append(message)

    asyncio.run(app(scope, receive, send))
    return enviados


def _arranque(mensajes: list[dict]) -> dict:
    arranques = [m for m in mensajes if m["type"] == "http.response.start"]
    assert len(arranques) == 1, f"se esperaba un http.response.start y salieron: {[m['type'] for m in mensajes]}"
    assert mensajes[0] is arranques[0], "http.response.start debe ir ANTES del primer http.response.body"
    return arranques[0]


def _cuerpo(mensajes: list[dict]) -> bytes:
    return b"".join(m.get("body", b"") for m in mensajes if m["type"] == "http.response.body")


@pytest.mark.parametrize("accept_encoding", [b"gzip", b"identity"])
def test_una_imagen_png_emite_http_response_start(accept_encoding):
    """Un `image/png` (excluido de la compresión) sale intacto y con su arranque, con gzip y con identity.

    Son dos responders distintos (`_MediaAwareGZipResponder` si el cliente acepta gzip, `_MediaAwareIdentityResponder`
    si no) y los dos pasan por `_handle_response_start`. Con starlette >= 1.8 ninguno enviaba el arranque.
    """
    mensajes = _pedir("/media/fake.png", b"image/png", PNG, accept_encoding)
    arranque = _arranque(mensajes)
    cabeceras = dict(arranque["headers"])
    assert arranque["status"] == 200
    assert cabeceras[b"content-type"] == b"image/png"
    assert b"content-encoding" not in cabeceras  # no se comprime
    assert _cuerpo(mensajes) == PNG


def test_un_video_tambien_emite_http_response_start():
    """Audio y vídeo son los otros tipos excluidos que Streamlit añade a la lista de Starlette; fallaban igual."""
    mensajes = _pedir("/media/fake.mp4", b"video/mp4", PNG, b"gzip")
    assert _arranque(mensajes)["status"] == 200
    assert _cuerpo(mensajes) == PNG


def test_control_un_html_comprimible_sigue_saliendo_comprimido():
    """Control: `text/html` va bien en cualquier versión; confirma que el montaje del test es válido.

    Si este falla, el fallo está en el test (el `scope` o la app trivial) y no en la incompatibilidad de starlette.
    """
    mensajes = _pedir("/otra", b"text/html", HTML, b"gzip")
    arranque = _arranque(mensajes)
    cabeceras = dict(arranque["headers"])
    assert arranque["status"] == 200
    assert cabeceras[b"content-encoding"] == b"gzip"
    assert gzip.decompress(_cuerpo(mensajes)) == HTML
