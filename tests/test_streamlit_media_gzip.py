"""Regresión: el middleware de gzip de Streamlit debe servir `/media` sin romper el protocolo ASGI.

Qué demuestra: cada tipo que pasa por `/media/...` (imágenes, audio, vídeo, descargas) sale con UN
`http.response.start` antes del primer cuerpo, estado 200 y el contenido intacto. Con `streamlit==1.57.0` y
`starlette>=1.8` no se cumplía: el middleware de Streamlit sobrescribía una rama de `GZipMiddleware` y no enviaba el
arranque, así que `/media/<hash>.png` devolvía 500 y la imagen del árbol del Random Forest se veía rota. Streamlit 1.69
reescribió el middleware: ya no hereda los responders de Starlette, delega en su `GZipMiddleware` de serie y es este
quien decide por tipo de contenido y código de estado qué se comprime (con starlette >= 1.5).

Por qué importa: `AppTest` no levanta el servidor HTTP, así que el resto de la suite pasa en verde con la imagen rota.
Este test habla ASGI directamente con el middleware real, sin navegador y sin `starlette.testclient`. `TestClient`
exigiría `httpx2` o `httpx`, que solo está en `requirements-dev.txt`, no en `requirements.txt`. Hablando ASGI, una
regresión de una dependencia de producción se comprueba sin añadir nada a ella salvo pytest, y la aserción que importa
(el ORDEN de los mensajes: el arranque antes del primer cuerpo) queda escrita aquí, en `_arranque`.

Importa un módulo PRIVADO de Streamlit (`streamlit.web.server.starlette.starlette_gzip_middleware`). Si Streamlit lo
mueve o lo renombra, este test romperá con un `ImportError`, y romper ahí es DESEABLE: es la señal de que hay que volver
a mirar cómo se sirve `/media`. Por eso NO lleva `skipif` ni `importorskip`: un salto silencioso nos dejaría otra vez
ciegos, que es justo el problema que este test evita.
"""

import asyncio
import gzip

import pytest
import starlette
from packaging.version import Version
from streamlit.web.server.starlette import starlette_gzip_middleware as mod

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 4000
HTML = b"<p>hola</p>" * 500

# Los binarios ya comprimidos deben salir tal cual. De las descargas (un CSV de st.download_button, un SVG) no se fija
# si se comprimen: lo decide la lista de exclusiones de starlette, que puede crecer sin que el producto cambie.
SIN_COMPRIMIR = ["image/png", "image/jpeg", "image/gif", "audio/wav", "audio/mpeg", "video/mp4", "video/webm"]
DESCARGAS = ["image/svg+xml", "text/csv", "application/octet-stream"]


def _app_trivial(content_type: bytes, body: bytes, status: int = 200, cabeceras: tuple = ()):
    """App ASGI mínima que responde con el cuerpo dado, en dos mensajes como cualquier respuesta real."""

    async def app(scope, receive, send):
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [(b"content-type", content_type), (b"content-length", str(len(body)).encode()), *cabeceras],
            }
        )
        await send({"type": "http.response.body", "body": body, "more_body": False})

    return app


def _pedir(
    path: str,
    content_type: bytes,
    body: bytes,
    accept_encoding: bytes,
    status: int = 200,
    extra_headers: tuple = (),
    cabeceras_respuesta: tuple = (),
) -> list[dict]:
    """Envía un GET al middleware real envolviendo `_app_trivial` y devuelve los mensajes ASGI que emitió."""
    app = mod.SelectiveGZipMiddleware(_app_trivial(content_type, body, status, cabeceras_respuesta))
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [(b"accept-encoding", accept_encoding), (b"host", b"localhost"), *extra_headers],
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
@pytest.mark.parametrize("content_type", SIN_COMPRIMIR)
def test_un_medio_ya_comprimido_sale_con_arranque_e_intacto(content_type, accept_encoding):
    """Imagen, audio y vídeo salen con 200, con su arranque y sin recomprimir, acepte o no gzip el cliente.

    Son los tipos que daban 500 con Streamlit 1.57 y starlette >= 1.8, por las dos ramas (gzip e identity).
    """
    mensajes = _pedir("/media/fake", content_type.encode(), PNG, accept_encoding)
    arranque = _arranque(mensajes)
    cabeceras = dict(arranque["headers"])
    assert arranque["status"] == 200
    assert cabeceras[b"content-type"] == content_type.encode()
    assert b"content-encoding" not in cabeceras
    assert _cuerpo(mensajes) == PNG


@pytest.mark.parametrize("accept_encoding", [b"gzip", b"identity"])
@pytest.mark.parametrize("content_type", DESCARGAS)
def test_una_descarga_por_media_llega_entera(content_type, accept_encoding):
    """Una descarga por `/media` (CSV, SVG) sale con su arranque e íntegra, se comprima o no.

    Lo único tajante sobre la compresión: a un cliente que no acepta gzip no se le manda gzip.
    """
    mensajes = _pedir("/media/fake", content_type.encode(), HTML, accept_encoding)
    arranque = _arranque(mensajes)
    cabeceras = dict(arranque["headers"])
    assert arranque["status"] == 200
    comprimido = cabeceras.get(b"content-encoding") == b"gzip"
    assert not (comprimido and accept_encoding == b"identity")
    cuerpo = _cuerpo(mensajes)
    assert (gzip.decompress(cuerpo) if comprimido else cuerpo) == HTML


def test_una_respuesta_parcial_no_se_comprime():
    """Un 206 (saltar dentro de un vídeo o audio) no se comprime: `Content-Range` describe los bytes sin comprimir.

    Streamlit 1.57 esquivaba la compresión por la ruta `/media`; 1.69 confía en que starlette >= 1.5 salte los 206.
    La respuesta imita la de la ruta `/media` de Streamlit: solo los bytes pedidos, con `Content-Range` y
    `Accept-Ranges`. El tramo pasa de 500 bytes, el mínimo que comprime el middleware: con uno menor saldría sin
    comprimir aunque los 206 no se respetaran.
    """
    tramo = HTML[:1000]
    rango = f"bytes 0-999/{len(HTML)}".encode()
    mensajes = _pedir(
        "/media/fake.txt",
        b"text/plain",
        tramo,
        b"gzip",
        status=206,
        extra_headers=((b"range", b"bytes=0-999"),),
        cabeceras_respuesta=((b"accept-ranges", b"bytes"), (b"content-range", rango)),
    )
    arranque = _arranque(mensajes)
    cabeceras = dict(arranque["headers"])
    assert arranque["status"] == 206
    assert b"content-encoding" not in cabeceras
    assert cabeceras[b"content-range"] == rango
    assert cabeceras[b"content-length"] == b"1000"
    assert _cuerpo(mensajes) == tramo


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


def test_el_starlette_instalado_esta_parcheado():
    """starlette < 1.11.0 tiene CVE-2026-155725 (denegación de servicio por el charset de un multipart), sin backport.

    Streamlit solo exige starlette>=0.46.0,<2, así que sin el suelo de requirements.txt un entorno ya montado
    conservaría una versión vulnerable sin avisar. Esto lo comprueba en el entorno que de verdad corre la suite.
    """
    assert Version(starlette.__version__) >= Version("1.11.0")
