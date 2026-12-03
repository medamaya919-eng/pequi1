                status_code=400,
                detail="El archivo de audio está vacío."
            )

        if len(contenido) > 25 * 1024 * 1024:
            raise HTTPException(
                status_code=413,
                detail="El audio supera el límite de 25 MB."
            )

        archivo_audio = BytesIO(contenido)
        archivo_audio.name = "pequi.wav"

        transcripcion = client.audio.transcriptions.create(
            model="gpt-transcribe",
            file=archivo_audio,
            language="es"
        )

        texto_usuario = transcripcion.text.strip()

        if not texto_usuario:
            raise HTTPException(
                status_code=400,
                detail="No se pudo reconocer la voz."
            )

        print("Usuario dijo:", texto_usuario)

        resultado = procesar_mensaje(
            ChatRequest(
                messages=[
                    {
                        "role": "user",
                        "content": texto_usuario
                    }
                ],
                personality=personality
            )
        )

        # Guardar la respuesta para que la pagina web pueda consultarla.
        with voz_lock:
            ultima_respuesta_voz["id"] += 1
            ultima_respuesta_voz["texto_reconocido"] = texto_usuario
            ultima_respuesta_voz["respuesta"] = resultado["respuesta"]
            respuesta_id = ultima_respuesta_voz["id"]

        return {
            "id": respuesta_id,
            "texto_reconocido": texto_usuario,
            "respuesta": resultado["respuesta"]
        }

    except HTTPException:
        raise

    except Exception as error:
        print("Error de voz de PEQUI:", error)

        raise HTTPException(
            status_code=500,
            detail="No se pudo procesar el audio."
        )


# ==========================================
# GENERAR RESPUESTA DE VOZ NOVA
# ==========================================

@app.post("/voice-response")
def generar_voz(data: SpeechRequest):

    try:
        texto = data.texto.strip()

        if not texto:
            raise HTTPException(
                status_code=400,
                detail="El texto está vacío."
            )

        if len(texto) > 4096:
            raise HTTPException(
                status_code=400,
                detail="El texto supera el límite de 4096 caracteres."
            )

        audio = client.audio.speech.create(
            model="gpt-4o-mini-tts",
            voice="nova",
            input=texto,
            instructions=(
                "Habla en español con una voz clara, "
                "natural, cálida y amigable. "
                "Pronuncia las palabras de forma clara."
            ),
            response_format="wav"
        )

        return Response(
            content=audio.content,
            media_type="audio/wav",
            headers={
                "Content-Disposition": "attachment; filename=pequi.wav"
            }
        )

    except HTTPException:
        raise

    except Exception as error:
        print("Error generando voz:", error)

        raise HTTPException(
            status_code=500,
            detail="No se pudo generar el audio de PEQUI."
        )


# ==========================================
# ULTIMA RESPUESTA DE VOZ PARA LA PAGINA WEB
# ==========================================

@app.get("/latest-voice")
def obtener_ultima_respuesta_voz():
    with voz_lock:
        return ultima_respuesta_voz.copy()
