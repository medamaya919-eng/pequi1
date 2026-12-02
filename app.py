
import os
import re
import sqlite3
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from openai import OpenAI
from pydantic import BaseModel

# Cargar variables privadas desde .env en local o desde Render.
load_dotenv()
api_key = os.getenv("OPENAI_API_KEY")

if not api_key:
    raise RuntimeError(
        "No se encontró OPENAI_API_KEY. Configúrala en las variables de entorno."
    )

client = OpenAI(api_key=api_key)
app = FastAPI(title="PEQUI")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)

# Base de datos local o disco persistente de Render.
DB_NAME = os.getenv(
    "DB_PATH",
    str(Path(__file__).with_name("pequi.db"))
)
Path(DB_NAME).parent.mkdir(parents=True, exist_ok=True)


def conectar():
    return sqlite3.connect(DB_NAME)


def crear_base_datos():
    with conectar() as conexion:
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS recuerdos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                contenido TEXT UNIQUE NOT NULL
            )
        """)


crear_base_datos()


# MEMORIA
def guardar_recuerdo(contenido):
    contenido = contenido.strip()
    if not contenido:
        return False

    with conectar() as conexion:
        cursor = conexion.execute(
            "INSERT OR IGNORE INTO recuerdos (contenido) VALUES (?)",
            (contenido,)
        )
    return cursor.rowcount > 0


def obtener_recuerdos():
    with conectar() as conexion:
        resultados = conexion.execute(
            "SELECT id, contenido FROM recuerdos ORDER BY id"
        ).fetchall()

    return [
        {"id": fila[0], "contenido": fila[1]}
        for fila in resultados
    ]


def olvidar_recuerdo(contenido):
    contenido = contenido.strip()

    with conectar() as conexion:
        cursor = conexion.execute(
            "DELETE FROM recuerdos WHERE LOWER(contenido) = LOWER(?)",
            (contenido,)
        )

    return cursor.rowcount > 0


def actualizar_recuerdo(anterior, nuevo):
    anterior = anterior.strip()
    nuevo = nuevo.strip()

    if not anterior or not nuevo:
        return False

    recuerdos = obtener_recuerdos()
    actualizado = False

    with conectar() as conexion:
        for recuerdo in recuerdos:
            contenido = recuerdo["contenido"]

            if anterior.lower() in contenido.lower():
                inicio = contenido.lower().find(anterior.lower())

                nuevo_contenido = (
                    contenido[:inicio]
                    + nuevo
                    + contenido[inicio + len(anterior):]
                )

                try:
                    conexion.execute(
                        "UPDATE recuerdos SET contenido = ? WHERE id = ?",
                        (nuevo_contenido, recuerdo["id"])
                    )
                    actualizado = True
                except sqlite3.IntegrityError:
                    pass

    return actualizado


PERSONALITIES = {
    "adaptable": "Adapta tu tono a la conversación.",
    "friendly": "Sé amable, cercano y amigable.",
    "professional": "Sé profesional, preciso y claro.",
    "playful": "Sé divertido, creativo y espontáneo.",
    "concise": "Responde de manera breve y directa."
}


class ChatRequest(BaseModel):
    messages: list[dict]
    personality: str = "adaptable"


class MemoryUpdate(BaseModel):
    contenido: str


@app.get("/")
def inicio():
    return {
        "nombre": "PEQUI",
        "estado": "Conectado",
        "memoria": "Activada"
    }


@app.get("/memory")
def consultar_memoria():
    return {"recuerdos": obtener_recuerdos()}


@app.put("/memory/{recuerdo_id}")
def editar_memoria(recuerdo_id: int, data: MemoryUpdate):
    nuevo_contenido = data.contenido.strip()

    if not nuevo_contenido:
        raise HTTPException(
            status_code=400,
            detail="El recuerdo no puede estar vacío."
        )

    try:
        with conectar() as conexion:
            cursor = conexion.execute(
                "UPDATE recuerdos SET contenido = ? WHERE id = ?",
                (nuevo_contenido, recuerdo_id)
            )
    except sqlite3.IntegrityError:
        raise HTTPException(
            status_code=409,
            detail="Ya existe un recuerdo con ese contenido."
        )

    if cursor.rowcount == 0:
        raise HTTPException(
            status_code=404,
            detail="No se encontró ese recuerdo."
        )

    return {
        "mensaje": "Recuerdo actualizado.",
        "id": recuerdo_id,
        "contenido": nuevo_contenido
    }


@app.delete("/memory/{recuerdo_id}")
def eliminar_memoria(recuerdo_id: int):
    with conectar() as conexion:
        cursor = conexion.execute(
            "DELETE FROM recuerdos WHERE id = ?",
            (recuerdo_id,)
        )

    if cursor.rowcount == 0:
        raise HTTPException(
            status_code=404,
            detail="No se encontró ese recuerdo."
        )

    return {"mensaje": "Recuerdo eliminado."}


@app.post("/chat")
def conversar(data: ChatRequest):
    try:
        conversation = []

        for item in data.messages[-20:]:
            role = item.get("role")
            content = item.get("content")

            if role in ["user", "assistant"] and isinstance(content, str):
                conversation.append({
                    "role": role,
                    "content": content
                })

        if not conversation or conversation[-1]["role"] != "user":
            raise HTTPException(
                status_code=400,
                detail="El último mensaje debe ser del usuario."
            )

        ultimo_mensaje = conversation[-1]["content"].strip()
        accion_memoria = "No se ha realizado ninguna modificación."

        guardar = re.match(
            r"^(?:recuerda que|no olvides que|guarda en tu memoria que)\s+(.+)$",
            ultimo_mensaje,
            re.IGNORECASE
        )

        olvidar = re.match(
            r"^(?:olvida que|olvida|borra de tu memoria)\s+(.+)$",
            ultimo_mensaje,
            re.IGNORECASE
        )

        actualizar = re.match(
            r"^(?:cambia|actualiza|modifica)\s+(.+?)\s+por\s+(.+)$",
            ultimo_mensaje,
            re.IGNORECASE
        )

        if guardar:
            dato = guardar.group(1)

            if guardar_recuerdo(dato):
                accion_memoria = "Se guardó este recuerdo: " + dato
            else:
                accion_memoria = (
                    "Ese recuerdo ya estaba guardado o no se pudo guardar."
                )

        elif olvidar:
            dato = olvidar.group(1)

            if olvidar_recuerdo(dato):
                accion_memoria = "Se eliminó este recuerdo: " + dato
            else:
                accion_memoria = (
                    "No se encontró un recuerdo que coincida exactamente con: "
                    + dato
                )

        elif actualizar:
            anterior = actualizar.group(1)
            nuevo = actualizar.group(2)

            if actualizar_recuerdo(anterior, nuevo):
                accion_memoria = (
                    "Se actualizó el dato "
                    + anterior
                    + " por "
                    + nuevo
                )
            else:
                accion_memoria = (
                    "No se encontró el dato anterior para actualizarlo."
                )

        recuerdos = obtener_recuerdos()

        memoria_texto = (
            "\n".join(
                "- " + recuerdo["contenido"]
                for recuerdo in recuerdos
            )
            if recuerdos
            else "No tienes recuerdos guardados."
        )

        style = PERSONALITIES.get(
            data.personality,
            PERSONALITIES["adaptable"]
        )

        instrucciones = (
            "Tu nombre es PEQUI. Eres un compañero inteligente "
            "para un futuro peluche interactivo. "
            "Habla en español salvo que te pidan otro idioma. "
            "Mantén conversaciones naturales y coherentes. "
            "Utiliza los mensajes anteriores como contexto. "
            "Tienes una memoria permanente que puedes consultar. "
            "No inventes recuerdos ni afirmes haber realizado "
            "acciones que no se hayan ejecutado. "
            "Cuando el usuario pregunte qué recuerdas, "
            "resume los recuerdos disponibles. "
            "Si una operación no se pudo realizar, explícalo "
            "con honestidad.\n\n"
            "RESULTADO DE LA OPERACIÓN DE MEMORIA:\n"
            + accion_memoria
            + "\n\nRECUERDOS PERMANENTES:\n"
            + memoria_texto
            + "\n\nPERSONALIDAD:\n"
            + style
        )

        response = client.responses.create(
            model="gpt-6.2-astra",
            instructions=instrucciones,
            input=conversation
        )

        return {"respuesta": response.output_text}

    except HTTPException:
        raise

    except Exception as error:
        print("Error de PEQUI:", error)

        raise HTTPException(
            status_code=500,
            detail="No pude generar una respuesta. Revisa el servidor."
        )