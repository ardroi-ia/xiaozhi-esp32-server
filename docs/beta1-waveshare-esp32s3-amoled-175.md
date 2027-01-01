# Beta 1: servidor local para Waveshare ESP32-S3-Touch-AMOLED-1.75

SKU **31261**. Firmware objetivo: **Xiaozhi oficial v2.6.1, sin modificar**.

Este documento describe un overlay de configuración y pruebas de protocolo. **No** es una prueba en placa. **T3 no queda cerrado.** La prueba física T6 sigue pendiente.

SHA base de `main` usado al escribir esto: `d5099bff97f99ff80b07412e91b73c912b553294`.

## Arranque local (laboratorio)

1. En `main/xiaozhi-server`, crear `data/.config.yaml` a partir del ejemplo (el archivo real no se sube a Git):

```bash
cd main/xiaozhi-server
mkdir -p data tmp
cp config.beta1-waveshare-31261.example.yaml data/.config.yaml
```

2. El overlay escucha solo en `127.0.0.1`, WebSocket `8000`, HTTP/OTA `8003`. La URL que OTA entrega es configurable: `server.websocket`. La ruta del repo es `/xiaozhi/v1/`.

3. Las claves **no** van en Git. Cuando Armando elija proveedor, se rellenan después en el servidor (`OPENAI_API_KEY`, `GROQ_API_KEY` u otras), nunca en este ejemplo.

4. ASR queda `ASR_PENDING`. No activar FunASR, Whisper local, EdgeTTS ni un ASR de pago en este paso.

5. Arranque del servidor (cuando el laboratorio lo autorice; este PR no despliega nada):

```bash
python app.py
```

OTA: `POST http://127.0.0.1:8003/xiaozhi/ota/` con cabeceras `device-id` y `client-id`.

## Contrato OTA y WebSocket (código de este repo)

- HTTP: `GET/POST /xiaozhi/ota/` en `http_port` (por defecto 8003).
- POST exige `device-id` y `client-id`. Si faltan, el handler captura la excepción y responde JSON `{"success":false,"message":"request error."}` con HTTP 200.
- Sin `mqtt_gateway`, el POST devuelve `websocket.url` y `websocket.token`.
- Si `server.websocket` no contiene el marcador `你的`, OTA devuelve exactamente esa URL.
- WebSocket: `ws://<host>:<port>/xiaozhi/v1/`. Hace falta `device-id` (cabecera o query).
- Tras conectar, el cliente envía JSON `{"type":"hello",...}`. El servidor responde el bloque `xiaozhi` de config más `session_id`.
- Escucha: `{"type":"listen","state":"start"}`, audio binario, `{"type":"listen","state":"stop"}`.
- El servidor envía `{"type":"stt","text":...}` y eventos `{"type":"tts","state":"start"|"sentence_start"|"stop"}` más tramas de audio.

RES-2026-003 (commit de laboratorio `d5099bff97f99ff80b07412e91b73c912b553294`) ya vio OTA con WebSocket y un cliente de laboratorio ASR→LLM→TTS. Ese ensayo usó LLM mock, ASR FunASR local y TTS EdgeTTS. No hubo placa ni firmware real. Este PR **no** reproduce esos modelos locales.

Diferencias / límites respecto al laboratorio:

- El overlay Beta 1 enlaza `127.0.0.1`, no `0.0.0.0`.
- CI usa dobles simulados, no FunASR ni EdgeTTS.
- El hello de CI usa PCM para no depender de un firmware real; el firmware de la placa usa Opus. Eso queda para T6.
- No se afirma compatibilidad física.

## Comparación ASR (español), consulta 2027-01-01

La elección final queda **pendiente para Armando**. Este PR no activa ninguna opción de pago ni consume cuota.

### OpenAI `gpt-transcribe`

- Español: la guía oficial admite códigos ISO 639-1 como `es`. [fuente]
- Precio publicado: coste estimado **USD 0.0045 / minuto** de transcripción. [fuente]
- Unidad comparable: USD por minuto de audio. El valor es el “estimated cost” de la tabla oficial, no una factura medida aquí.
- Free tier: la ficha del modelo indica **Free: Not supported**. [fuente]
- Condiciones: archivos hasta 25 MB; `gpt-4o-mini-transcribe` / `whisper-1` siguen en la tabla de precios pero la guía los marca deprecados con apagado el 2027-02-26. El adaptador del repo aún trae `gpt-4o-mini-transcribe` por defecto; el overlay de ejemplo apunta a `gpt-transcribe`.
- Docs: https://platform.openai.com/docs/guides/speech-to-text
- Precio: https://developers.openai.com/api/docs/pricing.md
- Ficha: https://developers.openai.com/api/docs/models/gpt-transcribe

### Groq `whisper-large-v3-turbo`

- Español: modelo multilingüe (99+ idiomas); el parámetro `language` ISO-639-1 mejora precisión. [fuente]
- Precio publicado: **USD 0.04 / hora**. [fuente]
- Unidad comparable: **USD 0.000667 / minuto**, calculado como `0.04 / 60`. [inferido] a partir del precio horario publicado. Supuesto: 60 minutos = 1 hora, sin mínimos.
- Condición publicada: duración mínima facturable **10 segundos** por petición. [fuente]
- Free tier: Groq publica un plan Free a USD 0 y límites de archivo 25 MB en free tier / 100 MB en dev tier. [fuente] Los números exactos de RPM/ASH de la tabla de rate limits no se etiquetan en esa página como “Free”; contrastar con la cuenta antes de usar. No se inventa una cuota gratuita en minutos.
- Docs: https://console.groq.com/docs/speech-to-text
- Precio en ficha: https://console.groq.com/docs/model/whisper-large-v3-turbo
- Modelos: https://console.groq.com/docs/models
- Plan Free: https://console.groq.com/settings/billing/plans

Riesgo: ambas APIs envían audio a un tercero, pueden facturar y requieren cuenta. Las claves no se guardan en Git.

## Qué valida CI y qué queda para T6

CI (dobles simulados, sin red externa, sin claves):

- POST OTA `/xiaozhi/ota/` → JSON con la URL WebSocket configurada.
- Hello WebSocket.
- Flujo mínimo listen → transcripción simulada → eventos TTS simulados → cierre.

Pendiente T6 / hardware:

- Placa Waveshare SKU 31261 con firmware oficial v2.6.1.
- Micrófono, Opus real, altavoz, OTA desde el dispositivo.
- ASR/LLM/TTS reales por API, después de que Armando elija ASR y se carguen claves en el servidor.
- Alcance de red: el overlay usa loopback; la placa necesitará una URL alcanzable en la LAN del laboratorio, sin publicar el servicio a Internet.

VAD Silero sigue siendo un modelo local ligero en el overlay de ejecución real. CI lo sustituye por `SimulatedVAD`. No se usa FunASR ni Torch en CI Beta 1.
