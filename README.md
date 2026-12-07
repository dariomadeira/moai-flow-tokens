# moai-flow-tokens

Cache de tokens del CDN de Flow (Argentina) para el plugin **Moai AR** (v1.8.4+).

Los tokens se generan pidiendo el seed a un redirector argentino a través de
proxies residenciales AR, y se publican acá. **El token no está atado a la IP**
de quien lo pidió: cualquier red que vea el CDN lo puede usar (verificado con
MPD + init desde otra red y 230/230 canales).

- `tokens.txt` — lo que consume el plugin (`host|tok|exp` por línea).
- `tokens.json` — mismo dato + metadatos para depurar.
- `tools/mint.py` — generador (`refresh.yml`, cada 6 h).
- `tools/health.py` — chequeo de salud (`health.yml`, diario).

📖 **Método completo, arquitectura, runbook y mantenimiento: [docs/METODO.md](docs/METODO.md)**

## Operación rápida

```bash
gh workflow run refresh.yml --repo dariomadeira/moai-flow-tokens   # refrescar ya
gh run list --repo dariomadeira/moai-flow-tokens --limit 5         # estado
python tools/health.py                                             # ¿hay tokens sanos?
```

Si el chequeo diario falla, se abre un issue y se dispara un refresh solo.
