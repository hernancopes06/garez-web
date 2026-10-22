import json
import os
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler

import mercadopago
from mercadopago.webhook import (
    WebhookSignatureValidator,
    InvalidWebhookSignatureError
)


# =========================================
# RESPUESTA HTTP
# =========================================

def responder(handler, status, cuerpo):

    payload = json.dumps(cuerpo).encode("utf-8")

    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(payload)))
    handler.end_headers()
    handler.wfile.write(payload)


# =========================================
# CONSULTAR API DE MERCADO PAGO
# =========================================

def consultar_mercado_pago(url, access_token):

    request = urllib.request.Request(
        url,
        headers={
            "Authorization": "Bearer {}".format(access_token),
            "Content-Type": "application/json"
        },
        method="GET"
    )

    with urllib.request.urlopen(request, timeout=10) as response:

        contenido = response.read().decode("utf-8")

        return json.loads(contenido)


# =========================================
# ENVIAR EMAIL CON RESEND
# =========================================

def enviar_email(datos):

    resend_api_key = os.environ.get("RESEND_API_KEY")
    resend_from = os.environ.get("RESEND_FROM")
    resend_to = os.environ.get("RESEND_TO")

    if not resend_api_key:
        raise Exception("Falta configurar RESEND_API_KEY")

    if not resend_from:
        raise Exception("Falta configurar RESEND_FROM")

    if not resend_to:
        raise Exception("Falta configurar RESEND_TO")

    pedido_id = datos.get("pedido_id", "Sin ID")
    pago_id = datos.get("pago_id", "Sin ID")
    estado = datos.get("estado", "Desconocido")
    total = datos.get("total", "0")

    comprador = datos.get("comprador", {}) or {}

    email_comprador = comprador.get("email", "No informado")

    items = datos.get("items", [])

    lista_productos = ""

    for item in items:

        nombre = item.get("title", "Producto GAREZ")
        cantidad = item.get("quantity", 1)
        precio = item.get("unit_price", 0)
        descripcion = item.get("description", "")

        lista_productos += """
        <div style="margin-bottom:15px;padding:12px;border:1px solid #ddd;">
            <strong>{}</strong><br>
            Cantidad: {}<br>
            Precio unitario: ${}<br>
            {}
        </div>
        """.format(
            nombre,
            cantidad,
            precio,
            descripcion
        )

    html = """
    <div style="font-family:Arial,sans-serif;max-width:700px;margin:auto;">

        <h1>Nuevo pedido GAREZ</h1>

        <p>
            <strong>Estado:</strong> {}
        </p>

        <p>
            <strong>ID de pedido:</strong> {}
        </p>

        <p>
            <strong>ID de pago:</strong> {}
        </p>

        <hr>

        <h2>Productos</h2>

        {}

        <hr>

        <h2>Comprador</h2>

        <p>
            <strong>Email:</strong> {}
        </p>

        <h2>Total</h2>

        <p style="font-size:22px;">
            <strong>${}</strong>
        </p>

    </div>
    """.format(
        estado,
        pedido_id,
        pago_id,
        lista_productos,
        email_comprador,
        total
    )

    cuerpo = {
        "from": resend_from,
        "to": [resend_to],
        "subject": "Nuevo pedido GAREZ - {}".format(pedido_id),
        "html": html
    }

    payload = json.dumps(cuerpo).encode("utf-8")

    request = urllib.request.Request(
        "https://api.resend.com/emails",
        data=payload,
        headers={
            "Authorization": "Bearer {}".format(resend_api_key),
            "Content-Type": "application/json"
        },
        method="POST"
    )

    with urllib.request.urlopen(request, timeout=10) as response:

        contenido = response.read().decode("utf-8")

        return json.loads(contenido)


# =========================================
# PROCESAR WEBHOOK
# =========================================

def procesar_webhook(request_handler, data):

    access_token = os.environ.get("MP_ACCESS_TOKEN")

    if not access_token:
        raise Exception("Falta configurar MP_ACCESS_TOKEN")

    webhook_secret = os.environ.get("MP_WEBHOOK_SECRET")

    if not webhook_secret:
        raise Exception("Falta configurar MP_WEBHOOK_SECRET")

    # -----------------------------------------
    # DATOS DE LA NOTIFICACIÓN
    # -----------------------------------------

    query = urllib.parse.parse_qs(
        urllib.parse.urlparse(
            request_handler.path
        ).query
    )

    data_id = (
        query.get("data.id", [None])[0]
        or query.get("data_id", [None])[0]
    )

    tipo = (
        query.get("type", [None])[0]
        or data.get("type")
    )

    # -----------------------------------------
    # VALIDAR FIRMA
    # -----------------------------------------

    x_signature = request_handler.headers.get("x-signature")
    x_request_id = request_handler.headers.get("x-request-id")

    try:

        WebhookSignatureValidator.validate(
            x_signature,
            x_request_id,
            data_id,
            webhook_secret
        )

    except InvalidWebhookSignatureError:

        raise Exception("Firma del Webhook inválida")

    # -----------------------------------------
    # SOLO PROCESAMOS ÓRDENES COMERCIALES
    # -----------------------------------------

    if tipo not in ["merchant_order", "topic_merchant_order_wh"]:

        return {
            "ok": True,
            "mensaje": "Evento recibido pero no procesado",
            "tipo": tipo
        }

    if not data_id:

        raise Exception("No se recibió el ID de la orden")

    # -----------------------------------------
    # OBTENER MERCHANT ORDER
    # -----------------------------------------

    merchant_order = consultar_mercado_pago(
        "https://api.mercadopago.com/merchant_orders/{}".format(
            data_id
        ),
        access_token
    )

    # -----------------------------------------
    # VERIFICAR SI ESTÁ PAGADA
    # -----------------------------------------

    pagos = merchant_order.get("payments", [])

    pago_aprobado = None

    for pago in pagos:

        if pago.get("status") == "approved":

            pago_aprobado = pago
            break

    if not pago_aprobado:

        return {
            "ok": True,
            "mensaje": "La orden todavía no tiene un pago aprobado"
        }

    # -----------------------------------------
    # OBTENER PREFERENCE ID
    # -----------------------------------------

    preference_id = merchant_order.get("preference_id")

    if not preference_id:

        raise Exception(
            "Mercado Pago no devolvió preference_id"
        )

    # -----------------------------------------
    # OBTENER PREFERENCIA
    # -----------------------------------------

    preference = consultar_mercado_pago(
        "https://api.mercadopago.com/checkout/preferences/{}".format(
            preference_id
        ),
        access_token
    )

    # -----------------------------------------
    # PREPARAR DATOS DEL PEDIDO
    # -----------------------------------------

    comprador = preference.get("payer", {}) or {}

    datos = {

        "pedido_id": merchant_order.get(
            "external_reference",
            "GAREZ-PEDIDO"
        ),

        "pago_id": pago_aprobado.get(
            "id",
            "Sin ID"
        ),

        "estado": pago_aprobado.get(
            "status",
            "approved"
        ),

        "total": merchant_order.get(
            "total_amount",
            pago_aprobado.get(
                "transaction_amount",
                0
            )
        ),

        "comprador": comprador,

        "items": preference.get(
            "items",
            []
        )
    }

    # -----------------------------------------
    # ENVIAR EMAIL
    # -----------------------------------------

    enviar_email(datos)

    return {
        "ok": True,
        "mensaje": "Pedido procesado correctamente"
    }


# =========================================
# HANDLER VERCEL
# =========================================

class handler(BaseHTTPRequestHandler):

    def do_POST(self):

        try:

            largo = int(
                self.headers.get("Content-Length") or 0
            )

            crudo = (
                self.rfile.read(largo)
                if largo
                else b"{}"
            )

            data = json.loads(
                crudo.decode("utf-8")
            )

        except Exception:

            responder(
                self,
                400,
                {
                    "error": "JSON inválido"
                }
            )

            return

        try:

            resultado = procesar_webhook(
                self,
                data
            )

            responder(
                self,
                200,
                resultado
            )

        except Exception as error:

            print(
                "Error procesando Webhook:",
                error
            )

            responder(
                self,
                500,
                {
                    "error": "Error procesando Webhook"
                }
            )

    def do_GET(self):

        responder(
            self,
            200,
            {
                "ok": True,
                "mensaje": "Receptor Webhook GAREZ funcionando"
            }
        )