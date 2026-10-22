import hashlib
import hmac
import json
import os
import urllib.parse
import urllib.request
import urllib.error

from http.server import BaseHTTPRequestHandler


# =========================================
# CONFIGURACIÓN
# =========================================

MP_API_URL = "https://api.mercadopago.com"
RESEND_API_URL = "https://api.resend.com/emails"


# =========================================
# RESPUESTA
# =========================================

def responder(handler, status, cuerpo):

    payload = json.dumps(cuerpo).encode("utf-8")

    handler.send_response(status)

    handler.send_header(
        "Content-Type",
        "application/json"
    )

    handler.send_header(
        "Content-Length",
        str(len(payload))
    )

    handler.end_headers()

    handler.wfile.write(payload)


# =========================================
# VALIDAR FIRMA MERCADO PAGO
# =========================================

def validar_firma(handler, data_id):

    secret = os.environ.get(
        "MP_WEBHOOK_SECRET"
    )

    if not secret:
        print(
            "Falta MP_WEBHOOK_SECRET"
        )
        return False

    x_signature = (
        handler.headers.get("x-signature")
        or ""
    )

    x_request_id = (
        handler.headers.get("x-request-id")
        or ""
    )

    if not x_signature:
        print(
            "Falta x-signature"
        )
        return False

    partes = {}

    for parte in x_signature.split(","):

        if "=" in parte:

            clave, valor = parte.split(
                "=",
                1
            )

            partes[clave.strip()] = (
                valor.strip()
            )

    ts = partes.get("ts")
    v1 = partes.get("v1")

    if not ts or not v1:
        print(
            "x-signature incompleto"
        )
        return False

    manifest = (
        "id:{};"
        "request-id:{};"
        "ts:{};"
    ).format(
        str(data_id).lower(),
        x_request_id,
        ts
    )

    firma = hmac.new(
        secret.encode("utf-8"),
        manifest.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()

    return hmac.compare_digest(
        firma,
        v1
    )


# =========================================
# GET A MERCADO PAGO
# =========================================

def mp_get(path):

    access_token = os.environ.get(
        "MP_ACCESS_TOKEN"
    )

    if not access_token:
        raise Exception(
            "Falta MP_ACCESS_TOKEN"
        )

    request = urllib.request.Request(
        MP_API_URL + path,
        headers={
            "Authorization":
                "Bearer {}".format(
                    access_token
                ),
            "Content-Type":
                "application/json",
            "User-Agent":
                "GAREZ-Web/1.0"
        },
        method="GET"
    )

    with urllib.request.urlopen(
        request,
        timeout=15
    ) as response:

        return json.loads(
            response.read().decode(
                "utf-8"
            )
        )


# =========================================
# BUSCAR PREFERENCIA
# =========================================

def buscar_preferencia(
    external_reference
):

    query = urllib.parse.urlencode({
        "external_reference":
            external_reference
    })

    respuesta = mp_get(
        "/checkout/preferences/search?"
        + query
    )

    resultados = respuesta.get(
        "results",
        []
    )

    if not resultados:
        raise Exception(
            "No se encontró la preferencia "
            "del pedido {}".format(
                external_reference
            )
        )

    return resultados[0]


# =========================================
# ENVIAR EMAIL CON RESEND
# =========================================

def enviar_email(
    payment,
    preferencia
):

    api_key = os.environ.get(
        "RESEND_API_KEY"
    )

    if not api_key:
        raise Exception(
            "Falta RESEND_API_KEY"
        )

    payment_id = payment.get(
        "id"
    )

    pedido_id = payment.get(
        "external_reference",
        "GAREZ"
    )

    payer = (
        preferencia.get(
            "payer",
            {}
        )
        or {}
    )

    shipments = (
        preferencia.get(
            "shipments",
            {}
        )
        or {}
    )

    receiver = (
        shipments.get(
            "receiver_address",
            {}
        )
        or {}
    )

    items = preferencia.get(
        "items",
        []
    )

    filas_productos = ""

    total_productos = 0

    for item in items:

        nombre = item.get(
            "title",
            "Producto GAREZ"
        )

        descripcion = item.get(
            "description",
            ""
        )

        cantidad = int(
            item.get(
                "quantity",
                1
            )
        )

        precio = float(
            item.get(
                "unit_price",
                0
            )
        )

        subtotal = (
            precio * cantidad
        )

        total_productos += subtotal

        filas_productos += """
        <tr>
            <td style="padding:8px;border-bottom:1px solid #ddd;">
                {}
                <br>
                <small>{}</small>
            </td>

            <td style="padding:8px;text-align:center;border-bottom:1px solid #ddd;">
                {}
            </td>

            <td style="padding:8px;text-align:right;border-bottom:1px solid #ddd;">
                ${:,.2f}
            </td>
        </tr>
        """.format(
            nombre,
            descripcion,
            cantidad,
            subtotal
        )

    envio = 0

    for item in items:

        if item.get("title") == "Envío GAREZ":

            envio = (
                float(
                    item.get(
                        "unit_price",
                        0
                    )
                )
            )

    total = total_productos

    nombre_completo = "{} {}".format(
        payer.get("name", ""),
        payer.get("surname", "")
    ).strip()

    email_cliente = payer.get(
        "email",
        ""
    )

    telefono = (
        payer.get(
            "phone",
            {}
        )
        or {}
    ).get(
        "number",
        ""
    )

    direccion = receiver.get(
        "street_name",
        ""
    )

    localidad = receiver.get(
        "city_name",
        ""
    )

    provincia = receiver.get(
        "state_name",
        ""
    )

    codigo_postal = receiver.get(
        "zip_code",
        ""
    )

    html = """
    <div style="font-family:Arial,sans-serif;max-width:700px;margin:auto;">

        <h1>🖤 NUEVO PEDIDO GAREZ</h1>

        <p>
            <strong>Pedido:</strong> {}
        </p>

        <p>
            <strong>Pago:</strong> APROBADO ✅
        </p>

        <p>
            <strong>ID Mercado Pago:</strong> {}
        </p>

        <hr>

        <h2>Productos</h2>

        <table style="width:100%;border-collapse:collapse;">

            <thead>
                <tr>
                    <th style="text-align:left;padding:8px;">
                        Producto
                    </th>

                    <th style="padding:8px;">
                        Cantidad
                    </th>

                    <th style="text-align:right;padding:8px;">
                        Subtotal
                    </th>
                </tr>
            </thead>

            <tbody>
                {}
            </tbody>

        </table>

        <p style="text-align:right;">
            <strong>Envío:</strong>
            ${:,.2f}
        </p>

        <h2 style="text-align:right;">
            Total: ${:,.2f}
        </h2>

        <hr>

        <h2>Datos del comprador</h2>

        <p>
            <strong>Nombre:</strong> {}
        </p>

        <p>
            <strong>Email:</strong> {}
        </p>

        <p>
            <strong>Teléfono:</strong> {}
        </p>

        <p>
            <strong>Dirección:</strong> {}
        </p>

        <p>
            <strong>Localidad:</strong> {}
        </p>

        <p>
            <strong>Provincia:</strong> {}
        </p>

        <p>
            <strong>Código postal:</strong> {}
        </p>

    </div>
    """.format(
        pedido_id,
        payment_id,
        filas_productos,
        envio,
        total,
        nombre_completo,
        email_cliente,
        telefono,
        direccion,
        localidad,
        provincia,
        codigo_postal
    )

    datos = {
        "from":
            "onboarding@resend.dev",

        # CAMBIAR ESTO POR EL EMAIL DEL DUEÑO
        "to": [
            os.environ.get(
                "GAREZ_OWNER_EMAIL"
            )
        ],

        "subject":
            "GAREZ - Pedido {} - PAGO APROBADO".format(
                pedido_id
            ),

        "html":
            html
    }

    payload = json.dumps(
        datos
    ).encode("utf-8")

    request = urllib.request.Request(
        RESEND_API_URL,
        data=payload,
        headers={
            "Authorization":
                "Bearer {}".format(
                    api_key
                ),

            "Content-Type":
                "application/json",

            "User-Agent":
                "GAREZ-Web/1.0",

            "Idempotency-Key":
                "garez-order-{}".format(
                    payment_id
                )
        },
        method="POST"
    )

    with urllib.request.urlopen(
        request,
        timeout=15
    ) as response:

        return json.loads(
            response.read().decode(
                "utf-8"
            )
        )


# =========================================
# HANDLER
# =========================================

class handler(BaseHTTPRequestHandler):

    def do_POST(self):

        try:

            # -----------------------------
            # LEER QUERY PARAMS
            # -----------------------------

            url = urllib.parse.urlparse(
                self.path
            )

            params = urllib.parse.parse_qs(
                url.query
            )

            data_id = (
                params.get(
                    "data.id",
                    [None]
                )[0]
            )

            # -----------------------------
            # LEER BODY
            # -----------------------------

            largo = int(
                self.headers.get(
                    "Content-Length"
                )
                or 0
            )

            cuerpo = (
                self.rfile.read(largo)
                if largo
                else b"{}"
            )

            data = json.loads(
                cuerpo.decode(
                    "utf-8"
                )
            )

            # -----------------------------
            # IGNORAR EVENTOS QUE NO SEAN
            # PAYMENT
            # -----------------------------

            tipo = data.get(
                "type",
                ""
            )

            if tipo != "payment":

                responder(
                    self,
                    200,
                    {
                        "ok": True,
                        "mensaje":
                            "Evento ignorado"
                    }
                )

                return

            # Si data.id no vino en query,
            # intentamos obtenerlo del body.

            if not data_id:

                data_id = (
                    data.get(
                        "data",
                        {}
                    )
                    or {}
                ).get(
                    "id"
                )

            if not data_id:

                responder(
                    self,
                    400,
                    {
                        "ok": False,
                        "error":
                            "Falta data.id"
                    }
                )

                return

            # -----------------------------
            # VALIDAR FIRMA
            # -----------------------------

            if not validar_firma(
                self,
                data_id
            ):

                responder(
                    self,
                    401,
                    {
                        "ok": False,
                        "error":
                            "Firma inválida"
                    }
                )

                return

            # -----------------------------
            # OBTENER PAGO
            # -----------------------------

            payment = mp_get(
                "/v1/payments/{}".format(
                    data_id
                )
            )

            status = payment.get(
                "status"
            )

            print(
                "Mercado Pago payment:",
                data_id,
                status
            )

            # -----------------------------
            # SOLO APROBADOS
            # -----------------------------

            if status != "approved":

                responder(
                    self,
                    200,
                    {
                        "ok": True,
                        "mensaje":
                            "Pago todavía no aprobado",
                        "status":
                            status
                    }
                )

                return

            # -----------------------------
            # OBTENER ID DEL PEDIDO
            # -----------------------------

            external_reference = (
                payment.get(
                    "external_reference"
                )
            )

            if not external_reference:

                responder(
                    self,
                    500,
                    {
                        "ok": False,
                        "error":
                            "El pago no tiene "
                            "external_reference"
                    }
                )

                return

            # -----------------------------
            # BUSCAR PREFERENCIA
            # -----------------------------

            preferencia = buscar_preferencia(
                external_reference
            )

            # -----------------------------
            # ENVIAR EMAIL
            # -----------------------------

            resultado_email = enviar_email(
                payment,
                preferencia
            )

            print(
                "Email enviado:",
                resultado_email
            )

            responder(
                self,
                200,
                {
                    "ok": True,
                    "payment_id":
                        data_id,
                    "pedido":
                        external_reference,
                    "status":
                        status,
                    "email":
                        resultado_email
                }
            )

        except urllib.error.HTTPError as error:

            detalle = (
                error.read()
                .decode(
                    "utf-8"
                )
            )

            print(
                "HTTP Error:",
                error.code,
                detalle
            )

            responder(
                self,
                500,
                {
                    "ok": False,
                    "error":
                        "Error HTTP",
                    "status":
                        error.code,
                    "detalle":
                        detalle
                }
            )

        except Exception as error:

            print(
                "Error webhook:",
                error
            )

            responder(
                self,
                500,
                {
                    "ok": False,
                    "error":
                        str(error)
                }
            )

    def do_GET(self):

        responder(
            self,
            405,
            {
                "ok": False,
                "error":
                    "Método no permitido"
            }
        )