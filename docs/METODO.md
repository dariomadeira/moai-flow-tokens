# Método: tokens Flow compartidos

> Cómo se resuelve el 403 de Flow en cualquier red sin backend, y cómo mantenerlo.
> Última revisión: 2026-12-07 (plugin v1.8.4).

## 1. Resumen

El CDN de Flow exige un token (`tok_`) en la URL. El token lo entrega un
*redirector* que **filtra por IP de origen**: si tu IP no está habilitada, responde
403 y no hay token. La solución es mintear tokens desde IPs argentinas que sí
estén habilitadas, publicarlos en un archivo, y que los plugins los usen: **el
token no está atado a la IP que lo pidió**.

Tres piezas, todas gratis y sin servidor propio:

1. `tools/mint.py` — pide tokens a los redirectores a través de proxies AR.
2. `.github/workflows/refresh.yml` — corre cada 6 h y commitea `tokens.txt`.
3. `.github/workflows/health.yml` — chequeo diario; avisa y autorrepara.
4. El plugin (v1.8.4) baja `tokens.txt`, valida el token contra el canal que se
   abre y recién después cae a los métodos viejos.

## 2. El problema

```
GET https://cdn.cvattv.com.ar/live/.../X.mpd        (seed)
  → 302 Location: https://<cdn>/tok_<jwt>/live/.../X.mpd
  → 200 MPD  (público, no valida token)
  → segmentos: 200 solo con token válido
```

El 302 lo emite un *redirector* (`201.235.66.114/115/122/123`, `cdn-py`,
`chromecast`, etc.). Cada uno decide por IP:

| Nodo | Respuesta a IP de Starlink AR | Header |
|---|---|---|
| `201.235.66.114` | 302 con token | `X-IP-Tos: 192` |
| `201.235.66.115/122/123` | 403 | `X-IP-Tos: 0` |
| `cdn-py` (`190.104.181.198`) | 302, pero a un edge que da 403 en segmentos | — |

Por eso "a algunos les anda y a otros no": depende de qué redirector acepta su IP.

## 3. El hallazgo que habilita todo

El JWT lleva `sip` (IP del que pidió el token), pero **el CDN no lo valida**:

- Tokens pedidos desde 5 IPs argentinas distintas (proxies) → MPD + init
  (`ftyp`) OK desde otra red, con `sip` distinto al del reproductor.
- Un mismo token reprodujo **230/230** canales Flow del catálogo: el `path` del
  JWT tampoco se valida.
- Reproducir exige exactamente `Origin: https://portal.app.flow.com.ar`
  (sin él, Google Edge Cache responde `403 forbidden Error: 7`).
- Los tokens duran **48 h** exactas (`exp`).

Consecuencia: no hace falta que el usuario tenga acceso a un redirector; alcanza
con que alguien lo tenga. Y "alguien" puede ser un runner de GitHub hablando por
un proxy argentino.

## 4. Arquitectura

```
   ┌──────────────────────┐   HTTPS (proxy AR)   ┌────────────────────────┐
   │ GitHub Actions       │ ───────────────────► │ 201.235.66.114/115/122 │
   │ ubuntu-latest (US)   │   CONNECT a IP:443   │ /123  (redirector AR)  │
   └─────────┬────────────┘   SNI cdn.cvattv…   └───────────┬────────────┘
             │                                              │ 302 Location
             │  parsea tok_ + exp                           │ tok_<jwt>
             ▼                                              ▼
   tokens.txt / tokens.json  ◄──────────────  mint.py
   raw.githubusercontent.com                    (proxy AR por cada token)
             │
             │  HTTPS (3 mirrors)
             ▼
   ┌──────────────────────┐
   │ Plugin Moai AR 1.8.4 │  valida MPD+init → usa el token
   │ (cualquier red/IP)   │  si falla → seeds locales → redirector fijo
   └──────────────────────┘
```

Claves:

- El runner **no** puede hablar con los redirectores directamente (bloqueo
  geográfico ni siquiera llega: timeouts) ni reproducir el CDN (403 desde US).
  Por eso mintea *a través* de proxies AR y **no valida**; la validación la hace
  el dispositivo, que sí está en una red que reproduce.
- Los proxies son listas públicas de Argentina (proxifly + proxyscrape), socks4,
  socks5 y http. Se prueban en paralelo; alcanza con que uno funcione.

## 5. Componentes

### `tools/mint.py`

1. Baja 4 listas de proxies AR.
2. Para cada proxy: `CONNECT` a cada redirector (IP fija, SNI y Host
   `cdn.cvattv.com.ar`), pide el seed `/live/c6eds/TelefeHD/SA_Live_dash_enc/TelefeHD.mpd`.
3. Del `Location` extrae `tok_` y decodifica el JWT (sin verificar firma) para
   leer `exp` y `sip`.
4. Filtra hosts que no son entrypoint de CDN: solo `flow-cdn-gcp.app.flow.com.ar`
   y `*.qwilted-cds.cqloud.com`. Los `edge-*` entregan 302 pero no reproducen.
5. Deduplica por `sip`, corta a 14 tokens y escribe `tokens.txt` + `tokens.json`.

### `.github/workflows/refresh.yml`

- Cron `17 */6 * * *` (4 veces por día) + `workflow_dispatch`.
- Corre `mint.py`, commitea si cambió y hace push con `GITHUB_TOKEN`.
- Una corrida típica tarda ~80 s y junta ~11 tokens.
- El commit periódico mantiene el repo "activo" (GitHub deshabilita crons tras
  60 días sin actividad).

### `.github/workflows/health.yml` + `tools/health.py`

- Cron diario `23 11 * * *` + dispatch con inputs `min_hours`/`max_stale_h`
  (solo para probar el camino de alerta).
- Falla si: 0 tokens vigentes, al mejor le quedan < 12 h, o `tokens.json` no se
  actualizó en > 9 h.
- Si falla: **dispara `refresh.yml`** y abre/actualiza el issue
  "Tokens Flow: refresh caido o por vencer" (asignado al dueño → mail).
- Si vuelve a estar sano: comenta y **cierra** el issue automáticamente.

### `tokens.txt` (lo que lee el plugin)

```
# host|tok|exp  (generado <epoch>)
flow-live-t.dlt.qwilted-cds.cqloud.com|tok_eyJhbGciOiJIUzUxMiIs...|<exp>
flow-cdn-gcp.app.flow.com.ar|tok_eyJhbGciOiJIUzUxMiIs...|<exp>
```

- Una línea por token; `#` = comentario.
- `exp` en segundos epoch (48 h desde la emisión).
- `tokens.json` es el mismo dato con metadatos (`updated`, `sip`,
  `redirector`, `proxy`) para depurar.

## 6. Integración en el plugin (v1.8.4)

Archivo: `src/plugin/java/com/infomak/moai/ar/MoaiArPlugin.java`.

```
resolve(canal Flow)
  └─ getFreshToken(force, relPath)
       ├─ 0) validateRemoteTokens()      ← tokens.txt (mirrors, cache 30 min)
       ├─ 1) seeds locales               (chromecast / cdn-py)
       ├─ 2) seeds remotas prueba.json    (AES, cache 24 h)
       ├─ 3) redirector fijo por IP       (201.235.66.114)
       └─ 4) primer token aunque no valide
```

Detalles:

- Mirrors, en orden: raw `/main/`, jsDelivr `@main`, raw `/refs/heads/main/`.
- `loadRemoteTokens()`: cachea 30 min si tuvo éxito, 5 min si falló; descarta
  tokens con `exp` a menos de 5 min.
- `validateRemoteTokens()`: prueba hasta 6 tokens con el **path del canal que se
  está abriendo** (no un canal fijo) y exige MPD `200` + `<MPD>` + init `ftyp`.
- El par `[host, tok]` se cachea 45–60 s (`sCachedTtl`), como antes.
- Si todo falla, se comporta igual que 1.8.3.

## 7. Verificación manual

```powershell
# ¿hay tokens y cuánto duran?
python tools/health.py

# ¿la Action está sana?
gh run list --repo dariomadeira/moai-flow-tokens --limit 5

# forzar refresh
gh workflow run refresh.yml --repo dariomadeira/moai-flow-tokens

# instalar/actualizar el plugin desde la app
# Fuentes → Moai Argentina (debe decir 1.8.4)

# log del dispositivo
adb logcat -s MoaiPlugin
```

Reproducir un token a mano (desde una red que pueda ver el CDN):

```bash
curl -sD - -o /dev/null -H 'Origin: https://portal.app.flow.com.ar' \
  "https://flow-live-t.dlt.qwilted-cds.cqloud.com/<tok>/live/c7eds/C5N/SA_Live_dash_cenc/C5N.mpd"
```

## 8. Runbook / problemas típicos

| Síntoma | Causa | Qué hacer |
|---|---|---|
| La app dice **"SHA-256 mismatch en plugin.dex"** | GitHub sirvió el dex viejo (caché 5 min) mientras el manifest ya era nuevo | reintentar después de 5 min |
| La app dice **"HTTP 404 al descargar ..."** | raw todavía no propagó el archivo recién commiteado | esperar 1–2 min y reintentar |
| Issue "Tokens Flow..." abierto | no hay tokens o están por vencer | mirar el run de `refresh`; correr `mint.py` local |
| `mint.py` devuelve 0 tokens | listas de proxies viejas / proxies caídos | reintentar (cada corrida usa listas distintas) |
| Tokens pero los canales no abren | CDN bloquea la red del usuario, o cambió el `Origin` requerido | probar el MPD a mano; revisar `Origin` |
| Flow anda en unos equipos y en otros no | versión de plugin vieja (< 1.8.4) | actualizar el plugin |
| Cron de refresh deshabilitado | 60 días sin actividad | `gh workflow enable refresh.yml` |

## 9. Mantenimiento

- **Nada que hacer en régimen normal.** Refresh cada 6 h, tokens de 48 h,
  monitoreo diario.
- Si cambia el formato de `tokens.txt`, actualizar `loadRemoteTokens()`.
- Si Flow cambia host/CDN, agregar el nuevo host a `GOOD` en `mint.py` y a
  `FLOW_MARKERS` en el plugin.
- Si los proxies públicos dejan de servir, reemplazar las fuentes en
  `getlist()` (mint.py).
- El repo **no debe** volverse privado sin agregar un token de lectura al plugin.

## 10. Seguridad

- `tokens.txt` es público: cualquiera puede usar esos tokens mientras duren.
  Es el mismo trade-off que ya existía con `prueba.json`.
- No hay credenciales en el repo: la Action usa el `GITHUB_TOKEN` efímero.
- Los tokens solo permiten reproducir Flow; no exponen cuentas ni pagos.

## 11. Historial

| Fecha | Cambio |
|---|---|
| 2026-12-02 | v1.8.2: validación MPD+init y redirector fijo `.114` |
| 2026-12-06 | v1.8.3: seeds remotas `prueba.json` (AES) |
| 2026-12-07 | Prueba de que el token no está atado a IP (5 IPs, 230/230 canales) |
| 2026-12-07 | Repo `moai-flow-tokens` + refresh cada 6 h |
| 2026-12-07 | Plugin v1.8.4: consume tokens remotos; health check diario |

## 12. ¿Cuántos dispositivos pueden ver a la vez?

El JWT no declara tope por token: `max_sessions = 0`, `session_timeout = 0`,
`device_id = ""`, `session_id = ""`. El CDN tampoco lo aplica en la práctica.

Medido con un token publicado, desde una sola red y con el `Origin` correcto:

| Prueba | Resultado |
|---|---|
| 40 descargas simultáneas del **mismo** segmento | 40/40 `200`, mismo byte-count |
| 60 recargas de MPD simultáneas (60 "reproductores") | 60/60 `200` |
| 16 reproductores pidiendo segmentos 10 s | 230 segmentos, 0 errores |
| 32 reproductores pidiendo segmentos 8 s | 251 segmentos, 0 errores |
| 64 reproductores 6 s repartidos en 4 tokens | 263 segmentos, 0 errores |

En ninguna prueba apareció `403`, `401` ni `429`. Conclusión: **no hay un
límite de dispositivos impuesto por el token**; el techo real es el ancho de
banda de cada equipo/red y la capacidad del CDN. Varios equipos pueden usar el
mismo token, y el plugin además reparte entre los ~11 tokens publicados.

Salvedad: todas las pruebas salieron por la misma IP de origen. Ya está probado
que el token no valida IP (§3), así que equipos en otras redes funcionan igual;
lo medido es concurrencia, no geografía.
